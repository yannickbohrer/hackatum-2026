"""Shared helpers for the framework readers: cached file access, deployment references, role records."""

from __future__ import annotations

import json
import posixpath
import re
from pathlib import Path

import yaml


class Ctx:
    def __init__(self, root: Path, files: list[str]):
        self.root = root
        self.files = files
        self._text: dict[str, str] = {}
        self._deploy: list[tuple[str, int, str]] | None = None

    def text(self, rel: str) -> str:
        if rel not in self._text:
            from ..deploy import safe_path   # repo-only: never follow a symlink out of the worktree
            p = safe_path(self.root, rel)
            try:
                self._text[rel] = p.read_text(errors="replace") if p is not None and p.is_file() else ""
            except OSError:
                self._text[rel] = ""
        return self._text[rel]

    def by_name(self, *names: str) -> list[str]:
        return [f for f in self.files if posixpath.basename(f) in names]

    def by_ext(self, *exts: str) -> list[str]:
        return [f for f in self.files if f.endswith(exts)]

    def grep(self, files: list[str], pattern: str | re.Pattern) -> list[str]:
        rx = re.compile(pattern) if isinstance(pattern, str) else pattern
        return [f for f in files if rx.search(self.text(f))]

    def json(self, rel: str) -> dict:
        try:
            d = json.loads(self.text(rel))
        except (json.JSONDecodeError, ValueError):
            return {}
        return d if isinstance(d, dict) else {}

    def yaml(self, rel: str):
        try:
            return yaml.safe_load(self.text(rel))
        except yaml.YAMLError:
            return None

    # ---- deployment references ------------------------------------------------------------------
    def deploy_lines(self) -> list[tuple[str, int, str]]:
        """(file, line, command text) for every process launch line in deployment descriptors:
        Procfile entries, Dockerfile CMD/ENTRYPOINT/RUN, compose command/entrypoint, systemd ExecStart,
        k8s command/args, crontab lines, supervisord command=."""
        if self._deploy is not None:
            return self._deploy
        out: list[tuple[str, int, str]] = []
        for f in self.files:
            base = posixpath.basename(f)
            low = base.lower()
            if low.startswith("procfile"):
                for i, line in enumerate(self.text(f).splitlines(), 1):
                    if ":" in line and not line.lstrip().startswith("#"):
                        out.append((f, i, line.strip()))
            elif low.startswith("dockerfile") or low.endswith(".dockerfile"):
                for i, line in enumerate(self.text(f).splitlines(), 1):
                    if re.match(r"\s*(CMD|ENTRYPOINT|RUN)\b", line):
                        out.append((f, i, line.strip()))
            elif low.endswith((".service", ".timer")) or low in ("crontab", "cron") or low.endswith(".cron"):
                for i, line in enumerate(self.text(f).splitlines(), 1):
                    if line.strip() and not line.lstrip().startswith("#"):
                        out.append((f, i, line.strip()))
            elif low.endswith((".conf", ".ini")) and "supervisor" in f.lower():
                for i, line in enumerate(self.text(f).splitlines(), 1):
                    if line.strip().startswith("command"):
                        out.append((f, i, line.strip()))
            elif low.endswith((".yml", ".yaml")):
                text = self.text(f)
                if not re.search(r"^\s*(command|entrypoint|args)\s*:", text, re.M):
                    continue
                lines = text.splitlines()
                for i, line in enumerate(lines, 1):
                    m = re.match(r"(\s*)-?\s*(command|entrypoint|args)\s*:\s*(.*)$", line)
                    if not m:
                        continue
                    val = m.group(3).strip()
                    if not val:   # block list follows
                        ind = len(m.group(1))
                        items = []
                        for nxt in lines[i:i + 12]:
                            if nxt.strip().startswith("-") and len(nxt) - len(nxt.lstrip()) >= ind:
                                items.append(nxt.strip()[1:].strip().strip("'\""))
                            elif nxt.strip():
                                break
                        val = " ".join(items)
                    out.append((f, i, f"{m.group(2)}: {val}"))
        self._deploy = sorted(out)
        return self._deploy

    def deployed(self, pattern: str) -> list[dict]:
        rx = re.compile(pattern)
        return [ev(f, i, f"launched: {cmd[:160]}") for f, i, cmd in self.deploy_lines() if rx.search(cmd)]


def ev(file: str, line: int | None, detail: str) -> dict:
    return {"file": file, "line": line, "detail": detail}


def line_of(text: str, pattern: str | re.Pattern) -> int | None:
    rx = re.compile(pattern) if isinstance(pattern, str) else pattern
    m = rx.search(text)
    return text.count("\n", 0, m.start()) + 1 if m else None


def role(name: str, kind: str, code, evidence, deployed_alone: bool | None = None) -> dict:
    return {"name": name, "kind": kind, "code": sorted(set(code)), "evidence": list(evidence),
            "deployed_alone": deployed_alone}


def collapse(paths) -> list[str]:
    """Directories of the given files, without directories whose ancestor is already listed."""
    dirs = sorted({posixpath.dirname(p) if posixpath.splitext(p)[1] else p for p in paths})
    out: list[str] = []
    for d in dirs:
        if not any(d == o or d.startswith(o + "/") for o in out if o):
            out.append(d)
    return [d if d else "." for d in out]


def nearest_dir(path: str, dirs: list[str]) -> str:
    """Longest directory in `dirs` that contains `path` ('' = repo root)."""
    best = ""
    for d in dirs:
        if d and (path == d or path.startswith(d + "/")) and len(d) > len(best):
            best = d
    return best


def alone(evidence: list[dict]) -> bool | None:
    return True if evidence else None
