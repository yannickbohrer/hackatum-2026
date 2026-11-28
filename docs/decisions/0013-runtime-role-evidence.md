# 0013 · Runtime roles from generic signals; framework readers only verify; dev tools are marked in two kinds

**Status:** Accepted · 2026-11-28 · Refines [0011](0011-component-identification.md)

## Context

[0011](0011-component-identification.md) shows two levels: artifacts and runtime roles. What counts as evidence for a runtime role is the pivotal question. Documentation is excluded. Framework-specific readers (Spring profiles, Django settings, Rails Procfile …) would need about 1.5–2.5k lines for ~10 frameworks. Worse, their meaning differs per framework: the same mechanism is sometimes a process split and sometimes a feature switch.

## Decision

**Generic signals** are the candidate evidence for runtime roles. The team agrees with the general idea of all three. **Which signal, or which combination of signals, must hold for a role is NOT decided yet**; the team will go over it again.
- **A. Deployment descriptors** in standard formats: Dockerfile, compose, k8s/Helm, Procfile, systemd. A service or process entry is a role.
- **B. Entry points**: `main()`, `if __name__ == "__main__"`, `bin`/`main` in `package.json`, Dockerfile `CMD`/`ENTRYPOINT`. Each is a candidate process.
- **C. Message-only boundaries**: if two candidates can only communicate via messages (HTTP, RPC, gRPC, JSON-RPC, queues …), they are separate runtime roles. Direct calls do **not** make them one component: components are one level lower (accepted challenge). The exact, deterministic rule is still being worked out in the [plan](../plan/component-identification-plan.md).

Each role lists the signals that support it.

**Shared code never ties candidates together.** If two systems use the same shared code (e.g. a math library with a transformation), that doesn't make them one unit. Calls into shared code are ignored when deciding whether two candidates belong to the same runtime role.

**How the signals combine is decided empirically.** All three signals are computed. Three variants are compared on the results before one is chosen:
1. a candidate passing **any one** of A, B, C is a system component (risk: overlap, double counting);
2. passing **two of three**;
3. passing **all three** (risk: real roles missed).

**Only production deployment files count as evidence** (2026-11-28). Staging and prod are entirely separate instances. Deployment files for dev, local, test, e2e, CI, staging, migration-check, example or desktop setups never count for Signal A or for "deployed alone". This covers the env files only those setups reference, and is judged by file and directory names (`deploy.NON_PRODUCTION_TOKENS`).

Kubernetes/Helm manifests are production deployment descriptors: workloads are read with Helm named templates (`include`) expanded, nothing is rendered or executed. A workload whose container launches an artifact counts as Signal A for it. The distinct workloads running one artifact are listed as **runtime roles from deployment**, with the configuration keys that tell them apart; this is generic and needs no framework knowledge.

**Artemis first.** Nextcloud and OSM are only taken on once everything works according to plan on Artemis.

**Framework readers are for verification only.** They sanity-check and verify claims from A–C. **All major frameworks are covered directly** (Spring; Ktor/Micronaut/Quarkus; Django; Rails; Laravel/Symfony/Nextcloud; Node: Express/Nest; .NET; Go), not just those of our three repos: the repos only serve development. Framework readers are never the only evidence for a role.

**Dev tools:**
- Tools that sound like dev tooling but carry product functionality are part of the product. Examples: Jenkins grades student submissions in Artemis; Moodle is the LTI integration partner.
- Dev tools are **marked in two kinds**, and the **UI must show both marks distinctly**:
  - **prod-critical dev tool**: the product depends on it, so it can break production (e.g. Jenkins in Artemis);
  - **lingering dev tool**: present in the repo, but the product doesn't depend on it, so it can't break production (e.g. Grafana, Prometheus).
- Implementation: a curated long-list of well-known dev tools (CI, monitoring, mail catchers, registries, test IdPs …) is matched against services and dependencies.

## Consequences

- `faultline` gets a curated dev-tool list (data file) and an entry-point extractor per language.
- Role views show the evidence per role (A/B/C, plus framework verification ✓/✗), so disagreements are visible.
- The UI overhaul has to render the dev-tool mark.
