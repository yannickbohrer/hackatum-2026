"""Mutation harness on facts (ADR 0009): a planted flaw must show up as a rule-violation fact whose evidence
points at the planted edge; noise decoys must not create or change such facts."""

from __future__ import annotations

import time

import pytest

from faultline import jsonio, repos
from faultline.analyze import analyze_snapshot

from fixture import CONFIG, DTO, MUTANT_EDGES, class_id, make_fixture

WEIGHTS = repos.load_weights()
RESULTS: dict[str, dict[str, bool]] = {"mutants": {}, "decoys": {}}
VIOLATIONS = ("boundary_breaks_in", "boundary_breaks_out", "back_edge_imports", "back_edge_weight")


def run(tmp_path, mutants=(), decoys=()):
    t0 = time.perf_counter()
    fx = make_fixture(tmp_path / "repo", mutants, decoys)
    t1 = time.perf_counter()
    a = analyze_snapshot(CONFIG, WEIGHTS, fx["worktree"], fx["git_dir"], fx["sha"], fx["committed_at"])
    t2 = time.perf_counter()
    assert t2 - t1 < 1.0, f"fixture analysis took {t2 - t1:.2f}s"
    a["_timing"] = (t1 - t0, t2 - t1)
    return a


def module_of(cid: str) -> str:
    return cid.split(".")[3]


def evidence_edges(analysis: dict) -> set[tuple[str, str, str]]:
    """(detector, src, tgt) for every rule-violation fact in analysis.json › entities and its evidence."""
    out = set()
    for eid, e in analysis["entities"].items():
        for k, evs in e["evidence"].items():
            for ev in evs:
                if k in ("back_edge_imports", "boundary_breaks_out") and "entity" in ev:
                    out.add((k, eid, ev["entity"]))
                elif k == "boundary_breaks_in" and "entity" in ev:
                    out.add(("boundary_breaks_in_module", "*", ev["entity"]) if e["kind"] == "module"
                            else (k, ev["entity"], eid))
                elif k == "back_edge_weight":
                    out.add((k, *ev["edge"]))
    return out


def planted_hits(analysis: dict, planted: list[tuple[str, str]], detectors: set[str]) -> list[tuple]:
    hits = []
    for det, src, tgt in sorted(evidence_edges(analysis)):
        if det not in detectors:
            continue
        for s, t in planted:
            sid, tid = class_id(s), class_id(t)
            if (det == "back_edge_weight" and (src, tgt) == (f"m:{module_of(sid)}", f"m:{module_of(tid)}")) \
                    or (det == "boundary_breaks_in_module" and tgt == tid) or (src, tgt) == (sid, tid):
                hits.append((det, src, tgt))
    return hits


def violation_facts(analysis: dict) -> dict:
    return {eid: {k: v for k, v in e["facts"].items() if k in VIOLATIONS}
            for eid, e in analysis["entities"].items() if any(k in VIOLATIONS for k in e["facts"])}


@pytest.fixture(scope="module")
def baseline(tmp_path_factory):
    return run(tmp_path_factory.mktemp("baseline"))


def test_baseline_is_clean(baseline):
    assert baseline["sccs"] == []
    assert baseline["feedback_arc_set"] == []
    assert baseline["counts"]["boundary_breaks"] == 0
    assert baseline["counts"]["java_main_files"] < 30
    assert violation_facts(baseline) == {}                 # no rule-violation fact without a planted flaw
    assert "findings" not in baseline and all("score" not in e and "pct" not in e
                                              for e in baseline["entities"].values())   # facts only


def test_analysis_is_byte_identical(tmp_path, baseline):
    # fixed commit dates and authors make the fixture SHAs reproducible, so the whole file must match
    again = run(tmp_path)
    a, b = dict(again), dict(baseline)
    a.pop("_timing"), b.pop("_timing")
    assert jsonio.dumps(a) == jsonio.dumps(b)


@pytest.mark.parametrize("name,detectors", [
    ("upward_import", {"back_edge_imports", "back_edge_weight"}),
    ("new_cycle", {"back_edge_imports", "back_edge_weight"}),
    ("boundary_break", {"boundary_breaks_out", "boundary_breaks_in", "boundary_breaks_in_module"}),
])
def test_mutant_is_killed(tmp_path, name, detectors):
    a = run(tmp_path, mutants=(name,))
    hits = planted_hits(a, MUTANT_EDGES[name], detectors)
    if name == "new_cycle":
        assert ["billing", "shipping"] in a["sccs"], a["sccs"]
    # every planted edge must be visible as violation evidence, not just one of them
    planted_found = {(s, t) for s, t in MUTANT_EDGES[name]
                     if any(h[1:] == (class_id(s), class_id(t)) or h[0] in ("back_edge_weight", "boundary_breaks_in_module")
                            for h in hits)}
    # a cycle is cut at its cheapest edge (minimal feedback arc set), so one flagged edge of a 2-cycle is
    # enough; every other planted edge must be visible as violation evidence on its own
    need = 1 if name == "new_cycle" else len(MUTANT_EDGES[name])
    RESULTS["mutants"][name] = bool(hits) and len(planted_found) >= need
    assert hits, f"{name}: planted flaw has no violation fact pointing at it: {sorted(violation_facts(a))}"
    assert len(planted_found) >= need, (name, hits)


def test_decoy_whitespace_reformat(tmp_path, baseline):
    a = run(tmp_path, decoys=("whitespace",))
    same = {eid: e["facts"] for eid, e in a["entities"].items()} == \
           {eid: e["facts"] for eid, e in baseline["entities"].items()}
    RESULTS["decoys"]["whitespace"] = same
    assert a["churn"]["dropped_whitespace_only"] == 1
    assert same, "a whitespace-only reformat of every file changed some entity's facts"


def test_decoy_clean_dto_hub(tmp_path):
    a = run(tmp_path, decoys=("dto_hub",))
    dto = class_id(DTO)
    fan_in = next(f for f in a["modules"] if f["name"] == "core")["fan_in_modules"]
    dto_violations = violation_facts(a).get(dto, {})
    RESULTS["decoys"]["dto_hub"] = not dto_violations
    assert fan_in >= 3
    assert a["entities"][dto]["facts"].get("fan_in_modules", 0) >= 3      # it is a real hub …
    assert a["entities"][dto]["data_class"]                                # … recognised as data …
    assert not dto_violations, f"clean DTO {dto} got rule-violation facts: {dto_violations}"   # … and clean
