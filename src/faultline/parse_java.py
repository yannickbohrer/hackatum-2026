"""Java extraction with tree-sitter: package, imports, type declarations, annotations, members."""

from __future__ import annotations

import tree_sitter_java as tsj
from tree_sitter import Language, Parser

_LANG = Language(tsj.language())
TYPE_NODES = {
    "class_declaration": "class",
    "interface_declaration": "interface",
    "enum_declaration": "enum",
    "record_declaration": "record",
    "annotation_type_declaration": "annotation",
}
_parser: Parser | None = None


def _text(src: bytes, node) -> str:
    return src[node.start_byte:node.end_byte].decode("utf-8", "replace")


RAW_ARG_ANNOTATIONS = {"Profile", "RequestMapping"}   # arguments kept verbatim (may reference constants)
MAPPING_ANNOTATIONS = {"GetMapping": "GET", "PostMapping": "POST", "PutMapping": "PUT", "DeleteMapping": "DELETE",
                       "PatchMapping": "PATCH", "RequestMapping": None}


def _method_info(src: bytes, m) -> dict:
    """Per-method facts for LCOM4 and REST: modifiers, identifiers used, same-class call candidates, mapping.

    `idents` are all bare identifiers and `this.x` field accesses in the body (filtered to field names later);
    `calls` are method invocations without a receiver or with `this` as receiver (filtered to the class's own
    methods later). Shadowing by locals/parameters is not resolved (documented limitation)."""
    static, mapping = False, None
    for child in m.children:
        if child.type != "modifiers":
            continue
        for mod in child.children:
            if _text(src, mod) == "static":
                static = True
            if mod.type in ("marker_annotation", "annotation"):
                aname = _text(src, mod.child_by_field_name("name")).split(".")[-1]
                if aname in MAPPING_ANNOTATIONS:
                    args = mod.child_by_field_name("arguments")
                    mapping = {"annotation": aname, "verb": MAPPING_ANNOTATIONS[aname],
                               "raw": " ".join(_text(src, args)[1:-1].split()) if args is not None else ""}
    idents, calls = set(), set()
    body = m.child_by_field_name("body")
    stack = [body] if body is not None else []
    while stack:
        n = stack.pop()
        if n.type == "identifier":
            idents.add(_text(src, n))
        elif n.type == "field_access":
            obj, fld = n.child_by_field_name("object"), n.child_by_field_name("field")
            if obj is not None and obj.type == "this" and fld is not None:
                idents.add(_text(src, fld))
        elif n.type == "method_invocation":
            obj, nm = n.child_by_field_name("object"), n.child_by_field_name("name")
            if nm is not None and (obj is None or obj.type == "this"):
                calls.add(_text(src, nm))
        stack.extend(n.children)
    return {"static": static, "idents": idents, "calls": calls, "mapping": mapping, "has_body": body is not None}


def _annotations(src: bytes, decl) -> tuple[list[str], dict[str, list[str]], dict[str, str]]:
    names, args, raw = [], {}, {}
    for child in decl.children:
        if child.type != "modifiers":
            continue
        for mod in child.children:
            if mod.type in ("marker_annotation", "annotation"):
                name_node = mod.child_by_field_name("name")
                name = _text(src, name_node).split(".")[-1]
                names.append(name)
                arg_list = mod.child_by_field_name("arguments")
                if arg_list is not None and name in RAW_ARG_ANNOTATIONS:
                    raw[name] = " ".join(_text(src, arg_list)[1:-1].split())
                if arg_list is not None:
                    strings = []
                    stack = [arg_list]
                    while stack:
                        n = stack.pop()
                        if n.type == "string_fragment":
                            strings.append(_text(src, n))
                        stack.extend(reversed(n.children))
                    args[name] = strings
    return names, args, raw


def parse(src: bytes) -> dict:
    global _parser
    if _parser is None:
        _parser = Parser(_LANG)
    tree = _parser.parse(src)
    root = tree.root_node
    out = {"package": "", "imports": [], "types": [], "errors": root.has_error}
    for node in root.children:
        if node.type == "package_declaration":
            for c in node.children:
                if c.type in ("scoped_identifier", "identifier"):
                    out["package"] = _text(src, c)
        elif node.type == "import_declaration":
            static = any(c.type == "static" for c in node.children)
            wildcard = any(c.type == "asterisk" for c in node.children)
            name = next(_text(src, c) for c in node.children if c.type in ("scoped_identifier", "identifier"))
            out["imports"].append({"name": name, "static": static, "wildcard": wildcard,
                                   "line": node.start_point[0] + 1})
    # type declarations, including nested ones (iterative walk over type bodies)
    stack = [(n, "") for n in reversed(root.children) if n.type in TYPE_NODES]
    while stack:
        decl, outer = stack.pop()
        name = _text(src, decl.child_by_field_name("name"))
        qual = f"{outer}.{name}" if outer else name
        anns, ann_args, ann_raw = _annotations(src, decl)
        methods, fields = [], []
        body = decl.child_by_field_name("body")
        nested = []
        infos = []
        if body is not None:
            for m in body.children:
                if m.type in ("method_declaration", "constructor_declaration"):
                    methods.append({"name": _text(src, m.child_by_field_name("name")),
                                    "start": m.start_point[0] + 1, "end": m.end_point[0] + 1,
                                    "constructor": m.type == "constructor_declaration"})
                    infos.append(_method_info(src, m))
                elif m.type == "field_declaration":
                    for v in m.children:
                        if v.type == "variable_declarator":
                            fields.append(_text(src, v.child_by_field_name("name")))
                elif m.type in TYPE_NODES:
                    nested.append(m)
                elif m.type == "enum_body_declarations":
                    for mm in m.children:
                        if mm.type in ("method_declaration", "constructor_declaration"):
                            methods.append({"name": _text(src, mm.child_by_field_name("name")),
                                            "start": mm.start_point[0] + 1, "end": mm.end_point[0] + 1,
                                            "constructor": mm.type == "constructor_declaration"})
                            infos.append(_method_info(src, mm))
                        elif mm.type in TYPE_NODES:
                            nested.append(mm)
        if decl.type == "record_declaration":
            params = decl.child_by_field_name("parameters")
            if params is not None:
                for p in params.children:
                    if p.type == "formal_parameter":
                        fields.append(_text(src, p.child_by_field_name("name")))
        names, fset = {mm["name"] for mm in methods}, set(fields)
        for mm, info in zip(methods, infos):
            mm["static"] = info["static"]
            mm["has_body"] = info["has_body"]
            mm["uses_fields"] = sorted(info["idents"] & fset)
            mm["calls"] = sorted((info["calls"] & names) - {mm["name"]})
            if info["mapping"]:
                mm["mapping"] = info["mapping"]
        out["types"].append({
            "name": qual, "kind": TYPE_NODES[decl.type], "annotations": sorted(set(anns)),
            "request_mapping": ann_args.get("RequestMapping", []),
            "request_mapping_raw": ann_raw.get("RequestMapping"),
            "profile": ann_raw.get("Profile"),
            "start": decl.start_point[0] + 1, "end": decl.end_point[0] + 1,
            "methods": methods, "fields": fields,
        })
        stack.extend((n, qual) for n in reversed(nested))
    return out
