"""Extra deterministic facts (ADR 0009: facts only, no thresholds, no scores). Code-level ones (LCOM4) are
drill-down evidence beneath architectural problems (ADR 0010, 0015).

  lcom4       Java classes: connected components of the method graph (LCOM4)
  misplaced   Java classes and TS files: where their dependencies point, by module (shares, no threshold)
  cycle_cuts  feedback-arc-set edges of the module graph, cheapest first, with the concrete import lines
  rest        Spring endpoints, Angular HttpClient calls, and the links between them (client ↔ server)
              (+ Nextcloud AppFramework routes and generateUrl/generateOcsUrl calls, rest_php)

LCOM4 rule: the method set is the class's own non-static methods with a body, excluding constructors and
the conventional accessor / object methods (get*/set*/is* with an upper-case next letter, equals, hashCode,
toString). Two methods are connected if they use a common field (bare identifier or `this.x` matching a
field name) or one calls the other (receiver-less or `this.` call). LCOM4 = number of connected components;
`groups` lists the methods of each component. Shadowing of fields by locals/parameters is not resolved.
"""

from __future__ import annotations

import posixpath
import re
from collections import Counter, defaultdict
from pathlib import Path

from . import deploy, units
from .frameworks.jvm import _eval_const, _split_top

ACCESSOR = re.compile(r"^(get|set|is)[A-Z_]|^(equals|hashCode|toString)$")
HTTP_VERBS = ("get", "post", "put", "delete", "patch")
JAVA_CONST = re.compile(r"static\s+final\s+String\s+(\w+)\s*=\s*([^;]+);")


# ---- LCOM4 ------------------------------------------------------------------------------------------

def lcom4(classes: dict[str, dict]) -> dict[str, dict]:
    out = {}
    for cid in sorted(classes):
        c = classes[cid]
        if c["kind"] not in ("class", "enum") or c.get("lang", "java") != "java":
            continue   # method-level uses (fields, calls) are parsed for Java only
        primary = next((t for t in c["types"] if t["name"] == c["name"]), None)
        if primary is None:
            continue
        ms = [m for m in primary["methods"] if not m.get("constructor") and not m.get("static")
              and m.get("has_body", True) and not ACCESSOR.match(m["name"])]
        if not ms:
            continue
        names = sorted({m["name"] for m in ms})   # overloads share a node
        parent = {n: n for n in names}

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a, b):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[max(ra, rb)] = min(ra, rb)

        by_field = defaultdict(set)
        for m in ms:
            for f in m.get("uses_fields", []):
                by_field[f].add(m["name"])
            for callee in m.get("calls", []):
                if callee in parent:
                    union(m["name"], callee)
        for f in sorted(by_field):
            group = sorted(by_field[f])
            for other in group[1:]:
                union(group[0], other)
        comps = defaultdict(list)
        for n in names:
            comps[find(n)].append(n)
        groups = sorted((sorted(v) for v in comps.values()), key=lambda g: (-len(g), g))
        out[cid] = {"components": len(groups), "groups": groups, "method_count": len(names)}
    return out


# ---- misplaced (dependency direction by module) -------------------------------------------------------

def misplaced(m: dict, worktree: Path) -> dict[str, dict]:
    classes, ts_files = m["classes"], m["ts_files"]
    data_only = set()
    for cid, c in classes.items():
        if units.java_data_only(c, deploy.read(worktree, c["file"]).splitlines()):
            data_only.add(cid)
    data_only |= {fid for fid, f in ts_files.items() if units.ts_data_only(f)}
    counts: dict[str, Counter] = defaultdict(Counter)
    data_edges: Counter = Counter()
    for ents, edges in ((classes, m["class_edges"]), (ts_files, m["ts_edges"])):
        for (a, b) in sorted(edges):
            if a not in ents or b not in ents:
                continue
            for me, other in ((a, b), (b, a)):   # in + out edges
                if other in data_only:
                    data_edges[me] += 1
                else:
                    counts[me][ents[other]["module"]] += 1
    out = {}
    for eid in sorted(set(counts) | set(data_edges)):
        ents = classes if eid in classes else ts_files
        own = ents[eid]["module"]
        c = counts.get(eid, Counter())
        total = sum(c.values())
        others = sorted(((k, v) for k, v in c.items() if k != own), key=lambda t: (-t[1], t[0]))
        out[eid] = {
            "own_module": own, "edges_total": total, "data_only_edges": data_edges.get(eid, 0),
            "by_module": [[k, v] for k, v in sorted(c.items(), key=lambda t: (-t[1], t[0]))],
            "own_share": round(c.get(own, 0) / total, 4) if total else None,
            "top_other": [others[0][0], round(others[0][1] / total, 4)] if others else None,
        }
    return out


# ---- cheapest cycle cuts ------------------------------------------------------------------------------

def cycle_cuts(m: dict, feedback_arc_set: list) -> list[dict]:
    classes = m["classes"]
    by_medge = defaultdict(list)
    for (a, b), line in sorted(m["class_edges"].items()):
        if a in classes and b in classes:
            by_medge[(classes[a]["module"], classes[b]["module"])].append(
                {"from": a, "to": b, "file": classes[a]["file"], "line": line})
    cuts = []
    for ma, mb, w in feedback_arc_set:
        key = (ma[2:] if ma.startswith("m:") else ma, mb[2:] if mb.startswith("m:") else mb)
        imports = sorted(by_medge.get(key, []), key=lambda i: (i["file"], i["line"], i["to"]))
        cuts.append({"edge": [ma, mb], "weight": w, "imports": imports})
    return sorted(cuts, key=lambda c: (c["weight"], c["edge"]))


# ---- REST: Spring endpoints ↔ Angular HttpClient calls --------------------------------------------------

def _java_constants(classes: dict[str, dict], worktree: Path) -> dict[str, str]:
    raw = {}
    for cid in sorted(classes):
        text = deploy.read(worktree, classes[cid]["file"])
        if "static final String" not in text:
            continue
        for name, expr in JAVA_CONST.findall(text):
            raw.setdefault(name, expr.strip())
    consts: dict[str, str] = {}
    for _ in range(5):
        for name, expr in sorted(raw.items()):
            if name not in consts:
                v = _eval_const(expr, consts)
                if v is not None:
                    consts[name] = v
    return consts


def _mapping_paths(raw: str | None, consts: dict[str, str]) -> tuple[list[str], str | None, bool]:
    """paths, verb (from method=RequestMethod.X), fully resolved?"""
    if raw is None:
        return [""], None, True
    paths, verb, ok = [], None, True
    for arg in _split_top(raw):
        arg = arg.strip()
        key, _, val = arg.partition("=") if re.match(r"^\w+\s*=", arg) else ("value", "", arg)
        key, val = key.strip(), val.strip()
        if key == "method":
            mv = re.search(r"\b(GET|POST|PUT|DELETE|PATCH)\b", val)
            verb = mv.group(1) if mv else verb
            continue
        if key not in ("value", "path"):
            continue
        items = _split_top(val[1:-1]) if val.startswith("{") and val.endswith("}") else [val]
        for it in items:
            if not it.strip():
                continue
            v = _eval_const(it.strip(), consts)
            if v is None:
                ok = False
                continue
            paths.append(v)
    return paths or [""], verb, ok


def _norm(path: str) -> str:
    path = path.split("?")[0]
    path = re.sub(r"\{[^{}]*\}", "{}", path)
    segs = [s for s in path.strip().strip("/").split("/") if s]
    return "/".join("{}" if "{}" in s else s for s in segs)


def spring_endpoints(classes: dict[str, dict], worktree: Path) -> tuple[list[dict], int]:
    consts = _java_constants(classes, worktree)
    out, unresolved = [], 0
    for cid in sorted(classes):
        c = classes[cid]
        for t in c["types"]:
            mapped = [mm for mm in t["methods"] if mm.get("mapping")]
            if not mapped:
                continue
            base_paths, _, ok_c = _mapping_paths(t.get("request_mapping_raw"), consts)
            unresolved += not ok_c
            for mm in mapped:
                mp = mm["mapping"]
                paths, verb, ok = _mapping_paths(mp["raw"], consts)
                unresolved += not ok
                verb = mp["verb"] or verb or "ANY"
                for bp in base_paths:
                    for p in paths:
                        out.append({"method": verb, "path": _norm(f"{bp}/{p}"), "class": cid, "file": c["file"],
                                    "line": mm["start"], "module": c["module"]})
    uniq = {(e["method"], e["path"], e["class"], e["line"]): e for e in out}
    return [uniq[k] for k in sorted(uniq)], unresolved


def _first_arg(text: str, start: int) -> str:
    depth, i, quote, buf = 0, start, None, []
    while i < len(text):
        ch = text[i]
        if quote:
            buf.append(ch)
            if ch == "\\" and i + 1 < len(text):
                buf.append(text[i + 1])
                i += 2
                continue
            if quote == "`" and text.startswith("${", i):
                depth += 1
            elif quote == "`" and ch == "}" and depth > 0:
                depth -= 1
            elif ch == quote and depth == 0:
                quote = None
        elif ch in "'\"`":
            quote = ch
            buf.append(ch)
        elif ch in "([{":
            depth += 1
            buf.append(ch)
        elif ch in ")]}":
            if depth == 0:
                break
            depth -= 1
            buf.append(ch)
        elif ch == "," and depth == 0:
            break
        else:
            buf.append(ch)
        i += 1
    return "".join(buf).strip()


FIELD_INIT = re.compile(r"""(?m)^\s*(?:(?:public|private|protected|readonly|static|export|const|let)\s+)*"""
                        r"""(\w+)\s*(?::\s*[\w<>\[\]| ]+)?\s*=\s*(['"`])((?:(?!\2).)*)\2\s*;""")


def _resolve(expr: str, fields: dict[str, str], depth: int = 0) -> tuple[str | None, bool]:
    """(path, fully resolved) for a TS URL expression: literals, templates, `this.x`, consts, `+`."""
    if depth > 3:
        return None, False
    parts, ok, unknown = [], True, 0
    for tok in [t.strip() for t in re.split(r"\s\+\s|\+(?=\s*['\"`])|(?<=['\"`])\s*\+", expr) if t.strip()]:
        if tok[:1] in "'\"" and tok[-1:] == tok[:1]:
            parts.append(tok[1:-1])
        elif tok[:1] == "`" and tok[-1:] == "`":
            def sub(mm):
                inner = mm.group(1).strip()
                name = inner[5:] if inner.startswith("this.") else inner
                if re.fullmatch(r"\w+", name) and name in fields:
                    v, _ = _resolve(fields[name], fields, depth + 1)
                    return v if v is not None else "{}"
                return "{}"
            parts.append(re.sub(r"\$\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}", sub, tok[1:-1]))
        else:
            name = tok[5:] if tok.startswith("this.") else tok
            if re.fullmatch(r"\w+", name) and name in fields:
                v, r = _resolve(fields[name], fields, depth + 1)
                if v is None:
                    return None, False
                parts.append(v)
                ok = ok and r
            elif re.fullmatch(r"[\w.$()\[\]!?]+", tok):
                parts.append("{}")   # a variable inside a concatenation: a path parameter
                unknown += 1
            else:
                return None, False
    if parts and unknown == len(parts):
        return None, False   # nothing literal at all (e.g. just `url`): unresolved
    return "".join(parts), ok


def angular_calls(ts_files: dict[str, dict], worktree: Path) -> list[dict]:
    out = []
    rx = re.compile(r"\bthis\.(?:http|httpClient)\s*\.\s*(" + "|".join(HTTP_VERBS) + r")\s*(?:<[^()]*?>)?\s*\(")
    for fid in sorted(ts_files):
        f = ts_files[fid]
        text = deploy.read(worktree, f["file"])
        if "http" not in text:
            continue
        fields = {}
        for name, q, val in FIELD_INIT.findall(text):
            fields.setdefault(name, f"{q}{val}{q}")
        for mm in rx.finditer(text):
            arg = _first_arg(text, mm.end())
            path, ok = _resolve(arg, fields)
            out.append({"method": mm.group(1).upper(), "path": _norm(path) if path is not None else None,
                        "resolved": path is not None, "expr": arg[:160], "file": f["file"],
                        "line": text.count("\n", 0, mm.start()) + 1, "module": f["module"]})
    return out


def rest(classes: dict[str, dict], ts_files: dict[str, dict], worktree: Path,
         extra: tuple[list, list] | None = None) -> dict:
    """extra: (endpoints, client calls) from other framework readers (e.g. rest_php), in the same shapes."""
    endpoints, unresolved_mappings = spring_endpoints(classes, worktree)
    calls = angular_calls(ts_files, worktree)
    if extra:
        endpoints, calls = sorted(endpoints + extra[0], key=lambda e: (e["method"], e["path"], e["class"], e["line"])), \
            calls + extra[1]
    index = defaultdict(list)
    for e in endpoints:
        index[len(e["path"].split("/")) if e["path"] else 0].append(e)
    links = []
    for c in calls:
        if c["path"] is None:
            continue
        segs = c["path"].split("/") if c["path"] else []
        best, best_key = None, None
        for e in index.get(len(segs), []):
            if c["method"] != "ANY" and e["method"] not in (c["method"], "ANY"):   # client verb unknown: any
                continue
            es = e["path"].split("/") if e["path"] else []
            if all(a == b or a == "{}" or b == "{}" for a, b in zip(segs, es)):
                literal = sum(1 for a, b in zip(segs, es) if a == b and a != "{}")
                key = (-literal, e["method"] == "ANY", e["path"], e["class"], e["line"])
                if best_key is None or key < best_key:
                    best, best_key = e, key
        if best:
            links.append({"client_file": c["file"], "line": c["line"], "client_module": c["module"],
                          "endpoint": f"{best['method']} {best['path']}", "server_class": best["class"],
                          "server_module": best["module"]})
    pairs = Counter((ln["client_module"], ln["server_module"]) for ln in links)
    return {
        "endpoints": endpoints, "client_calls": calls, "links": links,
        "module_links": [[a, b, n] for (a, b), n in sorted(pairs.items(), key=lambda t: (-t[1], t[0]))],
        "match_rate": {"calls": len(calls), "resolved": sum(1 for c in calls if c["path"] is not None),
                       "matched": len(links), "endpoints": len(endpoints),
                       "unresolved_server_mappings": unresolved_mappings},
    }


# ---- entry point ------------------------------------------------------------------------------------

def _php_rest(cfg: dict, m: dict, worktree: Path) -> tuple[list, list] | None:
    pcfg = cfg.get("php") or {}
    if pcfg.get("rest") != "appframework":
        return None
    from . import model_php, rest_php
    module_of = model_php.ModuleResolver(pcfg.get("modules", []), worktree)
    return (rest_php.endpoints(m["classes"], m["files"], worktree, module_of, pcfg.get("rest_app", {})),
            rest_php.client_calls(m["ts_files"], worktree))


def build(cfg: dict, m: dict, analysis_core: dict, worktree: Path) -> dict:
    """m: model.build() output (classes, class_edges, ts_files, ts_edges).
    analysis_core: {"feedback_arc_set": [["m:a", "m:b", weight], ...]} (as in analysis.json)."""
    return {
        "lcom4": lcom4(m["classes"]),
        "misplaced": misplaced(m, worktree),
        "cycle_cuts": cycle_cuts(m, analysis_core.get("feedback_arc_set", [])),
        "rest": rest(m["classes"], m["ts_files"], worktree, _php_rest(cfg, m, worktree)),
    }
