"""Squash-aware, whitespace-insensitive churn from `git log --numstat -w`.

The window is anchored to the pinned commit's timestamp (never now()).
"""

from __future__ import annotations

import re
import subprocess
from collections import Counter
from datetime import datetime, timedelta
from itertools import combinations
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


def monthly_churn(git_dir: Path, sha: str, since: str, until: str) -> list[dict]:
    """Single-pass monthly git churn sparkline (`git log --numstat --no-merges`), anchored to commit window."""
    out = subprocess.run(
        ["git", "--git-dir", str(git_dir), "-c", "core.quotepath=off", "log", sha,
         "--no-merges", f"--since={since}", f"--until={until}", "--numstat",
         "--format=%x1e%ad", "--date=format:%Y-%m"],
        check=True, capture_output=True, text=True, errors="replace",
    ).stdout
    commits_by_month: Counter[str] = Counter()
    lines_by_month: Counter[str] = Counter()
    for block in out.split("\x1e")[1:]:
        lines = block.split("\n")
        month = lines[0].strip()
        if len(month) != 7 or month[4] != "-":
            continue
        commits_by_month[month] += 1
        for line in lines[1:]:
            parts = line.split("\t")
            if len(parts) != 3:
                continue
            a, d, _ = parts
            if a != "-" and d != "-":
                lines_by_month[month] += int(a) + int(d)
    return [
        {"month": m, "commits": commits_by_month[m], "lines": lines_by_month[m]}
        for m in sorted(commits_by_month)
    ]


def co_change(
    commits: list[dict],
    file_to_module: dict[str, str],
    static_pairs: set[tuple[str, str]],
    max_files: int = 30,
    min_shared: int = 5,
    min_coupling: float = 0.4,
) -> list[dict]:
    """Component-pair co-change strictly for module pairs with NO static import edge (ADR 0015 / Phase 5).

    Skips merge commits, drops commits touching > `max_files` files, excludes non-product/test files
    (only files present in `file_to_module` are counted), and keeps pairs with `shared_commits >= min_shared`
    and `jaccard >= min_coupling`.
    """
    alias: dict[str, str] = {}
    mod_commits: Counter[str] = Counter()
    pair_commits: Counter[tuple[str, str]] = Counter()

    for c in commits:  # newest first
        for e in c["entries"]:
            if e["old"] is not None:
                alias[e["old"]] = alias.get(e["path"], e["path"])
        if c["merge"]:
            continue
        changed = [e for e in c["entries"] if e["added"] or e["deleted"] or e["binary"]]
        if not changed or len(changed) > max_files:
            continue
        mods_in_commit: set[str] = set()
        for e in changed:
            p = alias.get(e["path"], e["path"])
            m = file_to_module.get(p)
            if m:
                mods_in_commit.add(m)
        if not mods_in_commit:
            continue
        for m in mods_in_commit:
            mod_commits[m] += 1
        if len(mods_in_commit) >= 2:
            for a, b in combinations(sorted(mods_in_commit), 2):
                pair_commits[(a, b)] += 1

    out: list[dict] = []
    for (a, b), shared in pair_commits.items():
        if shared < min_shared:
            continue
        if (a, b) in static_pairs or (b, a) in static_pairs:
            continue
        ca, cb = mod_commits[a], mod_commits[b]
        union = ca + cb - shared
        jaccard = round(shared / union, 4) if union > 0 else 0.0
        coupling = round(shared / min(ca, cb), 4) if min(ca, cb) > 0 else 0.0
        if jaccard < min_coupling:
            continue
        out.append({
            "pair": [a, b],
            "shared_commits": shared,
            "commits_a": ca,
            "commits_b": cb,
            "jaccard": jaccard,
            "coupling": coupling,
        })
    out.sort(key=lambda x: (-x["jaccard"], -x["shared_commits"], x["pair"][0], x["pair"][1]))
    return out
