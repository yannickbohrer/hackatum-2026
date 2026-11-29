"""CLI: faultline fetch | analyze | explain | web."""

from __future__ import annotations

import argparse
import json
import time

from . import jsonio, repos, runlog

OUT = repos.PROJECT_ROOT / "out"


def out_dir(name: str, sha: str):
    return OUT / name / sha


def cmd_fetch(a):
    print(json.dumps(repos.fetch(a.repo, update=a.update), indent=2))


def cmd_analyze(a):
    from .analyze import analyze_snapshot

    cfg, weights = repos.load_config(a.repo), repos.load_weights()
    name = cfg["name"]
    snap = repos.snapshot(a.repo, a.snapshot)
    t0 = time.perf_counter()
    result = analyze_snapshot(cfg, weights, snap["worktree"], snap["git_dir"], snap["sha"], snap["committed_at"])
    runtime = time.perf_counter() - t0
    d = out_dir(name, snap["sha"])
    digest = jsonio.write(d / "analysis.json", result)
    # run metadata (timings, hash history) lives outside analysis.json so the analysis stays byte-identical
    runlog.record_analysis(d, digest, runtime, a.snapshot)
    c = result["counts"]
    print(f"{name}@{snap['sha'][:10]} ({a.snapshot}) analysed in {runtime:.1f}s")
    langs = ", ".join(f"{lg} {v['entities']}" for lg, v in c.get("languages", {}).items())
    print(f"  {langs}, class edges {c['class_edges']}, modules {c['modules']}, "
          f"largest SCC {c['largest_scc']}, cross-module imports {c['cross_module_imports']}, "
          f"ts files {c['ts_files']}, entities with facts {c['entities']}")
    print(f"  {d / 'analysis.json'}")
    print(f"  sha256 {digest}")


def cmd_explain(a):
    from .explain import default_top_n, write_explained_report

    name = repos.resolve_name(a.repo)
    snap = repos.snapshot(a.repo, a.snapshot)
    path = write_explained_report(out_dir(name, snap["sha"]), snap["worktree"], top_n=default_top_n() if a.top is None else a.top,
                                  weights=repos.load_weights())
    rep = json.loads(path.read_text())
    rc = rep["receipt"]
    ff = rep.get("fix_first") or []
    active = sum(1 for x in ff if not x.get("justified_hub"))
    hubs = sum(1 for x in ff if x.get("justified_hub"))
    print(f"explain {name}@{snap['sha'][:10]}: {active} fix-first, {hubs} justified hubs dismissed "
          f"({rc['llm_backend']}/{rc['model']}, {rc['llm_calls']} calls, {rc['cache_hits']} cache hits, "
          f"{rc['citations_verified']} citations verified, {rc.get('downgraded_to_abstain', 0)} downgraded)")
    print(f"  {path}")


def cmd_report(a):
    from .report import write_report

    name = repos.resolve_name(a.repo)
    snap = repos.snapshot(a.repo, a.snapshot)
    path = write_report(out_dir(name, snap["sha"]), snap["worktree"], repos.load_weights())
    rep = json.loads(path.read_text())
    print(f"report {name}@{snap['sha'][:10]}: {len(rep['findings'])} findings, "
          f"{len(rep['modules'])} modules")
    print(f"  {path}")


def cmd_web(a):
    from .web import build_site

    if not a.repo:
        build_site(None, serve=a.serve, port=a.port, host=a.host)
        return
    name = repos.resolve_name(a.repo)
    snap = repos.snapshot(a.repo, a.snapshot)
    build_site(out_dir(name, snap["sha"]), serve=a.serve, port=a.port, host=a.host)


def cmd_timeline(a):
    from . import timeline

    raw = dict(repos.get_schedule(a.repo))
    if a.last:   # e.g. 3m, 12w, 90d
        unit = {"d": "day", "w": "week", "m": "month"}.get(a.last[-1:])
        if not unit or not a.last[:-1].isdigit():
            raise SystemExit("--last needs a number and d, w or m, e.g. 3m")
        raw.update(last={"n": int(a.last[:-1]), "unit": unit}, **{"from": None, "to": None})
    if a.since or a.until:
        raw.update(last=None, **{"from": a.since or raw.get("from"), "to": a.until})
    if a.every:
        raw["every"] = a.every
    sched = repos.normalize_schedule(raw)
    if a.save:
        repos.save_schedule(a.repo, sched)
    t0 = time.perf_counter()

    def progress(state, done, total, current):
        if state == "running" and current:
            print(f"  [{done}/{total}] {current}")

    tl = timeline.run(a.repo, sched, jobs=a.jobs, force=a.force, progress=progress)
    pts = tl["points"]
    print(f"timeline {a.repo}: {len(pts)} points {pts[0]['label']} → {pts[-1]['label']} ({sched['every']}) "
          f"in {time.perf_counter() - t0:.0f}s")
    print(f"  {timeline.out_dir(a.repo) / 'timeline.json'}")
    print(f"  sha256 {jsonio.sha256_file(timeline.out_dir(a.repo) / 'timeline.json')}")


def cmd_units(a):
    from .units_view import render

    name = repos.resolve_name(a.repo)
    snap = repos.snapshot(a.repo, a.snapshot)
    path = out_dir(name, snap["sha"]) / "analysis.json"
    if not path.exists():
        raise SystemExit(f"{path} missing; run `faultline analyze {a.repo}` first")
    reference = repos.load_config(a.repo).get("evaluation", {}).get("roles", [])   # display-time only
    print(render(json.loads(path.read_text())["units"], a.view, reference))


def main(argv=None):
    p = argparse.ArgumentParser(prog="faultline")
    sub = p.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch", help="clone into ~/.cache/faultline and pin SHAs in repos.lock.json")
    f.add_argument("repo"); f.add_argument("--update", action="store_true")
    f.set_defaults(fn=cmd_fetch)
    for name, fn, helptext in (("analyze", cmd_analyze, "deterministic facts → analysis.json"),
                               ("explain", cmd_explain, "ADR 0017 grounded LLM judge → report.json"),
                               ("report", cmd_report, "report.json for the web page (no LLM; mock ranking)"),
                               ("web", cmd_web, "static page reading report.json"),
                               ("units", cmd_units, "artifacts / runtime-role candidates / variants (text)")):
        s = sub.add_parser(name, help=helptext)
        s.add_argument("repo", nargs="?" if name == "web" else None); s.add_argument("--snapshot", default="S1")
        if name == "explain":
            s.add_argument("--top", type=int, default=None,
                           help="files to judge via LLM (0 = all ranked files; default $FAULTLINE_EXPLAIN_TOP or 12)")
        if name == "web":
            s.add_argument("--serve", action="store_true"); s.add_argument("--port", type=int, default=8724)
            s.add_argument("--host", default="127.0.0.1",
                           help="address to listen on (0.0.0.0 behind a reverse proxy; the API has no login)")
        if name == "units":
            s.add_argument("--view", choices=["artifacts", "roles", "variants", "all"], default="all")
        s.set_defaults(fn=fn)
    t = sub.add_parser("timeline", help="analyse the repo at many points of its history → out/<repo>/timeline.json")
    t.add_argument("repo")
    t.add_argument("--last", help="the last N days / weeks / months before the newest commit, e.g. 3m, 12w, 90d")
    t.add_argument("--from", dest="since", help="first date, e.g. 2025-03-01 (default: saved schedule)")
    t.add_argument("--to", dest="until", help="last date (default: newest commit)")
    t.add_argument("--every", choices=repos.EVERY)
    t.add_argument("--jobs", type=int, default=1, help="parallel analyses (each needs a worktree on disk)")
    t.add_argument("--force", action="store_true", help="re-analyse points that are already done")
    t.add_argument("--save", action="store_true", help="remember these settings as the repo's schedule")
    t.set_defaults(fn=cmd_timeline)
    a = p.parse_args(argv)
    a.fn(a)
