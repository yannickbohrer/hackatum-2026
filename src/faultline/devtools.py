"""Curated dev-tool long-list (ADR 0013): marks services/dependencies as dev tools.

`match(*names)` checks compose service names, docker image names, Maven group:artifact and npm package
names against data/devtools.yaml. It only MARKS a tool; whether it is prod-critical or lingering is
decided elsewhere ("does the product depend on it").

Determinism: every pattern is matched with alphanumeric boundaries on both sides. Among all matches, the
longest matched text wins (so "grafana/loki" is Loki, not Grafana); ties are broken by entry name.
"""

from __future__ import annotations

import functools
import re
from pathlib import Path

import yaml

DATA = Path(__file__).parent / "data" / "devtools.yaml"


@functools.lru_cache(maxsize=1)
def _entries() -> tuple[tuple[str, str, tuple[re.Pattern, ...]], ...]:
    tools = yaml.safe_load(DATA.read_text())["tools"]
    out = []
    for t in sorted(tools, key=lambda t: t["name"]):
        pats = tuple(re.compile(rf"(?<![a-z0-9])(?:{p})(?![a-z0-9])") for p in t["patterns"])
        out.append((t["name"], t["category"], pats))
    return tuple(out)


def tools() -> list[dict]:
    """All entries (name, category), sorted by name."""
    return [{"tool": n, "category": c} for n, c, _ in _entries()]


def match(*names: str) -> dict | None:
    """First dev tool matching any of the names, or None. Returns {"tool", "category", "matched"}."""
    best = None   # (-matched length, tool name, category, matched text)
    for raw in names:
        if not raw:
            continue
        s = raw.lower()
        for name, category, pats in _entries():
            for p in pats:
                m = p.search(s)
                if m:
                    key = (-len(m.group(0)), name, category, m.group(0))
                    if best is None or key < best:
                        best = key
    if best is None:
        return None
    return {"tool": best[1], "category": best[2], "matched": best[3]}


def patterns(tool: str) -> tuple[re.Pattern, ...]:
    """The curated patterns of one tool (used to look for it in product config and dependencies)."""
    return next((pats for name, _, pats in _entries() if name == tool), ())
