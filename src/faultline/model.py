"""Module → file → class model with stable IDs built from qualified names."""

from __future__ import annotations

import posixpath
import re
import subprocess
from collections import defaultdict
from pathlib import Path

from . import deploy, parse_html, parse_ts
from .extract import extract_all

ROOT_MODULE = "(root)"
DATA_ANNOTATIONS = {"Entity", "Embeddable", "MappedSuperclass"}


def list_files(git_dir: Path, sha: str) -> list[str]:
    out = subprocess.run(["git", "--git-dir", str(git_dir), "-c", "core.quotepath=off", "ls-tree", "-r",
                          "--name-only", sha], check=True, capture_output=True, text=True).stdout
    return sorted(out.splitlines())


def build(cfg: dict, worktree: Path, git_dir: Path, sha: str) -> dict:
    files = list_files(git_dir, sha)
    jcfg, tcfg = cfg.get("java") or {}, cfg.get("ts")   # both optional: non-JVM repos have neither
    root_pkg = jcfg.get("root_package", "")
    java_prefix = f"{jcfg['main_root']}/{root_pkg.replace('.', '/')}/" if jcfg else None
    ts_roots = ts_root_specs(tcfg)
    np_globs = deploy.non_product_globs(cfg)
    todo = [(f, "java") for f in files if java_prefix and f.startswith(java_prefix) and f.endswith(".java")]

    def ts_root_of(f: str):
        return next((r for r in ts_roots if f.startswith(r["path"] + "/")), None)

    todo += [(f, "ts") for f in files if f.endswith(".ts") and not f.endswith(".spec.ts") and ts_root_of(f)
             and not deploy.non_product(f, np_globs)]
    todo.sort()
    extracted = extract_all(worktree, todo)

    # ---- Java classes --------------------------------------------------------
    def module_of(fqn: str) -> str:
        rest = fqn[len(root_pkg) + 1:].split(".")
        return rest[0] if len(rest) > 1 else ROOT_MODULE

    classes: dict[str, dict] = {}     # id -> class record
    fqn_to_id: dict[str, str] = {}    # any (nested) fqn -> top-level class id
    java_files = [e for e in extracted if e["lang"] == "java"]
    for e in java_files:
        if not e["package"] or not e["package"].startswith(root_pkg):
            continue
        stem = posixpath.basename(e["path"])[:-5]
        fqn = f"{e['package']}.{stem}"
        primary = next((t for t in e["types"] if t["name"] == stem), e["types"][0] if e["types"] else None)
        cid = f"c:{fqn}"
        sub = fqn[len(root_pkg) + 1:].split(".")
        classes[cid] = {
            "id": cid, "fqn": fqn, "name": stem, "file": e["path"], "lang": "java",
            "module": module_of(fqn), "subpackage": sub[1] if len(sub) > 2 else "",
            "kind": primary["kind"] if primary else "unknown",
            "annotations": primary["annotations"] if primary else [],
            "request_mapping": primary["request_mapping"] if primary else [],
            "profile": primary["profile"] if primary else None,
            "decl": [primary["start"], primary["end"]] if primary else [1, 1],
            "types": e["types"], "imports": e["imports"], "loc": e["loc"], "lines": e["lines"],
            "ccn_total": e["ccn_total"], "worst_fn": e["worst_fn"], "generated": e["generated"],
            "parse_error": e["errors"],
        }
        fqn_to_id[fqn] = cid
        for t in e["types"]:
            fqn_to_id.setdefault(f"{e['package']}.{t['name']}", cid)

    def resolve(name: str) -> str | None:
        parts = name.split(".")
        while len(parts) > 1:
            cid = fqn_to_id.get(".".join(parts))
            if cid:
                return cid
            parts.pop()
        return None

    class_edges: dict[tuple[str, str], int] = {}   # (src, tgt) -> first import line
    internal_imports = resolved = 0
    for cid in sorted(classes):
        c = classes[cid]
        for imp in c["imports"]:
            if not imp["name"].startswith(root_pkg + "."):
                continue
            if imp["static"] and not imp["wildcard"]:
                # static member imports (mostly compile-time constants, inlined by javac and
                # invisible to ArchUnit) are not type dependencies; skipped like in the spike
                continue
            internal_imports += 1
            if imp["wildcard"] and not imp["static"]:
                continue   # package import: cannot be resolved to one class
            tgt = fqn_to_id.get(imp["name"]) if imp["static"] else resolve(imp["name"])
            if tgt is None:
                continue
            resolved += 1
            if tgt != cid and (cid, tgt) not in class_edges:
                class_edges[(cid, tgt)] = imp["line"]

    # rule tests (ArchUnit module-access tests) from the test tree
    enforced = set()
    rules = cfg.get("rules", {})
    marker = rules.get("rule_test_marker")
    test_root = jcfg.get("test_root")
    if marker and test_root:
        rx = re.compile(r'getModulePackage\(\)\s*\{\s*return\s+\w+\s*\+\s*"\.(\w+)"')
        for f in files:
            if f.startswith(test_root + "/") and f.endswith(".java"):
                text = (worktree / f).read_text(errors="replace")
                if marker in text:
                    m = rx.search(text)
                    if m:
                        enforced.add(m.group(1))

    # ---- TypeScript files ----------------------------------------------------
    # Several roots (ADR 0010: in-repo libraries are analysed). Module = top-level folder under its root;
    # a root with a `prefix` gets `<prefix>:<folder>` module names so they stay unique, while the main root
    # (no prefix) keeps the plain folder names the rest of the pipeline and the frontend rely on.
    ts_files: dict[str, dict] = {}
    edges_ts: dict[tuple[str, str], int] = {}
    ts_stats = {"imports": 0, "resolved": 0, "internal": 0, "templates": 0}
    if ts_roots:
        aliases = []
        tsconfig = worktree / (tcfg.get("tsconfig", "tsconfig.json") if tcfg else "tsconfig.json")
        if tsconfig.exists():
            aliases = parse_ts.load_paths(tsconfig.read_text())
        ts_set = {e["path"] for e in extracted if e["lang"] == "ts"}
        packages = in_repo_packages(worktree, files)
        fileset = set(files)
        for e in extracted:
            if e["lang"] != "ts":
                continue
            r = ts_root_of(e["path"])
            rel = e["path"][len(r["path"]) + 1:]
            parts = rel.split("/")
            folder = parts[0] if len(parts) > 1 else ROOT_MODULE
            fid = f"f:{e['path']}"
            primary = e["types"][0] if e["types"] else None
            rec = {
                "id": fid, "fqn": rel, "name": posixpath.basename(e["path"]), "file": e["path"], "lang": "ts",
                "module": f"{r['prefix']}:{folder}" if r["prefix"] else folder, "root": r["path"], "subpackage": "",
                "kind": "file", "annotations": primary["annotations"] if primary else [],
                "request_mapping": [], "decl": [1, min(e["lines"], 40)],
                "types": e["types"], "functions": e["functions"], "imports": e["imports"], "decls": e.get("decls", []),
                "loc": e["loc"], "lines": e["lines"], "ccn_total": e["ccn_total"], "worst_fn": e["worst_fn"],
                "generated": e["generated"] or "/openapi/" in e["path"], "parse_error": e["errors"],
            }
            if any("Component" in t.get("annotations", []) for t in e["types"]):
                tpath, inline = parse_html.find_template(e["path"], deploy.read(worktree, e["path"]), fileset)
                html = deploy.read(worktree, tpath) if tpath else inline
                if html:
                    groups = parse_html.template_expressions(html)
                    rec["template"] = tpath or "(inline)"
                    rec["template_groups"] = groups
                    rec["template_members"] = sorted({n for g in groups for n in g})
                    ts_stats["templates"] += 1
            ts_files[fid] = rec
        pkg_names = sorted(packages, key=len, reverse=True)
        for fid in sorted(ts_files):
            f = ts_files[fid]
            for imp in f["imports"]:
                ts_stats["imports"] += 1
                spec = imp["name"]
                pkg = next((n for n in pkg_names if spec == n or spec.startswith(n + "/")), None)
                internal = spec.startswith(".") or pkg is not None or any(
                    spec.startswith(p[:-1] if p.endswith("*") else p) for p, _ in aliases)
                if not internal:
                    continue
                ts_stats["internal"] += 1
                tgt = parse_ts.resolve_ts_import(spec, f["file"], aliases, ts_set)
                if tgt is None and pkg is not None:   # in-repo package: resolve through its `exports`
                    tgt = resolve_package_import(spec, pkg, packages[pkg], ts_set)
                if tgt is None:
                    continue
                ts_stats["resolved"] += 1
                tid = f"f:{tgt}"
                if tid != fid and (fid, tid) not in edges_ts:
                    edges_ts[(fid, tid)] = imp["line"]

    out = {
        "classes": classes, "class_edges": class_edges, "ts_files": ts_files, "ts_edges": edges_ts,
        "enforced": sorted(enforced), "java_imports": {"internal": internal_imports, "resolved": resolved},
        "ts_imports": ts_stats, "extracted_counts": {"java": len(java_files), "ts": len(ts_files)},
        "parse_errors": sum(1 for e in extracted if e["errors"]), "files_parsed": len(extracted),
        "files": files,
    }
    # ---- PHP classes / multi-root JS frontends (repos.yaml › php, js; e.g. Nextcloud) -------------------
    if cfg.get("php"):
        from . import model_php
        php = model_php.build(cfg, worktree, files, np_globs)
        out["classes"].update(php["classes"])
        out["class_edges"] = dict(sorted({**out["class_edges"], **php["class_edges"]}.items()))
        out["php_imports"] = php["stats"]
        out["extracted_counts"]["php"] = php["stats"]["classes"]
        out["parse_errors"] += php["stats"]["parse_errors"]
        out["files_parsed"] += php["stats"]["files"]
    if cfg.get("js"):
        from . import model_js
        js = model_js.build(cfg, worktree, files, np_globs)
        out["ts_files"].update(js["ts_files"])
        out["ts_edges"] = dict(sorted({**out["ts_edges"], **js["ts_edges"]}.items()))
        out["ts_imports"] = {k: out["ts_imports"].get(k, 0) + v for k, v in js["stats"].items()}
        out["extracted_counts"]["ts"] = len(out["ts_files"])
        out["parse_errors"] += js["parse_errors"]
        out["files_parsed"] += len(js["ts_files"])
    if cfg.get("ruby"):   # Rails repo (Phase 5): Ruby classes + Sprockets JS, declared modules = resources
        from . import model_ruby
        model_ruby.merge(out, cfg, worktree, np_globs)
    if cfg.get("python"):
        from . import model_python
        py = model_python.build(cfg, worktree, files, np_globs)
        out["classes"].update(py["classes"])
        out["class_edges"] = dict(sorted({**out["class_edges"], **py["class_edges"]}.items()))
        out["python_imports"] = py["stats"]
        out["extracted_counts"]["python"] = py["stats"]["classes"]
        out["parse_errors"] += py["stats"]["parse_errors"]
        out["files_parsed"] += py["stats"]["files"]
    if cfg.get("go"):
        from . import model_go
        go = model_go.build(cfg, worktree, files, np_globs)
        out["classes"].update(go["classes"])
        out["class_edges"] = dict(sorted({**out["class_edges"], **go["class_edges"]}.items()))
        out["go_imports"] = go["stats"]
        out["extracted_counts"]["go"] = go["stats"]["classes"]
        out["parse_errors"] += go["stats"]["parse_errors"]
        out["files_parsed"] += go["stats"]["files"]
    if cfg.get("polyglot"):
        from . import model_polyglot
        pg = model_polyglot.build(cfg, worktree, files, np_globs)
        out["classes"].update(pg["classes"])
        out["class_edges"] = dict(sorted({**out["class_edges"], **pg["class_edges"]}.items()))
        for lg, cnt in pg["counts"].items():
            out["extracted_counts"][lg] = out["extracted_counts"].get(lg, 0) + cnt
        out["files_parsed"] += pg["files"]
    return out


def ts_root_specs(tcfg: dict | None) -> list[dict]:
    """TS roots from config: `root:` (main root, plain module names) and/or `roots:` entries, each a path
    string or `{path, prefix}`. Longest path first, so nested roots win."""
    if not tcfg:
        return []
    specs = []
    if tcfg.get("root"):
        specs.append({"path": tcfg["root"].rstrip("/"), "prefix": None})
    for r in tcfg.get("roots", []):
        spec = {"path": r.rstrip("/"), "prefix": None} if isinstance(r, str) else \
            {"path": r["path"].rstrip("/"), "prefix": r.get("prefix")}
        if spec["path"] not in {x["path"] for x in specs}:
            specs.append(spec)
    return sorted(specs, key=lambda x: (-len(x["path"]), x["path"]))


def in_repo_packages(worktree: Path, files: list[str]) -> dict[str, dict]:
    """npm packages defined in the repo: name → {"dir", "exports" (subpath → file)}."""
    import json
    out = {}
    for f in sorted(x for x in files if posixpath.basename(x) == "package.json" and "node_modules/" not in x):
        try:
            d = json.loads(deploy.read(worktree, f))
        except ValueError:
            continue
        if not d.get("name"):
            continue
        base = posixpath.dirname(f)
        exports = {}
        ex = d.get("exports")
        if isinstance(ex, str):
            ex = {".": ex}
        for sub, target in (ex or {}).items() if isinstance(ex, dict) else []:
            if isinstance(target, dict):   # conditional exports
                target = next((target[k] for k in ("types", "import", "default", "require") if isinstance(target.get(k), str)),
                              next((v for v in target.values() if isinstance(v, str)), None))
            if isinstance(target, str):
                exports[sub] = posixpath.normpath(posixpath.join(base, target))
        for key in ("module", "main", "types"):
            if "." not in exports and isinstance(d.get(key), str):
                exports["."] = posixpath.normpath(posixpath.join(base, d[key]))
        out[d["name"]] = {"dir": base, "exports": exports}
    return out


def resolve_package_import(spec: str, name: str, pkg: dict, ts_set: set[str]) -> str | None:
    sub = "." if spec == name else "./" + spec[len(name) + 1:]
    candidates = []
    if sub in pkg["exports"]:
        candidates.append(pkg["exports"][sub])
    for key, target in sorted(pkg["exports"].items()):   # wildcard exports "./*"
        if key.endswith("/*") and sub.startswith(key[:-1]):
            candidates.append(target.replace("*", sub[len(key) - 1:]))
    for c in candidates:
        for sfx in ("", ".ts", "/index.ts"):
            if c + sfx in ts_set:
                return c + sfx
    return None


def is_data_class(c: dict) -> bool:
    return (c["lang"] == "java" and (c["kind"] == "record" or bool(DATA_ANNOTATIONS & set(c["annotations"]))
            or c["subpackage"] == "dto" or c["name"].endswith("DTO")))


def module_graph(entities: dict[str, dict], edges: dict[tuple[str, str], int]) -> tuple[list[str], dict]:
    weights: dict[tuple[str, str], int] = defaultdict(int)
    mods = sorted({e["module"] for e in entities.values()})
    for (a, b) in sorted(edges):
        ma, mb = entities[a]["module"], entities[b]["module"]
        if ma != mb:
            weights[(ma, mb)] += 1
    return mods, dict(sorted(weights.items()))
