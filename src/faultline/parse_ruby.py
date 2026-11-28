"""Ruby extraction with tree-sitter: modules, classes, requires, mixins, Rails macros, constants."""

from __future__ import annotations

import posixpath
import re

import tree_sitter_ruby as tsr
from tree_sitter import Language, Parser

_LANG = Language(tsr.language())
_parser: Parser | None = None

MIXIN_METHODS = {"include", "extend", "prepend"}
ASSOCIATIONS = {"belongs_to", "has_many", "has_one", "has_and_belongs_to_many"}
ASSOCIATION_OPTIONS = {"class_name", "through", "source", "polymorphic"}
ATTR_METHODS = {"attr_accessor", "attr_reader", "attr_writer"}
RAILS_MACROS = {
    "belongs_to", "has_many", "has_one", "has_and_belongs_to_many",
    "before_action", "after_action", "around_action", "skip_before_action",
    "validates", "validate", "scope", "delegate",
    "before_save", "after_save", "before_create", "after_create",
    "before_validation", "after_commit",
}


def _text(src: bytes, node) -> str:
    return src[node.start_byte:node.end_byte].decode("utf-8", "replace")


def _string_value(src: bytes, node) -> str | None:
    if node is None:
        return None
    if node.type == "string":
        if any(c.type == "interpolation" for c in node.children):
            return None
        return "".join(_text(src, c) for c in node.children if c.type == "string_content")
    if node.type == "simple_symbol":
        return _text(src, node).lstrip(":")
    return None


def _const_name(src: bytes, node) -> str | None:
    if node is None:
        return None
    if node.type in ("constant", "scope_resolution"):
        return _text(src, node).lstrip(":")
    return None


def _collect_const_refs(src: bytes, root, excluded_ids: set[int]) -> list[dict]:
    """Collect constant references (`User`, `Api::Notes::Service`) for Zeitwerk dependency resolution."""
    refs: list[dict] = []
    seen: set[tuple[int, str]] = set()
    stack = [root]
    while stack:
        node = stack.pop()
        if node.id in excluded_ids:
            continue
        if node.type == "scope_resolution":
            name = _const_name(src, node)
            if name:
                key = (node.start_point[0] + 1, name)
                if key not in seen:
                    seen.add(key)
                    refs.append({"name": name, "line": key[0]})
            # Do not descend into children of scope_resolution (avoid duplicating sub-parts)
            continue
        if node.type == "constant":
            name = _text(src, node)
            key = (node.start_point[0] + 1, name)
            if key not in seen:
                seen.add(key)
                refs.append({"name": name, "line": key[0]})
            continue
        stack.extend(reversed(node.children))
    refs.sort(key=lambda r: (r["line"], r["name"]))
    return refs


def parse(src: bytes) -> dict:
    global _parser
    if _parser is None:
        _parser = Parser(_LANG)
    tree = _parser.parse(src)
    root = tree.root_node

    out: dict = {
        "package": "",
        "imports": [],
        "types": [],
        "functions": [],
        "const_refs": [],
        "errors": root.has_error,
    }
    excluded_const_ids: set[int] = set()

    def handle_call(call_node, current_type: dict | None) -> None:
        if call_node.child_by_field_name("receiver") is not None:
            return
        method_node = call_node.child_by_field_name("method")
        if method_node is None:
            return
        mname = _text(src, method_node)
        args_node = call_node.child_by_field_name("arguments")
        args = [c for c in args_node.children if c.is_named] if args_node is not None else []
        line = call_node.start_point[0] + 1

        if mname in ("require", "require_relative"):
            if args:
                spec = _string_value(src, args[0])
                if spec is not None:
                    out["imports"].append({"name": spec, "kind": mname, "line": line})
        elif mname == "autoload":
            if len(args) >= 2:
                spec = _string_value(src, args[1])
                if spec is not None:
                    out["imports"].append({"name": spec, "kind": "autoload", "line": line})
        elif mname in MIXIN_METHODS and current_type is not None:
            for a in args:
                cname = _const_name(src, a)
                if cname:
                    current_type["mixins"].append(cname)
                    out["imports"].append({"name": cname, "kind": mname, "line": line})
        elif mname in ATTR_METHODS and current_type is not None:
            for a in args:
                fname = _string_value(src, a)
                if fname:
                    current_type["fields"].append(fname)
        elif mname in RAILS_MACROS and current_type is not None:
            current_type["annotations"].append(mname)
            if mname in ASSOCIATIONS and args:
                assoc = {"macro": mname, "name": _string_value(src, args[0]), "line": line}
                for a in args[1:]:
                    if a.type != "pair":
                        continue
                    key = a.child_by_field_name("key")
                    kname = _text(src, key).lstrip(":").rstrip(":") if key is not None else ""
                    if kname in ASSOCIATION_OPTIONS:
                        val = a.child_by_field_name("value")
                        assoc[kname] = (_string_value(src, val) if val is not None and val.type != "true"
                                        else True) if val is not None else None
                current_type["associations"].append(assoc)

    def walk(nodes, scope: list[str], current_type: dict | None) -> None:
        for node in nodes:
            if node.type in ("class", "module"):
                name_node = node.child_by_field_name("name")
                raw_name = _const_name(src, name_node) or ""
                if name_node is not None:
                    excluded_const_ids.add(name_node.id)
                qual = "::".join(scope + [raw_name]) if scope and raw_name else raw_name
                super_name = ""
                if node.type == "class":
                    sup = node.child_by_field_name("superclass")
                    if sup is not None:
                        sup_const = next((c for c in sup.children if c.type in ("constant", "scope_resolution")), None)
                        super_name = _const_name(src, sup_const) or ""
                    if not out["package"] and "::" in qual:
                        out["package"] = qual.rsplit("::", 1)[0]
                elif not out["package"] and qual:
                    out["package"] = qual

                trec = {
                    "name": qual,
                    "kind": node.type,
                    "superclass": super_name,
                    "mixins": [],
                    "annotations": [],
                    "request_mapping": [],
                    "start": node.start_point[0] + 1,
                    "end": node.end_point[0] + 1,
                    "methods": [],
                    "fields": [],
                    "associations": [],
                }
                out["types"].append(trec)
                body = node.child_by_field_name("body")
                if body is not None:
                    walk(body.children, scope + ([raw_name] if raw_name else []), trec)
                trec["annotations"] = sorted(set(trec["annotations"]))
            elif node.type == "method":
                mname_node = node.child_by_field_name("name")
                mname = _text(src, mname_node) if mname_node is not None else ""
                rec = {"name": mname, "start": node.start_point[0] + 1, "end": node.end_point[0] + 1}
                if current_type is not None:
                    current_type["methods"].append(rec)
                else:
                    out["functions"].append(rec)
            elif node.type == "singleton_method":
                mname_node = node.child_by_field_name("name")
                mname = "self." + (_text(src, mname_node) if mname_node is not None else "")
                rec = {"name": mname, "start": node.start_point[0] + 1, "end": node.end_point[0] + 1}
                if current_type is not None:
                    current_type["methods"].append(rec)
                else:
                    out["functions"].append(rec)
            elif node.type == "call":
                handle_call(node, current_type)

    walk(root.children, [], None)
    out["imports"].sort(key=lambda i: (i["line"], i["name"], i["kind"]))
    out["const_refs"] = _collect_const_refs(src, root, excluded_const_ids)
    return out


def const_to_relpath(const_name: str) -> str:
    """Convert a Ruby constant (`Api::NotesController`) to its Zeitwerk relative path (`api/notes_controller.rb`)."""
    parts = []
    for seg in const_name.lstrip(":").split("::"):
        s1 = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", seg)
        s2 = re.sub(r"([a-z\d])([A-Z])", r"\1_\2", s1)
        parts.append(s2.lower())
    return "/".join(parts) + ".rb"


def resolve_ruby_import(
    name: str,
    kind: str,
    from_file: str,
    load_paths: list[str],
    files: set[str],
) -> str | None:
    """Resolve a Ruby require/require_relative/autoload or constant name to a repo-relative .rb file."""
    if not name:
        return None
    if kind == "require_relative":
        base = posixpath.normpath(posixpath.join(posixpath.dirname(from_file), name))
        for cand in (base, base + ".rb"):
            if cand in files:
                return cand
        return None
    if kind in ("require", "autoload"):
        for lp in load_paths:
            base = posixpath.normpath(posixpath.join(lp, name)) if lp else name
            for cand in (base, base + ".rb"):
                if cand in files:
                    return cand
        return None
    # Constant / mixin lookup via Zeitwerk-style load_paths
    rel = const_to_relpath(name)
    for lp in load_paths:
        cand = posixpath.normpath(posixpath.join(lp, rel)) if lp else rel
        if cand in files:
            return cand
    return None
