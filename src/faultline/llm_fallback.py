"""Hybrid LLM structural fallback for repositories not covered by deterministic parsers.

Triggers ONLY when deterministic extraction produces no usable component graph (0 nodes, or < 2 nodes
with 0 edges despite >= 5 product code files — e.g. unsupported languages like Elixir, Scala, Zig,
Haskell, or unconventional layouts).

Calls `llm.cached_complete` (gateway / gemini / deterministic stub, cached by sha256 in
~/.cache/faultline/llm/) to propose artifacts, components (mapped to real directory prefixes), and
cross-component edges. Every path and edge is strictly validated against `git ls-tree` product files;
hallucinated paths and dangling edges are dropped before building a standard `component_map` via
`graphalgo` (layers, SCCs, instability, SDP violations).
"""

from __future__ import annotations

import json
import posixpath
from collections import Counter, defaultdict
from pathlib import Path

from . import deploy, graphalgo, llm, units

PROMPT_VERSION = "structure-fallback/1"

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["artifacts", "components", "edges"],
    "properties": {
        "artifacts": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name", "type", "runtime", "root"],
                "properties": {
                    "name": {"type": "string"},
                    "type": {"type": "string", "enum": ["executable", "library"]},
                    "runtime": {"type": "string", "enum": ["server", "browser", "node", "library"]},
                    "root": {"type": "string"},
                },
            },
        },
        "components": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name", "artifact", "paths"],
                "properties": {
                    "name": {"type": "string"},
                    "artifact": {"type": "string"},
                    "paths": {"type": "array", "items": {"type": "string"}},
                },
            },
        },
        "edges": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["source", "target", "kind", "weight"],
                "properties": {
                    "source": {"type": "string"},
                    "target": {"type": "string"},
                    "kind": {"type": "string", "enum": ["imports", "rest"]},
                    "weight": {"type": "integer", "minimum": 1},
                },
            },
        },
    },
}


def should_trigger(cmap: dict, product_files: list[str]) -> bool:
    """True when deterministic extraction failed to produce a usable component map for a real codebase."""
    nodes = cmap.get("nodes") or []
    edges = cmap.get("edges") or []
    if len(nodes) >= 2:
        return False
    if len(nodes) == 1 and len(edges) > 0:
        return False
    code_files = [f for f in product_files if posixpath.splitext(f)[1].lower() not in (
        ".md", ".txt", ".json", ".yml", ".yaml", ".toml", ".xml", ".png", ".jpg", ".svg", ".ico", ".lock", ""
    )]
    return len(code_files) >= 5


def _repo_digest(repo_name: str, product_files: list[str], worktree: Path) -> dict:
    """Compact deterministic summary of the repo tree & manifests for the LLM prompt."""
    dir_counts: Counter[str] = Counter()
    ext_counts: Counter[str] = Counter()
    for f in product_files:
        parts = f.split("/")
        d = "/".join(parts[:2]) if len(parts) >= 3 else (parts[0] if len(parts) == 2 else ".")
        dir_counts[d] += 1
        ext = posixpath.splitext(f)[1].lower()
        if ext:
            ext_counts[ext] += 1
    manifests = {}
    for f in sorted(product_files):
        base = posixpath.basename(f).lower()
        if base in ("readme.md", "makefile", "dockerfile", "docker-compose.yml", "mix.exs", "build.sbt",
                    "build.zig", "stack.yaml", "package.json", "cargo.toml", "cmakelists.txt", "pyproject.toml"):
            if len(manifests) < 8:
                manifests[f] = deploy.read(worktree, f)[:1200]
    return {
        "repo": repo_name,
        "total_product_files": len(product_files),
        "extensions": [[k, v] for k, v in sorted(ext_counts.items(), key=lambda t: (-t[1], t[0]))[:15]],
        "directories": [[k, v] for k, v in sorted(dir_counts.items(), key=lambda t: (-t[1], t[0]))[:60]],
        "manifests": manifests,
    }


def _stub_structure(payload: dict) -> dict:
    """Deterministic offline fallback when no LLM key is configured: group by top directories."""
    repo = payload["repo"]
    dirs = [d for d, n in payload["directories"] if d != "." and n >= 1][:20]
    if not dirs:
        dirs = ["."]
    return {
        "artifacts": [{"name": repo, "type": "executable", "runtime": "server", "root": "."}],
        "components": [{"name": d, "artifact": repo, "paths": [d]} for d in dirs],
        "edges": [],
    }


def _prompt(digest: dict) -> str:
    return (
        "You are analyzing a software repository whose language or layout was not covered by Faultline's "
        "deterministic parsers. Based ONLY on the real directory tree and manifests below, identify:\n"
        "1. `artifacts`: the top-level deployable units / libraries (name, type, runtime, root dir or '.').\n"
        "2. `components`: cohesive subsystems inside each artifact (name, owning artifact name, list of exact "
        "directory prefixes from `directories` that belong to it). Only use directories that exist in INPUT.\n"
        "3. `edges`: clear architectural dependencies between components (source, target, kind 'imports' or 'rest', "
        "estimated integer weight >= 1). Omit uncertain edges.\n"
        "Return strict JSON matching the schema.\n\n"
        f"INPUT:\n{json.dumps(digest, sort_keys=True)}"
    )


def _match_files(paths: list[str], product_files: list[str]) -> list[str]:
    out = []
    normed = [p.strip("/") for p in paths if isinstance(p, str) and p.strip()]
    for f in product_files:
        for p in normed:
            if p == "." or f == p or f.startswith(p + "/"):
                out.append(f)
                break
    return sorted(set(out))


def build_fallback(repo_name: str, product_files: list[str], worktree: Path) -> tuple[list[dict], dict]:
    """Run (cached) LLM structural discovery and return validated `(artifacts, component_map)`."""
    digest = _repo_digest(repo_name, product_files, worktree)
    stats = llm.Stats()
    raw, _ = llm.cached_complete(
        "structure_fallback", PROMPT_VERSION, _prompt(digest), digest, SCHEMA, stats, _stub_structure
    )

    # ---- strict validation against real product files ----
    raw_arts = raw.get("artifacts") or []
    art_by_name: dict[str, dict] = {}
    for a in raw_arts:
        nm = (a.get("name") or "").strip()
        if not nm or nm in art_by_name:
            continue
        root = (a.get("root") or ".").strip("/") or "."
        art_by_name[nm] = {
            "id": f"art:llm:{nm}", "name": nm, "kind": "llm", "build": [],
            "type": a["type"] if a.get("type") in ("executable", "library") else "executable",
            "runtime": a["runtime"] if a.get("runtime") in ("server", "browser", "node", "library") else "server",
            "root": "" if root == "." else root, "source_roots": [root],
            "files": 0, "loc": 0, "languages": [], "uses_in_repo": [], "bundles": [], "external_deps": [],
        }
    if not art_by_name:
        art_by_name[repo_name] = {
            "id": f"art:llm:{repo_name}", "name": repo_name, "kind": "llm", "build": [],
            "type": "executable", "runtime": "server", "root": "", "source_roots": ["."],
            "files": 0, "loc": 0, "languages": [], "uses_in_repo": [], "bundles": [], "external_deps": [],
        }

    # Validate components: must own >= 1 real product file; each file assigned once
    claimed: set[str] = set()
    comp_files: dict[str, list[str]] = {}
    comp_art: dict[str, str] = {}
    for c in raw.get("components") or []:
        cname = (c.get("name") or "").strip()
        if not cname or f"m:{cname}" in comp_files:
            continue
        matched = [f for f in _match_files(c.get("paths") or [], product_files) if f not in claimed]
        if not matched:
            continue
        aname = c.get("artifact") if c.get("artifact") in art_by_name else next(iter(art_by_name))
        nid = f"m:{cname}"
        comp_files[nid] = matched
        comp_art[nid] = art_by_name[aname]["id"]
        claimed.update(matched)

    if not comp_files:
        # Guarantee non-empty fallback using deterministic top-level directories
        stub = _stub_structure(digest)
        for c in stub["components"]:
            matched = [f for f in _match_files(c["paths"], product_files) if f not in claimed]
            if matched:
                nid = f"m:{c['name']}"
                comp_files[nid] = matched
                comp_art[nid] = next(iter(art_by_name.values()))["id"]
                claimed.update(matched)

    # Populate artifact file & LOC counts from validated components
    loc_cache: dict[str, int] = {}
    for nid, fs in comp_files.items():
        aid = comp_art[nid]
        art = next(a for a in art_by_name.values() if a["id"] == aid)
        art["files"] += len(fs)
        for f in fs:
            if f not in loc_cache:
                loc_cache[f] = sum(1 for ln in deploy.read(worktree, f).splitlines() if ln.strip())
            art["loc"] += loc_cache[f]

    # Validate edges: both endpoints must be valid component IDs, no self-loops
    node_ids = sorted(comp_files)
    name_to_nid = {nid[2:]: nid for nid in node_ids}
    weights: dict[tuple[str, str], int] = {}
    rest_w: dict[tuple[str, str], int] = {}
    for e in raw.get("edges") or []:
        s = name_to_nid.get((e.get("source") or "").strip())
        t = name_to_nid.get((e.get("target") or "").strip())
        w = int(e.get("weight") or 1)
        if not s or not t or s == t or w < 1:
            continue
        if e.get("kind") == "rest":
            rest_w[(s, t)] = rest_w.get((s, t), 0) + w
        else:
            weights[(s, t)] = weights.get((s, t), 0) + w

    # Run the exact same graph algorithms as partition_graph
    cyc = graphalgo.sccs(node_ids, weights)
    scc_of = {n: i for i, s in enumerate(cyc) for n in s}
    largest_by_art: dict[str, int] = {}
    for i, s in enumerate(cyc):
        a = comp_art[s[0]]
        if a not in largest_by_art or len(s) > len(cyc[largest_by_art[a]]):
            largest_by_art[a] = i
    largest = {n for i in largest_by_art.values() for n in cyc[i]}
    _, back = graphalgo.feedback_arc_set(node_ids, weights)
    back_set = set(back)
    layer = graphalgo.layers(node_ids, weights, back)
    instab = graphalgo.instability(node_ids, weights)
    prop_cost = graphalgo.propagation_cost(node_ids, weights)

    fan_in: dict[str, set[str]] = defaultdict(set)
    fan_out: dict[str, set[str]] = defaultdict(set)
    for (a, b) in weights:
        fan_out[a].add(b)
        fan_in[b].add(a)

    out_nodes = []
    for nid in node_ids:
        fs = comp_files[nid]
        loc = sum(loc_cache.get(f, 0) for f in fs)
        out_nodes.append({
            "id": nid, "name": nid[2:], "artifact": comp_art[nid], "lang": "llm",
            "layer": layer[nid], "instability": instab[nid],
            "classes": len(fs), "loc": loc, "files": len(fs), "folders": [[nid[2:], len(fs)]],
            "exposure": 0.0, "fan_in_modules": len(fan_in[nid]), "fan_out_modules": len(fan_out[nid]),
            "boundary_breaks_in": 0, "in_largest_scc": nid in largest, "scc": scc_of.get(nid),
            "has_rule_test": False,
            "back_edge_weight": sum(w for (a, b), w in weights.items() if a == nid and (a, b) in back_set),
            "top_classes": [posixpath.basename(f) for f in fs[:8]],
            "evidence": {},
        })

    sdp_violations = 0
    edges_out = []
    for (a, b), w in sorted(weights.items()):
        is_back = (a, b) in back_set
        is_sdp = instab[a] < instab[b]
        if is_sdp:
            sdp_violations += 1
        flags = (["cycle_edge"] if is_back else []) + (["sdp_violation"] if is_sdp else [])
        edges_out.append([a, b, w, {"back_edge": is_back, "breaks": 0, "sdp_violation": is_sdp,
                                    "flags": flags, "kind": "imports", "data_only": 0, "utility": 0, "behaviour": w}])
    edges_out += [[a, b, n, {"back_edge": False, "breaks": 0, "sdp_violation": False, "flags": [], "kind": "rest"}]
                  for (a, b), n in sorted(rest_w.items())]

    cmap = {
        "source": "llm_fallback",
        "llm_backend": llm.backend(),
        "nodes": out_nodes, "edges": edges_out, "sccs": cyc,
        "feedback_arc_set": [[a, b, weights[(a, b)]] for a, b in back],
        "campaigns": [],
        "entity_node": {f"f:{f}": nid for nid, fs in comp_files.items() for f in fs},
        "counts": {"modules": len(out_nodes), "import_edges": len(weights), "rest_edges": len(rest_w),
                   "largest_scc": max((len(s) for s in cyc), default=0),
                   "largest_scc_by_artifact": {a: len(cyc[i]) for a, i in sorted(largest_by_art.items())},
                   "back_edges": len(back), "cross_module_imports": sum(weights.values()),
                   "sdp_violations": sdp_violations, "propagation_cost": prop_cost, "modularity_q": 0.0,
                   "boundary_breaks": 0},
    }
    valid_arts = sorted((a for a in art_by_name.values() if a["files"] > 0), key=lambda x: x["id"])
    return valid_arts, cmap
