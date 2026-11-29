"""Deterministic, config-free source-root and language discovery.

Infers the minimal language root layout needed by `model.build` purely from `git ls-tree` files,
`deploy.discover` build facts, and `units.artifacts` — no `repos.yaml` language config, no architecture
rules, and no LLM calls. Deterministic and byte-identical across runs.
"""

from __future__ import annotations

import posixpath
import re
from collections import Counter, defaultdict
from pathlib import Path

from . import deploy

PACKAGE_RE = re.compile(r"^\s*package\s+([A-Za-z_][\w.]*)\s*;", re.M)
TS_EXTS = (".ts", ".tsx")
JS_EXTS = (".js", ".mjs", ".cjs", ".jsx", ".vue")
WRAPPER_DIRS = {"app", "lib", "src", "source", "sources", "client", "web", "frontend"}


def _java_package(worktree: Path, rel: str) -> str | None:
    text = deploy.read(worktree, rel)
    if not text:
        return None
    # package declaration is always near the top of the file
    m = PACKAGE_RE.search(text[:2048])
    return m.group(1) if m else None


def _dominant_package_prefix(packages: list[str]) -> str:
    """Deepest package prefix shared by >= 80% of Java files (e.g. `de.tum.cit.aet.artemis`)."""
    if not packages:
        return ""
    split = [p.split(".") for p in packages]
    total = len(split)
    prefix: list[str] = []
    depth = 0
    while True:
        counts = Counter(parts[depth] for parts in split if len(parts) > depth)
        if not counts:
            break
        seg, cnt = sorted(counts.items(), key=lambda t: (-t[1], t[0]))[0]
        if cnt / total < 0.80:
            break
        # Don't swallow the sole leaf segment if every file sits directly in that package
        if all(len(parts) <= depth + 1 for parts in split if len(parts) > depth and parts[depth] == seg):
            break
        prefix.append(seg)
        depth += 1
    return ".".join(prefix)


def _java_root_of(path: str, pkg: str) -> str | None:
    """Given `src/main/java/de/tum/Foo.java` and package `de.tum`, return `src/main/java`."""
    d = posixpath.dirname(path)
    pkg_path = pkg.replace(".", "/")
    if d == pkg_path:
        return ""
    if d.endswith("/" + pkg_path):
        return d[: -(len(pkg_path) + 1)]
    return None


def discover_java(worktree: Path, prod_files: list[str], all_files: list[str], artifacts: list[dict]) -> dict:
    java_roots = sorted({
        r.rstrip("/")
        for a in artifacts
        if a.get("kind") in ("gradle", "maven")
        for r in a.get("source_roots", [])
        if r and r != "."
    })
    java_files = [
        f for f in prod_files
        if f.endswith(".java") and (not java_roots or any(f.startswith(r + "/") for r in java_roots))
    ]
    if not java_files:
        java_files = [f for f in prod_files if f.endswith(".java")]
    if not java_files:
        return {}

    pkgs: list[str] = []
    root_counts: Counter[str] = Counter()
    for f in java_files:
        pkg = _java_package(worktree, f)
        if not pkg:
            continue
        pkgs.append(pkg)
        root = _java_root_of(f, pkg)
        if root is not None:
            root_counts[root] += 1
    if not pkgs or not root_counts:
        return {}

    main_root = sorted(root_counts.items(), key=lambda t: (-t[1], len(t[0]), t[0]))[0][0]
    root_pkgs = [
        p for f, p in zip(java_files, pkgs)
        if _java_root_of(f, p) == main_root
    ]
    root_pkg = _dominant_package_prefix(root_pkgs or pkgs)
    if not root_pkg:
        return {}

    out: dict[str, str] = {"main_root": main_root, "root_package": root_pkg}
    test_candidate = main_root.replace("/main/", "/test/") if "/main/" in main_root else "src/test/java"
    if any(f.startswith(test_candidate + "/") for f in all_files):
        out["test_root"] = test_candidate
    return out


def _descend_wrapper(root: str, files: list[str]) -> str:
    """If >= 70% of subdirectory TS files under `root` sit inside a single conventional wrapper dir
    (e.g. `app/` or `lib/`), descend into it so Louvain seeds with the actual feature folders instead of one wrapper."""
    cur = root.rstrip("/")
    for _ in range(2):
        prefix = cur + "/" if cur else ""
        sub_counts: Counter[str] = Counter()
        for f in files:
            if not f.startswith(prefix):
                continue
            rel = f[len(prefix):]
            if "/" in rel:
                sub_counts[rel.split("/", 1)[0]] += 1
        sub_total = sum(sub_counts.values())
        if not sub_total:
            break
        top_dir, cnt = sorted(sub_counts.items(), key=lambda t: (-t[1], t[0]))[0]
        if top_dir in WRAPPER_DIRS and cnt / sub_total >= 0.70:
            cur = f"{cur}/{top_dir}" if cur else top_dir
        else:
            break
    return cur


def discover_ts(prod_files: list[str], all_files: list[str], artifacts: list[dict]) -> dict:
    ts_files = [
        f for f in prod_files
        if f.endswith(TS_EXTS) and not f.endswith((".spec.ts", ".test.ts", ".spec.tsx", ".test.tsx", ".d.ts"))
    ]
    if not ts_files:
        return {}

    # Prefer browser / executable TS artifacts as main `root`, libraries as prefixed `roots`.
    ts_arts = [a for a in artifacts if a.get("kind") in ("angular", "npm")]
    main_root: str | None = None
    extra_roots: list[dict] = []
    seen_paths: set[str] = set()

    # Deterministic order: browser executables first, then other executables, then libraries, then by id
    ordered = sorted(
        ts_arts,
        key=lambda a: (0 if a.get("runtime") == "browser" else 1 if a.get("type") == "executable" else 2, a["id"]),
    )
    for a in ordered:
        for raw_root in a.get("source_roots", []):
            r = raw_root.rstrip("/")
            if not r or r == ".":
                continue
            under = [f for f in ts_files if f.startswith(r + "/")]
            if not under:
                continue
            refined = _descend_wrapper(r, under)
            if refined in seen_paths:
                continue
            seen_paths.add(refined)
            if main_root is None and a.get("type") == "executable":
                main_root = refined
            else:
                # For libraries, include both the descended path (e.g. src/lib) and the parent root if files live there
                extra_roots.append({"path": refined, "prefix": a["name"]})
                if refined != r and r not in seen_paths:
                    seen_paths.add(r)
                    extra_roots.append({"path": r, "prefix": a["name"]})

    if main_root is None and not extra_roots:
        # Fallback: no npm/angular artifact detected; find top-level dirs holding TS files
        top = Counter(f.split("/", 1)[0] for f in ts_files if "/" in f)
        if top:
            best = sorted(top.items(), key=lambda t: (-t[1], t[0]))[0][0]
            main_root = _descend_wrapper(best, [f for f in ts_files if f.startswith(best + "/")])

    if main_root is None and not extra_roots:
        return {}

    out: dict = {}
    if main_root:
        out["root"] = main_root
    if extra_roots:
        out["roots"] = extra_roots
    tsconfigs = sorted(
        (f for f in all_files if posixpath.basename(f) == "tsconfig.json" and "node_modules/" not in f),
        key=lambda f: (f.count("/"), len(f), f),
    )
    if tsconfigs:
        out["tsconfig"] = tsconfigs[0]
    return out


def discover_php(prod_files: list[str]) -> dict:
    php_files = [f for f in prod_files if f.endswith(".php")]
    if not php_files:
        return {}
    top_counts = Counter(f.split("/", 1)[0] for f in php_files if "/" in f)
    roots = sorted(d for d, n in top_counts.items() if n >= 3)
    if not roots:
        roots = sorted(top_counts)
    if not roots:
        return {}
    modules = []
    for r in roots:
        modules.append({"match": f"{r}/*", "module": f"{r}/{{1}}"})
        modules.append({"match": r, "module": r})
    out: dict = {"roots": roots, "modules": modules}
    if any(f.endswith("/appinfo/routes.php") for f in prod_files):
        out["rest"] = "appframework"
        out["rest_app"] = {f"{r}/*": "{1}" for r in roots if r == "apps"} | ({"core": "core"} if "core" in roots else {})
    return out


def discover_ruby(prod_files: list[str]) -> dict:
    rb_files = [f for f in prod_files if f.endswith(".rb")]
    if not rb_files:
        return {}
    has_rails_app = any(f.startswith(("app/models/", "app/controllers/")) for f in rb_files)
    if not has_rails_app:
        return {}
    out: dict = {"app": "app"}
    if any(f.startswith("lib/") for f in rb_files):
        out["lib"] = "lib"
    for js_cand in ("app/assets/javascripts", "app/javascript"):
        if any(f.startswith(js_cand + "/") and f.endswith((".js", ".js.erb")) for f in prod_files):
            out["js_root"] = js_cand
            break
    return out


def discover_js(prod_files: list[str], ts_cfg: dict, php_cfg: dict, ruby_cfg: dict) -> dict:
    """Multi-root JS/TS/Vue frontend (e.g. apps/*/src, core/src) when not already covered by `ts` or `ruby`."""
    if ts_cfg or ruby_cfg:
        return {}
    js_files = [
        f for f in prod_files
        if f.endswith(JS_EXTS + TS_EXTS) and not f.endswith((".spec.js", ".test.js", ".spec.ts", ".test.ts",
                                                             ".min.js", ".d.ts"))
    ]
    if not js_files:
        return {}
    if php_cfg:
        # Match `<top>/*/src` or `<top>/src` patterns where JS/TS/Vue files live alongside PHP roots
        roots: set[str] = set()
        for f in js_files:
            parts = f.split("/")
            if len(parts) >= 4 and parts[2] == "src":
                roots.add(f"{parts[0]}/*/src")
            elif len(parts) >= 3 and parts[1] == "src":
                roots.add(f"{parts[0]}/src")
        if roots:
            return {"roots": sorted(roots), "paths": {"~/*": ["*"]}}
    top = Counter(f.split("/", 1)[0] for f in js_files if "/" in f)
    roots_list = sorted(d for d, n in top.items() if n >= 3) or sorted(top)
    if not roots_list:
        return {}
    modules = [{"match": f"{r}/*", "module": f"{r}/{{1}}"} for r in roots_list]
    modules += [{"match": r, "module": r} for r in roots_list]
    return {"roots": roots_list, "modules": modules}


def discover_python(prod_files: list[str]) -> dict:
    py_files = [f for f in prod_files if f.endswith(".py")]
    if not py_files:
        return {}
    # Prefer `src/` layout if >= 70% of Python files live under `src/`
    in_src = [f for f in py_files if f.startswith("src/")]
    if len(in_src) / len(py_files) >= 0.70:
        # If `src/<single_pkg>/...` holds >= 70% of src files, descend into it so submodules become components
        sub = Counter(f.split("/")[1] for f in in_src if f.count("/") >= 2)
        if sub:
            top, cnt = sorted(sub.items(), key=lambda t: (-t[1], t[0]))[0]
            if cnt / max(1, sum(sub.values())) >= 0.70:
                return {"roots": [f"src/{top}"]}
        return {"roots": ["src"]}
    # Otherwise if a single top-level package dir holds >= 70% of all non-root Python files, descend into it
    sub = Counter(f.split("/")[0] for f in py_files if "/" in f)
    if sub:
        top, cnt = sorted(sub.items(), key=lambda t: (-t[1], t[0]))[0]
        if cnt / max(1, sum(sub.values())) >= 0.70 and any(f.startswith(f"{top}/") and f.count("/") >= 2 for f in py_files):
            return {"roots": [top]}
    return {"roots": ["."]}


def discover_go(prod_files: list[str]) -> dict:
    if any(f.endswith(".go") and not f.endswith("_test.go") for f in prod_files):
        return {"enabled": True}
    return {}


POLYGLOT_EXTS = {
    "csharp": (".cs",),
    "rust": (".rs",),
    "cpp": (".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx"),
    "kotlin": (".kt",),
    "swift": (".swift",),
    "dart": (".dart",),
}


def discover_polyglot(prod_files: list[str]) -> list[str]:
    found = []
    for lang, exts in sorted(POLYGLOT_EXTS.items()):
        if any(f.endswith(exts) for f in prod_files):
            found.append(lang)
    return found


def discover_config(worktree: Path, all_files: list[str], artifacts: list[dict], np_globs: list[str]) -> dict:
    """Deterministically infer language roots for any repository with zero manual config."""
    prod_files = [f for f in all_files if not deploy.non_product(f, np_globs)]
    cfg: dict = {}
    java = discover_java(worktree, prod_files, all_files, artifacts)
    if java:
        cfg["java"] = java
    php = discover_php(prod_files)
    if php:
        cfg["php"] = php
    ruby = discover_ruby(prod_files)
    if ruby:
        cfg["ruby"] = ruby
    py = discover_python(prod_files)
    if py:
        cfg["python"] = py
    go = discover_go(prod_files)
    if go:
        cfg["go"] = go
    poly = discover_polyglot(prod_files)
    if poly:
        cfg["polyglot"] = poly
    # Use model_js when the repo has .vue, .jsx, .tsx, or .js alongside non-Angular layouts (model_js parses
    # .ts, .tsx, .js, .jsx, .mjs, .cjs, and .vue uniformly); keep model.py's TS pipeline for Angular/pure-TS.
    has_angular = any(a.get("kind") == "angular" for a in artifacts)
    has_vue_or_jsx = any(f.endswith((".vue", ".jsx", ".tsx")) for f in prod_files)
    ts = {} if (not has_angular and (has_vue_or_jsx or php)) else discover_ts(prod_files, all_files, artifacts)
    if ts:
        cfg["ts"] = ts
    js = discover_js(prod_files, ts, php, ruby)
    if js:
        cfg["js"] = js
    return cfg
