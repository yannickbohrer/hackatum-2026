# Plan: deployable units and runtime roles

Status: draft · 2026-11-28 · ADRs [0010](../decisions/0010-top-down-components.md), [0011](../decisions/0011-component-identification.md), [0013](../decisions/0013-runtime-role-evidence.md)

Goal of this phase: two inspectable views for Artemis, **artifacts** and **runtime roles**, as plain CLI output. The team looks at them before deciding how to continue. Components *inside* roles (folders + clustering, measured against the reference architecture) come in the next phase.

## Signal C: message-only boundaries (proposed concretization, pending team review)

The team's version: *if two candidates can only communicate via messages (HTTP, RPC, gRPC, JSON-RPC …), they count as two separate system components. If they share a process and can call each other directly, they belong to the same component.*

Challenge:

| # | Problem | Example | Proposed fix |
|---|---|---|---|
| 1 | "Direct call ⇒ same component" merges a whole monolith into **one** component | Artemis core: exam, quiz and programming all call each other in one JVM. A web shop's PaymentService and UserService also share a process | Direct calls only mean **same runtime role**. Components inside a role come from the next phase (folders, clustering) |
| 2 | Message-only boundaries also exist **inside** one process | In-process event buses (Spring application events, a local queue) | Signal C proposes a candidate; A/B and the framework readers confirm or contradict it |
| 3 | Shared **contract types** look like direct dependencies | `localci` imports `buildagent.dto.*` (79 imports) because both sides exchange those messages | Edges to data-only types (DTOs, records, enums, generated message classes) don't count as direct calls |
| 4 | Remote calls can look like direct calls | Feign/gRPC/OpenAPI-generated clients: code calls an interface whose implementation is in another process. Artemis has a generated OpenAPI client in `webapp/app/openapi` | Calls into generated clients, or into known RPC client libraries, count as messages |
| 5 | Co-location depends on configuration | Artemis `node2.env` runs core and build agent **in one JVM**, but they still talk through the queue | Decide by **how they communicate**, not by whether they happen to share a process in one deployment |
| 6 | Shared code belongs to both sides | 3,447 Artemis classes without `@Profile` load in every role | Roles may overlap. Shared code is shown as such (a shared kernel), not forced into one role |

### Making it clear-cut

Definitions (deterministic, per language):
- **Data-only type:** a type with no behaviour of its own: record, enum, DTO/entity whose methods are only constructors, accessors, `equals`/`hashCode`/`toString`, or a generated message class.
- **Behaviour type:** every other type, i.e. one with methods that do work.
- **Direct call from P to Q:** code in P depends on a behaviour type defined in Q. A method call into Q only works if Q's code is loaded **in the same process**. If Q ran elsewhere, P would need a message.

First rule ("a call into a service joins them into the same role"): union-find over candidates (e.g. modules); every direct call P → Q merges P and Q. Remaining groups = runtime roles.

**Tested on Artemis, it fails:**
- `buildagent` (a separate process in production) calls `localci.service.DistributedDataAccessService`, `core.service.TempFileUtilService`, `localci…ReportParser` and others.
- The first rule would merge it with `localci` and `core` into one role.
- The reason: those classes are **shared code shipped into both processes**. Calling shared code doesn't tie a candidate to another role.

Second attempt, directional:
- A candidate Q is a separate role candidate if **code outside Q never calls Q's behaviour types**, only its data-only types. Q's own outgoing calls show which shared code must ship with it.
- Artemis: other modules import `buildagent` only via `buildagent.dto` (79 imports) ✅. `aiworker` is called via 30 `aiworker.api` imports, mainly from `hyperion` ❌ (although the documentation says it's a separate process).
- Known false positive: a feature module reached only via HTTP from the client (e.g. a pure REST module in the core) also has no inbound direct calls, so it would wrongly look like its own process.

**Conclusion:** a static, clear-cut Signal C is possible, but on its own it is neither sufficient nor complete. Which combination with A and B decides a role is the open question (see ADR 0013).

## Steps

| # | Step | Output | Notes |
|---|---|---|---|
| 0 | Deployment facts reader | `analysis.json › deployables` | **Done** (build files, compose, env files, Spring profiles) |
| 1 | **Artifacts view** ✅ | Each artifact (executable / library) with source roots, product files, LOC, languages, in-repo library links, external dependencies (black boxes) | Assign files to artifacts by build source roots. Artemis: server WAR, web client, `tum-aet-ui` |
| 2 | **Signal A**: deployment descriptors ✅ | Services → artifact (via build/Dockerfile/image), profiles, external services | Compose and Dockerfile now. k8s/Helm, Procfile and systemd when a repo has them |
| 3 | **Signal B**: entry points ✅ (Java, Angular, npm bin, Dockerfile) | Per language: Java `main`, Angular/TS bootstrap (`main.ts` via `angular.json`), `package.json` `bin`/`main`, Dockerfile `CMD`/`ENTRYPOINT`, Python `__main__`. PHP/Ruby with their parsers | Tree-sitter, generic |
| 4 | **Signal C**: message-only boundaries ✅ | Candidate splits between modules within an artifact; client ↔ server is message-only by construction | Rule as above; needs data-only type detection per language |
| 5 | **Roles view** ✅ (shared-code marking not implemented yet; stateless utilities are counted separately in Signal C) | Each candidate role, its supporting signals (A/B/C), its code (with shared code marked) | Merge the signals; disagreements are shown, not resolved |
| 6 | External services and **dev-tool marks** ✅ | `devtools.yaml` long-list; matched services and dependencies are marked `prod_critical` (the product depends on it) or `lingering` | Grafana, Prometheus, Jenkins, Mailpit, Moodle, SonarQube, Keycloak test IdPs … |
| 7 | **Framework verification**, all major frameworks ✅ | ✓/✗ per role claim (e.g. build agent: profile-gated, deployed without core) | Spring, Ktor/Micronaut/Quarkus, Django, Rails, Laravel/Symfony/Nextcloud, Express/Nest, .NET, Go |
| 8 | CLI views ✅ | `faultline units artemis --view artifacts\|roles` | Plain text, no UI work |

Every step keeps `analysis.json` byte-identical across runs, gets unit tests, and is checked with two runs.

Results on Artemis, including the validation review and the fixes: [`../research/role-signals-artemis.md`](../research/role-signals-artemis.md).

Implementation notes after the validation review:
- **Signal A** only counts real deployment entries: a compose service whose build produces the artifact, or a launch line (Procfile, k8s, systemd, cron, compose command) referencing a unit's path or package. Spring profile names are no longer read by any generic signal.
- **Data-only types** are judged by method bodies.
  - Data-only: records, enums, JPA entities, classes whose methods are trivial accessors, interfaces with only parameterless accessors, and exceptions with only constructors.
  - Never data-only: DI-annotated classes.
  - **Stateless static utilities** count as shared code. Calls into them never tie candidates together (math-library principle).
- **Dev-tool kinds:** comments and i18n files are ignored, exporter libraries only *expose* to a tool, and matching uses the curated patterns.
- **Evaluation:** the reference is applied only at display time (`faultline units`) and is never stored in `analysis.json`.
- **Provisional mapping parameter:** a framework role counts as dedicated to a module when ≥ 80 % of its code prefixes lie inside the module (`units.DEDICATED_SHARE`). This is not a finding threshold; the team should confirm it.
- **Build readers:** Gradle, Maven, npm, Angular, Composer, Gemfile, go.mod, .csproj, pyproject. Module candidates still exist only for Java and TS (PHP and Ruby parsers pending).

## Open points

1. Signal C uses the directional rule. Shared code never ties candidates together (ADR 0013). How A, B and C combine is decided empirically: compute all three, compare the variants *any one* / *two of three* / *all three* on the results, then choose.
2. ~~Dev tools the product never talks to~~ → decided: included, marked as *lingering*; tools the product depends on are marked *prod-critical* (ADR 0013). This needs a deterministic "product depends on it" rule (client library, driver or host name in product config).
3. ~~Order of framework readers~~ → decided: all major frameworks directly.
4. The team reviews the whole sketch before implementation continues.
