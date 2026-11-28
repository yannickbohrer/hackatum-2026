"""Django (+ Celery): web process, celery worker/beat, management commands, settings variants."""

from __future__ import annotations

import posixpath
import re

from ._common import Ctx, alone, collapse, ev, line_of, role


def django(ctx: Ctx):
    py = ctx.by_ext(".py")
    manage = [f for f in ctx.by_name("manage.py") if "django" in ctx.text(f)]
    settings = [f for f in py if "INSTALLED_APPS" in ctx.text(f)]
    deps = [f for f in ctx.by_name("requirements.txt", "pyproject.toml", "setup.py", "setup.cfg", "Pipfile")
            if re.search(r"(?im)^\s*[\"']?django\b", ctx.text(f)) or re.search(r"[\"']django[>=<~\"' ]", ctx.text(f))]
    if not manage and not settings:
        return None
    roles = []
    entry = [f for f in py if posixpath.basename(f) in ("wsgi.py", "asgi.py")]
    if entry:
        dep = ctx.deployed(r"gunicorn|uvicorn|daphne|hypercorn|uwsgi|manage\.py\s+runserver")
        roles.append(role("web", "process", collapse(entry),
                          [ev(f, line_of(ctx.text(f), r"get_(w|a)sgi_application|application\s*="), "WSGI/ASGI entry")
                           for f in entry] + dep, alone(dep)))
    celery_app = [f for f in py if re.search(r"\bCelery\s*\(", ctx.text(f))]
    if celery_app:
        tasks = ctx.grep(py, r"@(shared_task|\w+\.task)\b")
        dep = ctx.deployed(r"celery\b.*\bworker\b")
        roles.append(role("celery-worker", "process", collapse(tasks or celery_app),
                          [ev(f, line_of(ctx.text(f), r"\bCelery\s*\("), "Celery app") for f in celery_app]
                          + [ev(f, line_of(ctx.text(f), r"@(shared_task|\w+\.task)"), "task") for f in tasks[:3]] + dep,
                          alone(dep)))
        beat_src = ctx.grep(py, r"beat_schedule|CELERY_BEAT_SCHEDULE|django_celery_beat")
        beat_dep = ctx.deployed(r"celery\b.*\bbeat\b")
        if beat_src or beat_dep:
            roles.append(role("celery-beat", "process", collapse(beat_src or celery_app),
                              [ev(f, line_of(ctx.text(f), r"beat_schedule|CELERY_BEAT_SCHEDULE|django_celery_beat"),
                                  "beat schedule") for f in beat_src] + beat_dep, alone(beat_dep)))
    cmds = [f for f in py if "/management/commands/" in f and not f.endswith("__init__.py")]
    if cmds:
        roles.append(role("cli", "process", collapse(cmds),
                          [ev(f, line_of(ctx.text(f), r"class\s+Command"), "management command (one-off)")
                           for f in cmds[:5]]))
    for f in py:
        d, base = posixpath.split(f)
        if posixpath.basename(d) == "settings" and base not in ("__init__.py", "base.py", "common.py", "defaults.py"):
            roles.append(role(f"settings:{base[:-3]}", "switch", [f], [ev(f, None, "settings module")]))
    return manage + settings[:2] + deps, roles
