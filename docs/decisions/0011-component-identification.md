# 0011 · Identify system components from deployable units plus deterministic signals, no LLM

**Status:** Accepted (direction) · 2026-11-28 · Details will be refined during implementation

## Context

[ADR 0010](0010-top-down-components.md) makes system components the top level of the tool, but there is no generic definition of a component. No existing tool fits our constraints (deterministic; Java, TS, PHP and Ruby; repo-only). See [`../research/component-identification.md`](../research/component-identification.md).

## Decision

- **Top level: deployable units**, read from three sources:
  - build manifests (`build.gradle`, `settings.gradle`, `package.json`, `angular.json`, `composer.json`, `Gemfile` …): what gets built;
  - deployment descriptors (Dockerfiles, compose, k8s, Procfile): what runs as its own process, and which external services it needs, which become black boxes;
  - runtime configuration (e.g. Spring `@Profile`, env files): one artifact deployed in several roles. In Artemis the same WAR runs as core, build agent and AI worker.
- **Components inside each deployable unit** come from combining deterministic signals: folder/package structure as the starting hypothesis, static dependencies, co-change, client ↔ server REST links, framework markers, and vocabulary. Clustering stays inside a deployable unit and uses a fixed seed and sorted input. Where clustering and folders disagree, that becomes a fact (merge, split, misplaced).
- **Two levels, two views** (2026-11-28):
  - **artifacts**: what the build produces (Artemis: server WAR, web client, `tum-aet-ui`);
  - **runtime roles**: what runs as its own process (Artemis: core node, build agent, AI worker, web client).

  One artifact can run in several roles, and shared code belongs to several roles. Both views stay until the team has seen real results and decides how to go on.
- **Evidence for runtime roles is the pivotal open question.** Documentation is **not** used as evidence: proper docs can't be assumed for every project. Framework-specific markers (Spring profiles etc.) are considered but may not scale; a generic approach is preferred.
- **Monitoring and dev tooling are not part of the product** (e.g. Prometheus, Grafana, Mailpit, Moodle test instance, JHipster registry). Rationale: dev tooling must never be able to break the app. Example: an internal visitor dashboard isn't essential to the CHECK24 app, while PaymentService and UserService are.
- **No LLM** in component identification for now. Neither as a judge nor as a validator.
- **Precision is measured** against a reference architecture. For Artemis that is its declared modules plus its architecture tests. Each signal is added one by one and must show what it contributes.

## Consequences

- New stage before the existing class/module model: deployable-unit discovery per repo, with a reader per stack (Spring, Angular, Nextcloud apps, Rails).
- Monoliths give few deployable units: Artemis about 4–6, openstreetmap-website likely 1–2. The component level inside them carries most of the structure.
- The same Java code can run in several runtime roles. The model must allow one code unit to belong to several deployable units.
