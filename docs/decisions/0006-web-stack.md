# 0006 · Web: Vite + React with Magic UI and Aceternity, dist committed

**Status:** Accepted · 2026-11-28 · Supersedes the first single-file HTML page

## Context

The first web stage was one hand-written HTML file. The team asked for a cleaner frontend built from Magic UI and Aceternity components (not a custom design pass). Audience: judges and codebase newcomers. Serving a report must not require Node.

## Decision

- `web/`: Vite 8, React 19, TypeScript, Tailwind v4, shadcn (radix, preset nova), motion, lucide.
- Components: Magic UI (number-ticker, bento-grid, border-beam, dot-pattern, blur-fade, magic-card, animated-shiny-text) and Aceternity (code-block, spotlight, glowing-effect, hover-border-gradient).
- Views: overview first, then module map, findings, campaigns, DSM. Finding cards follow slide 12: measured facts on top (bar length = exact percentile, p90 tick), LLM judgment below, cited code with highlighted lines and GitHub permalinks.
- The code block uses PrismLight with only Java and TypeScript registered (bundle 1.25 MB → 516 kB).
- `web/dist` is committed; `faultline web` copies it next to `report.json` and can serve it.

## Consequences

- Rebuild and commit `web/dist` after any UI change.
- The page reads nothing but `report.json`, so any report can be dropped in.
