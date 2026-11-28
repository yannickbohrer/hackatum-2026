"""Framework verification readers (ADR 0013, plan step 7).

They only VERIFY runtime-role claims made by the generic signals; they are never the sole
evidence for a role. Each reader recognises one framework from the pinned tree (files are
read, never executed) and lists the roles the framework itself defines:

  process  a separately running process type (Rails Procfile worker, Celery worker, Laravel
           queue worker, a Spring profile deployed without the main profile, a Go cmd/*, …)
  switch   a framework mechanism that only toggles features inside one process (a Spring
           profile always deployed together with the main one, a Nextcloud app, …)

detect(worktree, files) -> [{"framework", "evidence", "roles"}], sorted, byte-stable.
"""

from __future__ import annotations

from pathlib import Path

from ._common import Ctx
from . import dotnet, golang, jvm, node, php, python_fw, ruby

READERS = (
    ("django", python_fw.django),
    ("dotnet", dotnet.dotnet),
    ("express", node.express),
    ("go", golang.go),
    ("ktor", jvm.ktor),
    ("laravel", php.laravel),
    ("micronaut", jvm.micronaut),
    ("nestjs", node.nestjs),
    ("nextcloud", php.nextcloud),
    ("quarkus", jvm.quarkus),
    ("rails", ruby.rails),
    ("spring", jvm.spring),
    ("symfony", php.symfony),
)


def detect(worktree: Path, files: list[str]) -> list[dict]:
    ctx = Ctx(Path(worktree), sorted(files))
    out = []
    for name, reader in READERS:
        res = reader(ctx)
        if res is None:
            continue
        evidence, roles = res
        out.append({"framework": name, "evidence": sorted(set(evidence))[:5],
                    "roles": _merge_roles(roles)})
    return sorted(out, key=lambda d: d["framework"])


_ALONE_RANK = {True: 2, False: 1, None: 0}


def _merge_roles(roles: list[dict]) -> list[dict]:
    """One entry per role name: union of code and evidence, 'process' wins, True > False > None."""
    by_name: dict[str, dict] = {}
    for r in roles:
        cur = by_name.get(r["name"])
        if cur is None:
            by_name[r["name"]] = {**r, "code": list(r["code"]), "evidence": list(r["evidence"])}
            continue
        cur["code"] += r["code"]
        cur["evidence"] += r["evidence"]
        if r["kind"] == "process":
            cur["kind"] = "process"
        if _ALONE_RANK[r["deployed_alone"]] > _ALONE_RANK[cur["deployed_alone"]]:
            cur["deployed_alone"] = r["deployed_alone"]
    out = []
    for name in sorted(by_name):
        r = by_name[name]
        ev = {(e["file"], e["line"] or 0, e["detail"]): e for e in r["evidence"]}
        out.append({"name": name, "kind": r["kind"], "code": sorted(set(r["code"])),
                    "evidence": [ev[k] for k in sorted(ev)], "deployed_alone": r["deployed_alone"]})
    return out
