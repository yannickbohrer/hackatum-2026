"""Squash-aware, whitespace-insensitive churn from `git log --numstat -w`.

The window is anchored to the pinned commit's timestamp (never now()).
"""

from __future__ import annotations

import re
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

FIX_RE = re.compile(r"\b(fix|fixes|fixed|fixing|bugfix|hotfix|revert|reverts|reverted)\b", re.I)
_BRACE = re.compile(r"^(.*)\{(.*) => (.*)\}(.*)$")


def window(committed_at: str, days: int) -> tuple[str, str]:
    end = datetime.fromisoformat(committed_at)
    return (end - timedelta(days=days)).isoformat(), end.isoformat()


def _split_rename(path: str) -> tuple[str | None, str]:
    m = _BRACE.match(path)
    if m:
        pre, old, new, post = m.groups()
        join = lambda mid: (pre + mid + post).replace("//", "/")
        return join(old), join(new)
    if " => " in path:
        old, new = path.split(" => ", 1)
        return old, new
    return None, path


def read_commits(git_dir: Path, sha: str, since: str, until: str) -> list[dict]:
    out = subprocess.run(
        ["git", "--git-dir", str(git_dir), "-c", "core.quotepath=off", "log", sha,
         f"--since={since}", f"--until={until}", "-w", "--numstat", "-M",
         "--format=%x1e%H%x1f%P%x1f%s"],
        check=True, capture_output=True, text=True, errors="replace",
    ).stdout
    commits = []
    for block in out.split("\x1e")[1:]:
        lines = block.split("\n")
        head, parents, subject = lines[0].split("\x1f", 2)
        entries = []
        for line in lines[1:]:
            parts = line.split("\t")
            if len(parts) != 3:
                continue
            a, d, path = parts
            old, new = _split_rename(path)
            entries.append({"added": int(a) if a != "-" else 0, "deleted": int(d) if d != "-" else 0,
                            "binary": a == "-", "old": old, "path": new})
        commits.append({"sha": head, "merge": " " in parents.strip(), "subject": subject, "entries": entries})
    return commits  # newest first


def churn(commits: list[dict], cfg: dict) -> tuple[dict[str, dict], dict]:
    """Return per-path churn and a summary of what was filtered."""
    squash, max_files, fix_factor = cfg["squash_files"], cfg["max_files"], cfg["fix_factor"]
    alias: dict[str, str] = {}
    per_path: dict[str, dict] = {}
    stats = {"commits": len(commits), "dropped_large": 0, "dropped_rename_only": 0,
             "dropped_whitespace_only": 0, "fix_commits": 0}
    for c in commits:  # newest first, so aliases map old names to today's names
        renames = [e for e in c["entries"] if e["old"] is not None]
        for e in renames:
            alias[e["old"]] = alias.get(e["path"], e["path"])
        changed = [e for e in c["entries"] if e["added"] or e["deleted"] or e["binary"]]
        if not changed:
            if c["entries"] and len(renames) == len(c["entries"]):
                stats["dropped_rename_only"] += 1
            elif not c["merge"]:   # -w hides whitespace-only changes entirely
                stats["dropped_whitespace_only"] += 1
            continue
        if len(changed) > max_files:
            stats["dropped_large"] += 1
            continue
        weight = min(1.0, squash / len(changed))
        is_fix = bool(FIX_RE.search(c["subject"]))
        if is_fix:
            weight *= fix_factor
            stats["fix_commits"] += 1
        for e in changed:
            p = alias.get(e["path"], e["path"])
            rec = per_path.setdefault(p, {"weighted": 0.0, "commits": 0, "fix_commits": 0, "lines": 0})
            rec["weighted"] += weight
            rec["commits"] += 1
            rec["fix_commits"] += int(is_fix)
            rec["lines"] += e["added"] + e["deleted"]
    return per_path, stats
