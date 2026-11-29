# Challenge vs. implementation

Source: [`../challenge.pdf`](../challenge.pdf), CHECK24 at hackaTUM 2026, "Visualise and judge a codebase". Status as of 2026-11-28, after the PoC (`d8fc451` on Artemis). Scope decisions: [ADR 0008](decisions/0008-challenge-scope.md).

## What the challenge asks

- **Pipeline:** 1 Repository → 2 Parse → 3 Model → 4 Visualize → 5 Analyze is deterministic engineering. 6 LLM Judge → 7 Explain is the LLM on top. "The LLM sits on top of facts, not instead of them." Piping files into an LLM won't win.
- **A good judgment** combines facts from static analysis (e.g. incoming dependencies, cycles, architecture violations) with one LLM judgment built on them, citing file and lines.
- **Quality over quantity:** two dimensions with real evidence beat nine with vague LLM text.
- **Judging criteria:**
  - *Actionability:* the report opens with the most important findings, not 500 warnings.
  - *Traceability:* clicking a finding lands on the part of the graph and the lines of code behind it.
  - *Understandability:* a newcomer sees the main modules and how they connect within minutes.
  - *Robustness:* two runs on the same repo give (nearly) the same top findings.
  - *Efficiency:* AI only where a deterministic approach can't do the job.
- **Task:** analyse and judge 3 repos: ls1intum/Artemis plus 2 of the team's choice, each 2+ years old with 300k+ LOC (no assets). Deliver an interactive visualisation and a quality report per repo.
- **Provided:** LLM budget of €150 per day per team through hackatum.check24.de.
- **Bonus (tiebreaker for 1st/2nd place):** compare snapshots before and after March 2025 for architectural drift, emerging hotspots and AI-generated risk. "Drift isn't automatically bad."

## Status

| Requirement | Status |
|---|---|
| Stages 1–5 deterministic, LLM on top | ✅ Facts, scores and ranks never depend on the LLM. LLM output is validated (citations, identifiers, numbers, tactics). |
| Judgment = facts + cited LLM explanation | ✅ `judge_finding` uses facts plus snippets of at most 150 lines, and every citation is checked against its snippet. |
| Two dimensions with evidence | ✅ Structural coupling & boundaries, and change risk. |
| 3 repos | ❌ Only Artemis. nextcloud/server (PHP) and openstreetmap-website (Ruby) are chosen but not started. They need parsers, a module definition and a boundary rule each. |
| Quality report per repo | ✅ "Report" view, the page a run opens with: fix first with judgments, fixes and verified lines, trust, drift ([0021](decisions/0021-quality-report-judgment-robustness-drift.md)); "Save as PDF". |
| Actionability | ✅ Ranked findings, Overview first. |
| Traceability | ⚠️ Findings show cited lines with GitHub permalinks. The Findings view has no jump to the module map; the map can show the selected finding. |
| Understandability | ⚠️ The module map and DSM exist. Module briefs are stub text until Gemini runs. `system_overview` and the guided tour aren't built. |
| Robustness | ✅ `analysis.json` is byte-identical across runs; every run is recorded in `run.json` and the report shows that repeat runs agree. LLM responses are cached. |
| Efficiency | ✅ LLM only for the top 5 findings plus one brief per module. The receipt shows calls and cost. |
| Bonus | ✅ Built as a timeline (ADR 0020): per repo, a schedule (from / until / how often) analyses many points, the page has a scrubber, and `timeline.json` lists what changed between points (cycles, edges, modules, lens findings). S0 is the first point of the default schedule. The report page reads it: before/after March 2025 as size-relative shares, emerging hotspots, commit rate as the AI-era proxy ([0021](decisions/0021-quality-report-judgment-robustness-drift.md)). |

Plan items not built in the PoC (extras, not demanded by the brief): what-if simulation, stability badge, 14-day rework, cross-module co-change, untested fact.

## Priorities

Updated 2026-11-28 (ADRs 0008–0011): functionality before UI, facts before findings and ranking, top-down.

1. Identify system components: deployable units, then components inside them ([0011](decisions/0011-component-identification.md)), measured against Artemis's declared modules.
2. Remove the PoC ranking ([0009](decisions/0009-facts-findings-ranking.md)).
3. New facts: LCOM4 (with Angular templates), misplaced class, cheapest cycle cuts, client ↔ server REST links. Cover all product code in the repo, including `packages/tum-aet-ui`.
4. nextcloud/server (PHP) and openstreetmap-website (Ruby): parsers and readers.
5. Design the findings thresholds and the ranking with the team.
6. Bonus, if time is left.

The current web UI is ignored and will be overhauled. Non-product code (tests, scripts, docs, exercise templates) is out of scope for now.

## Open questions for the team

- What is a module, and what is a boundary rule, in nextcloud/server and in openstreetmap-website?
- Do both repos meet 300k+ LOC without assets? Not verified yet.
- When may the two new repos be cloned into `~/.cache/faultline`?
