# 0017 · Grounded LLM-as-a-Judge rubric, verification, and Stage 5→6 contract

**Status:** Accepted · 2026-11-28 · Builds on [0001](0001-deterministic-core.md), [0008](0008-challenge-scope.md), [0009](0009-facts-findings-ranking.md), [0014](0014-graph-visualization-and-schema-scope.md), and [0015](0015-architecture-metrics-and-false-positive-filters.md); refines [0005](0005-llm-backend-and-validation.md)

## Context

The engineering handoff for Stages 6–7 ([`../llm-judge-handoff.md`](../llm-judge-handoff.md)) specifies a grounded LLM-as-a-Judge layer using an atomic binary rubric, anti-halo field ordering, AST-guided multi-chunk code slices, and mechanical interval citation verification.

Several details in the initial handoff conflicted with existing Faultline invariants:
- Writing LLM output into `analysis.json` and dismissing/re-ranking candidates would break `analysis.json` byte-level determinism and the non-reordering invariant ([0001](0001-deterministic-core.md)).
- Stripping invalid citations and retrying/downgrading to `abstain` differed from the drop-whole-judgment validator rule in [0005](0005-llm-backend-and-validation.md).
- Including pre-/post-March 2025 drift (`D1`–`D3`) as a required output conflicted with its bonus-only scope ([0008](0008-challenge-scope.md)).
- Stage 5 ranking is still deferred ([0009](0009-facts-findings-ranking.md)).

This ADR adopts the Stage 6–7 judge design while resolving all four conflicts cleanly.

## Decision

### 1. Preserve `analysis.json` determinism and Stage 1–5 ownership ([0001](0001-deterministic-core.md))

- **Stages 1–5 (`faultline analyze` → `analysis.json`)** stay 100% deterministic and byte-identical across runs. They emit the Top 5–10 candidate files with:
  - A **Structural Context Card** (`file_path`, `metrics`, `scc_context`, `layer_violations`, `top_callers`).
  - An **AST-guided multi-chunk slice** (~250–300 lines: imports + header, cycle/layer-violation lines ±10, top 1–2 longest/highest-complexity methods), prefixed with 1-based line numbers and accompanied by `allowed_ranges: [[start, end], ...]`.
- **Stages 6–7 (`faultline explain` → `report.json`)** read `analysis.json` and write `report.json` (the sole input to the web UI). `analysis.json` is never modified by the LLM.
- **No silent drops or rank mutation:** Every candidate keeps its deterministic `stage5_rank` and facts intact in `report.json`. When `H3_JUSTIFIED_HUB == true` and all 5 structural checks (`C1`–`H2`) are `false`/`abstain`, the entry is flagged `justified_hub: true` (hidden from the default "Fix First" view in the UI, with a toggle to inspect dismissed hubs). Any LLM-derived `severity` / check count is stored alongside `stage5_rank` as an annotation, not a replacement for deterministic facts.

### 2. Atomic rubric and anti-halo schema (1 call per candidate)

- Evaluate each candidate in one structured JSON call via `llm.complete(prompt, schema)` ([0005](0005-llm-backend-and-validation.md)) at `temperature=0`, cached in `~/.cache/faultline/llm/` by SHA-256 of `(task, rubric_version, model, commit_sha, file_path, slice_text)`.
- **Anti-halo ordering:**
  1. `H3_JUSTIFIED_HUB` is evaluated **first** (semantic false-positive gate complementing the syntactic filters in [0015](0015-architecture-metrics-and-false-positive-filters.md)).
  2. Within every check, `citations` and `reasoning` precede `verdict` (`true` | `false` | `abstain`).
- **6 orthogonal checks:** `H3_JUSTIFIED_HUB`, `C1_MIXED_RESPONSIBILITY`, `C2_AVOIDABLE_CYCLE_LINK`, `C3_LAYER_LEAKAGE`, `H1_MONOLITHIC_METHOD`, `H2_HIGH_BLAST_RADIUS_STATE`.

### 3. Mechanical interval citation verification (refines [0005](0005-llm-backend-and-validation.md))

For every check with `verdict == true`, verify deterministically in Python:
- `file == candidate.file_path`,
- `start_line <= end_line`,
- `[start_line, end_line]` falls strictly inside one interval in `allowed_ranges`.

**Failure policy:** Invalid citations are stripped (never "fixed up" or invented). If a `true` check loses all valid citations, trigger **at most 1 retry** with the validation error; if it still fails, downgrade that check's verdict to `abstain` and record the failure/downgrade in the `report.json` receipt.

### 4. Stage 5 decoupling and optional drift bonus ([0008](0008-challenge-scope.md), [0009](0009-facts-findings-ranking.md))

- Stage 6–7 consumes only the Stage 5→6 candidate payload contract, staying decoupled from the final Stage 5 ranking formula ([0009](0009-facts-findings-ranking.md)).
- `drift_report` (`D1_NEW_CYCLES_INTRODUCED`, `D2_CROSS_MODULE_EROSION`, `D3_CONCENTRATED_HOTSPOT_GROWTH` computed deterministically in Python + 1 LLM interpretation call per repo) is an **optional** field in `report.json`, implemented only if time allows after the core 3-repo deliverables ([0008](0008-challenge-scope.md)).

## Consequences

- `analysis.json` remains byte-identical across runs; `report.json` carries all LLM judgments, `justified_hub` flags, verified citations, and receipts.
- [0005](0005-llm-backend-and-validation.md)'s drop-all rule is refined to per-check citation stripping + 1 retry + `abstain` downgrade, while preserving the guarantee that unverified citations never reach the UI.
- Budget stays at ~6–10 calls per repo (+1 optional drift call), well within API limits and 100% cacheable across demo reruns.
- [`../llm-judge-handoff.md`](../llm-judge-handoff.md) holds the full reconciled specification and JSON contracts.
