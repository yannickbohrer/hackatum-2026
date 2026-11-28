"""Stage 1: deterministic facts per entity with evidence. No percentiles, no ranking, no LLM, no clock (ADR 0009)."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from pathlib import Path

from . import (components, deploy, discover, features, facts_extra, frameworks, gitlog, graphalgo, model, model_ruby,
               rules, ts_cohesion, units)

SCHEMA = "faultline.analysis/3"   # /3: facts only, no findings/percentiles/scores (ADR 0009)

FACT_DIMENSION = {
    "fan_in_modules": "coupling", "fan_out_modules": "coupling", "boundary_breaks_in": "coupling",
    "boundary_breaks_out": "coupling", "back_edge_imports": "coupling", "exposure": "coupling",
    "back_edge_weight": "coupling", "churn": "change_risk", "complexity": "change_risk",
}


def r4(x: float) -> float:
    return float(round(x, 4))


def analyze_snapshot(cfg: dict, weights: dict, worktree: Path, git_dir: Path, sha: str, committed_at: str) -> dict:
    if not any(cfg.get(k) for k in ("java", "ts", "php", "js", "ruby")):
        files = model.list_files(git_dir, sha)
        pre_dep = deploy.discover(cfg, worktree, files)
        pre_prod = [f for f in files if not deploy.non_product(f, pre_dep["non_product_globs"])]
        pre_arts, _, _ = units.artifacts(pre_dep, pre_prod, worktree)
        cfg = {**cfg, **discover.discover_config(worktree, files, pre_arts, pre_dep["non_product_globs"])}
    m = model.build(cfg, worktree, git_dir, sha)
    classes, cedges = m["classes"], m["class_edges"]
    deployables = deploy.discover(cfg, worktree, m["files"], classes)
    product_files = [f for f in m["files"] if not deploy.non_product(f, deployables["non_product_globs"])]
    unit_view = units.build(cfg, deployables, m, worktree, frameworks.detect(worktree, product_files))
    shared = components.shared_kinds(m, worktree)
    comp_view = components.build(cfg, m, unit_view, worktree, shared=shared)   # system components per artifact
    ts_files, tedges = m["ts_files"], m["ts_edges"]
    allowed = set(cfg.get("rules", {}).get("allowed", []))
    rule = rules.compile(cfg)   # repo architecture rule (ADR 0018): which cross-module import is a break
    github = cfg.get("github")

    # ---- module graph (Java) ----------------------------------------------------
    mods, mweights = model.module_graph(classes, cedges)
    sccs = graphalgo.sccs(mods, mweights)
    order, back = graphalgo.feedback_arc_set(mods, mweights)
    fx = facts_extra.build(cfg, m, {"feedback_arc_set": [[f"m:{a}", f"m:{b}", mweights[(a, b)]] for a, b in back]},
                           worktree)
    fx["lcom4_ts"] = ts_cohesion.build(m, worktree)   # drill-down evidence only (ADR 0015)
    comp_view["client_server_pairs"] = components.client_server_pairs(comp_view, fx["rest"], m)
    cmap = components.component_map(comp_view, m, unit_view, cfg, fx["rest"], shared)   # the graph: components
    mmap = components.module_map(m, unit_view, cfg, fx["rest"], shared)   # declared modules: reference for the lens
    feats = features.build(mmap, unit_view, fx["rest"], cfg)            # roles + cross-tier features (ADR 0018)
    lens = components.lens(comp_view, mmap, m, shared)                  # clustering lens: fused/split/misplaced
    back_set = set(back)
    layer = graphalgo.layers(mods, mweights, back)
    instab = graphalgo.instability(mods, mweights)
    prop_cost = graphalgo.propagation_cost(mods, mweights)
    mod_partition = {cid: c["module"] for cid, c in classes.items()}
    mod_q = graphalgo.newman_modularity([(a, b, 1) for (a, b) in sorted(cedges)], mod_partition)

    # boundary breaks: cross-module imports the repo rule forbids (Artemis: outside <target>.api/.domain/.dto)
    cross, breaks = [], []
    for (a, b) in sorted(cedges):
        ma, mb = classes[a]["module"], classes[b]["module"]
        if ma == mb or ma == model.ROOT_MODULE:
            continue
        cross.append((a, b))
        if rule.violates(classes[a], classes[b]):
            breaks.append((a, b))
    break_set = set(breaks)
    breaks_by_medge = Counter((classes[a]["module"], classes[b]["module"]) for a, b in breaks)

    # ---- churn & co-change ------------------------------------------------------
    since, until = gitlog.window(committed_at, cfg.get("window_days", 365))
    commits = gitlog.read_commits(git_dir, sha, since, until)
    churn, churn_stats = gitlog.churn(commits, weights["churn"])
    churn_stats["monthly"] = gitlog.monthly_churn(git_dir, sha, since, until)

    # Hidden coupling (Phase 5 / ADR 0015): co-change strictly for module pairs with no static import edge
    file_to_mod: dict[str, str] = {}
    ent_node = mmap.get("entity_node") or {}
    for cid, c in classes.items():
        if c.get("file"):
            mname = ent_node[cid][2:] if cid in ent_node else c["module"]
            file_to_mod[c["file"]] = mname
    for fid, f in ts_files.items():
        if f.get("file"):
            mname = ent_node[fid][2:] if fid in ent_node else f["module"]
            file_to_mod[f["file"]] = mname
    static_pairs: set[tuple[str, str]] = set()
    for a_raw, b_raw, _, meta in mmap.get("edges", []):
        if meta.get("kind") != "rest":
            static_pairs.add((a_raw.removeprefix("m:"), b_raw.removeprefix("m:")))
    for (a, b) in mweights:
        static_pairs.add((a, b))
    fx["co_change"] = gitlog.co_change(commits, file_to_mod, static_pairs)

    # ---- per-entity raw facts -----------------------------------------------------
    def entity_facts(ents: dict, edges: dict, with_rules: bool) -> dict[str, dict]:
        fin_mods, fout_mods = defaultdict(set), defaultdict(set)
        bin_, bout, back_imp = defaultdict(list), defaultdict(list), defaultdict(list)
        for (a, b), line in sorted(edges.items()):
            ma, mb = ents[a]["module"], ents[b]["module"]
            if ma == mb:
                continue
            fin_mods[b].add(ma)
            fout_mods[a].add(mb)
            if with_rules and (a, b) in break_set:
                bin_[b].append((a, line))
                bout[a].append((b, line))
            if with_rules and (ma, mb) in back_set:
                back_imp[a].append((b, line))
        out = {}
        for eid in sorted(ents):
            e = ents[eid]
            if e["generated"]:
                continue
            ch = churn.get(e["file"])
            out[eid] = {
                "fan_in_modules": len(fin_mods[eid]), "fan_out_modules": len(fout_mods[eid]),
                "churn": r4(math.log1p(ch["weighted"])) if ch else 0.0,
                "complexity": e["ccn_total"],
                "_in_mods": sorted(fin_mods[eid]), "_out_mods": sorted(fout_mods[eid]),
                "_churn": ch, "_bin": bin_[eid], "_bout": bout[eid], "_back": back_imp[eid],
            }
            if with_rules:
                out[eid]["boundary_breaks_in"] = len(bin_[eid])
                out[eid]["boundary_breaks_out"] = len(bout[eid])
                out[eid]["back_edge_imports"] = len(back_imp[eid])
        return out

    raw = {"class": entity_facts(classes, cedges, True)}
    if ts_files:
        raw["file"] = entity_facts(ts_files, tedges, False)

    # module-level facts
    mod_classes = defaultdict(list)
    for cid in sorted(classes):
        mod_classes[classes[cid]["module"]].append(cid)
    referenced = {b for (a, b) in cross}
    mraw = {}
    for mname in mods:
        mid = f"m:{mname}"
        members = mod_classes[mname]
        mraw[mid] = {
            "fan_in_modules": sum(1 for (a, b) in mweights if b == mname),
            "fan_out_modules": sum(1 for (a, b) in mweights if a == mname),
            "exposure": r4(sum(1 for c in members if c in referenced) / len(members)) if members else 0.0,
            "boundary_breaks_in": sum(n for (a, b), n in breaks_by_medge.items() if b == mname),
            "back_edge_weight": sum(w for (a, b), w in mweights.items() if a == mname and (a, b) in back_set),
        }
    raw["module"] = mraw

    # ---- entities: raw facts + evidence per entity (no percentiles, no ranking; ADR 0009) ----------
    def ev(items, ents, limit=5):
        return [{"entity": t, "file": ents[t]["file"] if t in ents else None,
                 "line": line} for t, line in items[:limit]]

    def fact_evidence(pop, eid, k, facts):
        if pop == "module":
            mname = eid[2:]
            if k == "boundary_breaks_in":
                top = Counter(b for (a, b) in breaks if classes[b]["module"] == mname).most_common()
                top.sort(key=lambda t: (-t[1], t[0]))
                return [{"entity": t, "file": classes[t]["file"], "count": n} for t, n in top[:5]]
            if k == "back_edge_weight":
                return [{"edge": [a, b], "weight": w} for (a, b), w in sorted(mweights.items())
                        if a == mname and (a, b) in back_set]
            return []
        ents = classes if pop == "class" else ts_files
        if k == "boundary_breaks_in":
            return ev([(a, line) for a, line in facts["_bin"]], ents) + [
                {"note": f"evidence lines are in the importing files; {len(facts['_bin'])} total"}]
        if k == "boundary_breaks_out":
            return [{"entity": t, "file": ents[eid]["file"], "line": line} for t, line in facts["_bout"][:8]]
        if k == "back_edge_imports":
            return [{"entity": t, "file": ents[eid]["file"], "line": line,
                     "edge": [ents[eid]["module"], ents[t]["module"]]} for t, line in facts["_back"][:8]]
        if k == "fan_in_modules":
            return [{"modules": facts["_in_mods"]}]
        if k == "fan_out_modules":
            return [{"modules": facts["_out_mods"]}]
        if k == "complexity":
            w = ents[eid]["worst_fn"]
            return [{"file": ents[eid]["file"], "worst_function": w["name"], "worst_ccn": w["ccn"],
                     "lines": [w["start"], w["end"]]}] if w else []
        if k == "churn" and facts["_churn"]:
            ch = facts["_churn"]
            return [{"commits": ch.get("commits", 0), "fix_commits": ch.get("fix_commits", 0),
                     "weighted": r4(ch.get("weighted", 0.0))}]
        return []

    def involved_modules(pop, eid, facts):
        if pop == "module":
            mname = eid[2:]
            return sorted({mname} | {b for (a, b) in back_set if a == mname})
        ents = classes if pop == "class" else ts_files
        own = ents[eid]["module"]
        return sorted({own} | {ents[t]["module"] for t, _ in facts.get("_bout", []) + facts.get("_back", [])})

    entities = {}
    for pop in sorted(raw):
        for eid in sorted(raw[pop]):
            facts = raw[pop][eid]
            nonzero = sorted(k for k in facts if not k.startswith("_") and facts[k] > 0)
            if not nonzero:
                continue   # entities without any non-zero fact are left out (all their facts are 0)
            if pop == "module":
                rec = {"kind": "module", "name": eid[2:], "module": eid[2:], "file": None}
            else:
                e = classes[eid] if pop == "class" else ts_files[eid]
                rec = {"kind": "class" if pop == "class" else "ts_file", "name": e["name"], "module": e["module"],
                       "file": e["file"], "lang": e["lang"], "loc": e["loc"], "type_kind": e["kind"],
                       "annotations": e["annotations"], "decl": e["decl"], "worst_fn": e["worst_fn"],
                       "data_class": pop == "class" and model.is_data_class(e)}
            rec["facts"] = {k: facts[k] for k in nonzero}
            rec["evidence"] = {k: fact_evidence(pop, eid, k, facts) for k in nonzero}
            rec["modules"] = involved_modules(pop, eid, facts)
            entities[eid] = rec

    # ---- campaigns: boundary breaks rolled up by target module ---------------------
    campaigns = []
    by_target = defaultdict(list)
    for a, b in breaks:
        by_target[classes[b]["module"]].append((a, b))
    for mname, items in by_target.items():
        src_mods = Counter(classes[a]["module"] for a, _ in items)
        tgt_cls = Counter(b for _, b in items)
        sub = Counter(classes[b]["subpackage"] or "(module root)" for _, b in items)
        campaigns.append({
            "id": f"camp:{rule.campaign[0]}:{mname}", "target_module": mname,
            "title": rule.campaign[1].format(target=mname),
            "violations": len(items), "enforced": mname in m["enforced"],
            "source_modules": len(src_mods),
            "top_sources": [[k, v] for k, v in sorted(src_mods.items(), key=lambda t: (-t[1], t[0]))[:5]],
            "top_targets": [[k, v] for k, v in sorted(tgt_cls.items(), key=lambda t: (-t[1], t[0]))[:5]],
            "target_subpackages": [[k, v] for k, v in sorted(sub.items(), key=lambda t: (-t[1], t[0]))[:5]],
        })
    campaigns.sort(key=lambda c: (-c["violations"], c["id"]))

    # ---- modules, edges, DSM ------------------------------------------------------
    mod_loc = Counter()
    for c in classes.values():
        mod_loc[c["module"]] += c["loc"]
    modules_out = [{
        "id": f"m:{mn}", "name": mn, "layer": layer[mn], "instability": instab[mn],
        "classes": len(mod_classes[mn]), "loc": mod_loc[mn],
        "exposure": mraw[f"m:{mn}"]["exposure"], "fan_in_modules": mraw[f"m:{mn}"]["fan_in_modules"],
        "fan_out_modules": mraw[f"m:{mn}"]["fan_out_modules"],
        "boundary_breaks_in": mraw[f"m:{mn}"]["boundary_breaks_in"],
        "has_rule_test": mn in m["enforced"], "in_largest_scc": bool(sccs) and mn in sccs[0],
        "packages": sorted({c["subpackage"] for c in (classes[x] for x in mod_classes[mn]) if c["subpackage"]}),
        "top_classes": [classes[c]["name"] for c in sorted(
            mod_classes[mn], key=lambda c: (-raw["class"].get(c, {}).get("fan_in_modules", 0), c))[:8]],
        "rest_endpoints": sorted({p for c in mod_classes[mn] for p in classes[c]["request_mapping"]})[:12],
    } for mn in mods]
    dsm_order = sorted(mods, key=lambda mn: (layer[mn], mn))
    sdp_violations = 0
    edges_out = []
    for (a, b), w in sorted(mweights.items()):
        is_back = (a, b) in back_set
        brks = breaks_by_medge.get((a, b), 0)
        is_sdp = instab[a] < instab[b]
        if is_sdp:
            sdp_violations += 1
        flags = []
        if is_back:
            flags.append("cycle_edge")
        if brks > 0:
            flags.append("layer_violation")
        if is_sdp:
            flags.append("sdp_violation")
        edges_out.append([f"m:{a}", f"m:{b}", w, {"back_edge": is_back, "breaks": brks,
                                                  "sdp_violation": is_sdp, "flags": flags}])

    files_parsed = m["files_parsed"]
    ji, ti = m["java_imports"], m["ts_imports"]
    return {
        "schema": SCHEMA,
        "repo": {"name": cfg["name"], "sha": sha, "committed_at": committed_at, "github": github},
        "window": {"from": since, "to": until, "days": cfg.get("window_days", 365)},
        "parse_coverage": {
            "files": files_parsed, "files_ok": r4(1 - m["parse_errors"] / files_parsed) if files_parsed else 1.0,
            "java_imports_resolved": r4(ji["resolved"] / ji["internal"]) if ji["internal"] else 1.0,
            **({"php_imports_resolved": r4(m["php_imports"]["resolved"] / m["php_imports"]["internal"])
                if m["php_imports"]["internal"] else 1.0,
                "php_refs_resolved": r4(m["php_imports"]["refs_resolved"] / m["php_imports"]["refs_internal"])
                if m["php_imports"]["refs_internal"] else 1.0} if "php_imports" in m else {}),
            "ts_imports_resolved": r4(ti["resolved"] / ti["internal"]) if ti["internal"] else 1.0,
            **({"ruby": model_ruby.coverage(m["ruby"])} if "ruby" in m else {}),
        },
        "counts": {
            "java_main_files": sum(1 for c in classes.values() if c["lang"] == "java"),
            "java_loc": sum(c["loc"] for c in classes.values() if c["lang"] == "java"),
            "ts_files": len(ts_files), "ts_loc": sum(f["loc"] for f in ts_files.values()),
            "class_edges": len(cedges), "ts_edges": len(tedges), "modules": len(mods),
            "module_edges": len(mweights), "largest_scc": len(sccs[0]) if sccs else 0,
            "cross_module_imports": len(cross), "boundary_breaks": len(breaks), "back_edges": len(back),
            "sdp_violations": sdp_violations, "propagation_cost": prop_cost, "modularity_q": mod_q,
            "entities": len(entities),
            **({"php_classes": sum(1 for c in classes.values() if c["lang"] == "php"),
                "php_loc": sum(c["loc"] for c in classes.values() if c["lang"] == "php")} if "php_imports" in m else {}),
            # every language: product files/classes and LOC (Java, PHP, Ruby classes; TS/JS/Vue files)
            "languages": {lg: {"entities": sum(1 for e in (*classes.values(), *ts_files.values()) if e["lang"] == lg),
                               "loc": sum(e["loc"] for e in (*classes.values(), *ts_files.values()) if e["lang"] == lg)}
                          for lg in sorted({e["lang"] for e in (*classes.values(), *ts_files.values())})},
        },
        "churn": churn_stats,
        "deployables": deployables,
        "units": unit_view,
        "components": comp_view,
        "component_map": cmap,
        "module_map": mmap,
        "features": feats,
        "lens": lens,
        "facts_extra": fx,
        "rules": {"source": cfg.get("rules", {}).get("kind"), "allowed": sorted(allowed), "enforced": m["enforced"],
                  "rule": rule.describe()},
        "modules": modules_out,
        "module_edges": edges_out,
        "sccs": [s for s in sccs if len(s) > 1],
        "feedback_arc_set": [[f"m:{a}", f"m:{b}", mweights[(a, b)]] for a, b in back],
        "dsm": {"order": [f"m:{x}" for x in dsm_order]},
        "campaigns": campaigns,
        "fact_dimensions": FACT_DIMENSION,
        "entities": entities,
    }
