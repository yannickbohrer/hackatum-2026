"""The hierarchy above declared modules (ADR 0018): runtime roles and cross-tier features. Facts only.

    system → deployable artifacts → runtime roles → features (server part + web part) → declared modules → entities

Module-level facts (`module_map`) stay the source of truth. Roles and features only group module nodes and sum
their facts; nothing here is a score, rank or threshold, and nothing is guessed.

Roles (no new detection logic, ADR 0013). A module-level role candidate from `units.build` is shown as a role node
when production deployment sets it apart, i.e. at least one of:
  * `signal_a`        its own Signal A passes (a production descriptor builds or launches its code);
  * `workload_alone`  a production workload of its artifact (`deployment_roles`) is configured for it alone: the
                      workload's distinguishing configuration values name this module and no other module of the
                      artifact. Values are split into tokens after dropping template / variable references
                      (`{{ … }}`, `$(…)`, `${…}`), which are not configuration but pointers to it. A workload that
                      names several modules (e.g. a main process with a profile list) is listed under
                      `shared_workloads` and selects none of them.
Framework readers only verify (`framework` is copied, never used to select). Every module candidate with any
role hint (a passing A/B signal, a framework process role, or a workload naming it) that is not selected is
listed in `not_selected` with its signal values, so the reason is visible.

Features. Tiers come from the owning artifact: `web` (runtime browser), `library` (type library), else `server`.
  1. name      a web module joins the server module with the same normalised name (case, `-`/`_` dropped,
               one trailing plural `s` dropped): `exam (web)` ↔ `exam`.
  2. rest      otherwise it joins the server module holding the strict majority (> half) of its REST calls
               (module_map edges of kind `rest`, weight = calls).
  3. ambiguous a name shared by several server modules, a tie for the top REST target, or no strict majority is
               listed in `ambiguous` with the candidate counts; the module stays a single-tier feature.
  Every module of a library artifact collapses into one feature per library (`tier: library`).
  Unaligned modules are single-tier features. Feature id `feat:<name>`; the name is the server module's
  (or the library artifact's) name; a clash is resolved by suffixing the tier / artifact name.

Feature edges sum the module_map edges between parts of different features: imports keep weight, data_only,
utility, behaviour, breaks, the number of module edges that are back edges and their weight; REST edges keep the
calls. Imports and REST between parts of one feature are reported on the feature (`internal`). Feature cycles are
the SCCs of the feature import graph (`graphalgo.sccs`).
"""

from __future__ import annotations

import re
from collections import defaultdict

from . import graphalgo

WEB = " (web)"
REF = re.compile(r"\{\{.*?\}\}|\$\(.*?\)|\$\{.*?\}", re.S)
SPLIT = re.compile(r"[^a-z0-9_-]+")
SAMPLES = 3   # listing cap for REST evidence samples (display only; the counts are complete)


def _module(nid: str) -> str:
    """Declared module name of a map node id (`m:exam (web)` → `exam`)."""
    s = nid[2:] if nid.startswith("m:") else nid
    return s[: -len(WEB)] if s.endswith(WEB) else s


def norm(name: str) -> str:
    """Normalised module name for cross-tier identity: lower case, `-`/`_` dropped, one plural `s` dropped."""
    s = re.sub(r"[-_]", "", name.lower())
    return s[:-1] if len(s) > 3 and s.endswith("s") and not s.endswith("ss") else s


def _tokens(value) -> set[str]:
    return {t for t in SPLIT.split(REF.sub(" ", str(value)).lower()) if t}


# ---- roles ------------------------------------------------------------------------------------------------

def roles(unit_view: dict, node_ids: set[str]) -> dict:
    """Role nodes selected from the existing candidates by production deployment evidence (see module doc)."""
    cands = [c for c in unit_view.get("candidates", []) if c.get("level") == "module"]
    variants = unit_view.get("variants", {})
    selected_by = {c["id"]: sorted(v for v, rec in variants.items() if c["id"] in rec.get("components", []))
                   for c in cands}

    def node_of(c: dict) -> str | None:
        nid = "m:" + c["name"] + (WEB if c.get("lang") == "ts" else "")
        return nid if nid in node_ids else None

    by_art = defaultdict(list)
    for c in cands:
        by_art[c["artifact"]].append(c)
    named: dict[str, list[dict]] = defaultdict(list)   # candidate id → workloads configured for it alone
    shared = []
    for dr in sorted(unit_view.get("deployment_roles", []), key=lambda r: r["artifact"]):
        mods = {c["name"].lower(): c for c in by_art.get(dr["artifact"], [])}
        for w in sorted(dr["workloads"], key=lambda w: (w["workload"], w["container"])):
            hits = {}
            for k, v in sorted(w.get("distinguishing_config", {}).items()):
                for t in sorted(_tokens(v) & set(mods)):
                    hits.setdefault(mods[t]["id"], k)
            rec = {"workload": w["workload"], "container": w["container"], "file": w["file"], "kind": w["kind"],
                   "names": [{"candidate": cid, "config_key": k} for cid, k in sorted(hits.items())]}
            if len(hits) == 1:
                named[next(iter(hits))].append(rec)
            elif hits:
                shared.append({"artifact": dr["artifact"], **rec})

    def summary(c: dict) -> dict:
        s = c["signals"]
        out = {"A": s["A"]["pass"], "B": s["B"]["pass"], "C": s["C"]["pass"], "passes": c["passes"],
               "inbound_behaviour_edges": s["C"].get("inbound_behaviour_edges"),
               "variants": selected_by[c["id"]], "framework": dict(sorted(c.get("framework", {}).items()))}
        return out

    out, not_selected = [], []
    for c in sorted(cands, key=lambda c: c["id"]):
        nid = node_of(c)
        reasons = (["signal_a"] if c["signals"]["A"]["pass"] else []) + (["workload_alone"] if named.get(c["id"]) else [])
        if reasons and nid:
            out.append({"id": "role:" + c["id"][4:], "name": c["name"], "artifact": c["artifact"], "candidate": c["id"],
                        "modules": [nid], "selected_by": reasons, "signals": summary(c),
                        "evidence": {"signal_a": c["signals"]["A"]["evidence"], "workloads": named.get(c["id"], [])}})
            continue
        in_shared = sorted(w["workload"] for w in shared if any(n["candidate"] == c["id"] for n in w["names"]))
        hint = c["signals"]["A"]["pass"] or c["signals"]["B"]["pass"] or in_shared or \
            any(v.startswith("process") for v in c.get("framework", {}).values())
        if hint:
            why = ("no map node for the candidate" if reasons else
                   "Signal A fails and no production workload is configured for it alone" +
                   (f"; named only together with other modules by {', '.join(in_shared)}" if in_shared else
                    "; no production workload names it"))
            not_selected.append({"candidate": c["id"], "module": nid, "reason": why, "signals": summary(c)})
    return {"roles": out, "not_selected": not_selected, "shared_workloads": shared}


# ---- features ---------------------------------------------------------------------------------------------

def _tier(node: dict, arts: dict[str, dict]) -> str:
    a = arts.get(node.get("artifact") or "")
    if a and a.get("type") == "library":
        return "library"
    if (a and a.get("runtime") == "browser") or node["id"].endswith(WEB):
        return "web"
    return "server"


def _samples(module_map: dict, rest: dict, web: str, server: str) -> list[str]:
    en = module_map.get("entity_node", {})
    hits = sorted((l["client_file"], l["line"], l["endpoint"]) for l in rest.get("links", [])
                  if en.get(f"f:{l['client_file']}") == web and en.get(l.get("server_class", "")) == server)
    return [f"{f}:{n} → {ep}" for f, n, ep in hits[:SAMPLES]]


def build(module_map: dict, unit_view: dict, rest: dict, cfg: dict | None = None) -> dict:
    """Roles and cross-tier features over the declared module map.

    Inputs: `module_map` (analysis.json › module_map: nodes, edges [src, dst, weight, attrs], entity_node),
    `unit_view` (units.build output: artifacts, candidates, deployment_roles, variants), `rest`
    (facts_extra.rest; only its `links` are read, for evidence samples), `cfg` (repo config; not read, kept for a
    uniform stage signature). Returns {roles, not_selected_roles, shared_workloads, features, feature_edges,
    feature_sccs, ambiguous, counts}, everything sorted, deterministic, facts only.
    """
    arts = {a["id"]: a for a in unit_view.get("artifacts", [])}
    nodes = {n["id"]: n for n in module_map.get("nodes", [])}
    tier = {nid: _tier(n, arts) for nid, n in nodes.items()}
    rest_out: dict[str, dict[str, int]] = defaultdict(dict)
    for src, dst, w, at in module_map.get("edges", []):
        if at.get("kind") == "rest":
            rest_out[src][dst] = rest_out[src].get(dst, 0) + w

    servers_by_name = defaultdict(list)
    for nid in sorted(nodes):
        if tier[nid] == "server":
            servers_by_name[norm(_module(nid))].append(nid)

    # group key → parts; a server module (or library artifact) anchors a group
    anchor: dict[str, str] = {}          # module node → group key
    method: dict[str, dict] = {}         # web module → alignment record
    ambiguous = []
    for nid in sorted(nodes):
        if tier[nid] == "server":
            anchor[nid] = nid
        elif tier[nid] == "library":
            anchor[nid] = "lib:" + nodes[nid]["artifact"]
    for nid in sorted(n for n in nodes if tier[n] == "web"):
        calls = rest_out.get(nid, {})
        total = sum(calls.values())
        cand = servers_by_name.get(norm(_module(nid)), [])
        if len(cand) == 1:
            s = cand[0]
            anchor[nid] = s
            method[nid] = {"method": "name", "server": s, "rest_calls_to_server": calls.get(s, 0),
                           "rest_calls_total": total}
            continue
        if len(cand) > 1:
            ambiguous.append({"module": nid, "reason": "name_shared_by_several_server_modules",
                              "candidates": [{"module": s, "calls": calls.get(s, 0)} for s in cand],
                              "rest_calls_total": total})
            anchor[nid] = nid
            continue
        ranked = sorted(((c, s) for s, c in calls.items() if tier.get(s) == "server"), key=lambda t: (-t[0], t[1]))
        if not ranked:
            anchor[nid] = nid
            continue
        top, s = ranked[0]
        if 2 * top > total and (len(ranked) == 1 or ranked[1][0] < top):
            anchor[nid] = s
            method[nid] = {"method": "rest", "server": s, "rest_calls_to_server": top, "rest_calls_total": total,
                           "samples": _samples(module_map, rest, nid, s)}
        else:
            reason = "tie" if len(ranked) > 1 and ranked[1][0] == top else "no_strict_majority"
            ambiguous.append({"module": nid, "reason": reason, "rest_calls_total": total,
                              "candidates": [{"module": m, "calls": c} for c, m in ranked]})
            anchor[nid] = nid

    groups: dict[str, list[str]] = defaultdict(list)
    for nid in sorted(nodes):
        groups[anchor[nid]].append(nid)

    def base_name(key: str) -> str:
        return arts.get(key[4:], {}).get("name", key[4:]) if key.startswith("lib:") else _module(key)

    names = defaultdict(list)
    for key in sorted(groups):
        names[base_name(key)].append(key)
    def label(key: str) -> str:
        return "library" if key.startswith("lib:") else tier[key]

    fid_of = {}
    for name, keys in sorted(names.items()):
        for key in keys:   # a clash is suffixed with the tier, then with the artifact name
            if len(keys) == 1:
                fid_of[key] = f"feat:{name}"
            elif sum(1 for k in keys if label(k) == label(key)) == 1:
                fid_of[key] = f"feat:{name} ({label(key)})"
            else:
                art = key[4:] if key.startswith("lib:") else nodes[key].get("artifact") or ""
                fid_of[key] = f"feat:{name} ({label(key)}, {art})"
    feat_of = {nid: fid_of[anchor[nid]] for nid in nodes}

    feats = {}
    for key, parts in groups.items():
        fid = fid_of[key]
        tiers = sorted({tier[p] for p in parts})
        web_parts = [p for p in parts if tier[p] == "web"]
        if key.startswith("lib:"):
            align = {"method": "library", "artifact": key[4:]}
        elif web_parts and key in nodes and tier[key] == "server":
            align = {"method": "cross_tier", "server": key,
                     "web": [{"module": p, **{k: v for k, v in method[p].items() if k != "server"}} for p in web_parts]}
        else:
            align = {"method": "single_tier"}
        feats[fid] = {
            "id": fid, "name": base_name(key), "tiers": tiers,
            "artifacts": sorted({nodes[p]["artifact"] for p in parts if nodes[p].get("artifact")}),
            "parts": [{"tier": tier[p], "module": p} for p in sorted(parts, key=lambda p: (tier[p] != "server", p))],
            "size": {k: sum(nodes[p].get(k, 0) or 0 for p in parts) for k in ("classes", "files", "loc")},
            "alignment": align,
            "internal": {"import_edges": 0, "imports": 0, "rest_edges": 0, "rest_calls": 0},
            "roles": [], "scc": None,
        }

    # feature edges: sums of module edges between parts of different features
    agg: dict[tuple[str, str, str], dict] = {}
    for src, dst, w, at in sorted(module_map.get("edges", []), key=lambda e: (e[0], e[1], e[3].get("kind", ""))):
        fa, fb, kind = feat_of.get(src), feat_of.get(dst), at.get("kind", "imports")
        if not fa or not fb:
            continue
        if fa == fb:
            it = feats[fa]["internal"]
            it["rest_edges" if kind == "rest" else "import_edges"] += 1
            it["rest_calls" if kind == "rest" else "imports"] += w
            continue
        rec = agg.setdefault((fa, fb, kind), {"source": fa, "target": fb, "kind": kind, "weight": 0,
                                              "module_edges": 0, "breaks": 0, "back_edges": 0, "back_edge_weight": 0}
                             | ({"data_only": 0, "utility": 0, "behaviour": 0} if kind == "imports" else {}))
        rec["weight"] += w
        rec["module_edges"] += 1
        rec["breaks"] += at.get("breaks", 0)
        if at.get("back_edge"):
            rec["back_edges"] += 1
            rec["back_edge_weight"] += w
        if kind == "imports":
            for k in ("data_only", "utility", "behaviour"):
                rec[k] += at.get(k, 0)
    fedges = [agg[k] for k in sorted(agg)]

    imp = {(e["source"], e["target"]): e["weight"] for e in fedges if e["kind"] == "imports"}
    fsccs = [c for c in graphalgo.sccs(sorted(feats), imp) if len(c) > 1]
    for i, comp in enumerate(fsccs):
        for f in comp:
            feats[f]["scc"] = i

    r = roles(unit_view, set(nodes))
    for role in r["roles"]:
        for nid in role["modules"]:
            feats[feat_of[nid]]["roles"].append(role["id"])
        role["features"] = sorted({feat_of[nid] for nid in role["modules"]})
    for f in feats.values():
        f["roles"] = sorted(set(f["roles"]))

    flist = [feats[k] for k in sorted(feats)]
    by_web = [w for f in flist if f["alignment"]["method"] == "cross_tier" for w in f["alignment"]["web"]]
    counts = {
        "features": len(flist), "modules": len(nodes),
        "cross_tier": sum(1 for f in flist if f["alignment"]["method"] == "cross_tier"),
        "library": sum(1 for f in flist if f["alignment"]["method"] == "library"),
        "single_tier": {t: sum(1 for f in flist if f["alignment"]["method"] == "single_tier" and f["tiers"] == [t])
                        for t in ("server", "web")},
        "web_modules": sum(1 for t in tier.values() if t == "web"),
        "web_aligned_by_name": sum(1 for w in by_web if w["method"] == "name"),
        "web_aligned_by_rest": sum(1 for w in by_web if w["method"] == "rest"),
        "web_ambiguous": len(ambiguous),
        "feature_edges": len(fedges), "feature_import_edges": len(imp),
        "feature_rest_edges": sum(1 for e in fedges if e["kind"] == "rest"),
        "feature_sccs": len(fsccs), "largest_feature_scc": max((len(c) for c in fsccs), default=0),
        "roles": len(r["roles"]),
    }
    return {"roles": r["roles"], "not_selected_roles": r["not_selected"], "shared_workloads": r["shared_workloads"],
            "features": flist, "feature_edges": fedges, "feature_sccs": fsccs,
            "ambiguous": sorted(ambiguous, key=lambda a: a["module"]), "counts": counts}
