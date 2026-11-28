"""LCOM4 for TypeScript classes (Angular components, services, …): code-level drill-down evidence (ADR 0015).

Graph per class (deterministic):
  nodes   methods (incl. getters/setters and arrow-function fields) and fields
  edges   method → `this.x` it reads, writes or calls; field → `this.x` used in its initializer;
          members used together in one template expression (component template, see parse_html)
LCOM4 = number of connected components that contain at least one counted method.

Rules:
  - constructors are not counted (they wire everything and would hide splits); their parameter
    properties are fields
  - Angular lifecycle hooks (ngOnInit, ngOnDestroy, …) are counted like any method
  - stateless methods (no `this.` use, never called by another member, not used in the template) are
    excluded from the count and reported as `excluded_stateless`: pure helpers would otherwise each be
    a component of their own
  - a method used from the template is "used", not isolated: template expressions link it to the members
    it is used with; a template-used method that touches no member and shares no expression with another
    member is reported as `template_only` instead of becoming a component of its own
LCOM4 1 = one cohesive unit; ≥ 2 = disjoint groups (`groups` lists their method names).
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path


def lcom4(cls: dict, template_groups: list[list[str]] | None = None) -> dict:
    methods = {m["name"]: m for m in cls.get("methods", []) if m["name"] != "constructor"}
    fields = set(cls.get("fields", []))
    members = set(methods) | fields
    adj: dict[str, set[str]] = defaultdict(set)

    def link(a: str, b: str) -> None:
        if a != b:
            adj[a].add(b)
            adj[b].add(a)

    used_by_other: set[str] = set()
    for name, m in methods.items():
        for u in m.get("uses", []):
            if u in members:
                link(name, u)
                used_by_other.add(u)
    for f, uses in cls.get("field_uses", {}).items():
        for u in uses:
            if u in members:
                link(f, u)
                used_by_other.add(u)
    in_template: set[str] = set()
    for group in template_groups or []:
        g = [n for n in group if n in members]
        in_template |= set(g)
        for a, b in zip(g, g[1:]):
            link(a, b)

    counted = sorted(n for n, m in methods.items() if any(u in members for u in m.get("uses", []))
                     or n in used_by_other or (n in in_template and adj[n]))
    template_only = sorted(n for n in methods if n not in counted and n in in_template)
    excluded = sorted(set(methods) - set(counted) - set(template_only))
    seen, groups = set(), []
    for start in counted:
        if start in seen:
            continue
        comp, stack = set(), [start]
        while stack:
            n = stack.pop()
            if n in comp:
                continue
            comp.add(n)
            stack.extend(adj[n] - comp)
        seen |= comp
        groups.append(sorted(x for x in comp if x in methods and x in counted))
    groups = sorted((g for g in groups if g), key=lambda g: (-len(g), g))
    return {"components": len(groups), "groups": groups, "method_count": len(methods),
            "excluded_stateless": excluded, "template_only": template_only}


def build(m: dict, worktree: Path | None = None) -> dict[str, dict]:
    """LCOM4 per TS file id for every class with methods (components use their template expressions)."""
    out = {}
    for fid in sorted(m["ts_files"]):
        f = m["ts_files"][fid]
        classes = [t for t in f.get("types", []) if t.get("methods")]
        if not classes:
            continue
        tgroups = f.get("template_groups") or []
        per = {t["name"]: lcom4(t, tgroups if "Component" in t.get("annotations", []) else None) for t in classes}
        main = max(per.items(), key=lambda kv: (kv[1]["method_count"], kv[0]))
        out[fid] = {"class": main[0], **main[1], "template": f.get("template")}
    return out
