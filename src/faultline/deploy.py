"""Deployable-unit facts (ADR 0011): what gets built, what runs as its own process, in which runtime roles.

Read from the pinned tree, nothing executed:
  build      build manifests: Gradle, Maven, npm, angular.json, Composer, Gemfile, go.mod, .csproj, pyproject
  compose    deployment descriptors: compose services (image, build, extends, command)
Process launch lines (Procfile, Dockerfile CMD/ENTRYPOINT, k8s, systemd, cron) come from
frameworks._common.Ctx.deploy_lines. Framework-specific runtime configuration (e.g. Spring profiles)
lives only in the framework readers, which verify and never act as a generic signal (ADR 0013).

Only facts. Turning them into artifacts / role candidates happens in units.py.
Everything is sorted so the output is byte-stable for a pinned SHA.
"""

from __future__ import annotations

import fnmatch
import json
import posixpath
import re
from collections import defaultdict
from pathlib import Path

import yaml

GRADLE_DEP = re.compile(
    r"""^\s*(implementation|api|runtimeOnly|compileOnly|developmentOnly)\s*\(?\s*["']([^"':\s]+):([^"':\s]+)""", re.M)
GRADLE_PLUGIN = re.compile(r"""(?:\bid\s*\(?\s*["']([\w.\-]+)["']|apply\s+plugin:\s*["']([\w.\-]+)["'])""")
EXECUTABLE_PLUGINS = {"org.springframework.boot", "application", "war"}
JAVA_CONST = re.compile(r"static\s+final\s+String\s+(\w+)\s*=\s*([^;]+);")


# generic non-product defaults (ADR 0010); repos.yaml `non_product` adds repo-specific globs on top
DEFAULT_NON_PRODUCT = [
    "test/*", "tests/*", "*/test/*", "*/tests/*", "*/__tests__/*", "spec/*", "*/spec/*",
    "e2e/*", "*/e2e/*", "cypress/*", "*/cypress/*", "__mocks__/*", "*/__mocks__/*",
    "fixtures/*", "*/fixtures/*", "examples/*", "*/examples/*", "scripts/*",
    ".storybook/*", "*/.storybook/*",
    "*/openapi/*", "openapi/*", "*/generated/*", "generated/*",
    "docs/*", "documentation/*", "build/*", "node_modules/*", "*/node_modules/*",
    "vendor/*", "*/vendor/*", "vendor-bin/*", "*/vendor-bin/*", "3rdparty/*",
    "composer/*", "*/composer/*",
    "*.spec.ts", "*.spec.js", "*.test.ts", "*.test.js", "*.cy.ts", "*.cy.js",
    "*_test.go", "*_test.py", "test_*.py", "*_spec.rb",
    "*.stories.ts", "*.stories.tsx", "*.fixtures.ts", "*test.helpers.ts", "*test-setup.ts", "*test-providers.ts",
    ".github/*", ".gitlab/*", ".idea/*", ".vscode/*", ".husky/*", ".devcontainer/*",
]


# Only production deployment files are evidence (ADR 0013). A deployment descriptor whose file or directory
# name carries one of these tokens is a dev / test / CI / staging setup.
NON_PRODUCTION_TOKENS = {"dev", "develop", "development", "local", "localhost", "test", "tests", "testing", "e2e",
                         "staging", "stage", "playwright", "ci", "migration", "mock", "mocks", "example", "examples",
                         "sample", "samples", "demo", "desktop", "sandbox", "fixture", "fixtures"}
DEPLOY_NAME = re.compile(r"(^|/)(Dockerfile[^/]*|[^/]*\.dockerfile|Procfile[^/]*|[^/]*\.env|\.env[^/]*|"
                         r"[^/]*compose[^/]*\.ya?ml|[^/]*\.ya?ml|[^/]*\.service|[^/]*\.tpl)$", re.I)


def is_deployment_file(path: str) -> bool:
    low = path.lower()
    return bool(DEPLOY_NAME.search(path)) and (
        any(seg in low for seg in ("deploy", "docker", "helm", "k8s", "kubernetes", "charts", "compose"))
        or posixpath.basename(low).startswith(("dockerfile", "procfile")) or low.endswith((".env", ".service")))


def non_production_deployment(path: str) -> bool:
    """A deployment descriptor for a dev / test / CI / staging setup (judged by its file and directory names)."""
    if not is_deployment_file(path):
        return False
    return bool(set(re.findall(r"[a-z0-9]+", path.lower())) & NON_PRODUCTION_TOKENS)


def non_product_globs(cfg: dict) -> list[str]:
    return DEFAULT_NON_PRODUCT + [g for g in cfg.get("non_product", []) if g not in DEFAULT_NON_PRODUCT]


def non_product(path: str, globs: list[str]) -> bool:
    return any(fnmatch.fnmatchcase(path, g) for g in globs) or non_production_deployment(path)


def safe_path(worktree: Path, rel: str) -> Path | None:
    """The file, unless it is (or goes through) a symlink leaving the worktree: repo-only (ADR 0010)."""
    p = worktree / rel
    try:
        real = p.resolve()
        real.relative_to(worktree.resolve())
    except (OSError, ValueError):
        return None
    return p


def read(worktree: Path, rel: str) -> str:
    p = safe_path(worktree, rel)
    return p.read_text(errors="replace") if p is not None and p.is_file() else ""


_read = read


def strip_hash_comments(text: str) -> str:
    """Drop `#` comment lines and trailing `# …` (Dockerfiles, YAML, properties, shell)."""
    return "\n".join(re.sub(r"(^|\s)#.*$", "", line) for line in text.splitlines())


def _strip_gradle_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"(?m)//.*$", "", text)


# ---- build manifests ------------------------------------------------------------------------------

def gradle_units(worktree: Path, files: list[str]) -> list[dict]:
    settings = next((f for f in ("settings.gradle", "settings.gradle.kts") if f in files), None)
    scripts = [f for f in files if f.endswith((".gradle", ".gradle.kts")) and posixpath.basename(f) not in
               ("settings.gradle", "settings.gradle.kts")]
    if not settings and not scripts:
        return []
    root_name, includes = "", []
    if settings:
        s = _strip_gradle_comments(_read(worktree, settings))
        m = re.search(r"""rootProject\.name\s*=\s*["']([^"']+)""", s)
        root_name = m.group(1) if m else ""
        for line in re.findall(r"^\s*include\s*\(?(.+)$", s, re.M):
            includes += [p.lstrip(":").replace(":", "/") for p in re.findall(r"""["']([^"']+)["']""", line)]
    project_dirs = sorted({""} | set(includes))

    def owner(script: str) -> str:
        d = posixpath.dirname(script)
        best = ""
        for p in project_dirs:
            if p and (d == p or d.startswith(p + "/")) and len(p) > len(best):
                best = p
        return best   # scripts in gradle/ (applied from the root build) belong to the root project

    by_project = defaultdict(list)
    for f in sorted(scripts):
        by_project[owner(f)].append(f)
    units = []
    for p in project_dirs:
        plugins, deps = set(), set()
        for f in by_project.get(p, []):
            t = _strip_gradle_comments(_read(worktree, f))
            plugins |= {a or b for a, b in GRADLE_PLUGIN.findall(t)}
            deps |= {f"{g}:{a}" for _, g, a in GRADLE_DEP.findall(t)}
        name = (root_name or "root") if p == "" else p
        units.append({
            "id": f"build:gradle:{name}", "kind": "gradle", "name": name, "root": p,
            "scripts": by_project.get(p, []), "plugins": sorted(plugins),
            "executable": bool(plugins & EXECUTABLE_PLUGINS),
            "packaging": "war" if "war" in plugins else "jar",
            "external_deps": sorted(deps),
        })
    return units


def npm_units(worktree: Path, files: list[str]) -> list[dict]:
    manifests = sorted(f for f in files if posixpath.basename(f) == "package.json" and "node_modules/" not in f)
    pkgs = {}
    for f in manifests:
        try:
            pkgs[f] = json.loads(_read(worktree, f))
        except json.JSONDecodeError:
            continue
    in_repo = {d.get("name") for d in pkgs.values() if d.get("name")}
    units = []
    for f, d in pkgs.items():
        deps = {**d.get("dependencies", {}), **d.get("peerDependencies", {})}
        units.append({
            "id": f"build:npm:{d.get('name') or posixpath.dirname(f) or 'root'}", "kind": "npm",
            "name": d.get("name") or posixpath.dirname(f) or "root", "root": posixpath.dirname(f), "manifest": f,
            "private": bool(d.get("private")),
            "library": any(k in d for k in ("module", "exports", "types")) or ("main" in d and "bin" not in d
                                                                            and not d.get("private")),
            "bin": sorted(d["bin"].values()) if isinstance(d.get("bin"), dict) else ([d["bin"]] if d.get("bin") else []),
            "main": d.get("main") or "",
            "internal_deps": sorted(k for k in deps if k in in_repo),
            "external_deps": sorted(k for k in deps if k not in in_repo),
            "dev_deps": len(d.get("devDependencies", {})),
        })
    return units


def angular_units(worktree: Path, files: list[str]) -> list[dict]:
    units = []
    for f in sorted(x for x in files if posixpath.basename(x) == "angular.json"):
        try:
            projects = json.loads(_read(worktree, f)).get("projects", {})
        except json.JSONDecodeError:
            continue
        base = posixpath.dirname(f)
        for name in sorted(projects):
            p = projects[name]
            units.append({
                "id": f"build:angular:{name}", "kind": "angular", "name": name, "manifest": f,
                "project_type": p.get("projectType", ""),
                "root": posixpath.join(base, p.get("root", "")).rstrip("/"),
                "source_root": posixpath.join(base, p.get("sourceRoot", "")).rstrip("/"),
            })
    return units


def maven_units(worktree: Path, files: list[str]) -> list[dict]:
    units = []
    for f in sorted(x for x in files if posixpath.basename(x) == "pom.xml"):
        t = re.sub(r"<parent>.*?</parent>", "", read(worktree, f), flags=re.S)
        aid = re.search(r"<artifactId>\s*([^<\s]+)", t)
        pack = re.search(r"<packaging>\s*([^<\s]+)", t)
        packaging = pack.group(1) if pack else "jar"
        if packaging == "pom":
            continue   # aggregator / parent
        deps = re.findall(r"<dependency>.*?<groupId>\s*([^<\s]+)\s*</groupId>.*?<artifactId>\s*([^<\s]+)", t, re.S)
        root = posixpath.dirname(f)
        units.append({"id": f"build:maven:{aid.group(1) if aid else root or 'root'}", "kind": "maven",
                      "name": aid.group(1) if aid else root or "root", "root": root, "manifest": f,
                      "executable": packaging == "war" or "spring-boot-maven-plugin" in t or "<mainClass>" in t,
                      "packaging": packaging,
                      "external_deps": sorted({f"{g}:{a}" for g, a in deps})})
    return units


def composer_units(worktree: Path, files: list[str]) -> list[dict]:
    """Composer manifests. Executable: `type: project`, a `bin`, or a PHP web application, i.e. a front
    controller `index.php` next to the manifest (the web server runs it; e.g. Nextcloud, which declares no type)."""
    units = []
    fileset = set(files)
    for f in sorted(x for x in files if posixpath.basename(x) == "composer.json" and "vendor/" not in x):
        try:
            d = json.loads(read(worktree, f))
        except json.JSONDecodeError:
            continue
        root = posixpath.dirname(f)
        units.append({"id": f"build:composer:{d.get('name') or root or 'root'}", "kind": "composer",
                      "name": d.get("name") or root or "root", "root": root, "manifest": f,
                      "executable": d.get("type", "library") == "project" or bool(d.get("bin"))
                                    or posixpath.join(root, "index.php") in fileset,
                      "bin": sorted(d["bin"]) if isinstance(d.get("bin"), list) else [],
                      "external_deps": sorted(k for k in d.get("require", {}) if "/" in k)})
    return units


def gem_units(worktree: Path, files: list[str]) -> list[dict]:
    units = []
    for f in sorted(x for x in files if posixpath.basename(x) == "Gemfile"):
        root = posixpath.dirname(f)
        t = read(worktree, f)
        rack = posixpath.join(root, "config.ru") if root else "config.ru"
        units.append({"id": f"build:gem:{root or 'root'}", "kind": "gem", "name": posixpath.basename(root) or "app",
                      "root": root, "manifest": f, "executable": rack in files,
                      "external_deps": sorted(set(re.findall(r"""^\s*gem\s+["']([^"']+)""", t, re.M)))})
    return units


def go_units(worktree: Path, files: list[str]) -> list[dict]:
    units = []
    for f in sorted(x for x in files if posixpath.basename(x) == "go.mod"):
        t = read(worktree, f)
        mod = re.search(r"^module\s+(\S+)", t, re.M)
        root = posixpath.dirname(f)
        mains = sorted({posixpath.dirname(g) for g in files if g.endswith(".go") and (not root or g.startswith(root + "/"))
                        and re.search(r"^package\s+main\b", read(worktree, g), re.M)})
        units.append({"id": f"build:go:{mod.group(1) if mod else root or 'root'}", "kind": "go",
                      "name": (mod.group(1) if mod else root or "root").split("/")[-1], "root": root, "manifest": f,
                      "executable": bool(mains), "mains": mains,
                      "external_deps": sorted(set(re.findall(r"^\s*(\S+\.\S+/\S+)\s+v", t, re.M)))})
    return units


def dotnet_units(worktree: Path, files: list[str]) -> list[dict]:
    units = []
    for f in sorted(x for x in files if x.endswith(".csproj")):
        t = read(worktree, f)
        sdk = re.search(r'<Project\s+Sdk="([^"]+)"', t)
        out = re.search(r"<OutputType>\s*(\w+)", t)
        exe = (sdk and sdk.group(1) in ("Microsoft.NET.Sdk.Web", "Microsoft.NET.Sdk.Worker")) or (
            out is not None and out.group(1).lower() in ("exe", "winexe"))
        name = posixpath.basename(f)[:-7]
        units.append({"id": f"build:dotnet:{name}", "kind": "dotnet", "name": name, "root": posixpath.dirname(f),
                      "manifest": f, "executable": bool(exe),
                      "external_deps": sorted(set(re.findall(r'<PackageReference\s+Include="([^"]+)"', t)))})
    return units


def python_units(worktree: Path, files: list[str]) -> list[dict]:
    import tomllib
    units = []
    seen_roots: set[str] = set()
    fileset = set(files)
    for f in sorted(x for x in files if posixpath.basename(x) == "pyproject.toml"):
        try:
            d = tomllib.loads(read(worktree, f))
        except tomllib.TOMLDecodeError:
            continue
        root = posixpath.dirname(f)
        seen_roots.add(root)
        proj = d.get("project", {})
        poetry = d.get("tool", {}).get("poetry", {})
        name = proj.get("name") or poetry.get("name") or root or "root"
        scripts = {**proj.get("scripts", {}), **poetry.get("scripts", {})}
        deps = [re.split(r"[ <>=!~;\[]", x, maxsplit=1)[0] for x in proj.get("dependencies", [])]
        deps += [k for k in poetry.get("dependencies", {}) if k != "python"]
        has_entry = bool(scripts) or any(
            (posixpath.join(root, m) if root else m) in fileset
            for m in ("manage.py", "wsgi.py", "asgi.py", "app.py", "main.py")
        ) or bool({"django", "fastapi", "flask", "starlette", "tornado", "aiohttp"} & {x.lower() for x in deps})
        units.append({"id": f"build:python:{name}", "kind": "python", "name": name, "root": root,
                      "manifest": f, "executable": has_entry, "bin": sorted(scripts.values()),
                      "external_deps": sorted(set(deps))})
    # Fallback for Python repos using setup.py / requirements.txt / manage.py without pyproject.toml
    for marker in ("manage.py", "setup.py", "requirements.txt"):
        for f in sorted(x for x in files if posixpath.basename(x) == marker):
            root = posixpath.dirname(f)
            if root in seen_roots:
                continue
            seen_roots.add(root)
            name = posixpath.basename(root) if root else "root"
            units.append({"id": f"build:python:{name}", "kind": "python", "name": name, "root": root,
                          "manifest": f, "executable": marker == "manage.py" or root == "", "bin": [],
                          "external_deps": []})
    return units


# ---- deployment descriptors -----------------------------------------------------------------------

def _as_list(v) -> list:
    return v if isinstance(v, list) else [] if v is None else [v]


def compose_facts(worktree: Path, files: list[str]) -> list[dict]:
    docs = {}
    for f in sorted(x for x in files if x.endswith((".yml", ".yaml"))):
        try:
            d = yaml.safe_load(_read(worktree, f))
        except yaml.YAMLError:
            continue
        if isinstance(d, dict) and isinstance(d.get("services"), dict):
            docs[f] = d

    out = []
    for f, d in docs.items():
        services = []
        for name in sorted(d["services"]):
            s = d["services"][name] or {}
            build = s.get("build")
            ext = s.get("extends") if isinstance(s.get("extends"), dict) else None
            cmd = s.get("command") or s.get("entrypoint") or ""
            ctx = dockerfile = ""
            if build:
                c = build.get("context", ".") if isinstance(build, dict) else str(build)
                ctx = posixpath.normpath(posixpath.join(posixpath.dirname(f), c))
                ctx = "" if ctx == "." else ctx
                df = build.get("dockerfile", "Dockerfile") if isinstance(build, dict) else "Dockerfile"
                dockerfile = posixpath.normpath(posixpath.join(ctx, df)) if ctx else posixpath.normpath(df)
            services.append({
                "name": name, "image": s.get("image") or "",
                "build_context": ctx if build else None, "dockerfile": dockerfile,
                "extends": f"{ext.get('file', posixpath.basename(f))}#{ext.get('service', name)}" if ext else "",
                "command": " ".join(map(str, cmd)) if isinstance(cmd, list) else str(cmd),
            })
        out.append({"file": f, "services": services})
    return out


WORKLOAD_KINDS = {"Deployment", "StatefulSet", "DaemonSet", "Job", "CronJob", "Pod", "ReplicaSet"}


def _detemplate(text: str) -> str:
    """Make a Helm template parseable: drop pure template lines, replace inline {{ … }} by a placeholder."""
    out = []
    for line in text.splitlines():
        if re.fullmatch(r"\s*\{\{-?.*-?\}\}\s*", line):
            continue
        out.append(re.sub(r"\{\{-?.*?-?\}\}", "TPL", line))
    return "\n".join(out)


def _inline_list(v: str) -> list[str]:
    v = v.strip()
    if v.startswith("[") and v.endswith("]"):
        return [x.strip().strip("'\"") for x in re.findall(r'"[^"]*"|\'[^\']*\'|[^,\[\]]+', v[1:-1]) if x.strip()]
    return [v.strip("'\"")] if v else []


def _workloads_by_lines(f: str, text: str) -> list[dict]:
    """Fallback for Helm templates: kind, container name/image/command/args, env name → value."""
    out = []
    for doc in re.split(r"(?m)^---\s*$", text):
        km = re.search(r"(?m)^kind:\s*(\w+)", doc)
        if not km or km.group(1) not in WORKLOAD_KINDS:
            continue
        lines = doc.splitlines()
        containers, cur, env_key, block = [], None, None, None
        for i, line in enumerate(lines):
            mc = re.match(r"^(\s*)containers:\s*$", line)
            if mc:
                block = len(mc.group(1))
                continue
            if block is None:
                continue
            ind = len(line) - len(line.lstrip())
            if line.strip() and ind <= block and not line.lstrip().startswith("-"):
                block = None   # left the containers list
                continue
            m = re.match(r"^\s*-\s+name:\s*(.+)$", line)
            if m and (cur is None or ind <= cur["_ind"]):
                cur = {"name": m.group(1).strip().strip("'\""), "image": "", "command": [], "env": {}, "_ind": ind}
                containers.append(cur)
                continue
            if cur is None:
                continue
            m = re.match(r"^\s*image:\s*(.+)$", line)
            if m:
                cur["image"] = m.group(1).strip().strip("'\"")
            m = re.match(r"^\s*(command|args):\s*(.*)$", line)
            if m:
                cur["command"] += _inline_list(m.group(2))
            m = re.match(r"^\s*-\s+name:\s*(\S+)\s*$", line)
            if m and ind > cur["_ind"]:
                env_key = m.group(1)
                continue
            m = re.match(r"^\s*value:\s*(.*)$", line)
            if m and env_key:
                cur["env"][env_key] = m.group(1).strip().strip("'\"")
                env_key = None
        name = posixpath.basename(posixpath.dirname(f)) + "/" + posixpath.splitext(posixpath.basename(f))[0]
        out.append({"file": f, "kind": km.group(1), "name": name, "containers": [
            {"name": c["name"], "image": c["image"], "command": " ".join(c["command"]),
             "env": dict(sorted(c["env"].items()))} for c in containers]})
    return out


OPEN = re.compile(r"\{\{-?\s*(if|with|range|define)\b")
END = re.compile(r"\{\{-?\s*end\b")


def helm_defines(worktree: Path, files: list[str], chart_dir: str) -> dict[str, list[str]]:
    """Named templates (`define`) of one Helm chart, from its .tpl files: name → body lines."""
    defs: dict[str, list[str]] = {}
    for f in sorted(x for x in files if x.startswith(chart_dir + "/") and x.endswith(".tpl")):
        lines, name, body, depth = read(worktree, f).splitlines(), None, [], 0
        for line in lines:
            m = re.match(r'\{\{-?\s*define\s+"([^"]+)"\s*-?\}\}(.*)$', line)
            if name is None and m:
                rest = m.group(2)
                if END.search(rest):   # one-line define
                    defs[m.group(1)] = [END.split(rest)[0].rstrip("{-").strip()]
                    continue
                name, body, depth = m.group(1), [], 1
                continue
            if name is None:
                continue
            depth += len(OPEN.findall(line)) - len(END.findall(line))
            if depth <= 0:
                defs[name] = body
                name = None
                continue
            body.append(line)
    return defs


def _expand_includes(text: str, defs: dict[str, list[str]], depth: int = 0) -> str:
    if depth > 4 or not defs:
        return text
    out = []
    for line in text.splitlines():
        m = re.match(r'^(\s*)\{\{-?\s*include\s+"([^"]+)"[^}]*?(?:nindent\s+(\d+))?\s*-?\}\}\s*$', line)
        if m and m.group(2) in defs:
            ind = " " * int(m.group(3)) if m.group(3) else m.group(1)
            body = "\n".join(ind + b for b in defs[m.group(2)])
            out.append(_expand_includes(body, defs, depth + 1))
            continue

        def inline(mm):   # inline include: the define's first literal line, if any
            lit = [b.strip() for b in defs.get(mm.group(1), []) if b.strip() and not b.strip().startswith("{{")]
            return lit[0] if lit else "TPL"
        out.append(re.sub(r'\{\{-?\s*include\s+"([^"]+)"[^}]*-?\}\}', inline, line))
    return "\n".join(out)


def _chart_dir(f: str, files: set[str]) -> str | None:
    d = posixpath.dirname(f)
    while d:
        if posixpath.join(d, "Chart.yaml") in files:
            return d
        d = posixpath.dirname(d)
    return None


def k8s_workloads(worktree: Path, files: list[str]) -> list[dict]:
    """Kubernetes / Helm workloads and what their containers run (image, command, args, env names + values).
    Helm named templates (`include`) are expanded from the chart's .tpl files; nothing is rendered or executed."""
    out = []
    fileset, defs_cache = set(files), {}
    for f in sorted(x for x in files if x.endswith((".yml", ".yaml"))):
        text = read(worktree, f)
        chart = _chart_dir(f, fileset)
        if chart:
            if chart not in defs_cache:
                defs_cache[chart] = helm_defines(worktree, files, chart)
            text = _expand_includes(text, defs_cache[chart])
        if not re.search(r"^kind:\s*(" + "|".join(WORKLOAD_KINDS) + r")\b", text, re.M):
            continue
        try:
            docs = list(yaml.safe_load_all(_detemplate(text)))
        except yaml.YAMLError:
            docs = []
        if not any(isinstance(d, dict) and d.get("kind") in WORKLOAD_KINDS for d in docs):
            out += _workloads_by_lines(f, text)   # Helm control flow breaks YAML: read it line by line
            continue
        for d in docs:
            if not isinstance(d, dict) or d.get("kind") not in WORKLOAD_KINDS:
                continue
            spec = d.get("spec") or {}
            if d["kind"] == "CronJob":
                spec = ((spec.get("jobTemplate") or {}).get("spec") or {})
            pod = (spec.get("template") or {}).get("spec") or (spec if d["kind"] == "Pod" else {})
            name = (d.get("metadata") or {}).get("name") or ""
            if "TPL" in str(name) or not name:
                name = posixpath.basename(posixpath.dirname(f)) + "/" + posixpath.splitext(posixpath.basename(f))[0]
            containers = []
            for c in (pod.get("containers") or []):
                if not isinstance(c, dict):
                    continue
                cmd = [str(x) for x in (c.get("command") or []) + (c.get("args") or [])]
                env = {e["name"]: str(e.get("value", "")) for e in (c.get("env") or [])
                       if isinstance(e, dict) and "name" in e and "value" in e}
                containers.append({"name": str(c.get("name", "")), "image": str(c.get("image", "")),
                                   "command": " ".join(cmd), "env": dict(sorted(env.items()))})
            out.append({"file": f, "kind": d["kind"], "name": str(name), "containers": containers})
    return sorted(out, key=lambda w: (w["file"], w["name"]))


# ---- entry point ----------------------------------------------------------------------------------

def _is_template_unit(u: dict) -> bool:
    """Build manifests inside a `templates/` folder or with template placeholders (`${…}`, `{{…}}`) in their
    name are project scaffolds/starter templates, not deployable artifacts of this repo."""
    segs = set(u.get("root", "").lower().split("/"))
    name = u.get("name", "")
    return bool(segs & {"template", "templates", "scaffold", "scaffolds", "archetype", "archetypes"}) or \
        "${" in name or "{{" in name


def cargo_units(worktree: Path, files: list[str]) -> list[dict]:
    import tomllib
    units = []
    fileset = set(files)
    for f in sorted(x for x in files if posixpath.basename(x) == "Cargo.toml"):
        try:
            d = tomllib.loads(read(worktree, f))
        except tomllib.TOMLDecodeError:
            continue
        pkg = d.get("package")
        if not pkg:
            continue   # virtual workspace manifest
        root = posixpath.dirname(f)
        name = pkg.get("name") or posixpath.basename(root) or "root"
        has_bin = bool(d.get("bin")) or (posixpath.join(root, "src/main.rs") if root else "src/main.rs") in fileset
        deps = sorted((d.get("dependencies") or {}).keys())
        units.append({"id": f"build:cargo:{name}", "kind": "cargo", "name": name, "root": root,
                      "manifest": f, "executable": has_bin, "external_deps": deps})
    return units


def cmake_units(worktree: Path, files: list[str]) -> list[dict]:
    units = []
    for f in sorted(x for x in files if posixpath.basename(x) == "CMakeLists.txt"):
        root = posixpath.dirname(f)
        if root and root.count("/") > 1:
            continue   # keep top-level / module-level CMakeLists, not deep subdir helpers
        t = read(worktree, f)
        pm = re.search(r"project\s*\(\s*([A-Za-z0-9_.-]+)", t, re.I)
        name = pm.group(1) if pm else (posixpath.basename(root) or "root")
        exe = bool(re.search(r"\badd_executable\s*\(", t, re.I))
        units.append({"id": f"build:cmake:{name}", "kind": "cmake", "name": name, "root": root,
                      "manifest": f, "executable": exe, "external_deps": []})
    return units


def swift_units(worktree: Path, files: list[str]) -> list[dict]:
    units = []
    for f in sorted(x for x in files if posixpath.basename(x) == "Package.swift"):
        root = posixpath.dirname(f)
        t = read(worktree, f)
        nm = re.search(r'name\s*:\s*"([^"]+)"', t)
        name = nm.group(1) if nm else (posixpath.basename(root) or "root")
        exe = bool(re.search(r"\.executable(Target)?\s*\(", t))
        units.append({"id": f"build:swift:{name}", "kind": "swift", "name": name, "root": root,
                      "manifest": f, "executable": exe, "external_deps": []})
    return units


def dart_units(worktree: Path, files: list[str]) -> list[dict]:
    units = []
    for f in sorted(x for x in files if posixpath.basename(x) == "pubspec.yaml"):
        root = posixpath.dirname(f)
        t = read(worktree, f)
        nm = re.search(r"^\s*name\s*:\s*([A-Za-z0-9_]+)", t, re.M)
        name = nm.group(1) if nm else (posixpath.basename(root) or "root")
        exe = bool(re.search(r"^\s*flutter\s*:", t, re.M)) or bool(re.search(r"^\s*executables\s*:", t, re.M))
        units.append({"id": f"build:dart:{name}", "kind": "dart", "name": name, "root": root,
                      "manifest": f, "executable": exe, "external_deps": []})
    return units


def discover(cfg: dict, worktree: Path, files: list[str], classes: dict[str, dict] | None = None) -> dict:
    globs = non_product_globs(cfg)
    prod = [f for f in files if not non_product(f, globs)]
    readers = (gradle_units, maven_units, npm_units, angular_units, composer_units, gem_units, go_units,
               dotnet_units, python_units, cargo_units, cmake_units, swift_units, dart_units)
    repo_name = cfg.get("name")
    build_units = []
    for r in readers:
        for u in r(worktree, prod):
            if _is_template_unit(u):
                continue
            if repo_name and u.get("root") == "" and u.get("name") == "root":
                u = {**u, "name": repo_name, "id": f"build:{u['kind']}:{repo_name}"}
            build_units.append(u)
    return {
        "non_product_globs": globs,
        "files": {"total": len(files), "product": len(prod)},
        "build": sorted(build_units, key=lambda u: u["id"]),
        "compose": compose_facts(worktree, prod),
        "k8s": k8s_workloads(worktree, prod),
        "non_production_deployment_files": sorted(f for f in files if non_production_deployment(f)
                                                  and not any(fnmatch.fnmatchcase(f, g) for g in globs)),
    }
