# Runtime-role signals on Artemis: results

Date: 2026-11-28 · Artemis `d8fc451` · Plan: [`../plan/component-identification-plan.md`](../plan/component-identification-plan.md) · ADR [0013](../decisions/0013-runtime-role-evidence.md)

Reproduce: `faultline analyze artemis && faultline units artemis` (views: `--view artifacts|roles|variants`).

An independent validation agent reviewed the first version: Signal A at module level was really Spring-profile name matching, data-only detection went by method names, and dev-tool kinds counted comments and i18n texts. Those issues are fixed below. The numbers in this page are from the fixed version.

## Artifacts

| Artifact | Type | Runs in | Files | LOC | In-repo links |
|---|---|---|---|---|---|
| `art:gradle:Artemis` | executable | server | 4,752 | 441,473 | bundles the web client (Gradle node plugin) |
| `art:angular:artemis` | executable | browser | 4,490 | 393,348 | uses `tum-aet-ui` |
| `art:angular:tum-aet-ui` | library | library | 214 | 11,087 | — |

Services in deployment files with dev-tool marks:
- **prod-critical**: Jenkins (code module `jenkins` + `application-jenkins.yml`).
- **lingering**: Grafana, JHipster Registry, Mailpit, Moodle (only i18n texts mention it), Prometheus.

Prometheus: the app only *exposes* metrics to it through `micrometer-registry-prometheus`.

Data-only types: Java 2,107 of 4,303 (judged by method bodies), TS files 691 of 2,666. Stateless Java utilities counted as shared code: see `faultline units --view artifacts`.

## Runtime roles from production deployment

Only production files count (ADR 0013). Dev, migration-check, CI, example, desktop and multi-node test setups are excluded. The production Helm chart (`deployment/helm/artemis`) runs **`Artemis.jar` as three workloads**:

| Workload | File | Distinguished by |
|---|---|---|
| core leader | `templates/artemis/statefulset-leader.yaml` | `SPRING_PROFILES_ACTIVE=prod,core,artemis,localvc,localci…`, Hazelcast, Java options |
| core member | `templates/artemis/statefulset-member.yaml` | same as the leader (leader adds `scheduling` through a Helm argument) |
| **build agent** | `templates/build-agents/statefulset.yaml` | `SPRING_PROFILES_ACTIVE=prod,buildagent,k8s`, build-agent settings |

The production deployment thus shows *that* the server artifact runs in several roles, and which configuration tells them apart, without framework knowledge. Which **code** each role runs can only be read from the framework (Spring profiles): see "Decisions for the team".

## Candidates passing at least one signal

| Candidate | A | B | C | Framework check (verification only) |
|---|---|---|---|---|
| `art:gradle:Artemis` (server) | ✓ compose service builds it | ✓ `main()`, Dockerfile `CMD` | ✓ not used in-process | Spring: core, buildagent, aiworker processes |
| `art:angular:artemis` (web client) | ✓ shipped inside the server image | ✓ Angular application | ✓ not used in-process | — |
| `mod:Artemis:buildagent` | · (the Helm workload runs the whole jar, not the module) | · | ✓ 0 behaviour / 78 data / 1 utility | **process, deployed alone** (Helm build-agent workload) |
| `mod:Artemis:(root)` | · | ✓ `ArtemisApp.main` | · | core process |
| `mod:Artemis:calendar`, `deimos`, `demo` | · | · | ✓ nothing calls their behaviour | demo = switch |
| `mod:Artemis:aiworker` | · | · | · (23 behaviour edges) | **process** |

## Variants

The reference is for evaluation only, from the Artemis admin docs. It is never evidence and never stored in `analysis.json`. It lists four roles: server, web client, build agent, AI worker.

| Variant | Components | Reference found | Not in reference | Nested pairs / files counted twice | Framework check |
|---|---|---|---|---|---|
| **any one** | 7 | 3 of 4 (misses AI worker) | 4: `(root)`, `calendar`, `deimos`, `demo` | 5 / 109 | build agent confirmed; `demo` is only a switch |
| **two of three** | 2: server, web client | 2 of 4 | 0 | 0 / 0 | build agent and AI worker are processes but not selected |
| **all three** | 2: server, web client | 2 of 4 | 0 | 0 / 0 | same |

## Observations

1. **Generic signals A and B can't see roles chosen by configuration.** Artemis runs one WAR in several roles (core, build agent, AI worker), selected by Spring profiles. No product deployment file launches a *module*, and there is only one `main`. Strict variants therefore end at the artifact level.
2. **Signal C is the only generic signal that sees the build agent.** It is reached only through DTOs, accessor-only interfaces and one stateless utility. C still fires for modules nothing calls in-process (`calendar`, `deimos`, `demo`), which are false positives.
3. **The AI worker is invisible to all generic signals.** The reviewer found the cause: its code is split across packages (`aiworker/`, `hyperion/service/worker`), and `aiworker/api` is a core-side facade. Cutting candidates by top-level package doesn't match this process boundary.
4. **Only the framework readers see both config-selected roles.** ADR 0013 forbids them as sole evidence.
5. **"Any one" mixes levels.** Module candidates sit inside artifact candidates, so files are counted twice.

## Decisions for the team

- ~~Deployment evidence~~: decided, only production deployment files count. The production Helm chart has a dedicated build-agent workload.
- **Candidate cut:** keep top-level packages, or also derive candidates from code sets defined by deployment configuration (e.g. classes a profile gates)? The latter needs framework knowledge.
- **Framework role as evidence:** whether a framework-detected process role (deployed alone) may count as evidence after all, or stay verification only.
- ~~Non-JVM validation~~: decided, Artemis only until everything works according to plan.
