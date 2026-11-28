"""Angular template references: which component members a template uses (ADR 0010: templates are parsed).

No HTML parser dependency: a tolerant scanner over the template text. Expressions come from
  interpolations      {{ a.b | pipe: c }}
  bindings            [prop]="expr"  [(ngModel)]="expr"  bind-x="expr"  [class.x]="expr"
  events              (click)="save(form, $event)"  on-x="expr"
  structural          *ngIf="expr; else tpl"  *ngFor="let item of items; trackBy: fn"
  control flow        @if (expr) { … }  @else if (expr)  @for (item of expr; track item.id)  @switch (expr)  @case (expr)
                      @defer (when expr)  @let name = expr;
For each expression the *top-level* identifiers (first identifier of each member path, not after `.`)
are kept, minus template-local names (let-/@for/@let variables, #refs, `as` aliases, $event, $index …),
pipe names, literals and keywords. Output is deterministic.
"""

from __future__ import annotations

import re

KEYWORDS = {"true", "false", "null", "undefined", "this", "let", "of", "as", "else", "then", "track", "trackBy",
            "index", "when", "on", "typeof", "in", "instanceof", "new", "void", "if", "for", "switch", "case",
            "default", "idle", "viewport", "interaction", "hover", "immediate", "timer", "prefetch"}
LOCAL_SPECIAL = {"$event", "$index", "$first", "$last", "$even", "$odd", "$count", "$implicit", "$any"}

_STRING = re.compile(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"|`(?:[^`\\]|\\.)*`")
_IDENT = re.compile(r"(?<![\w$.?])\??\.?([A-Za-z_$][\w$]*)")
_INTERP = re.compile(r"\{\{(.*?)\}\}", re.S)
_ATTR = re.compile(r"""(\*[\w.:-]+|\[\(?[\w.@:-]+\)?\]|\([\w.:-]+\)|bind-[\w.-]+|on-[\w.-]+|bindon-[\w.-]+)\s*=\s*("([^"]*)"|'([^']*)')""")
_REF = re.compile(r"(?:^|\s)#([A-Za-z_$][\w$]*)|\blet-([A-Za-z_$][\w$]*)|\bref-([A-Za-z_$][\w$]*)")
_BLOCK = re.compile(r"@(if|else\s+if|for|switch|case|defer|let)\b\s*(\((?:[^()]|\([^()]*\))*\)|[^;{]*;)?", re.S)


def _strip_pipes(expr: str) -> str:
    """`a | date: 'x' | upper` → `a` plus the pipe arguments (pipe names dropped)."""
    parts = re.split(r"(?<!\|)\|(?!\|)", expr)
    out = [parts[0]]
    for p in parts[1:]:
        p = p.strip()
        m = re.match(r"[A-Za-z_$][\w$]*\s*(.*)$", p, re.S)
        if m:
            out.append(m.group(1).lstrip(":"))
    return " ".join(out)


def _top_level(expr: str, local: set[str]) -> list[str]:
    expr = _STRING.sub(" ", expr)
    expr = _strip_pipes(expr)
    names = set()
    for m in _IDENT.finditer(expr):
        tok = m.group(0)
        name = m.group(1)
        if tok.startswith(".") or tok.startswith("?."):
            continue   # property after a dot: not top-level
        # object-literal keys `{ key: value }` are not references
        after = expr[m.end():m.end() + 2]
        if after.startswith(":") and not after.startswith("::") and re.search(r"[{,]\s*$", expr[:m.start(1)]):
            continue
        if name in KEYWORDS or name in local or name in LOCAL_SPECIAL or name[0].isdigit():
            continue
        names.add(name)
    return sorted(names)


def _locals_in(expr: str) -> set[str]:
    """Template-local variables declared inside a microsyntax / control-flow expression."""
    loc = set(re.findall(r"\blet\s+([A-Za-z_$][\w$]*)", expr))
    loc |= set(re.findall(r"\bas\s+([A-Za-z_$][\w$]*)", expr))
    loc |= set(re.findall(r"\b([A-Za-z_$][\w$]*)\s*=\s*\$?(?:index|first|last|even|odd|count)\b", expr))
    return loc


def template_expressions(html: str) -> list[list[str]]:
    """Top-level member names per template expression (one list per binding / interpolation / block)."""
    html = re.sub(r"<!--.*?-->", " ", html, flags=re.S)
    local: set[str] = set()
    for m in _REF.finditer(html):
        local.add(next(g for g in m.groups() if g))
    raw: list[str] = []
    for m in _BLOCK.finditer(html):
        kind, body = m.group(1), (m.group(2) or "").strip()
        if not body:
            continue
        inner = body[1:-1] if body.startswith("(") else body.rstrip(";")
        if kind == "for":   # @for (item of items; track item.id; let i = $index)
            fm = re.match(r"\s*([A-Za-z_$][\w$]*)\s+of\s+(.*)$", inner, re.S)
            if fm:
                local.add(fm.group(1))
                local |= _locals_in(fm.group(2))
                inner = fm.group(2)
        elif kind == "let":   # @let name = expr;
            lm = re.match(r"\s*([A-Za-z_$][\w$]*)\s*=\s*(.*)$", inner, re.S)
            if lm:
                local.add(lm.group(1))
                inner = lm.group(2)
        elif kind.startswith("if") or kind.startswith("else"):
            local |= _locals_in(inner)
        raw.append(inner)
    for m in _ATTR.finditer(html):
        name, expr = m.group(1), m.group(3) if m.group(3) is not None else m.group(4)
        if name.startswith("*"):
            local |= _locals_in(expr)
            expr = re.sub(r"\blet\s+[A-Za-z_$][\w$]*\s*(=\s*[\w$]+)?", " ", expr)
            expr = re.sub(r"\b(else|then)\s*:?\s*[A-Za-z_$][\w$]*", " ", expr)   # template refs
            expr = re.sub(r"\b(of|trackBy)\s*:?", " ", expr)
        raw.append(expr)
    raw += [m.group(1) for m in _INTERP.finditer(html)]
    groups = set()
    for expr in raw:
        names = tuple(_top_level(expr, local))
        if names:
            groups.add(names)
    return [list(g) for g in sorted(groups)]


def template_members(html: str) -> list[str]:
    return sorted({n for g in template_expressions(html) for n in g})


_TEMPLATE_URL = re.compile(r"""templateUrl\s*:\s*['"]([^'"]+)['"]""")
_INLINE_TEMPLATE = re.compile(r"template\s*:\s*`((?:[^`\\]|\\.)*)`", re.S)


def find_template(ts_path: str, ts_text: str, files: set[str]) -> tuple[str | None, str | None]:
    """(template path, inline template text) for an Angular component file."""
    import posixpath
    m = _TEMPLATE_URL.search(ts_text)
    if m:
        p = posixpath.normpath(posixpath.join(posixpath.dirname(ts_path), m.group(1)))
        if p in files:
            return p, None
    m = _INLINE_TEMPLATE.search(ts_text)
    if m and "@Component" in ts_text:
        return None, m.group(1)
    if "@Component" in ts_text:
        sib = ts_path[:-3] + ".html"
        if sib in files:
            return sib, None
    return None, None
