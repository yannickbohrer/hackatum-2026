# HackaTUM 2026

### Niki, Gerrit & Yannick

## Faultline (PoC)

```sh
uv run faultline fetch artemis      # bare clone in ~/.cache/faultline, pins SHAs in repos.lock.json
uv run faultline analyze artemis    # deterministic facts -> out/artemis/<sha>/analysis.json
uv run faultline explain artemis    # LLM judgments (gateway, Gemini or stub) -> report.json
uv run faultline web artemis --serve  # static page (web/dist) + report.json on http://127.0.0.1:8724
uv run pytest                       # mutation harness + validator tests
```

The page is a Vite + React app in `web/` built with Magic UI and Aceternity UI components.
`web/dist` is committed, so serving needs no Node. Rebuild after UI changes: `cd web && npm install && npm run build`.
