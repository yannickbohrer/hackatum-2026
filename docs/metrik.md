# Architecture Metrics Proposal

**Context:** Background rationale for [ADR 0015](decisions/0015-architecture-metrics-and-false-positive-filters.md). Aligns with [ADR 0008](decisions/0008-challenge-scope.md) (two dimensions: *Structural Coupling & Boundaries* and *Change Risk*; 3 multi-language repos), [ADR 0009](decisions/0009-facts-findings-ranking.md) (deterministic facts first, ranking designed later), [ADR 0010](decisions/0010-top-down-components.md) (top-down: system components first, code detail only in drill-down), [ADR 0011](decisions/0011-component-identification.md) (deterministic component identification), [ADR 0012](decisions/0012-ui-overview-and-navigation.md) (`Global KPIs` & `ModuleDetail` views), [ADR 0013](decisions/0013-runtime-role-evidence.md) (shared code never ties candidates together), and [ADR 0014](decisions/0014-graph-visualization-and-schema-scope.md) (`IMPORTS`-only graph, no MVP `CO_CHANGES` graph edges).

## Guiding Principle

**The closer a metric is to raw code syntax, the noisier and less portable it becomes.**

Our target audience is senior engineers and engineering management evaluating unfamiliar, multi-language repositories (Java/TypeScript, PHP/Vue, Ruby/JS). Top-level metrics therefore measure **system- and component-level architecture**, stay **100% deterministic and language-agnostic**, and leave code-level metrics (`CCN`, `LCOM4`) strictly for drill-down beneath verified architectural problems. All metrics are emitted as **raw facts, never fused scores** ([ADR 0009](decisions/0009-facts-findings-ranking.md)).

---

## Core Architecture Metrics (Adopt for MVP)

Computed deterministically from the aggregated `IMPORTS` dependency graph ([ADR 0014](decisions/0014-graph-visualization-and-schema-scope.md)):

### 1. Propagation Cost
- **Level:** System (Global KPI)
- **Dimension:** Structural Coupling & Boundaries
- **Empirical Basis:** MacCormack, Rusnak & Baldwin (DSM theory / Lattix); Zimmermann & Nagappan (ICSE 2008).
- **Definition:** Share of the system (in %) that is directly or transitively affected when a single component changes, computed from the transitive closure (visibility matrix) of the component dependency graph.
- **Commentary:** The strongest single executive KPI for `Global KPIs` ([ADR 0012](decisions/0012-ui-overview-and-navigation.md)). Operates purely at the architecture level with zero code-level noise, directly quantifies blast radius (*"every change ripples"*), requires no DSM UI tab, works identically across all four languages, and supports before/after drift comparisons.

### 2. Newman Modularity ($Q$)
- **Level:** System (Global KPI)
- **Dimension:** Structural Coupling & Boundaries
- **Empirical Basis:** Newman & Girvan (community detection / DSM clustering).
- **Definition:** A single scalar $Q \in [-0.5, 1.0]$ comparing the density of intra-component dependencies against inter-component dependencies relative to a random null model on the component/module graph.
- **Commentary:** Objectively measures how well declared system boundaries match actual dependency structure. Pairs naturally with deterministic component discovery and `misplaced_class` facts ([ADR 0011](decisions/0011-component-identification.md)), giving a single system-wide health indicator for modularization quality over time.

### 3. Instability ($I$) & Stable Dependencies Principle (SDP) Violations
- **Level:** Component & Component Edge
- **Dimension:** Structural Coupling & Boundaries
- **Empirical Basis:** Robert C. Martin (NDepend / architectural dependency quality); Zimmermann & Nagappan (ICSE 2008).
- **Definition:** For each component,
  $$I = \frac{C_e}{C_a + C_e} \in [0, 1]$$
  where $C_a$ is the number of incoming component dependencies and $C_e$ is the number of outgoing component dependencies ($I = 0$: maximally stable core; $I = 1$: maximally unstable leaf). An **SDP violation** occurs on any dependency edge where a more stable component depends on a less stable one ($I_{\text{src}} < I_{\text{tgt}}$), attached directly as `sdp_violation` in `DEPENDS_ON` edge `flags` ([ADR 0014](decisions/0014-graph-visualization-and-schema-scope.md)).
- **Commentary:** Unlike Martin's Abstractness ($A$) and Distance ($D$), Instability $I$ and SDP violations depend only on the component graph — not on language-specific OOP keywords (`interface`, `abstract`). This makes them **fully language-agnostic** and crucial for Nextcloud (PHP) and OpenStreetMap (Ruby), which do not have explicit ArchUnit rules like Artemis.

---

## Borderline / Conditional Metrics

### 4. Cross-Component Co-Change (Hidden / Logical Coupling) — *Deferred per ADR 0014*
- **Level:** Component Pair *(never rendered as file-level graph edges)*
- **Dimension:** Structural Coupling & Boundaries
- **Empirical Basis:** Tornhill (2015); Hassan (ICSE 2009).
- **Definition:** Component pairs that repeatedly change together in the same non-mega, whitespace-cleaned commits despite having **no static `IMPORTS` edge** between them (`shared_commits`, directional `coupling`, `jaccard`).
- **Status & Reasoning:** [ADR 0014](decisions/0014-graph-visualization-and-schema-scope.md) cuts `CO_CHANGES` edges from the MVP graph/schema to avoid noise and graph bloat. If re-enabled later (e.g. alongside clustering validation in [ADR 0011](decisions/0011-component-identification.md)), it should only surface hidden cross-component coupling with strict filters: exclude test files ([ADR 0010](decisions/0010-top-down-components.md)), ignore commits touching `> 30` files, filter mass renames (`-M`), and require minimum shared commits + coupling ratio (e.g. `> 50%`).

### 5. Component Ownership / Bus Factor (`distinct_authors`, `top_author_share`) — *Optional Context Fact*
- **Level:** Component only *(never file-level)*
- **Dimension:** Change Risk
- **Definition:** Number of distinct commit authors modifying a component within the analysis window, plus the share of commits authored by the top contributor (`top_author_share`).
- **Why it is borderline:**
  - **At the file level, it fails our principle:** Too close to code and too noisy — many healthy files are legitimately maintained by a single developer.
  - **Aggregated at the component level, it adds real value:** Knowing that *"85% of all changes to component X come from one developer"* is an actionable engineering-management and change-risk signal, practically free to compute deterministically from `git log`.
  - **Recommendation:** Include only as an optional **component-level context fact** (e.g. in `ModuleDetail`), never as a file-level metric or finding driver.

---

## Mandatory False-Positive Filters

- **Dependency Graph (all 4 languages — Java, TS/JS/Vue, PHP, Ruby):** Mark/exclude pure data and type definitions (DTOs, records, JPA entities, interfaces, enums), TypeScript barrel files (`index.ts`), and shared utilities/loggers so they do not inflate centrality or falsely tie unrelated components together ([ADR 0013](decisions/0013-runtime-role-evidence.md)).
- **Git Churn:** Keep whitespace-insensitive (`-w`), rename-tracked (`-M`), and mega-commit-filtered `git log --numstat`; add `--no-merges` and consider an activity floor (e.g. `≥ 3` commits) plus recency weighting (Tornhill 2015/2018; Rahman & Devanbu, ICSE 2013).

---

## Excluded Code-Level Metrics

Metrics tightly coupled to raw code syntax, individual commits, or fused scores are intentionally excluded:
- **Composite Hotspot Score (`Churn × Complexity`):** Violates [ADR 0009](decisions/0009-facts-findings-ranking.md); `churn` and complexity remain separate facts.
- **Code Clones / CPD (Rabin-Karp) & AST Block Duplicates:** High false-positive rates on boilerplate, DTOs, and framework conventions.
- **Martin's Abstractness ($A$) & Distance ($D = |A + I - 1|$):** Relies on explicit `interface`/`abstract` syntax and breaks on dynamic stacks like Ruby (OpenStreetMap).
- **Short-Term Rework Churn (14–30 days; Nagappan & Ball 2005 / GitClear 2025):** Too close to individual commits for the core architecture report; parked exclusively as an optional indicator if the pre/post-March-2025 AI-drift bonus ([ADR 0008](decisions/0008-challenge-scope.md)) is built.

Existing code-level facts (`CCN`, `LCOM4`, or normalized decision density) remain strictly **drill-down evidence** beneath verified component-level problems ([ADR 0010](decisions/0010-top-down-components.md)).
