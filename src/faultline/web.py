"""Stage 3: a static page that reads only report.json.

The page is the Vite + React app in web/ (Magic UI + Aceternity components). Its built output,
web/dist, is committed, so serving a report needs no Node.
"""

from __future__ import annotations

import functools
import http.server
import shutil
from pathlib import Path

from .repos import PROJECT_ROOT

DIST = PROJECT_ROOT / "web" / "dist"


def build_site(out_dir: Path, serve: bool = False, port: int = 8724) -> Path:
    report = out_dir / "report.json"
    if not report.exists():
        raise SystemExit(f"{report} missing; run `faultline explain` first")
    if not (DIST / "index.html").exists():
        raise SystemExit(f"{DIST} missing; build it with `cd web && npm install && npm run build`")
    site = out_dir / "site"
    if site.exists():
        shutil.rmtree(site)
    shutil.copytree(DIST, site)
    shutil.copyfile(report, site / "report.json")
    print(f"site: {site / 'index.html'}")
    if serve:
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(site))
        with http.server.ThreadingHTTPServer(("127.0.0.1", port), handler) as httpd:
            print(f"serving http://127.0.0.1:{port}/  (Ctrl-C to stop)")
            httpd.serve_forever()
    return site
