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
    """The module map (ADR 0018): declared modules of every language with REST edges; {} for an older analysis
    without it (then the Java-only declared packages are used)."""
    g = analysis.get("module_map") or {}
    return g if g.get("nodes") else {}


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
                                      "top_classes")} | {"deployable_unit": n["artifact"], "scc": n["scc"]}
                   for n in g["nodes"]]
        module_edges = g["edges"]
        roles = {n["id"]: f"{n['classes']} {'files' if n['name'].endswith(' (web)') else 'classes'} · "
                          f"{n['loc']} LOC" + (f" · in cycle {n['scc'] + 1}" if n.get("scc") is not None else "")
                 for n in g["nodes"]}
        dsm = {"order": [n["id"] for n in sorted(g["nodes"], key=lambda n: (n["layer"], n["name"]))]}
        campaigns = g["campaigns"]
        gc = g["counts"]
        graph_counts = {"modules": gc["modules"], "module_edges": gc["import_edges"],
                        "largest_scc": gc["largest_scc"], "cross_module_imports": gc["cross_module_imports"],
                        "boundary_breaks": gc["boundary_breaks"], "back_edges": gc["back_edges"]}
    else:   # older analysis without clustering: declared packages
        modules = [{k: m[k] for k in ("id", "name", "layer", "classes", "loc", "exposure", "fan_in_modules",
                                      "fan_out_modules", "boundary_breaks_in", "has_rule_test", "in_largest_scc",
                                      "top_classes")} for m in analysis["modules"]]
        module_edges = analysis["module_edges"]
        roles = {m["id"]: f"{m['classes']} classes · {m['loc']} LOC" for m in analysis["modules"]}
        dsm, campaigns = analysis["dsm"], analysis["campaigns"]
        graph_counts = {k: c[k] for k in ("modules", "module_edges", "largest_scc", "cross_module_imports",
                                          "boundary_breaks", "back_edges")}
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
        "foundation": "declared_modules",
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
