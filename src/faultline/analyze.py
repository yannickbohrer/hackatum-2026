"""Stage 1: deterministic facts → percentiles → fusion → ranked findings. No LLM, no clock."""

from __future__ import annotations

import hashlib
import math
from collections import Counter, defaultdict
from pathlib import Path

from . import deploy, frameworks, gitlog, graphalgo, model, units

SCHEMA = "faultline.analysis/2"

FACT_DIMENSION = {
    "fan_in_modules": "coupling", "fan_out_modules": "coupling", "boundary_breaks_in": "coupling",
    "boundary_breaks_out": "coupling", "back_edge_imports": "coupling", "exposure": "coupling",
    "back_edge_weight": "coupling", "churn": "change_risk", "complexity": "change_risk",
}


def r4(x: float) -> float:
    return float(round(x, 4))


def percentiles(values: dict[str, float]) -> dict[str, float]:
    """Mid-rank percentile within one population; a zero value never scores."""
    n = len(values)
    if not n:
        return {}
    counts = Counter(values.values())
    ordered = sorted(counts)
    below, acc = {}, 0
    for v in ordered:
        below[v] = acc
        acc += counts[v]
    return {k: (0.0 if v <= 0 else r4((below[v] + 0.5 * counts[v]) / n)) for k, v in values.items()}


def analyze_snapshot(cfg: dict, weights: dict, worktree: Path, git_dir: Path, sha: str, committed_at: str) -> dict:
    m = model.build(cfg, worktree, git_dir, sha)
    classes, cedges = m["classes"], m["class_edges"]
    deployables = deploy.discover(cfg, worktree, m["files"], classes)
    product_files = [f for f in m["files"] if not deploy.non_product(f, deployables["non_product_globs"])]
    unit_view = units.build(cfg, deployables, m, worktree, frameworks.detect(worktree, product_files))
    ts_files, tedges = m["ts_files"], m["ts_edges"]
    allowed = set(cfg.get("rules", {}).get("allowed", []))
    github = cfg.get("github")

    # ---- module graph (Java) ----------------------------------------------------
    mods, mweights = model.module_graph(classes, cedges)
    sccs = graphalgo.sccs(mods, mweights)
    order, back = graphalgo.feedback_arc_set(mods, mweights)
    back_set = set(back)
    layer = graphalgo.layers(mods, mweights, back)

    # boundary breaks: cross-module imports outside <target>.api/.domain/.dto
    cross, breaks = [], []
    for (a, b) in sorted(cedges):
        ma, mb = classes[a]["module"], classes[b]["module"]
        if ma == mb or ma == model.ROOT_MODULE:
            continue
        cross.append((a, b))
        if allowed and classes[b]["subpackage"] not in allowed:
            breaks.append((a, b))
    break_set = set(breaks)
    breaks_by_medge = Counter((classes[a]["module"], classes[b]["module"]) for a, b in breaks)

    # ---- churn ------------------------------------------------------------------
    since, until = gitlog.window(committed_at, cfg.get("window_days", 365))
    commits = gitlog.read_commits(git_dir, sha, since, until)
    churn, churn_stats = gitlog.churn(commits, weights["churn"])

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

    # ---- percentiles per population, fusion, scoring --------------------------------
    pct = {}
    for pop, ents in raw.items():
        names = sorted({k for f in ents.values() for k in f if not k.startswith("_")})
        for fact in names:
            for eid, p in percentiles({e: f[fact] for e, f in ents.items()}).items():
                pct.setdefault(eid, {})[fact] = p

    conv_pct = weights["convergence_pct"]
    fan_out_p90 = {eid: pct[eid].get("fan_out_modules", 0) >= conv_pct for eid in pct}
    findings, watch = [], 0
    for pop, ents in raw.items():
        for eid, facts in ents.items():
            p = pct[eid]
            fact_ids = sorted(k for k in facts if not k.startswith("_") and facts[k] > 0)
            converging = [k for k in fact_ids if p[k] >= conv_pct]
            if len(converging) < weights["min_convergence"]:
                watch += len(converging) == 1
                continue
            by_dim = Counter(FACT_DIMENSION[k] for k in converging)
            dim = sorted(by_dim, key=lambda d: (-by_dim[d], -max(p[k] for k in converging if FACT_DIMENSION[k] == d), d))[0]
            top3 = sorted((p[k] for k in fact_ids), reverse=True)[:3]
            factor = weights["dimension_weight"][dim]
            downweight = None
            if pop == "class" and model.is_data_class(classes[eid]) and not fan_out_p90[eid] and not facts.get("boundary_breaks_out"):
                factor *= weights["dto_factor"]
                downweight = "data class (DTO / record / JPA entity) without fan-out or outgoing boundary breaks"
            conv = len(converging)
            score = r4(sum(top3) / len(top3) * (0.5 + 0.25 * min(conv, 3)) * factor)
            findings.append({"pop": pop, "eid": eid, "dim": dim, "score": score, "conv": conv,
                             "fact_ids": fact_ids, "converging": converging, "downweight": downweight})
    findings.sort(key=lambda f: (-f["score"], f["eid"]))

    # ---- assemble findings ----------------------------------------------------------
    def entity_of(pop, eid):
        if pop == "module":
            return {"id": eid, "kind": "module", "name": eid[2:], "module": eid[2:], "file": None}
        e = classes[eid] if pop == "class" else ts_files[eid]
        return {"id": eid, "kind": "class" if pop == "class" else "ts_file", "name": e["name"],
                "module": e["module"], "file": e["file"], "lang": e["lang"], "loc": e["loc"],
                "type_kind": e["kind"], "annotations": e["annotations"]}

    def ev(items, ents, limit=5):
        return [{"entity": t, "file": ents[t]["file"] if t in ents else None,
                 "line": line} for t, line in items[:limit]]

    def fact_label(pop, eid, k, v, facts):
        if pop == "module":
            mname = eid[2:]
            return {
                "fan_in_modules": f"{v} other modules import classes of {mname}",
                "fan_out_modules": f"{mname} imports classes of {v} other modules",
                "exposure": f"{round(v * 100)}% of {mname}'s {len(mod_classes[mname])} classes are used by other modules",
                "boundary_breaks_in": f"{v} imports from other modules bypass {mname}'s api/domain/dto packages",
                "back_edge_weight": f"{v} imports on upward back-edges out of {mname}",
            }[k]
        ch = facts["_churn"] or {}
        return {
            "fan_in_modules": f"imported from {v} other modules",
            "fan_out_modules": f"imports from {v} other modules",
            "boundary_breaks_in": f"{v} imports from other modules bypass the api/domain/dto rule into this class",
            "boundary_breaks_out": f"{v} of its imports bypass another module's api/domain/dto packages",
            "back_edge_imports": f"{v} imports lie on upward back-edges of the module graph",
            "churn": f"{ch.get('commits', 0)} commits in the window ({ch.get('fix_commits', 0)} fixes), weighted churn {round(ch.get('weighted', 0.0), 2)}",
            "complexity": f"cyclomatic complexity {v} in total",
        }[k]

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
        return []

    def involved_modules(pop, eid, facts):
        if pop == "module":
            mname = eid[2:]
            return sorted({mname} | {b for (a, b) in back_set if a == mname})
        ents = classes if pop == "class" else ts_files
        own = ents[eid]["module"]
        return sorted({own} | {ents[t]["module"] for t, _ in facts.get("_bout", []) + facts.get("_back", [])})

    out_findings = []
    snippet_budget = weights["snippets"]
    for rank, f in enumerate(findings, 1):
        pop, eid = f["pop"], f["eid"]
        facts = raw[pop][eid]
        fid = "f:" + hashlib.sha1(f"{f['dim']}|{eid}".encode()).hexdigest()[:12]
        rec = {
            "id": fid, "rank": rank, "dimension": f["dim"], "score": f["score"], "convergence": f["conv"],
            "entity": entity_of(pop, eid), "downweight": f["downweight"],
            "facts": [{
                "id": k, "dimension": FACT_DIMENSION[k], "value": facts[k], "pct": pct[eid][k],
                "converging": k in f["converging"], "label": fact_label(pop, eid, k, facts[k], facts),
                "evidence": fact_evidence(pop, eid, k, facts),
            } for k in sorted(f["fact_ids"], key=lambda k: (-pct[eid][k], k))],
            "modules": involved_modules(pop, eid, facts),
        }
        if rank <= snippet_budget["top_findings"]:
            rec["snippets"] = snippets_for(pop, eid, f, facts, classes, ts_files, breaks, worktree, sha, github,
                                           snippet_budget["max_lines"])
            if pop != "module":
                e = (classes if pop == "class" else ts_files)[eid]
                rec["entity"]["members"] = sorted({m["name"] for t in e["types"] for m in t["methods"]}
                                                  | {fl for t in e["types"] for fl in t["fields"]}
                                                  | {t["name"].split(".")[-1] for t in e["types"]}
                                                  | {fn["name"] for fn in e.get("functions", [])})
        out_findings.append(rec)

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
            "id": f"camp:api:{mname}", "target_module": mname,
            "title": f"Put {mname} behind its api package",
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
        "id": f"m:{mn}", "name": mn, "layer": layer[mn], "classes": len(mod_classes[mn]), "loc": mod_loc[mn],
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
    edges_out = [[f"m:{a}", f"m:{b}", w, {"back_edge": (a, b) in back_set, "breaks": breaks_by_medge.get((a, b), 0)}]
                 for (a, b), w in sorted(mweights.items())]

    files_parsed = m["files_parsed"]
    ji, ti = m["java_imports"], m["ts_imports"]
    return {
        "schema": SCHEMA,
        "repo": {"name": cfg["name"], "sha": sha, "committed_at": committed_at, "github": github},
        "window": {"from": since, "to": until, "days": cfg.get("window_days", 365)},
        "parse_coverage": {
            "files": files_parsed, "files_ok": r4(1 - m["parse_errors"] / files_parsed) if files_parsed else 1.0,
            "java_imports_resolved": r4(ji["resolved"] / ji["internal"]) if ji["internal"] else 1.0,
            "ts_imports_resolved": r4(ti["resolved"] / ti["internal"]) if ti["internal"] else 1.0,
        },
        "counts": {
            "java_main_files": len(classes), "java_loc": sum(c["loc"] for c in classes.values()),
            "ts_files": len(ts_files), "ts_loc": sum(f["loc"] for f in ts_files.values()),
            "class_edges": len(cedges), "ts_edges": len(tedges), "modules": len(mods),
            "module_edges": len(mweights), "largest_scc": len(sccs[0]) if sccs else 0,
            "cross_module_imports": len(cross), "boundary_breaks": len(breaks), "back_edges": len(back),
            "findings": len(out_findings), "watch_list": watch,
        },
        "churn": churn_stats,
        "deployables": deployables,
        "units": unit_view,
        "rules": {"source": cfg.get("rules", {}).get("kind"), "allowed": sorted(allowed), "enforced": m["enforced"]},
        "modules": modules_out,
        "module_edges": edges_out,
        "sccs": [s for s in sccs if len(s) > 1],
        "feedback_arc_set": [[f"m:{a}", f"m:{b}", mweights[(a, b)]] for a, b in back],
        "dsm": {"order": [f"m:{x}" for x in dsm_order]},
        "campaigns": campaigns,
        "findings": out_findings,
    }


def _permalink(github, sha, path, a, b):
    return f"https://github.com/{github}/blob/{sha}/{path}#L{a}-L{b}" if github else None


def snippets_for(pop, eid, f, facts, classes, ts_files, breaks, worktree, sha, github, max_lines):
    """Pick evidence ranges (≤ max_lines in total) and embed their code."""
    ranges: list[tuple[str, int, int, str]] = []   # (file, start, end, why)
    if pop == "module":
        mname = eid[2:]
        into = [(a, b) for (a, b) in breaks if classes[b]["module"] == mname]
        tops = Counter(b for _, b in into).most_common()
        tops.sort(key=lambda t: (-t[1], t[0]))
        if tops:
            c = classes[tops[0][0]]
            ranges.append((c["file"], c["decl"][0], min(c["decl"][1], c["decl"][0] + 39), "most imported internal class"))
        seen = set()
        for a, b in sorted(into, key=lambda e: (-dict(tops).get(e[1], 0), e[0])):
            if a in seen or len(seen) >= 4:
                continue
            seen.add(a)
            line = next((i["line"] for i in classes[a]["imports"] if i["name"].startswith(classes[b]["fqn"])), 1)
            ranges.append((classes[a]["file"], max(1, line - 2), line + 2, "boundary-breaking import"))
    else:
        e = classes[eid] if pop == "class" else ts_files[eid]
        lines = sorted({ln for _, ln in facts["_bout"] + facts["_back"]})
        if lines:
            ranges.append((e["file"], max(1, lines[0] - 1), min(lines[-1] + 1, lines[0] + 30), "imports"))
        w = e["worst_fn"]
        if f["dim"] == "change_risk" and w:
            ranges.insert(0, (e["file"], w["start"], min(w["end"], w["start"] + 99), f"most complex function {w['name']}"))
        ranges.append((e["file"], e["decl"][0], min(e["decl"][1], e["decl"][0] + 59), "declaration"))
        if f["dim"] != "change_risk" and w:
            ranges.append((e["file"], w["start"], min(w["end"], w["start"] + 59), f"most complex function {w['name']}"))
    out, used, cache = [], 0, {}
    for path, a, b, why in ranges:
        if path not in cache:
            cache[path] = (worktree / path).read_text(errors="replace").splitlines()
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
