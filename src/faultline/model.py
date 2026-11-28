"""Module → file → class model with stable IDs built from qualified names."""

from __future__ import annotations

import posixpath
import re
import subprocess
from collections import defaultdict
from pathlib import Path

from . import parse_ts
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
    ts_root = tcfg["root"].rstrip("/") + "/" if tcfg else None
    todo = [(f, "java") for f in files if java_prefix and f.startswith(java_prefix) and f.endswith(".java")]
    if ts_root:
        todo += [(f, "ts") for f in files if f.startswith(ts_root) and f.endswith(".ts")
                 and not f.endswith(".spec.ts")]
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
    ts_files: dict[str, dict] = {}
    edges_ts: dict[tuple[str, str], int] = {}
    ts_stats = {"imports": 0, "resolved": 0, "internal": 0}
    if ts_root:
        aliases = []
        tsconfig = worktree / tcfg.get("tsconfig", "tsconfig.json")
        if tsconfig.exists():
            aliases = parse_ts.load_paths(tsconfig.read_text())
        ts_set = {e["path"] for e in extracted if e["lang"] == "ts"}
        for e in extracted:
            if e["lang"] != "ts":
                continue
            rel = e["path"][len(ts_root):]
            parts = rel.split("/")
            fid = f"f:{e['path']}"
            primary = e["types"][0] if e["types"] else None
            ts_files[fid] = {
                "id": fid, "fqn": rel, "name": posixpath.basename(e["path"]), "file": e["path"], "lang": "ts",
                "module": parts[0] if len(parts) > 1 else ROOT_MODULE, "subpackage": "",
                "kind": "file", "annotations": primary["annotations"] if primary else [],
                "request_mapping": [], "decl": [1, min(e["lines"], 40)],
                "types": e["types"], "functions": e["functions"], "imports": e["imports"], "decls": e.get("decls", []),
                "loc": e["loc"], "lines": e["lines"], "ccn_total": e["ccn_total"], "worst_fn": e["worst_fn"],
                "generated": e["generated"] or "/openapi/" in e["path"], "parse_error": e["errors"],
            }
        for fid in sorted(ts_files):
            f = ts_files[fid]
            for imp in f["imports"]:
                ts_stats["imports"] += 1
                internal = imp["name"].startswith(".") or any(
                    imp["name"].startswith(p[:-1] if p.endswith("*") else p) for p, _ in aliases)
                if not internal:
                    continue
                ts_stats["internal"] += 1
                tgt = parse_ts.resolve_ts_import(imp["name"], f["file"], aliases, ts_set)
                if tgt is None:
                    continue
                ts_stats["resolved"] += 1
                tid = f"f:{tgt}"
                if tid != fid and (fid, tid) not in edges_ts:
                    edges_ts[(fid, tid)] = imp["line"]

    return {
        "classes": classes, "class_edges": class_edges, "ts_files": ts_files, "ts_edges": edges_ts,
        "enforced": sorted(enforced), "java_imports": {"internal": internal_imports, "resolved": resolved},
        "ts_imports": ts_stats, "extracted_counts": {"java": len(java_files), "ts": len(ts_files)},
        "parse_errors": sum(1 for e in extracted if e["errors"]), "files_parsed": len(extracted),
        "files": files,
    }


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
