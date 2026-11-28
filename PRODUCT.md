# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Primary: senior engineers and engineering managers who need a fast, trustworthy overview of an unfamiliar repository: its main components, how they connect, where the structural and change risks are, and how the architecture developed over time.

The CHECK24 jury at hackaTUM 2026 evaluates the product as an instance of this audience. They judge it against the challenge criteria (see Operating Context), both in a live demo and by clicking through on their own afterwards.

## Product Purpose

The-Quality-Fortress (codebase name: Faultline) visualises and judges a codebase. It turns deterministic static-analysis facts into a top-down picture of a system (components first, implementation detail only beneath verified problems) and layers a validated, cited LLM judgment on top of the most important findings.

Success means a newcomer understands the main modules and how they connect within minutes, sees the most important problems first rather than hundreds of warnings, and can follow any finding down to the graph location and the exact lines of code behind it.

## Positioning

The LLM sits on top of facts, not instead of them. Facts, scores and ranks are deterministic and byte-identical across runs for the same commit. LLM output only adds prose to existing findings; it is validated (citations inside the snippets, identifiers exist, numbers match facts) and dropped, never patched, when a check fails. Every judgment cites file and line.

## Operating Context

- Three-stage pipeline: `faultline analyze` → `analysis.json` (facts), `faultline explain` → `report.json` (LLM judgments, module briefs), `faultline web` (a static page that reads only `report.json`).
- Analysed repos: ls1intum/Artemis, nextcloud/server, openstreetmap/openstreetmap-website.
- Seen in two settings: projected during a live demo while a presenter talks, and on judges' own laptops without anyone explaining it.
- Challenge judging criteria: actionability (most important findings first), traceability (finding → graph → code lines), understandability (a newcomer grasps the main modules within minutes), robustness (repeat runs give the same top findings), efficiency (AI only where deterministic methods can't do the job).
- Bonus, only if time is left: compare snapshots before and after March 2025 for architectural drift.

## Capabilities and Constraints

- Two dimensions only: structural coupling and boundaries, and change risk.
- Views (ADR 0012, Global KPIs since removed): Graph (landing; verdict headline, repo-wide stats, module graph with timeline bar, top findings), Modules (directory of system modules), Components (artifacts, runtime roles, components), Config (display filters and thresholds), and a Module Detail drill-down with facts, role brief, connections and cited findings.
- Client-side config only changes display and highlighting; it never changes facts.
- The page reads nothing but `report.json`; any report can be dropped in. `web/dist` is committed and serving a report must not require Node.
- Stack: Vite + React 19 + TypeScript + Tailwind v4, built from shadcn, Magic UI and Aceternity components rather than bespoke components (team decision, ADR 0006).
- Analysis covers only what is in the repo, across all its languages; external libraries are black boxes. Non-product code (tests, scripts, docs, exercise templates) is out of scope for now.
- Open: the findings thresholds and the ranking formula are being designed with the team (ADR 0009); system components come from deployable units plus deterministic signals (ADR 0011). The UI must adapt as these land.

## Brand Commitments

- Product name shown in the UI: The-Quality-Fortress.
- CHECK24 branding is binding: the CHECK24 logo and CHECK24 blue stay.

## Evidence on Hand

- Real analysis output for Artemis at `d8fc451` (`out/artemis/<sha>/report.json`, linked as `web/public/report.json`).
- The challenge brief: `challenge.pdf`, summarised in `docs/challenge.md`.
- nextcloud/server and openstreetmap-website have not been analysed yet. Don't show figures, findings or screenshots for them until real reports exist.

## Product Principles

1. Facts before judgment: every claim on screen traces to a deterministic fact or a validated, cited LLM statement.
2. Most important first: lead with the few findings that matter, never a wall of warnings.
3. Top-down: system components and their connections first; classes, imports and code only beneath a problem.
4. Every finding is one click from its place in the graph and its exact code lines.
5. Readable without a guide: the page has to explain itself to someone clicking through alone, and still read when projected.
