"""report.json for the frontend: the faultline.report/2 contract of web/src/types.ts, mock ranking marked."""

from __future__ import annotations

from faultline import jsonio, repos
from faultline.analyze import analyze_snapshot
from faultline.report import SCHEMA, build_report

from fixture import CONFIG, make_fixture

# keys web/src/types.ts declares as required on Report / counts / receipt / Module / Finding / Fact
REPORT_KEYS = {"schema", "repo", "window", "analysis", "counts", "receipt", "modules", "module_edges",
               "module_roles", "dsm", "campaigns", "findings"}
COUNTS = {"java_main_files", "java_loc", "ts_files", "ts_loc", "class_edges", "modules", "module_edges",
          "largest_scc", "cross_module_imports", "boundary_breaks", "back_edges", "sdp_violations",
          "propagation_cost", "modularity_q", "findings"}
RECEIPT = {"loc", "static_runtime_s", "llm_backend", "model", "llm_calls", "cache_hits", "cost_eur",
           "citations_verified", "judged", "abstained", "dropped", "parse_coverage"}
MODULE = {"id", "name", "layer", "classes", "loc", "exposure", "fan_in_modules", "fan_out_modules",
          "boundary_breaks_in", "has_rule_test", "in_largest_scc", "top_classes"}
FINDING = {"id", "dimension", "downweight", "entity", "facts", "modules"}
FACT = {"id", "dimension", "value", "label"}


def _report(tmp_path, mutants=("boundary_break", "new_cycle")):
    fx = make_fixture(tmp_path / "repo", mutants)
    a = analyze_snapshot(CONFIG, repos.load_weights(), fx["worktree"], fx["git_dir"], fx["sha"], fx["committed_at"])
    return a, build_report(a, "0" * 64, {"static_runtime_s": 1.5}, fx["worktree"])


def test_report_contract(tmp_path):
    a, r = _report(tmp_path)
    assert REPORT_KEYS <= set(r) and r["schema"] == SCHEMA
    assert COUNTS <= set(r["counts"]) <= COUNTS | {"languages", "php_classes", "php_loc"} and r["counts"]["findings"] == len(r["findings"])
    assert RECEIPT <= set(r["receipt"]) and r["receipt"]["llm_backend"] == "none"
    assert isinstance(r["receipt"]["citations_verified"], str)
    assert set(r["receipt"]["parse_coverage"]) == {"files", "files_ok"}
    assert all(MODULE <= set(m) for m in r["modules"])
    assert set(r["module_roles"]) == {m["id"] for m in r["modules"]}
    assert all(isinstance(e, list) and len(e) == 4 and {"back_edge", "breaks"} <= set(e[3]) for e in r["module_edges"])
    assert r["findings"], "the planted flaws must produce findings"
    for f in r["findings"]:
        assert FINDING <= set(f) and f["dimension"] in ("coupling", "change_risk")
        assert set(f["entity"]) == {"id", "kind", "name", "module", "file"}
        assert all(FACT <= set(x) for x in f["facts"]) and f["judgment"] is None
    assert [f["rank"] for f in r["findings"]] == list(range(1, len(r["findings"]) + 1))
    assert any(f.get("snippets") for f in r["findings"][:10])
    assert "components" in r and "units" in r                 # forward-compatible hooks


def test_deterministic_ranking_metadata(tmp_path):
    _, r = _report(tmp_path)
    assert r["ranking"]["mock"] is False
    assert r["ranking"]["method"] == "deterministic_multi_dimension"
    assert all(f["mock"] is False for f in r["findings"])
    scores = [f["score"] for f in r["findings"]]
    assert scores == sorted(scores, reverse=True)


def test_report_is_deterministic(tmp_path):
    _, r1 = _report(tmp_path / "a")
    _, r2 = _report(tmp_path / "b")
    strip = lambda r: jsonio.dumps({k: v for k, v in r.items() if k not in ("repo",)})
    assert strip(r1) == strip(r2)


def test_foundation_is_declared_modules_fallback(tmp_path):
    a, r = _report(tmp_path)
    # fixture repo has no build files/artifacts, so component_map is empty and report falls back to module_map
    assert r["foundation"] == "declared_modules"
    java = {m["name"] for m in a["modules"]}
    assert java <= {m["name"] for m in r["modules"]}   # every declared Java module is a map node
    assert r["counts"]["boundary_breaks"] == a["counts"]["boundary_breaks"]   # nothing absorbed


def test_dimension_rankings_structure_and_determinism(tmp_path):
    a, r = _report(tmp_path)
    dr = r["dimension_rankings"]
    assert set(dr) == {"coupling", "change_risk", "code_smells", "hidden_coupling"}
    for dim, items in dr.items():
        assert [f["rank"] for f in items] == list(range(1, len(items) + 1))
        keys = [(-f["score"], f["entity"]["id"]) for f in items]
        assert keys == sorted(keys), f"{dim} not sorted by (-score, entity_id)"
        for f in items:
            assert f["dimension"] == dim
            assert round(f["score"], 4) == f["score"]
            assert FINDING <= set(f)
    assert dr["coupling"], "coupling ranking must contain planted coupling flaws"


def test_change_risk_activity_floor_and_code_smells_lcom4():
    from faultline.report import dimension_rankings

    analysis = {
        "repo": {"name": "demo", "sha": "abc", "committed_at": "2025-01-01T00:00:00Z", "github": None},
        "modules": [{"id": "m:core", "name": "core", "classes": 3, "loc": 500}],
        "module_edges": [],
        "fact_dimensions": {"churn": "change_risk", "complexity": "change_risk"},
        "entities": {
            "c:LowChurn": {
                "kind": "class", "name": "LowChurn", "module": "core", "file": "src/LowChurn.java",
                "loc": 80, "data_class": False, "worst_fn": None,
                "facts": {"churn": 2.5}, "evidence": {"churn": [{"commits": 2, "fix_commits": 1, "weighted": 10.0}]},
                "modules": ["core"],
            },
            "c:HighChurn": {
                "kind": "class", "name": "HighChurn", "module": "core", "file": "src/HighChurn.java",
                "loc": 200, "data_class": False, "worst_fn": {"name": "run", "ccn": 14, "start": 10, "end": 80},
                "facts": {"churn": 3.0, "complexity": 25},
                "evidence": {"churn": [{"commits": 5, "fix_commits": 3, "weighted": 20.0}], "complexity": []},
                "modules": ["core"],
            },
        },
        "facts_extra": {
            "lcom4": {"c:HighChurn": {"components": 3, "method_count": 6, "groups": [["a", "b"], ["c", "d"], ["e", "f"]]}},
            "lcom4_ts": {},
        },
        "lens": {"per_artifact": []},
    }
    dr = dimension_rankings(analysis)
    cr_ids = [f["entity"]["id"] for f in dr["change_risk"]]
    assert "c:HighChurn" in cr_ids
    assert "c:LowChurn" not in cr_ids, "churn with commits < 3 must be filtered by activity floor"
    smell_ids = [f["entity"]["id"] for f in dr["code_smells"]]
    assert smell_ids == ["c:HighChurn"]
    fact_ids = {x["id"] for x in dr["code_smells"][0]["facts"]}
    assert {"lcom4", "worst_fn_ccn", "loc"} <= fact_ids


def test_stratified_candidates_filters_cap_and_backfill():
    from faultline.report import build_candidates

    entities = {}
    # 5 coupling candidates in modA (diversity cap must limit modA to 2) + 3 in modB + 2 in modC
    for i in range(5):
        entities[f"c:A{i}"] = {
            "kind": "class", "name": f"A{i}", "module": "modA", "file": f"src/A{i}.java",
            "loc": 100, "data_class": False, "type_kind": "class", "worst_fn": None,
            "facts": {"boundary_breaks_out": 10 - i, "back_edge_imports": 5},
            "evidence": {"boundary_breaks_out": [], "back_edge_imports": []},
            "modules": ["modA"],
        }
    for i in range(3):
        entities[f"c:B{i}"] = {
            "kind": "class", "name": f"B{i}", "module": "modB", "file": f"src/B{i}.java",
            "loc": 120, "data_class": False, "type_kind": "class", "worst_fn": None,
            "facts": {"boundary_breaks_out": 8 - i, "back_edge_imports": 3},
            "evidence": {"boundary_breaks_out": [], "back_edge_imports": []},
            "modules": ["modB"],
        }
    # 4 change_risk candidates across modC and modD
    for mod, prefix in (("modC", "C"), ("modD", "D")):
        for i in range(2):
            entities[f"c:{prefix}{i}"] = {
                "kind": "class", "name": f"{prefix}{i}", "module": mod, "file": f"src/{prefix}{i}.java",
                "loc": 150, "data_class": False, "type_kind": "class",
                "worst_fn": {"name": "doWork", "ccn": 20 - i, "start": 10, "end": 70},
                "facts": {"churn": 3.5 - i * 0.2, "complexity": 40 - i * 5},
                "evidence": {"churn": [{"commits": 6, "fix_commits": 2, "weighted": 25.0}], "complexity": []},
                "modules": [mod],
            }
    # Noise candidates that MUST be pre-filtered out
    entities["c:Tiny"] = {
        "kind": "class", "name": "Tiny", "module": "modE", "file": "src/Tiny.java",
        "loc": 12, "data_class": False, "type_kind": "class", "worst_fn": None,
        "facts": {"boundary_breaks_out": 99}, "evidence": {}, "modules": ["modE"],
    }
    entities["c:Dto"] = {
        "kind": "class", "name": "Dto", "module": "modE", "file": "src/Dto.java",
        "loc": 200, "data_class": True, "type_kind": "class", "worst_fn": None,
        "facts": {"boundary_breaks_out": 99}, "evidence": {}, "modules": ["modE"],
    }
    entities["c:Barrel"] = {
        "kind": "ts_file", "name": "index", "module": "modE", "file": "src/index.ts",
        "loc": 100, "data_class": False, "type_kind": "file", "worst_fn": None,
        "facts": {"boundary_breaks_out": 99}, "evidence": {}, "modules": ["modE"],
    }
    entities["c:Gen"] = {
        "kind": "class", "name": "Gen", "module": "modE", "file": "src/Gen.java",
        "loc": 100, "generated": True, "data_class": False, "type_kind": "class", "worst_fn": None,
        "facts": {"boundary_breaks_out": 99}, "evidence": {}, "modules": ["modE"],
    }

    # 4 code_smells candidates across modF and modG (LCOM4 >= 2)
    lcom4_map = {}
    for mod, prefix in (("modF", "F"), ("modG", "G")):
        for i in range(2):
            eid = f"c:{prefix}{i}"
            entities[eid] = {
                "kind": "class", "name": f"{prefix}{i}", "module": mod, "file": f"src/{prefix}{i}.java",
                "loc": 260, "data_class": False, "type_kind": "class", "worst_fn": None,
                "facts": {}, "evidence": {}, "modules": [mod],
            }
            lcom4_map[eid] = {"components": 4 - i, "method_count": 8, "groups": [["a"], ["b"], ["c"]]}

    analysis = {
        "repo": {"name": "demo", "sha": "abc", "committed_at": "2025-01-01T00:00:00Z", "github": None},
        "modules": [{"id": f"m:{m}", "name": m, "classes": 5, "loc": 500}
                    for m in ("modA", "modB", "modC", "modD", "modE", "modF", "modG")],
        "module_edges": [],
        "fact_dimensions": {"boundary_breaks_out": "coupling", "back_edge_imports": "coupling",
                            "churn": "change_risk", "complexity": "change_risk"},
        "entities": entities,
        "facts_extra": {"lcom4": lcom4_map, "lcom4_ts": {}},
        "lens": {"per_artifact": []},
    }
    cands = build_candidates(analysis, worktree=None, top_n=12)
    assert len(cands) == 12
    ids = {c["entity"]["id"] for c in cands}
    assert not (ids & {"c:Tiny", "c:Dto", "c:Barrel", "c:Gen"})
    dims = [c["dimension"] for c in cands]
    assert dims.count("coupling") == 4 and dims.count("change_risk") == 4 and dims.count("code_smells") == 4
    from collections import Counter
    mod_counts = Counter(c["entity"]["module"] for c in cands)
    assert all(cnt <= 2 for cnt in mod_counts.values()), f"diversity cap violated: {mod_counts}"
    assert [c["stage5_rank"] for c in cands] == list(range(1, 13))
    # Reproducibility check
    assert cands == build_candidates(analysis, worktree=None, top_n=12)
    # top_n is configurable: smaller budgets shrink, 0 means every eligible ranked file (still module-capped)
    assert len(build_candidates(analysis, worktree=None, top_n=3)) == 3
    everything = build_candidates(analysis, worktree=None, top_n=0)
    assert len(everything) >= 12
    assert all(c["entity"]["id"] not in {"c:Tiny", "c:Dto", "c:Barrel", "c:Gen"} for c in everything)


def test_list_runs_returns_status_led_fields(tmp_path, monkeypatch):
    import json
    from faultline import web

    monkeypatch.setattr(web, "OUT", tmp_path)
    ok_dir = tmp_path / "artemis" / "1111111111222222"
    ok_dir.mkdir(parents=True)
    (ok_dir / "report.json").write_text(json.dumps({
        "repo": {"name": "artemis", "sha": "1111111111222222", "committed_at": "2026-01-01T00:00:00Z"},
        "window": {"from": "2025-01-01", "to": "2026-01-01"},
        "receipt": {"llm_backend": "stub", "judged": 8, "parse_coverage": {"files": 10, "files_ok": 1.0}},
    }))
    (ok_dir / "run.json").write_text(json.dumps({"status": "ok", "status_note": "All checks passed"}))

    err_dir = tmp_path / "nextcloud" / "deadbeef00001111"
    err_dir.mkdir(parents=True)
    (err_dir / "run.json").write_text(json.dumps({"status": "error", "error": "clone timeout"}))

    s0_dir = tmp_path / "artemis" / "93eba08f05301111"
    s0_dir.mkdir(parents=True)
    (s0_dir / "run.json").write_text(json.dumps({"static_runtime_s": 12.0, "snapshot": "S0"}))
    (s0_dir / "analysis.json").write_text("{}")

    runs = {r["repo"]: r for r in web._list_runs()}
    assert len(runs) == 2
    assert runs["artemis"]["status"] == "ok"
    assert runs["artemis"]["status_note"] == "All checks passed"
    assert runs["nextcloud"]["status"] == "error"
    assert "clone timeout" in runs["nextcloud"]["status_note"]


def test_diff_analyses_and_drift_judge_and_determinism(tmp_path, monkeypatch):
    from faultline import explain, report

    monkeypatch.setenv("FAULTLINE_LLM", "stub")
    fx0 = make_fixture(tmp_path / "r0", mutants=())
    fx1 = make_fixture(tmp_path / "r1", mutants=("boundary_break", "new_cycle"))
    w = repos.load_weights()
    a0 = analyze_snapshot(CONFIG, w, fx0["worktree"], fx0["git_dir"], fx0["sha"], fx0["committed_at"])
    a1 = analyze_snapshot(CONFIG, w, fx1["worktree"], fx1["git_dir"], fx1["sha"], fx1["committed_at"])
    # Verify byte-identical determinism of analyze_snapshot after touching analyze.py
    a1_repeat = analyze_snapshot(CONFIG, w, fx1["worktree"], fx1["git_dir"], fx1["sha"], fx1["committed_at"])
    assert jsonio.dumps(a1) == jsonio.dumps(a1_repeat)

    diff = report.diff_analyses(a0, a1)
    assert diff["D1_NEW_CYCLES_INTRODUCED"]["triggered"] is True
    assert diff["D2_CROSS_MODULE_EROSION"]["triggered"] is True
    assert diff["kpis"]["boundary_breaks"]["delta"] > 0

    rep = explain.build_explained_report(a1, "sha1", {"static_runtime_s": 0.2}, fx1["worktree"],
                                         top_n=4, weights=w, s0_analysis=a0)
    assert rep["drift_report"] is not None
    assert rep["drift_report"]["checks"]["D1_NEW_CYCLES_INTRODUCED"]["verdict"] == "true"
    assert len(rep["snapshots"]) == 2
    assert isinstance(rep["monthly_churn"], list)


def test_co_change_hidden_coupling_and_custom_url_validation():
    import pytest
    from faultline import gitlog, repos
    from faultline.report import dimension_rankings

    commits = [
        {"sha": f"s{i}", "merge": False, "subject": "feat", "entries": [
            {"added": 5, "deleted": 1, "binary": False, "old": None, "path": "src/a.java"},
            {"added": 3, "deleted": 0, "binary": False, "old": None, "path": "src/b.java"},
        ]}
        for i in range(6)
    ] + [
        # Merge commit must be ignored
        {"sha": "m1", "merge": True, "subject": "merge", "entries": [
            {"added": 1, "deleted": 0, "binary": False, "old": None, "path": "src/a.java"},
            {"added": 1, "deleted": 0, "binary": False, "old": None, "path": "src/c.java"},
        ]},
    ]
    f2m = {"src/a.java": "modA", "src/b.java": "modB", "src/c.java": "modC"}
    # Pair (modA, modB) has no static edge -> must be reported
    pairs = gitlog.co_change(commits, f2m, static_pairs=set())
    assert len(pairs) == 1 and pairs[0]["pair"] == ["modA", "modB"] and pairs[0]["jaccard"] == 1.0
    # If static edge exists, must be excluded
    assert gitlog.co_change(commits, f2m, static_pairs={("modA", "modB")}) == []

    # Hidden coupling dimension ranking
    dr = dimension_rankings({
        "repo": {"name": "demo", "sha": "abc", "committed_at": "2025-01-01T00:00:00Z", "github": None},
        "modules": [{"id": "m:modA", "name": "modA", "classes": 1, "loc": 50},
                    {"id": "m:modB", "name": "modB", "classes": 1, "loc": 50}],
        "module_edges": [], "fact_dimensions": {}, "entities": {},
        "facts_extra": {"lcom4": {}, "lcom4_ts": {}, "co_change": pairs}, "lens": {"per_artifact": []},
    })
    assert len(dr["hidden_coupling"]) == 1
    assert dr["hidden_coupling"][0]["entity"]["name"] == "modA ↔ modB"

    # Strict custom URL validation
    assert repos.validate_custom_url("https://github.com/org/repo.git") == "https://github.com/org/repo.git"
    for bad in ("file:///etc/passwd", "http://github.com/a/b", "-u=evil", "https://localhost/a/b", "https://github.com/a/../b"):
        with pytest.raises(ValueError):
            repos.validate_custom_url(bad)


def test_lazy_on_demand_judge_persists_rubric_without_touching_analysis(tmp_path, monkeypatch):
    from faultline import web

    monkeypatch.setenv("FAULTLINE_LLM", "stub")
    monkeypatch.setattr(web, "OUT", tmp_path / "out")
    fx = make_fixture(tmp_path / "repo", mutants=("boundary_break", "new_cycle"))
    monkeypatch.setattr(repos, "worktree", lambda _r, _s: fx["worktree"])

    w = repos.load_weights()
    a = analyze_snapshot(CONFIG, w, fx["worktree"], fx["git_dir"], fx["sha"], fx["committed_at"])
    out_dir = web.OUT / CONFIG["name"] / fx["sha"]
    out_dir.mkdir(parents=True)
    a_sha = jsonio.write(out_dir / "analysis.json", a)
    rep = build_report(a, a_sha, {"static_runtime_s": 0.1}, fx["worktree"])
    jsonio.write(out_dir / "report.json", rep)

    target = next(f for f in rep["findings"] if f["entity"].get("file"))
    assert target.get("rubric") is None
    res = web._judge_finding_on_demand(
        {"repo": CONFIG["name"], "sha": fx["sha"], "finding_id": target["id"]},
        out_dir / "site",
    )
    assert res["ok"] is True
    assert res["rubric"]["severity"] in ("HIGH", "MEDIUM", "LOW")
    # analysis.json must stay byte-identical
    assert jsonio.sha256_file(out_dir / "analysis.json") == a_sha
    # Second call returns cached rubric directly from report.json
    res2 = web._judge_finding_on_demand(
        {"repo": CONFIG["name"], "sha": fx["sha"], "finding_id": target["id"]},
        out_dir / "site",
    )
    assert res2["cached"] is True and res2["rubric"] == res["rubric"]


def test_foundation_uses_component_map_when_present(tmp_path):
    import subprocess
    fx = make_fixture(tmp_path / "repo", ("boundary_break", "new_cycle"))
    # Commit a Gradle build file so deploy/units detect an executable artifact and build component_map
    (fx["worktree"] / "build.gradle").write_text("plugins { id 'java' }\n")
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    subprocess.run(["git", "add", "build.gradle"], cwd=fx["worktree"], check=True)
    subprocess.run(["git", "commit", "-q", "-m", "add gradle"], cwd=fx["worktree"], env=env, check=True)
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=fx["worktree"], text=True).strip()
    a = analyze_snapshot(CONFIG, repos.load_weights(), fx["worktree"], fx["git_dir"], sha, fx["committed_at"])
    r = build_report(a, "0" * 64, {"static_runtime_s": 1.5}, fx["worktree"])
    assert a["component_map"]["nodes"]
    assert r["foundation"] == "components"
    assert {m["id"] for m in r["modules"]} == {n["id"] for n in a["component_map"]["nodes"]}
    assert all(m["deployable_unit"] for m in r["modules"])
    mod_names = {m["name"] for m in r["modules"]}
    assert all(m in mod_names for f in r["findings"] for m in f["modules"])


def test_recommended_action_is_deterministic_and_present_for_every_judged_file():
    from faultline.explain import derive_recommended_action

    def chk(cid, verdict, cites=()):
        return {"check_id": cid, "verdict": verdict,
                "citations": [{"file": "f", "start_line": a, "end_line": b} for a, b in cites]}

    checks = [
        chk("H3_JUSTIFIED_HUB", "false"),
        chk("C1_MIXED_RESPONSIBILITY", "true", [(52, 56)]),
        chk("C3_LAYER_LEAKAGE", "true", [(23, 25)]),
    ]
    a = derive_recommended_action(checks, False)
    assert a == derive_recommended_action(checks, False)
    assert "L23–25" in a and "L52–56" in a
    assert a.index("L23") < a.index("L52")  # higher-impact check first
    assert derive_recommended_action(checks, True).startswith("No refactor needed")
    assert derive_recommended_action([chk("C1_MIXED_RESPONSIBILITY", "false")], False)


def test_explain_top_n_comes_from_env(monkeypatch):
    from faultline.explain import default_top_n

    monkeypatch.delenv("FAULTLINE_EXPLAIN_TOP", raising=False)
    assert default_top_n() == 12
    monkeypatch.setenv("FAULTLINE_EXPLAIN_TOP", "30")
    assert default_top_n() == 30
    monkeypatch.setenv("FAULTLINE_EXPLAIN_TOP", "0")
    assert default_top_n() == 0
    monkeypatch.setenv("FAULTLINE_EXPLAIN_TOP", "junk")
    assert default_top_n() == 12


def test_score_is_mean_of_present_facts_not_padded_to_three():
    from faultline.report import _score_dimension

    cands = {
        "a": {"kind": "class", "name": "A", "module": "m", "file": "A.java", "modules": ["m"],
              "facts": {"boundary_breaks_out": 10}, "evidence": {}},
        "b": {"kind": "class", "name": "B", "module": "m", "file": "B.java", "modules": ["m"],
              "facts": {"boundary_breaks_out": 5, "back_edge_imports": 5, "sdp_violation": 5}, "evidence": {}},
    }
    out = _score_dimension("coupling", cands, {"boundary_breaks_out": 1.0, "back_edge_imports": 1.0,
                                               "sdp_violation": 1.0}, {})
    by = {f["entity"]["id"]: f["score"] for f in out}
    assert by["a"] == 1.0  # a lone maximal fact is not diluted by two empty slots


def test_analyze_api_returns_400_for_unknown_repo_instead_of_dropping_the_request(tmp_path):
    import http.client
    import json
    import threading
    import http.server

    from faultline import web

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), web._make_handler(tmp_path))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        for body in ({"repo": "custom"}, {"repo": "nope-not-a-repo"}):
            conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
            conn.request("POST", "/api/analyze", json.dumps(body), {"Content-Type": "application/json"})
            resp = conn.getresponse()
            assert resp.status == 400, body
            assert json.loads(resp.read())["error"]
    finally:
        srv.shutdown()
