"""JS / TS / Vue frontend files for repos whose frontend lives in many folders (repos.yaml › js), e.g. Nextcloud's
apps/*/src and core/src. Records have the same shape as model.build's TS files and go into `ts_files`.

  js:
    roots: ["apps/*/src", "core/src"]       # directory patterns, `*` = one path segment
    paths: {"~/*": ["*"]}                    # import path aliases (tsconfig `paths` format, relative to the repo)
    modules: [...]                           # optional; defaults to php.modules, so a web file gets the same
                                             # declared module as the server code of its app (apps/<id>)

`.js`/`.mjs`/`.cjs` and `.ts` are parsed with the tree-sitter TS grammars, `.vue` through its `<script>` blocks
(padded, so line numbers stay true to the .vue file). Relative imports and aliases are resolved to repo files;
bare package names are external (black boxes). A `.js` specifier also resolves to the `.ts` file of the same
name (TypeScript's `rewriteRelativeImportExtensions` / bundler style).
"""

from __future__ import annotations

import posixpath
from pathlib import Path

from . import deploy, parse_ts
from .extract import extract_all
from .model_php import ModuleResolver

LANG_BY_EXT = {".ts": "ts", ".js": "js", ".mjs": "js", ".cjs": "js", ".vue": "vue", ".tsx": "tsx", ".jsx": "jsx"}
ASSET_EXT = {".css", ".scss", ".sass", ".less", ".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".json",
             ".txt", ".md", ".html", ".woff", ".woff2", ".ttf", ".wasm"}


def _root_of(path: str, patterns: list[list[str]]) -> str | None:
    parts = path.split("/")
    for segs in patterns:
        if len(parts) > len(segs) and all(s == "*" or s == p for s, p in zip(segs, parts)):
            return "/".join(parts[:len(segs)])
    return None


def resolve(spec: str, from_file: str, aliases: list, files: set[str]) -> str | None:
    tgt = parse_ts.resolve_ts_import(spec, from_file, aliases, files)
    stem = spec.rsplit(".", 1)[0] if spec.endswith((".js", ".mjs", ".ts")) else spec
    if tgt is None and stem != spec:
        tgt = parse_ts.resolve_ts_import(stem, from_file, aliases, files)
    if tgt is None:                        # type-only module: `./types/navigation(.ts)` → navigation.d.ts
        tgt = parse_ts.resolve_ts_import(stem + ".d.ts", from_file, aliases, files)
    return tgt


def build(cfg: dict, worktree: Path, files: list[str], np_globs: list[str]) -> dict:
    jcfg = cfg["js"]
    module_of = ModuleResolver(jcfg.get("modules") or (cfg.get("php") or {}).get("modules", []), worktree)
    patterns = [r.strip("/").split("/") for r in jcfg.get("roots", [])]
    aliases = [(p, list(t)) for p, t in sorted((jcfg.get("paths") or {}).items(), key=lambda kv: (-len(kv[0]), kv[0]))]
    todo = []
    for f in files:
        lang = LANG_BY_EXT.get(posixpath.splitext(f)[1])
        if lang and _root_of(f, patterns) and module_of(f) is not None and not deploy.non_product(f, np_globs):
            todo.append((f, lang))
    extracted = extract_all(worktree, sorted(todo))

    ts_files: dict[str, dict] = {}
    for e in extracted:
        fid = f"f:{e['path']}"
        primary = e["types"][0] if e["types"] else None
        ts_files[fid] = {
            "id": fid, "fqn": e["path"], "name": posixpath.basename(e["path"]), "file": e["path"], "lang": e["lang"],
            "module": module_of(e["path"]), "root": _root_of(e["path"], patterns), "subpackage": "",
            "kind": "file", "annotations": primary["annotations"] if primary else [],
            "request_mapping": [], "decl": [1, min(e["lines"], 40)],
            "types": e["types"], "functions": e["functions"], "imports": e["imports"], "decls": e.get("decls", []),
            "loc": e["loc"], "lines": e["lines"], "ccn_total": e["ccn_total"], "worst_fn": e["worst_fn"],
            "generated": e["generated"], "parse_error": e["errors"],
        }

    from . import model as _model
    in_repo = _model.in_repo_packages(worktree, files)
    pkg_names = sorted(in_repo, key=lambda n: (-len(n), n))

    def _resolve_in_repo(spec: str) -> str | None:
        for pn in pkg_names:
            if spec == pn or spec.startswith(pn + "/"):
                hit = _model.resolve_package_import(spec, pn, in_repo[pn], known)
                if hit:
                    return hit
                d = in_repo[pn]["dir"]
                rest = spec[len(pn) + 1:] if spec.startswith(pn + "/") else "index"
                base = posixpath.normpath(posixpath.join(d, rest)) if d else rest
                for cand in (base, *(base + s for s in (".js", ".ts", ".tsx", ".jsx", ".mjs", "/index.js", "/index.ts"))):
                    if cand in known:
                        return cand
                # Also try `<dir>/src/<rest>` for monorepo packages
                base_src = posixpath.normpath(posixpath.join(d, "src", rest)) if d else f"src/{rest}"
                for cand in (base_src, *(base_src + s for s in (".js", ".ts", ".tsx", ".jsx", ".mjs", "/index.js", "/index.ts"))):
                    if cand in known:
                        return cand
        return None

    known = {f["file"] for f in ts_files.values()}
    stats = {"imports": 0, "resolved": 0, "internal": 0, "templates": 0, "assets": 0}
    edges: dict[tuple[str, str], int] = {}
    prefixes = [p[:-1] if p.endswith("*") else p for p, _ in aliases]
    for fid in sorted(ts_files):
        f = ts_files[fid]
        for imp in f["imports"]:
            stats["imports"] += 1
            spec = imp["name"]
            if posixpath.splitext(spec.split("?")[0])[1].lower() in ASSET_EXT:
                stats["assets"] += 1
                continue                   # stylesheet / image / json import: not code
            if spec.startswith(".") or any(spec.startswith(p) for p in prefixes):
                stats["internal"] += 1
                tgt = resolve(spec, f["file"], aliases, known)
            else:
                tgt = _resolve_in_repo(spec)
                if tgt is None:
                    continue               # external npm package
                stats["internal"] += 1
            if tgt is None:
                continue
            stats["resolved"] += 1
            tid = f"f:{tgt}"
            if tid != fid and (fid, tid) not in edges:
                edges[(fid, tid)] = imp["line"]
    return {"ts_files": ts_files, "ts_edges": dict(sorted(edges.items())), "stats": stats,
            "parse_errors": sum(1 for e in extracted if e["errors"])}
