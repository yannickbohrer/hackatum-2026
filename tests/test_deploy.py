"""Deployment facts: build manifests (all readers), compose services, non-product defaults, repo-only reads."""

import json
import os
from pathlib import Path

from faultline import deploy


def _write(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


def _repo(tmp_path: Path) -> list[str]:
    files = {
        "settings.gradle": 'rootProject.name = "Shop"\n',
        "build.gradle": 'plugins {\n  id "java"\n  id "org.springframework.boot" version "3"\n}\n'
                        'dependencies {\n  implementation "org.postgresql:postgresql:42"\n'
                        '  // implementation "commented:out:1"\n}\n',
        "gradle/war.gradle": 'apply plugin: "war"\n',
        "package.json": json.dumps({"name": "shop-web", "private": True,
                                    "dependencies": {"@acme/ui": "workspace:*", "rxjs": "7"}}),
        "packages/ui/package.json": json.dumps({"name": "@acme/ui", "main": "index.js",
                                                "peerDependencies": {"@angular/core": "20"}}),
        "tools/cli/package.json": json.dumps({"name": "shop-cli", "bin": {"shop": "bin/shop.js"}}),
        "angular.json": json.dumps({"projects": {"shop": {"projectType": "application", "root": "",
                                                          "sourceRoot": "src/main/webapp"}}}),
        "billing/pom.xml": "<project><parent><artifactId>parent</artifactId></parent><artifactId>billing</artifactId>"
                           "<packaging>war</packaging><dependencies><dependency><groupId>io.x</groupId>"
                           "<artifactId>y</artifactId></dependency></dependencies></project>",
        "php/composer.json": json.dumps({"name": "acme/portal", "type": "project", "require": {"php": "8", "a/b": "1"}}),
        "gosvc/go.mod": "module github.com/acme/gosvc\n\nrequire github.com/x/y v1.0.0\n",
        "gosvc/cmd/api/main.go": "package main\n\nfunc main() {}\n",
        "deploy/prod.yml": "services:\n  app:\n    build:\n      context: ..\n      dockerfile: deploy/Dockerfile\n"
                           "  worker:\n    image: acme/shop\n    command: [\"java\", \"-cp\", \"app.jar\", \"shop.worker.Main\"]\n"
                           "  db:\n    image: postgres:16\n",
        "src/test/deploy/test.yml": "services:\n  e2e:\n    image: playwright\n",
        "src/main/webapp/app.spec.ts": "x",
    }
    for rel, text in files.items():
        _write(tmp_path, rel, text)
    return sorted(files)


def test_discover(tmp_path):
    files = _repo(tmp_path)
    d = deploy.discover({"non_product": ["src/test/*"]}, tmp_path, files)
    build = {u["id"]: u for u in d["build"]}

    g = build["build:gradle:Shop"]
    assert g["executable"] and g["packaging"] == "war"
    assert g["external_deps"] == ["org.postgresql:postgresql"]          # commented dependency ignored
    assert build["build:npm:shop-web"]["internal_deps"] == ["@acme/ui"]
    assert build["build:npm:@acme/ui"]["library"] and not build["build:npm:@acme/ui"]["bin"]
    assert build["build:npm:shop-cli"]["bin"] == ["bin/shop.js"] and not build["build:npm:shop-cli"]["library"]
    assert build["build:angular:shop"]["source_root"] == "src/main/webapp"
    mv = build["build:maven:billing"]                                     # parent artifactId not taken
    assert mv["executable"] and mv["external_deps"] == ["io.x:y"]
    assert build["build:composer:acme/portal"]["executable"]
    assert build["build:composer:acme/portal"]["external_deps"] == ["a/b"]
    assert build["build:go:github.com/acme/gosvc"]["mains"] == ["gosvc/cmd/api"]

    compose = {c["file"]: {s["name"]: s for s in c["services"]} for c in d["compose"]}
    assert "src/test/deploy/test.yml" not in compose                     # non-product excluded
    prod = compose["deploy/prod.yml"]
    assert prod["app"]["build_context"] == "" and prod["app"]["dockerfile"] == "deploy/Dockerfile"
    assert prod["worker"]["command"] == "java -cp app.jar shop.worker.Main"
    assert prod["db"]["build_context"] is None
    assert "spring" not in d                                              # framework facts live in the readers
    assert d["files"]["product"] == len(files) - 2                        # test compose + *.spec.ts (default)


def test_non_product_defaults_and_repo_globs():
    globs = deploy.non_product_globs({"non_product": ["docs/*"]})
    assert deploy.non_product("web/app/x.spec.ts", globs)
    assert deploy.non_product("app/course-home/test/course-home.fixtures.ts", globs)
    assert deploy.non_product(".github/workflows/ci.yml", globs)
    assert deploy.non_product("docs/index.md", globs)
    assert not deploy.non_product("src/main/java/shop/Order.java", globs)


def test_reads_never_leave_the_worktree(tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("secret")
    repo = tmp_path / "repo"
    repo.mkdir()
    os.symlink(outside, repo / "link.txt")
    (repo / "ok.txt").write_text("fine")
    assert deploy.read(repo, "link.txt") == ""
    assert deploy.read(repo, "ok.txt") == "fine"


def test_strip_hash_comments():
    assert deploy.strip_hash_comments("RUN ./gradlew build # bootWar\n# CMD java -jar x.war\nCMD run") \
        == "RUN ./gradlew build\n\nCMD run"


def test_only_production_deployment_files_count():
    nonprod = ["deploy/docker/app-dev.yml", "deployment/docker/config/dev.env", "helm/app/ci/base-values.yaml",
               "helm/app/values-docker-desktop.yaml", "deploy/staging/compose.yml", "Procfile.dev",
               "deploy/docker/app-migration-check.yml"]
    prod = ["deploy/docker/app-prod.yml", "helm/app/templates/worker/statefulset.yaml", "Procfile",
            "deploy/docker/config/prod.env", "src/main/java/shop/dev/DevTools.java"]   # code is never a descriptor
    assert all(deploy.non_production_deployment(f) for f in nonprod)
    assert not any(deploy.non_production_deployment(f) for f in prod)


HELPERS = '''{{- define "app.name" -}}shop{{- end }}
{{- define "app.profiles" -}}
prod,core
{{- range .Values.extra -}},{{ . }}{{- end -}}
{{- end }}
{{- define "app.podSpec" -}}
containers:
  - name: app
    image: "{{ .Values.image }}"
    command: ["sh", "-c"]
    args: ["exec java -jar /opt/app/Shop.jar"]
    env:
      - name: SPRING_PROFILES_ACTIVE
        value: "{{ include "app.profiles" . }}"
{{- with .Values.extraEnv }}
      {{- toYaml . | nindent 6 }}
{{- end }}
{{- end }}
'''


def test_helm_workloads_with_includes(tmp_path):
    files = {
        "helm/app/Chart.yaml": "name: app\n",
        "helm/app/templates/_helpers.tpl": HELPERS,
        "helm/app/templates/core/statefulset.yaml":
            'apiVersion: apps/v1\nkind: StatefulSet\nmetadata:\n  name: {{ include "app.name" . }}-core\n'
            'spec:\n  template:\n    spec:\n      {{- include "app.podSpec" . | nindent 6 }}\n',
        "helm/app/templates/worker/statefulset.yaml":
            'apiVersion: apps/v1\nkind: StatefulSet\nmetadata:\n  name: {{ include "app.name" . }}-worker\n'
            'spec:\n  template:\n    spec:\n      containers:\n        - name: worker\n'
            '          image: "{{ .Values.image }}"\n          args: ["exec java -jar /opt/app/Shop.jar"]\n'
            '          env:\n            - name: SPRING_PROFILES_ACTIVE\n              value: "prod,worker"\n'
            '{{- if .Values.debug }}\n            - name: DEBUG\n              value: "1"\n{{- end }}\n',
    }
    for rel, text in files.items():
        _write(tmp_path, rel, text)
    w = {x["file"].split("/")[3]: x for x in deploy.k8s_workloads(tmp_path, sorted(files))}
    core, worker = w["core"]["containers"][0], w["worker"]["containers"][0]
    assert "Shop.jar" in core["command"] and core["env"]["SPRING_PROFILES_ACTIVE"].startswith("prod,core")
    assert "Shop.jar" in worker["command"] and worker["env"]["SPRING_PROFILES_ACTIVE"] == "prod,worker"
