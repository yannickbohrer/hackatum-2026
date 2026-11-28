"""TypeScript / JavaScript / Vue SFC extraction with tree-sitter.

Extracts import specifiers (ESM static, re-export, dynamic `import()`, CommonJS `require()`),
classes, decorators, and top-level functions. Import specifiers are resolved to repo files
separately (resolve_ts_import), using the repo's tsconfig `paths` aliases.
"""

from __future__ import annotations

import json
import posixpath
import re

import tree_sitter_typescript as tst
from tree_sitter import Language, Parser

_LANG_TS = Language(tst.language_typescript())
_LANG_TSX = Language(tst.language_tsx())
_parser_ts: Parser | None = None
_parser_tsx: Parser | None = None
CLASS_NODES = ("class_declaration", "abstract_class_declaration")
_VUE_SCRIPT_RE = re.compile(r"<script(?P<attrs>[^>]*)>(?P<body>.*?)</script>", re.IGNORECASE | re.DOTALL)


def _get_parser(jsx: bool = False) -> Parser:
    global _parser_ts, _parser_tsx
    if jsx:
        if _parser_tsx is None:
            _parser_tsx = Parser(_LANG_TSX)
        return _parser_tsx
    if _parser_ts is None:
        _parser_ts = Parser(_LANG_TS)
    return _parser_ts
# top-level declaration kinds, used to tell data-only files (types, interfaces, enums) from behaviour
DECL_KINDS = {"class_declaration": "class", "abstract_class_declaration": "class",
              "interface_declaration": "interface", "type_alias_declaration": "type", "enum_declaration": "enum",
              "function_declaration": "function", "lexical_declaration": "const", "variable_declaration": "const"}
BEHAVIOUR_VALUES = {"arrow_function", "function_expression", "function", "call_expression", "new_expression",
                    "class", "await_expression"}


def _text(src: bytes, node) -> str:
    return src[node.start_byte:node.end_byte].decode("utf-8", "replace")


def _string_value(src: bytes, node) -> str | None:
    if node is None or node.type != "string":
        return None
    return "".join(_text(src, c) for c in node.children if c.type == "string_fragment")


def _this_members(src: bytes, node) -> list[str]:
    """Sorted names accessed as `this.x` (or `this['x']`) inside a node: fields read/written and methods called."""
    if node is None:
        return []
    names, stack = set(), [node]
    while stack:
        n = stack.pop()
        if n.type in ("member_expression", "subscript_expression"):
            obj = n.child_by_field_name("object")
            if obj is not None and obj.type == "this":
                prop = n.child_by_field_name("property") if n.type == "member_expression" else n.child_by_field_name("index")
                if prop is not None:
                    t = _text(src, prop).strip("'\"`")
                    if t.replace("_", "a").replace("$", "a").isalnum():
                        names.add(t)
        stack.extend(n.children)
    return sorted(names)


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


def parse(src: bytes, *, jsx: bool = False) -> dict:
    tree = _get_parser(jsx=jsx).parse(src)
    root = tree.root_node
    out = {"imports": [], "types": [], "functions": [], "decls": [], "errors": root.has_error}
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
        if decl.type in DECL_KINDS:
            kind = DECL_KINDS[decl.type]
            if kind == "const":   # a const holding a function or computing something is behaviour
                values = [d.child_by_field_name("value") for d in decl.children if d.type == "variable_declarator"]
                if any(v is not None and v.type in BEHAVIOUR_VALUES for v in values):
                    kind = "const_fn"
            out["decls"].append(kind)
        if decl.type in CLASS_NODES:
            decorators += [c for c in decl.children if c.type == "decorator"]
            body = decl.child_by_field_name("body")
            methods, fields, field_uses = [], [], {}
            for m in body.children if body is not None else []:
                if m.type == "method_definition":
                    mname = m.child_by_field_name("name")
                    if mname is not None:
                        name = _text(src, mname)
                        methods.append({"name": name, "start": m.start_point[0] + 1, "end": m.end_point[0] + 1,
                                        "uses": _this_members(src, m.child_by_field_name("body"))})
                        if name == "constructor":   # parameter properties: constructor(private s: S)
                            params = m.child_by_field_name("parameters")
                            for prm in params.children if params is not None else []:
                                if prm.type in ("required_parameter", "optional_parameter") and any(
                                        c.type in ("accessibility_modifier", "readonly") for c in prm.children):
                                    ident = next((c for c in prm.children if c.type == "identifier"), None)
                                    if ident is not None:
                                        fields.append(_text(src, ident))
                elif m.type == "public_field_definition":
                    n = m.child_by_field_name("name")
                    if n is not None:
                        fname = _text(src, n)
                        value = m.child_by_field_name("value")
                        if value is not None and value.type in ("arrow_function", "function_expression", "function"):
                            # arrow-function class fields are methods
                            methods.append({"name": fname, "start": m.start_point[0] + 1, "end": m.end_point[0] + 1,
                                            "uses": _this_members(src, value)})
                        else:
                            fields.append(fname)
                            used = _this_members(src, value)
                            if used:
                                field_uses[fname] = used
            cname = decl.child_by_field_name("name")
            out["types"].append({
                "name": _text(src, cname) if cname is not None else "default", "kind": "class",
                "annotations": sorted(set(_decorators(src, decorators))), "request_mapping": [],
                "start": node.start_point[0] + 1, "end": node.end_point[0] + 1,
                "methods": methods, "fields": fields, "field_uses": field_uses,
            })
        elif decl.type == "function_declaration":
            fname = decl.child_by_field_name("name")
            out["functions"].append({
                "name": _text(src, fname) if fname is not None else "default",
                "start": decl.start_point[0] + 1, "end": decl.end_point[0] + 1,
            })
    has_dynamic = b"import(" in src
    has_require = b"require(" in src
    if has_dynamic or has_require:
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
                elif fn is not None and fn.type == "identifier" and _text(src, fn) == "require":
                    args = n.child_by_field_name("arguments")
                    first = next((c for c in args.children if c.type == "string"), None) if args else None
                    spec = _string_value(src, first)
                    if spec is not None:
                        out["imports"].append({"name": spec, "line": n.start_point[0] + 1, "dynamic": False})
            stack.extend(n.children)
        out["imports"].sort(key=lambda i: (i["line"], i["name"]))
    return out


def extract_vue_scripts(src: bytes) -> list[tuple[str, bool, int]]:
    """Extract `<script>` blocks from a Vue SFC as (padded_source, is_jsx, start_line_offset)."""
    text = src.decode("utf-8", "replace")
    blocks: list[tuple[str, bool, int]] = []
    for m in _VUE_SCRIPT_RE.finditer(text):
        attrs = m.group("attrs") or ""
        body = m.group("body") or ""
        if not body.strip():
            continue
        # Count newlines before the script body so 1-based line numbers match the .vue file
        line_offset = text.count("\n", 0, m.start("body"))
        is_jsx = "tsx" in attrs.lower() or "jsx" in attrs.lower() or "lang=" not in attrs.lower()
        padded = ("\n" * line_offset) + body
        blocks.append((padded, is_jsx, line_offset))
    return blocks


def parse_vue(src: bytes) -> dict:
    """Parse `<script>` / `<script setup>` blocks inside a Vue Single File Component."""
    out: dict = {"imports": [], "types": [], "functions": [], "decls": [], "errors": False}
    for padded, is_jsx, _ in extract_vue_scripts(src):
        sub = parse(padded.encode("utf-8"), jsx=is_jsx)
        out["decls"].extend(sub["decls"])
        out["imports"].extend(sub["imports"])
        out["types"].extend(sub["types"])
        out["functions"].extend(sub["functions"])
        out["errors"] = out["errors"] or sub["errors"]
    out["imports"].sort(key=lambda i: (i["line"], i["name"]))
    out["types"].sort(key=lambda t: (t["start"], t["name"]))
    out["functions"].sort(key=lambda f: (f["start"], f["name"]))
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
    """Resolve an import specifier to a repo-relative TS/JS/Vue file, or None for packages/unknown."""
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
    suffixes = (
        "", ".ts", "/index.ts",
        ".tsx", "/index.tsx",
        ".js", "/index.js",
        ".jsx", "/index.jsx",
        ".mjs", ".cjs", ".vue",
    )
    for c in candidates:
        for sfx in suffixes:
            path = c + sfx
            if path in files:
                return path
    return None
