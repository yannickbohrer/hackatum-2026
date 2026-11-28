# 0009 · Separate facts, findings and ranking; ranking designed later

**Status:** Accepted · 2026-11-28 · Will supersede the finding/score part of [0002](0002-fusion-and-scoring.md) once the ranking is designed

## Context

In the PoC ([0002](0002-fusion-and-scoring.md)), whether something is a finding at all is decided by the rating. Facts are turned into percentiles per population, an entity becomes a finding when at least 2 facts reach p90 or higher, and the score is the mean of the top 3 percentiles times a convergence factor. The team does not want findings to depend on a rating system.

The current score also has weaknesses, seen on Artemis at `d8fc451`:
- Ranks 1–100 all score between 1.2268 and 1.2494, so the top barely discriminates.
- Percentiles throw away magnitude: 255 breaks and 31 breaks both land around p99.9.
- Rare facts are inflated: a single back-edge import is p90.9.
- Correlated facts count twice towards convergence (fan-in and boundary breaks in).
- Modules, classes and TS files are compared on one scale.
- The ranking is purely relative.

## Decision

Three layers, built in this order:

1. **Facts:** deterministic measurements per entity (class, file, module, endpoint …), with evidence (`file:line`). No rating.
2. **Findings:** rule violations, which are factual (e.g. a boundary break, a cycle edge, an upward import), and metric findings. Metric findings need a declared threshold. The thresholds are **not decided yet**; they belong to the ranking design.
3. **Ranking:** a severity order over findings with a transparent formula. **Postponed.** It will be designed with the team (formula, thresholds) before anything is implemented.

Current focus: facts. New facts are added without changing how anything is ranked.

## Consequences

- New facts (LCOM4, misplaced class, cheapest cycle cuts, client ↔ server links) are added to `analysis.json` as facts, not as ranked inputs.
- The PoC ranking from 0002 is removed now, not kept as an interim ([0010](0010-top-down-components.md)).
- The determinism invariant applies to every new fact.
- `faultline explain` (LLM judgments of the top ranked findings, module briefs) is **retired for now**: ignored and not maintained. It will be rebuilt once the ranking exists.
