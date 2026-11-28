"""Architecture rules per repo (ADR 0018): which cross-module import is a boundary break.

One interface for every language: `compile(cfg)` returns a rule with `violates(src, tgt) -> bool` over two entity
records (Java class / PHP class / Ruby class / TS file), called only for imports that cross declared modules.
Rule kinds (repos.yaml › rules.kind):

  allowed_subpackages   Artemis (ArchUnit module-access rule): a class of another module may only be used through
                        its `allowed` subpackages (api, domain, dto). Sources in the root package are exempt (the
                        application shell).
  forbidden_namespace   Nextcloud: sources whose module matches one of `sources` (fnmatch) must not use targets whose
                        fully qualified name starts with one of `forbidden` (e.g. `OC\\`, the private server code;
                        a pattern ending in `\\` also matches the bare root name, the global class `OC`), except
                        targets starting with one of `except`.
  layers                Rails: each entity gets a layer from its file (`layers`: {name: [fnmatch globs]}); `forbidden`
                        lists [source layer, target layer] pairs; targets whose name or fqn is in `except` are
                        exempt (e.g. ApplicationController as the base class of every controller), and so is a
                        target that is the source's own superclass (`except_inheritance`, default true: inheriting
                        from a base controller is how Rails shares controller code).

A repo without rules has no boundary breaks. Facts only: a rule decides "break or not", never a severity.
"""

from __future__ import annotations

from fnmatch import fnmatch

ROOT_MODULE = "(root)"


class Rule:
    kind: str | None = None
    campaign = ("api", "Put {target} behind its api package")   # (id tag, title) of a campaign per target module

    def violates(self, src: dict, tgt: dict) -> bool:
        return False

    def describe(self) -> dict:
        return {"kind": self.kind}


class AllowedSubpackages(Rule):
    kind = "allowed_subpackages"

    def __init__(self, allowed: list[str]):
        self.allowed = set(allowed)

    def violates(self, src: dict, tgt: dict) -> bool:
        return (src.get("lang") == tgt.get("lang") == "java" and src["module"] != ROOT_MODULE
                and tgt.get("subpackage", "") not in self.allowed)

    def describe(self) -> dict:
        return {"kind": self.kind, "allowed": sorted(self.allowed)}


class ForbiddenNamespace(Rule):
    kind = "forbidden_namespace"
    campaign = ("ns", "Use the public API instead of {target}")

    def __init__(self, sources: list[str], forbidden: list[str], except_: list[str]):
        self.sources, self.forbidden, self.except_ = list(sources), list(forbidden), list(except_)

    def violates(self, src: dict, tgt: dict) -> bool:
        if not any(fnmatch(src["module"], p) for p in self.sources):
            return False
        fqn = tgt.get("fqn", "")
        # a pattern ending in `\` also matches the namespace's own root class (`OC\` covers the global class `\OC`)
        hit = any(fqn.startswith(p) or (p.endswith("\\") and fqn == p[:-1]) for p in self.forbidden)
        return hit and not any(fqn.startswith(p) for p in self.except_)

    def describe(self) -> dict:
        return {"kind": self.kind, "sources": self.sources, "forbidden": self.forbidden, "except": self.except_}


class Layers(Rule):
    kind = "layers"
    campaign = ("layer", "Stop layer-rule breaks into {target}")

    def __init__(self, layers: dict[str, list[str]], forbidden: list[list[str]], except_: list[str],
                 except_inheritance: bool = True):
        self.layers = {k: list(v) for k, v in sorted(layers.items())}
        self.forbidden = {tuple(p) for p in forbidden}
        self.except_ = set(except_)
        self.except_inheritance = except_inheritance

    def layer_of(self, ent: dict) -> str | None:
        f = ent.get("file", "")
        return next((name for name, globs in self.layers.items() if any(fnmatch(f, g) for g in globs)), None)

    def violates(self, src: dict, tgt: dict) -> bool:
        if tgt.get("name") in self.except_ or tgt.get("fqn") in self.except_:
            return False
        sup = src.get("superclass") or ""
        if self.except_inheritance and sup and sup.lstrip(":").split("::")[-1] == tgt.get("name"):
            return False
        return (self.layer_of(src), self.layer_of(tgt)) in self.forbidden

    def describe(self) -> dict:
        return {"kind": self.kind, "layers": self.layers, "forbidden": sorted(list(p) for p in self.forbidden),
                "except": sorted(self.except_), "except_inheritance": self.except_inheritance}


def compile(cfg: dict) -> Rule:
    r = cfg.get("rules") or {}
    kind = r.get("kind") or ("allowed_subpackages" if r.get("allowed") else None)
    if kind == "allowed_subpackages":
        return AllowedSubpackages(r.get("allowed", []))
    if kind == "forbidden_namespace":
        return ForbiddenNamespace(r.get("sources", ["*"]), r.get("forbidden", []), r.get("except", []))
    if kind == "layers":
        return Layers(r.get("layers", {}), r.get("forbidden", []), r.get("except", []),
                      r.get("except_inheritance", True))
    if kind is None:
        return Rule()
    raise SystemExit(f"unknown rules.kind {kind!r}")
