# 0001 · Deterministic core, LLM on top

**Status:** Accepted · 2026-11-28

## Context

The CHECK24 brief (slide 11): "Stages 1 to 5 are deterministic engineering. The LLM sits on top of facts, not instead of them." Judges score robustness and traceability; a ranking that changes between runs, or depends on model output, fails both.

## Decision

- Three stages with one output each: `analyze` → `analysis.json`, `explain` → `report.json`, `web` reads only `report.json`.
- Facts, scores and ranks come only from `analyze`. `explain` can add prose to a finding but never create, drop or reorder one.
- `analysis.json` is canonical JSON (sorted keys) with no timestamps or run ids; runtime goes to `run.json`.
- Git windows are anchored to the pinned commit's timestamp. Graph inputs are sorted before every algorithm. Scores are rounded to 4 decimals; ties break by entity id.
- Analysed repos are bare clones in `~/.cache/faultline` with worktrees per SHA; SHAs are pinned in the committed `repos.lock.json`.

## Consequences

- The demo can print the same sha256 for two runs.
- No incremental cache is needed: a full Artemis analysis takes ~12 s.
- LLM prose is not claimed to be deterministic; it is cached by content hash instead (see 0005).
