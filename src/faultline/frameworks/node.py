"""Node: Express (servers, queue workers, schedulers) and NestJS (HTTP app, microservice, standalone, monorepo apps)."""

from __future__ import annotations

import posixpath
import re

from ._common import Ctx, alone, collapse, ev, line_of, role

JS = (".js", ".mjs", ".cjs", ".ts")


def _pkgs_with(ctx: Ctx, dep: str) -> list[str]:
    out = []
    for f in ctx.by_name("package.json"):
        if "node_modules/" in f:
            continue
        d = ctx.json(f)
        if dep in (d.get("dependencies") or {}) or dep in (d.get("devDependencies") or {}):
            out.append(f)
    return out


def _script_launch(ctx: Ctx, pkgs: list[str], file: str) -> list[dict]:
    """package.json scripts that start this file (node/ts-node/nodemon/tsx <file>)."""
    stem = posixpath.splitext(posixpath.basename(file))[0]
    out = []
    for p in pkgs:
        base = posixpath.dirname(p)
        rel = file[len(base) + 1:] if base else file
        for key, cmd in sorted((ctx.json(p).get("scripts") or {}).items()):
            if isinstance(cmd, str) and re.search(r"\b(node|ts-node|nodemon|tsx|bun|pm2\s+start)\b", cmd) \
                    and (rel in cmd or posixpath.splitext(rel)[0] in cmd or re.search(rf"\b{re.escape(stem)}\b", cmd)):
                out.append(ev(p, None, f"script {key}: {cmd[:100]}"))
    return out


def express(ctx: Ctx):
    pkgs = _pkgs_with(ctx, "express")
    if not pkgs or _pkgs_with(ctx, "@nestjs/core"):
        return None
    src = [f for f in ctx.by_ext(*JS) if not f.endswith(".d.ts")]
    roles = []
    servers = [f for f in src if re.search(r"\bexpress\s*\(\s*\)", ctx.text(f)) and re.search(r"\.listen\s*\(", ctx.text(f))]
    for f in servers:
        dep = _script_launch(ctx, pkgs, f) + ctx.deployed(re.escape(posixpath.basename(f)))
        name = "web" if len(servers) == 1 else f"web:{posixpath.dirname(f) or '.'}"
        roles.append(role(name, "process", collapse([f]), [ev(f, line_of(ctx.text(f), r"\.listen\s*\("), "express().listen")]
                          + dep, alone(dep)))
    workers = [f for f in src if re.search(r"""from\s+["'](bull|bullmq|bee-queue|agenda|amqplib|kafkajs)["']|require\(["'](bull|bullmq|bee-queue|agenda|amqplib|kafkajs)["']\)""", ctx.text(f))
               and re.search(r"new\s+Worker\s*\(|\.process\s*\(|\.define\s*\(|\.consume\s*\(|\.run\s*\(\s*\{\s*eachMessage", ctx.text(f))]
    if workers:
        dep = [e for f in workers for e in _script_launch(ctx, pkgs, f)]
        in_server = any(w in servers for w in workers)
        roles.append(role("worker", "switch" if in_server and not dep else "process", collapse(workers),
                          [ev(f, None, "queue consumer") for f in workers[:3]] + dep, alone(dep)))
    crons = [f for f in src if re.search(r"""["'](node-cron|cron|node-schedule)["']""", ctx.text(f))
             and re.search(r"\.schedule\s*\(|new\s+CronJob\s*\(|scheduleJob\s*\(", ctx.text(f))]
    if crons:
        dep = [e for f in crons for e in _script_launch(ctx, pkgs, f)]
        roles.append(role("scheduler", "process" if dep else "switch", collapse(crons),
                          [ev(f, None, "cron schedule") for f in crons[:3]] + dep, alone(dep)))
    return pkgs, roles


def nestjs(ctx: Ctx):
    pkgs = _pkgs_with(ctx, "@nestjs/core")
    if not pkgs:
        return None
    src = [f for f in ctx.by_ext(".ts", ".js") if not f.endswith(".d.ts")]
    roles = []
    mains = [f for f in src if "NestFactory." in ctx.text(f)]
    kinds = []
    for f in mains:
        t = ctx.text(f)
        if re.search(r"NestFactory\.createMicroservice\s*[<(]", t):
            kinds.append((f, "microservice", line_of(t, r"createMicroservice")))
        elif re.search(r"NestFactory\.createApplicationContext\s*[<(]", t):
            kinds.append((f, "standalone", line_of(t, r"createApplicationContext")))
        elif re.search(r"NestFactory\.create\s*[<(]", t):
            kinds.append((f, "http", line_of(t, r"NestFactory\.create")))
        if re.search(r"\.connectMicroservice\s*[<(]", t):
            roles.append(role("hybrid-microservice", "switch", collapse([f]),
                              [ev(f, line_of(t, r"connectMicroservice"), "connectMicroservice (same process)")]))
    multi = len(kinds) > 1
    for f, kind, n in kinds:
        app_dir = posixpath.dirname(posixpath.dirname(f)) if f.endswith("/src/main.ts") else posixpath.dirname(f)
        name = f"{kind}:{posixpath.basename(app_dir) or 'root'}" if multi else kind
        dep = _script_launch(ctx, pkgs, f) + ctx.deployed(re.escape(posixpath.basename(app_dir) or "main")
                                                            if multi else r"\bnest\s+start\b|dist/main|node\s+.*main")
        roles.append(role(name, "process", [app_dir or "."], [ev(f, n, f"NestFactory ({kind})")] + dep, alone(dep)))
    for f in ctx.by_name("nest-cli.json"):
        projects = ctx.json(f).get("projects") or {}
        for pname in sorted(projects):
            p = projects[pname] if isinstance(projects[pname], dict) else {}
            if p.get("type") == "application":
                root = p.get("root") or f"apps/{pname}"
                if not any(r["code"] == [root] for r in roles):
                    roles.append(role(pname, "process", [root], [ev(f, None, f"nest-cli project {pname} (application)")]))
    processors = ctx.grep(src, r"@Processor\s*\(")
    if processors:
        roles.append(role("queue-processor", "switch", collapse(processors),
                          [ev(f, line_of(ctx.text(f), r"@Processor"), "@Processor (runs inside its app)") for f in processors[:3]]))
    return pkgs, roles
