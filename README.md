# HackaTUM 2026

### Niki, Gerrit & Yannick

## Faultline (PoC)

Challenge: [`challenge.pdf`](challenge.pdf), with requirements and status in [`docs/challenge.md`](docs/challenge.md). Repos: Artemis, nextcloud/server, openstreetmap-website ([ADR 0008](docs/decisions/0008-challenge-scope.md)).

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/pip install --no-deps -e .
.venv/bin/faultline fetch artemis      # bare clone in ~/.cache/faultline, pins SHAs in repos.lock.json
.venv/bin/faultline analyze artemis    # deterministic facts -> out/artemis/<sha>/analysis.json
.venv/bin/faultline report artemis     # report.json for the frontend (no LLM; mock ranking until designed)
.venv/bin/faultline web artemis --serve  # static page (web/dist) + report.json on http://127.0.0.1:8724
.venv/bin/pytest                       # mutation harness + validator tests
```

The page is a Vite + React app in `web/` built with Magic UI and Aceternity UI components.
`web/dist` is committed, so serving needs no Node. Rebuild after UI changes: `cd web && npm install && npm run build`.
