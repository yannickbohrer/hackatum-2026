"""Go model (deterministic parser + lizard): Go files as entities, in-repo package imports as edges.

Zero external parser dependencies. Reads `go.mod` module paths and resolves in-repo imports
(`<module_path>/<pkg>`) to the target package's canonical entry file. Stdlib and third-party
modules are black boxes and get no edge.
"""

from __future__ import annotations

import posixpath
import re
from collections import Counter, defaultdict
from pathlib import Path

import lizard

from . import deploy, model_polyglot

ROOT_MODULE = "(root)"
GO_MOD_RE = re.compile(r"^\s*module\s+(\S+)", re.M)
PKG_RE = re.compile(r"^\s*package\s+([A-Za-z_]\w*)", re.M)
IMPORT_SINGLE = re.compile(r'^\s*import\s+(?:[A-Za-z_.]\w*\s+)?"([^"]+)"', re.M)
IMPORT_BLOCK = re.compile(r"^\s*import\s*\((.*?)\)", re.M | re.S)
IMPORT_LINE = re.compile(r'^\s*(?:[A-Za-z_.]\w*\s+)?"([^"]+)"')
TYPE_RE = re.compile(r"^\s*type\s+([A-Za-z_]\w*)\s+(struct|interface)\b", re.M)
FUNC_RE = re.compile(r"^\s*func\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)\s*\(", re.M)
BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)
LINE_COMMENT = re.compile(r"//[^\n]*")


def _strip_comments_preserve_lines(text: str) -> str:
    text = BLOCK_COMMENT.sub(lambda m: "\n" * m.group(0).count("\n"), text)
    return LINE_COMMENT.sub("", text)


def _ccn(path: str, text: str) -> tuple[int, dict | None]:
    try:
        info = lizard.analyze_file.analyze_source_code(path, text)
    except Exception:
        return 0, None
    total = sum(fn.cyclomatic_complexity for fn in info.function_list)
    worst = max(info.function_list, key=lambda fn: (fn.cyclomatic_complexity, fn.name), default=None)
    w = ({"name": worst.name, "ccn": worst.cyclomatic_complexity, "nloc": worst.nloc,
          "start": worst.start_line, "end": worst.end_line} if worst else None)
    return total, w


def _parse_go(path: str, text: str) -> dict:
    clean = _strip_comments_preserve_lines(text)
    lines = text.splitlines()
    loc = sum(1 for ln in clean.splitlines() if ln.strip())
    pkg_m = PKG_RE.search(clean)
    pkg = pkg_m.group(1) if pkg_m else ""

    imports = []
    for m in IMPORT_SINGLE.finditer(clean):
        line = clean[: m.start()].count("\n") + 1
        imports.append({"name": m.group(1), "line": line})
    for bm in IMPORT_BLOCK.finditer(clean):
        base_line = clean[: bm.start(1)].count("\n") + 1
        for offset, ln in enumerate(bm.group(1).splitlines()):
            im = IMPORT_LINE.match(ln)
            if im:
                imports.append({"name": im.group(1), "line": base_line + offset})

    types = []
    for m in TYPE_RE.finditer(clean):
        ln = clean[: m.start()].count("\n") + 1
        types.append({"name": m.group(1), "kind": m.group(2), "start": ln, "end": ln,
                      "methods": [], "fields": [], "annotations": []})
    funcs = [{"name": m.group(1), "start": clean[: m.start()].count("\n") + 1,
              "end": clean[: m.start()].count("\n") + 1} for m in FUNC_RE.finditer(clean)]
    if not types and funcs:
        stem = posixpath.basename(path)[:-3]
        types.append({"name": stem, "kind": "package", "start": funcs[0]["start"],
                      "end": funcs[-1]["end"], "methods": funcs, "fields": [], "annotations": []})

    ccn, worst = _ccn(path, text)
    return {"path": path, "package": pkg, "loc": loc, "lines": len(lines),
            "types": types, "imports": imports, "ccn_total": ccn, "worst_fn": worst}


def _module_of(rel: str) -> str:
    d = posixpath.dirname(rel)
    if not d:
        return ROOT_MODULE
    parts = d.split("/")
    # Keep 2 levels for standard Go layouts (`cmd/server`, `internal/auth`, `pkg/store`), else 1
    if parts[0] in ("cmd", "internal", "pkg") and len(parts) >= 2:
        return "/".join(parts[:2])
    return parts[0]


def _parse_go_item(args: tuple[str, str]) -> dict:
    wt_str, f = args
    return _parse_go(f, deploy.read(Path(wt_str), f))


def build(cfg: dict, worktree: Path, files: list[str], np_globs: list[str]) -> dict:
    # Discover all go.mod files: root_dir -> module_path
    go_mods: list[tuple[str, str]] = []
    for f in sorted(x for x in files if posixpath.basename(x) == "go.mod" and not deploy.non_product(x, np_globs)):
        m = GO_MOD_RE.search(deploy.read(worktree, f))
        if m:
            go_mods.append((posixpath.dirname(f), m.group(1).rstrip("/")))
    go_mods.sort(key=lambda t: (-len(t[0]), t[0]))

    go_files = sorted(
        f for f in files
        if f.endswith(".go") and not f.endswith("_test.go") and not deploy.non_product(f, np_globs)
    )
    if not go_files:
        return {"classes": {}, "class_edges": {}, "stats": {"files": 0, "classes": 0, "resolved": 0, "parse_errors": 0}}

    classes: dict[str, dict] = {}
    pkg_dir_files: dict[str, list[str]] = defaultdict(list)

    wt_str = str(worktree)
    parsed = model_polyglot.parallel_map(_parse_go_item, [(wt_str, f) for f in go_files])
    for f, e in zip(go_files, parsed):
        root_dir = next((rd for rd, _ in go_mods if not rd or f.startswith(rd + "/")), "")
        rel = f[len(root_dir) + 1:] if root_dir else f
        fqn = rel[:-3]
        cid = f"c:{fqn}"
        stem = posixpath.basename(f)[:-3]
        primary = e["types"][0] if e["types"] else None
        mod = _module_of(rel)
        classes[cid] = {
            "id": cid, "fqn": fqn, "name": primary["name"] if primary else stem,
            "file": f, "lang": "go", "module": mod, "subpackage": e["package"],
            "kind": primary["kind"] if primary else "package",
            "annotations": [], "request_mapping": [], "profile": None,
            "decl": [primary["start"], primary["end"]] if primary else [1, 1],
            "types": e["types"], "imports": e["imports"], "loc": e["loc"], "lines": e["lines"],
            "ccn_total": e["ccn_total"], "worst_fn": e["worst_fn"], "generated": False,
            "parse_error": False,
        }
        pkg_dir_files[posixpath.dirname(f)].append(cid)

    # Canonical target file per package directory (prefer `<dir_basename>.go` or `main.go`, else first sorted)
    pkg_entry: dict[str, str] = {}
    for d, cids in pkg_dir_files.items():
        base = posixpath.basename(d)
        preferred = next((c for c in cids if posixpath.basename(classes[c]["file"]) in (f"{base}.go", "main.go")), cids[0])
        pkg_entry[d] = preferred

    # Map full import path -> package directory
    import_to_dir: dict[str, str] = {}
    for rd, mod_path in go_mods:
        for d in pkg_dir_files:
            if not rd:
                imp_path = f"{mod_path}/{d}" if d else mod_path
            elif d == rd:
                imp_path = mod_path
            elif d.startswith(rd + "/"):
                imp_path = f"{mod_path}/{d[len(rd) + 1:]}"
            else:
                continue
            import_to_dir.setdefault(imp_path, d)

    class_edges: dict[tuple[str, str], int] = {}
    stats = Counter()
    for cid in sorted(classes):
        c = classes[cid]
        src_dir = posixpath.dirname(c["file"])
        cand: dict[str, int] = {}
        for imp in c["imports"]:
            tgt_dir = import_to_dir.get(imp["name"])
            if not tgt_dir or tgt_dir == src_dir:
                continue
            tgt = pkg_entry.get(tgt_dir)
            if tgt and tgt != cid:
                stats["resolved"] += 1
                if tgt not in cand or imp["line"] < cand[tgt]:
                    cand[tgt] = imp["line"]
        for tgt in sorted(cand):
            class_edges[(cid, tgt)] = cand[tgt]

    return {
        "classes": classes, "class_edges": dict(sorted(class_edges.items())),
        "stats": {"files": len(go_files), "classes": len(classes), "resolved": stats["resolved"],
                  "parse_errors": 0},
    }
