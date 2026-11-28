# 0018 · Declared structure is the map; clustering is a lens

**Status:** Accepted · 2026-11-28 · Supersedes [0016](0016-clustering-as-data-foundation.md); amends [0011](0011-component-identification.md) (clustering is no longer the source of components)

## Context

A fresh review of the clustered components against the challenge brief (Understandability, Traceability, Actionability, 3 repos) found:

- **Misleading names.** Components are named after their dominant folder, which often holds less than 30% of the members (web `hyperion` 24%, web `atlas` 28%). The server `course` folder (130 classes) has no component of its own and sits inside `communication`.
- **Circular coupling facts.** Louvain groups tightly coupled code, so coupling measured between clusters hides the worst coupling: boundary breaks drop from 5,407 (declared modules) to 4,339 (components). The challenge's example finding ("architecture violation detected") needs a reference structure to measure against.
- **Real runtime boundaries erased.** `buildagent` and `aiworker`, which are separately deployable roles, were merged into `core`.
- **Tiers that don't match.** Web and server were clustered independently, and the same name means different things on each tier.
- **Noise components:** `(root)` with 1 member, `admin` with 5, `notification#2`.
- **One repo only.** Folder seeding plus dominant-folder naming only works where folders are feature modules (Artemis). It doesn't fit Rails, where folders are layers, and Nextcloud declares its apps explicitly anyway.

## Decision

- **Map = declared structure.** The hierarchy is: system → deployable artifacts → runtime roles → **features** (server part + web part) → declared modules → entities.
  - Declared modules come from the repo's own structure: Java root-package segments, Angular feature folders, Nextcloud `apps/<id>` / `core` / `lib/private/<Sub>` / `lib/public`, and Rails resources (model + controllers + views + helpers grouped by name), namespaces and `lib/`.
  - All coupling, cycle and rule facts are measured on declared modules.
- **Clustering = lens.** It is the same deterministic Louvain, seeded with declared modules and following the shared-code rule. Its output is facts, never the map:
  - `fused`: declared modules that behave as one;
  - `split`: a declared module that falls apart;
  - `misplaced`: an entity that belongs elsewhere.

  Each fact carries edge evidence (down to file and line) and a **support** value: the share of K=10 fixed, deterministic node orders in which it holds. Lens facts are named by their member modules, never by a dominant folder.
- **Cross-tier features.** A web module is aligned to a server module by its normalised name, otherwise by the majority of its REST links. Ties are listed, not guessed. Features only aggregate module facts.
- **Runtime roles** come from the existing role candidates (deployment evidence, ADR 0013). They are shown as nodes holding their declared modules.
- **Three repos:** Artemis, Nextcloud (PHP + JS/Vue) and OpenStreetMap (Rails + JS), each with its declared-module rule and its architecture rule:
  - Artemis: allowed api/domain/dto subpackages;
  - Nextcloud: apps must use `OCP`, not `OC\`;
  - OpenStreetMap: Rails layers.

## Consequences

- `report.json` is built on declared modules again (`foundation = "declared_modules"`). The component-graph substitution from ADR 0016 is removed.
- The lens findings ("modules X + Y are coupled as one") are the actionable output of the clustering.
- Open items are tracked here as the phases land.

## Open items

- **P1:** cycles are reported per artifact (`sccs`, `largest_scc_by_artifact`, `modules[].scc`). `counts.largest_scc` is the maximum over all artifacts, so the web UI should show the per-artifact values (P6).
- **P1:** map import edges keep imports from the Java root package, for fan-in/out. The cross-module, exposure and break counts exclude them, as `analyze` does, so the Artemis edge weights add up to 15 more than `cross_module_imports`.
- **P1:** `report.module_edges` mixes `kind: "imports"` and `kind: "rest"`. The web UI must draw them differently (P6).
- **P3:** the in-repo library tum-aet-ui is 44 widget-level modules. It is collapsed at feature level.
- **P2:** a fused fact needs behaviour edges among its members. Modules that only share a cluster through third parties go to `co_clustered_without_edges`, for example Artemis demo + videosource.
- **P2:** support measures sensitivity to node order only. Every run starts from the declared-folder seed, so the runs lean towards the declared modules (`lens.method.support_measures`). Low-support facts, such as 0.0 for account + admin + deimos, are still listed together with their support. Whether they become findings is a ranking question for the team (ADR 0009).
- **P2:** the top misplaced entities are often shared base or hub types, for example `ArtemisJpaRepository` and `global.utils.ts`. They should be excluded or ranked using the shared-code kinds (open).
- **P3:** roles come only from generic signals. Artemis `aiworker` is not a role: it has no production deployment in the repo, and only the Spring reader sees a separate process. Team decision (2026-11-28): no repo-specific special case. Implementation must stay generic for new repos.
- **P3:** feature cycles are computed on the union of the tier import graphs. On Artemis this equals the union of the web cycle and the server cycle, but per-tier feature cycles are still open. The generated OpenAPI client (`src/main/webapp/app/openapi`) is now non-product. Tiny features such as `config` and `demo` remain.
- **Scope (2026-11-28):** Artemis is the development repo. Nextcloud and OpenStreetMap are run only on explicit request.
