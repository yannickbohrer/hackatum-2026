"""Artifacts and runtime-role candidates (ADR 0011, 0013; plan docs/plan/component-identification-plan.md).

  artifacts   what the build produces (executable or library) and which product files belong to it
  candidates  code units that might run as their own runtime role, scored by three generic signals:
                A  a deployment descriptor builds or launches it: a compose service whose build produces it,
                   or a process launch line (Procfile, k8s, systemd, cron, compose command) that references it
                B  it contains an entry point: main(), Angular application, npm/composer/python bin, Go
                   package main, executable .csproj, Python __main__, Dockerfile CMD/ENTRYPOINT running it
                C  message-only inbound: code outside it reaches it only through data-only types.
                   Calls *out of* a candidate (e.g. into shared code) never tie it to anything (ADR 0013).
              Framework readers only verify (attach_frameworks); they never change a signal.
  variants    which candidates count as system components if any one / two of three / all three
              signals must hold, with overlap counts and the framework check

Facts only, deterministic; no LLM, no rating, no evaluation data (the evaluation reference is applied by
`faultline units` at display time, never stored here).
"""

from __future__ import annotations

import posixpath
import re
from collections import Counter, defaultdict
from pathlib import Path

from . import deploy, devtools, model
from .frameworks._common import Ctx

CODE_EXT = {".java": "java", ".kt": "kotlin", ".ts": "ts", ".tsx": "ts", ".js": "js", ".jsx": "js", ".mjs": "js",
            ".cjs": "js", ".vue": "vue", ".html": "html", ".css": "css", ".scss": "scss", ".py": "python",
            ".php": "php", ".rb": "ruby", ".go": "go", ".cs": "csharp", ".swift": "swift", ".rs": "rust",
            ".c": "cpp", ".cc": "cpp", ".cpp": "cpp", ".cxx": "cpp", ".h": "cpp", ".hh": "cpp", ".hpp": "cpp",
            ".dart": "dart"}
JVM_SOURCE_DIRS = ("src/main/java", "src/main/kotlin", "src/main/resources")
TOKEN = re.compile(r"[a-z0-9]+")
# what a Dockerfile must run to build an artifact of a given build kind
BUILD_TOOL = {
    "gradle": r"\b(gradlew|gradle)\b|\bboot(War|Jar)\b",
    "maven": r"\b(mvnw?)\b",
    "npm": r"\b(npm|pnpm|yarn)\s+(run\s+)?(build|ci|install)\b|\bng\s+build\b",
    "angular": r"\b(npm|pnpm|yarn)\s+(run\s+)?(build|ci|install)\b|\bng\s+build\b",
    "composer": r"\bcomposer\s+install\b",
    "gem": r"\bbundle\s+install\b",
    "go": r"\bgo\s+build\b",
    "dotnet": r"\bdotnet\s+(publish|build)\b",
    "python": r"\b(pip|poetry|uv)\s+(install|sync)\b",
    "cargo": r"\bcargo\s+(build|install)\b",
    "cmake": r"\b(cmake|make|ninja)\b",
    "swift": r"\bswift\s+(build|package)\b",
    "dart": r"\b(dart|flutter)\s+(compile|build|pub)\b",
}
DI_ANNOTATIONS = {"Service", "Component", "Repository", "Controller", "RestController", "Configuration",
                  "ControllerAdvice", "RestControllerAdvice", "Named", "Singleton", "ApplicationScoped",
                  "RequestScoped", "Stateless", "Stateful"}
TRIVIAL_STMT = re.compile(
    r"^(return\s+)?(this\.)?\w+(\s*=\s*\w+)?$"                    # return x / this.x = x
    r"|^(return\s+)?\$this->\w+(\s*=\s*\$\w+)?$"                    # PHP: return $this->x / $this->x = $x
    r"|^return\s+Objects\.(hash|equals)\(.*\)$"                   # equals / hashCode helpers
    r"|^return\s+\"[^\"]*\"\s*\+.*$"                              # toString concatenation
    r"|^super\(.*\)$|^this\(.*\)$", re.S)
EXPORTER = re.compile(r"micrometer-registry-|[-.]exporter\b|opentelemetry-exporter|simpleclient|prometheus-client")
I18N = re.compile(r"(^|/)(i18n|locales?|translations?|lang)/|(^|/)messages[^/]*\.(json|properties)$")


# ---- artifacts --------------------------------------------------------------------------------------

BROWSER_DEPS = {"vue", "react", "react-dom", "svelte", "preact", "solid-js", "@angular/core", "next", "nuxt",
                "astro", "lit", "ember-source"}
NODE_SERVER_DEPS = {"express", "fastify", "koa", "@nestjs/core", "hono", "@hapi/hapi", "restify", "polka"}
EXT_KIND_AFFINITY = {
    ".ts": {"npm", "angular"}, ".tsx": {"npm", "angular"}, ".js": {"npm", "angular"}, ".jsx": {"npm", "angular"},
    ".mjs": {"npm", "angular"}, ".cjs": {"npm", "angular"}, ".vue": {"npm", "angular"}, ".svelte": {"npm", "angular"},
    ".css": {"npm", "angular"}, ".scss": {"npm", "angular"}, ".sass": {"npm", "angular"}, ".less": {"npm", "angular"},
    ".php": {"composer"}, ".java": {"gradle", "maven"}, ".kt": {"gradle", "maven"},
    ".rb": {"gem"}, ".go": {"go"}, ".py": {"python"}, ".cs": {"dotnet"},
    ".rs": {"cargo"}, ".c": {"cmake"}, ".cc": {"cmake"}, ".cpp": {"cmake"}, ".cxx": {"cmake"},
    ".h": {"cmake"}, ".hh": {"cmake"}, ".hpp": {"cmake"}, ".swift": {"swift"}, ".dart": {"dart"},
}


def owner_of(path: str, arts: list[dict]) -> str | None:
    """Owning artifact of `path`: longest matching source root wins; ties (e.g. a backend and a frontend
    manifest both at repo root `.`) break by language affinity, then artifact id."""
    ext = posixpath.splitext(path)[1].lower()
    preferred = EXT_KIND_AFFINITY.get(ext, set())
    best, best_key = None, None
    for a in arts:
        kind = a.get("kind", "")
        aff = 1 if kind in preferred else 0
        for r in a["source_roots"]:
            if r == "." or path == r or path.startswith(r + "/"):
                ln = 0 if r == "." else len(r)
                key = (ln, aff, a["id"])
                if best_key is None or key[:2] > best_key[:2] or (key[:2] == best_key[:2] and key[2] < best_key[2]):
                    best, best_key = a["id"], key
    return best


def _roots(u: dict) -> list[str]:
    if u["kind"] in ("gradle", "maven"):
        return [posixpath.join(u["root"], d) if u["root"] else d for d in JVM_SOURCE_DIRS]
    if u["kind"] == "angular":
        return [u["source_root"]]
    return [u["root"] or "."]


def artifacts(deployables: dict, product_files: list[str], worktree: Path, repo_name: str | None = None):
    build = deployables["build"]
    angular = [u for u in build if u["kind"] == "angular"]
    angular_roots = {u["root"] for u in angular}
    root_npm = next((n for n in build if n["kind"] == "npm" and n["root"] == ""), None)
    fileset = set(product_files)
    arts = []
    for u in build:
        npm = None
        if u["kind"] == "npm":
            if u["root"] in angular_roots or (u["root"] == "" and angular):
                continue   # the npm manifest of an angular project (or of the workspace hosting them)
            npm = u
            has_browser_ui = bool(BROWSER_DEPS & set(u.get("external_deps", []))) or any(
                posixpath.join(u["root"], cfg) if u["root"] else cfg in fileset
                for cfg in ("vite.config.ts", "vite.config.js", "vite.config.mjs", "webpack.config.js",
                            "webpack.config.ts")
            )
            has_node_srv = bool(NODE_SERVER_DEPS & set(u.get("external_deps", [])))
            if u["bin"]:
                executable, runtime = True, "node"
            elif has_node_srv and not has_browser_ui:
                executable, runtime = True, "server"
            elif u.get("private") and has_browser_ui:
                executable, runtime = True, "browser"
            else:
                executable, runtime = False, "library"
        elif u["kind"] == "angular":
            npm = next((n for n in build if n["kind"] == "npm" and n["root"] == u["root"]), None)
            if npm is None and u["project_type"] == "application":
                npm = root_npm
            executable = u["project_type"] == "application"
            runtime = "browser" if executable else "library"
        else:
            executable = bool(u.get("executable"))
            runtime = "server" if executable else "library"
        arts.append({"id": f"art:{u['kind']}:{u['name']}", "name": u["name"], "kind": u["kind"],
                     "build": sorted([u["id"]] + ([npm["id"]] if npm and npm is not u else [])),
                     "type": "executable" if executable else "library", "runtime": runtime,
                     "root": u.get("root", ""), "source_roots": _roots(u), "_unit": u, "_npm": npm})

    owner: dict[str, str] = {}
    for f in product_files:   # longest matching source root wins; ties break by language affinity
        best = owner_of(f, arts)
        if best:
            owner[f] = best
    # Legacy / manifest-less root apps (e.g. WordPress with index.php and no root composer.json):
    # if substantial product code is unassigned and no root server artifact exists, synthesize one.
    unassigned_code = [f for f in product_files if f not in owner and posixpath.splitext(f)[1] in CODE_EXT]
    has_root_server = any(a["root"] == "" and a["runtime"] == "server" for a in arts)
    if not has_root_server and ("index.php" in fileset or len(unassigned_code) >= 50):
        rname = repo_name or "app"
        root_art = {"id": f"art:repo:{rname}", "name": rname, "kind": "repo", "build": [],
                    "type": "executable", "runtime": "server", "root": "", "source_roots": ["."],
                    "_unit": {"kind": "repo", "external_deps": [], "plugins": []}, "_npm": None}
        arts.append(root_art)
        for f in product_files:
            if f not in owner:
                owner[f] = root_art["id"]
    by_art = defaultdict(list)
    for f, a in sorted(owner.items()):
        by_art[a].append(f)
    npm_name_to_art = {a["_npm"]["name"]: a["id"] for a in arts if a["_npm"] and a["_npm"]["name"]}
    out = []
    for a in sorted(arts, key=lambda x: x["id"]):
        files = by_art.get(a["id"], [])
        langs, loc = Counter(), 0
        for f in files:
            lang = CODE_EXT.get(posixpath.splitext(f)[1])
            if lang:
                langs[lang] += 1
                loc += sum(1 for line in deploy.read(worktree, f).splitlines() if line.strip())
        u, npm = a["_unit"], a["_npm"]
        ext = list(u.get("external_deps", [])) + (npm["external_deps"] if npm and npm is not u else [])
        uses = sorted({npm_name_to_art[d] for d in (npm["internal_deps"] if npm else []) if d in npm_name_to_art}
                      - {a["id"]})
        bundles = []
        if u["kind"] == "gradle" and any(p.startswith("com.github.node-gradle") for p in u.get("plugins", [])):
            # the Gradle build runs the node toolchain: browser apps inside its project directory ship with it
            bundles = sorted(x["id"] for x in arts if x["runtime"] == "browser"
                             and (not a["root"] or x["source_roots"][0].startswith(a["root"] + "/")))
        out.append({
            "id": a["id"], "name": a["name"], "kind": a["kind"], "type": a["type"], "runtime": a["runtime"],
            "build": a["build"], "root": a["root"], "source_roots": a["source_roots"], "files": len(files), "loc": loc,
            "languages": [[k, v] for k, v in sorted(langs.items(), key=lambda t: (-t[1], t[0]))],
            "uses_in_repo": uses, "bundles": bundles,
            "external_deps": [_mark_dependency(d) for d in sorted(set(ext))],
        })
    unassigned = Counter(f.split("/")[0] for f in product_files if f not in owner)
    return out, owner, [[k, v] for k, v in sorted(unassigned.items(), key=lambda t: (-t[1], t[0]))]


def _mark_dependency(dep: str) -> dict:
    hit = devtools.match(dep)
    return {"name": dep, "dev_tool": {"tool": hit["tool"], "category": hit["category"],
                                      "relation": "exposes_to" if EXPORTER.search(dep) else "depends_on"}
            if hit else None}


# ---- data-only types ----------------------------------------------------------------------------------

def _body(lines: list[str], start: int, end: int) -> str | None:
    text = "\n".join(lines[start - 1:end])
    text = re.sub(r"/\*.*?\*/|//[^\n]*", "", text, flags=re.S)
    if "{" not in text:
        return None   # abstract / interface method
    return text[text.index("{") + 1:text.rindex("}")] if "}" in text else None


def _signature(lines: list[str], m: dict) -> str:
    text = "\n".join(lines[m["start"] - 1:m["end"]])
    text = re.sub(r"/\*.*?\*/|//[^\n]*", "", text, flags=re.S)
    return re.split(r"[{;]", text, maxsplit=1)[0]


def java_static_utility(c: dict, lines: list[str] | None) -> bool:
    """Stateless shared code: only static methods and static fields (e.g. a math helper). Calling it doesn't
    need the owner's process, so such calls never tie candidates together (ADR 0013, shared code)."""
    primary = next((t for t in c["types"] if t["name"] == c["name"]), None)
    if lines is None or primary is None or c["kind"] != "class" or DI_ANNOTATIONS & set(c["annotations"]):
        return False
    methods = [m for m in primary["methods"] if m["name"] not in (c["name"], "__construct")]
    if not methods or not all(re.search(r"\bstatic\b", _signature(lines, m)) for m in methods):
        return False
    src = "\n".join(lines)
    return all(re.search(rf"\bstatic\b[^;=(){{}}]*\b{re.escape(f)}\b", src) for f in primary["fields"])


def java_data_only(c: dict, lines: list[str] | None = None) -> bool:
    """A type without behaviour of its own, judged by method bodies (not names)."""
    if c["kind"] in ("record", "enum", "annotation"):
        return True
    if c["kind"] == "interface" and lines is not None:
        # a data contract: only bodiless, parameterless accessors (e.g. an interface implemented by records)
        primary = next((t for t in c["types"] if t["name"] == c["name"]), None)
        ms = primary["methods"] if primary else []
        return bool(ms) and all(_body(lines, m["start"], m["end"]) is None and
                                re.search(rf"\b{re.escape(m['name'])}\s*\(\s*\)", _signature(lines, m)) for m in ms)
    if c["kind"] != "class" or DI_ANNOTATIONS & set(c["annotations"]):
        return False
    if {"Entity", "Embeddable", "MappedSuperclass"} & set(c["annotations"]):
        return True   # persistence data
    primary = next((t for t in c["types"] if t["name"] == c["name"]), None)
    if primary is None:
        return False
    methods = [m for m in primary["methods"] if m["name"] not in (c["name"], "__construct")]   # constructors excluded
    if c["name"].endswith(("Exception", "Error")) and not methods:
        return True   # exception carrying only constructor data: a contract type
    if not primary["fields"] or lines is None:
        return False
    for m in methods:
        body = _body(lines, m["start"], m["end"])
        if body is None:
            return False
        stmts = [s.strip() for s in body.split(";") if s.strip()]
        if len(stmts) > 1 or (stmts and not TRIVIAL_STMT.match(stmts[0])):
            return False
    return True


def ts_data_only(f: dict) -> bool:
    decls = f.get("decls", [])
    if not decls or any(d in ("function", "const_fn") for d in decls):
        return False
    if any(t["methods"] or t["annotations"] for t in f["types"]):
        return False   # methods, or Angular @Component/@Injectable/...
    return all(d in ("interface", "type", "enum", "class", "const") for d in decls)


# ---- candidates and signals ------------------------------------------------------------------------

def _tokens(*texts: str) -> set[str]:
    return {t for x in texts for t in TOKEN.findall(x.lower())}


def _launch_refs(cmd: str) -> tuple[set[str], set[str]]:
    """paths and dotted names a launch command references (strings with / or . inside)"""
    toks = re.findall(r"[\w@./-]+", cmd)
    paths = {t.lstrip("./").rstrip("/") for t in toks if "/" in t}
    dotted = set()
    for t in toks:
        if "/" in t or t.count(".") < 2:
            continue
        parts = t.split(".")
        while parts and parts[-1][:1].isupper():   # drop class names: shop.worker.Main → shop/worker
            parts.pop()
        if len(parts) >= 2:
            dotted.add("/".join(parts))
    return paths, dotted


def _launches_artifact(cmd: str, a: dict) -> bool:
    """A launch command runs this artifact: its jar/war/binary is named like the artifact."""
    if a["type"] != "executable" or a["runtime"] == "browser" or not cmd:
        return False
    for tok in re.findall(r"[\w@./-]+", cmd):
        stem, ext = posixpath.splitext(posixpath.basename(tok))
        if ext.lower() in (".jar", ".war", ".exe", ".dll", "") and stem.lower() == a["name"].lower() and (
                ext or "/" in tok):
            return True
    return False


def deployment_roles(deployables: dict, arts: list[dict]) -> list[dict]:
    """Generic runtime roles from production deployment: the workloads that run each artifact, and the
    configuration keys whose values differ between them (what distinguishes the roles). No framework knowledge."""
    out = []
    for a in arts:
        runs = []
        for w in deployables.get("k8s", []):
            for cont in w["containers"]:
                if _launches_artifact(cont["command"], a):
                    runs.append({"workload": w["name"], "kind": w["kind"], "file": w["file"],
                                 "container": cont["name"], "env": cont["env"]})
        if not runs:
            continue
        keys = sorted({k for r in runs for k in r["env"]})
        differing = [k for k in keys if len({r["env"].get(k) for r in runs}) > 1]
        out.append({"artifact": a["id"], "workloads": [
            {k: r[k] for k in ("workload", "kind", "file", "container")} |
            {"distinguishing_config": {k: r["env"].get(k) for k in differing if k in r["env"]}} for r in runs],
            "distinguishing_keys": differing})
    return out


def candidates(cfg: dict, deployables: dict, arts: list[dict], owner: dict[str, str], m: dict,
               worktree: Path, product_files: list[str]):
    classes, cedges = m["classes"], m["class_edges"]
    ts_files, tedges = m["ts_files"], m["ts_edges"]
    art_by_id = {a["id"]: a for a in arts}
    ctx = Ctx(worktree, product_files)

    # code units: artifacts, and below executable artifacts their top-level modules / feature folders
    units = [{"id": a["id"], "level": "artifact", "name": a["name"], "artifact": a["id"]} for a in arts]
    groups = defaultdict(list)
    for cid in sorted(classes):
        c = classes[cid]
        aid = owner.get(c["file"])
        if aid and art_by_id[aid]["type"] == "executable":
            groups[(aid, c["module"], "java")].append(cid)
    for fid in sorted(ts_files):
        f = ts_files[fid]
        aid = owner.get(f["file"])
        if aid and art_by_id[aid]["type"] == "executable":
            groups[(aid, f["module"], "ts")].append(fid)
    members: dict[str, list[str]] = {}
    files_of: dict[str, list[str]] = {}
    for (aid, mod, lang), ids in sorted(groups.items()):
        uid = f"mod:{art_by_id[aid]['name']}:{mod}"
        units.append({"id": uid, "level": "module", "name": mod, "artifact": aid, "lang": lang})
        members[uid] = ids
        files_of[uid] = sorted({(classes.get(i) or ts_files.get(i))["file"] for i in ids})
    for a in arts:
        files_of[a["id"]] = sorted(f for f, o in owner.items() if o == a["id"])
    unit_of = {e: uid for uid, ids in members.items() for e in ids}
    dirs_of = {uid: sorted({posixpath.dirname(f) for f in fs}) for uid, fs in files_of.items()}

    # ---- Signal A: deployment descriptors build or launch it -----------------------------------
    dockerfiles = {f: deploy.strip_hash_comments(deploy.read(worktree, f)) for f in product_files
                   if posixpath.basename(f).lower().startswith("dockerfile") or f.lower().endswith(".dockerfile")}
    a_ev: dict[str, list[str]] = defaultdict(list)
    for doc in deployables["compose"]:
        for s in doc["services"]:
            if s["build_context"] is None or s["dockerfile"] not in dockerfiles:
                continue
            text = dockerfiles[s["dockerfile"]]
            for a in arts:
                if a["type"] != "executable" or a["runtime"] == "browser":
                    continue
                inside = s["build_context"] == "" or a["root"] == s["build_context"] or \
                    a["root"].startswith(s["build_context"] + "/")
                pat = BUILD_TOOL.get(a["kind"])
                if inside and pat and re.search(pat, text):
                    a_ev[a["id"]].append(f"{doc['file']}#{s['name']} builds it ({s['dockerfile']})")
    launches = [(f, i, cmd) for f, i, cmd in ctx.deploy_lines() if not posixpath.basename(f).lower()
                .startswith("dockerfile") and not f.lower().endswith(".dockerfile")]
    for doc in deployables["compose"]:
        for s in doc["services"]:
            if s["command"]:
                launches.append((doc["file"], None, f"{s['name']}: {s['command']}"))
    for f, line, cmd in sorted(launches, key=lambda t: (t[0], t[1] or 0, t[2])):
        paths, dotted = _launch_refs(cmd)
        where = f"{f}:{line}" if line else f
        for uid, dirs in dirs_of.items():
            hit = any(p and any(d == p or d.startswith(p + "/") or p.startswith(d + "/") for d in dirs) for p in paths)
            hit = hit or any(any(d.endswith("/" + x) or ("/" + x + "/") in (d + "/") for d in dirs) for x in dotted)
            if hit:
                a_ev[uid].append(f"{where} launches it: {cmd[:120]}")
    # k8s / Helm workloads whose container launches an artifact (e.g. `java -jar …/Artemis.jar`)
    for w in deployables.get("k8s", []):
        for cont in w["containers"]:
            for a in arts:
                if _launches_artifact(cont["command"], a):
                    a_ev[a["id"]].append(f"{w['file']} ({w['kind']} {w['name']}) runs it: {cont['command'][:100]}")
    for a in arts:   # shipped inside a deployed artifact (e.g. the web client inside the server WAR)
        for host in arts:
            if a["id"] in host["bundles"] and a_ev.get(host["id"]):
                a_ev[a["id"]].append(f"shipped inside {host['id']}, which a deployment descriptor builds")

    # ---- Signal B: entry points ----------------------------------------------------------------
    b_ev: dict[str, list[str]] = defaultdict(list)

    def credit(path: str, why: str) -> None:
        for uid in {owner.get(path)} | {u for u, fs in files_of.items() if u.startswith("mod:") and path in fs}:
            if uid:
                b_ev[uid].append(why)

    for cid in sorted(classes):
        c = classes[cid]
        if any(mm["name"] == "main" for t in c["types"] for mm in t["methods"]):
            if re.search(r"static\s+void\s+main\s*\(\s*(final\s+)?String", deploy.read(worktree, c["file"])):
                credit(c["file"], f"{c['file']}: main()")
    for u in deployables["build"]:
        aid = f"art:{u['kind']}:{u['name']}"
        if u["kind"] == "angular" and u["project_type"] == "application":
            b_ev[aid].append(f"{u['manifest']}: Angular application {u['name']}")
        elif u["kind"] in ("npm", "composer", "python") and u.get("bin"):
            b_ev[aid].append(f"{u.get('manifest', u['root'])}: bin {', '.join(u['bin'][:3])}")
        elif u["kind"] == "go" and u.get("mains"):
            b_ev[aid].append(f"{u['manifest']}: package main in {', '.join(u['mains'][:3])}")
        elif u["kind"] == "dotnet" and u.get("executable"):
            b_ev[aid].append(f"{u['manifest']}: executable project")
    for f in product_files:
        if f.endswith(".py") and re.search(r"""^if\s+__name__\s*==\s*["']__main__["']""", deploy.read(worktree, f), re.M):
            credit(f, f"{f}: __main__")
    for df, text in sorted(dockerfiles.items()):
        if re.search(r"^\s*(ENTRYPOINT|CMD)\b", text, re.M):
            for a in arts:
                pat = BUILD_TOOL.get(a["kind"])
                if a["type"] == "executable" and a["runtime"] != "browser" and pat and re.search(pat, text):
                    b_ev[a["id"]].append(f"{df}: ENTRYPOINT/CMD of an image that builds it")

    # ---- Signal C: message-only inbound --------------------------------------------------------
    lines_cache: dict[str, list[str]] = {}
    data_only, utility = set(), set()
    for cid, c in classes.items():
        if c["file"] not in lines_cache:
            lines_cache[c["file"]] = deploy.read(worktree, c["file"]).splitlines()
        if java_data_only(c, lines_cache[c["file"]]):
            data_only.add(cid)
        elif java_static_utility(c, lines_cache[c["file"]]):
            utility.add(cid)
    data_only |= {fid for fid, f in ts_files.items() if ts_data_only(f)}
    inbound = defaultdict(lambda: {"data": 0, "utility": 0, "behaviour": 0, "behaviour_examples": []})
    for edges in (cedges, tedges):
        for (a, b) in sorted(edges):
            ua, ub = unit_of.get(a), unit_of.get(b)
            if not ub or ua == ub:
                continue
            rec = inbound[ub]
            if b in data_only:
                rec["data"] += 1
            elif b in utility:
                rec["utility"] += 1   # stateless shared code: never ties candidates together
            else:
                rec["behaviour"] += 1
                if len(rec["behaviour_examples"]) < 5:
                    rec["behaviour_examples"].append(f"{a} → {b}")
    # shared code (A6): data-only types and stateless utilities used by >= 2 other code units. They are the
    # shared kernel that never ties candidates together (ADR 0013); listed per owning unit for visibility.
    users_of = defaultdict(set)
    for edges in (cedges, tedges):
        for (a, b) in edges:
            ua, ub = unit_of.get(a), unit_of.get(b)
            if ub and ua and ua != ub and (b in data_only or b in utility):
                users_of[b].add(ua)
    shared = defaultdict(lambda: {"data_types": 0, "utilities": 0, "top": []})
    for e in sorted(users_of, key=lambda e: (-len(users_of[e]), e)):
        if len(users_of[e]) < 2:
            continue
        rec = shared[unit_of[e]]
        rec["utilities" if e in utility else "data_types"] += 1
        if len(rec["top"]) < 5:
            rec["top"].append({"entity": e, "kind": "utility" if e in utility else "data", "used_by": len(users_of[e])})
    art_users = defaultdict(list)   # artifact level: in-repo library use is an in-process dependency
    for a in arts:
        for used in a["uses_in_repo"]:
            art_users[used].append(f"{a['id']} uses {used}")

    out = []
    for u in sorted(units, key=lambda x: (x["level"] != "artifact", x["id"])):
        if u["level"] == "artifact":
            a = art_by_id[u["id"]]
            users = art_users.get(u["id"], [])
            c_sig = {"pass": not users, "check": "not used in-process by another in-repo artifact",
                     "in_process_users": users}
            size = {"files": a["files"], "loc": a["loc"]}
        else:
            rec = inbound.get(u["id"], {"data": 0, "utility": 0, "behaviour": 0, "behaviour_examples": []})
            c_sig = {"pass": rec["behaviour"] == 0,
                     "check": "inbound edges only to data-only types (or stateless shared utilities)",
                     "inbound_data_only_edges": rec["data"], "inbound_utility_edges": rec["utility"],
                     "inbound_behaviour_edges": rec["behaviour"], "examples": rec["behaviour_examples"],
                     "isolated": rec["data"] + rec["utility"] + rec["behaviour"] == 0}
            ids = members[u["id"]]
            size = {"files": len(ids), "loc": sum((classes.get(i) or ts_files.get(i))["loc"] for i in ids)}
            c_sig["shared_code_provided"] = dict(shared[u["id"]]) if u["id"] in shared else None
        ev_a, ev_b = sorted(set(a_ev.get(u["id"], []))), sorted(set(b_ev.get(u["id"], [])))
        signals = {"A": {"pass": bool(ev_a), "evidence": ev_a}, "B": {"pass": bool(ev_b), "evidence": ev_b},
                   "C": c_sig}
        out.append({**u, "size": size, "signals": signals,
                    "passes": sum(1 for s in signals.values() if s["pass"])})
    stats = {"java_types": len(classes), "java_data_only": sum(1 for c in classes if c in data_only),
             "java_static_utilities": len(utility),
             "shared_entities": sum(1 for e in users_of if len(users_of[e]) >= 2),
             "ts_files": len(ts_files), "ts_data_only": sum(1 for f in ts_files if f in data_only)}
    return out, members, files_of, stats


# ---- framework verification ---------------------------------------------------------------------------

FRAMEWORK_LANGS = {"spring": {"java", "kotlin"}, "ktor": {"kotlin"}, "micronaut": {"java", "kotlin"},
                   "quarkus": {"java", "kotlin"}, "express": {"ts", "js"}, "nestjs": {"ts", "js"},
                   "django": {"python"}, "rails": {"ruby"}, "laravel": {"php"}, "symfony": {"php"},
                   "nextcloud": {"php"}, "dotnet": {"csharp"}, "go": {"go"}}
DEDICATED_SHARE = 0.8   # provisional mapping parameter (not a finding threshold), see the plan


def attach_frameworks(cands: list[dict], files_of: dict[str, list[str]], detected: list[dict]) -> None:
    """Verification only (ADR 0013): which framework roles agree with a candidate. Never changes a signal."""
    def inside(prefix: str, files: list[str]) -> bool:
        return any(f == prefix or f.startswith(prefix.rstrip("/") + "/") for f in files)

    for c in cands:
        checks = {}
        files = files_of.get(c["id"], [])
        dirs = sorted({posixpath.dirname(f) for f in files})
        for fw in detected:
            fw_langs = FRAMEWORK_LANGS.get(fw["framework"])
            for r in fw["roles"]:
                if c["level"] == "artifact":
                    if r["kind"] == "switch" or not any(inside(p, files) for p in r["code"]):
                        continue   # switches say nothing about an artifact
                else:
                    if fw_langs and c.get("lang") not in fw_langs:
                        continue   # a Spring profile says nothing about a TypeScript folder
                    own = [p for p in r["code"] if inside(p, files) and
                           any(p.rstrip("/") == d or p.startswith(d + "/") for d in dirs)]
                    dedicated = bool(r["code"]) and len(own) / len(r["code"]) >= DEDICATED_SHARE
                    if not (r["name"].lower() == c["name"].lower() or dedicated):
                        continue
                checks[f"{fw['framework']}:{r['name']}"] = r["kind"] + (" (deployed alone)" if r.get("deployed_alone") else "")
        c["framework"] = dict(sorted(checks.items()))


# ---- variants ---------------------------------------------------------------------------------------

def variants(cands: list[dict], files_of: dict[str, list[str]]) -> dict:
    fw_process = {c["id"] for c in cands if any(v.startswith("process") for v in c.get("framework", {}).values())}
    fw_switch = {c["id"] for c in cands if c.get("framework") and
                 all(v.startswith("switch") for v in c["framework"].values())}
    fsets = {k: set(v) for k, v in files_of.items()}
    out = {}
    for name, need in (("any_one", 1), ("two_of_three", 2), ("all_three", 3)):
        sel = sorted(c["id"] for c in cands if c["passes"] >= need)
        nested = sorted([a, b] for a in sel for b in sel if a != b and fsets[a] and fsets[a] < fsets[b])
        counted = Counter(f for s in sel for f in fsets[s])
        out[name] = {
            "components": sel, "count": len(sel), "nested_pairs": nested,
            "files_counted_more_than_once": sum(1 for v in counted.values() if v > 1),
            "framework_check": {"confirmed_process": sorted(set(sel) & fw_process),
                                "contradicted_switch_only": sorted(set(sel) & fw_switch),
                                "process_not_selected": sorted(fw_process - set(sel))},
        }
    return out


# ---- dev-tool kinds -----------------------------------------------------------------------------------

CONFIG_EXT = (".yml", ".yaml", ".properties", ".toml", ".xml", ".json", ".conf", ".ini")


def _config_text(worktree: Path, f: str) -> str:
    t = deploy.read(worktree, f)
    if f.endswith((".yml", ".yaml", ".properties", ".toml", ".conf", ".ini")):
        return deploy.strip_hash_comments(t)
    if f.endswith(".xml"):
        return re.sub(r"<!--.*?-->", "", t, flags=re.S)
    return t


def mark_services(deployables: dict, arts: list[dict], cands: list[dict], product: list[str], worktree: Path) -> list[dict]:
    """prod_critical: the product depends on the tool (dependency, product config, code module).
    lingering: nothing in the product depends on it. Exporter libraries only 'expose' to a tool."""
    roots = [r for a in arts for r in a["source_roots"] if r != "."]
    configs = [f for f in product if f.endswith(CONFIG_EXT) and not I18N.search(f)
               and any(f.startswith(r + "/") for r in roots)]
    config_text = {}
    out = []
    services = sorted({(s["name"], s["image"], s["dockerfile"] or "") for d in deployables["compose"]
                       for s in d["services"]})
    for name, image, dockerfile in services:
        hit = devtools.match(name, image, posixpath.dirname(dockerfile))
        rec = {"name": name, "image": image, "build": dockerfile, "dev_tool": None}
        if hit:
            pats = devtools.patterns(hit["tool"])
            depends, exposes = [], []
            for a in arts:
                for d in a["external_deps"]:
                    if d["dev_tool"] and d["dev_tool"]["tool"] == hit["tool"]:
                        (exposes if d["dev_tool"]["relation"] == "exposes_to" else depends).append(
                            f"dependency {d['name']} ({a['id']})")
            for f in configs:
                if f not in config_text:
                    config_text[f] = _config_text(worktree, f).lower()
                if any(p.search(config_text[f]) for p in pats):
                    depends.append(f"config {f}")
            for c in cands:
                if c["level"] == "module" and any(p.fullmatch(c["name"].lower()) for p in pats):
                    depends.append(f"code module {c['id']}")
            rec["dev_tool"] = {"tool": hit["tool"], "category": hit["category"],
                               "kind": "prod_critical" if depends else "lingering",
                               "depends_on_evidence": sorted(set(depends))[:8], "exposes_to": sorted(set(exposes))}
        out.append(rec)
    return out


# ---- entry point ------------------------------------------------------------------------------------

def build(cfg: dict, deployables: dict, m: dict, worktree: Path, detected: list[dict] | None = None) -> dict:
    globs = deployables["non_product_globs"]
    product = [f for f in m["files"] if not deploy.non_product(f, globs)]
    arts, owner, unassigned = artifacts(deployables, product, worktree, repo_name=cfg.get("name"))
    cands, members, files_of, stats = candidates(cfg, deployables, arts, owner, m, worktree, product)
    attach_frameworks(cands, files_of, detected or [])
    return {
        "artifacts": arts, "unassigned_product_files": unassigned,
        "deployment_roles": deployment_roles(deployables, arts),
        "external_services": mark_services(deployables, arts, cands, product, worktree),
        "candidates": cands, "data_only_stats": stats,
        "frameworks": [{"framework": fw["framework"], "evidence": fw["evidence"], "roles": len(fw["roles"])}
                       for fw in (detected or [])],
        "variants": variants(cands, files_of),
    }
