"""Stage 3: static page that reads only report.json, plus an optional local API when served via --serve.

The page is the Vite + React app in web/ (Magic UI + Aceternity components). Its built output,
web/dist, is committed, so serving a report needs no Node. When started with `faultline web <repo> --serve`,
a small stdlib handler also exposes:
  GET  /api/runs                  list available out/<repo>/<sha>/report.json runs
  GET  /api/runs/<repo>/<sha>     fetch a specific run's report.json
  POST /api/analyze               run deterministic analyze + ADR 0017 explain for a configured repo
  GET  /api/schedules             repos on the runs page: git metadata, schedule, timeline points, job status
  PUT  /api/schedules/<repo>      save a schedule {last | from/to, every}
  PUT  /api/repos                 add or update a repo {url, name?, branch?, history_from?, history_until?, window_days?, schedule?}
  PUT  /api/history/<repo>        set a repo's history range {history_from, history_until | null} (timeline + analysis)
  DELETE /api/repos/<repo>        take a repo off the list (clone and results stay)
  POST /api/timeline/<repo>/run   start the timeline job for the saved schedule (one job per repo, ADR 0020)
  GET  /api/timeline/<repo>       out/<repo>/timeline.json
"""

from __future__ import annotations

import functools
import http.server
import json
import os
import re
import shutil
import threading
import time
import urllib.parse
from pathlib import Path

from . import explain, jsonio, llm, report as report_mod, repos, runlog, timeline
from .analyze import analyze_snapshot

DIST = repos.PROJECT_ROOT / "web" / "dist"
OUT = repos.PROJECT_ROOT / "out"
SAFE_SEG = re.compile(r"^[A-Za-z0-9._-]+$")


def _list_runs() -> list[dict]:
    runs = []
    if not OUT.exists():
        return runs
    hidden = repos.read_hidden()
    run_dirs = [p for p in OUT.glob("*/*") if p.is_dir() and p.parent.name not in hidden and ((p / "report.json").exists() or (p / "run.json").exists())]
    run_dirs.sort(key=lambda p: (p / "report.json").stat().st_mtime if (p / "report.json").exists() else (p / "run.json").stat().st_mtime, reverse=True)
    for rdir in run_dirs:
        # timeline points are reached through the scrubber, not listed one by one (pinned S0 / S1 stay listed)
        if (rdir / "point.json").exists() and rdir.name not in repos.pinned_shas(rdir.parent.name):
            continue
        rpath = rdir / "report.json"
        mpath = rdir / "run.json"
        run_meta: dict = {}
        if mpath.is_file():
            try:
                run_meta = json.loads(mpath.read_text())
            except Exception:
                run_meta = {}
        if not rpath.is_file():
            # Only show as an error run when run.json explicitly records a failure;
            # an analysis-only baseline snapshot (e.g. S0 analyzed for S0->S1 diff) is not an error.
            if run_meta.get("status") != "error" and not run_meta.get("error"):
                continue
            repo_name = rdir.parent.name
            sha = rdir.name
            runs.append({
                "id": f"{repo_name}@{sha[:10]}",
                "repo": repo_name,
                "sha": sha,
                "committed_at": run_meta.get("committed_at", ""),
                "window": None,
                "url": None,
                "status": "error",
                "status_note": run_meta.get("status_note") or run_meta.get("error") or "Analysis failed",
            })
            continue
        try:
            data = json.loads(rpath.read_text())
            repo = data["repo"]["name"]
            sha = data["repo"]["sha"]
            receipt = data.get("receipt") or {}
            meta_status = run_meta.get("status")
            status = "error" if meta_status == "error" or run_meta.get("error") else "ok"
            counts = data.get("counts") or {}
            findings_count = int(counts.get("findings", len(data.get("findings") or [])))
            modules_count = int(counts.get("modules", len(data.get("modules") or [])))
            fix_first = [x for x in (data.get("fix_first") or []) if not x.get("justified_hub")]
            parse_cov = receipt.get("parse_coverage") or {}
            static_runtime_s = receipt.get("static_runtime_s")
            if static_runtime_s is None:
                static_runtime_s = run_meta.get("static_runtime_s")
            status_note = run_meta.get("status_note") or run_meta.get("error")
            if not status_note:
                if findings_count == 0:
                    status_note = "No findings"
                elif fix_first:
                    status_note = f"{findings_count} findings · {len(fix_first)} fix-first"
                else:
                    status_note = f"{findings_count} findings"
            runs.append({
                "id": f"{repo}@{sha[:10]}",
                "repo": repo,
                "sha": sha,
                "committed_at": data["repo"].get("committed_at", ""),
                "window": data.get("window"),
                "url": f"/api/runs/{rdir.parent.name}/{rdir.name}",
                "status": status,
                "status_note": status_note,
                "findings_count": findings_count,
                "fix_first_count": len(fix_first),
                "modules_count": modules_count,
                "loc": receipt.get("loc"),
                "files_count": parse_cov.get("files"),
                "judged_count": receipt.get("judged"),
                "static_runtime_s": static_runtime_s,
            })
        except Exception as exc:
            repo_name = rdir.parent.name
            sha = rdir.name
            runs.append({
                "id": f"{repo_name}@{sha[:10]}",
                "repo": repo_name,
                "sha": sha,
                "committed_at": run_meta.get("committed_at", ""),
                "window": None,
                "url": None,
                "status": "error",
                "status_note": f"Invalid report.json: {exc}",
            })
    return runs


def _run_analysis(payload: dict, site_dir: Path) -> tuple[dict, str | None]:
    repo_url = str(payload.get("repo_url") or "").strip()
    weights = repos.load_weights()
    try:  # optional per-run override; 0 = judge every ranked file, absent = $FAULTLINE_EXPLAIN_TOP or 12
        top_n = max(0, int(payload["top"])) if payload.get("top") is not None else explain.default_top_n()
    except (TypeError, ValueError):
        raise ValueError("`top` must be a non-negative integer")
    if repo_url:
        clean_url = repos.validate_custom_url(repo_url)
        repo_name = repos.find_custom_by_url(clean_url) or repos.save_custom({"url": clean_url})
        cfg = repos.load_config(repo_name)
        snap = repos.latest_snapshot(repo_name)
    else:
        repo_name = str(payload.get("repo") or "").strip()
        if repo_name == "custom":
            raise ValueError("Enter a Git repository URL for a custom analysis")
        if not repo_name or not SAFE_SEG.match(repo_name):
            raise ValueError("Invalid repository name")
        cfg = repos.load_config(repo_name)
        snap = repos.latest_snapshot(repo_name)

    t0 = time.perf_counter()
    result = analyze_snapshot(cfg, weights, snap["worktree"], snap["git_dir"], snap["sha"], snap["committed_at"])
    runtime = time.perf_counter() - t0
    out_dir = OUT / repo_name / snap["sha"]
    digest = jsonio.write(out_dir / "analysis.json", result)
    runlog.record_analysis(out_dir, digest, runtime, "S1")

    note: str | None = None
    try:
        rpath = explain.write_explained_report(out_dir, snap["worktree"], top_n=top_n, weights=weights)
    except Exception as exc:
        # Keep the UI usable even if the external LLM API returns 503/rate-limit
        prev = os.environ.get("FAULTLINE_LLM")
        os.environ["FAULTLINE_LLM"] = "stub"
        try:
            rpath = explain.write_explained_report(out_dir, snap["worktree"], top_n=top_n, weights=weights)
        finally:
            if prev is None:
                os.environ.pop("FAULTLINE_LLM", None)
            else:
                os.environ["FAULTLINE_LLM"] = prev
        note = f"Live LLM unavailable ({exc}); used deterministic stub rubric."

    shutil.copyfile(rpath, site_dir / "report.json")
    rep = json.loads(rpath.read_text())
    runlog.write(
        out_dir,
        status="ok",
        status_note=note or f"Completed ({rep['receipt'].get('llm_backend', 'none')}, {rep['receipt'].get('judged', 0)} judged)",
    )
    return {"ok": True, "id": f"{repo_name}@{snap['sha'][:10]}", "report": rep, "note": note}, note


def _report_with_runlog(path: Path) -> bytes:
    """A run's report.json with its reproducibility taken live from run.json: analyses that ran after the
    report was built (re-runs at the same commit) count too."""
    try:
        rep = json.loads(path.read_text())
        repo, sha = (rep.get("repo") or {}).get("name", ""), (rep.get("repo") or {}).get("sha", "")
        run_dir = OUT / repo / sha if SAFE_SEG.match(repo or "-") and SAFE_SEG.match(sha or "-") else path.parent
        meta = runlog.read(run_dir)
        current = (rep.get("analysis") or {}).get("sha256") or ""
        rep.setdefault("receipt", {})["reproducibility"] = runlog.reproducibility(meta, current)
        return json.dumps(rep).encode()
    except (ValueError, OSError):
        return path.read_bytes()


def _citations(receipt: dict) -> tuple[int, int]:
    """(verified, total) from the receipt's "v/t" string."""
    try:
        v, t = str(receipt.get("citations_verified") or "0/0").split("/")
        return int(v), int(t)
    except ValueError:
        return 0, 0


def add_judgment_to_receipt(rep: dict, meta: dict, stats: llm.Stats) -> dict:
    """Count one on-demand judgment into rep["receipt"] (in place): backend and models, calls, cost, citations,
    retries and drops add up; `judged` is the number of distinct files that now carry a rubric."""
    r = rep.setdefault("receipt", {})
    models = set()
    files = set()
    for lst in (rep.get("findings") or [], *(rep.get("dimension_rankings") or {}).values()):
        for f in lst or []:
            if f.get("rubric"):
                models.add(f["rubric"].get("model") or "")
                files.add((f.get("entity") or {}).get("file") or f.get("id"))
    models.discard("")
    v0, t0 = _citations(r)
    verified = v0 + meta.get("verified_citations", 0)
    total = t0 + meta.get("verified_citations", 0) + meta.get("stripped_citations", 0)
    add = lambda k, n: r.__setitem__(k, (r.get(k) or 0) + n)
    r["llm_backend"] = llm.backend()
    r["model"] = ", ".join(sorted(models)) or llm.model_id()
    add("llm_calls", stats.calls)
    add("calls", stats.calls)
    add("cache_hits", stats.cache_hits)
    r["cost_eur"] = round((r.get("cost_eur") or 0.0) + stats.cost_usd * llm.USD_TO_EUR, 4)
    r["verified_citations"] = verified
    r["citations_verified"] = f"{verified}/{total}"
    add("retries", meta.get("retries", 0))
    add("downgraded_to_abstain", meta.get("downgraded_to_abstain", 0))
    add("abstained", meta.get("downgraded_to_abstain", 0))
    add("dropped", meta.get("dropped_refactor", 0))
    add("dropped_refactors", meta.get("dropped_refactor", 0))
    add("verified_refactors", meta.get("verified_refactor", 0))
    r["judged"] = len(files)
    return r


def needs_rejudge(rubric: dict) -> bool:
    """A stored judgment is redone when it is a placeholder (stub backend, no key at the time) and a real backend
    is configured now, or when it was made with an older rubric prompt."""
    if str(rubric.get("model", "")).startswith("stub") and llm.backend() != "stub":
        return True
    # judged with an older rubric prompt (before the one-sentence judgment): judge again
    return rubric.get("rubric_version") != explain.RUBRIC_VERSION


MODULE_JUDGE_FILES = 3  # a module finding is judged through its top-ranked files (each with the file-level rubric)
MODULE_JUDGE_TRIES = 8  # candidates to try before giving up (some files have no usable AST slice)


def _all_findings(rep: dict):
    for lst in (rep.get("findings") or [], *(rep.get("dimension_rankings") or {}).values()):
        yield from lst or []


def _module_file_findings(rep: dict, module: str) -> list[dict]:
    """The module's file-level findings, best score first (ties by entity id), one per file."""
    seen: set[str] = set()
    out: list[dict] = []
    for f in sorted(_all_findings(rep), key=lambda f: (-float(f.get("score") or 0), (f.get("entity") or {}).get("id", ""))):
        e = f.get("entity") or {}
        if e.get("module") != module or not e.get("file") or e["file"] in seen:
            continue
        seen.add(e["file"])
        out.append(f)
    return out


def _judge_file_finding(rep: dict, analysis: dict, wt: Path | None, repo_name: str, sha: str, finding: dict) -> dict:
    """Judge one file-level finding with the validated rubric and write the result into `rep` (in place, not saved).
    Returns the API payload for that finding; a finding that already carries a current judgment is returned as is."""
    existing = finding.get("rubric")
    if existing and needs_rejudge(existing):
        existing = None
    if existing:
        if not existing.get("recommended_action"):
            # Reports written before the deterministic action existed: derive it from the stored checks.
            existing["recommended_action"] = explain.derive_recommended_action(
                existing.get("checks") or [], bool(existing.get("justified_hub"))
            )
        return {
            "finding_id": finding["id"],
            "file": (finding.get("entity") or {}).get("file"),
            "rubric": existing,
            "snippets": finding.get("snippets") or [],
            "cached": True,
        }
    if not (finding.get("entity") or {}).get("file"):
        raise ValueError("On-demand evaluation is only supported for file-level findings")
    cand = report_mod.build_candidate_for_finding(analysis, finding, wt, max_lines=280)
    if cand is None or not cand.get("allowed_ranges"):
        raise ValueError("Could not build an AST code slice for this finding")

    stats = llm.Stats()
    entry, meta = explain.judge_candidate(cand, repo_name, sha, stats)
    rubric_obj = {
        "severity": entry["severity"],
        "justified_hub": entry["justified_hub"],
        "failed_check_count": entry["failed_check_count"],
        "checks": entry["checks"],
        "failed_checks": entry["failed_checks"],
        "rank_rationale": entry["rank_rationale"],
        "first_cut_refactor": entry["first_cut_refactor"],
        "recommended_action": entry["recommended_action"],
        "structural_context": entry["structural_context"],
        "allowed_ranges": entry["allowed_ranges"],
        "model": entry["model"],
        "rubric_version": entry["rubric_version"],
    }
    snips = entry["snippets"]
    file_path = entry["file"]
    for f in _all_findings(rep):
        if f.get("id") == finding["id"] or (file_path and (f.get("entity") or {}).get("file") == file_path):
            f["rubric"] = rubric_obj
            if snips:
                f["snippets"] = snips
    receipt = add_judgment_to_receipt(rep, meta, stats)
    return {
        "finding_id": finding["id"],
        "file": file_path,
        "rubric": rubric_obj,
        "snippets": snips,
        "cached": stats.cache_hits > 0,
        "receipt": receipt,
    }


def _save_report(rep: dict, rpath: Path, site_dir: Path, sha: str) -> None:
    jsonio.write(rpath, rep)
    site_rep = site_dir / "report.json"
    if site_rep.is_file():
        try:
            cur = json.loads(site_rep.read_text())
            if (cur.get("repo") or {}).get("sha") == sha:
                shutil.copyfile(rpath, site_rep)
        except Exception:
            pass


def _analysis_for(repo_name: str, sha: str, apath: Path, rep: dict, wt: Path | None) -> dict:
    """The run's analysis.json. Timeline points drop theirs after the report is built (disk); the analysis is
    deterministic for a commit, so it is rebuilt from the worktree and kept for later judgments."""
    if apath.is_file():
        return json.loads(apath.read_text())
    if wt is None:
        raise FileNotFoundError("analysis.json not found for this run and the commit is not in the clone")
    cfg = repos.load_config(repo_name)
    committed_at = (rep.get("repo") or {}).get("committed_at") or ""
    t0 = time.perf_counter()
    result = analyze_snapshot(cfg, repos.load_weights(), wt, repos.bare_path(repo_name), sha, committed_at)
    digest = jsonio.write(apath, result)
    runlog.record_analysis(apath.parent, digest, time.perf_counter() - t0, "judge")
    return result


def _judge_finding_on_demand(payload: dict, site_dir: Path) -> dict:
    """Lazily evaluate a single unjudged finding on click (ADR 0017, cached in ~/.cache/faultline/llm).
    A file-level finding is judged directly; a module-level finding is judged through the module's top files."""
    repo_name = str(payload.get("repo") or "").strip()
    sha = str(payload.get("sha") or "").strip()
    finding_id = str(payload.get("finding_id") or "").strip()
    if not repo_name or not sha or not finding_id or not SAFE_SEG.match(repo_name) or not SAFE_SEG.match(sha):
        raise ValueError("Invalid repo, sha, or finding_id")

    out_dir = OUT / repo_name / sha
    apath = out_dir / "analysis.json"
    rpath = out_dir / "report.json"
    if not rpath.is_file():
        raise FileNotFoundError("report.json not found for this run")

    rep = json.loads(rpath.read_text())
    target = next((f for f in _all_findings(rep) if f.get("id") == finding_id), None)
    if target is None:
        raise KeyError(f"Finding {finding_id} not found")
    entity = target.get("entity") or {}
    is_module = not entity.get("file") and entity.get("kind") == "module"
    if not entity.get("file") and not is_module:
        raise ValueError("On-demand evaluation is only supported for file-level and module-level findings")

    # a current judgment needs neither the analysis nor the worktree
    if entity.get("file") and target.get("rubric") and not needs_rejudge(target["rubric"]):
        one = _judge_file_finding(rep, {}, None, repo_name, sha, target)
        return {"ok": True, "rubric": one["rubric"], "snippets": one["snippets"], "cached": True}

    try:
        wt: Path | None = repos.worktree(repo_name, sha)
    except Exception:
        wt = None
    analysis = _analysis_for(repo_name, sha, apath, rep, wt)

    if not is_module:
        one = _judge_file_finding(rep, analysis, wt, repo_name, sha, target)
        _save_report(rep, rpath, site_dir, sha)
        out = {"ok": True, "rubric": one["rubric"], "snippets": one["snippets"], "cached": one["cached"]}
        if "receipt" in one:
            out["receipt"] = one["receipt"]
        return out

    module = entity.get("module") or entity.get("name") or ""
    files: list[dict] = []
    errors: list[str] = []
    for ff in _module_file_findings(rep, module)[:MODULE_JUDGE_TRIES]:
        if len(files) >= MODULE_JUDGE_FILES:
            break
        try:
            files.append(_judge_file_finding(rep, analysis, wt, repo_name, sha, ff))
        except ValueError as exc:  # no usable AST slice for this file: try the next one
            errors.append(f"{(ff.get('entity') or {}).get('file')}: {exc}")
    if not files:
        raise ValueError(f"No file in module {module} could be judged" + (f" ({errors[0]})" if errors else ""))
    _save_report(rep, rpath, site_dir, sha)
    return {"ok": True, "module": module, "files": files, "receipt": rep.get("receipt")}


# ---- timelines (ADR 0020) ------------------------------------------------------------------------------------
JOBS: dict[str, dict] = {}
JOBS_LOCK = threading.Lock()


def _repo_arg(name: str) -> str:
    if not SAFE_SEG.match(name):
        raise ValueError("Invalid repository name")
    repos.load_config(name)   # SystemExit for unknown repos
    return name


def _timeline_file(name: str) -> dict | None:
    path = timeline.out_dir(name) / "timeline.json"
    return json.loads(path.read_text()) if path.is_file() else None


def _schedule_view(name: str) -> dict:
    try:
        cfg = repos.load_config(name)
    except SystemExit:
        cfg = {"name": name}   # results in out/ for a repo that is no longer configured
    tl = _timeline_file(name)
    return {"repo": name, "configured": "url" in cfg, "added": name in repos.read_custom(),
            "url": cfg.get("url"), "github": cfg.get("github"), "branch": cfg.get("branch"),
            "history_from": str(cfg.get("shallow_since") or repos.DEFAULT_SHALLOW_SINCE),
            "history_until": cfg.get("history_until"),
            "window_days": cfg.get("window_days", 365),
            "schedule": repos.get_schedule(name) if "url" in cfg else None, "cloned": repos.bare_path(name).exists(),
            "points": len(tl["points"]) if tl else 0, "built_for": tl["schedule"] if tl else None,
            "first": tl["points"][0]["label"] if tl else None, "last": tl["points"][-1]["label"] if tl else None,
            "last_sha": tl["points"][-1]["sha"] if tl else None,
            "job": JOBS.get(name, {"state": "idle"})}


def _start_timeline(name: str) -> dict:
    with JOBS_LOCK:
        if JOBS.get(name, {}).get("state") in ("resolving", "running"):
            return JOBS[name]
        job = JOBS[name] = {"state": "resolving", "done": 0, "total": 0, "current": None, "error": None,
                            "started": time.time()}
    sched = repos.get_schedule(name)

    def work():
        def progress(**kw):
            job.update(kw)
        try:
            timeline.run(name, sched, jobs=timeline.default_jobs(), progress=progress)
        except BaseException as exc:   # SystemExit from git helpers too
            job.update(state="error", error=str(exc) or exc.__class__.__name__)

    threading.Thread(target=work, daemon=True, name=f"timeline-{name}").start()
    return job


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

        def do_OPTIONS(self):
            """Reverse-proxy health checks (HAProxy's plain `option httpchk` sends OPTIONS /)."""
            self.send_response(204)
            self.send_header("Allow", "GET, HEAD, PUT, POST, DELETE, OPTIONS")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/api/runs":
                self._send_json(200, _list_runs())
                return
            if parsed.path == "/report.json" and (site_dir / "report.json").is_file():
                body = _report_with_runlog(site_dir / "report.json")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return
            if parsed.path == "/api/schedules":
                repos.sync_out_repos(OUT)
                self._send_json(200, [_schedule_view(n) for n in repos.listed_repos(OUT)])
                return
            if parsed.path.startswith("/api/timeline/"):
                try:
                    tl = _timeline_file(_repo_arg(parsed.path.removeprefix("/api/timeline/").strip("/")))
                except (ValueError, SystemExit) as exc:
                    self._send_json(400, {"error": str(exc)})
                    return
                self._send_json(200, tl) if tl else self._send_json(404, {"error": "No timeline built yet"})
                return
            if parsed.path.startswith("/api/runs/"):
                parts = parsed.path.removeprefix("/api/runs/").strip("/").split("/")
                if len(parts) == 2 and all(SAFE_SEG.match(p) for p in parts):
                    target = OUT / parts[0] / parts[1] / "report.json"
                    if target.is_file():
                        body = _report_with_runlog(target)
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

        def _body(self) -> dict:
            length = int(self.headers.get("Content-Length", "0"))
            return json.loads(self.rfile.read(length).decode("utf-8")) if length > 0 else {}

        def do_PUT(self):
            parsed = urllib.parse.urlparse(self.path)
            try:
                if parsed.path == "/api/repos":
                    body = self._body()
                    name = repos.save_custom(body)
                    if body.get("schedule"):
                        repos.save_schedule(name, body["schedule"])
                    self._send_json(200, _schedule_view(name))
                elif parsed.path.startswith("/api/history/"):
                    name = _repo_arg(parsed.path.removeprefix("/api/history/").strip("/"))
                    body = self._body()
                    repos.save_history(name, body.get("history_from"), body.get("history_until"))
                    self._send_json(200, _schedule_view(name))
                elif parsed.path.startswith("/api/schedules/"):
                    name = _repo_arg(parsed.path.removeprefix("/api/schedules/").strip("/"))
                    repos.save_schedule(name, self._body())
                    self._send_json(200, _schedule_view(name))
                else:
                    self._send_json(404, {"error": "Not found"})
            except (ValueError, SystemExit) as exc:
                self._send_json(400, {"error": str(exc)})

        def do_DELETE(self):
            parsed = urllib.parse.urlparse(self.path)
            if not parsed.path.startswith("/api/repos/"):
                self._send_json(404, {"error": "Not found"})
                return
            name = parsed.path.removeprefix("/api/repos/").strip("/")
            qs = urllib.parse.parse_qs(parsed.query)
            delete_runs = (qs.get("delete_runs", [""])[0] or "").lower() in ("1", "true", "yes")
            try:
                if JOBS.get(name, {}).get("state") in ("resolving", "running"):
                    raise ValueError("a timeline job is running for this repo")
                repos.remove_repo(name, delete_runs=delete_runs, out_dir=OUT)
                self._send_json(200, {"ok": True, "deleted_runs": delete_runs})
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})

        def do_POST(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path.startswith("/api/timeline/") and parsed.path.endswith("/run"):
                try:
                    name = _repo_arg(parsed.path.removeprefix("/api/timeline/").removesuffix("/run").strip("/"))
                except (ValueError, SystemExit) as exc:
                    self._send_json(400, {"error": str(exc)})
                    return
                _start_timeline(name)
                self._send_json(202, _schedule_view(name))
                return
            if parsed.path not in ("/api/analyze", "/api/judge"):
                self._send_json(404, {"error": "Not found"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length > 0 else b"{}"
                payload = json.loads(raw.decode("utf-8"))
                if parsed.path == "/api/judge":
                    self._send_json(200, _judge_finding_on_demand(payload, site_dir))
                    return
                resp, _ = _run_analysis(payload, site_dir)
                self._send_json(200, resp)
            except (KeyError, ValueError, FileNotFoundError) as exc:
                self._send_json(400, {"error": str(exc)})
            except SystemExit as exc:  # repos.* signal bad input (unknown repo, bad URL) with SystemExit
                self._send_json(400, {"error": str(exc.code or "Invalid request")})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})

    return functools.partial(FaultlineHandler, directory=str(site_dir))


def build_site(out_dir: Path | None, serve: bool = False, port: int = 8724, host: str = "127.0.0.1") -> Path:
    """Copy the page to a site folder and optionally serve it. Without a report (no repo given, or the repo not
    analysed yet) the page opens on the Repositories list, where repos can be added and analysed."""
    if not (DIST / "index.html").exists():
        raise SystemExit(f"{DIST} missing; build it with `cd web && npm install && npm run build`")
    report = out_dir / "report.json" if out_dir else None
    has_report = bool(report and report.exists())
    site = out_dir / "site" if has_report else OUT / f"_site-{port}"
    if site.exists():
        shutil.rmtree(site)
    shutil.copytree(DIST, site)
    if has_report:
        shutil.copyfile(report, site / "report.json")
    else:
        (site / "report.json").unlink(missing_ok=True)   # a dev symlink in web/public can land in dist
    if not has_report and report:
        print(f"no report at {report}; the page opens on the Repositories list")
    print(f"site: {site / 'index.html'}")
    if serve:
        handler = _make_handler(site)
        with http.server.ThreadingHTTPServer((host, port), handler) as httpd:
            print(f"serving http://{host}:{port}/  (Ctrl-C to stop)", flush=True)
            httpd.serve_forever()
    return site
