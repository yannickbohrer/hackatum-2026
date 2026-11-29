"""run.json keeps the history of analysis hashes, so the report can show that runs agree (Robustness)."""

from faultline import runlog


def test_history_survives_rewrites_and_counts_identical_runs(tmp_path):
    runlog.record_analysis(tmp_path, "aaa", 12.3, "S1")
    runlog.write(tmp_path, status="ok")                       # a later writer must not drop the history
    runlog.record_analysis(tmp_path, "aaa", 11.9, "S1")
    meta = runlog.read(tmp_path)
    assert meta["status"] == "ok" and [h["sha256"] for h in meta["analyses"]] == ["aaa", "aaa"]
    assert runlog.reproducibility(meta, "aaa") == {"analyses": 2, "distinct": 1, "identical": True, "sha256": "aaa",
                                                   "report_current": True}

    runlog.record_analysis(tmp_path, "bbb", 12.0, "S1")
    r = runlog.reproducibility(runlog.read(tmp_path), "bbb")
    assert (r["analyses"], r["distinct"], r["identical"]) == (3, 2, False)


def test_only_runs_of_the_same_analyzer_code_are_compared(tmp_path, monkeypatch):
    monkeypatch.setattr(runlog, "code_digest", lambda: "old")
    runlog.record_analysis(tmp_path, "aaa", 1.0, "S1")
    monkeypatch.setattr(runlog, "code_digest", lambda: "new")       # the analyzer changed
    runlog.record_analysis(tmp_path, "bbb", 1.0, "S1")
    runlog.record_analysis(tmp_path, "bbb", 1.0, "S1")
    r = runlog.reproducibility(runlog.read(tmp_path), "aaa")       # report still built from the old analysis
    assert (r["analyses"], r["identical"], r["sha256"], r["report_current"]) == (2, True, "bbb", False)
