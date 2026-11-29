# Plan: timeline with a scrubber and an analysis per snapshot

**Status:** Phases 1–3 and 5 implemented 2026-11-29 (see [ADR 0020](../decisions/0020-timeline.md)): schedules per repo on the runs page, `faultline timeline`, `timeline.json`, scrubber. Phase 0 (clone Nextcloud and OSM) happens on their first Run. Phase 4 (LLM) not built. Correction: `TimelineBar` was already used by `GraphView`; the new scrubber sits above all views.
**Builds on:** ADR 0001 (determinism), 0008 (scope, bonus), 0009 (no ranking yet), 0010 (top-down), 0017 (LLM judge, drift D1–D3), 0018 (declared modules as the map, clustering as a lens).

## Goal

A slider in the web app that moves through a repo's history. At every point, the page shows that snapshot's analysis:
headline numbers update instantly while scrubbing, and the full report (components, graph, findings) loads when the
slider stops. The March 2025 bonus comparison (S0 vs S1) is one case of this, so it is built first and generically.

## State of the codebase today

| Area | State | Consequence for the plan |
|---|---|---|
| Repos | Artemis, Nextcloud and OSM are all modelled (ADR 0018, Phases 4–5 merged). `repos.lock.json` pins S0 and S1 for all three | The timeline can cover all three, but see the next row |
| Clones and outputs | Only Artemis is cloned (`artemis.git`) and only Artemis S1 is analysed (`out/artemis/d8fc4519…`). S0 worktree exists but is not analysed. Nextcloud and OSM are not cloned. A stray `laravel-laravel-2c5649.git` clone is in the cache and is not in `repos.yaml` | New phase 0: clone Nextcloud/OSM and analyse S0 and S1 for all three. Ask the team about the Laravel clone (AGENTS.md: no new repos without the team) |
| Pipeline | `analyze` → `analysis.json` (`faultline.analysis/3`, facts only), `report` → `report.json` (`faultline.report/2`, mock ranking, no LLM). `explain` is retired. Output dir per snapshot: `out/<repo>/<sha>/` | The timeline runs `analyze` and `report` per point. No LLM is needed |
| What the page reads | `report.json` only. It has `counts`, `modules` (112 for Artemis, artifact and component level), `module_edges`, `lens_findings`, `features`, `sccs`, `units`, `receipt`, `window`. `analysis.json` has 34 modules and different `propagation_cost` and `modularity_q` values | The scrubber's headline numbers must be the numbers the page shows, so `timeline.json` is built from `report.json` (checked against `analysis.json` in phase 2) |
| Ranking | `report.findings` and `report.ranking` are a marked **mock** (ADR 0009) | The timeline must not plot finding counts or scores. Use facts: cycles, edges, breaks, SDP violations, lens findings, churn |
| New facts since v1 | `sdp_violations`, `instability`, `exposure`, `propagation_cost`, `modularity_q`, runtime roles, cross-tier features, lens findings (fused / split / misplaced) | Candidates for the per-point series |
| Web | `TimelineBar.tsx` (slider over `report.snapshots`) exists but **nothing imports it**. `App.tsx` already has `snapshotIndex` state, a run list (`/api/runs`, `/api/runs/<repo>/<sha>`) and a hash router (`#/sm/m/<module>/<finding>`) | Revive `TimelineBar` instead of writing a new one. Add the snapshot to the hash so a link opens at a point in time |
| Server | `web.py` lists `out/*/*/report.json` and serves one run per sha | A timeline is one more file per repo: `out/<repo>/timeline.json` plus a route for it |
| Tests | `tests/fixture.py` builds a <30-file Java repo from files, not from git history. There are also `test_report.py`, `test_lens.py`, `test_nextcloud.py`, `test_rails.py` and others | A new fixture helper that builds a small git history is needed for phase 5 |
| Disk | 25 GiB free (95 % full), up from 13 GiB | Still one worktree at a time. Artemis worktrees are 190–240 MB each |

## What we measured

| | Value | Source |
|---|---|---|
| `analyze` runtime, Artemis | 22 s per snapshot | `out/artemis/<sha>/run.json` |
| `analysis.json` / `report.json`, Artemis | 16 MB / 1.9 MB | `out/artemis/<sha>/` |
| History available | from 2024-03-01 (`shallow_since`, same for all three repos), ~4,800 first-parent commits for Artemis | `repos.yaml`, bare clone |
| Churn window | 365 days, anchored to the snapshot's commit (all three repos) | `repos.yaml: window_days` |
| LLM call (retired judge) | ~2,000 tokens in / ~820 out | 88 cached calls |
| Nextcloud and OSM runtime and size | **not measured yet**, measured in phase 0 | |

### Two constraints that shape the plan

1. **The churn window limits the earliest useful snapshot.** With a 365-day window and history starting 2024-03-01,
   only snapshots from about 2025-03-01 onward have a full window. Even S0 (2025-02-28) is one day short. Earlier
   snapshots would show too little churn because the history is cut off, not because the code changed less.
2. **Disk.** Worktrees are created, analysed and removed one at a time. `analysis.json` (16 MB for Artemis) is
   gzipped or deleted once the point's `report.json` and the timeline are built.

## Cost

| Granularity (3 repos) | Snapshots | Compute (Artemis timing as a guide; Nextcloud and OSM to be measured) | LLM |
|---|---|---|---|
| Monthly, 2025-03 → now | ~65 | ~25 min serial, ~8 min with 4 jobs | none |
| Weekly, 2025-03 → now | ~270 | ~100 min serial | none |
| Every commit | ~4,800 per repo | ~30 h per repo | not sensible |

Compute here includes `report` per point, which I have not timed separately. The LLM is retired, so the timeline
costs nothing in API fees today. If the judge returns, see phase 4 (about $0.50 for all monthly points with Haiku).

## Decisions for the team

1. **Go beyond the bonus?** The brief asks only for before/after March 2025. A timeline is an extension.
   Recommendation: build phases 0–2 for S0/S1 (that is the bonus), then decide on the series.
2. **Time range.** (a) 2025-03 → now with the current clones (recommended, no deeper fetch), or (b) deepen the clones
   to 2023-03-01 so the timeline can start in 2024-03. Option (b) changes a fetch, which AGENTS.md says needs the team.
3. **Granularity.** Monthly (recommended) or weekly.
4. **Clones.** Confirm that cloning Nextcloud and OSM now is allowed (they are the repos in ADR 0008), and what to do
   with the unused Laravel clone in `~/.cache/faultline`.
5. **LLM on the timeline.** None (recommended while `explain` is retired and the ranking is a mock).

## Phases

### Phase 0: complete S0 and S1 for all three repos (~1 h, mostly waiting)

- `faultline fetch nextcloud` and `faultline fetch osm` (after decision 4), then `analyze` and `report` for S0 and S1
  for each repo. Only Artemis S1 exists today.
- Record per-repo runtime and output size in this plan, so the cost table above can be replaced with measured numbers.
- Check determinism: run `analyze` twice, compare the printed sha256.
- This alone gives the data for the bonus comparison.

### Phase 1: snapshot series and batch analysis (backend, ~2 h)

- `repos.yaml`: optional `timeline: {from: "2025-03-01", every: month}` per repo, next to `snapshots`.
- `repos.fetch`: resolve each anchor the way S0 is resolved today (`rev-list -1 --first-parent --before=…`) and pin
  the SHAs and commit times in `repos.lock.json` under `timeline`. S0 and S1 stay as they are. Note that
  `fetch --update` moves S1 to a new SHA; the timeline's last point is S1, and earlier points do not move.
- New command `faultline timeline <repo> [--jobs N] [--force]` in `cli.py`:
  - for each pinned point: add a worktree, run `analyze_snapshot` and `report.write_report`, write
    `out/<repo>/<sha>/analysis.json`, `report.json` and `run.json` exactly as `analyze` and `report` do today, then
    remove the worktree (S0 and S1 worktrees are kept);
  - skip a point when its `analysis.json` exists and its `schema` matches `analyze.SCHEMA` (safe because the output is
    deterministic); a schema bump makes every point stale and a rerun refills it;
  - `--jobs` uses separate processes; memory and disk limit it to about 4.
- Parse coverage per snapshot (`analysis.parse_coverage`) is carried into the timeline so a dip caused by the parser
  can be told apart from a real change.

### Phase 2: `timeline.json`, deterministic and small (backend, ~3 h)

New module `timeline.py`, run at the end of `faultline timeline` and also available as `faultline timeline <repo> --build`.
It reads each point's `report.json` (plus `analysis.json` for parse coverage and churn) and writes
`out/<repo>/timeline.json` (target < 1 MB). Facts only: no scores, ranks, thresholds, and nothing from the mock
`findings` or `ranking` (ADR 0009).

- **Per point:** sha, commit time, label (S0, S1, `2025-06`), window, parse coverage, entities and LOC per language,
  declared modules, module edges, boundary breaks, back edges, SDP violations, size of the largest SCC, modularity Q,
  propagation cost, total weighted churn, counts of lens findings by kind (fused, split, misplaced), deployable units
  and runtime roles.
- **Per module, as a series:** LOC, fan-in, fan-out, instability, exposure, boundary breaks in, churn. Keyed by the
  module id used in `report.modules`. For Artemis, `report.modules` has 112 entries (artifact and component level) and
  `analysis.modules` has 34 declared modules; the series is built on the declared ones, and component-level
  entries are added only if the ids stay stable between points (checked in this phase).
  A module missing from an older tree is `null` with `"absent": true`, never reported as a violation, because
  `repos.yaml` describes today's layout.
- **Changes between consecutive points (facts, the base for drift D1–D3 in ADR 0017):** cycles that appear or go away
  (matched by member modules), new and removed module edges, rule violations that appear or go away, modules whose
  churn share grows, lens findings that appear or go away.
- **Source check:** `report.counts` and `analysis.counts` differ today (for example `propagation_cost` 0.3092 vs
  0.9715 for Artemis, because the report counts 112 modules and the analysis 34). Before building, confirm which one
  the page shows and use that one for the headline numbers, so the scrubber never disagrees with the report.
- Determinism: sorted keys, sorted lists, 4-decimal rounding, ties broken by id, written with `jsonio.write`. Built
  twice, it has the same sha256.
- File-level history is out of scope. Entity ids are file paths, so renames break the series.

### Phase 3: scrubber in the web app (frontend, ~3 h)

The UI is due for an overhaul (AGENTS.md), so keep this small.

- Revive `TimelineBar.tsx` (currently unreferenced) and mount it under the header in `App.tsx`, fed by `timeline.json`
  instead of `report.snapshots`. Use the existing `snapshotIndex` state.
- `web.py`: serve `out/<repo>/timeline.json` (for example `GET /api/runs/<repo>/timeline`), and include the repo's
  points in `/api/runs`. In the static build, copy `timeline.json` next to the `report.json` files.
- While scrubbing, headline numbers (`StatStrip`) read from `timeline.json` with no request. When the slider stops
  (debounced ~250 ms), load that point's `report.json` and swap the report in `App.tsx`; keep the last few in memory.
- Hash router: add the snapshot (for example `#/s/2025-06/sm/m/exam`) so a shared link opens at a point in time.
- A small line chart of one metric from a menu (largest SCC, module edges, boundary breaks, SDP violations, churn),
  with S0, S1 and March 2025 marked on the track.
- Module detail: a per-module history chart from the series.
- Mark points with low parse coverage in the UI.
- Verify in a browser before calling it done (AGENTS.md).

### Phase 4: LLM (optional; only if `explain` and the ranking return)

- Today `explain` is retired, so the timeline needs no LLM. If it returns, run the judge on S0 and S1, and on a
  timeline point only when someone opens it. All monthly points with Haiku cost about $0.50 for the three repos.
- Change the cache key so unchanged files are reused across snapshots: take `commit_sha` out of the judge payload in
  `explain.judge_candidate` and key on file path, slice hash and facts card. Bump `RUBRIC_VERSION`.
- One drift interpretation call per repo over the phase 2 changes (ADR 0017, D1–D3). It adds prose and never changes
  the facts or a rank.

### Phase 5: tests and checks (~1 h, alongside phases 1–3)

- Add a helper in `tests/fixture.py` that commits a small repo in three steps (baseline, a cycle added, the cycle
  removed). Test that `timeline.json` reports the cycle appearing at point 2 and going away at point 3.
- Test that a declared module missing from an older point is marked `absent`, not counted as a violation.
- Determinism: run `faultline timeline` twice and compare the sha256 of `timeline.json`.
- Test that the timeline never reads `findings` or `ranking` from `report.json`.
- `pytest` stays green.

## Order

1. Team decisions 1–5.
2. Phase 0, then phases 1–2 with only S0 and S1. This produces the bonus result for all three repos.
3. Phase 3 on S0/S1, then add the monthly series (one config block per repo plus a batch run).
4. Phase 5 alongside phases 1–3.
5. Phase 4 only if the LLM layer returns and time is left.

About 10 hours in total. After that, the series is a config change and a batch run.

## Risks

| Risk | Mitigation |
|---|---|
| Disk runs out | One worktree at a time, removed after analysis; gzip or delete `analysis.json` after the timeline is built |
| `repos.yaml` (declared modules, rules, non-product globs) does not fit older trees | `absent` marker; show parse coverage and declared-module coverage per point |
| Parser or framework readers fail on older code | Parse coverage per point; the UI marks points with low coverage |
| Schema change makes all snapshots stale | The skip check includes `schema`; a rerun of monthly points takes ~8 min (Artemis timing) |
| `report.json` numbers differ from `analysis.json` | Decide the source in phase 2 and test that the timeline's last point equals the page's numbers |
| Mock ranking leaks into the timeline | Do not read `findings` or `ranking`; covered by a test |
| Scope creep before the core work for three repos is done | Phases 0–2 on S0/S1 first; the series is a config change on top |
