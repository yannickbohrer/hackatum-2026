# 0019 · No boundary breaks, architecture rules or campaigns

**Status:** Accepted · 2026-11-29 · Amends [0018](0018-declared-map-clustering-lens.md) (drops the per-repo architecture rule) and [0017](0017-llm-judge-rubric-and-verification.md) (tactic preconditions)

## Context

Boundary breaks were cross-module imports that a per-repo architecture rule forbids (`rules.py`: Artemis api/domain/dto subpackages, Nextcloud private `OC\` namespace, Rails layers). Config-free discovery (commit 1210980) already left them out for repos without a `rules` block, and the shipped `repos.yaml` has none, so every report showed "0 boundary breaks". In the UI the empty column, badges and sentences only added noise.

## Decision

Boundary breaks are removed completely:

- **Analysis:** no `boundary_breaks_in` / `boundary_breaks_out` facts, no `breaks` on module edges, no `layer_violation` edge flag, no `boundary_breaks` counts, no `boundary_breaks_between` on lens facts, no `breaks` on feature edges. `rules.py` and its config (`repos.yaml › rules.kind`, `allowed`, …) are gone, and so are campaigns (breaks rolled up per target module). `analysis.json` schema → `faultline.analysis/4`.
- **Report:** no break facts, labels, snippets or campaigns; drift check D2 only tracks SDP violations.
- **LLM judge:** the rubric and summaries no longer see break facts. `C3_LAYER_LEAKAGE` stays as a check the LLM judges on the code; `extract_api_facade` now needs C3 or layer violations (back-edge / SDP evidence). The stub no longer proposes `extract_api_facade`. Prompt versions bumped (`rubric/3`, `summary/2`).
- **Tests:** the `boundary_break` mutant is dropped from the harness; the remaining mutants (`upward_import`, `new_cycle`) and decoys stay.
- **UI:** no break columns, badges, legend entries, KPIs or sort keys.

`has_rule_test` (ArchUnit module-access tests found in the repo) is a separate fact and stays.

## Consequences

- Coupling is judged on cycles, back-edges, SDP violations, fan-in/out, exposure and the clustering lens.
- The challenge's "architecture violation" example is no longer backed by a rule fact; if the team wants it back, a new ADR has to reintroduce a rule source.
