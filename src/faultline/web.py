"""Stage 3: static page that reads only report.json, plus an optional local API when served via --serve.

The page is the Vite + React app in web/ (Magic UI + Aceternity components). Its built output,
web/dist, is committed, so serving a report needs no Node. When started with `faultline web <repo> --serve`,
a small stdlib handler also exposes:
  GET  /api/runs                  list available out/<repo>/<sha>/report.json runs
  GET  /api/runs/<repo>/<sha>     fetch a specific run's report.json
  POST /api/analyze               run deterministic analyze + ADR 0017 explain for a configured repo
"""

from __future__ import annotations

import functools
import http.server
import json
import os
import re
import shutil
import time
import urllib.parse
from pathlib import Path

from . import explain, jsonio, report as report_mod, repos
from .analyze import analyze_snapshot

DIST = repos.PROJECT_ROOT / "web" / "dist"
OUT = repos.PROJECT_ROOT / "out"
SAFE_SEG = re.compile(r"^[A-Za-z0-9._-]+$")


def _list_runs() -> list[dict]:
    runs = []
    if not OUT.exists():
        return runs
    for rpath in sorted(OUT.glob("*/*/report.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            data = json.loads(rpath.read_text())
            repo = data["repo"]["name"]
            sha = data["repo"]["sha"]
            runs.append({
                "id": f"{repo}@{sha[:10]}",
                "repo": repo,
                "sha": sha,
                "committed_at": data["repo"].get("committed_at", ""),
                "window": data.get("window"),
                "url": f"/api/runs/{rpath.parent.parent.name}/{rpath.parent.name}",
            })
        except Exception:
            continue
    return runs


def _run_analysis(payload: dict, site_dir: Path) -> tuple[dict, str | None]:
    repo_name = str(payload.get("repo") or "").strip()
    if not repo_name or not SAFE_SEG.match(repo_name):
        raise ValueError("Invalid repository name")
    cfg = repos.load_config(repo_name)
    weights = repos.load_weights()
    snap = repos.snapshot(repo_name, "S1")

    t0 = time.perf_counter()
    result = analyze_snapshot(cfg, weights, snap["worktree"], snap["git_dir"], snap["sha"], snap["committed_at"])
    runtime = time.perf_counter() - t0
    out_dir = OUT / repo_name / snap["sha"]
    jsonio.write(out_dir / "analysis.json", result)
    (out_dir / "run.json").write_text(json.dumps({"static_runtime_s": round(runtime, 2), "snapshot": "S1"}, indent=1) + "\n")

    note: str | None = None
    try:
        rpath = explain.write_explained_report(out_dir, snap["worktree"], top_n=8, weights=weights)
    except Exception as exc:
        # Keep the UI usable even if the external LLM API returns 503/rate-limit
        prev = os.environ.get("FAULTLINE_LLM")
        os.environ["FAULTLINE_LLM"] = "stub"
        try:
            rpath = explain.write_explained_report(out_dir, snap["worktree"], top_n=8, weights=weights)
        finally:
            if prev is None:
                os.environ.pop("FAULTLINE_LLM", None)
            else:
                os.environ["FAULTLINE_LLM"] = prev
        note = f"Live LLM unavailable ({exc}); used deterministic stub rubric."

    shutil.copyfile(rpath, site_dir / "report.json")
    rep = json.loads(rpath.read_text())
    return {"ok": True, "id": f"{repo_name}@{snap['sha'][:10]}", "report": rep, "note": note}, note


def _make_handler(site_dir: Path):
    class FaultlineHandler(http.server.SimpleHTTPRequestHandler):
        def _send_json(self, code: int, obj: object) -> None:
            body = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/api/runs":
                self._send_json(200, _list_runs())
                return
            if parsed.path.startswith("/api/runs/"):
                parts = parsed.path.removeprefix("/api/runs/").strip("/").split("/")
                if len(parts) == 2 and all(SAFE_SEG.match(p) for p in parts):
                    target = OUT / parts[0] / parts[1] / "report.json"
                    if target.is_file():
                        body = target.read_bytes()
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json; charset=utf-8")
                        self.send_header("Content-Length", str(len(body)))
                        self.send_header("Cache-Control", "no-store")
                        self.end_headers()
                        self.wfile.write(body)
                        return
                self._send_json(404, {"error": "Run not found"})
                return
            super().do_GET()

        def do_POST(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path != "/api/analyze":
                self._send_json(404, {"error": "Not found"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length > 0 else b"{}"
                payload = json.loads(raw.decode("utf-8"))
                resp, _ = _run_analysis(payload, site_dir)
                self._send_json(200, resp)
            except KeyError as exc:
                self._send_json(400, {"error": f"Unknown repository: {exc}"})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})

    return functools.partial(FaultlineHandler, directory=str(site_dir))


def build_site(out_dir: Path, serve: bool = False, port: int = 8724) -> Path:
    report = out_dir / "report.json"
    if not report.exists():
        raise SystemExit(f"{report} missing; run `faultline report` or `faultline explain` first")
    if not (DIST / "index.html").exists():
        raise SystemExit(f"{DIST} missing; build it with `cd web && npm install && npm run build`")
    site = out_dir / "site"
    if site.exists():
        shutil.rmtree(site)
    shutil.copytree(DIST, site)
    shutil.copyfile(report, site / "report.json")
    print(f"site: {site / 'index.html'}")
    if serve:
        handler = _make_handler(site)
        with http.server.ThreadingHTTPServer(("127.0.0.1", port), handler) as httpd:
            print(f"serving http://127.0.0.1:{port}/  (Ctrl-C to stop)")
            httpd.serve_forever()
    return site
