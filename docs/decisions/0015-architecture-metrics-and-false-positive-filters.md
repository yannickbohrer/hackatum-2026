# 0015 · Architecture-level metrics, false-positive filters, and excluded code-level metrics

**Status:** Proposed · 2026-11-28 · Builds on [0008](0008-challenge-scope.md), [0009](0009-facts-findings-ranking.md), [0010](0010-top-down-components.md), [0012](0012-ui-overview-and-navigation.md), and [0014](0014-graph-visualization-and-schema-scope.md)

## Context

The top-down architecture ([0010](0010-top-down-components.md)) and `Global KPIs` / `ModuleDetail` views ([0012](0012-ui-overview-and-navigation.md)) target senior engineers and engineering management across heterogeneous stacks (Java/TS, PHP/Vue, Ruby/JS). Meanwhile, [0009](0009-facts-findings-ranking.md) separates deterministic facts from ranking, and [0014](0014-graph-visualization-and-schema-scope.md) scopes the MVP graph to `IMPORTS`-only edges and drops `CO_CHANGES` graph edges.

We need a minimal, language-agnostic set of architecture-level metrics and false-positive filters that avoid code-level noise.

## Decision

### 1. Guiding principle

**The closer a metric is to raw code syntax, the noisier and less portable it becomes.**

Top-level facts measure **system- and component-level architecture** using only deterministic, language-agnostic signals. Code-level metrics (`CCN`, `LCOM4`) remain strictly **drill-down evidence** beneath verified architectural problems ([0010](0010-top-down-components.md)), and all metrics are emitted as **facts, never fused scores** ([0009](0009-facts-findings-ranking.md)).

### 2. Core architecture metrics (adopt)

Computed deterministically from the aggregated `IMPORTS` dependency graph:

- **Propagation Cost** *(System / Global KPI — Structural Coupling & Boundaries)*: Percentage of system components/modules reachable directly or transitively from a change (transitive closure of the dependency graph). Quantifies system-wide blast radius without requiring a DSM UI.
- **Newman Modularity ($Q$)** *(System / Global KPI — Structural Coupling & Boundaries)*: Single scalar $Q \in [-0.5, 1.0]$ measuring how well declared component/module boundaries match actual dependency density. Tracks architectural alignment and drift over time.
- **Instability ($I$) & Stable Dependencies Principle (SDP) violations** *(Component & Edge — Structural Coupling & Boundaries)*:
  - $I = \frac{C_e}{C_a + C_e} \in [0, 1]$ from incoming ($C_a$) and outgoing ($C_e$) component dependencies.
  - An **SDP violation** flags edges where a more stable component depends on a less stable one ($I_{\text{src}} < I_{\text{tgt}}$), stored directly on `DEPENDS_ON` edge `flags` ([0014](0014-graph-visualization-and-schema-scope.md)).
  - Fully language-agnostic — provides deterministic layering checks for Nextcloud (PHP) and OpenStreetMap (Ruby), which lack ArchUnit rules.

### 3. Borderline / conditional metrics

- **Component Ownership / Bus Factor** (`distinct_authors`, `top_author_share` — *Change Risk*): Allowed **only** as an optional **component-level context fact** (e.g. in `ModuleDetail`). Never emitted as a file-level metric or warning, because single-author files are normal and noisy.
- **Cross-Component Co-Change** *(Hidden / logical coupling)*: Cut from MVP graph edges per [0014](0014-graph-visualization-and-schema-scope.md). If re-enabled later (e.g. for clustering validation in [0011](0011-component-identification.md)), it stays restricted to component pairs without a static edge, with tests excluded, mega-commits (`> 30` files) dropped, and minimum shared-commit + coupling thresholds.

### 4. Mandatory false-positive filters

- **Dependency graph (all 4 languages):** Mark/exclude pure data and type definitions (DTOs, records, entities, interfaces, enums), TypeScript barrel files (`index.ts`), and shared utilities/loggers so they do not inflate centrality or tie unrelated components together ([0013](0013-runtime-role-evidence.md)).
- **Git churn:** Keep whitespace-insensitive (`-w`), rename-tracked (`-M`), mega-commit-filtered `git log --numstat`, and add `--no-merges` (plus optional activity floor / recency weighting).

### 5. Explicitly excluded (code-level noise or stack-fragile)

- **Code clones / CPD (Rabin-Karp) & AST block duplicates:** High false-positive rate on boilerplate, DTOs, and framework conventions.
- **Martin's Abstractness ($A$) & Distance ($D = |A + I - 1|$):** Depends on explicit `interface`/`abstract` syntax and breaks on Ruby (OpenStreetMap).
- **Short-term rework churn (14–30 days):** Too close to individual commits for the core architecture report; parked exclusively as an optional indicator if the pre/post-March-2025 AI-drift bonus ([0008](0008-challenge-scope.md)) is built.
- **Composite Hotspot Score (`Churn × Complexity`):** Disallowed as a fact in `analysis.json` ([0009](0009-facts-findings-ranking.md)); `churn` and complexity stay separate facts.

## Consequences

- `Global KPIs` ([0012](0012-ui-overview-and-navigation.md)) gains two concrete, language-agnostic system KPIs: **Propagation Cost** and **Newman Modularity $Q$**.
- `DEPENDS_ON` edges ([0014](0014-graph-visualization-and-schema-scope.md)) can carry `sdp_violation` alongside `cycle_edge` and `layer_violation`, working uniformly across Artemis, Nextcloud, and OpenStreetMap.
- Multi-language parsers (`parse_java`, `parse_ts`, `parse_php`, `parse_ruby`) share consistent noise filters for barrel files, pure type/data files, and shared utilities.
- `docs/metrik.md` serves as the background rationale; this ADR is the binding record once accepted by the team.
