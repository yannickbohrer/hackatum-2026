"""PHP extraction with tree-sitter: namespace, use/require imports, types, attributes, members."""

from __future__ import annotations

import json
import posixpath

import tree_sitter_php as tsp
from tree_sitter import Language, Parser

_LANG = Language(tsp.language_php())
_parser: Parser | None = None

TYPE_NODES = {
    "class_declaration": "class",
    "interface_declaration": "interface",
    "trait_declaration": "trait",
    "enum_declaration": "enum",
}
REQUIRE_NODES = {
    "require_expression": "require",
    "require_once_expression": "require",
    "include_expression": "include",
    "include_once_expression": "include",
}
ROUTE_ATTRIBUTES = {"Route", "ApiRoute", "FrontpageRoute"}


def _text(src: bytes, node) -> str:
    return src[node.start_byte:node.end_byte].decode("utf-8", "replace")


def _clean_fqn(name: str) -> str:
    return name.strip().lstrip("\\")


def _string_content(src: bytes, node) -> str | None:
    if node is None:
        return None
    if node.type == "string":
        raw = _text(src, node)
        return raw[1:-1] if len(raw) >= 2 and raw[0] in ("'", '"') and raw[-1] == raw[0] else raw
    if node.type == "encapsed_string":
        # Only extract static encapsed strings (no embedded variables)
        if any(c.type == "variable_name" for c in node.children):
            return None
        raw = _text(src, node)
        return raw[1:-1] if len(raw) >= 2 and raw[0] == '"' and raw[-1] == '"' else raw
    return None


def _extract_require_path(src: bytes, expr) -> str | None:
    """Extract a static path from `require 'a.php'` or `require __DIR__ . '/a.php'`."""
    for child in expr.children:
        if child.type in ("string", "encapsed_string"):
            return _string_content(src, child)
        if child.type == "parenthesized_expression":
            for inner in child.children:
                if inner.type in ("string", "encapsed_string", "binary_expression"):
                    val = _extract_require_path(src, child)
                    if val is not None:
                        return val
        if child.type == "binary_expression":
            left = child.child_by_field_name("left")
            op = child.child_by_field_name("operator")
            right = child.child_by_field_name("right")
            if op is not None and _text(src, op) == "." and left is not None and _text(src, left) == "__DIR__":
                rhs = _string_content(src, right)
                if rhs is not None:
                    return "./" + rhs.lstrip("/")
    return None


def _attributes(src: bytes, decl) -> tuple[list[str], dict[str, list[str]]]:
    names: list[str] = []
    args: dict[str, list[str]] = {}
    attr_list = decl.child_by_field_name("attributes")
    if attr_list is None:
        return names, args
    for group in attr_list.children:
        if group.type != "attribute_group":
            continue
        for attr in group.children:
            if attr.type != "attribute":
                continue
            name_node = next((c for c in attr.children if c.type in ("name", "qualified_name")), None)
            if name_node is None:
                continue
            short = _clean_fqn(_text(src, name_node)).split("\\")[-1]
            names.append(short)
            params = attr.child_by_field_name("parameters")
            if params is not None:
                strings = []
                stack = [params]
                while stack:
                    n = stack.pop()
                    val = _string_content(src, n)
                    if val is not None:
                        strings.append(val)
                    else:
                        stack.extend(reversed(n.children))
                if strings:
                    args.setdefault(short, []).extend(strings)
    return names, args


def _parse_use_declaration(src: bytes, node) -> list[dict]:
    """Parse `use A\\B;`, `use A\\B as C;`, `use A\\B\\{C, D as E};`, `use function ...`."""
    line = node.start_point[0] + 1
    prefix = ""
    group = node.child_by_field_name("body")
    top_kind = "use"
    for c in node.children:
        if c.type in ("function", "const"):
            top_kind = f"use_{c.type}"
        elif c.type == "namespace_name":
            prefix = _clean_fqn(_text(src, c))

    clauses = []
    if group is not None and group.type == "namespace_use_group":
        clauses = [c for c in group.children if c.type == "namespace_use_clause"]
    else:
        clauses = [c for c in node.children if c.type == "namespace_use_clause"]

    imports = []
    for cl in clauses:
        kind = top_kind
        alias_node = cl.child_by_field_name("alias")
        alias = _text(src, alias_node) if alias_node is not None else ""
        type_node = cl.child_by_field_name("type")
        if type_node is not None and type_node.type in ("function", "const"):
            kind = f"use_{type_node.type}"
        name_node = next(
            (c for c in cl.children if c.type in ("qualified_name", "namespace_name", "name") and c != alias_node),
            None,
        )
        if name_node is None:
            continue
        raw_name = _clean_fqn(_text(src, name_node))
        fqn = f"{prefix}\\{raw_name}" if prefix else raw_name
        imports.append({"name": fqn, "alias": alias, "kind": kind, "line": line})
    return imports


def _extract_type(src: bytes, decl, namespace: str) -> dict:
    name_node = decl.child_by_field_name("name")
    name = _text(src, name_node) if name_node is not None else ""
    anns, ann_args = _attributes(src, decl)

    extends: list[str] = []
    implements: list[str] = []
    for child in decl.children:
        if child.type == "base_clause":
            for c in child.children:
                if c.type in ("name", "qualified_name"):
                    extends.append(_clean_fqn(_text(src, c)))
        elif child.type == "class_interface_clause":
            for c in child.children:
                if c.type in ("name", "qualified_name"):
                    implements.append(_clean_fqn(_text(src, c)))

    methods: list[dict] = []
    fields: list[str] = []
    uses: list[str] = []
    body = decl.child_by_field_name("body")
    if body is not None:
        for m in body.children:
            if m.type == "method_declaration":
                mname_node = m.child_by_field_name("name")
                mname = _text(src, mname_node) if mname_node is not None else ""
                methods.append({
                    "name": mname,
                    "start": m.start_point[0] + 1,
                    "end": m.end_point[0] + 1,
                })
                # PHP 8 constructor property promotion
                if mname == "__construct":
                    params = m.child_by_field_name("parameters")
                    if params is not None:
                        for p in params.children:
                            if p.type == "property_promotion_parameter":
                                pname = p.child_by_field_name("name")
                                if pname is not None:
                                    fields.append(_text(src, pname).lstrip("$"))
            elif m.type == "property_declaration":
                for elem in m.children:
                    if elem.type == "property_element":
                        pname = elem.child_by_field_name("name")
                        if pname is not None:
                            fields.append(_text(src, pname).lstrip("$"))
            elif m.type == "use_declaration":
                for c in m.children:
                    if c.type in ("name", "qualified_name"):
                        uses.append(_clean_fqn(_text(src, c)))

    routes: list[str] = []
    for attr_name in ROUTE_ATTRIBUTES:
        routes.extend(ann_args.get(attr_name, []))

    return {
        "name": name,
        "namespace": namespace,
        "kind": TYPE_NODES[decl.type],
        "extends": extends,
        "implements": implements,
        "uses": uses,
        "annotations": sorted(set(anns)),
        "request_mapping": routes,
        "start": decl.start_point[0] + 1,
        "end": decl.end_point[0] + 1,
        "methods": methods,
        "fields": fields,
    }


def parse(src: bytes) -> dict:
    global _parser
    if _parser is None:
        _parser = Parser(_LANG)
    tree = _parser.parse(src)
    root = tree.root_node
    out: dict = {"package": "", "imports": [], "types": [], "functions": [], "errors": root.has_error}

    current_ns = ""

    def walk_statements(nodes, ns: str) -> str:
        for node in nodes:
            if node.type == "namespace_definition":
                ns_node = node.child_by_field_name("name")
                new_ns = _clean_fqn(_text(src, ns_node)) if ns_node is not None else ""
                if new_ns and not out["package"]:
                    out["package"] = new_ns
                body = node.child_by_field_name("body")
                if body is not None:
                    walk_statements(body.children, new_ns)
                else:
                    ns = new_ns
            elif node.type == "namespace_use_declaration":
                out["imports"].extend(_parse_use_declaration(src, node))
            elif node.type in TYPE_NODES:
                out["types"].append(_extract_type(src, node, ns))
            elif node.type == "function_definition":
                fname = node.child_by_field_name("name")
                if fname is not None:
                    out["functions"].append({
                        "name": _text(src, fname),
                        "start": node.start_point[0] + 1,
                        "end": node.end_point[0] + 1,
                    })
            elif node.type == "expression_statement":
                for child in node.children:
                    if child.type in REQUIRE_NODES:
                        spec = _extract_require_path(src, child)
                        if spec is not None:
                            out["imports"].append({
                                "name": spec,
                                "alias": "",
                                "kind": REQUIRE_NODES[child.type],
                                "line": child.start_point[0] + 1,
                            })
        return ns

    walk_statements(root.children, current_ns)
    out["imports"].sort(key=lambda i: (i["line"], i["name"], i["kind"]))
    out["refs"] = class_refs(src, root)
    return out


# positions where a bare `name` node denotes a class: type hints, extends/implements, trait use, `new X`,
# attributes, and the scope of `X::m()` / `X::C` / `X::$p`
_CLASS_NAME_PARENTS = {"named_type", "base_clause", "class_interface_clause", "use_declaration",
                       "object_creation_expression", "attribute"}
_SCOPE_PARENTS = {"scoped_call_expression", "class_constant_access_expression", "scoped_property_access_expression"}
_SKIP_QUALIFIED_PARENTS = {"namespace_use_clause", "namespace_definition", "namespace_use_declaration"}


def class_refs(src: bytes, root) -> list[list]:
    """Class names referenced in code (not `use` statements): [[name as written, first line]], sorted. A leading
    `\\` marks a fully qualified name; anything else is resolved by the caller (aliases, then current namespace).
    Qualified names in other positions (e.g. `\\Foo\\bar()` calls) are kept too: they simply resolve to no class."""
    first: dict[str, int] = {}
    stack = [root]
    while stack:
        n = stack.pop()
        t = n.type
        if t == "qualified_name":
            p = n.parent
            if p is not None and p.type not in _SKIP_QUALIFIED_PARENTS and p.type != "function_call_expression":
                name = _text(src, n).strip()
                line = n.start_point[0] + 1
                if name not in first or line < first[name]:
                    first[name] = line
            continue
        if t == "name":
            p = n.parent
            ok = p is not None and (p.type in _CLASS_NAME_PARENTS or
                                    (p.type in _SCOPE_PARENTS and p.children and p.children[0] == n) or
                                    (p.type == "binary_expression" and p.child_by_field_name("right") == n and
                                     any(c.type == "instanceof" for c in p.children)))
            if ok:
                name = _text(src, n).strip()
                line = n.start_point[0] + 1
                if name.lower() not in ("self", "static", "parent") and (name not in first or line < first[name]):
                    first[name] = line
            continue
        stack.extend(n.children)
    return [[k, first[k]] for k in sorted(first)]


def load_psr4(composer_text: str, base_dir: str = "") -> list[tuple[str, list[str]]]:
    """Return PSR-4 autoload prefixes as (namespace_prefix, [dir_paths]) sorted longest-first."""
    data = json.loads(composer_text)
    mapping = data.get("autoload", {}).get("psr-4", {})
    out: list[tuple[str, list[str]]] = []
    for prefix, dirs in mapping.items():
        clean_prefix = _clean_fqn(prefix)
        dir_list = [dirs] if isinstance(dirs, str) else list(dirs)
        norm_dirs = [
            posixpath.normpath(posixpath.join(base_dir, d)).rstrip("/")
            for d in dir_list
        ]
        out.append((clean_prefix, norm_dirs))
    out.sort(key=lambda kv: (-len(kv[0]), kv[0]))
    return out


def resolve_php_import(fqn: str, psr4: list[tuple[str, list[str]]], files: set[str]) -> str | None:
    """Resolve a PHP FQN (e.g. `OC\\Files\\Node`) via PSR-4 mappings to a repo-relative .php file."""
    clean = _clean_fqn(fqn)
    for prefix, dirs in psr4:
        if not prefix or clean.startswith(prefix):
            rest = clean[len(prefix):].lstrip("\\")
            rel = rest.replace("\\", "/") + ".php"
            for d in dirs:
                cand = posixpath.normpath(posixpath.join(d, rel)) if d and d != "." else rel
                if cand in files:
                    return cand
    return None


def resolve_php_require(spec: str, from_file: str, files: set[str]) -> str | None:
    """Resolve a relative PHP require/include path to a repo-relative file."""
    if not spec or not spec.startswith("."):
        return None
    cand = posixpath.normpath(posixpath.join(posixpath.dirname(from_file), spec))
    return cand if cand in files else None
