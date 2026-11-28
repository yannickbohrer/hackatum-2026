# 0002 · Two dimensions, facts fused per entity, fixed score formula

**Status:** Accepted · 2026-11-28

## Context

Slide 13: "Two judge dimensions with real evidence beat nine with vague LLM text." A single large number (the fan-in of `User`, the size of a big component) is often the entity doing its job, not a problem.

## Decision

- Dimensions: **structural coupling & boundaries** and **change risk**.
- Facts in the PoC: `fan_in_modules`, `fan_out_modules`, `boundary_breaks_in`, `boundary_breaks_out`, `back_edge_imports`, `churn` (log1p of squash-aware weighted churn), `complexity` (lizard CCN); module facts add `exposure` and `back_edge_weight`.
- Percentiles are mid-rank within each population (Java class, TS file, module). A value ≤ 0 gets pct 0.
- An entity becomes a finding only when **≥ 2 facts reach p90**; otherwise it goes to the watch list.
- `score = round(mean(top-3 pct) × (0.5 + 0.25 × min(convergence, 3)) × dimension_weight [× 0.5 for DTOs], 4)`; order by `(-score, entity id)`.
- Finding id: `"f:" + sha1(dimension|entity id)[:12]`.
- Churn: each commit weighs `min(1, 20 / files_touched)` per file, ×1.5 for fix/revert; drop commits over 500 files, rename-only commits and whitespace-only commits (`git log -w`).
- Boundary rule: Artemis' own ArchUnit rule (only `api`, `domain`, `dto` of another module may be imported). Breaks roll up into campaigns by target module.
- All weights live in `weights.yaml`.

## Consequences

- 5,407 boundary breaks become a handful of campaigns (core alone: 3,309).
- The DTO hub decoy in the harness stays below the top 5.
