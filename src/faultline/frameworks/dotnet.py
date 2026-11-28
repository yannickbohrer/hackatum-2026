""".NET: every executable project is a process (web, worker, functions, console); hosted services in a web app are switches."""

from __future__ import annotations

import posixpath
import re

from ._common import Ctx, alone, ev, line_of, role


def dotnet(ctx: Ctx):
    projs = ctx.by_ext(".csproj", ".fsproj", ".vbproj")
    if not projs:
        return None
    cs = ctx.by_ext(".cs", ".fs", ".vb")
    roles = []
    for p in projs:
        t = ctx.text(p)
        d = posixpath.dirname(p)
        name = posixpath.splitext(posixpath.basename(p))[0]
        mine = [f for f in cs if (f.startswith(d + "/") if d else True)]
        program = [f for f in mine if posixpath.basename(f) in ("Program.cs", "Program.fs", "Program.vb")]
        sdk = re.search(r'<Project\s+Sdk="([^"]+)"', t)
        sdk = sdk.group(1) if sdk else ""
        exe = re.search(r"<OutputType>\s*(Exe|WinExe)\s*</OutputType>", t) is not None
        if "AzureFunctionsVersion" in t or sdk.endswith(".Functions"):
            kind = "functions"
        elif sdk.endswith(".Web") or sdk.endswith(".Web.Sdk"):
            kind = "web"
        elif sdk.endswith(".Worker") or any(re.search(r"AddHostedService|UseWindowsService|UseSystemd", ctx.text(f))
                                            for f in program):
            kind = "worker"
        elif exe or program:
            kind = "console"
        else:
            continue   # class library: no process of its own
        dep = ctx.deployed(rf"\b{re.escape(name)}(\.dll)?\b")
        evidence = [ev(p, line_of(t, r"<Project"), f"{kind} project (Sdk={sdk or 'n/a'})")]
        evidence += [ev(f, None, "Program entry") for f in program[:1]]
        roles.append(role(name, "process", [d or "."], evidence + dep, alone(dep)))
        if kind == "web":
            for f in mine:
                for m in re.finditer(r"AddHostedService<\s*(\w+)\s*>", ctx.text(f)):
                    roles.append(role(f"hosted:{m.group(1)}", "switch", [d or "."],
                                      [ev(f, ctx.text(f).count("\n", 0, m.start()) + 1,
                                          f"AddHostedService<{m.group(1)}> (inside {name})")]))
    if not roles:
        return None
    return projs, roles
