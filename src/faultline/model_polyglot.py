"""Deterministic import-graph models for C#, Rust, C/C++, Kotlin, Swift, and Dart/Flutter.

Zero external parser dependencies; uses regex/structural extraction for packages/namespaces/imports
and `lizard` for cyclomatic complexity. Produces records in the exact `model.build` `classes` +
`class_edges` shape so `analyze.py`, `components.py`, `report.py`, and `GraphView` handle all 6
languages uniformly.
"""

from __future__ import annotations

import os
import posixpath
import re
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import lizard

from . import deploy

ROOT_MODULE = "(root)"
BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)
LINE_COMMENT = re.compile(r"//[^\n]*")


def available_workers(item_count: int, min_per_worker: int = 32) -> int:
    """Number of worker processes bounded by actually available CPU cores (respecting sched_getaffinity)."""
    try:
        cpus = len(os.sched_getaffinity(0))
    except AttributeError:
        cpus = os.cpu_count() or 1
    if cpus <= 1 or item_count < min_per_worker * 2:
        return 1
    return max(1, min(cpus - 1, item_count // min_per_worker))


def parallel_map(fn, items: list) -> list:
    """Deterministic map: runs in parallel across available cores only when beneficial, preserving input order."""
    w = available_workers(len(items))
    if w <= 1:
        return [fn(x) for x in items]
    chunk = max(8, len(items) // (w * 4))
    with ProcessPoolExecutor(max_workers=w) as ex:
        return list(ex.map(fn, items, chunksize=chunk))

# ---- shared helpers -------------------------------------------------------------------------------

def _strip_c_comments(text: str) -> str:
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


def _loc(clean: str) -> int:
    return sum(1 for ln in clean.splitlines() if ln.strip())


def _dir_module(path: str, skip_prefixes: tuple[str, ...] = ("src", "lib", "Sources", "include", "app")) -> str:
    parts = path.split("/")
    if len(parts) <= 1:
        return ROOT_MODULE
    i = 0
    while i < len(parts) - 2 and parts[i] in skip_prefixes:
        i += 1
    return "/".join(parts[: i + 1]) if i > 0 else parts[0]


def _make_record(cid: str, fqn: str, name: str, path: str, lang: str, mod: str, kind: str,
                 types: list[dict], imports: list[dict], text: str, clean: str, subpackage: str = "") -> dict:
    ccn, worst = _ccn(path, text)
    primary = types[0] if types else None
    return {
        "id": cid, "fqn": fqn, "name": name, "file": path, "lang": lang, "module": mod,
        "subpackage": subpackage, "kind": kind, "annotations": [], "request_mapping": [], "profile": None,
        "decl": [primary["start"], primary["end"]] if primary else [1, 1],
        "types": types, "imports": imports, "loc": _loc(clean), "lines": len(text.splitlines()),
        "ccn_total": ccn, "worst_fn": worst, "generated": False, "parse_error": False,
    }


# ---- C# (.NET) ------------------------------------------------------------------------------------

CS_NS = re.compile(r"^\s*namespace\s+([A-Za-z_][\w.]*)", re.M)
CS_USING = re.compile(r"^\s*(?:global\s+)?using\s+(?:static\s+)?(?:[A-Za-z_]\w*\s*=\s*)?([A-Za-z_][\w.]*)\s*;", re.M)
CS_TYPE = re.compile(r"^\s*(?:public|internal|private|protected|abstract|sealed|static|partial|\s)*"
                     r"\b(class|interface|struct|record|enum)\s+([A-Za-z_]\w*)", re.M)


def build_csharp(worktree: Path, files: list[str], np_globs: list[str]) -> tuple[dict, dict, int]:
    cs_files = sorted(f for f in files if f.endswith(".cs") and not deploy.non_product(f, np_globs))
    if not cs_files:
        return {}, {}, 0
    classes: dict[str, dict] = {}
    ns_entry: dict[str, str] = {}
    for f in cs_files:
        text = deploy.read(worktree, f)
        clean = _strip_c_comments(text)
        ns_m = CS_NS.search(clean)
        ns = ns_m.group(1) if ns_m else ""
        types = [{"name": m.group(2), "kind": m.group(1), "start": clean[: m.start()].count("\n") + 1,
                  "end": clean[: m.start()].count("\n") + 1, "methods": [], "fields": [], "annotations": []}
                 for m in CS_TYPE.finditer(clean)]
        imps = [{"name": m.group(1), "line": clean[: m.start()].count("\n") + 1} for m in CS_USING.finditer(clean)]
        stem = posixpath.basename(f)[:-3]
        name = types[0]["name"] if types else stem
        fqn = f"{ns}.{name}" if ns else f[:-3].replace("/", ".")
        cid = f"c:cs:{fqn}"
        if cid in classes:
            cid = f"c:cs:{f[:-3]}"
        mod = _dir_module(f)
        classes[cid] = _make_record(cid, fqn, name, f, "csharp", mod, types[0]["kind"] if types else "class",
                                    types, imps, text, clean)
        if ns:
            ns_entry.setdefault(ns, cid)

    edges: dict[tuple[str, str], int] = {}
    for cid in sorted(classes):
        c = classes[cid]
        cand: dict[str, int] = {}
        for imp in c["imports"]:
            tgt = ns_entry.get(imp["name"])
            if tgt and tgt != cid and (tgt not in cand or imp["line"] < cand[tgt]):
                cand[tgt] = imp["line"]
        for tgt in sorted(cand):
            edges[(cid, tgt)] = cand[tgt]
    return classes, edges, len(cs_files)


# ---- Rust -----------------------------------------------------------------------------------------

RS_USE = re.compile(r"^\s*(?:pub\s+)?use\s+(crate|super|self)::([A-Za-z_][\w:]*)", re.M)
RS_MOD = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?mod\s+([A-Za-z_]\w*)\s*;", re.M)
RS_TYPE = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(struct|enum|trait)\s+([A-Za-z_]\w*)", re.M)


def build_rust(worktree: Path, files: list[str], np_globs: list[str]) -> tuple[dict, dict, int]:
    rs_files = sorted(f for f in files if f.endswith(".rs") and not deploy.non_product(f, np_globs))
    if not rs_files:
        return {}, {}, 0
    cargo_roots = sorted({posixpath.dirname(f) for f in files if posixpath.basename(f) == "Cargo.toml"
                          and not deploy.non_product(f, np_globs)}, key=lambda r: (-len(r), r))
    classes: dict[str, dict] = {}
    mod_to_id: dict[tuple[str, str], str] = {}   # (crate_root, mod_path) -> cid

    for f in rs_files:
        text = deploy.read(worktree, f)
        clean = _strip_c_comments(text)
        croot = next((r for r in cargo_roots if not r or f.startswith(r + "/")), "")
        rel = f[len(croot) + 1:] if croot else f
        src_rel = rel[4:] if rel.startswith("src/") else rel
        if src_rel.endswith("/mod.rs"):
            mpath = src_rel[:-7].replace("/", "::")
        elif src_rel in ("lib.rs", "main.rs"):
            mpath = ""
        else:
            mpath = src_rel[:-3].replace("/", "::")
        types = [{"name": m.group(2), "kind": m.group(1), "start": clean[: m.start()].count("\n") + 1,
                  "end": clean[: m.start()].count("\n") + 1, "methods": [], "fields": [], "annotations": []}
                 for m in RS_TYPE.finditer(clean)]
        imps = [{"kind": m.group(1), "name": m.group(2), "line": clean[: m.start()].count("\n") + 1}
                for m in RS_USE.finditer(clean)]
        imps += [{"kind": "mod", "name": m.group(1), "line": clean[: m.start()].count("\n") + 1}
                 for m in RS_MOD.finditer(clean)]
        stem = posixpath.basename(f)[:-3]
        cid = f"c:rs:{f[:-3]}"
        mod = _dir_module(f)
        classes[cid] = _make_record(cid, f"{croot}:{mpath or stem}", types[0]["name"] if types else stem,
                                    f, "rust", mod, types[0]["kind"] if types else "module", types, imps, text, clean)
        mod_to_id[(croot, mpath)] = cid

    edges: dict[tuple[str, str], int] = {}
    for cid in sorted(classes):
        c = classes[cid]
        f = c["file"]
        croot = next((r for r in cargo_roots if not r or f.startswith(r + "/")), "")
        rel = f[len(croot) + 1:] if croot else f
        src_rel = rel[4:] if rel.startswith("src/") else rel
        cur_mod = src_rel[:-7].replace("/", "::") if src_rel.endswith("/mod.rs") else \
            ("" if src_rel in ("lib.rs", "main.rs") else src_rel[:-3].replace("/", "::"))
        parent_mod = cur_mod.rsplit("::", 1)[0] if "::" in cur_mod else ""
        cand: dict[str, int] = {}
        for imp in c["imports"]:
            k, nm = imp["kind"], imp["name"]
            if k == "mod":
                target_path = f"{cur_mod}::{nm}" if cur_mod else nm
            elif k == "crate":
                target_path = nm
            elif k == "super":
                target_path = f"{parent_mod}::{nm}" if parent_mod else nm
            else:
                target_path = f"{cur_mod}::{nm}" if cur_mod else nm
            parts = target_path.split("::")
            tgt = None
            while parts:
                tgt = mod_to_id.get((croot, "::".join(parts)))
                if tgt:
                    break
                parts.pop()
            if tgt and tgt != cid and (tgt not in cand or imp["line"] < cand[tgt]):
                cand[tgt] = imp["line"]
        for tgt in sorted(cand):
            edges[(cid, tgt)] = cand[tgt]
    return classes, edges, len(rs_files)


# ---- C / C++ --------------------------------------------------------------------------------------

CPP_EXTS = (".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx")
CPP_INCLUDE = re.compile(r'^\s*#\s*include\s+"([^"]+)"', re.M)
CPP_TYPE = re.compile(r"^\s*(?:class|struct|enum)\s+([A-Za-z_]\w*)", re.M)


def _parse_cpp_file(args: tuple[str, str]) -> dict:
    wt_str, f = args
    text = deploy.read(Path(wt_str), f)
    clean = _strip_c_comments(text)
    types = [{"name": m.group(1), "kind": "class", "start": clean[: m.start()].count("\n") + 1,
              "end": clean[: m.start()].count("\n") + 1, "methods": [], "fields": [], "annotations": []}
             for m in CPP_TYPE.finditer(clean)]
    imps = [{"name": m.group(1), "line": clean[: m.start()].count("\n") + 1} for m in CPP_INCLUDE.finditer(clean)]
    is_hdr = f.endswith((".h", ".hh", ".hpp", ".hxx"))
    ccn, worst = (0, None) if is_hdr else _ccn(f, text)
    primary = types[0] if types else None
    cid = f"c:cpp:{f}"
    return {
        "id": cid, "fqn": f, "name": posixpath.basename(f), "file": f, "lang": "cpp",
        "module": _dir_module(f), "subpackage": "", "kind": "header" if is_hdr else "source",
        "annotations": [], "request_mapping": [], "profile": None,
        "decl": [primary["start"], primary["end"]] if primary else [1, 1],
        "types": types, "imports": imps, "loc": _loc(clean), "lines": len(text.splitlines()),
        "ccn_total": ccn, "worst_fn": worst, "generated": False, "parse_error": False,
    }


def build_cpp(worktree: Path, files: list[str], np_globs: list[str]) -> tuple[dict, dict, int]:
    c_files = sorted(f for f in files if f.endswith(CPP_EXTS) and not deploy.non_product(f, np_globs))
    if not c_files:
        return {}, {}, 0
    file_set = set(c_files)
    by_suffix: dict[str, str] = {}
    for f in c_files:
        by_suffix.setdefault(posixpath.basename(f), f)
        parts = f.split("/")
        if len(parts) >= 2:
            by_suffix.setdefault("/".join(parts[-2:]), f)

    wt_str = str(worktree)
    records = parallel_map(_parse_cpp_file, [(wt_str, f) for f in c_files])
    classes: dict[str, dict] = {rec["id"]: rec for rec in records}

    edges: dict[tuple[str, str], int] = {}
    for cid in sorted(classes):
        c = classes[cid]
        base = posixpath.dirname(c["file"])
        cand: dict[str, int] = {}
        for imp in c["imports"]:
            inc = imp["name"]
            rel = posixpath.normpath(posixpath.join(base, inc))
            tgt_file = rel if rel in file_set else (inc if inc in file_set else by_suffix.get(inc))
            if tgt_file:
                tgt = f"c:cpp:{tgt_file}"
                if tgt != cid and tgt in classes and (tgt not in cand or imp["line"] < cand[tgt]):
                    cand[tgt] = imp["line"]
        for tgt in sorted(cand):
            edges[(cid, tgt)] = cand[tgt]
    return classes, edges, len(c_files)


# ---- Kotlin ---------------------------------------------------------------------------------------

KT_PKG = re.compile(r"^\s*package\s+([A-Za-z_][\w.]*)", re.M)
KT_IMP = re.compile(r"^\s*import\s+([A-Za-z_][\w.*]*)", re.M)
KT_TYPE = re.compile(r"^\s*(?:(?:public|internal|private|open|abstract|sealed|data|enum|annotation|value)\s+)*"
                     r"(class|interface|object)\s+([A-Za-z_]\w*)", re.M)


def build_kotlin(worktree: Path, files: list[str], np_globs: list[str]) -> tuple[dict, dict, int]:
    kt_files = sorted(f for f in files if f.endswith(".kt") and not deploy.non_product(f, np_globs))
    if not kt_files:
        return {}, {}, 0
    classes: dict[str, dict] = {}
    fqn_to_id: dict[str, str] = {}
    pkg_entry: dict[str, str] = {}
    for f in kt_files:
        text = deploy.read(worktree, f)
        clean = _strip_c_comments(text)
        pm = KT_PKG.search(clean)
        pkg = pm.group(1) if pm else ""
        types = [{"name": m.group(2), "kind": m.group(1), "start": clean[: m.start()].count("\n") + 1,
                  "end": clean[: m.start()].count("\n") + 1, "methods": [], "fields": [], "annotations": []}
                 for m in KT_TYPE.finditer(clean)]
        imps = [{"name": m.group(1), "line": clean[: m.start()].count("\n") + 1} for m in KT_IMP.finditer(clean)]
        stem = posixpath.basename(f)[:-3]
        name = types[0]["name"] if types else stem
        fqn = f"{pkg}.{name}" if pkg else f[:-3].replace("/", ".")
        cid = f"c:kt:{fqn}"
        if cid in classes:
            cid = f"c:kt:{f[:-3]}"
        mod = _dir_module(f, skip_prefixes=("src", "main", "kotlin", "java"))
        classes[cid] = _make_record(cid, fqn, name, f, "kotlin", mod, types[0]["kind"] if types else "class",
                                    types, imps, text, clean)
        fqn_to_id[fqn] = cid
        for t in types:
            if pkg:
                fqn_to_id.setdefault(f"{pkg}.{t['name']}", cid)
        if pkg:
            pkg_entry.setdefault(pkg, cid)

    edges: dict[tuple[str, str], int] = {}
    for cid in sorted(classes):
        c = classes[cid]
        cand: dict[str, int] = {}
        for imp in c["imports"]:
            nm = imp["name"].removesuffix(".*")
            tgt = fqn_to_id.get(nm) or pkg_entry.get(nm)
            if not tgt and "." in nm:
                tgt = fqn_to_id.get(nm.rsplit(".", 1)[0]) or pkg_entry.get(nm.rsplit(".", 1)[0])
            if tgt and tgt != cid and (tgt not in cand or imp["line"] < cand[tgt]):
                cand[tgt] = imp["line"]
        for tgt in sorted(cand):
            edges[(cid, tgt)] = cand[tgt]
    return classes, edges, len(kt_files)


# ---- Swift ----------------------------------------------------------------------------------------

SW_IMP = re.compile(r"^\s*(?:@\w+\s+)?import\s+(?:(?:class|struct|enum|protocol|func|var|let|typealias)\s+)?([A-Za-z_]\w*)", re.M)
SW_TYPE = re.compile(r"^\s*(?:(?:public|internal|private|fileprivate|open|final|actor)\s+)*"
                     r"(class|struct|enum|protocol|actor)\s+([A-Za-z_]\w*)", re.M)


def build_swift(worktree: Path, files: list[str], np_globs: list[str]) -> tuple[dict, dict, int]:
    sw_files = sorted(f for f in files if f.endswith(".swift") and not deploy.non_product(f, np_globs))
    if not sw_files:
        return {}, {}, 0
    classes: dict[str, dict] = {}
    target_entry: dict[str, str] = {}
    for f in sw_files:
        text = deploy.read(worktree, f)
        clean = _strip_c_comments(text)
        types = [{"name": m.group(2), "kind": m.group(1), "start": clean[: m.start()].count("\n") + 1,
                  "end": clean[: m.start()].count("\n") + 1, "methods": [], "fields": [], "annotations": []}
                 for m in SW_TYPE.finditer(clean)]
        imps = [{"name": m.group(1), "line": clean[: m.start()].count("\n") + 1} for m in SW_IMP.finditer(clean)]
        stem = posixpath.basename(f)[:-6]
        cid = f"c:swift:{f[:-6]}"
        parts = f.split("/")
        if "Sources" in parts and parts.index("Sources") + 1 < len(parts) - 1:
            target = parts[parts.index("Sources") + 1]
            mod = target
        else:
            mod = _dir_module(f)
            target = mod.split("/")[-1]
        classes[cid] = _make_record(cid, f[:-6], types[0]["name"] if types else stem, f, "swift", mod,
                                    types[0]["kind"] if types else "class", types, imps, text, clean)
        target_entry.setdefault(target, cid)

    edges: dict[tuple[str, str], int] = {}
    for cid in sorted(classes):
        c = classes[cid]
        cand: dict[str, int] = {}
        for imp in c["imports"]:
            tgt = target_entry.get(imp["name"])
            if tgt and tgt != cid and classes[tgt]["module"] != c["module"]:
                if tgt not in cand or imp["line"] < cand[tgt]:
                    cand[tgt] = imp["line"]
        for tgt in sorted(cand):
            edges[(cid, tgt)] = cand[tgt]
    return classes, edges, len(sw_files)


# ---- Dart / Flutter -------------------------------------------------------------------------------

DART_IMP = re.compile(r"""^\s*(?:import|export|part)\s+['"]([^'"]+)['"]""", re.M)
DART_TYPE = re.compile(r"^\s*(?:(?:abstract|base|interface|final|sealed|mixin)\s+)*"
                       r"(class|mixin|enum|extension)\s+([A-Za-z_]\w*)", re.M)
PUBSPEC_NAME = re.compile(r"^\s*name\s*:\s*([A-Za-z0-9_]+)", re.M)


def build_dart(worktree: Path, files: list[str], np_globs: list[str]) -> tuple[dict, dict, int]:
    dart_files = sorted(f for f in files if f.endswith(".dart") and not f.endswith((".g.dart", ".freezed.dart"))
                        and not deploy.non_product(f, np_globs))
    if not dart_files:
        return {}, {}, 0
    pkg_roots: dict[str, str] = {}   # package name -> `<dir>/lib`
    for f in sorted(x for x in files if posixpath.basename(x) == "pubspec.yaml" and not deploy.non_product(x, np_globs)):
        m = PUBSPEC_NAME.search(deploy.read(worktree, f))
        if m:
            base = posixpath.dirname(f)
            pkg_roots[m.group(1)] = posixpath.join(base, "lib") if base else "lib"

    file_set = set(dart_files)
    classes: dict[str, dict] = {}
    for f in dart_files:
        text = deploy.read(worktree, f)
        clean = _strip_c_comments(text)
        types = [{"name": m.group(2), "kind": m.group(1), "start": clean[: m.start()].count("\n") + 1,
                  "end": clean[: m.start()].count("\n") + 1, "methods": [], "fields": [], "annotations": []}
                 for m in DART_TYPE.finditer(clean)]
        imps = [{"name": m.group(1), "line": clean[: m.start()].count("\n") + 1} for m in DART_IMP.finditer(clean)]
        stem = posixpath.basename(f)[:-5]
        cid = f"c:dart:{f[:-5]}"
        mod = _dir_module(f)
        classes[cid] = _make_record(cid, f[:-5], types[0]["name"] if types else stem, f, "dart", mod,
                                    types[0]["kind"] if types else "class", types, imps, text, clean)

    edges: dict[tuple[str, str], int] = {}
    for cid in sorted(classes):
        c = classes[cid]
        base = posixpath.dirname(c["file"])
        cand: dict[str, int] = {}
        for imp in c["imports"]:
            spec = imp["name"]
            tgt_file = None
            if spec.startswith("package:"):
                pkg, _, rest = spec[8:].partition("/")
                if pkg in pkg_roots and rest:
                    cand_f = posixpath.normpath(posixpath.join(pkg_roots[pkg], rest))
                    if cand_f in file_set:
                        tgt_file = cand_f
            elif not spec.startswith("dart:"):
                cand_f = posixpath.normpath(posixpath.join(base, spec))
                if cand_f in file_set:
                    tgt_file = cand_f
            if tgt_file:
                tgt = f"c:dart:{tgt_file[:-5]}"
                if tgt != cid and tgt in classes and (tgt not in cand or imp["line"] < cand[tgt]):
                    cand[tgt] = imp["line"]
        for tgt in sorted(cand):
            edges[(cid, tgt)] = cand[tgt]
    return classes, edges, len(dart_files)


# ---- unified entry point --------------------------------------------------------------------------

BUILDERS = {
    "csharp": build_csharp,
    "rust": build_rust,
    "cpp": build_cpp,
    "kotlin": build_kotlin,
    "swift": build_swift,
    "dart": build_dart,
}


def build(cfg: dict, worktree: Path, files: list[str], np_globs: list[str]) -> dict:
    enabled = cfg.get("polyglot") or []
    classes: dict[str, dict] = {}
    edges: dict[tuple[str, str], int] = {}
    counts: dict[str, int] = {}
    total_files = 0
    for lang in enabled:
        fn = BUILDERS.get(lang)
        if not fn:
            continue
        cls, ed, nf = fn(worktree, files, np_globs)
        if cls:
            classes.update(cls)
            edges.update(ed)
            counts[lang] = len(cls)
            total_files += nf
    return {"classes": classes, "class_edges": dict(sorted(edges.items())),
            "counts": counts, "files": total_files}
