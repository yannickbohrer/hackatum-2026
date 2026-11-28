"""Deployable-unit facts (ADR 0011): what gets built, what runs as its own process, in which runtime roles.

Read from the pinned tree, nothing executed:
  build      build manifests: Gradle, Maven, npm, angular.json, Composer, Gemfile, go.mod, .csproj, pyproject
  compose    deployment descriptors: compose services (image, build, extends, command)
Process launch lines (Procfile, Dockerfile CMD/ENTRYPOINT, k8s, systemd, cron) come from
frameworks._common.Ctx.deploy_lines. Framework-specific runtime configuration (e.g. Spring profiles)
lives only in the framework readers, which verify and never act as a generic signal (ADR 0013).

Only facts. Turning them into artifacts / role candidates happens in units.py.
Everything is sorted so the output is byte-stable for a pinned SHA.
"""

from __future__ import annotations

import fnmatch
import json
import posixpath
import re
from collections import defaultdict
from pathlib import Path

import yaml

GRADLE_DEP = re.compile(
    r"""^\s*(implementation|api|runtimeOnly|compileOnly|developmentOnly)\s*\(?\s*["']([^"':\s]+):([^"':\s]+)""", re.M)
GRADLE_PLUGIN = re.compile(r"""(?:\bid\s*\(?\s*["']([\w.\-]+)["']|apply\s+plugin:\s*["']([\w.\-]+)["'])""")
EXECUTABLE_PLUGINS = {"org.springframework.boot", "application", "war"}
JAVA_CONST = re.compile(r"static\s+final\s+String\s+(\w+)\s*=\s*([^;]+);")


# generic non-product defaults (ADR 0010); repos.yaml `non_product` adds repo-specific globs on top
DEFAULT_NON_PRODUCT = [
    "test/*", "tests/*", "*/test/*", "*/tests/*", "*/__tests__/*", "spec/*", "*/spec/*",
    "*.spec.ts", "*.spec.js", "*.test.ts", "*.test.js", "*_test.go", "*_test.py", "test_*.py", "*_spec.rb",
    "*.stories.ts", "*.stories.tsx", "*.fixtures.ts", "*test.helpers.ts", "*test-setup.ts", "*test-providers.ts",
    ".github/*", ".gitlab/*", ".idea/*", ".vscode/*", ".husky/*", ".devcontainer/*",
]


def non_product_globs(cfg: dict) -> list[str]:
    return DEFAULT_NON_PRODUCT + [g for g in cfg.get("non_product", []) if g not in DEFAULT_NON_PRODUCT]


def non_product(path: str, globs: list[str]) -> bool:
    return any(fnmatch.fnmatchcase(path, g) for g in globs)


def safe_path(worktree: Path, rel: str) -> Path | None:
    """The file, unless it is (or goes through) a symlink leaving the worktree: repo-only (ADR 0010)."""
    p = worktree / rel
    try:
        real = p.resolve()
        real.relative_to(worktree.resolve())
    except (OSError, ValueError):
        return None
    return p


def read(worktree: Path, rel: str) -> str:
    p = safe_path(worktree, rel)
    return p.read_text(errors="replace") if p is not None and p.is_file() else ""


_read = read


def strip_hash_comments(text: str) -> str:
    """Drop `#` comment lines and trailing `# …` (Dockerfiles, YAML, properties, shell)."""
    return "\n".join(re.sub(r"(^|\s)#.*$", "", line) for line in text.splitlines())


def _strip_gradle_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"(?m)//.*$", "", text)


# ---- build manifests ------------------------------------------------------------------------------

def gradle_units(worktree: Path, files: list[str]) -> list[dict]:
    settings = next((f for f in ("settings.gradle", "settings.gradle.kts") if f in files), None)
    scripts = [f for f in files if f.endswith((".gradle", ".gradle.kts")) and posixpath.basename(f) not in
               ("settings.gradle", "settings.gradle.kts")]
    if not settings and not scripts:
        return []
    root_name, includes = "", []
    if settings:
        s = _strip_gradle_comments(_read(worktree, settings))
        m = re.search(r"""rootProject\.name\s*=\s*["']([^"']+)""", s)
        root_name = m.group(1) if m else ""
        for line in re.findall(r"^\s*include\s*\(?(.+)$", s, re.M):
            includes += [p.lstrip(":").replace(":", "/") for p in re.findall(r"""["']([^"']+)["']""", line)]
    project_dirs = sorted({""} | set(includes))

    def owner(script: str) -> str:
        d = posixpath.dirname(script)
        best = ""
        for p in project_dirs:
            if p and (d == p or d.startswith(p + "/")) and len(p) > len(best):
                best = p
        return best   # scripts in gradle/ (applied from the root build) belong to the root project

    by_project = defaultdict(list)
    for f in sorted(scripts):
        by_project[owner(f)].append(f)
    units = []
    for p in project_dirs:
        plugins, deps = set(), set()
        for f in by_project.get(p, []):
            t = _strip_gradle_comments(_read(worktree, f))
            plugins |= {a or b for a, b in GRADLE_PLUGIN.findall(t)}
            deps |= {f"{g}:{a}" for _, g, a in GRADLE_DEP.findall(t)}
        name = (root_name or "root") if p == "" else p
        units.append({
            "id": f"build:gradle:{name}", "kind": "gradle", "name": name, "root": p,
            "scripts": by_project.get(p, []), "plugins": sorted(plugins),
            "executable": bool(plugins & EXECUTABLE_PLUGINS),
            "packaging": "war" if "war" in plugins else "jar",
            "external_deps": sorted(deps),
        })
    return units


def npm_units(worktree: Path, files: list[str]) -> list[dict]:
    manifests = sorted(f for f in files if posixpath.basename(f) == "package.json" and "node_modules/" not in f)
    pkgs = {}
    for f in manifests:
        try:
            pkgs[f] = json.loads(_read(worktree, f))
        except json.JSONDecodeError:
            continue
    in_repo = {d.get("name") for d in pkgs.values() if d.get("name")}
    units = []
    for f, d in pkgs.items():
        deps = {**d.get("dependencies", {}), **d.get("peerDependencies", {})}
        units.append({
            "id": f"build:npm:{d.get('name') or posixpath.dirname(f) or 'root'}", "kind": "npm",
            "name": d.get("name") or "", "root": posixpath.dirname(f), "manifest": f,
            "private": bool(d.get("private")),
            "library": any(k in d for k in ("module", "exports", "types")) or ("main" in d and "bin" not in d
                                                                            and not d.get("private")),
            "bin": sorted(d["bin"].values()) if isinstance(d.get("bin"), dict) else ([d["bin"]] if d.get("bin") else []),
            "main": d.get("main") or "",
            "internal_deps": sorted(k for k in deps if k in in_repo),
            "external_deps": sorted(k for k in deps if k not in in_repo),
            "dev_deps": len(d.get("devDependencies", {})),
        })
    return units


def angular_units(worktree: Path, files: list[str]) -> list[dict]:
    units = []
    for f in sorted(x for x in files if posixpath.basename(x) == "angular.json"):
        try:
            projects = json.loads(_read(worktree, f)).get("projects", {})
        except json.JSONDecodeError:
            continue
        base = posixpath.dirname(f)
        for name in sorted(projects):
            p = projects[name]
            units.append({
                "id": f"build:angular:{name}", "kind": "angular", "name": name, "manifest": f,
                "project_type": p.get("projectType", ""),
                "root": posixpath.join(base, p.get("root", "")).rstrip("/"),
                "source_root": posixpath.join(base, p.get("sourceRoot", "")).rstrip("/"),
            })
    return units


def maven_units(worktree: Path, files: list[str]) -> list[dict]:
    units = []
    for f in sorted(x for x in files if posixpath.basename(x) == "pom.xml"):
        t = re.sub(r"<parent>.*?</parent>", "", read(worktree, f), flags=re.S)
        aid = re.search(r"<artifactId>\s*([^<\s]+)", t)
        pack = re.search(r"<packaging>\s*([^<\s]+)", t)
        packaging = pack.group(1) if pack else "jar"
        if packaging == "pom":
            continue   # aggregator / parent
        deps = re.findall(r"<dependency>.*?<groupId>\s*([^<\s]+)\s*</groupId>.*?<artifactId>\s*([^<\s]+)", t, re.S)
        root = posixpath.dirname(f)
        units.append({"id": f"build:maven:{aid.group(1) if aid else root or 'root'}", "kind": "maven",
                      "name": aid.group(1) if aid else root or "root", "root": root, "manifest": f,
                      "executable": packaging == "war" or "spring-boot-maven-plugin" in t or "<mainClass>" in t,
                      "packaging": packaging,
                      "external_deps": sorted({f"{g}:{a}" for g, a in deps})})
    return units


def composer_units(worktree: Path, files: list[str]) -> list[dict]:
    units = []
    for f in sorted(x for x in files if posixpath.basename(x) == "composer.json" and "vendor/" not in x):
        try:
            d = json.loads(read(worktree, f))
        except json.JSONDecodeError:
            continue
        root = posixpath.dirname(f)
        units.append({"id": f"build:composer:{d.get('name') or root or 'root'}", "kind": "composer",
                      "name": d.get("name") or root or "root", "root": root, "manifest": f,
                      "executable": d.get("type", "library") == "project" or bool(d.get("bin")),
                      "bin": sorted(d["bin"]) if isinstance(d.get("bin"), list) else [],
                      "external_deps": sorted(k for k in d.get("require", {}) if "/" in k)})
    return units


def gem_units(worktree: Path, files: list[str]) -> list[dict]:
    units = []
    for f in sorted(x for x in files if posixpath.basename(x) == "Gemfile"):
        root = posixpath.dirname(f)
        t = read(worktree, f)
        rack = posixpath.join(root, "config.ru") if root else "config.ru"
        units.append({"id": f"build:gem:{root or 'root'}", "kind": "gem", "name": posixpath.basename(root) or "app",
                      "root": root, "manifest": f, "executable": rack in files,
                      "external_deps": sorted(set(re.findall(r"""^\s*gem\s+["']([^"']+)""", t, re.M)))})
    return units


def go_units(worktree: Path, files: list[str]) -> list[dict]:
    units = []
    for f in sorted(x for x in files if posixpath.basename(x) == "go.mod"):
        t = read(worktree, f)
        mod = re.search(r"^module\s+(\S+)", t, re.M)
        root = posixpath.dirname(f)
        mains = sorted({posixpath.dirname(g) for g in files if g.endswith(".go") and (not root or g.startswith(root + "/"))
                        and re.search(r"^package\s+main\b", read(worktree, g), re.M)})
        units.append({"id": f"build:go:{mod.group(1) if mod else root or 'root'}", "kind": "go",
                      "name": (mod.group(1) if mod else root or "root").split("/")[-1], "root": root, "manifest": f,
                      "executable": bool(mains), "mains": mains,
                      "external_deps": sorted(set(re.findall(r"^\s*(\S+\.\S+/\S+)\s+v", t, re.M)))})
    return units


def dotnet_units(worktree: Path, files: list[str]) -> list[dict]:
    units = []
    for f in sorted(x for x in files if x.endswith(".csproj")):
        t = read(worktree, f)
        sdk = re.search(r'<Project\s+Sdk="([^"]+)"', t)
        out = re.search(r"<OutputType>\s*(\w+)", t)
        exe = (sdk and sdk.group(1) in ("Microsoft.NET.Sdk.Web", "Microsoft.NET.Sdk.Worker")) or (
            out is not None and out.group(1).lower() in ("exe", "winexe"))
        name = posixpath.basename(f)[:-7]
        units.append({"id": f"build:dotnet:{name}", "kind": "dotnet", "name": name, "root": posixpath.dirname(f),
                      "manifest": f, "executable": bool(exe),
                      "external_deps": sorted(set(re.findall(r'<PackageReference\s+Include="([^"]+)"', t)))})
    return units


def python_units(worktree: Path, files: list[str]) -> list[dict]:
    import tomllib
    units = []
    for f in sorted(x for x in files if posixpath.basename(x) == "pyproject.toml"):
        try:
            d = tomllib.loads(read(worktree, f))
        except tomllib.TOMLDecodeError:
            continue
        proj = d.get("project", {})
        poetry = d.get("tool", {}).get("poetry", {})
        name = proj.get("name") or poetry.get("name") or posixpath.dirname(f) or "root"
        scripts = {**proj.get("scripts", {}), **poetry.get("scripts", {})}
        deps = [re.split(r"[ <>=!~;\[]", x, maxsplit=1)[0] for x in proj.get("dependencies", [])]
        deps += [k for k in poetry.get("dependencies", {}) if k != "python"]
        units.append({"id": f"build:python:{name}", "kind": "python", "name": name, "root": posixpath.dirname(f),
                      "manifest": f, "executable": bool(scripts), "bin": sorted(scripts.values()),
                      "external_deps": sorted(set(deps))})
    return units


# ---- deployment descriptors -----------------------------------------------------------------------

def _as_list(v) -> list:
    return v if isinstance(v, list) else [] if v is None else [v]


def compose_facts(worktree: Path, files: list[str]) -> list[dict]:
    docs = {}
    for f in sorted(x for x in files if x.endswith((".yml", ".yaml"))):
        try:
            d = yaml.safe_load(_read(worktree, f))
        except yaml.YAMLError:
            continue
        if isinstance(d, dict) and isinstance(d.get("services"), dict):
            docs[f] = d

    out = []
    for f, d in docs.items():
        services = []
        for name in sorted(d["services"]):
            s = d["services"][name] or {}
            build = s.get("build")
            ext = s.get("extends") if isinstance(s.get("extends"), dict) else None
            cmd = s.get("command") or s.get("entrypoint") or ""
            ctx = dockerfile = ""
            if build:
                c = build.get("context", ".") if isinstance(build, dict) else str(build)
                ctx = posixpath.normpath(posixpath.join(posixpath.dirname(f), c))
                ctx = "" if ctx == "." else ctx
                df = build.get("dockerfile", "Dockerfile") if isinstance(build, dict) else "Dockerfile"
                dockerfile = posixpath.normpath(posixpath.join(ctx, df)) if ctx else posixpath.normpath(df)
            services.append({
                "name": name, "image": s.get("image") or "",
                "build_context": ctx if build else None, "dockerfile": dockerfile,
                "extends": f"{ext.get('file', posixpath.basename(f))}#{ext.get('service', name)}" if ext else "",
                "command": " ".join(map(str, cmd)) if isinstance(cmd, list) else str(cmd),
            })
        out.append({"file": f, "services": services})
    return out


# ---- entry point ----------------------------------------------------------------------------------

def discover(cfg: dict, worktree: Path, files: list[str], classes: dict[str, dict] | None = None) -> dict:
    globs = non_product_globs(cfg)
    prod = [f for f in files if not non_product(f, globs)]
    readers = (gradle_units, maven_units, npm_units, angular_units, composer_units, gem_units, go_units,
               dotnet_units, python_units)
    return {
        "non_product_globs": globs,
        "files": {"total": len(files), "product": len(prod)},
        "build": sorted((u for r in readers for u in r(worktree, prod)), key=lambda u: u["id"]),
        "compose": compose_facts(worktree, prod),
    }
