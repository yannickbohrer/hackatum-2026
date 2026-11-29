"""An on-demand judgment ("Evaluate with LLM") is counted into the report's verification receipt."""

from faultline import llm
from faultline.web import add_judgment_to_receipt, needs_rejudge


def _finding(fid: str, file: str, rubric_model: str | None = None) -> dict:
    f = {"id": fid, "entity": {"file": file}}
    if rubric_model:
        f["rubric"] = {"model": rubric_model}
    return f


def test_receipt_counts_on_demand_judgments(monkeypatch):
    monkeypatch.setattr(llm, "backend", lambda: "gateway")
    rep = {
        "receipt": {"llm_backend": "none", "model": "none", "llm_calls": 0, "cache_hits": 0, "cost_eur": 0.0,
                    "citations_verified": "0/0", "judged": 0, "abstained": 0, "dropped": 0},
        # the same file appears in two lists; it counts once
        "findings": [_finding("f:1", "A.java", "claude-x"), _finding("f:2", "B.java")],
        "dimension_rankings": {"coupling": [_finding("f:1", "A.java", "claude-x")]},
    }
    stats = llm.Stats()
    stats.calls, stats.cache_hits, stats.cost_usd = 2, 0, 0.01
    meta = {"verified_citations": 3, "stripped_citations": 1, "retries": 1, "downgraded_to_abstain": 0,
            "verified_refactor": 1, "dropped_refactor": 0}

    r = add_judgment_to_receipt(rep, meta, stats)
    assert (r["llm_backend"], r["model"], r["judged"]) == ("gateway", "claude-x", 1)
    assert (r["llm_calls"], r["citations_verified"], r["retries"]) == (2, "3/4", 1)

    # a second judgment on another file adds up
    rep["findings"][1]["rubric"] = {"model": "claude-x"}
    r = add_judgment_to_receipt(rep, {"verified_citations": 2, "stripped_citations": 0}, stats)
    assert (r["judged"], r["llm_calls"], r["citations_verified"]) == (2, 4, "5/6")


def test_stub_or_outdated_judgment_is_redone(monkeypatch):
    from faultline import explain

    cur = explain.RUBRIC_VERSION
    monkeypatch.setattr(llm, "backend", lambda: "gateway")
    assert needs_rejudge({"model": "stub/1", "rubric_version": cur})
    assert not needs_rejudge({"model": "claude-haiku-5-5", "rubric_version": cur})   # real, current: stays cached
    assert needs_rejudge({"model": "claude-haiku-5-5", "rubric_version": "rubric/3"})  # older prompt: no judgment sentence
    monkeypatch.setattr(llm, "backend", lambda: "stub")
    assert not needs_rejudge({"model": "stub/1", "rubric_version": cur})      # without a key there is nothing better to do
