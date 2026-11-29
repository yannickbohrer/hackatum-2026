"""PHP classes for the model (ADR 0018): classes / interfaces / traits / enums, their declared modules and the
class → class dependency edges.

Declared modules come from repos.yaml › php.modules: an ordered list of path rules, first match wins.

  {match: "apps/*", module: "apps/{id}", id_xml: "appinfo/info.xml"}
  {match: "lib/private/*", module: "lib/private/{1}"}
  {match: "lib/private", module: "lib/private"}

`match` is a directory pattern whose `*` matches exactly one path segment; a file matches when it lies inside
that directory (at any depth). `{1}`, `{2}` … are the captured segments. `{id}` is the `<id>` element of the
XML file `id_xml` inside the matched directory (Nextcloud's appinfo/info.xml), falling back to the last captured
segment (the folder name). A file that matches no rule has no module and is not modelled.

Edges: a class depends on another in-repo class when it names it, either in a `use` statement or in code (type
hints, extends/implements, `new X`, `X::m()`, attributes, instanceof, catch). Names resolve by PHP's rules:
fully qualified (`\\A\\B`), through the file's `use` aliases, else relative to the file's namespace. PHP class
names are case-insensitive, so the lookup is too. Targets outside the repo (vendor / 3rdparty, PHP builtins)
are black boxes and get no edge. The edge's line is the first line naming the target (usually its `use` line).
"""

from __future__ import annotations

import posixpath
import re
from collections import Counter
from pathlib import Path

from . import deploy
from .extract import extract_all

_ID_RE = re.compile(r"<id>\s*([^<\s]+)\s*</id>")
_FIELD = re.compile(r"\{(\w+)\}")


def compile_modules(spec: list[dict]) -> list[dict]:
    return [{"segs": r["match"].strip("/").split("/"), "module": r["module"], "id_xml": r.get("id_xml")}
            for r in spec or []]


class ModuleResolver:
    """Path → declared module, from the ordered rules (cached per matched directory)."""

    def __init__(self, spec: list[dict], worktree: Path):
        self.rules, self.worktree, self._ids = compile_modules(spec), worktree, {}

    def __call__(self, path: str) -> str | None:
        parts = path.split("/")
        for r in self.rules:
            segs = r["segs"]
            if len(parts) <= len(segs) or not all(s == "*" or s == p for s, p in zip(segs, parts)):
                continue
            caps = [p for s, p in zip(segs, parts) if s == "*"]
            vals = {str(i + 1): c for i, c in enumerate(caps)}
            if "{id}" in r["module"]:
                vals["id"] = self._id("/".join(parts[:len(segs)]), r["id_xml"], caps[-1] if caps else "")
            return _FIELD.sub(lambda mm: vals[mm.group(1)], r["module"])
        return None

    def _id(self, d: str, id_xml: str | None, fallback: str) -> str:
        key = (d, id_xml)
        if key not in self._ids:
            m = _ID_RE.search(deploy.read(self.worktree, posixpath.join(d, id_xml))) if id_xml else None
            self._ids[key] = m.group(1) if m else fallback
        return self._ids[key]


def under(path: str, roots: list[str]) -> bool:
    return any(path.startswith(r.rstrip("/") + "/") for r in roots)


def _resolve_name(raw: str, ns: str, aliases: dict[str, str]) -> str:
    """PHP name resolution for class names (no global fallback for classes)."""
    if raw.startswith("\\"):
        return raw[1:]
    if raw.lower().startswith("namespace\\"):
        return f"{ns}\\{raw[10:]}" if ns else raw[10:]
    head, _, rest = raw.partition("\\")
    hit = aliases.get(head.lower())
    if hit:
        return f"{hit}\\{rest}" if rest else hit
    return f"{ns}\\{raw}" if ns else raw


def build(cfg: dict, worktree: Path, files: list[str], np_globs: list[str]) -> dict:
    """PHP part of the model: {"classes", "class_edges", "stats"} in model.build's record shapes."""
    pcfg = cfg["php"]
    module_of = ModuleResolver(pcfg.get("modules", []), worktree)
    roots = pcfg.get("roots", ["."])
    todo = []
    for f in files:
        if f.endswith(".php") and (roots == ["."] or under(f, roots)) and not deploy.non_product(f, np_globs):
            mod = module_of(f)
            if mod is not None:
                todo.append((f, "php"))
    extracted = extract_all(worktree, sorted(todo))

    classes: dict[str, dict] = {}
    by_lower: dict[str, str] = {}          # lower-case fqn of every type → class id of its file's record
    refs_of: dict[str, list] = {}
    no_types = 0
    for e in extracted:
        if not e["types"]:
            no_types += 1                  # scripts, templates, routes.php, function files: not entities
            continue
        stem = posixpath.basename(e["path"])[:-4]
        primary = next((t for t in e["types"] if t["name"] == stem), e["types"][0])
        ns = primary["namespace"]
        fqn = f"{ns}\\{primary['name']}" if ns else primary["name"]
        cid = f"c:{fqn}"
        if cid in classes:                 # same fqn twice (e.g. polyfills): keep the first file (sorted order)
            continue
        classes[cid] = {
            "id": cid, "fqn": fqn, "name": primary["name"], "file": e["path"], "lang": "php",
            "module": module_of(e["path"]), "subpackage": "", "namespace": ns,
            "kind": primary["kind"], "annotations": primary["annotations"],
            "request_mapping": primary["request_mapping"], "profile": None,
            "decl": [primary["start"], primary["end"]],
            "types": e["types"], "imports": e["imports"], "loc": e["loc"], "lines": e["lines"],
            "ccn_total": e["ccn_total"], "worst_fn": e["worst_fn"], "generated": e["generated"],
            "parse_error": e["errors"],
        }
        refs_of[cid] = e.get("refs", [])
        for t in e["types"]:
            tf = f"{t['namespace']}\\{t['name']}" if t["namespace"] else t["name"]
            by_lower.setdefault(tf.lower(), cid)

    # subpackage = the namespace segment below the module's common namespace (e.g. OCA\Files\Controller → Controller)
    mod_ns: dict[str, list[str]] = {}
    for cid in sorted(classes):
        c = classes[cid]
        segs = c["namespace"].split("\\") if c["namespace"] else []
        cur = mod_ns.get(c["module"])
        if cur is None:
            mod_ns[c["module"]] = segs
        else:
            k = 0
            while k < min(len(cur), len(segs)) and cur[k] == segs[k]:
                k += 1
            mod_ns[c["module"]] = cur[:k]
    for c in classes.values():
        segs = c["namespace"].split("\\") if c["namespace"] else []
        base = mod_ns[c["module"]]
        c["subpackage"] = segs[len(base)] if len(segs) > len(base) else ""

    tops = sorted({c["fqn"].split("\\")[0] for c in classes.values() if "\\" in c["fqn"]})
    top_set = {t.lower() for t in tops}
    stats = Counter()
    class_edges: dict[tuple[str, str], int] = {}
    for cid in sorted(classes):
        c = classes[cid]
        ns = c["namespace"]
        aliases: dict[str, str] = {}
        cand: dict[str, int] = {}
        for imp in c["imports"]:
            if imp["kind"] != "use":
                continue
            name = imp["name"]
            aliases[(imp["alias"] or name.split("\\")[-1]).lower()] = name
            if name.split("\\")[0].lower() not in top_set:
                continue                   # external library / PHP builtin: a black box
            stats["use_internal"] += 1
            tgt = by_lower.get(name.lower())
            if tgt is None:
                continue                   # a namespace alias (`use OCP\AppFramework\Http;`) or a missing class
            stats["use_resolved"] += 1
            if tgt != cid and (tgt not in cand or imp["line"] < cand[tgt]):
                cand[tgt] = imp["line"]
        for raw, line in refs_of[cid]:
            fqn = _resolve_name(raw, ns, aliases)
            tgt = by_lower.get(fqn.lower())
            internal = fqn.split("\\")[0].lower() in top_set if "\\" in fqn else tgt is not None
            stats["refs_internal"] += internal
            if tgt is None:
                continue
            stats["refs_resolved"] += 1
            if tgt != cid and (tgt not in cand or line < cand[tgt]):
                cand[tgt] = line
        for tgt in sorted(cand):
            class_edges[(cid, tgt)] = cand[tgt]

    # Also resolve static require/require_once/include/include_once paths for procedural PHP (e.g. WordPress)
    by_file = {c["file"]: cid for cid, c in classes.items()}
    req_re = re.compile(r"""\b(?:require|include)(?:_once)?\s*\(?\s*(?:(?:__DIR__|ABSPATH|WPINC)\s*\.\s*)?['"]([^'"]+\.php)['"]""")
    for cid in sorted(classes):
        c = classes[cid]
        text = deploy.read(worktree, c["file"])
        base = posixpath.dirname(c["file"])
        for m in req_re.finditer(text):
            raw_p = m.group(1).lstrip("/")
            cand_paths = [posixpath.normpath(posixpath.join(base, raw_p)), raw_p, f"wp-includes/{raw_p}"]
            tgt = next((by_file[cp] for cp in cand_paths if cp in by_file), None)
            if tgt and tgt != cid and (cid, tgt) not in class_edges:
                class_edges[(cid, tgt)] = text[: m.start()].count("\n") + 1

    return {"classes": classes, "class_edges": dict(sorted(class_edges.items())),
            "stats": {"files": len(extracted), "files_without_types": no_types, "classes": len(classes),
                      "namespaces": tops, "internal": stats["use_internal"], "resolved": stats["use_resolved"],
                      "refs_internal": stats["refs_internal"], "refs_resolved": stats["refs_resolved"],
                      "parse_errors": sum(1 for e in extracted if e["errors"])}}
