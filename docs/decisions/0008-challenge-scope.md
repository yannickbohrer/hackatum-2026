# 0008 · Challenge scope: repos, report, bonus, LLM backend, priorities

**Status:** Accepted · 2026-11-28 · Supersedes the plan's repo choice (spring-framework, vscode) and its separate `quality-report.html`

## Context

The challenge (`challenge.pdf`, summarised in [`../challenge.md`](../challenge.md)) asks for 3 repos: ls1intum/Artemis plus 2 of the team's choice, each 2+ years old with 300k+ LOC. Each repo needs an interactive visualisation and a quality report. The PoC covers Artemis only. Several scope questions were open after the PoC, and the team answered them.

## Decision

- **Repos 2 and 3:** [`nextcloud/server`](https://github.com/nextcloud/server) and [`openstreetmap/openstreetmap-website`](https://github.com/openstreetmap/openstreetmap-website). This replaces spring-framework and vscode from the plan.
  - nextcloud/server is mostly PHP with a Vue/JS/TS frontend. openstreetmap-website is Ruby on Rails with JS. Both need new language support; today only Java and TypeScript are parsed.
  - Like every analysed repo, they are cloned only into `~/.cache/faultline` and never into this project. They are not cloned yet. Wait for the team's go-ahead before cloning.
- **Quality report:** a page inside the web app is enough. There is no separate `quality-report.html`.
- **Bonus** (before/after March 2025): only if time is left after the main deliverables.
- **LLM backend:** Gemini for now (`$GEMINI_API_KEY` or `~/.config/faultline/gemini_key`).
- **Priorities:** finish all functionality (pipeline, parsers, facts, judgments, report data) first. UI work comes second. Touch `web/` only when new data has to reach the page.
- **Open questions go to the team.** Interpretations of the challenge are not assumed. Examples: what a "module" and a boundary rule are in Nextcloud or OSM, and whether each repo really meets 300k+ LOC.

## Consequences

- The analyzer has to stop assuming Artemis's layout (`java`/`ts` roots, `allowed_subpackages` rule, ArchUnit marker) and support a PHP and a Ruby parser.
- Module and boundary definitions for the two new repos are still undecided and need the team's input.
- The plan (`plan/faultline-plan.html`) still names the old repos. This ADR takes precedence.
