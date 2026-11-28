# 0012 · UI navigation: Graph landing, System Modules, Global KPIs, Config, and module drill-down

**Status:** Accepted · 2026-11-28 · Supersedes the view layout in [0006](0006-web-stack.md) and starts the UI shell in parallel with backend facts work ([0008](0008-challenge-scope.md))

## Context

The target audience is senior engineers and engineering management who need a fast overview of an unfamiliar repository and want to understand how its architecture developed over time. While the backend clustering and fact-collection model is being rebuilt in parallel ([0010](0010-top-down-components.md), [0011](0011-component-identification.md)), the web UI needs a clean top-down shell that works on current `report.json` data and adapts easily as new global/module facts and multi-snapshot timelines arrive.

## Decision

- **Landing view (`Graph`):** System-module dependency graph on top, with a compact timeline bar (ready for multi-snapshot scrubbing over a configurable repository duration). Clicking any module/service opens its **Module Detail** drill-down view.
- **Top navbar (4 views):**
  1. `Graph` — interactive module graph + timeline bar.
  2. `SM` (System Modules) — searchable, sortable directory of all system modules and their facts; clicking a module opens **Module Detail**.
  3. `Global KPIs` — repo-wide facts, executive metrics, campaigns, and top findings (using current `report.json` data as-is until final KPI definitions land).
  4. `Config` — interactive client-side filters, visual thresholds, and timeline duration/granularity settings (never mutating deterministic facts).
- **Module Detail drill-down:** shows the module's key facts, LLM role brief, incoming and outgoing connections (clickable to hop to neighbouring modules), and findings touching the module with cited code snippets and GitHub permalinks.

## Consequences

- `web/` is restructured around these four views plus the shared `ModuleDetail` drill-down.
- Client-side config (filters, thresholds, timeline window) only controls display and highlighting; deterministic facts in `analysis.json` / `report.json` remain untouched.
- `report.json` types in `web/src/types.ts` remain compatible with `faultline.report/2` while accommodating optional future fields (`snapshots`, `deployable_unit`, and omitted PoC scores/ranks).
