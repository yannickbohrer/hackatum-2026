"""Fetch and pin analysed repositories.

One bare clone per repo in ~/.cache/faultline/repos, one worktree per pinned snapshot in
~/.cache/faultline/trees. Pinned SHAs and commit timestamps live in the committed
repos.lock.json, so every later stage is anchored to fixed commits, never to now().
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CACHE = Path(os.environ.get("FAULTLINE_CACHE", Path.home() / ".cache" / "faultline"))
LOCK_PATH = PROJECT_ROOT / "repos.lock.json"


def load_config(name: str) -> dict:
    cfg = yaml.safe_load((PROJECT_ROOT / "repos.yaml").read_text())
    if name not in cfg:
        raise SystemExit(f"unknown repo {name!r}; known: {', '.join(sorted(cfg))}")
    return {"name": name, **cfg[name]}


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


def fetch(name: str, update: bool = False) -> dict:
    """Clone (if needed) and pin snapshots. Re-running with an existing pin is a no-op."""
    cfg = load_config(name)
    bare = bare_path(name)
    if not bare.exists():
        bare.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["git", "clone", "--bare", "--single-branch", "--branch", cfg["branch"],
             f"--shallow-since={cfg['shallow_since']}", cfg["url"], str(bare)],
            check=True,
        )
    lock = read_lock()
    if name in lock and not update:
        for snap in lock[name]["snapshots"].values():
            worktree(name, snap["sha"])
        return lock[name]
    if update:
        git(bare, "fetch", "origin", f"+{cfg['branch']}:{cfg['branch']}")
    snaps = {}
    for label, spec in sorted(cfg["snapshots"].items()):
        if "ref" in spec:
            sha = git(bare, "rev-parse", spec["ref"]).strip()
        else:
            sha = git(bare, "rev-list", "-1", "--first-parent", f"--before={spec['before']}", cfg["branch"]).strip()
        committed_at = git(bare, "log", "-1", "--format=%cI", sha).strip()
        snaps[label] = {"sha": sha, "committed_at": committed_at, "spec": spec}
    lock[name] = {"url": cfg["url"], "branch": cfg["branch"], "shallow_since": cfg["shallow_since"], "snapshots": snaps}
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


def snapshot(name: str, label: str) -> dict:
    lock = read_lock()
    if name not in lock:
        fetch(name)
        lock = read_lock()
    snap = lock[name]["snapshots"][label]
    return {"sha": snap["sha"], "committed_at": snap["committed_at"],
            "worktree": worktree(name, snap["sha"]), "git_dir": bare_path(name)}
