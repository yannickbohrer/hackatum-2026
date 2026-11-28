"""Go: every directory with `package main` + `func main()` builds its own binary, hence its own process."""

from __future__ import annotations

import posixpath
import re

from ._common import Ctx, alone, ev, line_of, role


def go(ctx: Ctx):
    mods = ctx.by_name("go.mod")
    if not mods:
        return None
    by_dir: dict[str, list[str]] = {}
    for f in ctx.by_ext(".go"):
        if f.endswith("_test.go"):
            continue
        if re.search(r"^package\s+main\b", ctx.text(f), re.M):
            by_dir.setdefault(posixpath.dirname(f), []).append(f)
    roles = []
    module = ""
    for m in mods:
        mm = re.search(r"^module\s+(\S+)", ctx.text(m), re.M)
        if mm and not module:
            module = mm.group(1)
    for d in sorted(by_dir):
        mains = [f for f in by_dir[d] if re.search(r"^func\s+main\s*\(\s*\)", ctx.text(f), re.M)]
        if not mains:
            continue
        name = posixpath.basename(d) if d else posixpath.basename(module) or "main"
        dep = ctx.deployed(rf"\b{re.escape(name)}\b|go\s+build\s+.*\./{re.escape(d)}\b" if d else rf"\b{re.escape(name)}\b")
        roles.append(role(name, "process", [d or "."],
                          [ev(f, line_of(ctx.text(f), r"^func\s+main"), "package main / func main()") for f in mains] + dep,
                          alone(dep)))
    return mods, roles
