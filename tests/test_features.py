"""Roles and cross-tier features over a synthetic module map: name alignment, REST majority, ties, library
collapse, summed feature edges, role selection from candidates, determinism."""

import json

from faultline import features

ARTS = [{"id": "art:gradle:App", "name": "App", "type": "executable", "runtime": "server"},
        {"id": "art:angular:app", "name": "app", "type": "executable", "runtime": "browser"},
        {"id": "art:angular:ui", "name": "ui", "type": "library", "runtime": "library"}]


def _node(nid: str, art: str, n: int = 2, loc: int = 10):
    return {"id": nid, "name": nid[2:], "artifact": art, "classes": n, "files": n, "loc": loc}


def _imp(a, b, w, data=0, util=0, brk=0, back=False):
    return [a, b, w, {"kind": "imports", "data_only": data, "utility": util, "behaviour": w - data - util,
                      "breaks": brk, "back_edge": back}]


def _rest(a, b, w):
    return [a, b, w, {"kind": "rest", "breaks": 0, "back_edge": False}]


def _cand(name, a=False, b=False, c=False, fw=None, lang="java"):
    sig = {"A": {"pass": a, "evidence": ["x launches it"] if a else []}, "B": {"pass": b, "evidence": []},
           "C": {"pass": c, "inbound_behaviour_edges": 0 if c else 5}}
    return {"id": f"mod:App:{name}", "level": "module", "name": name, "artifact": "art:gradle:App", "lang": lang,
            "signals": sig, "passes": a + b + c, "framework": fw or {}}


def _map():
    S, W, L = "art:gradle:App", "art:angular:app", "art:angular:ui"
    nodes = [_node("m:exam", S, 3, 30), _node("m:Exam-Items (web)", W), _node("m:exam_items", S),
             _node("m:exam (web)", W, 4, 40), _node("m:grading", S), _node("m:billing", S),
             _node("m:dashboard (web)", W), _node("m:split (web)", W), _node("m:lonely (web)", W),
             _node("m:worker", S), _node("m:ui:button (web)", L, 1, 5), _node("m:ui:table (web)", L, 2, 7)]
    edges = [_rest("m:exam (web)", "m:exam", 9), _rest("m:exam (web)", "m:grading", 1),
             _rest("m:dashboard (web)", "m:grading", 3), _rest("m:dashboard (web)", "m:billing", 2),
             _rest("m:split (web)", "m:grading", 2), _rest("m:split (web)", "m:billing", 2),
             _imp("m:exam", "m:grading", 5, data=2, util=1, brk=1), _imp("m:exam_items", "m:grading", 3, back=True),
             _imp("m:grading", "m:exam", 2, back=True), _imp("m:exam (web)", "m:ui:button (web)", 4),
             _imp("m:exam (web)", "m:ui:table (web)", 1), _imp("m:ui:button (web)", "m:ui:table (web)", 7)]
    return {"nodes": nodes, "edges": edges, "entity_node": {}}


def _units(cands=(), droles=()):
    return {"artifacts": ARTS, "candidates": list(cands), "deployment_roles": list(droles),
            "variants": {"any_one": {"components": [c["id"] for c in cands if c["passes"] >= 1]}}}


def _feat(out, fid):
    return next(f for f in out["features"] if f["id"] == fid)


def test_name_alignment_normalises_case_dash_plural():
    out = features.build(_map(), _units(), {}, {})
    exam = _feat(out, "feat:exam")
    assert [p["module"] for p in exam["parts"]] == ["m:exam", "m:exam (web)"]
    assert exam["alignment"]["web"][0]["method"] == "name"
    assert exam["size"] == {"classes": 7, "files": 7, "loc": 70}
    items = _feat(out, "feat:exam_items")   # `Exam-Items` ↔ `exam_items`
    assert {p["module"] for p in items["parts"]} == {"m:exam_items", "m:Exam-Items (web)"}


def test_rest_majority_alignment():
    out = features.build(_map(), _units(), {}, {})
    g = _feat(out, "feat:grading")
    web = g["alignment"]["web"]
    assert web == [{"module": "m:dashboard (web)", "method": "rest", "rest_calls_to_server": 3,
                    "rest_calls_total": 5, "samples": []}]


def test_tie_is_ambiguous_and_stays_single_tier():
    out = features.build(_map(), _units(), {}, {})
    assert out["ambiguous"] == [{"module": "m:split (web)", "reason": "tie", "rest_calls_total": 4,
                                 "candidates": [{"module": "m:billing", "calls": 2}, {"module": "m:grading", "calls": 2}]}]
    assert _feat(out, "feat:split")["alignment"] == {"method": "single_tier"}
    assert _feat(out, "feat:lonely")["tiers"] == ["web"]
    assert out["counts"]["web_aligned_by_name"] == 2 and out["counts"]["web_aligned_by_rest"] == 1


def test_no_strict_majority_is_ambiguous():
    m = _map()
    m["edges"].append(_rest("m:dashboard (web)", "m:worker", 1))   # 3 of 6 is not a strict majority
    out = features.build(m, _units(), {}, {})
    amb = {a["module"]: a for a in out["ambiguous"]}
    assert amb["m:dashboard (web)"]["reason"] == "no_strict_majority"


def test_library_collapses_into_one_feature():
    out = features.build(_map(), _units(), {}, {})
    ui = _feat(out, "feat:ui")
    assert ui["alignment"] == {"method": "library", "artifact": "art:angular:ui"}
    assert ui["tiers"] == ["library"] and len(ui["parts"]) == 2 and ui["size"]["loc"] == 12
    assert ui["internal"]["imports"] == 7
    assert not any(f["id"].startswith("feat:ui:") for f in out["features"])


def test_feature_edges_are_summed():
    out = features.build(_map(), _units(), {}, {})
    e = {(x["source"], x["target"], x["kind"]): x for x in out["feature_edges"]}
    eg = e[("feat:exam", "feat:grading", "imports")]
    assert (eg["weight"], eg["data_only"], eg["utility"], eg["behaviour"], eg["breaks"], eg["module_edges"]) == \
        (5, 2, 1, 2, 1, 1)
    assert e[("feat:exam", "feat:ui", "imports")]["weight"] == 5      # two module edges into one library feature
    assert e[("feat:exam", "feat:ui", "imports")]["module_edges"] == 2
    assert e[("feat:exam", "feat:grading", "rest")]["weight"] == 1
    assert _feat(out, "feat:exam")["internal"]["rest_calls"] == 9
    back = e[("feat:grading", "feat:exam", "imports")]
    assert back["back_edges"] == 1 and back["back_edge_weight"] == 2
    assert ["feat:exam", "feat:grading"] in out["feature_sccs"]
    assert _feat(out, "feat:exam")["scc"] == _feat(out, "feat:grading")["scc"] is not None


def test_roles_from_candidates():
    cands = [_cand("worker", c=True, fw={"spring:worker": "process (deployed alone)"}),
             _cand("exam", fw={"spring:exam": "switch"}), _cand("grading"),
             _cand("billing", a=True), _cand("ghost", fw={"spring:ghost": "process"})]
    droles = [{"artifact": "art:gradle:App", "distinguishing_keys": ["PROFILES"], "workloads": [
        {"workload": "main", "kind": "StatefulSet", "file": "k8s/main.yaml", "container": "app",
         "distinguishing_config": {"PROFILES": "prod,exam,grading{{ if .worker }}worker{{ end }}"}},
        {"workload": "workers", "kind": "StatefulSet", "file": "k8s/w.yaml", "container": "app",
         "distinguishing_config": {"PROFILES": "prod,worker", "PATH": "$(GRADING_DIR)"}}]}]
    out = features.build(_map(), _units(cands, droles), {}, {})
    roles = {r["name"]: r for r in out["roles"]}
    assert sorted(roles) == ["billing", "worker"]
    assert roles["worker"]["selected_by"] == ["workload_alone"] and roles["worker"]["modules"] == ["m:worker"]
    assert roles["billing"]["selected_by"] == ["signal_a"]
    assert _feat(out, "feat:worker")["roles"] == ["role:App:worker"]
    ns = {n["candidate"]: n for n in out["not_selected_roles"]}
    assert "named only together with other modules by main" in ns["mod:App:exam"]["reason"]
    assert "no production workload names it" in ns["mod:App:ghost"]["reason"]
    assert [w["workload"] for w in out["shared_workloads"]] == ["main"]


def test_deterministic():
    a = features.build(_map(), _units([_cand("worker", c=True)]), {}, {})
    b = features.build(_map(), _units([_cand("worker", c=True)]), {}, {})
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
