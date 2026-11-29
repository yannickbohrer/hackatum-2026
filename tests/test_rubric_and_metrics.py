"""Tests for ADR 0015 architecture metrics and ADR 0017 grounded LLM judge verifier."""

from __future__ import annotations

from faultline import explain, graphalgo, llm, report, repos
from faultline.analyze import analyze_snapshot
from fixture import CONFIG, make_fixture


def test_propagation_cost_and_instability():
    # Chain A -> B -> C: A reaches {A,B,C}=3, B reaches {B,C}=2, C reaches {C}=1 -> 6/9
    nodes = ["A", "B", "C"]
    edges = {("A", "B"): 5, ("B", "C"): 2}
    assert graphalgo.propagation_cost(nodes, edges) == round(6 / 9, 4)
    instab = graphalgo.instability(nodes, edges)
    assert instab == {"A": 1.0, "B": 0.5, "C": 0.0}
    # Adding C -> A creates a full cycle: propagation_cost = 1.0
    assert graphalgo.propagation_cost(nodes, {**edges, ("C", "A"): 1}) == 1.0


def test_newman_modularity_separates_clean_communities():
    # Two cliques (a1,a2,a3) and (b1,b2,b3) with no cross edges -> Q = 0.5
    edges = [("a1", "a2", 1), ("a2", "a3", 1), ("a1", "a3", 1),
             ("b1", "b2", 1), ("b2", "b3", 1), ("b1", "b3", 1)]
    part = {"a1": "A", "a2": "A", "a3": "A", "b1": "B", "b2": "B", "b3": "B"}
    assert graphalgo.newman_modularity(edges, part) == 0.5


def test_interval_citation_verifier_strips_invalid_and_flags_retry():
    raw = {
        "H3_JUSTIFIED_HUB": {"citations": [], "reasoning": "Not a hub", "verdict": "false"},
        "C1_MIXED_RESPONSIBILITY": {
            "citations": [
                {"file": "src/Foo.java", "start_line": 12, "end_line": 20},  # valid
                {"file": "src/Foo.java", "start_line": 90, "end_line": 95},  # outside allowed_ranges
                {"file": "src/Other.java", "start_line": 12, "end_line": 15},  # wrong file
            ],
            "reasoning": "Mixes HTTP and DB",
            "verdict": "true",
        },
        "C2_AVOIDABLE_CYCLE_LINK": {
            "citations": [{"file": "src/Foo.java", "start_line": 30, "end_line": 25}],  # start > end
            "reasoning": "Cycle link",
            "verdict": "true",
        },
        "C3_LAYER_LEAKAGE": {"citations": [], "reasoning": "None", "verdict": "false"},
        "H1_MONOLITHIC_METHOD": {"citations": [], "reasoning": "Unclear", "verdict": "abstain"},
        "H2_HIGH_BLAST_RADIUS_STATE": {"citations": [], "reasoning": "None", "verdict": "false"},
        "recommended_action": "Extract DB calls.",
    }
    checks, stats = explain.verify_rubric_output(raw, "src/Foo.java", [[1, 40], [120, 180]])
    assert len(checks["C1_MIXED_RESPONSIBILITY"]["citations"]) == 1
    assert checks["C1_MIXED_RESPONSIBILITY"]["citations"][0] == {"file": "src/Foo.java", "start_line": 12, "end_line": 20}
    assert stats["verified_citations"] == 1
    assert stats["stripped_citations"] == 3
    assert stats["failed_citation_checks"] == ["C2_AVOIDABLE_CYCLE_LINK"]


def test_justified_hub_and_severity():
    base = {cid: {"verdict": "false"} for cid in explain.CHECK_IDS}
    base["H3_JUSTIFIED_HUB"] = {"verdict": "true"}
    hub, count, sev = explain.compute_severity(base)
    assert hub is True and count == 0 and sev == "LOW"

    base["C3_LAYER_LEAKAGE"] = {"verdict": "true"}
    hub, count, sev = explain.compute_severity(base)
    assert hub is False and count == 1 and sev == "MEDIUM"

    base["C1_MIXED_RESPONSIBILITY"] = {"verdict": "true"}
    hub, count, sev = explain.compute_severity(base)
    assert hub is False and count == 2 and sev == "HIGH"


def test_retry_then_abstain_downgrade(monkeypatch):
    bad_output = {
        cid: {"citations": [], "reasoning": "No cite", "verdict": "false"} for cid in explain.CHECK_IDS
    }
    bad_output["C1_MIXED_RESPONSIBILITY"] = {
        "citations": [{"file": "src/Foo.java", "start_line": 500, "end_line": 510}],
        "reasoning": "Bad line range",
        "verdict": "true",
    }
    bad_output["recommended_action"] = "Split class."

    calls = []

    def fake_cached_complete(task, prompt_version, prompt, payload, schema, stats, stub_fn):
        calls.append(task)
        return bad_output, f"key-{len(calls)}"

    monkeypatch.setattr(llm, "cached_complete", fake_cached_complete)
    cand = {
        "finding_id": "f:abc",
        "stage5_rank": 1,
        "entity": {"id": "c:Foo", "kind": "class", "name": "Foo", "module": "core", "file": "src/Foo.java"},
        "dimension": "coupling",
        "score": 0.9,
        "file_path": "src/Foo.java",
        "node_id": "core.Foo",
        "structural_context": {"metrics": {}},
        "allowed_ranges": [[1, 50]],
        "slice_text": "1: class Foo {}",
        "snippets": [],
    }
    entry, meta = explain.judge_candidate(cand, "demo", "deadbeef", llm.Stats())
    assert calls == ["judge_rubric", "judge_rubric_retry"]
    assert meta["retries"] == 1
    assert meta["downgraded_to_abstain"] == 1
    c1 = next(c for c in entry["checks"] if c["check_id"] == "C1_MIXED_RESPONSIBILITY")
    assert c1["verdict"] == "abstain"


def test_end_to_end_stub_explain_on_fixture(tmp_path, monkeypatch):
    monkeypatch.setenv("FAULTLINE_LLM", "stub")
    fx = make_fixture(tmp_path / "repo", mutants=("upward_import", "new_cycle"))
    weights = repos.load_weights()
    a = analyze_snapshot(CONFIG, weights, fx["worktree"], fx["git_dir"], fx["sha"], fx["committed_at"])
    assert "propagation_cost" in a["counts"]
    assert "modularity_q" in a["counts"]
    assert all("instability" in m for m in a["modules"])
    rep = explain.build_explained_report(a, "sha0", {"static_runtime_s": 0.1}, fx["worktree"], top_n=5, weights=weights)
    assert isinstance(rep["fix_first"], list)
    assert rep["drift_report"] is None
    assert rep["receipt"]["llm_backend"] == "stub"
    for item in rep["fix_first"]:
        assert [c["check_id"] for c in item["checks"]] == explain.CHECK_IDS
        assert item["severity"] in ("HIGH", "MEDIUM", "LOW")
        assert isinstance(item["justified_hub"], bool)
        assert isinstance(item["rank_rationale"], str) and item["rank_rationale"]
        # the judgment's shape: measured facts, "so" a consequence, then a hedged cause or "no structural cause"
        assert ", so " in item["rank_rationale"]
        assert "It appears to" in item["rank_rationale"] or "No structural cause" in item["rank_rationale"]
        if item["first_cut_refactor"] is not None:
            assert item["first_cut_refactor"]["tactic"] in explain.TACTICS
            assert item["recommended_action"] == item["first_cut_refactor"]["action"]
    assert rep["repo_summary"] is not None
    assert rep["repo_summary"]["verified"] is True
    assert isinstance(rep["module_summaries"], dict)
    assert rep["receipt"]["summary_verified"] is True
    assert rep["receipt"]["dropped_summary_items"] == 0


def test_stage7_tactic_preconditions_and_citation_validation():
    checks = {cid: {"verdict": "false", "citations": []} for cid in explain.CHECK_IDS}
    checks["C3_LAYER_LEAKAGE"] = {"verdict": "true", "citations": [{"file": "src/ExamService.java", "start_line": 56, "end_line": 59}]}
    ctx = {
        "module": "exam",
        "stage5_rank": 1,
        "metrics": {"back_edge_imports": 0, "cyclomatic_complexity": 25, "fan_out": 4},
        "scc_context": {"in_cycle": False, "cycle_path": [], "cycle_imports": []},
        "layer_violations": [{"kind": "back_edge", "target": "assessment", "line": 56}],
    }
    cand = {
        "stage5_rank": 1,
        "file_path": "src/ExamService.java",
        "entity": {"name": "ExamService", "module": "exam"},
        "structural_context": ctx,
        "allowed_ranges": [[50, 70], [1410, 1460]],
        "slice_text": "56: import assessment.ComplaintRepository;\n1418: void getStatsForChecklist() {}",
    }
    kw, an = explain._candidate_grounding_sets(cand, checks, ["exam", "assessment"])

    # Valid extract_api_facade with grounded action and valid citations
    fc, errs, cstats = explain.verify_first_cut_refactor(
        {
            "tactic": "extract_api_facade",
            "action": "Route `ComplaintRepository` (lines 56-59) through `assessment` API.",
            "citations": [{"file": "src/ExamService.java", "start_line": 56, "end_line": 59}],
            "target_module": "",
        },
        "src/ExamService.java",
        cand["allowed_ranges"],
        ctx,
        checks,
        False,
        ["exam", "assessment"],
        kw,
        an,
    )
    assert errs == []
    assert fc is not None and fc["tactic"] == "extract_api_facade"
    assert cstats["verified_citations"] == 1

    # Invalid invert_dependency (no cycle/back-edge)
    fc_bad, errs_bad, _ = explain.verify_first_cut_refactor(
        {
            "tactic": "invert_dependency",
            "action": "Invert dependency on lines 56-59.",
            "citations": [{"file": "src/ExamService.java", "start_line": 56, "end_line": 59}],
            "target_module": "",
        },
        "src/ExamService.java",
        cand["allowed_ranges"],
        ctx,
        checks,
        False,
        ["exam", "assessment"],
        kw,
        an,
    )
    assert fc_bad is None
    assert any("invert_dependency" in e for e in errs_bad)

    # Invalid accept_as_intentional when not a justified hub
    fc_hub, errs_hub, _ = explain.verify_first_cut_refactor(
        {
            "tactic": "accept_as_intentional",
            "action": "Keep `ExamService` as is.",
            "citations": [],
            "target_module": "",
        },
        "src/ExamService.java",
        cand["allowed_ranges"],
        ctx,
        checks,
        False,
        ["exam", "assessment"],
        kw,
        an,
    )
    assert fc_hub is None
    assert any("accept_as_intentional" in e for e in errs_hub)

    # Invalid move_class targeting nonexistent or same module
    fc_mv, errs_mv, _ = explain.verify_first_cut_refactor(
        {
            "tactic": "move_class",
            "action": "Move `ExamService` (lines 56-59).",
            "citations": [{"file": "src/ExamService.java", "start_line": 56, "end_line": 59}],
            "target_module": "ghost_module",
        },
        "src/ExamService.java",
        cand["allowed_ranges"],
        ctx,
        checks,
        False,
        ["exam", "assessment"],
        kw,
        an,
    )
    assert fc_mv is None
    assert any("move_class" in e for e in errs_mv)


def test_stage7_rejects_hallucinated_numbers_and_identifiers_with_single_retry(monkeypatch):
    bad_stage7 = {
        **{cid: {"citations": [], "reasoning": "Clean", "verdict": "false"} for cid in explain.CHECK_IDS},
        "C3_LAYER_LEAKAGE": {
            "citations": [{"file": "src/Foo.java", "start_line": 10, "end_line": 15}],
            "reasoning": "Direct import breaks boundary.",
            "verdict": "true",
        },
        "rank_rationale": "Ranked #1 because `GhostHelper` has 999 violations.",
        "first_cut_refactor": {
            "tactic": "extract_api_facade",
            "action": "Extract `MadeUpClass` (lines 10-15) to reduce 888 breaks.",
            "citations": [{"file": "src/Foo.java", "start_line": 10, "end_line": 15}],
            "target_module": "",
        },
    }
    calls = []

    def fake_complete(task, prompt_version, prompt, payload, schema, stats, stub_fn):
        calls.append(task)
        return bad_stage7, f"k-{len(calls)}"

    monkeypatch.setattr(llm, "cached_complete", fake_complete)
    cand = {
        "finding_id": "f:1",
        "stage5_rank": 1,
        "entity": {"id": "c:Foo", "kind": "class", "name": "Foo", "module": "core", "file": "src/Foo.java"},
        "dimension": "coupling",
        "score": 0.9,
        "file_path": "src/Foo.java",
        "node_id": "core.Foo",
        "structural_context": {"module": "core", "metrics": {"fan_out": 2}},
        "allowed_ranges": [[1, 30]],
        "slice_text": "10: import other.InternalRepo;",
        "snippets": [],
    }
    entry, meta = explain.judge_candidate(cand, "demo", "deadbeef", llm.Stats(), known_modules=["core", "other"])
    assert calls == ["judge_rubric", "judge_rubric_retry"]
    assert meta["retries"] == 1
    assert entry["rank_rationale"] is None
    assert entry["first_cut_refactor"] is None
    # The dropped LLM refactor falls back to the deterministic action from the verified checks.
    assert entry["recommended_action"] == explain.derive_recommended_action(entry["checks"], False)
    assert entry["recommended_action"].startswith("Route access through the owning module's api/dto package")
    assert meta["abstained_rationale"] == 1
    assert meta["dropped_refactor"] == 1


def test_stage7_summary_verifier_drops_ungrounded_claims():
    facts = {
        "repo": "artemis",
        "counts": {"modules": 34, "largest_scc": 33},
        "declared_modules": ["exam", "assessment"],
        "judged_modules": [{"name": "exam", "instability": 0.49, "in_largest_scc": True}],
        "top_findings": [
            {
                "stage5_rank": 1,
                "name": "ExamService",
                "module": "exam",
                "failed_check_count": 3,
                "failed_checks": ["C1_MIXED_RESPONSIBILITY", "C3_LAYER_LEAKAGE", "H1_MONOLITHIC_METHOD"],
                "tactic": "extract_api_facade",
                "action": "Extract `getStatsForChecklist`.",
                "rank_rationale": "Ranked #1.",
                "metrics": {"cyclomatic_complexity": 25},
            }
        ],
    }
    raw = {
        "repo_summary": {
            "headline": "33 of 34 modules sit in one dependency cycle.",
            "bullets": [
                "`ExamService` (#1) confirmed 3 of 5 structural checks.",
                "Hallucinated claim with 9999 bugs in `NonExistentService`.",
            ],
        },
        "module_summaries": [
            {"module": "exam", "summary": "`exam` (I = 0.49) centers on `ExamService` with CCN 25."},
            {"module": "unknown_mod", "summary": "Should be dropped because module does not exist."},
        ],
    }
    repo_sum, mod_sums, meta = explain.verify_summaries(raw, facts)
    assert repo_sum is not None
    assert len(repo_sum["bullets"]) == 1
    assert "exam" in mod_sums and "unknown_mod" not in mod_sums
    assert meta["dropped_summary_items"] == 2
    assert meta["summary_verified"] is False


def test_ast_slicer_keeps_class_header_and_top_two_methods():
    imports = "\n".join(f"import com.example.pkg{i}.Dep{i};" for i in range(1, 96))
    body = """
public class BigService {
    private final Dep1 dep1;
    public BigService(Dep1 dep1) { this.dep1 = dep1; }

    public int helper() { return 1; }

    public int firstComplex(int x) {
        if (x > 1) { if (x > 2) { if (x > 3) { return 3; } return 2; } return 1; }
        return 0;
    }

    public int secondComplex(int y) {
        if (y > 1) { if (y > 2) { return 2; } return 1; }
        return 0;
    }
}
"""
    src = f"package com.example;\n{imports}\n{body}"
    decl_line = next(i for i, ln in enumerate(src.splitlines(), 1) if "public class BigService" in ln)
    assert decl_line > 90
    ranges, top_methods = report._ast_slice_intervals("src/BigService.java", src, {"decl": [decl_line, decl_line + 25]}, [12], 300)
    assert any(a <= decl_line <= b for a, b in ranges), f"class header at L{decl_line} missing from {ranges}"
    names = [m["name"] for m in top_methods]
    assert names == ["firstComplex", "secondComplex"], names
    for m in top_methods:
        assert any(a <= m["start"] <= b for a, b in ranges)


def test_judgment_lines_must_match_a_verified_citation():
    cite = {"file": "A.java", "start_line": 946, "end_line": 1001}
    checks = {cid: {"verdict": "false", "citations": []} for cid in explain.CHECK_IDS}
    checks["C1_MIXED_RESPONSIBILITY"] = {"verdict": "true", "citations": [cite]}
    ok = "`A` has 42 commits, so every change ripples. It appears to mix concerns (lines 946-1001)."
    assert explain.verify_judgment_lines(ok, checks) == []
    assert explain.verify_judgment_lines(ok.replace("946-1001", "950–990"), checks) == []   # inside, en dash
    assert explain.verify_judgment_lines(ok.replace("946-1001", "900-1001"), checks)              # starts outside
    # a citation that only backs a non-confirmed check does not count
    checks["C1_MIXED_RESPONSIBILITY"]["verdict"] = "abstain"
    assert explain.verify_judgment_lines(ok, checks)
