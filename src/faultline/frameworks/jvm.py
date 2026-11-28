"""JVM frameworks: Spring Boot (profiles), Ktor, Micronaut, Quarkus (main classes / modules)."""

from __future__ import annotations

import posixpath
import re
from collections import defaultdict

from ._common import Ctx, alone, collapse, ev, line_of, nearest_dir, role

BUILD_FILES = ("build.gradle", "build.gradle.kts", "pom.xml")
# environment / infrastructure profiles: they select an environment, never a role
ENV_PROFILES = {
    "prod", "production", "dev", "development", "test", "testing", "docker", "local", "k8s", "kubernetes",
    "cloud", "heroku", "e2e", "staging", "stage", "qa", "ci", "default", "openapi", "api-docs", "swagger",
    "no-liquibase", "debug", "native", "h2", "mysql", "postgres", "postgresql", "integration",
}
JAVA_CONST = re.compile(r"static\s+final\s+String\s+(\w+)\s*=\s*([^;]+);")
MAIN_JAVA = re.compile(r"public\s+static\s+void\s+main\s*\(")
MAIN_KT = re.compile(r"^fun\s+main\s*\(", re.M)


def _build_with(ctx: Ctx, needle: str) -> list[str]:
    return [f for f in ctx.by_name(*BUILD_FILES) if needle in ctx.text(f)]


def _sources(ctx: Ctx) -> list[str]:
    return ctx.by_ext(".java", ".kt")


def _mains(ctx: Ctx, files: list[str]) -> list[tuple[str, int]]:
    out = []
    for f in files:
        t = ctx.text(f)
        rx = MAIN_KT if f.endswith(".kt") else MAIN_JAVA
        n = line_of(t, rx)
        if n:
            out.append((f, n))
    return out


def _module_dirs(build: list[str]) -> list[str]:
    return sorted({posixpath.dirname(b) for b in build})


def _main_roles(ctx: Ctx, build: list[str], files: list[str], marker: re.Pattern | None, what: str) -> list[dict]:
    """One process role per main entry point (grouped by build module); name = module dir or class."""
    mods = _module_dirs(build)
    mains = [(f, n) for f, n in _mains(ctx, files) if marker is None or marker.search(ctx.text(f))]
    by_mod = defaultdict(list)
    for f, n in mains:
        by_mod[nearest_dir(f, mods)].append((f, n))
    roles = []
    for mod, items in sorted(by_mod.items()):
        for f, n in items:
            cls = posixpath.splitext(posixpath.basename(f))[0]
            name = cls if len(by_mod) == 1 else f"{posixpath.basename(mod) or 'root'}:{cls}"
            stem = re.escape(cls)
            dep = ctx.deployed(rf"{stem}|{re.escape(posixpath.basename(mod))}\.jar") if mod else ctx.deployed(stem)
            roles.append(role(name, "process", collapse([f]) if mod == "" else [mod],
                              [ev(f, n, f"{what} entry point")] + dep, alone(dep)))
    return roles


# ---- Spring ---------------------------------------------------------------------------------------

def _balanced_args(text: str, start: int) -> str:
    depth, i, in_str = 0, start, False
    while i < len(text):
        ch = text[i]
        if in_str:
            if ch == "\\":
                i += 1
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return text[start + 1:i]
        i += 1
    return ""


def _strip_annotations(text: str) -> str:
    """Remove leading annotations (with balanced argument lists) from a declaration head."""
    out, i = [], 0
    while i < len(text):
        m = re.compile(r"@[\w.]+").match(text, i)
        if m:
            j = m.end()
            k = j
            while k < len(text) and text[k] in " \t\r\n":
                k += 1
            if k < len(text) and text[k] == "(":
                args = _balanced_args(text, k)
                j = k + len(args) + 2
            i = j
            continue
        out.append(text[i])
        i += 1
    return "".join(out)


def _eval_const(expr: str, consts: dict[str, str]) -> str | None:
    parts = []
    for tok in re.findall(r'"(?:[^"\\]|\\.)*"|[\w.]+|\+', expr):
        if tok == "+":
            continue
        if tok.startswith('"'):
            parts.append(tok[1:-1])
        else:
            v = consts.get(tok.split(".")[-1])
            if v is None:
                return None
            parts.append(v)
    return "".join(parts)


def _split_top(s: str) -> list[str]:
    out, depth, cur, in_str = [], 0, "", False
    for ch in s:
        if ch == '"':
            in_str = not in_str
        if not in_str:
            depth += ch in "({[" and 1 or 0
            depth -= ch in ")}]" and 1 or 0
            if ch == "," and depth == 0:
                out.append(cur)
                cur = ""
                continue
        cur += ch
    return out + ([cur] if cur.strip() else [])


def _profile_expressions(raw: str, consts: dict[str, str]) -> list[str]:
    raw = re.sub(r"^\s*value\s*=\s*", "", raw.strip())
    if raw.startswith("{") and raw.endswith("}"):
        items = _split_top(raw[1:-1])
    else:
        items = [raw]
    out = []
    for it in items:
        it = it.strip()
        if not it:
            continue
        v = _eval_const(it, consts)
        if v is not None:
            out.append(v)
    return out


def _literals(expr: str) -> list[tuple[str, bool]]:
    """Profile names in a Spring profile expression with their polarity (True = negated)."""
    toks = re.findall(r"[()!&|]|[^\s()!&|]+", expr)
    pos = 0
    out: list[tuple[str, bool]] = []

    def or_expr(neg):
        nonlocal pos
        and_expr(neg)
        while pos < len(toks) and toks[pos] == "|":
            pos += 1
            and_expr(neg)

    def and_expr(neg):
        nonlocal pos
        not_expr(neg)
        while pos < len(toks) and toks[pos] == "&":
            pos += 1
            not_expr(neg)

    def not_expr(neg):
        nonlocal pos
        if pos >= len(toks):
            return
        t = toks[pos]
        if t == "!":
            pos += 1
            not_expr(not neg)
        elif t == "(":
            pos += 1
            or_expr(neg)
            if pos < len(toks) and toks[pos] == ")":
                pos += 1
        elif t in ")&|":
            pos += 1
        else:
            pos += 1
            out.append((t, neg))

    while pos < len(toks):
        or_expr(False)
        if pos < len(toks) and toks[pos] in ")&|":
            pos += 1
    return out


def _profile_tokens(value: str) -> list[str]:
    return sorted({p.strip() for p in re.split(r"[,\s]+", value.strip().strip("'\"")) if p.strip()})


def _deployed_profile_sets(ctx: Ctx) -> list[tuple[tuple[str, ...], str, int]]:
    sets: list[tuple[tuple[str, ...], str, int]] = []
    rx_env = re.compile(r"^\s*(?:export\s+)?SPRING_PROFILES_ACTIVE\s*[=:]\s*(.+)$", re.M)
    rx_arg = re.compile(r"--spring\.profiles\.active[= ]([\w,\-]+)")
    groups: dict[str, list[str]] = {}
    for f in ctx.files:
        base = posixpath.basename(f)
        is_env = base == ".env" or base.endswith(".env") or ".env." in base
        is_yaml = base.endswith((".yml", ".yaml"))
        is_props = base.endswith(".properties")
        if not (is_env or is_yaml or is_props or base.lower().startswith(("dockerfile", "procfile"))):
            continue
        t = ctx.text(f)
        if "SPRING_PROFILES_ACTIVE" in t:
            for m in rx_env.finditer(t):
                val = m.group(1).split("#")[0]
                toks = _profile_tokens(val)
                if toks and not any("$" in x for x in toks):
                    sets.append((tuple(toks), f, t.count("\n", 0, m.start()) + 1))
        for m in rx_arg.finditer(t):
            sets.append((tuple(_profile_tokens(m.group(1))), f, t.count("\n", 0, m.start()) + 1))
        if (is_yaml or is_props) and posixpath.basename(f).startswith(("application", "bootstrap")):
            if is_props:
                for m in re.finditer(r"^spring\.profiles\.(active|include)\s*=\s*(.+)$", t, re.M):
                    sets.append((tuple(_profile_tokens(m.group(2))), f, t.count("\n", 0, m.start()) + 1))
                for m in re.finditer(r"^spring\.profiles\.group\.([\w\-]+)\s*=\s*(.+)$", t, re.M):
                    groups[m.group(1)] = _profile_tokens(m.group(2))
                continue
            docs = []
            try:
                import yaml as _y
                docs = [d for d in _y.safe_load_all(t) if isinstance(d, dict)]
            except Exception:   # noqa: BLE001 - templated yaml (${...}) is common
                docs = []
            for d in docs:
                sp = ((d.get("spring") or {}).get("profiles") or {}) if isinstance(d.get("spring"), dict) else {}
                if not isinstance(sp, dict):
                    continue
                for key in ("active", "include"):
                    v = sp.get(key)
                    if isinstance(v, list):
                        v = ",".join(str(x) for x in v)
                    if isinstance(v, str) and "$" not in v:
                        sets.append((tuple(_profile_tokens(v)), f, line_of(t, rf"\b{key}\s*:") or 1))
                g = sp.get("group")
                if isinstance(g, dict):
                    for k, v in g.items():
                        groups[str(k)] = sorted(str(x) for x in (v if isinstance(v, list) else str(v).split(",")))
    # Kubernetes / Helm workloads: `- name: SPRING_PROFILES_ACTIVE` + `value: …` (Helm includes expanded)
    from ..deploy import k8s_workloads
    for w in k8s_workloads(ctx.root, ctx.files):
        for c in w["containers"]:
            val = re.sub(r"\{\{.*?\}\}", "", c["env"].get("SPRING_PROFILES_ACTIVE", ""))
            toks = _profile_tokens(val)
            if toks and not any("$" in x for x in toks):
                sets.append((tuple(toks), w["file"], line_of(ctx.text(w["file"]), r"SPRING_PROFILES_ACTIVE") or 1))
    expanded = []
    for toks, f, n in sets:
        full = set(toks)
        for _ in range(3):
            for g, members in groups.items():
                if g in full:
                    full |= set(members)
        expanded.append((tuple(sorted(full)), f, n))
    return sorted(set(expanded))


def spring(ctx: Ctx):
    build = _build_with(ctx, "org.springframework.boot")
    src = _sources(ctx)
    apps = [f for f in src if "@SpringBootApplication" in ctx.text(f)]
    if not build and not apps:
        return None
    consts: dict[str, str] = {}
    raw_consts: dict[str, str] = {}
    profiled: list[tuple[str, int, str]] = []          # (file, line, raw args)
    for f in src:
        t = ctx.text(f)
        if "static final String" in t and "PROFILE" in t.upper():
            for name, expr in JAVA_CONST.findall(t):
                raw_consts.setdefault(name, expr.strip())
        idx = t.find("@Profile(")
        while idx != -1:
            args = _balanced_args(t, idx + len("@Profile"))
            # class-level only: the declaration up to the next '{' must be a type, not a method
            after = _strip_annotations(t[idx + len("@Profile") + len(args) + 2: idx + 4000])
            head = re.split(r"[{;]", after, maxsplit=1)[0]
            if re.search(r"\b(class|interface|record|enum)\s+\w+", head):
                profiled.append((f, t.count("\n", 0, idx) + 1, args))
            idx = t.find("@Profile(", idx + 1)
    for _ in range(6):
        for name, expr in sorted(raw_consts.items()):
            if name not in consts:
                v = _eval_const(expr, consts)
                if v is not None:
                    consts[name] = v

    # per class: positive and negated profile names
    gated: dict[str, list[tuple[str, int, str]]] = defaultdict(list)    # profile -> [(file, line, expr)]
    negated_with: dict[str, set[str]] = defaultdict(set)                # profile -> profiles negated alongside
    for f, n, args in profiled:
        exprs = _profile_expressions(args, consts)
        lits = [lit for e in exprs for lit in _literals(e)]
        pos = sorted({p for p, neg in lits if not neg and p not in ENV_PROFILES})
        neg = sorted({p for p, neg in lits if neg and p not in ENV_PROFILES})
        label = " | ".join(exprs) if exprs else args
        for p in pos:
            gated[p].append((f, n, label))
            negated_with[p] |= set(neg)
    roles = []
    for f in apps:
        n = line_of(ctx.text(f), r"@SpringBootApplication")
        if len(apps) > 1:
            cls = posixpath.splitext(posixpath.basename(f))[0]
            roles.append(role(f"app:{cls}", "process", collapse([f]), [ev(f, n, "@SpringBootApplication")],
                              alone(ctx.deployed(re.escape(cls)))))
    if gated:
        sets = _deployed_profile_sets(ctx)
        bulk = sorted(gated, key=lambda p: (-len(gated[p]), p))[0]
        for p in sorted(gated):
            items = gated[p]
            with_p = [(s, f, n) for s, f, n in sets if p in s]
            alone_sets = [(s, f, n) for s, f, n in with_p if bulk not in s]
            evidence = [ev(f, n, f"@Profile({label})") for f, n, label in items[:3]]
            evidence.append(ev(items[0][0], None, f"gates {len(items)} classes"))
            evidence += [ev(f, n, "deployed profiles: " + ",".join(s)) for s, f, n in (alone_sets or with_p)[:3]]
            if p == bulk:
                kind, dep = "process", (True if with_p else None)
                evidence.append(ev(items[0][0], None, "main profile (gates the most classes)"))
            elif alone_sets:
                kind, dep = "process", True
            elif bulk in negated_with[p]:
                kind, dep = "process", (False if with_p else None)
                evidence.append(ev(items[0][0], None, f"gated against the main profile (!{bulk})"))
            else:
                kind, dep = "switch", (False if with_p else None)
            roles.append(role(p, kind, collapse(f for f, _, _ in items), evidence, dep))
    return build + apps[:2], roles


# ---- Ktor / Micronaut / Quarkus -------------------------------------------------------------------

def ktor(ctx: Ctx):
    build = _build_with(ctx, "io.ktor")
    src = _sources(ctx)
    if not build:
        return None
    marker = re.compile(r"embeddedServer\s*\(|EngineMain|io\.ktor")
    roles = _main_roles(ctx, build, src, marker, "Ktor")
    for f in ctx.by_name("application.conf"):
        t = ctx.text(f)
        m = re.search(r"modules\s*=\s*\[([^\]]*)\]", t)
        if m:
            for mod in re.findall(r"[\w.]+", m.group(1)):
                roles.append(role(f"module:{mod.split('.')[-1]}", "switch", [f],
                                  [ev(f, line_of(t, re.escape(mod)), f"ktor.application.modules: {mod}")]))
    return build, roles


def micronaut(ctx: Ctx):
    build = _build_with(ctx, "io.micronaut")
    if not build:
        return None
    src = _sources(ctx)
    roles = _main_roles(ctx, build, src, re.compile(r"Micronaut\s*\.\s*(run|build)"), "Micronaut")
    for f in ctx.grep(src, r'@Requires\s*\(\s*env\s*='):
        t = ctx.text(f)
        for m in re.finditer(r'@Requires\s*\(\s*env\s*=\s*\{?\s*"([\w\-]+)"', t):
            if m.group(1) not in ENV_PROFILES:
                roles.append(role(f"env:{m.group(1)}", "switch", collapse([f]),
                                  [ev(f, t.count("\n", 0, m.start()) + 1, f"@Requires(env = {m.group(1)})")]))
    return build, roles


def quarkus(ctx: Ctx):
    build = _build_with(ctx, "io.quarkus")
    if not build:
        return None
    src = _sources(ctx)
    roles = []
    qmain = ctx.grep(src, r"@QuarkusMain")
    for f in qmain:
        t = ctx.text(f)
        m = re.search(r'@QuarkusMain\s*\(\s*name\s*=\s*"([^"]+)"', t)
        cls = m.group(1) if m else posixpath.splitext(posixpath.basename(f))[0]
        dep = ctx.deployed(rf"quarkus\.package\.main-class|{re.escape(cls)}")
        roles.append(role(cls, "process", collapse([f]), [ev(f, line_of(t, "@QuarkusMain"), "@QuarkusMain")] + dep,
                          alone(dep)))
    mods = _module_dirs(build)
    if len(mods) > 1 and not qmain:   # multi-module: every Quarkus application module is its own process
        for b in build:
            mod = posixpath.dirname(b)
            if mod and ctx.grep([b], r"io\.quarkus"):
                dep = ctx.deployed(re.escape(posixpath.basename(mod)))
                roles.append(role(posixpath.basename(mod), "process", [mod], [ev(b, None, "Quarkus module")] + dep,
                                  alone(dep)))
    return build, roles
