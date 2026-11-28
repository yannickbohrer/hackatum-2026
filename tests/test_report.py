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


def test_mock_ranking_is_marked(tmp_path):
    _, r = _report(tmp_path)
    assert r["ranking"]["mock"] is True and "ADR 0009" in r["ranking"]["note"]
    assert all(f["mock"] is True for f in r["findings"])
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
