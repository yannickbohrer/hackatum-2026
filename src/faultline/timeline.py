"""Timeline: analyse a repo at many points in its history and summarise the series (facts only).

For each point of a schedule (repos.timeline_points) the normal pipeline runs: analyze → analysis.json,
report → report.json, in out/<repo>/<sha>/. A small `point.json` next to them keeps what the series needs, so a
point is analysed once (analysis is deterministic for a SHA) and `timeline.json` is rebuilt from the point files.

timeline.json holds facts only: no scores, no ranks, and nothing from the mock `findings`/`ranking` of
report.json (ADR 0009). The LLM is not involved. Modules are the declared modules of the map (ADR 0018); a
module that does not exist in an older tree is `null` in its series, never a violation.
"""

from __future__ import annotations

import hashlib
import json
import math
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from . import analyze, jsonio, repos
from . import report as report_mod

SCHEMA = "faultline.timeline/1"
OUT = repos.PROJECT_ROOT / "out"

# headline numbers per point: (key, label, where it comes from)
METRICS = [
    ("largest_scc", "Largest cycle (modules)"),
    ("module_edges", "Module edges"),
    ("back_edges", "Back edges"),
    ("sdp_violations", "SDP violations"),
    ("modularity_q", "Modularity Q"),
    ("propagation_cost", "Propagation cost"),
    ("modules", "Modules"),
    ("loc", "Lines of code"),
    ("churn_commits", "Commits in window"),
    ("lens_findings", "Lens findings"),
]
MODULE_SERIES = ("loc", "fan_in", "fan_out", "instability", "exposure", "churn")
MAX_LISTED = 25


def out_dir(name: str) -> Path:
    return OUT / name


def _round(x: float) -> float:
    return round(x, 4)


def module_churn(analysis: dict) -> dict[str, float]:
    """Weighted churn per module id, summed over entities (entity fact `churn` is log1p of the weighted value)."""
    out: dict[str, float] = {}
    for e in analysis["entities"].values():
        ch = e.get("facts", {}).get("churn")
        if not ch or not e.get("module"):
            continue
        mid = f"m:{e['module']}" + (" (web)" if e.get("lang") == "ts" else "")
        out[mid] = out.get(mid, 0.0) + math.expm1(ch)
    return {k: _round(v) for k, v in sorted(out.items())}


def point_row(rep: dict, analysis: dict) -> dict:
    """Everything the series keeps from one snapshot. Reads facts from report.json (what the page shows) and
    churn / parse coverage from analysis.json; never `findings` or `ranking`."""
    c = rep["counts"]
    churn = module_churn(analysis)
    lens = [{"id": f["id"], "kind": f["kind"], "name": f["name"], "modules": f.get("modules", [])}
            for f in rep.get("lens_findings", [])]
    metrics = {k: c.get(k) for k in ("largest_scc", "module_edges", "back_edges",
                                     "sdp_violations", "modularity_q", "propagation_cost", "modules")}
    metrics["loc"] = rep["receipt"]["loc"]
    metrics["churn_commits"] = analysis["churn"].get("commits", 0)
    metrics["lens_findings"] = len(lens)
    units = rep.get("units", {})
    return {
        "analysis_schema": analysis["schema"],
        "report_schema": rep["schema"],
        "window": rep["window"],
        "parse": analysis["parse_coverage"],
        "languages": c.get("languages", {}),
        "metrics": metrics,
        "lens_kinds": {k: sum(1 for f in lens if f["kind"] == k) for k in sorted({f["kind"] for f in lens})},
        "artifacts": len(units.get("artifacts", [])),
        "runtime_roles": len(units.get("deployment_roles", [])),
        "modules": {m["id"]: {"name": m["name"], "loc": m["loc"], "fan_in": m["fan_in_modules"],
                              "fan_out": m["fan_out_modules"], "instability": m.get("instability", 0.0),
                              "exposure": m.get("exposure", 0.0),
                              "churn": churn.get(m["id"], 0.0), "in_scc": bool(m["in_largest_scc"])}
                    for m in sorted(rep["modules"], key=lambda m: m["id"])},
        "edges": sorted([e[0], e[1]] for e in rep["module_edges"]),
        "sccs": sorted(sorted(s) for s in rep.get("sccs", [])),
        "lens": sorted(lens, key=lambda f: f["id"]),
    }


def config_digest(cfg: dict) -> str:
    """Fingerprint of everything in a repo config that changes the analysis (not url / schedule)."""
    keep = {k: v for k, v in cfg.items() if k not in ("name", "url", "github", "branch", "snapshots", "timeline",
                                                       "evaluation", "custom", "shallow_since")}
    return hashlib.sha256(jsonio.dumps(keep).encode()).hexdigest()[:16]


def analyze_point(name: str, label: str, sha: str, committed_at: str, force: bool = False) -> dict:
    """Analyse one point (skipped when its point.json is current). Returns the point row."""
    d = out_dir(name) / sha
    pj = d / "point.json"
    cfg, weights = repos.load_config(name), repos.load_weights()
    digest = config_digest(cfg)
    if not force and pj.exists():
        row = json.loads(pj.read_text())
        if (row.get("analysis_schema") == analyze.SCHEMA and row.get("report_schema") == report_mod.SCHEMA
                and row.get("config", digest) == digest):   # rows from before the digest count as current
            return row
    with repos.checkout(name, sha) as wt:
        t0 = time.perf_counter()
        result = analyze.analyze_snapshot(cfg, weights, wt, repos.bare_path(name), sha, committed_at)
        runtime = time.perf_counter() - t0
        jsonio.write(d / "analysis.json", result)
        (d / "run.json").write_text(json.dumps({"static_runtime_s": round(runtime, 2), "snapshot": label}, indent=1) + "\n")
        rpath = report_mod.write_report(d, wt, weights)
    row = {**point_row(json.loads(rpath.read_text()), result), "config": digest}
    jsonio.write(pj, row)
    if sha not in repos.pinned_shas(name):
        (d / "analysis.json").unlink(missing_ok=True)   # disk: 16 MB each; point.json + report.json are enough
    return row


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a | b else 1.0


def changes(prev: dict, cur: dict) -> dict:
    """Facts that differ between two consecutive points (the base for the drift checks of ADR 0017)."""
    pe = {tuple(e) for e in prev["edges"]}
    ce = {tuple(e) for e in cur["edges"]}
    ps, cs = [set(s) for s in prev["sccs"]], [set(s) for s in cur["sccs"]]
    new_cycles = [sorted(s) for s in cs if not any(_jaccard(s, o) >= 0.5 for o in ps)]
    gone_cycles = [sorted(s) for s in ps if not any(_jaccard(s, o) >= 0.5 for o in cs)]
    pl, cl = {f["id"]: f for f in prev["lens"]}, {f["id"]: f for f in cur["lens"]}
    pm, cm = set(prev["modules"]), set(cur["modules"])
    grown = sorted(({"module": m, "churn_from": prev["modules"][m]["churn"], "churn_to": cur["modules"][m]["churn"]}
                    for m in pm & cm if cur["modules"][m]["churn"] > prev["modules"][m]["churn"] * 1.5
                    and cur["modules"][m]["churn"] - prev["modules"][m]["churn"] >= 5),
                   key=lambda x: (-(x["churn_to"] - x["churn_from"]), x["module"]))
    return {
        "cycles_added": new_cycles[:MAX_LISTED], "cycles_removed": gone_cycles[:MAX_LISTED],
        "edges_added": len(ce - pe), "edges_removed": len(pe - ce),
        "edges_added_sample": [list(e) for e in sorted(ce - pe)[:MAX_LISTED]],
        "edges_removed_sample": [list(e) for e in sorted(pe - ce)[:MAX_LISTED]],
        "modules_added": sorted(cm - pm)[:MAX_LISTED], "modules_removed": sorted(pm - cm)[:MAX_LISTED],
        "lens_added": [{"id": i, "kind": cl[i]["kind"], "name": cl[i]["name"]} for i in sorted(set(cl) - set(pl))][:MAX_LISTED],
        "lens_removed": [{"id": i, "kind": pl[i]["kind"], "name": pl[i]["name"]} for i in sorted(set(pl) - set(cl))][:MAX_LISTED],
        "churn_growth": grown[:MAX_LISTED],
    }


def build(name: str, sched: dict, points: list[dict], rows: list[dict]) -> dict:
    """timeline.json from the per-point rows (aligned with `points`, oldest first)."""
    mods: dict[str, dict] = {}
    for i, row in enumerate(rows):
        for mid, m in row["modules"].items():
            mods.setdefault(mid, {"name": m["name"], **{k: [None] * len(rows) for k in MODULE_SERIES}})
            for k in MODULE_SERIES:
                mods[mid][k][i] = m[k]
    out_points = []
    for p, row in zip(points, rows):
        out_points.append({
            "label": p["label"], "sha": p["sha"], "committed_at": p["committed_at"],
            "partial_window": p["partial_window"], "window": row["window"], "parse": row["parse"],
            "languages": row["languages"], "metrics": row["metrics"], "lens_kinds": row["lens_kinds"],
            "artifacts": row["artifacts"], "runtime_roles": row["runtime_roles"],
        })
    return {
        "schema": SCHEMA,
        "repo": name,
        "schedule": sched,
        "metrics": [{"key": k, "label": lbl} for k, lbl in METRICS],
        "points": out_points,
        "modules": {k: mods[k] for k in sorted(mods)},
        "changes": [{"from": points[i]["sha"], "to": points[i + 1]["sha"], **changes(rows[i], rows[i + 1])}
                    for i in range(len(rows) - 1)],
    }


def run(name: str, sched: dict | None = None, jobs: int = 1, force: bool = False, progress=None) -> dict:
    """Resolve the schedule, analyse every point that is not done, write out/<repo>/timeline.json."""
    sched = sched or repos.get_schedule(name)
    say = progress or (lambda **kw: None)
    say(state="resolving", done=0, total=0, current=None)
    points = repos.timeline_points(name, sched)
    if not points:
        raise ValueError("no commits in that range; widen it or check the branch")
    total = len(points)
    rows: dict[str, dict] = {}
    say(state="running", done=0, total=total, current=None)

    def finished(p, row):
        rows[p["sha"]] = row
        say(state="running", done=len(rows), total=total, current=p["label"])

    if jobs > 1:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            futs = [(p, pool.submit(analyze_point, name, p["label"], p["sha"], p["committed_at"], force)) for p in points]
            for p, f in futs:
                finished(p, f.result())
    else:
        for p in points:
            say(state="running", done=len(rows), total=total, current=p["label"])
            finished(p, analyze_point(name, p["label"], p["sha"], p["committed_at"], force))
    tl = build(name, sched, points, [rows[p["sha"]] for p in points])
    jsonio.write(out_dir(name) / "timeline.json", tl)
    say(state="done", done=total, total=total, current=None)
    return tl
