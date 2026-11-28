"""Stage 3: a static page that reads only report.json."""

from __future__ import annotations

import functools
import http.server
import shutil
from pathlib import Path

TEMPLATE = Path(__file__).parent / "web" / "index.html"


def build_site(out_dir: Path, serve: bool = False, port: int = 8724) -> Path:
    report = out_dir / "report.json"
    if not report.exists():
        raise SystemExit(f"{report} missing; run `faultline explain` first")
    site = out_dir / "site"
    site.mkdir(exist_ok=True)
    shutil.copyfile(TEMPLATE, site / "index.html")
    shutil.copyfile(report, site / "report.json")
    print(f"site: {site / 'index.html'}")
    if serve:
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(site))
        with http.server.ThreadingHTTPServer(("127.0.0.1", port), handler) as httpd:
            print(f"serving http://127.0.0.1:{port}/  (Ctrl-C to stop)")
            httpd.serve_forever()
    return site
