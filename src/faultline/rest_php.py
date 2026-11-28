"""REST facts for PHP apps on Nextcloud's AppFramework (repos.yaml › php.rest: appframework), in the
facts_extra.rest shapes, so the generic client ↔ server matcher links them.

Server endpoints
  - `appinfo/routes.php` (and `core/routes.php`): entries of `routes` (front page), `ocs` (OCS API) and
    `resources` / `ocs-resources` (index/show/create/update/destroy); `name: 'page#index'` → PageController::index
    of the same module.
  - attributes on controller methods: #[FrontpageRoute(verb:, url:)], #[ApiRoute(verb:, url:)] (OCS),
    #[Route(Route::TYPE_API|TYPE_FRONTPAGE, verb:, url:)].
  Path = root + url, root defaults to `/apps/<app id>` (`''` for core) and is overridden by `root`. OCS paths get
  the prefix `ocs/` (served under /ocs/v2.php).
Client calls (JS/TS/Vue)
  - generateUrl('/apps/…') → that path; generateOcsUrl('apps/…') → `ocs/…`. The verb comes from the enclosing
    `axios.<verb>(` call, or from `axios.<verb>(<var>` after `const <var> = generate…(…)`; otherwise ANY.
The app id of a module comes from `php.rest_app`: `{module glob: app id template}`, e.g. `apps/*: "{1}"`.
"""

from __future__ import annotations

import re
from collections import defaultdict
from fnmatch import fnmatch
from pathlib import Path

from . import deploy

ATTR = re.compile(r"#\[\s*(ApiRoute|FrontpageRoute|Route)\s*\(((?:[^()\]]|\([^()]*\))*)\)\s*\]")
NAMED = re.compile(r"(\w+)\s*:\s*(['\"])(.*?)\2")
FUNC = re.compile(r"\bfunction\s+(\w+)\s*\(")
ENTRY = re.compile(r"\[([^\[\]]*)\]")
PAIR = re.compile(r"""['"](\w+)['"]\s*=>\s*(['"])(.*?)\2""")
SECTION = re.compile(r"""['"](routes|ocs|resources|ocs-resources)['"]\s*=>\s*\[""")
CLIENT = re.compile(r"\b(generateUrl|generateOcsUrl)\s*\(")
AXIOS_BEFORE = re.compile(r"axios\s*\.\s*(get|post|put|delete|patch)\s*(?:<[^()]*?>)?\s*\(\s*$")
ASSIGN_BEFORE = re.compile(r"(?:const|let|var)\s+(\w+)\s*=\s*$")
RESOURCE = [("GET", "", "index"), ("GET", "/{id}", "show"), ("POST", "", "create"), ("PUT", "/{id}", "update"),
            ("DELETE", "/{id}", "destroy")]


def _camel(s: str) -> str:
    return "".join(p[:1].upper() + p[1:] for p in s.split("_"))


def _app_of(module: str, spec: dict) -> str | None:
    for glob, tmpl in sorted(spec.items()):
        if fnmatch(module, glob):
            caps = module.split("/")
            parts = [c for g, c in zip(glob.split("/"), caps) if g == "*"]
            return re.sub(r"\{(\d+)\}", lambda m: parts[int(m.group(1)) - 1], tmpl)
    return None


def _route_arrays(text: str) -> list[tuple[int, str]]:
    """Innermost-first PHP arrays holding a route (`'name' => …`); nested arrays inside a route (`requirements`,
    `defaults`) are blanked out first, so the route's own array becomes innermost."""
    out, cur = [], text
    for _ in range(6):
        found = False
        def blank(mm):
            nonlocal found
            body = mm.group(1)
            if re.search(r"""['"]name['"]\s*=>""", body):
                out.append((mm.start(), body))
            found = True
            return "(" + re.sub(r"[^\n]", " ", body) + ")"
        cur = ENTRY.sub(blank, cur)
        if not found:
            break
    return sorted(out)


def endpoints(classes: dict[str, dict], files: list[str], worktree: Path, module_of, app_spec: dict) -> list[dict]:
    from .facts_extra import _norm

    out = []
    by_module = defaultdict(dict)          # module → lower-case class name → class id
    for cid in sorted(classes):
        c = classes[cid]
        if c["lang"] == "php":
            by_module[c["module"]].setdefault(c["name"].lower(), cid)

    def add(module, app, verb, url, ocs, root, cid, file, line):
        base = root if root is not None else ("" if app == "core" else f"/apps/{app}")
        path = _norm(f"{base}/{url.lstrip('/')}")
        out.append({"method": verb.upper(), "path": ("ocs/" + path) if ocs else path, "class": cid, "file": file,
                    "line": line, "module": module})

    # attributes on controller methods
    for cid in sorted(classes):
        c = classes[cid]
        if c["lang"] != "php":
            continue
        app = _app_of(c["module"], app_spec)
        if app is None:
            continue
        text = deploy.read(worktree, c["file"])
        if "Route(" not in text:
            continue
        for mm in ATTR.finditer(text):
            kind, args = mm.group(1), mm.group(2)
            named = {k: v for k, _, v in NAMED.findall(args)}
            if "url" not in named:
                continue
            ocs = kind == "ApiRoute" or (kind == "Route" and "TYPE_API" in args)
            add(c["module"], app, named.get("verb", "GET"), named["url"], ocs, named.get("root"), cid, c["file"],
                text.count("\n", 0, mm.start()) + 1)

    # routes.php
    for f in sorted(x for x in files if x.endswith("/routes.php")):
        module = module_of(f)
        app = _app_of(module, app_spec) if module else None
        if app is None:
            continue
        text = deploy.read(worktree, f)
        secs = [(m.start(), m.group(1)) for m in SECTION.finditer(text)]
        for start, body in _route_arrays(text):
            pairs = {k: v for k, _, v in PAIR.findall(body)}
            sec = next((s for pos, s in reversed(secs) if pos < start), "routes")
            line = text.count("\n", 0, start) + 1
            if "name" in pairs and "url" in pairs and "#" in pairs["name"]:
                ctrl, action = pairs["name"].split("#", 1)
                cid = by_module[module].get((_camel(ctrl) + "Controller").lower())
                add(module, app, pairs.get("verb", "GET"), pairs["url"], sec == "ocs", pairs.get("root"),
                    cid or f"(unresolved) {pairs['name']}", f, line)
        for sec_pos, sec in secs:
            if sec not in ("resources", "ocs-resources"):
                continue
            body = text[sec_pos:]
            for rm in re.finditer(r"""['"](\w+)['"]\s*=>\s*\[\s*['"]url['"]\s*=>\s*['"]([^'"]+)['"]""", body[:4000]):
                cid = by_module[module].get((_camel(rm.group(1)) + "Controller").lower())
                for verb, suffix, _ in RESOURCE:
                    add(module, app, verb, rm.group(2) + suffix, sec == "ocs-resources", None,
                        cid or f"(unresolved) {rm.group(1)}", f, text.count("\n", 0, sec_pos + rm.start()) + 1)
    uniq = {(e["method"], e["path"], e["class"], e["line"]): e for e in out if not e["class"].startswith("(")}
    return [uniq[k] for k in sorted(uniq)]


def client_calls(ts_files: dict[str, dict], worktree: Path) -> list[dict]:
    from .facts_extra import _first_arg, _norm, _resolve

    out = []
    for fid in sorted(ts_files):
        f = ts_files[fid]
        text = deploy.read(worktree, f["file"])
        if "generate" not in text:
            continue
        for mm in CLIENT.finditer(text):
            arg = _first_arg(text, mm.end())
            path, _ = _resolve(arg, {})
            before = text[max(0, mm.start() - 120):mm.start()]
            verb = None
            ab = AXIOS_BEFORE.search(before)
            if ab:
                verb = ab.group(1)
            else:
                asg = ASSIGN_BEFORE.search(before)
                if asg:
                    after = re.search(r"axios\s*\.\s*(get|post|put|delete|patch)\s*(?:<[^()]*?>)?\s*\(\s*"
                                      + re.escape(asg.group(1)) + r"\b", text[mm.end():mm.end() + 1500])
                    verb = after.group(1) if after else None
            ocs = mm.group(1) == "generateOcsUrl"
            norm = None if path is None else _norm(("ocs/" if ocs else "") + path.lstrip("/"))
            out.append({"method": (verb or "any").upper(), "path": norm, "resolved": path is not None,
                        "expr": arg[:160], "file": f["file"], "line": text.count("\n", 0, mm.start()) + 1,
                        "module": f["module"]})
    return out
