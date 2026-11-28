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
COUPLING_WEIGHTS = {
    "back_edge_weight": 1.0,
    "back_edge_imports": 1.0,
    "boundary_breaks_in": 1.0,
    "boundary_breaks_out": 1.0,
    "sdp_violation": 0.85,
    "exposure": 0.6,
    "fan_in_modules": 0.6,
}
COUPLING_VIOLATIONS = {"back_edge_weight", "back_edge_imports", "boundary_breaks_in", "boundary_breaks_out", "sdp_violation"}
CHANGE_RISK_WEIGHTS = {
    "churn": 1.0,
    "fix_commits": 0.9,
    "complexity": 0.8,
    "worst_fn_ccn": 0.8,
}
CODE_SMELL_WEIGHTS = {
    "lcom4": 1.0,
    "lens_misplaced": 0.95,
    "lens_fused": 0.9,
    "lens_split": 0.9,
    "worst_fn_ccn": 0.8,
    "loc": 0.6,
}
HIDDEN_COUPLING_WEIGHTS = {
    "co_change_jaccard": 1.0,
    "co_change_commits": 0.85,
}
BARREL_FILENAMES = {"index.ts", "index.tsx", "index.js", "index.jsx"}
CHANGE_RISK_MIN_COMMITS = 3
CANDIDATE_MIN_LOC = 20
CANDIDATE_MAX_PER_MODULE = 2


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
            "sdp_violation": f"{v} outgoing dependencies violate the Stable Dependencies Principle (stable → volatile)",
            "lens_fused": f"clustering lens merges {mname} with sibling module(s) ({round(v * 100)}% stability support)",
            "lens_split": f"clustering lens splits {mname} into disjoint sub-clusters ({round(v * 100)}% stability support)",
        }.get(k, f"{k} = {v}")
    ch = (e["evidence"].get("churn") or [{}])[0]
    return {
        "fan_in_modules": f"imported from {v} other modules",
        "fan_out_modules": f"imports from {v} other modules",
        "boundary_breaks_in": f"{v} imports from other modules bypass the api/domain/dto rule into this class",
        "boundary_breaks_out": f"{v} of its imports bypass another module's api/domain/dto packages",
        "back_edge_imports": f"{v} imports lie on upward back-edges of the module graph",
        "sdp_violation": f"module has {v} outgoing Stable Dependencies Principle violations",
        "churn": f"{ch.get('commits', 0)} commits in the window ({ch.get('fix_commits', 0)} fixes), "
                 f"weighted churn {ch.get('weighted', 0.0)}",
        "fix_commits": f"{v} bug-fix commits in the analysis window",
        "complexity": f"cyclomatic complexity {v} in total",
        "worst_fn_ccn": f"most complex function has cyclomatic complexity {v}",
        "lcom4": f"LCOM4 = {v} disjoint method/field groups (low cohesion)",
        "loc": f"{v} lines of code",
        "lens_misplaced": f"clustering lens places this file in another module ({round(v * 100)}% stability support)",
        "co_change_jaccard": f"Jaccard co-change {round(v * 100)}% with no static import edge",
        "co_change_commits": f"{v} shared non-merge commits across unlinked modules",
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
            "rank": rank, "dimension": dim, "score": score, "convergence": len(e["facts"]), "mock": False,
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

def _score_dimension(dim: str, candidates: dict[str, dict], weights_map: dict[str, float],
                     modules_by_name: dict[str, dict], direct_norm_keys: set[str] | None = None) -> list[dict]:
    """Normalize per (entity.kind, fact_key), score deterministically, and tie-break by (-score, entity_id)."""
    direct_keys = direct_norm_keys or set()
    maxima: dict[tuple[str, str], float] = {}
    for rec in candidates.values():
        kind = rec["kind"]
        for k, v in rec["facts"].items():
            if k in direct_keys:
                continue
            maxima[(kind, k)] = max(maxima.get((kind, k), 0.0), float(v))

    scored: list[tuple[float, str, dict[str, float]]] = []
    for eid in sorted(candidates):
        rec = candidates[eid]
        kind = rec["kind"]
        wnorms: dict[str, float] = {}
        for k, v in rec["facts"].items():
            w = weights_map.get(k, 0.5)
            if k in direct_keys:
                nv = min(1.0, max(0.0, float(v)))
            else:
                mx = maxima.get((kind, k), 0.0)
                nv = (float(v) / mx) if mx > 0 else 0.0
            wnorms[k] = w * nv
        top3 = sorted(wnorms.items(), key=lambda t: (-t[1], t[0]))[:3]
        if not top3:
            continue
        score = round(sum(x for _, x in top3) / 3.0, 4)
        if score <= 0.0:
            continue
        scored.append((score, eid, wnorms))

    scored.sort(key=lambda t: (-t[0], t[1]))
    out = []
    for rank, (score, eid, wnorms) in enumerate(scored[:MAX_FINDINGS], 1):
        rec = candidates[eid]
        out.append({
            "id": "f:" + hashlib.sha1(f"{dim}|{eid}".encode()).hexdigest()[:12],
            "rank": rank,
            "dimension": dim,
            "score": score,
            "convergence": len(rec["facts"]),
            "downweight": None,
            "entity": {"id": eid, "kind": rec["kind"], "name": rec["name"], "module": rec["module"], "file": rec["file"]},
            "facts": [
                {
                    "id": k,
                    "dimension": dim,
                    "value": rec["facts"][k],
                    "label": _label(rec, k, rec["facts"][k], modules_by_name),
                    "evidence": rec["evidence"].get(k, []),
                }
                for k in sorted(rec["facts"], key=lambda k: (-wnorms[k], k))
            ],
            "modules": rec["modules"],
            "judgment": None,
        })
    return out


def dimension_rankings(analysis: dict) -> dict[str, list[dict]]:
    """Deterministic multi-dimension rankings for `coupling`, `change_risk`, and `code_smells`.

    All scoring/ranking stays in report.py (ADR 0009); ties break deterministically by (-score, entity_id),
    and scores are rounded to 4 decimals.
    """
    ents = component_entities(analysis)
    raw_ents = analysis.get("entities", {})
    g = graph_of(analysis)
    nodes = g.get("nodes", []) if g else analysis.get("modules", [])
    edges = g.get("edges", []) if g else analysis.get("module_edges", [])
    modules_by_name = {n["name"]: n for n in nodes}

    # Precompute module-level outgoing SDP violations
    sdp_by_mod: dict[str, list[dict]] = defaultdict(list)
    for a_raw, b_raw, w, meta in edges:
        if meta.get("kind") == "rest" or not meta.get("sdp_violation"):
            continue
        a_name = a_raw.removeprefix("m:")
        b_name = b_raw.removeprefix("m:")
        sdp_by_mod[a_name].append({"edge": [a_name, b_name], "weight": w})

    # 1. Coupling & Cycles
    coupling_cands: dict[str, dict] = {}
    for eid in sorted(ents):
        e = ents[eid]
        facts = {k: e["facts"][k] for k in COUPLING_WEIGHTS if k in e["facts"] and e["facts"][k]}
        ev = {k: e["evidence"].get(k, []) for k in facts}
        if e["kind"] == "module" and sdp_by_mod.get(e["name"]):
            facts["sdp_violation"] = len(sdp_by_mod[e["name"]])
            ev["sdp_violation"] = sdp_by_mod[e["name"]][:8]
        if not (COUPLING_VIOLATIONS & set(facts) or len(facts) >= 2):
            continue
        coupling_cands[eid] = {**e, "facts": facts, "evidence": ev}
    # Ensure modules with SDP violations even if they had no other facts in component_entities
    for n in nodes:
        nid = n["id"]
        if nid not in coupling_cands and sdp_by_mod.get(n["name"]):
            coupling_cands[nid] = {
                "kind": "module", "name": n["name"], "module": n["name"], "file": None,
                "modules": [n["name"]],
                "facts": {"sdp_violation": len(sdp_by_mod[n["name"]])},
                "evidence": {"sdp_violation": sdp_by_mod[n["name"]][:8]},
            }

    # 2. Change Hotspots (churn with activity floor commits >= 3, fix_commits, complexity / worst_fn.ccn)
    change_cands: dict[str, dict] = {}
    for eid in sorted(ents):
        e = ents[eid]
        if e["kind"] == "module":
            continue
        facts: dict[str, float | int] = {}
        ev: dict[str, list] = {}
        ch_list = e["evidence"].get("churn") or []
        ch = ch_list[0] if ch_list and isinstance(ch_list[0], dict) else {}
        commits = int(ch.get("commits", 0) or 0)
        fix_commits = int(ch.get("fix_commits", 0) or 0)
        if commits >= CHANGE_RISK_MIN_COMMITS and e["facts"].get("churn", 0) > 0:
            facts["churn"] = e["facts"]["churn"]
            ev["churn"] = ch_list
            if fix_commits > 0:
                facts["fix_commits"] = fix_commits
                ev["fix_commits"] = ch_list
        if e["facts"].get("complexity", 0) > 0:
            facts["complexity"] = e["facts"]["complexity"]
            ev["complexity"] = e["evidence"].get("complexity", [])
        wfn = e.get("worst_fn") or (raw_ents.get(eid) or {}).get("worst_fn")
        if isinstance(wfn, dict) and (wfn.get("ccn") or 0) > 0:
            facts["worst_fn_ccn"] = wfn["ccn"]
            ev["worst_fn_ccn"] = [{"file": e.get("file"), "worst_function": wfn.get("name"),
                                   "worst_ccn": wfn["ccn"], "lines": [wfn.get("start"), wfn.get("end")]}]
        if not facts:
            continue
        change_cands[eid] = {**e, "facts": facts, "evidence": ev}

    # 3. Code Smells & Cohesion (LCOM4 Java/TS, worst_fn.ccn, LOC, lens misplaced/fused/split)
    fx = analysis.get("facts_extra") or {}
    lcom4_java = fx.get("lcom4") or {}
    lcom4_ts = fx.get("lcom4_ts") or {}
    lens_misplaced: dict[str, dict] = {}
    lens_fused_mod: dict[str, list[dict]] = defaultdict(list)
    lens_split_mod: dict[str, list[dict]] = defaultdict(list)
    for art in (analysis.get("lens") or {}).get("per_artifact", []):
        for item in art.get("misplaced", []):
            ent_id = item.get("entity")
            if ent_id:
                prev = lens_misplaced.get(ent_id)
                if prev is None or item.get("support", 0) > prev.get("support", 0):
                    lens_misplaced[ent_id] = item
        for item in art.get("fused", []):
            for mod_name in item.get("modules") or []:
                lens_fused_mod[mod_name].append(item)
        for item in art.get("split", []):
            mod_name = item.get("module")
            if mod_name:
                lens_split_mod[mod_name].append(item)

    smell_cands: dict[str, dict] = {}
    for eid in sorted(ents):
        e = ents[eid]
        if e["kind"] == "module":
            continue
        raw_e = raw_ents.get(eid, e)
        if raw_e.get("data_class"):
            continue
        facts: dict[str, float | int] = {}
        ev: dict[str, list] = {}
        lc = lcom4_java.get(eid) or lcom4_ts.get(eid)
        if lc and lc.get("components", 0) >= 2:
            facts["lcom4"] = lc["components"]
            ev["lcom4"] = [{"components": lc["components"], "method_count": lc.get("method_count", 0),
                            "groups": lc.get("groups", [])[:5]}]
        mp = lens_misplaced.get(eid)
        if mp and mp.get("support", 0) > 0:
            facts["lens_misplaced"] = round(float(mp["support"]), 4)
            ev["lens_misplaced"] = [{"support": mp["support"], "module": mp.get("module"),
                                     "file": mp.get("file"), "name": mp.get("name")}]
        wfn = e.get("worst_fn") or raw_e.get("worst_fn")
        if isinstance(wfn, dict) and (wfn.get("ccn") or 0) >= 8:
            facts["worst_fn_ccn"] = wfn["ccn"]
            ev["worst_fn_ccn"] = [{"file": e.get("file"), "worst_function": wfn.get("name"),
                                   "worst_ccn": wfn["ccn"], "lines": [wfn.get("start"), wfn.get("end")]}]
        loc = int(raw_e.get("loc") or 0)
        if loc >= 150 or (loc >= 20 and facts):
            facts["loc"] = loc
            ev["loc"] = [{"file": e.get("file"), "loc": loc}]
        # Require a real smell signal (LCOM4, misplaced, high worst_fn_ccn, or very large file)
        if not ({"lcom4", "lens_misplaced", "worst_fn_ccn"} & set(facts) or loc >= 250):
            continue
        smell_cands[eid] = {**e, "facts": facts, "evidence": ev}

    # Module-level lens disagreements (fused / split)
    for n in nodes:
        mname = n["name"]
        nid = n["id"]
        facts = {}
        ev = {}
        if lens_fused_mod.get(mname):
            top_f = max(lens_fused_mod[mname], key=lambda x: (x.get("support", 0), x.get("id", "")))
            facts["lens_fused"] = round(float(top_f["support"]), 4)
            ev["lens_fused"] = [{"id": top_f.get("id"), "modules": top_f.get("modules", []),
                                 "support": top_f["support"],
                                 "behaviour_edges_between": top_f.get("behaviour_edges_between", 0)}]
        if lens_split_mod.get(mname):
            top_s = max(lens_split_mod[mname], key=lambda x: (x.get("support", 0), x.get("id", "")))
            facts["lens_split"] = round(float(top_s["support"]), 4)
            ev["lens_split"] = [{"id": top_s.get("id"), "module": mname,
                                 "support": top_s["support"],
                                 "edges_inside_parts": top_s.get("edges_inside_parts", 0),
                                 "edges_between_parts": top_s.get("edges_between_parts", 0)}]
        if facts:
            smell_cands[nid] = {
                "kind": "module", "name": mname, "module": mname, "file": None,
                "modules": [mname], "facts": facts, "evidence": ev,
            }

    # 4. Hidden Coupling via Git Co-Change (Phase 5: strictly module pairs with NO static import edge)
    co_change_pairs = fx.get("co_change") or []
    hidden_cands: dict[str, dict] = {}
    for item in co_change_pairs:
        pair = item.get("pair") or []
        if len(pair) != 2:
            continue
        a, b = pair[0], pair[1]
        pid = f"co:{a}|{b}"
        hidden_cands[pid] = {
            "kind": "pair",
            "name": f"{a} ↔ {b}",
            "module": a,
            "file": None,
            "modules": [a, b],
            "facts": {
                "co_change_jaccard": round(float(item.get("jaccard", 0.0)), 4),
                "co_change_commits": int(item.get("shared_commits", 0)),
            },
            "evidence": {
                "co_change_jaccard": [item],
                "co_change_commits": [item],
            },
        }

    return {
        "coupling": _score_dimension("coupling", coupling_cands, COUPLING_WEIGHTS, modules_by_name),
        "change_risk": _score_dimension("change_risk", change_cands, CHANGE_RISK_WEIGHTS, modules_by_name),
        "code_smells": _score_dimension(
            "code_smells", smell_cands, CODE_SMELL_WEIGHTS, modules_by_name,
            direct_norm_keys={"lens_misplaced", "lens_fused", "lens_split"},
        ),
        "hidden_coupling": _score_dimension(
            "hidden_coupling", hidden_cands, HIDDEN_COUPLING_WEIGHTS, modules_by_name,
            direct_norm_keys={"co_change_jaccard"},
        ),
    }


def _snapshot_summary(analysis: dict, label: str) -> dict:
    """Build a compact Snapshot entry for report['snapshots'] (A/B/Diff toggle)."""
    g = graph_of(analysis)
    if g:
        mods = [{k: n[k] for k in ("id", "name", "layer", "classes", "loc", "exposure", "fan_in_modules",
                                   "fan_out_modules", "boundary_breaks_in", "has_rule_test", "in_largest_scc",
                                   "top_classes")} | {"deployable_unit": n["artifact"], "scc": n["scc"],
                                                      "instability": n.get("instability", 0.0)}
                for n in g["nodes"]]
        edges = g["edges"]
        gc = g["counts"]
        counts = {
            "modules": gc["modules"], "module_edges": gc["import_edges"],
            "largest_scc": gc["largest_scc"], "cross_module_imports": gc["cross_module_imports"],
            "boundary_breaks": gc["boundary_breaks"], "back_edges": gc["back_edges"],
            "sdp_violations": gc.get("sdp_violations", 0),
            "propagation_cost": gc.get("propagation_cost", 0.0),
            "modularity_q": gc.get("modularity_q", 0.0),
        }
    else:
        mods = [{k: m[k] for k in ("id", "name", "layer", "classes", "loc", "exposure", "fan_in_modules",
                                   "fan_out_modules", "boundary_breaks_in", "has_rule_test", "in_largest_scc",
                                   "top_classes")} | {"instability": m.get("instability", 0.0)}
                for m in analysis.get("modules", [])]
        edges = analysis.get("module_edges", [])
        c = analysis.get("counts", {})
        counts = {k: c.get(k, 0) for k in ("modules", "module_edges", "largest_scc", "cross_module_imports",
                                           "boundary_breaks", "back_edges", "sdp_violations",
                                           "propagation_cost", "modularity_q")}
    return {
        "id": label,
        "label": label,
        "sha": analysis["repo"]["sha"],
        "committed_at": analysis["repo"]["committed_at"],
        "counts": counts,
        "modules": mods,
        "module_edges": edges,
    }


def diff_analyses(s0: dict, s1: dict) -> dict:
    """Deterministic S0 (pre-March 2025) vs S1 (current) architectural drift diff (Phase 3 / ADR 0017).

    Returns system KPI deltas + deterministic D1/D2/D3 fact packet (compact < 3 KB for LLM interpretation).
    """
    snap0 = _snapshot_summary(s0, "S0")
    snap1 = _snapshot_summary(s1, "S1")
    c0, c1 = snap0["counts"], snap1["counts"]

    kpi_keys = ("propagation_cost", "modularity_q", "largest_scc", "back_edges", "boundary_breaks", "sdp_violations")
    kpis: dict[str, dict] = {}
    for k in kpi_keys:
        v0 = c0.get(k, 0)
        v1 = c1.get(k, 0)
        delta = round(v1 - v0, 4) if isinstance(v0, float) or isinstance(v1, float) else (v1 - v0)
        kpis[k] = {"s0": v0, "s1": v1, "delta": delta}

    # D1: New cycles / back-edges introduced
    scc0 = {m["name"] for m in snap0["modules"] if m.get("in_largest_scc")}
    scc1 = {m["name"] for m in snap1["modules"] if m.get("in_largest_scc")}
    new_in_scc = sorted(scc1 - scc0)
    back0 = {(a.removeprefix("m:"), b.removeprefix("m:")) for a, b, _, meta in snap0["module_edges"]
             if meta.get("kind") != "rest" and meta.get("back_edge")}
    back1 = {(a.removeprefix("m:"), b.removeprefix("m:")) for a, b, _, meta in snap1["module_edges"]
             if meta.get("kind") != "rest" and meta.get("back_edge")}
    new_back_edges = [[a, b] for a, b in sorted(back1 - back0)][:8]
    d1 = {
        "largest_scc_delta": kpis["largest_scc"]["delta"],
        "back_edges_delta": kpis["back_edges"]["delta"],
        "new_modules_in_largest_scc": new_in_scc[:8],
        "new_back_edges": new_back_edges,
        "triggered": kpis["largest_scc"]["delta"] > 0 or kpis["back_edges"]["delta"] > 0 or bool(new_back_edges),
    }

    # D2: Cross-module erosion (boundary breaks & SDP violations)
    brk0 = {m["name"]: m.get("boundary_breaks_in", 0) for m in snap0["modules"]}
    brk1 = {m["name"]: m.get("boundary_breaks_in", 0) for m in snap1["modules"]}
    eroded_mods = sorted(
        ((m, brk1[m] - brk0.get(m, 0)) for m in brk1 if brk1[m] > brk0.get(m, 0)),
        key=lambda t: (-t[1], t[0]),
    )[:6]
    d2 = {
        "boundary_breaks_delta": kpis["boundary_breaks"]["delta"],
        "sdp_violations_delta": kpis["sdp_violations"]["delta"],
        "top_eroded_modules": [{"module": m, "delta": d} for m, d in eroded_mods],
        "triggered": kpis["boundary_breaks"]["delta"] > 0 or kpis["sdp_violations"]["delta"] > 0,
    }

    # D3: Concentrated hotspot growth (files whose churn or complexity grew most S0 -> S1)
    e0 = s0.get("entities", {})
    e1 = s1.get("entities", {})
    hotspot_growth = []
    for eid in sorted(e1):
        rec1 = e1[eid]
        if rec1.get("kind") == "module" or rec1.get("data_class"):
            continue
        rec0 = e0.get(eid) or {}
        ch1 = float((rec1.get("facts") or {}).get("churn", 0.0))
        ch0 = float((rec0.get("facts") or {}).get("churn", 0.0))
        ccn1 = int((rec1.get("facts") or {}).get("complexity", 0))
        ccn0 = int((rec0.get("facts") or {}).get("complexity", 0))
        d_ch = round(ch1 - ch0, 4)
        d_ccn = ccn1 - ccn0
        if d_ch > 0.25 or d_ccn >= 5:
            hotspot_growth.append({
                "entity_id": eid,
                "name": rec1.get("name", eid),
                "module": rec1.get("module", ""),
                "churn_delta": d_ch,
                "complexity_delta": d_ccn,
            })
    hotspot_growth.sort(key=lambda x: (-x["churn_delta"], -x["complexity_delta"], x["entity_id"]))
    d3 = {
        "top_growing_hotspots": hotspot_growth[:6],
        "triggered": bool(hotspot_growth),
    }

    return {
        "s0": {"sha": s0["repo"]["sha"], "committed_at": s0["repo"]["committed_at"]},
        "s1": {"sha": s1["repo"]["sha"], "committed_at": s1["repo"]["committed_at"]},
        "kpis": kpis,
        "D1_NEW_CYCLES_INTRODUCED": d1,
        "D2_CROSS_MODULE_EROSION": d2,
        "D3_CONCENTRATED_HOTSPOT_GROWTH": d3,
    }


def build_report(analysis: dict, analysis_sha256: str, run_meta: dict, worktree: Path | None,
                 top_snippets: int = 10, max_lines: int = 150, s0_analysis: dict | None = None) -> dict:
    c = analysis["counts"]
    findings = mock_findings(analysis)
    dim_rankings = dimension_rankings(analysis)
    if worktree is not None:
        for f in findings[:top_snippets]:
            f["snippets"] = snippets(snippet_ranges(f, analysis), worktree, analysis["repo"]["sha"],
                                     analysis["repo"]["github"], max_lines)
        for dim_list in dim_rankings.values():
            for f in dim_list[:top_snippets]:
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
    snapshots_out = None
    drift_diff = None
    if s0_analysis is not None:
        snapshots_out = [_snapshot_summary(s0_analysis, "S0 (Pre-Mar 2025)"), _snapshot_summary(analysis, "S1 (Current)")]
        drift_diff = diff_analyses(s0_analysis, analysis)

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
        "dimension_rankings": dim_rankings,
        "monthly_churn": (analysis.get("churn") or {}).get("monthly", []),
        **({"snapshots": snapshots_out, "drift_diff": drift_diff} if snapshots_out else {}),
        "ranking": {
            "mock": False,
            "method": "deterministic_multi_dimension",
            "dimensions": list(dim_rankings.keys()),
            "note": "Deterministic multi-dimension ranking (coupling, change_risk, code_smells, hidden_coupling); ties broken by (-score, entity_id).",
        },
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


def _candidate_payload(analysis: dict, f: dict, stage5_rank: int, worktree: Path | None,
                       max_lines: int, slice_builder) -> dict | None:
    """Assemble one Stage 5->6 candidate payload (Structural Context Card + AST slice)."""
    ents = analysis["entities"]
    eid = f["entity"]["id"]
    path = f["entity"].get("file")
    if not path or eid not in ents:
        return None
    e = ents[eid]
    if e.get("kind") == "module":
        return None
    g = graph_of(analysis)
    nodes = g.get("nodes", []) if g else analysis.get("modules", [])
    edges = g.get("edges", []) if g else analysis.get("module_edges", [])
    mod_by_name = {n["name"]: n for n in nodes}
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

    allowed_ranges, slice_lines, cand_snippets = slice_builder(eid, e, path)
    return {
        "finding_id": f["id"],
        "stage5_rank": stage5_rank,
        "entity": f["entity"],
        "dimension": f["dimension"],
        "score": f.get("score", 0.0),
        "file_path": path,
        "node_id": f"{mname}.{f['entity']['name']}",
        "structural_context": {
            "file_path": path,
            "stage5_rank": stage5_rank,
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
    }


def _slice_file_for_candidate(worktree: Path | None, sha: str, github: str | None,
                              e: dict, path: str, max_lines: int) -> tuple[list[list[int]], list[str], list[dict]]:
    from .deploy import read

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
    return allowed_ranges, slice_lines, cand_snippets


def build_candidate_for_finding(analysis: dict, finding: dict, worktree: Path | None,
                                max_lines: int = 280) -> dict | None:
    """Build a single Stage 5->6 candidate payload for on-demand lazy judging (POST /api/judge)."""
    sha = analysis["repo"]["sha"]
    github = analysis["repo"].get("github")
    rank = int(finding.get("rank") or 0)
    return _candidate_payload(
        analysis, finding, rank, worktree, max_lines,
        lambda _eid, e, path: _slice_file_for_candidate(worktree, sha, github, e, path, max_lines),
    )


def _is_eligible_candidate_entity(e: dict, path: str | None) -> bool:
    """Pre-filter per ADR 0015 / Phase 1: skip generated, data classes, enums, barrels, and tiny files (<20 LOC)."""
    if not path or e.get("kind") == "module":
        return False
    if e.get("generated"):
        return False
    if e.get("data_class"):
        return False
    if e.get("type_kind") == "enum":
        return False
    if Path(path).name.lower() in BARREL_FILENAMES:
        return False
    if int(e.get("loc") or 0) < CANDIDATE_MIN_LOC:
        return False
    return True


def build_candidates(analysis: dict, worktree: Path | None, top_n: int = 8, max_lines: int = 300) -> list[dict]:
    """Stage 5 -> Stage 6 stratified candidate payloads (ADR 0015 & ADR 0017).

    Pre-filters out generated files, data classes/DTOs/enums/barrels, files < 20 LOC, and empty AST slices.
    Selects a deterministic budget of `top_n` candidates stratified evenly across `coupling` (top_n // 2)
    and `change_risk` (top_n - top_n // 2), backfilling from the other dimension if fewer qualify,
    with a diversity cap of at most 2 candidates per module and deterministic (-score, entity_id) tie-breaking.
    """
    from .deploy import read

    dim_ranks = dimension_rankings(analysis)
    ents = analysis["entities"]
    g = graph_of(analysis)
    nodes = g.get("nodes", []) if g else analysis.get("modules", [])
    edges = g.get("edges", []) if g else analysis.get("module_edges", [])
    mod_by_name = {n["name"]: n for n in nodes}
    sha = analysis["repo"]["sha"]
    github = analysis["repo"].get("github")

    # Cache AST slices per entity so pre-filtering and payload building share work
    slice_cache: dict[str, tuple[list[list[int]], list[str], list[dict]]] = {}

    def _build_slice(eid: str, e: dict, path: str) -> tuple[list[list[int]], list[str], list[dict]]:
        if eid in slice_cache:
            return slice_cache[eid]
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
        slice_cache[eid] = (allowed_ranges, slice_lines, cand_snippets)
        return slice_cache[eid]

    def _eligible_pool(dim_list: list[dict]) -> list[dict]:
        pool = []
        for f in sorted(dim_list, key=lambda x: (-float(x.get("score", 0.0)), x["entity"]["id"])):
            eid = f["entity"]["id"]
            path = f["entity"].get("file")
            if eid not in ents:
                continue
            e = ents[eid]
            if not _is_eligible_candidate_entity(e, path):
                continue
            if worktree is not None:
                allowed_ranges, slice_lines, _ = _build_slice(eid, e, path)
                if not allowed_ranges or not slice_lines:
                    continue
            pool.append(f)
        return pool

    coupling_pool = _eligible_pool(dim_ranks["coupling"])
    change_pool = _eligible_pool(dim_ranks["change_risk"])

    coupling_quota = top_n // 2
    change_quota = top_n - coupling_quota

    selected: list[dict] = []
    seen_eids: set[str] = set()
    mod_counts: dict[str, int] = defaultdict(int)

    def _take(pool: list[dict], limit: int) -> None:
        taken = 0
        for f in pool:
            if taken >= limit or len(selected) >= top_n:
                break
            eid = f["entity"]["id"]
            mname = f["entity"]["module"]
            if eid in seen_eids or mod_counts[mname] >= CANDIDATE_MAX_PER_MODULE:
                continue
            seen_eids.add(eid)
            mod_counts[mname] += 1
            selected.append(f)
            taken += 1

    # Primary stratified quotas: 4 coupling + 4 change_risk (for top_n=8)
    _take(coupling_pool, coupling_quota)
    _take(change_pool, change_quota)
    # Backfill from either dimension if one had fewer than its quota
    if len(selected) < top_n:
        _take(coupling_pool, top_n - len(selected))
    if len(selected) < top_n:
        _take(change_pool, top_n - len(selected))

    # Deterministic final ordering by (-score, entity_id)
    selected.sort(key=lambda f: (-float(f.get("score", 0.0)), f["entity"]["id"]))

    candidates = []
    for stage5_rank, f in enumerate(selected, 1):
        eid = f["entity"]["id"]
        path = f["entity"]["file"]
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

        allowed_ranges, slice_lines, cand_snippets = _build_slice(eid, e, path)

        candidates.append({
            "finding_id": f["id"],
            "stage5_rank": stage5_rank,
            "entity": f["entity"],
            "dimension": f["dimension"],
            "score": f["score"],
            "file_path": path,
            "node_id": f"{mname}.{f['entity']['name']}",
            "structural_context": {
                "file_path": path,
                "stage5_rank": stage5_rank,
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


def find_s0_analysis(out_dir: Path, current_analysis: dict) -> dict | None:
    """Locate an earlier snapshot's analysis.json (e.g. S0 before 2025-03-01) in sibling out/<repo>/<sha>/ dirs."""
    repo_dir = out_dir.parent
    cur_sha = current_analysis["repo"]["sha"]
    cur_at = current_analysis["repo"].get("committed_at", "")
    candidates = []
    for p in sorted(repo_dir.glob("*/analysis.json")):
        if p.parent.name == cur_sha:
            continue
        try:
            other = json.loads(p.read_text())
            other_at = (other.get("repo") or {}).get("committed_at", "")
            if other_at and cur_at and other_at < cur_at:
                candidates.append((other_at, other))
        except Exception:
            continue
    return candidates[0][1] if candidates else None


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
    s0 = find_s0_analysis(out_dir, analysis)
    rep = build_report(analysis, jsonio.sha256_file(path), run_meta, worktree,
                       snip.get("top_findings", 10), snip.get("max_lines", 150), s0_analysis=s0)
    jsonio.write(out_dir / "report.json", rep)
    return out_dir / "report.json"
