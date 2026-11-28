"""report.json for the web frontend (schema faultline.report/2, see web/src/types.ts), built without an LLM.

analysis.json carries facts only (ADR 0009). The frontend still expects a ranked `findings` list, so this
module builds a MOCK ranking from the facts until the real ranking is designed. Everything mock is marked:

  report["ranking"]          = {"mock": True, "note": "..."}
  report["findings"][i].mock = True      (score = mean of the top-3 per-population max-normalised facts)

LLM parts are retired (`faultline explain`): judgment is null, module_roles are plain fact summaries and the
receipt reports llm_backend "none".

Optional keys beyond web/src/types.ts (forward-compatible; the frontend may ignore them):
  ranking      the mock marker above
  units        analysis.json › units passed through (artifacts, deployment_roles, candidates, variants,
               external_services, data_only_stats, frameworks)
  components   the clustering lens (analysis.json › components: per-artifact clusters and their disagreements
               with the declared modules; ADR 0018). The map itself is analysis.json › module_map.
  findings[].mock, findings[].facts[].evidence
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
import json
from pathlib import Path

from . import jsonio

SCHEMA = "faultline.report/2"
MOCK_NOTE = "placeholder until the ranking is designed (ADR 0009); scores are not a judgment"
MAX_FINDINGS = 50
VIOLATION_FACTS = {"boundary_breaks_in", "boundary_breaks_out", "back_edge_imports", "back_edge_weight"}


def _label(e: dict, k: str, v, modules_by_name: dict[str, dict]) -> str:
    if e["kind"] == "module":
        mname = e["name"]
        n = modules_by_name.get(mname, {}).get("classes", 0)
        return {
            "fan_in_modules": f"{v} other modules import classes of {mname}",
            "fan_out_modules": f"{mname} imports classes of {v} other modules",
            "exposure": f"{round(v * 100)}% of {mname}'s {n} classes are used by other modules",
            "boundary_breaks_in": f"{v} imports from other modules bypass {mname}'s api/domain/dto packages",
            "back_edge_weight": f"{v} imports on upward back-edges out of {mname}",
        }.get(k, f"{k} = {v}")
    ch = (e["evidence"].get("churn") or [{}])[0]
    return {
        "fan_in_modules": f"imported from {v} other modules",
        "fan_out_modules": f"imports from {v} other modules",
        "boundary_breaks_in": f"{v} imports from other modules bypass the api/domain/dto rule into this class",
        "boundary_breaks_out": f"{v} of its imports bypass another module's api/domain/dto packages",
        "back_edge_imports": f"{v} imports lie on upward back-edges of the module graph",
        "churn": f"{ch.get('commits', 0)} commits in the window ({ch.get('fix_commits', 0)} fixes), "
                 f"weighted churn {ch.get('weighted', 0.0)}",
        "complexity": f"cyclomatic complexity {v} in total",
    }.get(k, f"{k} = {v}")


def graph_of(analysis: dict) -> dict:
    """The graph: the system components (Louvain components per artifact, analysis.json › component_map) with
    REST edges. An older analysis without it falls back to the declared module map, then to {} (Java-only
    declared packages)."""
    for key in ("component_map", "module_map"):
        g = analysis.get(key) or {}
        if g.get("nodes"):
            return g
    return {}


def component_entities(analysis: dict) -> dict:
    """Entities on the module map (ADR 0018): classes/files keep their facts and belong to their declared module
    node (web modules carry ` (web)`); module entities get the map's node-level facts (all languages)."""
    g = graph_of(analysis)
    if not g:
        return analysis["entities"]
    comp = g["entity_node"]
    out = {}
    for eid, e in analysis["entities"].items():
        if e["kind"] == "module":
            continue
        c = comp.get(eid)
        if c is None:
            continue
        out[eid] = {**e, "module": c[2:], "modules": [c[2:]]}
    back = defaultdict(list)
    for a, b, w in g["feedback_arc_set"]:
        back[a].append({"edge": [a, b], "weight": w})
    for n in g["nodes"]:
        facts = {k: n[k] for k in ("fan_in_modules", "fan_out_modules", "boundary_breaks_in", "back_edge_weight",
                                   "exposure") if n[k]}
        if not facts:
            continue
        ev = {k: v for k, v in n.get("evidence", {}).items() if k in facts}
        if back[n["id"]]:
            ev["back_edge_weight"] = back[n["id"]]
        out[n["id"]] = {"kind": "module", "name": n["name"], "module": n["name"], "file": None,
                        "modules": [n["name"]], "facts": facts, "evidence": ev}
    return out


def mock_findings(analysis: dict) -> list[dict]:
    """Deterministic placeholder ranking: per population, each fact is divided by its population maximum;
    an entity's mock score is the mean of its three highest normalised facts. Entities need a rule-violation
    fact or at least two non-zero facts to be listed."""
    ents, dims = component_entities(analysis), analysis["fact_dimensions"]
    maxima: dict[tuple[str, str], float] = {}
    for e in ents.values():
        for k, v in e["facts"].items():
            maxima[(e["kind"], k)] = max(maxima.get((e["kind"], k), 0), v)
    modules_by_name = {n["name"]: n for n in graph_of(analysis).get("nodes", [])} or \
        {m["name"]: m for m in analysis["modules"]}
    scored = []
    for eid in sorted(ents):
        e = ents[eid]
        if not (VIOLATION_FACTS & set(e["facts"]) or len(e["facts"]) >= 2):
            continue
        norm = {k: (v / maxima[(e["kind"], k)] if maxima[(e["kind"], k)] else 0.0) for k, v in e["facts"].items()}
        top = sorted(norm.items(), key=lambda t: (-t[1], t[0]))[:3]
        score = round(sum(x for _, x in top) / len(top), 4)
        votes = {}
        for k, _ in top:
            votes[dims[k]] = votes.get(dims[k], 0) + 1
        dim = sorted(votes, key=lambda d: (-votes[d], d != "coupling", d))[0]
        scored.append((score, eid, dim, norm))
    scored.sort(key=lambda t: (-t[0], t[1]))
    out = []
    for rank, (score, eid, dim, norm) in enumerate(scored[:MAX_FINDINGS], 1):
        e = ents[eid]
        out.append({
            "id": "f:" + hashlib.sha1(f"{dim}|{eid}".encode()).hexdigest()[:12],
            "rank": rank, "dimension": dim, "score": score, "convergence": len(e["facts"]), "mock": True,
            "downweight": None,
            "entity": {"id": eid, "kind": e["kind"], "name": e["name"], "module": e["module"], "file": e["file"]},
            "facts": [{"id": k, "dimension": dims[k], "value": e["facts"][k],
                       "label": _label(e, k, e["facts"][k], modules_by_name), "evidence": e["evidence"].get(k, [])}
                      for k in sorted(e["facts"], key=lambda k: (-norm[k], k))],
            "modules": e["modules"],
            "judgment": None,
        })
    return out


# ---- snippets -------------------------------------------------------------------------------------------

def _permalink(github, sha, path, a, b):
    return f"https://github.com/{github}/blob/{sha}/{path}#L{a}-L{b}" if github else None


def snippet_ranges(f: dict, analysis: dict) -> list[tuple[str, int, int, str]]:
    ents = analysis["entities"]
    eid = f["entity"]["id"]
    if eid not in ents or (ents[eid]["kind"] == "module" and graph_of(analysis)):
        # a module-map node: show the most-imported member and imports breaking into it
        g = graph_of(analysis)
        comp = g.get("entity_node", {})
        members = [x for x, c in comp.items() if c == eid and x in ents]
        hot = sorted(members, key=lambda x: (-ents[x]["facts"].get("boundary_breaks_in", 0), x))
        ranges = []
        if hot and ents[hot[0]].get("decl"):
            t = ents[hot[0]]
            ranges.append((t["file"], t["decl"][0], min(t["decl"][1], t["decl"][0] + 39), "member most imported past the module's api"))
            for ev in (t["evidence"].get("boundary_breaks_in") or [])[:4]:
                if "line" in ev and ev.get("file") and comp.get(ev.get("entity")) != eid:
                    ranges.append((ev["file"], max(1, ev["line"] - 2), ev["line"] + 2, "import from another module"))
        return ranges
    e = ents[eid]
    ranges = []
    if e["kind"] == "module":
        tops = (e["evidence"].get("boundary_breaks_in") or [])
        if tops:
            tgt = ents.get(tops[0]["entity"])
            if tgt and tgt.get("decl"):
                a = tgt["decl"][0]
                ranges.append((tgt["file"], a, min(tgt["decl"][1], a + 39), "most imported internal class"))
            targets = {t["entity"] for t in tops}
            seen = 0
            for oid in sorted(ents):
                o = ents[oid]
                hits = [x for x in (o["evidence"].get("boundary_breaks_out") or []) if x.get("entity") in targets]
                if hits and seen < 4:
                    seen += 1
                    ln = hits[0]["line"]
                    ranges.append((o["file"], max(1, ln - 2), ln + 2, "boundary-breaking import"))
        return ranges
    lines = sorted({x["line"] for k in ("boundary_breaks_out", "back_edge_imports")
                    for x in (e["evidence"].get(k) or []) if "line" in x})
    if lines:
        ranges.append((e["file"], max(1, lines[0] - 1), min(lines[-1] + 1, lines[0] + 30), "imports"))
    w = e.get("worst_fn")
    if f["dimension"] == "change_risk" and w:
        ranges.insert(0, (e["file"], w["start"], min(w["end"], w["start"] + 99), f"most complex function {w['name']}"))
    if e.get("decl"):
        ranges.append((e["file"], e["decl"][0], min(e["decl"][1], e["decl"][0] + 59), "declaration"))
    if f["dimension"] != "change_risk" and w:
        ranges.append((e["file"], w["start"], min(w["end"], w["start"] + 59), f"most complex function {w['name']}"))
    return ranges


def snippets(ranges, worktree: Path, sha: str, github, max_lines: int) -> list[dict]:
    from .deploy import read   # repo-only reads (no symlinks out of the worktree)
    out, used, cache = [], 0, {}
    for path, a, b, why in ranges:
        if path not in cache:
            cache[path] = read(worktree, path).splitlines()
        src = cache[path]
        b = min(b, len(src))
        if any(s["file"] == path and not (b < s["start"] or a > s["end"]) for s in out):
            continue
        b = min(b, a + (max_lines - used) - 1)
        if b < a:
            break
        out.append({"id": f"s{len(out) + 1}", "file": path, "start": a, "end": b, "why": why,
                    "permalink": _permalink(github, sha, path, a, b), "code": "\n".join(src[a - 1:b])})
        used += b - a + 1
    return out


# ---- report ---------------------------------------------------------------------------------------------

def build_report(analysis: dict, analysis_sha256: str, run_meta: dict, worktree: Path | None,
                 top_snippets: int = 10, max_lines: int = 150) -> dict:
    c = analysis["counts"]
    findings = mock_findings(analysis)
    if worktree is not None:
        for f in findings[:top_snippets]:
            f["snippets"] = snippets(snippet_ranges(f, analysis), worktree, analysis["repo"]["sha"],
                                     analysis["repo"]["github"], max_lines)
    g = graph_of(analysis)
    if g:   # the module map: declared modules of every language (ADR 0018)
        modules = [{k: n[k] for k in ("id", "name", "layer", "classes", "loc", "exposure", "fan_in_modules",
                                      "fan_out_modules", "boundary_breaks_in", "has_rule_test", "in_largest_scc",
                                      "top_classes")} | {"deployable_unit": n["artifact"], "scc": n["scc"],
                                                         "instability": n.get("instability", 0.0)}
                   for n in g["nodes"]]
        module_edges = g["edges"]
        roles = {n["id"]: f"{n['classes']} {'files' if n.get('lang') in ('ts', 'js') or n['name'].endswith(' (web)') else 'classes'} · "
                          f"{n['loc']} LOC" + (f" · in cycle {n['scc'] + 1}" if n.get("scc") is not None else "")
                 for n in g["nodes"]}
        dsm = {"order": [n["id"] for n in sorted(g["nodes"], key=lambda n: (n["layer"], n["name"]))]}
        campaigns = g["campaigns"]
        gc = g["counts"]
        graph_counts = {"modules": gc["modules"], "module_edges": gc["import_edges"],
                        "largest_scc": gc["largest_scc"], "cross_module_imports": gc["cross_module_imports"],
                        "boundary_breaks": gc["boundary_breaks"], "back_edges": gc["back_edges"],
                        "sdp_violations": gc.get("sdp_violations", 0),
                        "propagation_cost": gc.get("propagation_cost", 0.0),
                        "modularity_q": gc.get("modularity_q", 0.0)}
    else:   # older analysis without clustering: declared packages
        modules = [{k: m[k] for k in ("id", "name", "layer", "classes", "loc", "exposure", "fan_in_modules",
                                      "fan_out_modules", "boundary_breaks_in", "has_rule_test", "in_largest_scc",
                                      "top_classes")} | {"instability": m.get("instability", 0.0)} for m in analysis["modules"]]
        module_edges = analysis["module_edges"]
        roles = {m["id"]: f"{m['classes']} classes · {m['loc']} LOC" for m in analysis["modules"]}
        dsm, campaigns = analysis["dsm"], analysis["campaigns"]
        graph_counts = {k: c.get(k, 0) for k in ("modules", "module_edges", "largest_scc", "cross_module_imports",
                                                 "boundary_breaks", "back_edges", "sdp_violations",
                                                 "propagation_cost", "modularity_q")}
    pc = analysis["parse_coverage"]
    return {
        "schema": SCHEMA,
        "repo": analysis["repo"], "window": analysis["window"], "analysis": {"sha256": analysis_sha256},
        # class_edges counts the import edges of every language (Java + TS), like the map's module facts
        "counts": {k: c[k] for k in ("java_main_files", "java_loc", "ts_files", "ts_loc", "php_classes", "php_loc", "languages")
                   if k in c}
                  | {"class_edges": c["class_edges"] + c.get("ts_edges", 0)}
                  | graph_counts | {"findings": len(findings)},
        "receipt": {"loc": sum(v["loc"] for v in c["languages"].values()) if "languages" in c
                            else c["java_loc"] + c.get("php_loc", 0) + c["ts_loc"], "static_runtime_s": run_meta.get("static_runtime_s"),
                    "llm_backend": "none", "model": "none", "llm_calls": 0, "cache_hits": 0, "cost_eur": 0.0,
                    "citations_verified": "0/0", "judged": 0, "abstained": 0, "dropped": 0,
                    "parse_coverage": {"files": pc["files"], "files_ok": pc["files_ok"]}},
        "modules": modules,
        "module_edges": module_edges,
        "module_roles": roles,
        "dsm": dsm,
        "campaigns": campaigns,
        "foundation": "components" if (analysis.get("component_map") or {}).get("nodes") else "declared_modules",
        "sccs": g.get("sccs", analysis.get("sccs", [])),
        "largest_scc_by_artifact": g.get("counts", {}).get("largest_scc_by_artifact", {}),
        "findings": findings,
        "ranking": {"mock": True, "note": MOCK_NOTE},
        "units": analysis.get("units"),
        "components": analysis.get("components"),
        "features": analysis.get("features"),
        "lens": {k: v for k, v in (analysis.get("lens") or {}).items() if k != "per_artifact"} | {
            "stability": {a["artifact"]: a["stability"] for a in (analysis.get("lens") or {}).get("per_artifact", [])},
            "misplaced": {a["artifact"]: {"total": a["misplaced_total"], "listed": a["misplaced"]}
                          for a in (analysis.get("lens") or {}).get("per_artifact", [])}},
        "lens_findings": lens_findings(analysis, worktree),
    }


def lens_findings(analysis: dict, worktree: Path | None, max_lines: int = 60) -> list[dict]:
    """Lens facts (ADR 0018) as findings for the report: fused and split facts of every clustered artifact, with
    their support and code snippets at the sampled import lines. MOCK order (no ranking designed yet, ADR 0009):
    support first, then behaviour edges between the members, then id."""
    out = []
    for art in (analysis.get("lens") or {}).get("per_artifact", []):
        for kind in ("fused", "split"):
            for f in art.get(kind, []):
                samples = [x for p in f.get("pairs", []) for k in ("samples_a_to_b", "samples_b_to_a")
                           for x in p.get(k, [])][:4]
                out.append({"id": f["id"], "kind": kind, "name": f["name"], "artifact": art["artifact"],
                            "modules": f.get("modules") or [f.get("module")], "support": f["support"],
                            "facts": {k: f[k] for k in ("behaviour_edges_between", "boundary_breaks_between",
                                                        "same_scc", "edges_inside_parts", "edges_between_parts")
                                      if k in f},
                            "detail": f, "mock": True,
                            "_ranges": [(x["file"], max(1, x["line"] - 2), x["line"] + 2,
                                         f"{x['entity']} imports {x['target']}") for x in samples if x.get("file")]})
    out.sort(key=lambda f: (-f["support"], -f["facts"].get("behaviour_edges_between", 0), f["id"]))
    for f in out:
        r = f.pop("_ranges")
        if worktree is not None and r:
            f["snippets"] = snippets(r, worktree, analysis["repo"]["sha"], analysis["repo"]["github"], max_lines)
    return out


def _merge_ranges(intervals: list[tuple[int, int]], total_lines: int, max_lines: int) -> list[list[int]]:
    """Merge overlapping/adjacent 1-based inclusive intervals while staying within max_lines total."""
    clamped = []
    for a, b in intervals:
        a = max(1, min(a, total_lines))
        b = max(a, min(b, total_lines))
        clamped.append((a, b))
    if not clamped:
        return []
    # Respect priority order when truncating to max_lines, then sort merged ranges by start line.
    chosen: list[tuple[int, int]] = []
    used = 0
    for a, b in clamped:
        # Subtract already covered lines
        pieces = [(a, b)]
        for ca, cb in chosen:
            nxt = []
            for pa, pb in pieces:
                if pb < ca or pa > cb:
                    nxt.append((pa, pb))
                else:
                    if pa < ca:
                        nxt.append((pa, ca - 1))
                    if pb > cb:
                        nxt.append((cb + 1, pb))
            pieces = nxt
        for pa, pb in pieces:
            rem = max_lines - used
            if rem <= 0:
                break
            take_b = min(pb, pa + rem - 1)
            chosen.append((pa, take_b))
            used += take_b - pa + 1
        if used >= max_lines:
            break
    chosen.sort()
    merged: list[list[int]] = []
    for a, b in chosen:
        if merged and a <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return merged


def _short_cycle_path(start: str, edges: list) -> list[str]:
    """Shortest directed cycle starting and ending at `start` via deterministic BFS."""
    from collections import deque

    adj: dict[str, list[str]] = defaultdict(list)
    for a_raw, b_raw, _, meta in edges:
        if meta.get("kind") == "rest":
            continue
        a, b = a_raw.removeprefix("m:"), b_raw.removeprefix("m:")
        if a != b:
            adj[a].append(b)
    for k in adj:
        adj[k].sort()
    q = deque([(start, [start])])
    seen = set()
    while q:
        node, path = q.popleft()
        if len(path) > 6:
            continue
        for nxt in adj.get(node, []):
            if nxt == start and len(path) >= 2:
                return path + [start]
            if nxt not in seen:
                seen.add(nxt)
                q.append((nxt, path + [nxt]))
    return []


def _ast_method_spans(path: str, src_bytes: bytes, src_text: str) -> list[dict]:
    """Return AST/lizard method spans sorted by (-ccn, -length, start) for AST-guided slicing."""
    import lizard

    ext = Path(path).suffix.lower()
    ast_methods: list[dict] = []
    if ext == ".java":
        from . import parse_java
        parsed = parse_java.parse(src_bytes)
        for t in parsed.get("types", []):
            for m in t.get("methods", []):
                if isinstance(m, dict) and "start" in m and "end" in m:
                    ast_methods.append({"name": m["name"], "start": m["start"], "end": m["end"], "ccn": 0})
    elif ext in (".ts", ".tsx", ".js", ".jsx", ".vue"):
        from . import parse_ts
        parsed = parse_ts.parse_vue(src_bytes) if ext == ".vue" else parse_ts.parse(src_bytes, jsx=ext in (".tsx", ".js", ".jsx"))
        for t in parsed.get("types", []):
            for m in t.get("methods", []):
                if isinstance(m, dict) and "start" in m and "end" in m:
                    ast_methods.append({"name": m["name"], "start": m["start"], "end": m["end"], "ccn": 0})
        for fn in parsed.get("functions", []):
            if isinstance(fn, dict) and "start" in fn and "end" in fn:
                ast_methods.append({"name": fn["name"], "start": fn["start"], "end": fn["end"], "ccn": 0})
    elif ext == ".php":
        from . import parse_php
        parsed = parse_php.parse(src_bytes)
        for t in parsed.get("types", []):
            for m in t.get("methods", []):
                if isinstance(m, dict) and "start" in m and "end" in m:
                    ast_methods.append({"name": m["name"], "start": m["start"], "end": m["end"], "ccn": 0})
    elif ext == ".rb":
        from . import parse_ruby
        parsed = parse_ruby.parse(src_bytes)
        for t in parsed.get("types", []):
            for m in t.get("methods", []):
                if isinstance(m, dict) and "start" in m and "end" in m:
                    ast_methods.append({"name": m["name"], "start": m["start"], "end": m["end"], "ccn": 0})

    # Enrich with lizard CCN so we pick the top 2 highest-complexity / longest methods
    try:
        info = lizard.analyze_file.analyze_source_code(path, src_text)
        liz_funcs = [
            {"name": f.name.split("::")[-1], "ccn": f.cyclomatic_complexity, "start": f.start_line, "end": f.end_line}
            for f in info.function_list
        ]
    except Exception:
        liz_funcs = []

    if liz_funcs:
        # Match lizard CCN onto AST spans by name + overlapping line range
        for am in ast_methods:
            for lf in liz_funcs:
                if am["name"] == lf["name"] and not (am["end"] < lf["start"] or am["start"] > lf["end"]):
                    am["ccn"] = max(am["ccn"], lf["ccn"])
        for lf in liz_funcs:
            if not any(am["name"] == lf["name"] and not (am["end"] < lf["start"] or am["start"] > lf["end"])
                       for am in ast_methods):
                ast_methods.append(lf)

    ast_methods.sort(key=lambda m: (-m["ccn"], -(m["end"] - m["start"]), m["start"], m["name"]))
    return ast_methods


def _ast_slice_intervals(path: str, src_text: str, e: dict, viol_lines: list[int],
                         max_lines: int) -> tuple[list[list[int]], list[dict]]:
    """Build AST-guided multi-chunk intervals (ADR 0017 / Handoff §2B):
      1. Imports + guaranteed class/module declaration header & fields (never truncated by long import blocks)
      2. Violation lines (±10 lines, or enclosing AST method if inside a body)
      3. Top 1-2 highest-complexity / longest methods
    """
    src = src_text.splitlines()
    total = len(src)
    if total == 0:
        return [], []
    src_bytes = src_text.encode("utf-8", "replace")
    methods = _ast_method_spans(path, src_bytes, src_text)

    raw_intervals: list[tuple[int, int]] = []
    decl = e.get("decl")
    # 1a. Top imports (up to first 45 lines or declaration start)
    imp_end = min(total, (decl[0] - 1) if decl and decl[0] > 1 else 45, 45)
    if imp_end >= 1:
        raw_intervals.append((1, imp_end))
    # 1b. Guaranteed class/module declaration header + injected fields/constructor (even if imports > 85 lines)
    if decl and isinstance(decl[0], int):
        raw_intervals.append((decl[0], min(total, decl[0] + 28)))
    elif imp_end < total:
        raw_intervals.append((1, min(total, 60)))

    # 2. Violation lines: snap to enclosing AST method if inside a method, else ±10 context
    for ln in viol_lines[:6]:
        enclosing = next((m for m in methods if m["start"] <= ln <= m["end"]), None)
        if enclosing and (enclosing["end"] - enclosing["start"] + 1) <= 60:
            raw_intervals.append((enclosing["start"], enclosing["end"]))
        else:
            raw_intervals.append((max(1, ln - 10), min(total, ln + 10)))

    # 3. Top 2 highest-complexity / longest methods
    top_methods: list[dict] = []
    if methods:
        for m in methods:
            if len(top_methods) >= 2:
                break
            if any(not (m["end"] < prev["start"] or m["start"] > prev["end"]) for prev in top_methods):
                continue
            top_methods.append(m)
            raw_intervals.append((m["start"], min(m["end"], m["start"] + 95)))
    elif e.get("worst_fn"):
        wfn = e["worst_fn"]
        if isinstance(wfn.get("start"), int) and isinstance(wfn.get("end"), int):
            top_methods.append(wfn)
            raw_intervals.append((wfn["start"], min(wfn["end"], wfn["start"] + 110)))

    return _merge_ranges(raw_intervals, total, max_lines), top_methods


def build_candidates(analysis: dict, worktree: Path | None, top_n: int = 8, max_lines: int = 300) -> list[dict]:
    """Stage 5 -> Stage 6 candidate payloads (ADR 0017 / docs/llm-judge-handoff.md §2).

    Produces Top `top_n` file-level candidates with:
      - `structural_context`: file_path, stage5_rank, metrics, scc_context, layer_violations, top_callers
      - `slice_text` (1-based line-numbered composite slice ~250-280 lines) + `allowed_ranges` + `snippets`
    """
    from .deploy import read

    findings = mock_findings(analysis)
    ents = analysis["entities"]
    g = graph_of(analysis)
    nodes = g.get("nodes", []) if g else analysis.get("modules", [])
    edges = g.get("edges", []) if g else analysis.get("module_edges", [])
    mod_by_name = {n["name"]: n for n in nodes}
    sha = analysis["repo"]["sha"]
    github = analysis["repo"].get("github")

    candidates = []
    for f in findings:
        if len(candidates) >= top_n:
            break
        eid = f["entity"]["id"]
        path = f["entity"].get("file")
        if not path or eid not in ents:
            continue
        e = ents[eid]
        mname = f["entity"]["module"]
        mod = mod_by_name.get(mname, {})
        ch_ev = (e["evidence"].get("churn") or [{}])[0]
        metrics = {
            "fan_in": e["facts"].get("fan_in_modules", 0),
            "fan_out": e["facts"].get("fan_out_modules", 0),
            "churn_90d": ch_ev.get("commits", 0),
            "fix_commits": ch_ev.get("fix_commits", 0),
            "weighted_churn": ch_ev.get("weighted", 0.0),
            "cyclomatic_complexity": e["facts"].get("complexity", 0),
            "loc": e.get("loc", 0),
            "boundary_breaks_in": e["facts"].get("boundary_breaks_in", 0),
            "boundary_breaks_out": e["facts"].get("boundary_breaks_out", 0),
            "back_edge_imports": e["facts"].get("back_edge_imports", 0),
        }

        cycle_path = _short_cycle_path(mname, edges) if mod.get("in_largest_scc") else []
        cycle_imports = [
            {"symbol": ev.get("entity", ""), "line": ev.get("line"), "edge": ev.get("edge", [])}
            for ev in (e["evidence"].get("back_edge_imports") or [])[:8]
            if isinstance(ev, dict) and "line" in ev
        ]
        scc_context = {
            "in_cycle": bool(mod.get("in_largest_scc")),
            "cycle_path": cycle_path,
            "cycle_imports": cycle_imports,
        }

        layer_violations = []
        for ev in (e["evidence"].get("boundary_breaks_out") or [])[:8]:
            if isinstance(ev, dict) and "line" in ev:
                layer_violations.append({"kind": "boundary_break", "target": ev.get("entity", ""), "line": ev["line"]})
        for ev in (e["evidence"].get("back_edge_imports") or [])[:8]:
            if isinstance(ev, dict) and "line" in ev:
                layer_violations.append({"kind": "back_edge", "target": ev.get("entity", ""),
                                         "edge": ev.get("edge", []), "line": ev["line"]})
        # Module-level SDP violations outgoing from this component
        for a_raw, b_raw, w, meta in edges:
            if a_raw.removeprefix("m:") == mname and meta.get("sdp_violation"):
                b_name = b_raw.removeprefix("m:")
                layer_violations.append({
                    "kind": "sdp_violation",
                    "target": b_name,
                    "detail": f"{mname} (I={mod.get('instability', 0):.2f}) -> {b_name} (I={mod_by_name.get(b_name, {}).get('instability', 0):.2f}, {w} imports)",
                })

        top_callers = []
        for ev in (e["evidence"].get("boundary_breaks_in") or [])[:5]:
            if isinstance(ev, dict) and ev.get("file"):
                caller_id = ev.get("entity", "")
                caller_ent = ents.get(caller_id, {})
                caller_mod = caller_ent.get("module", "")
                top_callers.append({
                    "file": ev["file"],
                    "entity": caller_id,
                    "module": caller_mod,
                    "instability": mod_by_name.get(caller_mod, {}).get("instability"),
                })
        if not top_callers:
            for fm in ((e["evidence"].get("fan_in_modules") or [{}])[0].get("modules") or [])[:5]:
                top_callers.append({"module": fm, "instability": mod_by_name.get(fm, {}).get("instability")})

        # AST-guided multi-chunk slice (§2B)
        allowed_ranges: list[list[int]] = []
        slice_lines: list[str] = []
        cand_snippets: list[dict] = []
        if worktree is not None:
            src_text = read(worktree, path)
            src = src_text.splitlines()
            if src:
                viol_lines = sorted({ev["line"] for k in ("boundary_breaks_out", "back_edge_imports")
                                     for ev in (e["evidence"].get(k) or [])
                                     if isinstance(ev, dict) and isinstance(ev.get("line"), int)})
                allowed_ranges, top_methods = _ast_slice_intervals(path, src_text, e, viol_lines, max_lines)
                decl = e.get("decl")
                for idx, (a, b) in enumerate(allowed_ranges, 1):
                    if idx > 1:
                        prev_b = allowed_ranges[idx - 2][1]
                        if a > prev_b + 1:
                            slice_lines.append(f"// ... (lines {prev_b + 1}-{a - 1} omitted)")
                    chunk = src[a - 1:b]
                    for offset, line_txt in enumerate(chunk):
                        slice_lines.append(f"{a + offset}: {line_txt}")
                    matched_m = next((m for m in top_methods if a <= m["start"] <= b), None)
                    if a == 1:
                        why = "imports & header"
                    elif decl and a <= decl[0] <= b:
                        why = "class declaration & fields"
                    elif matched_m:
                        why = f"complex method ({matched_m['name']}, CCN {matched_m.get('ccn', '?')})"
                    else:
                        why = "violation context"
                    cand_snippets.append({
                        "id": f"s{idx}", "file": path, "start": a, "end": b, "why": why,
                        "permalink": _permalink(github, sha, path, a, b),
                        "code": "\n".join(chunk),
                    })

        candidates.append({
            "finding_id": f["id"],
            "stage5_rank": f["rank"],
            "entity": f["entity"],
            "dimension": f["dimension"],
            "score": f["score"],
            "file_path": path,
            "node_id": f"{mname}.{f['entity']['name']}",
            "structural_context": {
                "file_path": path,
                "stage5_rank": f["rank"],
                "module": mname,
                "module_instability": mod.get("instability", 0.0),
                "metrics": metrics,
                "scc_context": scc_context,
                "layer_violations": layer_violations[:12],
                "top_callers": top_callers,
                "worst_fn": e.get("worst_fn"),
                "data_class": e.get("data_class", False),
            },
            "allowed_ranges": allowed_ranges,
            "slice_text": "\n".join(slice_lines),
            "snippets": cand_snippets,
        })
    return candidates


def write_report(out_dir: Path, worktree: Path | None, weights: dict | None = None) -> Path:
    path = out_dir / "analysis.json"
    if not path.exists():
        raise SystemExit(f"{path} missing; run `faultline analyze` first")
    analysis = json.loads(path.read_text())
    if "entities" not in analysis:
        raise SystemExit(f"{path} predates the facts-only schema; re-run `faultline analyze`")
    run_path = out_dir / "run.json"
    run_meta = json.loads(run_path.read_text()) if run_path.exists() else {}
    snip = (weights or {}).get("snippets", {})
    rep = build_report(analysis, jsonio.sha256_file(path), run_meta, worktree,
                       snip.get("top_findings", 10), snip.get("max_lines", 150))
    jsonio.write(out_dir / "report.json", rep)
    return out_dir / "report.json"
