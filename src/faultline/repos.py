"""Fetch and pin analysed repositories.

One bare clone per repo in ~/.cache/faultline/repos, one worktree per pinned snapshot in
~/.cache/faultline/trees. Pinned SHAs and commit timestamps live in the committed
repos.lock.json, so every later stage is anchored to fixed commits, never to now().
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import urllib.parse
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
        return {"name": spec, **meta}
    lock = read_lock()
    if spec in lock:
        entry = lock[spec]
        _, _, github = parse_remote(entry["url"])
        return {"name": spec, "url": entry["url"], "github": github, "branch": entry.get("branch"),
                "shallow_since": entry.get("shallow_since", DEFAULT_SHALLOW_SINCE),
                "snapshots": {"S1": {"ref": entry.get("branch") or "HEAD"}}, "window_days": 365}
    known = sorted(set(all_yaml) | set(lock))
    raise SystemExit(f"unknown repo {spec!r}; pass a git URL / owner/repo, or one of: {', '.join(known)}")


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
    shallow_since = cfg.get("shallow_since", DEFAULT_SHALLOW_SINCE)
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
    lock[name] = {"url": cfg["url"], "branch": branch, "shallow_since": shallow_since, "snapshots": snaps}
    write_lock(lock)
    for snap in snaps.values():
        worktree(name, snap["sha"])
    return lock[name]


def worktree(name: str, sha: str) -> Path:
    path = CACHE / "trees" / f"{name}@{sha[:12]}"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        git(bare_path(name), "worktree", "add", "--detach", str(path), sha)
    return path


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
    """Auto-detect language roots for an arbitrary cloned repository."""
    parsed = urllib.parse.urlparse(url)
    github = None
    if (parsed.hostname or "").lower() == "github.com":
        parts = [p for p in parsed.path.removesuffix(".git").split("/") if p]
        if len(parts) >= 2:
            github = f"{parts[0]}/{parts[1]}"

    cfg: dict = {
        "name": slug,
        "url": url,
        "github": github,
        "window_days": 365,
        "rules": {"kind": "none", "allowed": []},
        "non_product": [],
    }
    # Java detection
    if (worktree_path / "src" / "main" / "java").is_dir():
        # Infer common root package prefix from first .java file if possible
        root_pkg = ""
        for jf in sorted((worktree_path / "src" / "main" / "java").rglob("*.java"))[:5]:
            rel = jf.relative_to(worktree_path / "src" / "main" / "java").parts
            if len(rel) >= 3:
                root_pkg = ".".join(rel[:2])
                break
        cfg["java"] = {
            "main_root": "src/main/java",
            "test_root": "src/test/java",
            "root_package": root_pkg,
        }
    # TypeScript / JS detection
    for candidate_root in ("src/main/webapp/app", "src", "app", "packages"):
        p = worktree_path / candidate_root
        if p.is_dir() and any(p.rglob("*.ts")) or (p.is_dir() and any(p.rglob("*.tsx"))):
            cfg["ts"] = {"root": candidate_root}
            if (worktree_path / "tsconfig.json").is_file():
                cfg["ts"]["tsconfig"] = "tsconfig.json"
            break
    # Ruby on Rails detection
    if (worktree_path / "Gemfile").is_file() and (worktree_path / "app").is_dir():
        cfg["ruby"] = {"roots": ["app", "lib"], "shared_module": "application"}
    # PHP detection
    if (worktree_path / "composer.json").is_file() and any((worktree_path / d).is_dir() for d in ("src", "app", "lib")):
        roots = [d for d in ("src", "app", "lib") if (worktree_path / d).is_dir()]
        cfg["php"] = {"roots": roots, "modules": [{"match": f"{roots[0]}/*", "module": f"{roots[0]}/{{1}}"}]}
    return cfg


def fetch_custom(url: str, timeout_s: int = 120) -> tuple[dict, dict]:
    """Shallow bare clone an arbitrary HTTPS Git URL into ~/.cache/faultline and auto-detect config."""
    clean_url = validate_custom_url(url)
    path_parts = [p for p in urllib.parse.urlparse(clean_url).path.removesuffix(".git").split("/") if p]
    base_name = re.sub(r"[^A-Za-z0-9._-]+", "-", "-".join(path_parts[-2:])).strip("-") or "repo"
    h = hashlib.sha1(clean_url.encode()).hexdigest()[:6]
    slug = f"{base_name[:40]}-{h}"

    bare = bare_path(slug)
    if not bare.exists():
        bare.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["git", "clone", "--bare", "--depth", "50", "--single-branch", "--", clean_url, str(bare)],
            check=True,
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
    sha = git(bare, "rev-parse", "HEAD").strip()
    committed_at = git(bare, "log", "-1", "--format=%cI", sha).strip()
    wt = worktree(slug, sha)
    cfg = _auto_detect_config(slug, clean_url, wt)
    snap = {"sha": sha, "committed_at": committed_at, "worktree": wt, "git_dir": bare}
    return cfg, snap
