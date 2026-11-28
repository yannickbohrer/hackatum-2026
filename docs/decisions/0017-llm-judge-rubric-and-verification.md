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

- **Stages 1–5 (`faultline analyze` → `analysis.json`)** stay 100% deterministic and byte-identical across runs. `analysis.json` holds facts only ([0009](0009-facts-findings-ranking.md)).
- **Candidate assembly (`report.build_candidates`)** runs in `faultline explain` on top of `analysis.json` and emits the Top 5–10 candidate files with:
  - A **Structural Context Card** (`file_path`, `metrics`, `scc_context`, `layer_violations`, `top_callers`).
  - An **AST-guided multi-chunk slice** (~250–300 lines: imports + header, cycle/layer-violation lines ±10, top 1–2 longest/highest-complexity methods), prefixed with 1-based line numbers and accompanied by `allowed_ranges: [[start, end], ...]`.
- **Stages 6–7 (`faultline explain` → `report.json`)** read `analysis.json` and write `report.json` (the sole input to the web UI). `analysis.json` is never modified by the LLM.
- **No silent drops or rank mutation:** Every candidate keeps its deterministic `stage5_rank` and facts intact in `report.json`. When `H3_JUSTIFIED_HUB == true` and all 5 structural checks (`C1`–`H2`) are `false`/`abstain`, the entry is flagged `justified_hub: true` (hidden from the default "Fix First" view in the UI, with a toggle to inspect dismissed hubs). Any LLM-derived `severity` / check count is stored alongside `stage5_rank` as an annotation, not a replacement for deterministic facts.

### 2. Stage 6 — LLM Judge ("What do you send?")

- Evaluate each candidate in one structured JSON call via `llm.complete(prompt, schema)` ([0005](0005-llm-backend-and-validation.md)) at `temperature=0`, cached in `~/.cache/faultline/llm/` by SHA-256 of `(task, rubric_version, model, input)` where `input` includes `commit_sha`, `file_path`, `structural_context`, `allowed_ranges`, `slice_text`, and `schema`.
- **Anti-halo ordering:**
  1. `H3_JUSTIFIED_HUB` is evaluated **first** (semantic false-positive gate complementing the syntactic filters in [0015](0015-architecture-metrics-and-false-positive-filters.md)).
  2. Within every check, `citations` and `reasoning` precede `verdict` (`true` | `false` | `abstain`).
- **6 orthogonal checks:** `H3_JUSTIFIED_HUB`, `C1_MIXED_RESPONSIBILITY`, `C2_AVOIDABLE_CYCLE_LINK`, `C3_LAYER_LEAKAGE`, `H1_MONOLITHIC_METHOD`, `H2_HIGH_BLAST_RADIUS_STATE`.

### 3. Stage 7 — Explain ("How do you rank & explain?")

Stage 7 makes the deterministic ranking transparent and actionable without letting the LLM reorder findings:

1. **Ranking rationale (`rank_rationale`):** 1–2 grounded sentences per judged finding linking the deterministic metric facts (churn, complexity/CCN, fan-in, boundary breaks, SCC membership) with the verified Stage 6 checks that confirmed the issue.
2. **Validated first refactoring step (`first_cut_refactor`):** Structured object upgrading free-text `recommended_action`:
   - `tactic` from the closed list ([0005](0005-llm-backend-and-validation.md)): `extract_api_facade` | `invert_dependency` | `replace_call_with_event` | `split_class` | `move_class` | `accept_as_intentional`.
   - `action`: 1–2 concrete sentences naming exact methods/dependencies and line ranges.
   - `citations`: verified `{file, start_line, end_line}` intervals inside `allowed_ranges`.
   - `target_module`: required only for `move_class` (must be an existing declared module ≠ current module).
3. **Executive summaries for the jury (`repo_summary` & `module_summaries`):** 1 cached LLM call per repo producing a concise repo-level "At a glance" summary (headline + 3–4 grounded bullets) and 1–2 sentence summaries for modules with judged findings.

### 4. Mechanical verification & grounding (refines [0005](0005-llm-backend-and-validation.md))

Run deterministic Python verifiers before writing `report.json`:
- **Interval citations (Stage 6 checks + `first_cut_refactor.citations`):** `file == candidate.file_path`, `start_line <= end_line`, and `[start_line, end_line]` falls within one interval in `allowed_ranges`.
- **Tactic preconditions (`first_cut_refactor.tactic`):** Verify that the chosen tactic matches deterministic facts and verified checks (e.g., `extract_api_facade` requires boundary breaks or `C3_LAYER_LEAKAGE`; `invert_dependency` requires cycle/back-edge facts or `C2_AVOIDABLE_CYCLE_LINK`; `split_class` requires `C1_MIXED_RESPONSIBILITY` / `H1_MONOLITHIC_METHOD` or high complexity/fan-out; `accept_as_intentional` requires `justified_hub == true`).
- **Numbers & identifiers (`rank_rationale`, `first_cut_refactor.action`, `repo_summary`, `module_summaries`):** Every standalone number must appear in the candidate/repo facts or `allowed_ranges`; every backticked identifier must exist in the sent slice, declared modules, or finding metadata.

**Failure policy:** Invalid citations are stripped (never "fixed up" or invented). If a `true` check loses all valid citations, or if `rank_rationale` / `first_cut_refactor` fails validation, trigger **at most 1 retry** with the exact validation error. After retry: still-failing checks downgrade to `abstain`, an ungrounded `rank_rationale` abstains, an invalid `first_cut_refactor` is dropped (`null`), and ungrounded summary bullets/module summaries are dropped — all recorded in `report.json.receipt`.

### 5. Stage 5 decoupling and optional drift bonus ([0008](0008-challenge-scope.md), [0009](0009-facts-findings-ranking.md))

- Stage 6–7 consumes only the Stage 5→6 candidate payload contract, staying decoupled from the final Stage 5 ranking formula ([0009](0009-facts-findings-ranking.md)).
- `drift_report` (`D1_NEW_CYCLES_INTRODUCED`, `D2_CROSS_MODULE_EROSION`, `D3_CONCENTRATED_HOTSPOT_GROWTH` computed deterministically in Python + 1 LLM interpretation call per repo) is an **optional** field in `report.json`, implemented only if time allows after the core 3-repo deliverables ([0008](0008-challenge-scope.md)).

## Consequences

- `analysis.json` remains byte-identical across runs; `report.json` carries all LLM judgments, `justified_hub` flags, verified citations, and receipts.
- [0005](0005-llm-backend-and-validation.md)'s drop-all rule is refined to per-check citation stripping + 1 retry + `abstain` downgrade, while preserving the guarantee that unverified citations never reach the UI.
- Budget stays at ~6–10 calls per repo (+1 optional drift call), well within API limits and 100% cacheable across demo reruns.
- [`../llm-judge-handoff.md`](../llm-judge-handoff.md) holds the full reconciled specification and JSON contracts.
