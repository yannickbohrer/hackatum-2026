# 0020 · Timeline: scheduled snapshot series with a scrubber

**Status:** Accepted · 2026-11-29 · Builds on [0001](0001-deterministic-core.md), [0009](0009-facts-findings-ranking.md), [0018](0018-declared-map-clustering-lens.md); goes beyond the bonus of [0008](0008-challenge-scope.md)

## Context

The brief's bonus compares snapshots before and after March 2025. The team decided to build the general case: analyse each repo at many points in its history and scrub through them in the page.

## Decision

- **A schedule per repo** says which range (the last N days, weeks or months before the newest commit, or fixed from / until dates; until empty = newest commit) and how often (day, week, 2 weeks, month, quarter). The default is the last 3 months, weekly. A schedule over 400 points is refused. Defaults live in the optional `timeline:` block of `repos.yaml`; the runs page saves overrides in `out/schedules.json` (ignored by git).
- **Points** are resolved like S0: for each date, the last first-parent commit before it. Same schedule and clone give the same SHAs; duplicates are dropped; the branch head is the last point when `until` is empty. `repos.lock.json` keeps pinning only S0 and S1.
- **Each point runs the normal pipeline** (`analyze` → `report`, no LLM) in a temporary worktree that is removed afterwards (disk). `out/<repo>/<sha>/point.json` keeps what the series needs, so a point is analysed once; a schema bump makes it stale. `analysis.json` of non-pinned points is deleted after the report is built.
- **`out/<repo>/timeline.json`** (`faultline.timeline/1`) is built from the point files: headline numbers per point, a series per declared module (`null` where the module does not exist yet, never a violation), and the facts that changed between consecutive points (cycles added or removed, module edges, modules, lens findings, churn growth). It is deterministic (same input, same sha256) and facts only: it never reads the mock `findings` or `ranking` of `report.json` (ADR 0009).
- **Churn window:** with `shallow_since` 2024-03-01 and a 365-day window, points before 2025-03-01 have `partial_window: true`; the page warns there.
- **Page:** the runs page has a schedule card per repo (from, until, how often, Run, progress). Once a timeline exists, a scrubber over its points sits above every view. Numbers follow the thumb from `timeline.json`; the full `report.json` loads when it rests (250 ms).
- **Server:** `GET/PUT /api/schedules`, `POST /api/timeline/<repo>/run` (one background job per repo), `GET /api/timeline/<repo>`. Needs `faultline web <repo> --serve`; the static build has no scrubber.
- **Any repo:** the runs page lists the repos that were added there, have a saved schedule, or have results in `out/`; nothing is hardcoded. A repo is added by its https Git URL (name, branch, history depth and churn window optional) and stored in `out/custom_repos.json` (not committed). There is no analysis config to write: source roots are discovered by `analyze` (config-free discovery). `repos.yaml` stays a list of known names with git metadata.
- **No LLM** on the timeline. If the judge returns, it can annotate points on demand.

## Consequences

- Artemis measured: ~19 s per point; 8 quarterly points took 154 s.
- Cloning Nextcloud and OSM happens on the first Run of their schedule.
- Entity ids are file paths, so renames break file-level series; the series is per declared module.
