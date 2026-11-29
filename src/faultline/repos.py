"""Fetch and pin analysed repositories.

One bare clone per repo in ~/.cache/faultline/repos, one worktree per pinned snapshot in
~/.cache/faultline/trees. Pinned SHAs and commit timestamps live in the committed
repos.lock.json, so every later stage is anchored to fixed commits, never to now().
"""

from __future__ import annotations

import calendar
import contextlib
import hashlib
import json
import os
import re
import subprocess
import urllib.parse
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CACHE = Path(os.environ.get("FAULTLINE_CACHE", Path.home() / ".cache" / "faultline"))
LOCK_PATH = PROJECT_ROOT / "repos.lock.json"
_SAFE_HOST = re.compile(r"^[A-Za-z0-9.-]+$")
_SAFE_PATH = re.compile(r"^/[A-Za-z0-9._/-]+$")
DEFAULT_SHALLOW_SINCE = "2024-03-01"
GITHUB_URL_RE = re.compile(r"^(?:https?://github\.com/|git@github\.com:)([^/]+/[^/]+?)(?:\.git)?/?$")
SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
META_KEYS = ("url", "github", "branch", "shallow_since", "snapshots", "window_days", "evaluation")


def is_remote_spec(spec: str) -> bool:
    return spec.startswith(("https://", "http://", "git@", "ssh://", "file://")) or bool(SLUG_RE.match(spec))


def parse_remote(spec: str) -> tuple[str, str, str | None]:
    """Parse a git URL or `owner/repo` slug into `(repo_name, clone_url, github_slug_or_None)`."""
    if SLUG_RE.match(spec):
        slug = spec.removesuffix(".git")
        url = f"https://github.com/{slug}.git"
        name = slug.split("/", 1)[1].lower()
        return name, url, slug
    m = GITHUB_URL_RE.match(spec)
    github = m.group(1) if m else None
    tail = spec.rstrip("/").rsplit("/", 1)[-1].rsplit(":", 1)[-1].removesuffix(".git")
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", tail).strip("-").lower() or "repo"
    return name, spec, github


def resolve_name(spec: str) -> str:
    return parse_remote(spec)[0] if is_remote_spec(spec) else spec


def _yaml_repos() -> dict:
    p = PROJECT_ROOT / "repos.yaml"
    return (yaml.safe_load(p.read_text()) or {}) if p.exists() else {}


def _with_history(cfg: dict) -> dict:
    """`shallow_since` is the history start the user chose (the clone depth is derived: `clone_since`);
    `history_until` the end of the range (None = newest commit)."""
    h = read_history().get(cfg["name"]) or {}
    if h.get("from"):
        cfg["shallow_since"] = h["from"]
    cfg["history_until"] = h.get("until")
    return cfg


def load_config(spec: str) -> dict:
    """Minimal git/window metadata for a repo name or remote URL. Language roots and rules are never loaded
    from repos.yaml; `discover.discover_config` derives source roots deterministically from the repo itself."""
    if is_remote_spec(spec):
        name, url, github = parse_remote(spec)
        return {"name": name, "url": url, "github": github, "window_days": 365,
                "shallow_since": DEFAULT_SHALLOW_SINCE, "snapshots": {"S1": {"ref": "HEAD"}}}
    all_yaml = _yaml_repos()
    if spec in all_yaml:
        raw = all_yaml[spec] or {}
        meta = {k: raw[k] for k in META_KEYS if k in raw}
        meta.setdefault("window_days", 365)
        return _with_history({"name": spec, **meta})
    custom = read_custom()
    if spec in custom:
        return _with_history({"name": spec, **custom[spec], "snapshots": {"S1": {"ref": custom[spec].get("branch") or "HEAD"}}})
    lock = read_lock()
    if spec in lock:
        entry = lock[spec]
        _, _, github = parse_remote(entry["url"])
        return {"name": spec, "url": entry["url"], "github": github, "branch": entry.get("branch"),
                "shallow_since": entry.get("shallow_since", DEFAULT_SHALLOW_SINCE),
                "snapshots": {"S1": {"ref": entry.get("branch") or "HEAD"}}, "window_days": 365}
    known = sorted(set(all_yaml) | set(lock) | set(custom))
    raise SystemExit(f"unknown repo {spec!r}; pass a git URL / owner/repo, or one of: {', '.join(known)}")


# ---- repos added on the runs page (ADR 0020) ------------------------------------------------------------------
# Git metadata only (source roots are discovered by analyze), kept in out/custom_repos.json, which git ignores.
CUSTOM_PATH = PROJECT_ROOT / "out" / "custom_repos.json"
HIDDEN_PATH = PROJECT_ROOT / "out" / "hidden_repos.json"
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
EXISTING_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def read_custom() -> dict:
    return json.loads(CUSTOM_PATH.read_text()) if CUSTOM_PATH.exists() else {}


def _write_custom(custom: dict) -> None:
    CUSTOM_PATH.parent.mkdir(parents=True, exist_ok=True)
    CUSTOM_PATH.write_text(json.dumps(custom, indent=1, sort_keys=True) + "\n")


def read_hidden() -> set[str]:
    return set(json.loads(HIDDEN_PATH.read_text())) if HIDDEN_PATH.exists() else set()


def _write_hidden(hidden: set[str]) -> None:
    if not hidden:
        if HIDDEN_PATH.exists():
            HIDDEN_PATH.unlink()
        return
    HIDDEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    HIDDEN_PATH.write_text(json.dumps(sorted(hidden), indent=1) + "\n")


def _norm_url(url: str) -> str:
    return url.rstrip("/").removesuffix(".git").lower()


def find_custom_by_url(url: str) -> str | None:
    """Return an existing custom repo name matching `url` (ignoring trailing .git / slash), or None."""
    target = _norm_url(url)
    for name, meta in read_custom().items():
        if _norm_url(str(meta.get("url") or "")) == target:
            return name
    return None


def save_custom(raw: dict) -> str:
    """Add or update a repo from the page: {url, name?, branch?, history_from?, history_until?, window_days?}.
    Returns its name."""
    url = validate_custom_url(str(raw.get("url") or ""))
    custom = read_custom()
    raw_name = str(raw.get("name") or "").strip()
    if raw_name and raw_name in custom and EXISTING_NAME_RE.match(raw_name):
        name = raw_name
    else:
        name = raw_name.lower() or parse_remote(url)[0]
        if not NAME_RE.match(name):
            raise ValueError("name: lowercase letters, digits, '.', '_' or '-', starting with a letter or digit")
    yaml_entry = _yaml_repos().get(name)
    if yaml_entry and _norm_url(yaml_entry.get("url", "")) != _norm_url(url):
        raise ValueError(f"the name {name!r} is taken by another repository; choose a different name")
    branch = str(raw.get("branch") or "").strip() or None
    if branch and not re.match(r"^[\w./-]+$", branch):
        raise ValueError("branch: letters, digits, '.', '_', '/' or '-'")
    since = _check_date(raw.get("history_from") or raw.get("shallow_since"), "history from") or DEFAULT_SHALLOW_SINCE
    try:
        window = int(raw.get("window_days") or 365)
    except (TypeError, ValueError):
        raise ValueError("churn window must be a whole number of days") from None
    if not 7 <= window <= 1095:
        raise ValueError("churn window: 7 to 1095 days")
    old = custom.get(name)
    if old and bare_path(name).exists() and (old["url"], old.get("branch")) != (url, branch):
        raise ValueError("URL and branch are fixed once the repository is cloned; remove it and add it again")
    github = parse_remote(url)[2]
    custom[name] = {"url": url, "github": github, "branch": branch, "shallow_since": since, "window_days": window}
    _write_custom(custom)
    save_history(name, since, raw.get("history_until"))
    hidden = read_hidden()
    if name in hidden:
        hidden.discard(name)
        _write_hidden(hidden)
    return name


def recover_out_repo(name: str, out_dir: Path) -> dict | None:
    """Recover git metadata for an existing out/<name>/ repo from its bare clone remote or report.json."""
    url: str | None = None
    branch: str | None = None
    bare = bare_path(name)
    if bare.exists():
        try:
            remote = git(bare, "config", "--get", "remote.origin.url").strip()
            if remote:
                url = validate_custom_url(remote)
        except (subprocess.CalledProcessError, ValueError):
            pass
        try:
            b = git(bare, "symbolic-ref", "--short", "HEAD").strip()
            if b and re.match(r"^[\w./-]+$", b):
                branch = b
        except subprocess.CalledProcessError:
            pass
    if not url:
        repo_out = out_dir / name
        reports = sorted(repo_out.glob("*/report.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        for rpath in reports:
            try:
                repo_meta = (json.loads(rpath.read_text()).get("repo") or {})
                cand = repo_meta.get("url") or (f"https://github.com/{repo_meta['github']}" if repo_meta.get("github") else None)
                if cand:
                    url = validate_custom_url(cand)
                    break
            except Exception:
                continue
    if not url:
        return None
    return {
        "url": url,
        "github": parse_remote(url)[2],
        "branch": branch,
        "shallow_since": DEFAULT_SHALLOW_SINCE,
        "window_days": 365,
    }


def sync_out_repos(out_dir: Path) -> list[str]:
    """Retroactively register existing out/<repo>/ directories into out/custom_repos.json when their URL can be recovered."""
    if not out_dir.exists():
        return []
    known = set(_yaml_repos()) | set(read_lock())
    custom = read_custom()
    hidden = read_hidden()
    adopted: list[str] = []
    out_names = {p.parent.parent.name for p in out_dir.glob("*/*/report.json")} | {
        p.parent.parent.name for p in out_dir.glob("*/*/run.json")
    }
    for name in sorted(out_names):
        if name in known or name in custom or name in hidden:
            continue
        if not EXISTING_NAME_RE.match(name):
            continue
        meta = recover_out_repo(name, out_dir)
        if meta:
            custom[name] = meta
            adopted.append(name)
    if adopted:
        _write_custom(custom)
    return adopted


def remove_repo(name: str, *, delete_runs: bool = False, out_dir: Path | None = None) -> None:
    """Remove a repo from the list.

    - delete_runs=False (soft delete): forgets the custom entry & schedule and hides the repo from the list;
      clone and out/<name>/ files stay on disk and return if the repo is added again.
    - delete_runs=True (hard delete): also deletes out/<name>/ run files and timelines from disk.
    """
    import shutil
    custom = read_custom()
    sched = read_schedules()
    has_out = bool(out_dir and (out_dir / name).exists())
    if name not in custom and name not in sched and not has_out:
        raise ValueError(f"{name} is not on the list")
    if custom.pop(name, None) is not None:
        _write_custom(custom)
    if sched.pop(name, None) is not None:
        SCHEDULE_PATH.write_text(json.dumps(sched, indent=1, sort_keys=True) + "\n")
    hidden = read_hidden()
    if delete_runs:
        if out_dir and (out_dir / name).exists():
            shutil.rmtree(out_dir / name, ignore_errors=True)
        if name in hidden:
            hidden.discard(name)
            _write_hidden(hidden)
    else:
        if has_out:
            hidden.add(name)
            _write_hidden(hidden)


def listed_repos(out_dir: Path) -> list[str]:
    """Repos shown on the runs page: added ones, ones with a saved schedule, and ones with results in out/."""
    names = set(read_custom()) | set(read_schedules())
    if out_dir.exists():
        names |= {p.parent.parent.name for p in out_dir.glob("*/*/report.json")}
    names -= read_hidden()
    return sorted(names)


def load_weights() -> dict:
    return yaml.safe_load((PROJECT_ROOT / "weights.yaml").read_text())


def git(git_dir: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "--git-dir", str(git_dir), *args], check=True, capture_output=True, text=True
    ).stdout


def bare_path(name: str) -> Path:
    return CACHE / "repos" / f"{name}.git"


def read_lock() -> dict:
    return json.loads(LOCK_PATH.read_text()) if LOCK_PATH.exists() else {}


def write_lock(lock: dict) -> None:
    LOCK_PATH.write_text(json.dumps(lock, indent=2, sort_keys=True) + "\n")


def fetch(spec: str, update: bool = False) -> dict:
    """Clone (if needed) and pin snapshots. Accepts a known repo name, `owner/repo`, or any git URL."""
    cfg = load_config(spec)
    name = cfg["name"]
    bare = bare_path(name)
    branch = cfg.get("branch")
    shallow_since = clone_since(cfg)
    if not bare.exists():
        bare.parent.mkdir(parents=True, exist_ok=True)
        cmd = ["git", "clone", "--bare", "--single-branch"]
        if branch:
            cmd += ["--branch", branch]
        if shallow_since and not cfg["url"].startswith("file://"):
            cmd.append(f"--shallow-since={shallow_since}")
        cmd += [cfg["url"], str(bare)]
        subprocess.run(cmd, check=True)
    if not branch:
        try:
            branch = git(bare, "symbolic-ref", "--short", "HEAD").strip()
        except subprocess.CalledProcessError:
            branch = "HEAD"
    lock = read_lock()
    if name in lock and not update:
        for snap in lock[name]["snapshots"].values():
            worktree(name, snap["sha"])
        return lock[name]
    if update and branch != "HEAD":
        git(bare, "fetch", "origin", f"+{branch}:{branch}")
    snaps = {}
    for label, sspec in sorted(cfg.get("snapshots", {"S1": {"ref": "HEAD"}}).items()):
        if "ref" in sspec:
            sha = git(bare, "rev-parse", sspec["ref"]).strip()
        else:
            sha = git(bare, "rev-list", "-1", "--first-parent", f"--before={sspec['before']}", branch).strip()
        committed_at = git(bare, "log", "-1", "--format=%cI", sha).strip()
        snaps[label] = {"sha": sha, "committed_at": committed_at, "spec": sspec}
    lock[name] = {"url": cfg["url"], "branch": branch, "shallow_since": cfg.get("shallow_since", DEFAULT_SHALLOW_SINCE),
                  "snapshots": snaps}
    write_lock(lock)
    for snap in snaps.values():
        worktree(name, snap["sha"])
    return lock[name]


@contextlib.contextmanager
def _worktree_lock():
    """Serialise `git worktree add/remove` across processes: parallel timeline points share one clone, and git's
    own lock files make concurrent worktree changes fail."""
    import fcntl
    lock = CACHE / "trees" / ".lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    with open(lock, "w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def worktree(name: str, sha: str) -> Path:
    path = CACHE / "trees" / f"{name}@{sha[:12]}"
    if not path.exists():
        with _worktree_lock():
            if not path.exists():
                git(bare_path(name), "worktree", "add", "--detach", str(path), sha)
    return path


def ensure_clone(name: str, cfg: dict | None = None, *, deepen: bool = False, update: bool = False) -> tuple[Path, str]:
    """Ensure bare clone exists in ~/.cache/faultline/repos/<name>.git and return (bare_path, branch).

    Never mutates repos.lock.json. When `update=True` or when `deepen=True` on a shallow clone, fetches
    from `origin` using `--shallow-since` (if configured) so history and branch head are up to date.
    """
    cfg = cfg or load_config(name)
    bare = bare_path(name)
    branch = cfg.get("branch")
    shallow_since = clone_since(cfg)
    url = str(cfg.get("url") or "")
    if not bare.exists():
        if not url:
            raise ValueError(f"Repository {name!r} has no URL configured")
        bare.parent.mkdir(parents=True, exist_ok=True)
        cmd = ["git", "clone", "--bare", "--single-branch"]
        if branch:
            cmd += ["--branch", branch]
        if shallow_since and not url.startswith("file://"):
            cmd.append(f"--shallow-since={shallow_since}")
        cmd += [url, str(bare)]
        subprocess.run(cmd, check=True)
    if not branch:
        try:
            branch = git(bare, "symbolic-ref", "--short", "HEAD").strip()
        except subprocess.CalledProcessError:
            branch = "HEAD"
    is_shallow = (bare / "shallow").exists()
    if branch != "HEAD" and (update or (deepen and is_shallow)):
        try:
            remote_url = git(bare, "config", "--get", "remote.origin.url").strip()
        except subprocess.CalledProcessError:
            remote_url = ""
        if remote_url:
            fetch_args = ["fetch", "origin"]
            if shallow_since and not remote_url.startswith("file://"):
                fetch_args.append(f"--shallow-since={shallow_since}")
            fetch_args.append(f"+{branch}:{branch}")
            git(bare, *fetch_args)
    return bare, branch


HISTORY_PATH = PROJECT_ROOT / "out" / "history.json"


def read_history() -> dict:
    return json.loads(HISTORY_PATH.read_text()) if HISTORY_PATH.exists() else {}


def save_history(name: str, history_from=None, history_until=None) -> dict:
    """A repo's history range, chosen on the page (ADR 0020 amendment): the timeline runs from `from` to `until`,
    a single analysis looks at the last commit on or before `until` (empty = newest), and the clone reaches back
    one churn window before `from`. Validated against the saved frequency."""
    cfg = load_config(name)
    frm = _check_date(history_from, "history from") or str(cfg.get("shallow_since") or DEFAULT_SHALLOW_SINCE)
    until = _check_date(history_until, "until")
    if until and until < frm:
        raise ValueError("until must not be before history from")
    every = (read_schedules().get(name) or {}).get("every") or DEFAULT_SCHEDULE["every"]
    normalize_schedule({"from": frm, "to": until, "every": every})   # raises when the range has too many points
    data = read_history()
    data[name] = {"from": frm, "until": until}
    HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    HISTORY_PATH.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
    return data[name]


def clone_since(cfg: dict) -> str:
    """How far back the clone reaches: one churn window before the history start, so the first point of the
    range already has a full window of commits behind it."""
    frm = date.fromisoformat(str(cfg.get("shallow_since") or DEFAULT_SHALLOW_SINCE))
    return (frm - timedelta(days=int(cfg.get("window_days", 365)))).isoformat()


def latest_snapshot(name: str) -> dict:
    """Fetch the repo's branch and pick the commit to analyse without modifying repos.lock.json: the newest one,
    or the last first-parent commit on or before the repo's `history_until` date."""
    cfg = load_config(name)
    bare, branch = ensure_clone(name, cfg, deepen=True, update=True)
    until = cfg.get("history_until")
    if until:
        before = (date.fromisoformat(until) + timedelta(days=1)).isoformat() + "T00:00:00Z"
        sha = git(bare, "rev-list", "-1", "--first-parent", f"--before={before}", branch).strip()
        if not sha:
            raise ValueError(f"no commit on or before {until} in the cloned history (history since {cfg.get('shallow_since')})")
    else:
        sha = git(bare, "rev-parse", branch).strip()
    committed_at = git(bare, "log", "-1", "--format=%cI", sha).strip()
    return {"sha": sha, "committed_at": committed_at, "worktree": worktree(name, sha), "git_dir": bare}


def snapshot(spec: str, label: str) -> dict:
    name = resolve_name(spec)
    lock = read_lock()
    if name not in lock:
        fetch(spec)
        lock = read_lock()
    snap = lock[name]["snapshots"][label]
    return {"sha": snap["sha"], "committed_at": snap["committed_at"],
            "worktree": worktree(name, snap["sha"]), "git_dir": bare_path(name)}


def validate_custom_url(url: str) -> str:
    """Strictly validate an HTTPS Git repository URL (no file://, no leading '-', no shell chars)."""
    raw = url.strip()
    if not raw or raw.startswith("-"):
        raise ValueError("Repository URL must be a valid https:// Git URL")
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError("Only https:// Git repository URLs are allowed")
    host = parsed.hostname or ""
    if not host or not _SAFE_HOST.match(host) or host in ("localhost", "127.0.0.1", "0.0.0.0"):
        raise ValueError(f"Unsupported host in repository URL: {host!r}")
    if not parsed.path or not _SAFE_PATH.match(parsed.path) or ".." in parsed.path:
        raise ValueError("Invalid repository path in URL")
    if parsed.query or parsed.fragment or parsed.username or parsed.password:
        raise ValueError("Repository URL must not include credentials, query, or fragment")
    return f"https://{host}{parsed.path}"


def _auto_detect_config(slug: str, url: str, worktree_path: Path) -> dict:
    """Minimal git/window metadata for an arbitrary cloned repository; `analyze_snapshot` runs
    `discover.discover_config` (12 languages) and the Hybrid LLM fallback automatically."""
    parsed = urllib.parse.urlparse(url)
    github = None
    if (parsed.hostname or "").lower() == "github.com":
        parts = [p for p in parsed.path.removesuffix(".git").split("/") if p]
        if len(parts) >= 2:
            github = f"{parts[0]}/{parts[1]}"

    return {
        "name": slug,
        "url": url,
        "github": github,
        "window_days": 365,
    }


def fetch_custom(url: str, timeout_s: int = 600) -> tuple[dict, dict]:
    """Shallow bare clone an arbitrary HTTPS Git URL into ~/.cache/faultline and auto-detect config."""
    import shutil
    clean_url = validate_custom_url(url)
    path_parts = [p for p in urllib.parse.urlparse(clean_url).path.removesuffix(".git").split("/") if p]
    base_name = re.sub(r"[^A-Za-z0-9._-]+", "-", "-".join(path_parts[-2:])).strip("-") or "repo"
    h = hashlib.sha1(clean_url.encode()).hexdigest()[:6]
    slug = f"{base_name[:40]}-{h}"

    bare = bare_path(slug)
    if bare.exists():
        # Guard against a corrupt/partial clone left by a previous interrupted run
        try:
            git(bare, "rev-parse", "HEAD")
        except subprocess.CalledProcessError:
            shutil.rmtree(bare, ignore_errors=True)
    if not bare.exists():
        bare.parent.mkdir(parents=True, exist_ok=True)
        try:
            subprocess.run(
                ["git", "clone", "--bare", "--depth", "10", "--single-branch", "--", clean_url, str(bare)],
                check=True,
                capture_output=True,
                text=True,
                timeout=timeout_s,
            )
        except Exception:
            shutil.rmtree(bare, ignore_errors=True)
            raise
    sha = git(bare, "rev-parse", "HEAD").strip()
    committed_at = git(bare, "log", "-1", "--format=%cI", sha).strip()
    wt = worktree(slug, sha)
    cfg = _auto_detect_config(slug, clean_url, wt)
    snap = {"sha": sha, "committed_at": committed_at, "worktree": wt, "git_dir": bare}
    return cfg, snap


# ---- timeline: schedule + snapshot series ------------------------------------------------------------------
# A schedule says from when, up to when and how often a repo's history is sampled. Defaults come from the
# optional `timeline:` block in repos.yaml; the web page saves overrides in out/schedules.json (ignored by git).
SCHEDULE_PATH = PROJECT_ROOT / "out" / "schedules.json"
EVERY = ("day", "week", "2weeks", "month", "quarter")
LAST_UNITS = ("day", "week", "month")
# the range is either the last N days/weeks/months before the newest commit, or fixed dates
DEFAULT_SCHEDULE = {"last": {"n": 3, "unit": "month"}, "from": None, "to": None, "every": "week"}
MAX_POINTS = 400
_STEP_DAYS = {"day": 1, "week": 7, "2weeks": 14, "month": 30.4375, "quarter": 91.3125}
_UNIT_DAYS = {"day": 1, "week": 7, "month": 30.4375}


def _check_date(v, field: str) -> str | None:
    if v in (None, ""):
        return None
    try:
        return date.fromisoformat(str(v)).isoformat()
    except ValueError:
        raise ValueError(f"{field} must be a date like 2025-03-01, got {v!r}") from None


def normalize_schedule(raw: dict) -> dict:
    """Validate a schedule: {last: {n, unit} | null, from, to, every}. `last` wins over from / to."""
    last = raw.get("last")
    if last:
        try:
            n = int(last.get("n"))
        except (TypeError, ValueError, AttributeError):
            raise ValueError("last.n must be a whole number") from None
        if not 1 <= n <= 120 or last.get("unit") not in LAST_UNITS:
            raise ValueError(f"last must be 1-120 of {', '.join(LAST_UNITS)}")
        last = {"n": n, "unit": last["unit"]}
    sched = {"last": last or None, "from": _check_date(raw.get("from"), "from"), "to": _check_date(raw.get("to"), "to"),
             "every": raw.get("every") or DEFAULT_SCHEDULE["every"]}
    if sched["every"] not in EVERY:
        raise ValueError(f"every must be one of {', '.join(EVERY)}")
    if sched["last"]:
        sched["from"] = sched["to"] = None
    elif sched["from"] is None:
        raise ValueError("from is required (or choose a range of the last N days, weeks or months)")
    elif sched["to"] and sched["to"] < sched["from"]:
        raise ValueError("to must not be before from")
    if (n := estimate_points(sched)) > MAX_POINTS:
        raise ValueError(f"that is about {n} points; the limit is {MAX_POINTS}. Use a lower frequency or a shorter range")
    return sched


def estimate_points(sched: dict, today: date | None = None) -> int:
    today = today or date.today()
    if sched.get("last"):
        days = sched["last"]["n"] * _UNIT_DAYS[sched["last"]["unit"]]
    else:
        end = min(date.fromisoformat(sched["to"]), today) if sched.get("to") else today
        days = max(0, (end - date.fromisoformat(sched["from"])).days)
    return int(days / _STEP_DAYS[sched["every"]]) + 1 + (0 if sched.get("to") else 1)


def read_schedules() -> dict:
    return json.loads(SCHEDULE_PATH.read_text()) if SCHEDULE_PATH.exists() else {}


def get_schedule(name: str) -> dict:
    """The timeline schedule: the repo's history range (from → until) sampled at the saved frequency."""
    cfg = load_config(name)
    every = (read_schedules().get(name) or {}).get("every") or (cfg.get("timeline") or {}).get("every") or DEFAULT_SCHEDULE["every"]
    sched = {"last": None, "from": str(cfg.get("shallow_since") or DEFAULT_SHALLOW_SINCE), "to": cfg.get("history_until"),
             "every": every}
    try:
        return normalize_schedule(sched)
    except ValueError:
        return sched   # shown as is; saving a frequency or a range validates it


def save_schedule(name: str, raw: dict) -> dict:
    """Save the timeline frequency; the range comes from the repo's history (save_history)."""
    every = raw.get("every") or DEFAULT_SCHEDULE["every"]
    cur = get_schedule(name)
    normalize_schedule({**cur, "every": every})
    all_ = read_schedules()
    all_[name] = {"every": every}
    SCHEDULE_PATH.parent.mkdir(parents=True, exist_ok=True)
    SCHEDULE_PATH.write_text(json.dumps(all_, indent=1, sort_keys=True) + "\n")
    return get_schedule(name)


def _add_months(d: date, n: int, anchor_day: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    return date(y, m, min(anchor_day, calendar.monthrange(y, m)[1]))


def anchors(sched: dict, last: date) -> list[date]:
    """Sampling dates, oldest first. `last` is the newest commit's date: the end of a relative range."""
    if sched.get("last"):
        n, unit = sched["last"]["n"], sched["last"]["unit"]
        end = last
        start = end - timedelta(days=n * (7 if unit == "week" else 1)) if unit != "month" else _add_months(end, -n, end.day)
    else:
        start = date.fromisoformat(sched["from"])
        end = min(date.fromisoformat(sched["to"]), last) if sched["to"] else last
    out, i = [], 0
    while True:
        if sched["every"] in ("day", "week", "2weeks"):
            d = start + timedelta(days={"day": 1, "week": 7, "2weeks": 14}[sched["every"]] * i)
        else:
            d = _add_months(start, i * (3 if sched["every"] == "quarter" else 1), start.day)
        if d > end:
            return out
        out.append(d)
        i += 1


def timeline_points(name: str, sched: dict) -> list[dict]:
    """Resolve the schedule to pinned commits: for each date the last first-parent commit before it.

    The newest point is the branch head (S1) when `to` is not set. Same schedule and same clone give the same
    SHAs; consecutive duplicates are dropped. `partial_window` marks points whose churn window starts before
    the clone's history (shallow_since), where churn is understated."""
    cfg, bare = load_config(name), bare_path(name)
    if not bare.exists() or (bare / "shallow").exists():
        bare, branch = ensure_clone(name, cfg, deepen=True, update=False)
    else:
        branch = cfg.get("branch") or git(bare, "symbolic-ref", "--short", "HEAD").strip()
    head = git(bare, "rev-parse", branch).strip()
    head_at = git(bare, "log", "-1", "--format=%cI", head).strip()
    horizon = date.fromisoformat(clone_since(cfg)) + timedelta(days=cfg.get("window_days", 365))
    points: list[dict] = []

    def add(label: str, sha: str):
        if not sha or any(p["sha"] == sha for p in points):
            return
        at = git(bare, "log", "-1", "--format=%cI", sha).strip()
        points.append({"label": label, "sha": sha, "committed_at": at,
                       "partial_window": datetime.fromisoformat(at).date() < horizon})

    for d in anchors(sched, datetime.fromisoformat(head_at).astimezone(timezone.utc).date()):
        before = f"{d.isoformat()}T00:00:00Z"
        add(d.isoformat(), git(bare, "rev-list", "-1", "--first-parent", f"--before={before}", branch).strip())
    if not sched["to"]:
        add(head_at[:10], head)
    return sorted(points, key=lambda p: p["committed_at"])


@contextlib.contextmanager
def checkout(name: str, sha: str):
    """A worktree for `sha`. Pinned snapshots keep theirs; temporary ones are removed afterwards (disk)."""
    path = CACHE / "trees" / f"{name}@{sha[:12]}"
    existed = path.exists()
    wt = worktree(name, sha)
    try:
        yield wt
    finally:
        if not existed:
            try:
                with _worktree_lock():
                    git(bare_path(name), "worktree", "remove", "--force", str(path))
            except subprocess.CalledProcessError:
                pass


def pinned_shas(name: str) -> set[str]:
    return {s["sha"] for s in read_lock().get(name, {}).get("snapshots", {}).values()}
