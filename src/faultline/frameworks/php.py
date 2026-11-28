"""PHP: Laravel (queue worker, scheduler, horizon), Symfony (messenger, scheduler), Nextcloud (cron, occ, apps)."""

from __future__ import annotations

import posixpath
import re

from ._common import Ctx, alone, collapse, ev, line_of, role


def _composer_requires(ctx: Ctx, package: str) -> list[str]:
    out = []
    for f in ctx.by_name("composer.json"):
        d = ctx.json(f)
        if package in (d.get("require") or {}) or package in (d.get("require-dev") or {}):
            out.append(f)
    return out


def _web(ctx: Ctx, entries: list[str], code: list[str]) -> list[dict]:
    if not entries:
        return []
    dep = ctx.deployed(r"php-fpm|apache2|httpd|nginx|frankenphp|octane:start|php\s+-S")
    return [role("web", "process", code or entries, [ev(f, None, "HTTP front controller") for f in entries] + dep,
                 alone(dep))]


def laravel(ctx: Ctx):
    composer = _composer_requires(ctx, "laravel/framework")
    artisan = [f for f in ctx.files if f == "artisan" or f.endswith("/artisan")]
    if not composer:
        return None
    php = ctx.by_ext(".php")
    roles = _web(ctx, [f for f in php if f.endswith("public/index.php")],
                 ["app/Http"] if any(f.startswith("app/Http/") for f in php) else [])
    queued = ctx.grep(php, r"implements\s+[^{]*\bShouldQueue\b")
    if queued:
        dep = ctx.deployed(r"artisan\s+(queue:work|queue:listen)")
        roles.append(role("queue-worker", "process", collapse(queued),
                          [ev(f, line_of(ctx.text(f), r"ShouldQueue"), "ShouldQueue") for f in queued[:3]] + dep,
                          alone(dep)))
    if _composer_requires(ctx, "laravel/horizon"):
        dep = ctx.deployed(r"artisan\s+horizon\b")
        roles.append(role("horizon", "process", ["config/horizon.php"] if "config/horizon.php" in ctx.files else [],
                          [ev(f, None, "laravel/horizon") for f in composer] + dep, alone(dep)))
    sched = [f for f in php if (f.endswith("app/Console/Kernel.php") and re.search(r"->(command|job|call|exec)\(",
                                                                                     ctx.text(f)))
             or (f.endswith("routes/console.php") and "Schedule::" in ctx.text(f))]
    if sched:
        dep = ctx.deployed(r"artisan\s+schedule:(run|work)")
        roles.append(role("scheduler", "process", sched, [ev(f, None, "schedule definition") for f in sched] + dep,
                          alone(dep)))
    cmds = [f for f in php if "app/Console/Commands/" in f]
    if cmds:
        roles.append(role("cli", "process", collapse(cmds), [ev(f, None, "artisan command (one-off)") for f in cmds[:5]]))
    return composer + artisan, roles


def symfony(ctx: Ctx):
    composer = _composer_requires(ctx, "symfony/framework-bundle")
    if not composer or _composer_requires(ctx, "laravel/framework"):
        return None
    php = ctx.by_ext(".php")
    src = sorted({"src"} & {f.split("/")[0] for f in php})
    roles = _web(ctx, [f for f in php if f.endswith("public/index.php")], src)
    handlers = ctx.grep(php, r"#\[AsMessageHandler|implements\s+[^{]*MessageHandlerInterface")
    if handlers:
        dep = ctx.deployed(r"messenger:consume")
        roles.append(role("messenger-worker", "process", collapse(handlers),
                          [ev(f, line_of(ctx.text(f), r"AsMessageHandler|MessageHandlerInterface"), "message handler")
                           for f in handlers[:3]] + dep, alone(dep)))
    sched = ctx.grep(php, r"#\[AsSchedule")
    if sched or _composer_requires(ctx, "symfony/scheduler"):
        dep = ctx.deployed(r"messenger:consume\s+.*scheduler_")
        roles.append(role("scheduler", "process", collapse(sched) if sched else [],
                          [ev(f, line_of(ctx.text(f), r"AsSchedule"), "#[AsSchedule]") for f in sched]
                          + [ev(f, None, "symfony/scheduler") for f in _composer_requires(ctx, "symfony/scheduler")]
                          + dep, alone(dep)))
    cmds = ctx.grep(php, r"#\[AsCommand|extends\s+Command\b")
    if cmds:
        roles.append(role("cli", "process", collapse(cmds), [ev(f, None, "console command (one-off)") for f in cmds[:5]]))
    return composer, roles


def nextcloud(ctx: Ctx):
    infos = [f for f in ctx.files if f.endswith("appinfo/info.xml") and "<nextcloud" in ctx.text(f)]
    server = "cron.php" in ctx.files and ("occ" in ctx.files or "console.php" in ctx.files)
    if not infos and not server:
        return None
    php = ctx.by_ext(".php")
    roles = []
    jobs = ctx.grep(php, r"extends\s+(\\?OCP\\BackgroundJob\\)?(TimedJob|QueuedJob|Job)\b")
    job_decl = []
    cmd_decl = []
    for f in infos:
        t = ctx.text(f)
        app_dir = f[: -len("appinfo/info.xml")].rstrip("/") or "."
        m = re.search(r"<id>\s*([\w\-]+)\s*</id>", t)
        app_id = m.group(1) if m else posixpath.basename(app_dir)
        roles.append(role(f"app:{app_id}", "switch", [app_dir], [ev(f, line_of(t, r"<id>"), "Nextcloud app (enable/disable)")]))
        for jm in re.finditer(r"<job>\s*([^<]+?)\s*</job>", t):
            job_decl.append(ev(f, t.count("\n", 0, jm.start()) + 1, f"background job {jm.group(1)}"))
        for cm in re.finditer(r"<command>\s*([^<]+?)\s*</command>", t):
            cmd_decl.append(ev(f, t.count("\n", 0, cm.start()) + 1, f"occ command {cm.group(1)}"))
    if server or jobs or job_decl:
        dep = ctx.deployed(r"cron\.php|occ\s+background-job|occ\s+background:cron")
        roles.append(role("cron", "process", (["cron.php"] if server else []) + collapse(jobs),
                          ([ev("cron.php", None, "cron entry")] if server else [])
                          + [ev(f, line_of(ctx.text(f), r"extends\s+"), "background job class") for f in jobs[:3]]
                          + job_decl[:3] + dep, alone(dep)))
    cmds = ctx.grep(php, r"use\s+Symfony\\Component\\Console\\Command\\Command|extends\s+(Base)?Command\b")
    if server or cmd_decl:
        roles.append(role("occ", "process", (["occ"] if "occ" in ctx.files else []) + collapse(cmds),
                          ([ev("occ", None, "occ CLI entry")] if "occ" in ctx.files else []) + cmd_decl[:3]))
    if server:
        entries = [f for f in ("index.php", "remote.php", "public.php", "status.php", "ocs/v1.php", "ocs/v2.php")
                   if f in ctx.files]
        roles += _web(ctx, entries, entries)
    evidence = (["cron.php"] + (["occ"] if "occ" in ctx.files else [])) if server else []
    return evidence + infos[:4], roles
