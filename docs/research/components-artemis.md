# System components and new facts on Artemis

Date: 2026-11-28 · Artemis `d8fc451` · ADRs [0009](../decisions/0009-facts-findings-ranking.md), [0010](../decisions/0010-top-down-components.md), [0011](../decisions/0011-component-identification.md), [0013](../decisions/0013-runtime-role-evidence.md), [0015](../decisions/0015-architecture-metrics-and-false-positive-filters.md) (proposed)

Reproduce: `faultline analyze artemis && faultline report artemis && faultline web artemis --serve`. The **Components** view shows these results.

## Pipeline changes

- `analysis.json` is now schema `faultline.analysis/3`, **facts only**. The PoC ranking (percentiles, p90 convergence, score, rank) is removed. Per-entity raw facts and their evidence are under `entities`.
- `faultline report` builds the frontend's `report.json` without an LLM. Its ranking is a **mock** (`ranking.mock = true`, `finding.mock = true`) until the team designs the ranking. `faultline explain` is retired.
- TS coverage now includes the in-repo library `tum-aet-ui`, and Angular templates are parsed (1,066). Internal TS imports resolve at 100 %, up from 86.6 %; the ~2,100 `@tumaet/ui-angular` imports now resolve through the library's `package.json` exports.

## Components (deterministic clustering inside executable artifacts)

**Method** (`components.py`):
- Graph: an undirected import graph per artifact. Edges into data-only types and stateless utilities are dropped from clustering, because shared code never ties components together (ADR 0013).
- Seed: folders, split into their connected parts.
- Clustering: multi-level Louvain with sorted node order and no randomness.
- Parameter: resolution 1.0, **provisional**.
- Naming: components are named after their dominant folder.

| Artifact | Entities | Components (vs 34 folders) | Adjusted Rand index vs folders | Share in folder's home component |
|---|---|---|---|---|
| server `art:gradle:Artemis` | 4,303 classes | 20 | 0.58 | 0.89 |
| web client `art:angular:artemis` | 2,226 TS files | 14 | 0.39 | 0.76 |

For the server, the folders are Artemis's declared, architecture-test-enforced modules, so the second and third columns are the evaluation against the reference architecture.

**Server merges:**
- `programming` + `localci` + `localvc` + `jenkins`
- `exercise` + `assessment` + `athena` + `modeling`
- `core` + `buildagent` + `aiworker`
- `communication` + `course` + `globalsearch` + `calendar`
- `account` + `admin` + `deimos`

**Limitations:**
- Central behaviour hubs (repositories, authorization services) are absorbed into their heaviest user and listed as "misplaced".
- The build agent and AI worker merge into `core`, because clustering sees only code imports and no deployment roles.

**Client ↔ server:** REST links lifted to component level give 57 component pairs. Examples: client `exercise` → server `exercise` (79 linked calls), `programming` → `programming` (76), `exam` → `exam` (67).

## New facts (`facts_extra`, `ts_cohesion`)

| Fact | Artemis |
|---|---|
| Java LCOM4 (constructors, static methods and accessors excluded) | 1,556 classes: 1,209 have 1 component, 347 have 2 or more. Highest: `LocalCIService`, `RestClientConfiguration`, `AtlasAgentToolConfig` (12) |
| TS LCOM4 (templates count as usage) | 1,575 classes: 1,037 have 1 component, 337 have 2 or more |
| REST | 1,232 endpoints; 1,060 client calls, 1,033 resolved, **858 linked (81 %)** |
| Cheapest cycle cuts | all 168 feedback-arc-set edges, cheapest first, each with its concrete import line (e.g. `account → exam`: `User.java:55`) |
| Misplaced shares | in/out edge shares per module for 6,728 entities (facts only, no threshold) |
| Shared code | data-only types and stateless utilities used by at least 2 other code units, per owning unit |

All facts are deterministic: two `analyze` runs give the same sha256.
