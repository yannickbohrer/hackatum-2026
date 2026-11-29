# 0021 · Quality report page, judgment sentence, visible robustness, drift reading

**Status:** Proposed · 2026-11-29 · Amends [0017](0017-llm-judge-rubric-and-verification.md) (judgment format, line check) and [0020](0020-timeline.md) (how the timeline is read); built on branch `graph_Niki`

## Context

The brief asks for "an interactive visualization *and a quality report* per repo", judged on Actionability (the report opens with what to fix first), Traceability, Understandability, Robustness (two runs give the same top findings) and Efficiency. Slide 12 shows the shape of a good judgment: measured facts, a consequence, a hedged cause with file and lines. The bonus compares before and after March 2025 ("drift isn't automatically bad"). Before this ADR there was no report page, the judgment did not follow that shape, robustness was true but invisible, and the timeline listed changes without reading them.

## Decision

1. **Report page.** A "Report" view per run, and the view a run opens with: repo and size, the "At a glance" summary, **Fix first** (the LLM-judged list when the run has one, else the top of the deterministic ranking; justified hubs left out), each with its judgment, the fix, verified line citations and links to the finding and the graph; then how far to trust it; then the drift reading. "Save as PDF" prints it.
2. **Judgment sentence** (`rank_rationale`, prompt `rubric/5`): exactly two sentences, "<2–3 measured facts with numbers>, so <consequence>. It appears to <cause from a confirmed check> (lines a–b)." in plain words, no field names, no advice. Besides the number and identifier checks of 0017 §4, every line range in it must lie inside a verified citation of a check whose verdict is `true` (`explain.verify_judgment_lines`); otherwise one retry, then the sentence is dropped. The on-demand judge keeps the sentence and the first-cut refactor, and redoes judgments of an older prompt version or of the stub once a real backend exists.
3. **Robustness, visible.** Every analysis appends `{sha256, code, at}` to `run.json` (`runlog`), where `code` fingerprints the analyzer's own source. Only analyses with the newest analyzer code are compared. The report shows "N analyses of this commit, all byte-identical", or how many differed, and whether the report was built from the newest analysis. Timestamps stay out of `analysis.json` (0001).
4. **Drift reading** (in the page, from `timeline.json`; the timeline stays facts only): the last point before 2025-03-01 against the newest point. Architectural drift compares shares, so growth alone is never "worse": modules in the largest cycle per module, back-edges and SDP violations per module edge, propagation cost, modularity Q; a relative change under 5% is "same". Cycles and modules added/removed, emerging hotspots (modules whose churn grew most), and the commit rate per 30 days as the measurable proxy for AI-era risk, named as a proxy because the repo does not record which code was AI-generated.

## Consequences

- The jury lands on the report; the graph, modules and runs stay one click away.
- The 5% band and the share-based reading are presentation rules, not facts; they live in the web layer (`web/src/lib/drift.ts`), not in `timeline.json`.
- Judgments made with `rubric/4` or earlier are redone on the next click; a full run regenerates all of them.
