"""Mutation harness: planted flaws must reach the top N, noise decoys must stay out."""

from __future__ import annotations

import time

import pytest

from faultline import jsonio, repos
from faultline.analyze import analyze_snapshot

from fixture import CONFIG, DTO, MUTANT_EDGES, class_id, make_fixture

TOP_N = 5
WEIGHTS = repos.load_weights()
RESULTS: dict[str, dict[str, bool]] = {"mutants": {}, "decoys": {}}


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


def evidence_edges(finding: dict) -> set[tuple[str, str, str]]:
    """(detector, src, tgt) pairs that a finding's *converging* facts point at."""
    out = set()
    ent = finding["entity"]["id"]
    for fact in finding["facts"]:
        if not fact["converging"]:
            continue
        for ev in fact["evidence"]:
            if fact["id"] in ("back_edge_imports", "boundary_breaks_out") and "entity" in ev:
                out.add((fact["id"], ent, ev["entity"]))
            elif fact["id"] == "boundary_breaks_in" and "entity" in ev:
                if finding["entity"]["kind"] == "module":
                    out.add(("boundary_breaks_in_module", "*", ev["entity"]))
                else:
                    out.add((fact["id"], ev["entity"], ent))
            elif fact["id"] == "back_edge_weight":
                out.add((fact["id"], *ev["edge"]))
    return out


def planted_hits(analysis: dict, planted: list[tuple[str, str]], detectors: set[str]) -> list[tuple]:
    hits = []
    for f in analysis["findings"][:TOP_N]:
        for det, src, tgt in evidence_edges(f):
            if det not in detectors:
                continue
            for s, t in planted:
                sid, tid = class_id(s), class_id(t)
                if (det == "back_edge_weight" and (src, tgt) == (f"m:{module_of(sid)}", f"m:{module_of(tid)}")) \
                        or (det == "boundary_breaks_in_module" and tgt == tid) or (src, tgt) == (sid, tid):
                    hits.append((f["rank"], f["entity"]["id"], det))
    return hits


@pytest.fixture(scope="module")
def baseline(tmp_path_factory):
    return run(tmp_path_factory.mktemp("baseline"))


def test_baseline_is_clean(baseline):
    assert baseline["sccs"] == []
    assert baseline["feedback_arc_set"] == []
    assert baseline["counts"]["boundary_breaks"] == 0
    assert baseline["counts"]["java_main_files"] < 30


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
    RESULTS["mutants"][name] = bool(hits)
    assert hits, f"{name}: planted flaw not in top {TOP_N}: " + str(
        [(f["rank"], f["entity"]["id"]) for f in a["findings"][:TOP_N]])


def test_decoy_whitespace_reformat(tmp_path, baseline):
    a = run(tmp_path, decoys=("whitespace",))
    same = [(f["entity"]["id"], f["score"]) for f in a["findings"]] == \
           [(f["entity"]["id"], f["score"]) for f in baseline["findings"]]
    RESULTS["decoys"]["whitespace"] = same
    assert a["churn"]["dropped_whitespace_only"] == 1
    assert same, "a whitespace-only reformat of every file changed the ranking"


def test_decoy_clean_dto_hub(tmp_path):
    a = run(tmp_path, decoys=("dto_hub",))
    dto = class_id(DTO)
    top = [f["entity"]["id"] for f in a["findings"][:TOP_N]]
    fan_in = next(f for f in a["modules"] if f["name"] == "core")["fan_in_modules"]
    RESULTS["decoys"]["dto_hub"] = dto not in top
    assert fan_in >= 3
    assert dto not in top, f"clean DTO {dto} reached the top {TOP_N}"
