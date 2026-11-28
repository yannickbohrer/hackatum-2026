"""TypeScript extraction with tree-sitter: import specifiers, classes, decorators, members.

Import specifiers are resolved to repo files separately (resolve_ts_import), using the
repo's tsconfig `paths` aliases.
"""

from __future__ import annotations

import json
import posixpath
import re

import tree_sitter_typescript as tst
from tree_sitter import Language, Parser

_LANG = Language(tst.language_typescript())
_parser: Parser | None = None
CLASS_NODES = ("class_declaration", "abstract_class_declaration")


def _text(src: bytes, node) -> str:
    return src[node.start_byte:node.end_byte].decode("utf-8", "replace")


def _string_value(src: bytes, node) -> str | None:
    if node is None or node.type != "string":
        return None
    return "".join(_text(src, c) for c in node.children if c.type == "string_fragment")


def _decorators(src: bytes, nodes) -> list[str]:
    names = []
    for d in nodes:
        if d.type != "decorator":
            continue
        for c in d.children:
            if c.type == "call_expression":
                c = c.child_by_field_name("function")
            if c is not None and c.type in ("identifier", "member_expression"):
                names.append(_text(src, c).split(".")[-1])
    return names


def parse(src: bytes) -> dict:
    global _parser
    if _parser is None:
        _parser = Parser(_LANG)
    tree = _parser.parse(src)
    root = tree.root_node
    out = {"imports": [], "types": [], "functions": [], "errors": root.has_error}
    for node in root.children:
        if node.type in ("import_statement", "export_statement"):
            spec = _string_value(src, node.child_by_field_name("source"))
            if spec is not None:
                out["imports"].append({"name": spec, "line": node.start_point[0] + 1, "dynamic": False})
        decl, decorators = node, []
        if node.type == "export_statement":
            decorators = [c for c in node.children if c.type == "decorator"]
            decl = node.child_by_field_name("declaration") or next(
                (c for c in node.children if c.type in CLASS_NODES + ("function_declaration",)), node)
        if decl.type in CLASS_NODES:
            decorators += [c for c in decl.children if c.type == "decorator"]
            body = decl.child_by_field_name("body")
            methods, fields = [], []
            for m in body.children if body is not None else []:
                if m.type == "method_definition":
                    methods.append({"name": _text(src, m.child_by_field_name("name")),
                                    "start": m.start_point[0] + 1, "end": m.end_point[0] + 1})
                elif m.type == "public_field_definition":
                    n = m.child_by_field_name("name")
                    if n is not None:
                        fields.append(_text(src, n))
            out["types"].append({
                "name": _text(src, decl.child_by_field_name("name")), "kind": "class",
                "annotations": sorted(set(_decorators(src, decorators))), "request_mapping": [],
                "start": node.start_point[0] + 1, "end": node.end_point[0] + 1,
                "methods": methods, "fields": fields,
            })
        elif decl.type == "function_declaration":
            out["functions"].append({"name": _text(src, decl.child_by_field_name("name")),
                                     "start": decl.start_point[0] + 1, "end": decl.end_point[0] + 1})
    if b"import(" in src:  # lazy-loaded routes: import('app/...')
        stack = [root]
        while stack:
            n = stack.pop()
            if n.type == "call_expression":
                fn = n.child_by_field_name("function")
                if fn is not None and fn.type == "import":
                    args = n.child_by_field_name("arguments")
                    first = next((c for c in args.children if c.type == "string"), None) if args else None
                    spec = _string_value(src, first)
                    if spec is not None:
                        out["imports"].append({"name": spec, "line": n.start_point[0] + 1, "dynamic": True})
            stack.extend(n.children)
        out["imports"].sort(key=lambda i: (i["line"], i["name"]))
    return out


def _strip_json_comments(text: str) -> str:
    out, i, in_str = [], 0, False
    while i < len(text):
        ch = text[i]
        if in_str:
            out.append(ch)
            if ch == "\\":
                out.append(text[i + 1]); i += 1
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True; out.append(ch)
        elif text.startswith("//", i):
            while i < len(text) and text[i] != "\n":
                i += 1
            continue
        elif text.startswith("/*", i):
            i = text.index("*/", i) + 2
            continue
        else:
            out.append(ch)
        i += 1
    return re.sub(r",(\s*[}\]])", r"\1", "".join(out))


def load_paths(tsconfig_text: str) -> list[tuple[str, list[str]]]:
    """Return tsconfig path aliases as (pattern, [targets]) with targets relative to repo root."""
    cfg = json.loads(_strip_json_comments(tsconfig_text))
    opts = cfg.get("compilerOptions", {})
    base = opts.get("baseUrl", ".")
    aliases = []
    for pattern, targets in sorted(opts.get("paths", {}).items(), key=lambda kv: (-len(kv[0]), kv[0])):
        aliases.append((pattern, [posixpath.normpath(posixpath.join(base, t)) for t in targets]))
    return aliases


def resolve_ts_import(spec: str, from_file: str, aliases, files: set[str]) -> str | None:
    """Resolve an import specifier to a repo-relative .ts file, or None for packages/unknown."""
    candidates = []
    if spec.startswith("."):
        candidates.append(posixpath.normpath(posixpath.join(posixpath.dirname(from_file), spec)))
    else:
        for pattern, targets in aliases:
            if pattern.endswith("/*") and spec.startswith(pattern[:-1]):
                rest = spec[len(pattern) - 1:]
                candidates += [t.replace("*", rest) for t in targets]
            elif pattern == spec:
                candidates += targets
    for c in candidates:
        for path in (c, c + ".ts", c + "/index.ts"):
            if path in files:
                return path
    return None
