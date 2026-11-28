"""Ruby on Rails model (ADR 0018, Phase 5): Ruby classes/modules and Sprockets JS files as entities, declared
modules = Rails resources.

Entities. One record per Ruby file under the Zeitwerk roots (`app/<dir>`, `app/<dir>/concerns`, `lib`), in the
same shape as a Java class (id `c:<Const::Path>` of the file's primary type: the type whose Zeitwerk path is the
file, else its first class, else its first module). JS files under the asset root go into `ts_files`.

Edges (Ruby has no imports; gems are black boxes, only in-repo definitions resolve):
  - constant references (incl. superclasses and include/extend/prepend), resolved lexically: inside
    `Api::ChangesetsController`, `Foo` is tried as `Api::ChangesetsController::Foo`, `Api::Foo`, `Foo`, against
    the constants the repo defines. A name defined in several files resolves only to the file at its Zeitwerk path;
  - associations (belongs_to / has_one → camelize(name); has_many / habtm → camelize(singularize(name)); a
    string `class_name:` wins, `source:` replaces the name for `through:` associations; polymorphic ones have no
    static target and are counted, not resolved);
  - JS: Sprockets `//= require` / `require_tree` / `require_directory` directives (the asset pipeline's only
    static links; `import()` through runtime path tables is not resolvable).

Declared modules = resources, by a deterministic naming rule (conventions in code, repo specifics in
repos.yaml › ruby):
  1. anchors: every non-namespaced controller (`changesets_controller.rb` → `changesets`), every controller
     namespace folder that is not folded (`messages/…_controller.rb` → `messages`) and every view folder;
  2. a model joins the anchor with its singular name, else the longest anchor that is a `_`-prefix of its name
     (`changeset_tag` → `changesets`, `old_node_tag` → `old_nodes`), else it is a resource of its own
     (`community` → `communities`);
  3. a controller under a folded namespace (`fold_namespaces`, e.g. `api/`) joins the resource named by its first
     path part after the namespace (`api/changesets/uploads_controller.rb` → `changesets`) if that resource
     exists outside the namespace, else the namespace module (`api/versions_controller.rb` → `api`);
  4. any other app file (helpers, mailers, jobs, notifiers, validators, abilities, …) strips its layer suffix
     (`_helper`, `_mailer`, …) and joins a resource by exact name or longest `_`-prefix, else the shared module;
  5. `Application*` base classes and concerns go to the shared module (`application`): they are the
     application shell every resource builds on;
  6. `lib/<x>.rb` and `lib/<x>/…` form module `lib/<x>` when the folder `lib/<x>/` exists, else they join `lib`;
  7. JS files: the file stem, else a folder on its path (deepest first), names a resource (exact or `_`-prefix);
     otherwise top folder, a dotted family (`leaflet.map.js` → `leaflet`), or `(root)`.
Singular/plural use a small English rule plus repos.yaml › ruby.inflections (singular → plural irregulars).
"""

from __future__ import annotations

import posixpath
import re
from collections import Counter, defaultdict
from pathlib import Path

from . import deploy, parse_ruby
from .extract import extract_all

ROOT_MODULE = "(root)"
SPROCKETS = re.compile(r"^\s*(?://|\*|#)=\s*(require|require_tree|require_directory|require_self)\b\s*(\S*)")
JS_SUFFIXES = (".js", ".js.erb")


# ---- inflection ------------------------------------------------------------------------------------

def singularize(word: str, irregular: dict[str, str] | None = None) -> str:
    """Singular of the last `_` segment: entries → entry, searches → search, statuses → status, acls → acl."""
    inv = {v: k for k, v in (irregular or {}).items()}
    head, _, last = word.rpartition("_")
    if last in inv:
        s = inv[last]
    elif word in inv:
        return inv[word]
    elif last.endswith("ies") and len(last) > 3:
        s = last[:-3] + "y"
    elif last.endswith(("sses", "shes", "ches", "xes", "zes", "uses")):
        s = last[:-2]
    elif last.endswith(("ss", "us", "is")) or not last.endswith("s"):
        s = last
    else:
        s = last[:-1]
    return f"{head}_{s}" if head else s


def pluralize(word: str, irregular: dict[str, str] | None = None) -> str:
    irregular = irregular or {}
    if word in irregular:
        return irregular[word]
    head, _, last = word.rpartition("_")
    if last in irregular:
        p = irregular[last]
    elif re.search(r"[^aeiou]y$", last):
        p = last[:-1] + "ies"
    elif last.endswith(("s", "x", "z", "ch", "sh")):
        p = last + "es"
    else:
        p = last + "s"
    return f"{head}_{p}" if head else p


def camelize(word: str) -> str:
    return "".join(p[:1].upper() + p[1:] for p in word.split("_"))


def _prefix_match(key: str, anchors: set[str]) -> str | None:
    """The longest anchor that is `key` itself or a `_`-boundary prefix of it."""
    if key in anchors:
        return key
    parts = key.split("_")
    for i in range(len(parts) - 1, 0, -1):
        k = "_".join(parts[:i])
        if k in anchors:
            return k
    return None


# ---- declared modules (resources) ---------------------------------------------------------------------

def resource_modules(rb_files: list[str], js_files: list[str], view_dirs: list[str], rcfg: dict) -> dict[str, str]:
    """file → declared module name, by the naming rule in the module docstring. Deterministic."""
    irr = rcfg.get("inflections", {}) or {}
    fold = set(rcfg.get("fold_namespaces", []))
    shared = rcfg.get("shared_module", "application")
    js_root = rcfg.get("js_root", "app/assets/javascripts").rstrip("/")
    sing = lambda w: singularize(w, irr)
    display: dict[str, str] = {}     # resource key (singular) → module name

    def anchor(key: str, name: str):
        display.setdefault(key, name)

    def split_app(f: str):
        parts = f.split("/")
        return parts[1], parts[2:-1], parts[-1][:-3]          # layer dir, folders, stem

    out: dict[str, str] = {}
    ctrl, models, others, folded = [], [], [], []
    for f in rb_files:
        if f.startswith("lib/"):
            continue
        layer, folders, stem = split_app(f)
        if "concerns" in folders[:1] or stem == "application" or stem.startswith("application_") or \
                (not folders and stem == sing(layer) and layer != "models"):
            out[f] = shared                                     # Application*, concerns, ability.rb
        elif layer == "controllers":
            (folded if folders and folders[0] in fold else ctrl).append(f)
        elif layer == "models":
            models.append(f)
        else:
            others.append(f)
    # 1. anchors: controllers (namespace folder or stem) and view folders (non-namespaced controllers first)
    for f in sorted(ctrl, key=lambda f: (f.count("/"), f)):
        _, folders, stem = split_app(f)
        name = folders[0] if folders else re.sub(r"_controller$", "", stem)
        anchor(sing(name), name)
        out[f] = name
    for d in view_dirs:                                          # a mailer's views belong to the mailer's resource
        if d not in ("layouts", shared) and d not in fold:
            name = re.sub(r"_mailer$", "", d)
            anchor(sing(name), name if name == d else pluralize(sing(name), irr))
    anchors0 = set(display)
    # 2. models
    for f in models:
        _, folders, stem = split_app(f)
        key = sing(stem)
        hit = _prefix_match(key, anchors0)
        if hit is None:
            anchor(key, pluralize(key, irr))
            hit = key
        out[f] = display[hit]
    anchors1 = set(display)
    # 3. folded-namespace controllers (api/…)
    for f in folded:
        _, folders, stem = split_app(f)
        rest = folders[1:] + [re.sub(r"_controller$", "", stem)]
        key = sing(rest[0])
        out[f] = display[key] if key in anchors1 and key not in fold else folders[0]
    # 4. other layers: helpers, mailers, jobs, notifiers, validators, abilities, …
    for f in others:
        layer, folders, stem = split_app(f)
        name = folders[0] if folders else re.sub(rf"_{re.escape(sing(layer))}$", "", stem)
        hit = _prefix_match(sing(name), anchors1)
        out[f] = display[hit] if hit else shared
    # 6. lib
    lib_dirs = {f.split("/")[1] for f in rb_files if f.startswith("lib/") and f.count("/") >= 2}
    for f in rb_files:
        if f.startswith("lib/"):
            top = f.split("/")[1]
            top = top[:-3] if top.endswith(".rb") else top
            out[f] = f"lib/{top}" if top in lib_dirs else "lib"
    # 7. JS
    for f in js_files:
        rel = f[len(js_root) + 1:]
        parts = rel.split("/")
        stem = re.sub(r"(\.js)?(\.erb)?$", "", parts[-1])
        cands = [stem.replace("-", "_").replace(".", "_")] + list(reversed(parts[:-1]))
        hit = next((h for h in (_prefix_match(sing(c), anchors1) for c in cands) if h), None)
        if hit:
            out[f] = display[hit]
        elif len(parts) > 1:
            out[f] = parts[0]
        elif "." in stem:
            out[f] = stem.split(".")[0]
        else:
            out[f] = ROOT_MODULE
    return dict(sorted(out.items()))


# ---- Ruby entities and edges ----------------------------------------------------------------------------

def _roots(rb_files: list[str]) -> list[str]:
    """Zeitwerk roots: app/<dir>, app/<dir>/concerns, lib — longest first."""
    roots = {"lib"}
    for f in rb_files:
        p = f.split("/")
        if p[0] == "app" and len(p) > 2:
            roots.add(f"app/{p[1]}")
            if len(p) > 3 and p[2] == "concerns":
                roots.add(f"app/{p[1]}/concerns")
    return sorted(roots, key=lambda r: (-len(r), r))


def _zeitwerk_rel(f: str, roots: list[str]) -> str:
    r = next((r for r in roots if f.startswith(r + "/")), "")
    return f[len(r) + 1:] if r else f


def _norm(p: str) -> str:
    return p.replace("_", "").lower()


def build(cfg: dict, worktree: Path, files: list[str], np_globs: list[str]) -> dict:
    """Ruby classes + JS files with their edges and resolution stats (merged into model.build's output)."""
    rcfg = cfg.get("ruby") or {}
    irr = rcfg.get("inflections", {}) or {}
    src_roots = [r.rstrip("/") for r in rcfg.get("roots", ["app", "lib"])]
    js_root = rcfg.get("js_root", "app/assets/javascripts").rstrip("/")
    product = [f for f in files if not deploy.non_product(f, np_globs)]
    rb_files = [f for f in product if f.endswith(".rb") and any(f.startswith(r + "/") for r in src_roots)
                and not f.startswith(js_root + "/") and not f.startswith("app/views/")
                and not f.startswith("lib/tasks/")]
    js_files = [f for f in product if f.startswith(js_root + "/") and f.endswith(JS_SUFFIXES)]
    view_dirs = sorted({f.split("/")[2] for f in product if f.startswith("app/views/") and f.count("/") >= 3})
    modules = resource_modules(rb_files, js_files, view_dirs, rcfg)
    roots = _roots(rb_files)
    extracted = extract_all(worktree, sorted([(f, "ruby") for f in rb_files] + [(f, "js") for f in js_files]))

    # ---- entities
    classes: dict[str, dict] = {}
    defined: dict[str, set[str]] = defaultdict(set)      # constant → files defining it
    id_of_file: dict[str, str] = {}
    by_file: dict[str, dict] = {}
    for e in extracted:
        if e["lang"] != "ruby":
            continue
        f = e["path"]
        for t in e["types"]:
            defined[t["name"]].add(f)
        if not e["types"]:
            continue
        zrel = _norm(_zeitwerk_rel(f, roots)[:-3])
        primary = next((t for t in e["types"] if _norm(parse_ruby.const_to_relpath(t["name"])[:-3]) == zrel), None) \
            or next((t for t in e["types"] if t["kind"] == "class"), e["types"][0])
        cid = f"c:{primary['name']}"
        if cid in classes:                              # a reopened constant: keep ids unique and stable
            cid = f"c:{primary['name']}@{f}"
        layer = f.split("/")[1] if f.startswith("app/") else "lib"
        classes[cid] = {
            "id": cid, "fqn": primary["name"], "name": primary["name"].rsplit("::", 1)[-1], "file": f,
            "lang": "ruby", "module": modules[f], "subpackage": layer,
            "kind": primary["kind"], "annotations": primary["annotations"], "request_mapping": [],
            "profile": None, "decl": [primary["start"], primary["end"]], "superclass": primary["superclass"],
            "types": e["types"], "imports": e["imports"], "loc": e["loc"], "lines": e["lines"],
            "ccn_total": e["ccn_total"], "worst_fn": e["worst_fn"], "generated": e["generated"],
            "parse_error": e["errors"],
        }
        id_of_file[f] = cid
        by_file[f] = e

    def lookup(name: str, scope: str) -> str | None:
        """Lexical constant lookup → entity id; ambiguous names only via their Zeitwerk path."""
        if name.startswith("::"):
            cands = [name[2:]]
        else:
            parts = scope.split("::") if scope else []
            cands = ["::".join(parts[:i] + [name]) for i in range(len(parts), -1, -1)]
        # `GeoRecord::SCALE` (a constant inside a class) is a use of `GeoRecord`: shorten to the longest defined
        # prefix that keeps the referenced name's first segment
        cands = [x for c in cands for x in ["::".join(c.split("::")[:i]) for i in range(c.count("::") + 1, 0, -1)]
                 if x.count("::") >= c.count("::") - name.count("::")]
        for c in cands:
            fs = defined.get(c)
            if not fs:
                continue
            if len(fs) > 1:
                want = parse_ruby.const_to_relpath(c)
                fs = {f for f in fs if _zeitwerk_rel(f, roots) == want}
                if len(fs) != 1:
                    return None
            return id_of_file.get(next(iter(fs)))
        return None

    def scope_at(e: dict, line: int) -> str:
        inner = [t for t in e["types"] if t["start"] <= line <= t["end"]]
        return min(inner, key=lambda t: (t["end"] - t["start"], t["name"]))["name"] if inner else ""

    class_edges: dict[tuple[str, str], int] = {}
    stats = Counter()
    unresolved = Counter()

    def add(src: str, tgt: str | None, line: int):
        if tgt and tgt != src and ((src, tgt) not in class_edges or line < class_edges[(src, tgt)]):
            class_edges[(src, tgt)] = line

    for f in sorted(by_file):
        e, cid = by_file[f], id_of_file[f]
        for r in e["const_refs"]:
            stats["const_refs"] += 1
            tgt = lookup(r["name"], scope_at(e, r["line"]))
            if tgt:
                stats["const_refs_resolved"] += 1
            else:
                unresolved[r["name"].split("::")[0]] += 1
            add(cid, tgt, r["line"])
        for t in e["types"]:
            for a in t.get("associations", []):
                stats["associations"] += 1
                if a.get("polymorphic") is True:
                    stats["associations_polymorphic"] += 1
                    continue
                cname = a.get("class_name")
                if cname is None and "class_name" in a:
                    continue                            # dynamic class_name: no static target
                if not isinstance(cname, str):
                    base = a.get("source") if isinstance(a.get("source"), str) else a.get("name")
                    if not base:
                        continue
                    many = a["macro"] in ("has_many", "has_and_belongs_to_many")
                    cname = camelize(singularize(base, irr) if many else base)
                tgt = lookup(cname, t["name"])
                if tgt:
                    stats["associations_resolved"] += 1
                add(cid, tgt, a["line"])

    # ---- JS files (Sprockets)
    ts_files: dict[str, dict] = {}
    ts_edges: dict[tuple[str, str], int] = {}
    js_set = set(js_files)
    for e in extracted:
        if e["lang"] != "js":
            continue
        f = e["path"]
        fid = f"f:{f}"
        primary = e["types"][0] if e["types"] else None
        ts_files[fid] = {
            "id": fid, "fqn": f[len(js_root) + 1:], "name": posixpath.basename(f), "file": f, "lang": "js",
            "module": modules[f], "root": js_root, "subpackage": "", "kind": "file",
            "annotations": primary["annotations"] if primary else [], "request_mapping": [],
            "decl": [1, min(e["lines"], 40)], "types": e["types"], "functions": e["functions"],
            "imports": e["imports"], "decls": e.get("decls", []), "loc": e["loc"], "lines": e["lines"],
            "ccn_total": e["ccn_total"], "worst_fn": e["worst_fn"], "generated": e["generated"],
            "parse_error": e["errors"],
        }

    def js_target(name: str, base: str) -> list[str]:
        p = posixpath.normpath(posixpath.join(base, name))
        return [c for c in (p, p + ".js", p + ".js.erb", p + "/index.js") if c in js_set][:1]

    for fid in sorted(ts_files):
        f = ts_files[fid]["file"]
        for i, line in enumerate(deploy.read(worktree, f).splitlines()[:80], 1):
            mm = SPROCKETS.match(line)
            if not mm or mm.group(1) == "require_self":
                continue
            stats["js_directives"] += 1
            kind, arg = mm.groups()
            if kind == "require":
                tgts = js_target(arg, posixpath.dirname(f) if arg.startswith(".") else js_root)
            else:
                d = posixpath.normpath(posixpath.join(posixpath.dirname(f), arg))
                tgts = sorted(x for x in js_set if x.startswith(d + "/") and
                              (kind == "require_tree" or posixpath.dirname(x) == d))
            if tgts:
                stats["js_directives_resolved"] += 1
            for t in tgts:
                tid = f"f:{t}"
                if tid != fid and (fid, tid) not in ts_edges:
                    ts_edges[(fid, tid)] = i
        for imp in ts_files[fid]["imports"]:
            stats["js_imports"] += 1
            if imp["name"].startswith("."):
                tgt = js_target(imp["name"], posixpath.dirname(f))
                if tgt:
                    stats["js_imports_resolved"] += 1
                    if f"f:{tgt[0]}" != fid:
                        ts_edges.setdefault((fid, f"f:{tgt[0]}"), imp["line"])

    return {
        "classes": dict(sorted(classes.items())), "class_edges": dict(sorted(class_edges.items())),
        "ts_files": dict(sorted(ts_files.items())), "ts_edges": dict(sorted(ts_edges.items())),
        "stats": {**dict(sorted(stats.items())), "ruby_files": len(rb_files), "ruby_entities": len(classes),
                  "js_files": len(ts_files),
                  "unresolved_top": [[k, v] for k, v in sorted(unresolved.items(), key=lambda t: (-t[1], t[0]))[:15]]},
        "files_parsed": len(extracted), "parse_errors": sum(1 for e in extracted if e["errors"]),
    }


def coverage(stats: dict) -> dict:
    """Resolution facts for analysis.json › parse_coverage.ruby. Unresolved constants are mostly gems and the
    standard library (black boxes); `unresolved_top` lists the most frequent first segments as evidence."""
    rate = lambda a, b: round(stats.get(a, 0) / stats[b], 4) if stats.get(b) else 1.0
    return {**stats, "const_refs_resolved_share": rate("const_refs_resolved", "const_refs"),
            "associations_resolved_share": rate("associations_resolved", "associations"),
            "js_directives_resolved_share": rate("js_directives_resolved", "js_directives")}


def merge(out: dict, cfg: dict, worktree: Path, np_globs: list[str]) -> None:
    """Hook for model.build: add the Ruby/JS entities and edges to its output (in place)."""
    rb = build(cfg, worktree, out["files"], np_globs)
    for k in ("classes", "class_edges", "ts_files", "ts_edges"):
        out[k] = dict(sorted({**out[k], **rb[k]}.items()))
    out["ruby"] = rb["stats"]
    out["files_parsed"] += rb["files_parsed"]
    out["parse_errors"] += rb["parse_errors"]
    out["extracted_counts"] = {**out["extracted_counts"], "ruby": rb["stats"]["ruby_entities"],
                               "js": rb["stats"]["js_files"]}
