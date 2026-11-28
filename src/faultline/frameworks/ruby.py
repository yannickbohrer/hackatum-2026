"""Rails: web (config.ru), Procfile process types, Sidekiq / Active Job backends, cron (whenever), rake tasks."""

from __future__ import annotations

import re

from ._common import Ctx, alone, ev, line_of, role

JOB_BACKENDS = ("sidekiq", "delayed_job", "good_job", "solid_queue", "resque", "que", "sneakers")
LAUNCH = {   # role name -> regex on a launch command
    "web": r"\b(rails\s+s(erver)?|puma|unicorn|passenger|thin|falcon)\b",
    "sidekiq": r"\bsidekiq\b",
    "delayed_job": r"jobs:work|delayed_job|\bscript/delayed_job\b",
    "good_job": r"\bgood_job\b",
    "solid_queue": r"solid_queue|jobs:start|bin/jobs",
    "resque": r"\bresque\b",
    "cron": r"\bwhenever\b|\bcrond?\b",
}


def rails(ctx: Ctx):
    gemfiles = [f for f in ctx.by_name("Gemfile") if re.search(r"""^\s*gem\s+["']rails["']""", ctx.text(f), re.M)]
    app = [f for f in ctx.by_name("application.rb") if f.endswith("config/application.rb")
           and "Rails::Application" in ctx.text(f)]
    if not gemfiles and not app:
        return None
    gem_text = "\n".join(ctx.text(f) for f in gemfiles)
    rb = ctx.by_ext(".rb")
    roles = []
    ru = ctx.by_name("config.ru")
    if ru:
        controllers = sorted({"app/controllers"} & {f.rsplit("/", 1)[0] for f in rb if f.startswith("app/controllers/")})
        dep = ctx.deployed(LAUNCH["web"])
        roles.append(role("web", "process", controllers or ru, [ev(f, None, "Rack entry") for f in ru] + dep, alone(dep)))
    jobs = [f for f in rb if f.startswith("app/jobs/") or "/app/jobs/" in f]
    adapter = None
    for f in [x for x in rb if "/config/" in "/" + x]:
        m = re.search(r"queue_adapter\s*=\s*:(\w+)", ctx.text(f))
        if m:
            adapter = (m.group(1), f, line_of(ctx.text(f), r"queue_adapter"))
            break
    for backend in JOB_BACKENDS:
        gem = re.search(rf"""^\s*gem\s+["']{backend}(_active_record|-rails)?["']""", gem_text, re.M)
        uses_adapter = adapter is not None and adapter[0] == backend
        workers = ctx.grep(rb, rf"include\s+Sidekiq::(Job|Worker)") if backend == "sidekiq" else []
        if not (gem or uses_adapter or workers):
            continue
        dep = ctx.deployed(LAUNCH.get(backend, rf"\b{backend}\b"))
        evidence = [ev(f, None, f"gem {backend}") for f in gemfiles if gem]
        if uses_adapter:
            evidence.append(ev(adapter[1], adapter[2], f"active_job.queue_adapter = :{backend}"))
        evidence += [ev(f, line_of(ctx.text(f), r"include\s+Sidekiq"), "Sidekiq job") for f in workers[:3]]
        roles.append(role(backend, "process", sorted({f.rsplit("/", 1)[0] for f in workers + jobs}) or ["app/jobs"],
                          evidence + dep, alone(dep)))
    if adapter is not None and adapter[0] in ("async", "inline"):
        roles.append(role("active_job", "switch", sorted({f.rsplit("/", 1)[0] for f in jobs}),
                          [ev(adapter[1], adapter[2], f"active_job.queue_adapter = :{adapter[0]} (in-process)")]))
    sched = [f for f in rb if f.endswith("config/schedule.rb")]
    if sched or re.search(r"""^\s*gem\s+["']whenever["']""", gem_text, re.M):
        dep = ctx.deployed(LAUNCH["cron"])
        roles.append(role("cron", "process", sched or ["config/schedule.rb"],
                          [ev(f, None, "whenever schedule") for f in sched] + dep, alone(dep)))
    rake = [f for f in ctx.by_ext(".rake") if "lib/tasks/" in f]
    if rake:
        roles.append(role("cli", "process", sorted({f.rsplit("/", 1)[0] for f in rake}),
                          [ev(f, None, "rake task (one-off)") for f in rake[:5]]))
    # Procfile process types not matched to a known backend become roles of their own
    for f, n, cmd in ctx.deploy_lines():
        if not f.lower().rsplit("/", 1)[-1].startswith("procfile"):
            continue
        name, _, command = cmd.partition(":")
        name = name.strip()
        known = next((r for r, rx in LAUNCH.items() if re.search(rx, command)), None)
        if known is None and name not in ("release",):
            roles.append(role(name, "process", [], [ev(f, n, f"Procfile: {cmd[:120]}")], True))
    return gemfiles + app, roles
