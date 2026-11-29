"""Timeline: schedule → commits, changes between points, series with absent modules (no analysis run needed)."""

import json
import os
import subprocess
from datetime import date

import pytest

from faultline import repos, timeline


def test_schedule_validation():
    ok = repos.normalize_schedule({"from": "2025-03-01", "every": "week"})
    assert ok == {"last": None, "from": "2025-03-01", "to": None, "every": "week"}
    for bad in ({"from": "nope"}, {"from": "2025-03-01", "every": "daily"}, {"from": "2025-03-01", "to": "2025-01-01"}, {}):
        with pytest.raises(ValueError):
            repos.normalize_schedule(bad)


def test_relative_range_ends_at_newest_commit_and_is_validated():
    s = repos.normalize_schedule({"last": {"n": 3, "unit": "month"}, "from": "2020-01-01", "every": "month"})
    assert s["from"] is None and s["last"] == {"n": 3, "unit": "month"}
    assert repos.anchors(s, date(2026, 11, 29)) == [date(2026, 8, 29), date(2026, 9, 29), date(2026, 10, 29), date(2026, 11, 29)]
    w = repos.normalize_schedule({"last": {"n": 2, "unit": "week"}, "every": "day"})
    assert len(repos.anchors(w, date(2026, 11, 29))) == 15
    for bad in ({"last": {"n": 0, "unit": "month"}}, {"last": {"n": 3, "unit": "year"}},
                {"last": {"n": 120, "unit": "month"}, "every": "day"}):   # too many points
        with pytest.raises(ValueError):
            repos.normalize_schedule(bad)


def test_anchors_clamp_month_ends_and_stop_at_last():
    s = repos.normalize_schedule({"from": "2025-01-31", "every": "month"})
    assert repos.anchors(s, date(2025, 4, 30)) == [date(2025, 1, 31), date(2025, 2, 28), date(2025, 3, 31), date(2025, 4, 30)]
    s = repos.normalize_schedule({"from": "2025-03-01", "to": "2025-03-20", "every": "2weeks"})
    assert repos.anchors(s, date(2026, 1, 1)) == [date(2025, 3, 1), date(2025, 3, 15)]


@pytest.fixture
def clone(tmp_path, monkeypatch):
    src = tmp_path / "src"
    src.mkdir()
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}

    def git(*a, when=None):
        e = {**env, **({"GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when} if when else {})}
        subprocess.run(["git", "-C", str(src), *a], check=True, capture_output=True, env=e)

    git("init", "-b", "main")
    for day in ("2025-01-10", "2025-02-20", "2025-05-05"):   # nothing between 02-20 and 05-05
        (src / "f.txt").write_text(day)
        git("add", "."); git("commit", "-m", day, when=f"{day}T12:00:00Z")
    bare = tmp_path / "cache" / "repos" / "toy.git"
    bare.parent.mkdir(parents=True)
    subprocess.run(["git", "clone", "--bare", str(src), str(bare)], check=True, capture_output=True)
    monkeypatch.setattr(repos, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(repos, "load_config", lambda name: {"name": name, "branch": "main", "shallow_since": "2025-01-01", "window_days": 90})
    return bare


def test_points_are_last_commit_before_each_date_and_deduped(clone):
    sched = repos.normalize_schedule({"from": "2025-03-01", "every": "month"})
    pts = repos.timeline_points("toy", sched)
    # 03-01 and 04-01 both resolve to the 02-20 commit (kept once); 05-01 too; the head (05-05) is added last
    assert [p["label"] for p in pts] == ["2025-03-01", "2025-05-05"]
    assert pts[0]["committed_at"].startswith("2025-02-20")
    # history from 2025-01-01: the clone reaches one 90-day window further back, so churn is complete from there on
    assert pts[0]["partial_window"] is False and pts[1]["partial_window"] is False
    again = repos.timeline_points("toy", sched)
    assert [p["sha"] for p in again] == [p["sha"] for p in pts]   # reproducible


def test_points_before_history_from_have_a_partial_window(clone, monkeypatch):
    monkeypatch.setattr(repos, "load_config", lambda name: {"name": name, "branch": "main", "shallow_since": "2025-03-01", "window_days": 90})
    pts = repos.timeline_points("toy", repos.normalize_schedule({"from": "2025-03-01", "every": "month"}))
    assert pts[0]["committed_at"].startswith("2025-02-20") and pts[0]["partial_window"] is True   # before history from
    assert pts[1]["partial_window"] is False


def test_clone_reaches_one_window_before_history_from():
    assert repos.clone_since({"shallow_since": "2024-03-01", "window_days": 365}) == "2023-03-02"


def row(modules, edges, sccs=(), lens=()):
    return {"modules": {m: {"name": m[2:], "loc": loc, "fan_in": 0, "fan_out": 0, "instability": 0.5, "exposure": 0.0,
                            "breaks_in": 0, "churn": churn, "in_scc": False} for m, (loc, churn) in modules.items()},
            "edges": sorted([list(e) for e in edges]), "sccs": [sorted(s) for s in sccs], "lens": list(lens),
            "window": {}, "parse": {"files": 1, "files_ok": 1.0}, "languages": {}, "metrics": {}, "lens_kinds": {},
            "artifacts": 1, "runtime_roles": 1}


def test_changes_cycle_appears_then_goes_away():
    a = row({"m:a": (10, 0), "m:b": (10, 0)}, [("m:a", "m:b")])
    b = row({"m:a": (10, 0), "m:b": (10, 0)}, [("m:a", "m:b"), ("m:b", "m:a")], sccs=[["m:a", "m:b"]])
    assert timeline.changes(a, b)["cycles_added"] == [["m:a", "m:b"]]
    gone = timeline.changes(b, a)
    assert gone["cycles_removed"] == [["m:a", "m:b"]] and gone["edges_removed"] == 1 and gone["cycles_added"] == []


def test_series_marks_missing_modules_null_not_a_violation():
    pts = [{"label": l, "sha": l, "committed_at": l, "partial_window": False} for l in ("p1", "p2")]
    rows = [row({"m:a": (10, 1.0)}, []), row({"m:a": (12, 2.0), "m:new": (5, 0.0)}, [])]
    tl = timeline.build("toy", {"from": "2025-01-01", "to": None, "every": "month"}, pts, rows)
    assert tl["modules"]["m:new"]["loc"] == [None, 5]
    assert tl["modules"]["m:a"]["loc"] == [10, 12]
    assert tl["changes"][0]["modules_added"] == ["m:new"]
    assert timeline.jsonio.dumps(tl) == timeline.jsonio.dumps(timeline.build("toy", tl["schedule"], pts, rows))


def test_point_row_ignores_mock_findings_and_ranking():
    rep = {"counts": {"largest_scc": 3}, "receipt": {"loc": 100}, "window": {}, "schema": "r", "units": {},
           "modules": [], "module_edges": [], "sccs": [], "lens_findings": [],
           "findings": "BOOM", "ranking": "BOOM"}   # would raise or leak if read
    analysis = {"entities": {}, "churn": {"commits": 4}, "parse_coverage": {}, "schema": "a"}
    r = timeline.point_row(rep, analysis)
    assert r["metrics"]["largest_scc"] == 3 and r["metrics"]["churn_commits"] == 4
    assert "BOOM" not in str(r)


def test_added_repo_validation_listing_and_removal(tmp_path, monkeypatch):
    monkeypatch.setattr(repos, "CUSTOM_PATH", tmp_path / "custom.json")
    monkeypatch.setattr(repos, "HIDDEN_PATH", tmp_path / "hidden.json")
    monkeypatch.setattr(repos, "SCHEDULE_PATH", tmp_path / "sched.json")
    monkeypatch.setattr(repos, "HISTORY_PATH", tmp_path / "history.json")
    monkeypatch.setattr(repos, "CACHE", tmp_path / "cache")
    for bad in ({"url": "file:///etc"}, {"url": "http://example.org/x.git"}, {"url": "https://github.com/a/b.git", "branch": "x y"},
                {"url": "https://github.com/a/b.git", "window_days": 3}, {"url": "https://github.com/a/b.git", "name": "Bad Name"},
                {"url": "https://github.com/someone/artemis.git"}):   # name taken by repos.yaml
        with pytest.raises(ValueError):
            repos.save_custom(bad)
    name = repos.save_custom({"url": "https://github.com/spring-projects/spring-petclinic.git"})
    assert name == "spring-petclinic"
    cfg = repos.load_config(name)
    assert cfg["github"] == "spring-projects/spring-petclinic" and cfg["shallow_since"] == repos.DEFAULT_SHALLOW_SINCE
    assert name in repos.listed_repos(tmp_path / "out")
    repos.remove_repo(name)
    assert name not in repos.listed_repos(tmp_path / "out")


def test_sync_out_repos_soft_and_hard_delete(tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(repos, "CUSTOM_PATH", tmp_path / "custom.json")
    monkeypatch.setattr(repos, "HIDDEN_PATH", tmp_path / "hidden.json")
    monkeypatch.setattr(repos, "SCHEDULE_PATH", tmp_path / "sched.json")
    monkeypatch.setattr(repos, "HISTORY_PATH", tmp_path / "history.json")
    monkeypatch.setattr(repos, "CACHE", tmp_path / "cache")
    out_dir = tmp_path / "out"
    rdir = out_dir / "WebKit-WebKit-ec8fe2" / "b0a65b7bfa68"
    rdir.mkdir(parents=True)
    (rdir / "report.json").write_text(json.dumps({"repo": {"name": "WebKit-WebKit-ec8fe2", "sha": "b0a65b7bfa68", "github": "WebKit/WebKit"}}))

    adopted = repos.sync_out_repos(out_dir)
    assert adopted == ["WebKit-WebKit-ec8fe2"]
    cfg = repos.load_config("WebKit-WebKit-ec8fe2")
    assert cfg["url"] == "https://github.com/WebKit/WebKit"
    assert cfg["github"] == "WebKit/WebKit"

    # Soft delete hides from list but keeps out/ files on disk
    repos.remove_repo("WebKit-WebKit-ec8fe2", delete_runs=False, out_dir=out_dir)
    assert "WebKit-WebKit-ec8fe2" not in repos.listed_repos(out_dir)
    assert (rdir / "report.json").exists()
    assert repos.sync_out_repos(out_dir) == []   # stays hidden

    # Re-adding unhides it
    repos.save_custom({"url": "https://github.com/WebKit/WebKit", "name": "webkit-webkit-ec8fe2"})
    assert "webkit-webkit-ec8fe2" in repos.listed_repos(out_dir)

    # Hard delete removes out/<repo>/ from disk
    repos.remove_repo("WebKit-WebKit-ec8fe2", delete_runs=True, out_dir=out_dir)
    assert not (out_dir / "WebKit-WebKit-ec8fe2").exists()
    assert "WebKit-WebKit-ec8fe2" not in repos.read_hidden()


def test_points_are_reused_and_a_timeline_shows_every_stored_point(tmp_path, monkeypatch):
    from faultline import analyze, report as report_mod, timeline
    monkeypatch.setattr(repos, "load_config", lambda name: {"name": name, "shallow_since": "2025-01-01", "window_days": 90})
    monkeypatch.setattr(timeline, "out_dir", lambda name: tmp_path)
    digest = timeline.config_digest(repos.load_config("toy"))
    base = {"analysis_schema": analyze.SCHEMA, "report_schema": report_mod.SCHEMA}
    assert timeline._row_is_current({**base, "config": digest}, digest)
    assert timeline._row_is_current({**base, "config": "a" * 64}, digest)       # written before the digest fix
    assert not timeline._row_is_current({**base, "config": "0" * 16}, digest)   # another config
    assert not timeline._row_is_current({**base, "analysis_schema": "old", "config": digest}, digest)
    for sha, at in (("b" * 40, "2025-06-01T00:00:00Z"), ("a" * 40, "2024-12-01T00:00:00Z")):
        (tmp_path / sha).mkdir()
        (tmp_path / sha / "point.json").write_text(json.dumps({**base, "config": digest, "sha": sha, "committed_at": at}))
    (tmp_path / ("c" * 40)).mkdir()
    (tmp_path / ("c" * 40) / "point.json").write_text(json.dumps({**base, "config": "0" * 16, "committed_at": "2025-03-01"}))
    pts = timeline.stored_points("toy")
    assert [p["committed_at"][:10] for p, _ in pts] == ["2024-12-01", "2025-06-01"]   # oldest first, stale one left out
    assert [p["partial_window"] for p, _ in pts] == [True, False]                    # before history from
