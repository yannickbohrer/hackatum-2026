"""Python model (stdlib `ast` + lizard): Python modules as entities, import graph as edges.

Zero external parser dependencies. Resolves both absolute in-repo imports (`import pkg.sub`,
`from pkg.sub import X`) and relative imports (`from . import foo`, `from ..shared import bar`).
Stdlib and third-party packages are black boxes and get no edge.
"""

from __future__ import annotations

import ast
import posixpath
from collections import Counter
from pathlib import Path

import lizard

from . import deploy, model_polyglot

ROOT_MODULE = "(root)"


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


def _decorator_name(node: ast.AST) -> str:
    if isinstance(node, ast.Call):
        node = node.func
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _parse_py(path: str, text: str) -> dict:
    lines = text.splitlines()
    loc = sum(1 for ln in lines if ln.strip() and not ln.strip().startswith("#"))
    try:
        tree = ast.parse(text, filename=path)
    except SyntaxError:
        return {"path": path, "loc": loc, "lines": len(lines), "types": [], "imports": [],
                "ccn_total": 0, "worst_fn": None, "errors": True}

    types = []
    top_funcs = []
    imports = []
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, ast.ClassDef):
            methods = []
            fields = []
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    methods.append({"name": item.name, "start": item.lineno, "end": item.end_lineno or item.lineno,
                                    "constructor": item.name == "__init__",
                                    "static": any(_decorator_name(d) == "staticmethod" for d in item.decorator_list)})
                elif isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                    fields.append(item.target.id)
                elif isinstance(item, ast.Assign):
                    for t in item.targets:
                        if isinstance(t, ast.Name):
                            fields.append(t.id)
            bases = [_decorator_name(b) for b in node.bases]
            anns = [a for a in (_decorator_name(d) for d in node.decorator_list) if a] + [b for b in bases if b]
            types.append({"name": node.name, "kind": "class", "start": node.lineno,
                          "end": node.end_lineno or node.lineno, "methods": methods, "fields": fields,
                          "annotations": anns})
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            top_funcs.append({"name": node.name, "start": node.lineno, "end": node.end_lineno or node.lineno})

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append({"kind": "import", "name": alias.name, "level": 0, "line": node.lineno})
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            names = [a.name for a in node.names]
            imports.append({"kind": "from", "name": mod, "names": names, "level": node.level or 0,
                            "line": node.lineno})

    if not types and top_funcs:
        stem = posixpath.basename(path)[:-3]
        types.append({"name": stem, "kind": "module", "start": top_funcs[0]["start"],
                      "end": top_funcs[-1]["end"], "methods": top_funcs, "fields": [], "annotations": []})

    ccn, worst = _ccn(path, text)
    return {"path": path, "loc": loc, "lines": len(lines), "types": types, "imports": imports,
            "ccn_total": ccn, "worst_fn": worst, "errors": False}


def _module_fqn(path: str, roots: list[str]) -> str:
    rel = path
    for r in roots:
        if r and r != "." and rel.startswith(r + "/"):
            rel = rel[len(r) + 1:]
            break
    if rel.endswith("/__init__.py"):
        rel = rel[:-12]
    elif rel == "__init__.py":
        rel = "__init__"
    elif rel.endswith(".py"):
        rel = rel[:-3]
    return rel.replace("/", ".")


def _group_of(path: str, roots: list[str]) -> str:
    rel = path
    for r in roots:
        if r and r != "." and rel.startswith(r + "/"):
            rel = rel[len(r) + 1:]
            break
    parts = rel.split("/")
    return parts[0] if len(parts) > 1 else ROOT_MODULE


def _parse_py_item(args: tuple[str, str]) -> dict:
    wt_str, f = args
    return _parse_py(f, deploy.read(Path(wt_str), f))


def build(cfg: dict, worktree: Path, files: list[str], np_globs: list[str]) -> dict:
    pcfg = cfg.get("python") or {}
    roots = [r.rstrip("/") for r in (pcfg.get("roots") or ["."])]
    roots.sort(key=lambda r: (-len(r), r))

    py_files = sorted(
        f for f in files
        if f.endswith(".py")
        and not deploy.non_product(f, np_globs)
        and (roots == ["."] or any(r == "." or f.startswith(r + "/") for r in roots))
    )

    classes: dict[str, dict] = {}
    fqn_to_id: dict[str, str] = {}
    pkg_init: dict[str, str] = {}
    parse_errors = 0

    wt_str = str(worktree)
    parsed = model_polyglot.parallel_map(_parse_py_item, [(wt_str, f) for f in py_files])
    for f, e in zip(py_files, parsed):
        if e["errors"]:
            parse_errors += 1
        fqn = _module_fqn(f, roots)
        full_fqn = _module_fqn(f, ["src"] if f.startswith("src/") else ["."])
        cid = f"c:{full_fqn}"
        if cid in classes:
            continue
        stem = posixpath.basename(f)[:-3]
        primary = e["types"][0] if e["types"] else None
        mod = _group_of(f, roots)
        segs = fqn.split(".")
        classes[cid] = {
            "id": cid, "fqn": full_fqn, "name": primary["name"] if primary else stem,
            "file": f, "lang": "python", "module": mod,
            "subpackage": segs[1] if len(segs) > 2 else "",
            "kind": primary["kind"] if primary else "module",
            "annotations": primary["annotations"] if primary else [],
            "request_mapping": [], "profile": None,
            "decl": [primary["start"], primary["end"]] if primary else [1, 1],
            "types": e["types"], "imports": e["imports"], "loc": e["loc"], "lines": e["lines"],
            "ccn_total": e["ccn_total"], "worst_fn": e["worst_fn"], "generated": False,
            "parse_error": e["errors"],
        }
        fqn_to_id[full_fqn] = cid
        fqn_to_id.setdefault(fqn, cid)
        if f.endswith("/__init__.py"):
            pkg_init[full_fqn] = cid
            pkg_init.setdefault(fqn, cid)

    def _resolve(target: str) -> str | None:
        if target in fqn_to_id:
            return fqn_to_id[target]
        if target in pkg_init:
            return pkg_init[target]
        parts = target.split(".")
        while len(parts) > 1:
            parts.pop()
            cand = ".".join(parts)
            if cand in fqn_to_id:
                return fqn_to_id[cand]
        return None

    class_edges: dict[tuple[str, str], int] = {}
    stats = Counter()
    for cid in sorted(classes):
        c = classes[cid]
        is_pkg = c["file"].endswith("/__init__.py")
        cur_pkg = c["fqn"].split(".") if is_pkg else c["fqn"].split(".")[:-1]
        cand: dict[str, int] = {}
        for imp in c["imports"]:
            level = imp.get("level", 0)
            name = imp["name"]
            targets: list[str] = []
            if level > 0:
                base = cur_pkg[: max(0, len(cur_pkg) - (level - 1))]
                prefix = ".".join(base)
                if name:
                    full = f"{prefix}.{name}" if prefix else name
                    targets.append(full)
                    for nm in imp.get("names", []):
                        if nm != "*":
                            targets.append(f"{full}.{nm}")
                else:
                    for nm in imp.get("names", []):
                        if nm != "*":
                            targets.append(f"{prefix}.{nm}" if prefix else nm)
            else:
                if name:
                    targets.append(name)
                    for nm in imp.get("names", []):
                        if nm != "*":
                            targets.append(f"{name}.{nm}")
            for t in targets:
                tgt = _resolve(t)
                if tgt and tgt != cid:
                    stats["resolved"] += 1
                    if tgt not in cand or imp["line"] < cand[tgt]:
                        cand[tgt] = imp["line"]
                    break
        for tgt in sorted(cand):
            class_edges[(cid, tgt)] = cand[tgt]

    return {
        "classes": classes, "class_edges": dict(sorted(class_edges.items())),
        "stats": {"files": len(py_files), "classes": len(classes), "resolved": stats["resolved"],
                  "parse_errors": parse_errors},
    }
