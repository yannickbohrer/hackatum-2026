"""Nextcloud-like mini fixture (ADR 0018): PHP classes + declared modules, the forbidden_namespace rule, JS/Vue files."""

from __future__ import annotations

from pathlib import Path

from faultline import deploy, model_js, model_php, rules

MODULES = [
    {"match": "apps/*", "module": "apps/{id}", "id_xml": "appinfo/info.xml"},
    {"match": "core", "module": "core"},
    {"match": "lib/private/*", "module": "lib/private/{1}"},
    {"match": "lib/private", "module": "lib/private"},
    {"match": "lib/public", "module": "lib/public"},
    {"match": "lib", "module": "lib"},
]
CFG = {
    "php": {"roots": ["apps", "core", "lib"], "modules": MODULES},
    "js": {"roots": ["apps/*/src", "core/src"], "paths": {"~/*": ["*"]}},
    "rules": {"kind": "forbidden_namespace", "sources": ["apps/*"], "forbidden": ["OC\\", "OC_"],
              "except": ["OC\\Core\\Command\\Base"]},
    "non_product": ["apps/*/tests/*"],
}

FILES = {
    "composer.json": '{"autoload": {"psr-4": {"OC\\\\": "lib/private"}}}',
    "index.php": "<?php\nrequire_once __DIR__ . '/lib/base.php';\n",
    "apps/x_folder/appinfo/info.xml": "<?xml version=\"1.0\"?>\n<info>\n  <id>x</id>\n</info>\n",
    "apps/x_folder/lib/Service/UsesPrivate.php": (
        "<?php\nnamespace OCA\\X\\Service;\n\nuse OC\\Foo;\nuse OCP\\Bar;\n\n"
        "class UsesPrivate {\n  public function f(Bar $b): Foo { return new Foo(); }\n}\n"),
    "apps/x_folder/lib/Service/Inline.php": (
        "<?php\nnamespace OCA\\X\\Service;\n\nclass Inline {\n  public function f() {\n"
        "    \\OC::$server->get('x');\n    \\OC_Util::setup();\n    return new Helper();\n  }\n}\n"),
    "apps/x_folder/lib/Service/Helper.php": "<?php\nnamespace OCA\\X\\Service;\n\nclass Helper {}\n",
    "apps/x_folder/lib/Command/Cmd.php": (
        "<?php\nnamespace OCA\\X\\Command;\n\nuse OC\\Core\\Command\\Base;\n\nclass Cmd extends Base {}\n"),
    "apps/x_folder/tests/FooTest.php": "<?php\nnamespace OCA\\X\\Tests;\n\nuse OC\\Foo;\n\nclass FooTest {}\n",
    "apps/x_folder/src/main.ts": "import Comp from './components/Comp.vue'\nimport { t } from '@nextcloud/l10n'\n",
    "apps/x_folder/src/components/Comp.vue": (
        "<template>\n  <div />\n</template>\n\n<script setup lang=\"ts\">\n"
        "import { helper } from '../utils/helper.js'\nimport nav from '~/core/src/nav'\n</script>\n"),
    "apps/x_folder/src/utils/helper.ts": "export function helper() { return 1 }\n",
    "core/src/nav.js": "export default {}\n",
    "core/Command/Base.php": "<?php\nnamespace OC\\Core\\Command;\n\nclass Base {}\n",
    "lib/private/Foo.php": "<?php\nnamespace OC;\n\nclass Foo {}\n",
    "lib/private/legacy/OC_Util.php": "<?php\n\nclass OC_Util { public static function setup() {} }\n",
    "lib/public/Bar.php": "<?php\nnamespace OCP;\n\ninterface Bar {}\n",
    "lib/OC.php": "<?php\n\nclass OC { public static $server; }\n",
}


def _repo(tmp_path: Path) -> list[str]:
    for rel, text in FILES.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return sorted(FILES)


def _breaks(php: dict) -> set[tuple[str, str]]:
    rule = rules.compile(CFG)
    cls = php["classes"]
    return {(a, b) for (a, b) in php["class_edges"]
            if cls[a]["module"] != cls[b]["module"] and rule.violates(cls[a], cls[b])}


def test_php_modules_and_edges(tmp_path):
    files = _repo(tmp_path)
    php = model_php.build(CFG, tmp_path, files, deploy.non_product_globs(CFG))
    cls = php["classes"]
    assert "c:OCA\\X\\Tests\\FooTest" not in cls                       # tests are non-product
    assert cls["c:OCA\\X\\Service\\UsesPrivate"]["module"] == "apps/x"  # id from appinfo/info.xml, not the folder
    assert cls["c:OCA\\X\\Service\\UsesPrivate"]["subpackage"] == "Service"
    assert cls["c:OC\\Foo"]["module"] == "lib/private"                  # directly in lib/private
    assert cls["c:OC_Util"]["module"] == "lib/private/legacy"
    assert cls["c:OCP\\Bar"]["module"] == "lib/public" and cls["c:OCP\\Bar"]["kind"] == "interface"
    assert cls["c:OC"]["module"] == "lib"
    assert cls["c:OC\\Core\\Command\\Base"]["module"] == "core"
    e = php["class_edges"]
    assert e[("c:OCA\\X\\Service\\UsesPrivate", "c:OC\\Foo")] == 4      # the `use` line
    assert ("c:OCA\\X\\Service\\UsesPrivate", "c:OCP\\Bar") in e
    assert ("c:OCA\\X\\Service\\Inline", "c:OCA\\X\\Service\\Helper") in e   # same-namespace `new Helper()`
    assert e[("c:OCA\\X\\Service\\Inline", "c:OC")] == 6                # inline \OC::$server
    assert ("c:OCA\\X\\Service\\Inline", "c:OC_Util") in e
    assert php["stats"]["internal"] == php["stats"]["resolved"] == 3


def test_forbidden_namespace_breaks(tmp_path):
    php = model_php.build(CFG, tmp_path, _repo(tmp_path), deploy.non_product_globs(CFG))
    assert _breaks(php) == {
        ("c:OCA\\X\\Service\\UsesPrivate", "c:OC\\Foo"),     # apps/x uses OC\Foo → violation
        ("c:OCA\\X\\Service\\Inline", "c:OC"),               # global \OC service locator
        ("c:OCA\\X\\Service\\Inline", "c:OC_Util"),          # legacy OC_* class
    }                                                        # OCP\Bar and the excepted OC\Core\Command\Base: none


def test_js_and_vue_files(tmp_path):
    files = _repo(tmp_path)
    js = model_js.build(CFG, tmp_path, files, deploy.non_product_globs(CFG))
    tf = js["ts_files"]
    assert tf["f:apps/x_folder/src/components/Comp.vue"]["module"] == "apps/x"   # same module as the PHP side
    assert tf["f:core/src/nav.js"]["module"] == "core" and tf["f:core/src/nav.js"]["lang"] == "js"
    e = js["ts_edges"]
    assert e[("f:apps/x_folder/src/main.ts", "f:apps/x_folder/src/components/Comp.vue")] == 1
    # .vue <script> import resolved, with its true line in the .vue file; `.js` specifier → the .ts file
    assert e[("f:apps/x_folder/src/components/Comp.vue", "f:apps/x_folder/src/utils/helper.ts")] == 6
    assert e[("f:apps/x_folder/src/components/Comp.vue", "f:core/src/nav.js")] == 7    # `~/` alias
    assert js["stats"]["internal"] == js["stats"]["resolved"] == 3


def test_php_web_application_is_executable(tmp_path):
    files = _repo(tmp_path)
    units = deploy.composer_units(tmp_path, files)
    assert [u["executable"] for u in units] == [True]        # composer.json + index.php front controller
    units = deploy.composer_units(tmp_path, [f for f in files if f != "index.php"])
    assert [u["executable"] for u in units] == [False]


REST_FILES = {
    "apps/x_folder/appinfo/routes.php": (
        "<?php\nreturn [\n  'routes' => [\n    ['name' => 'page#index', 'url' => '/', 'verb' => 'GET'],\n  ],\n"
        "  'ocs' => [\n    ['name' => 'page#items', 'url' => '/api/v1/items/{id}', 'verb' => 'PUT',\n"
        "     'requirements' => ['id' => '\\d+']],\n  ],\n];\n"),
    "apps/x_folder/lib/Controller/PageController.php": (
        "<?php\nnamespace OCA\\X\\Controller;\n\nclass PageController {\n"
        "  #[ApiRoute(verb: 'GET', url: '/api/v1/list')]\n  public function list() {}\n}\n"),
    "apps/x_folder/src/api.ts": (
        "import axios from '@nextcloud/axios'\nimport { generateOcsUrl } from '@nextcloud/router'\n"
        "export const list = () => axios.get(generateOcsUrl('apps/x/api/v1/list'))\n"
        "export async function put(id) {\n  const url = generateOcsUrl('apps/x/api/v1/items/{id}', { id })\n"
        "  return axios.put(url, {})\n}\n"),
}


def test_rest_routes_and_client_calls(tmp_path):
    from faultline import facts_extra, rest_php

    for rel, text in {**FILES, **REST_FILES}.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    files = sorted({**FILES, **REST_FILES})
    globs = deploy.non_product_globs(CFG)
    php = model_php.build(CFG, tmp_path, files, globs)
    js = model_js.build(CFG, tmp_path, files, globs)
    module_of = model_php.ModuleResolver(MODULES, tmp_path)
    eps = rest_php.endpoints(php["classes"], files, tmp_path, module_of, {"apps/*": "{1}", "core": "core"})
    assert {(e["method"], e["path"]) for e in eps} == {
        ("GET", "apps/x"), ("PUT", "ocs/apps/x/api/v1/items/{}"), ("GET", "ocs/apps/x/api/v1/list")}
    calls = rest_php.client_calls(js["ts_files"], tmp_path)
    assert [(c["method"], c["path"], c["line"]) for c in calls] == [
        ("GET", "ocs/apps/x/api/v1/list", 3), ("PUT", "ocs/apps/x/api/v1/items/{}", 5)]
    r = facts_extra.rest(php["classes"], js["ts_files"], tmp_path, (eps, calls))
    assert r["match_rate"]["matched"] == 2
    assert {ln["server_class"] for ln in r["links"]} == {"c:OCA\\X\\Controller\\PageController"}
