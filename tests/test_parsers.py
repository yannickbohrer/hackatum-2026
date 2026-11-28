"""Unit tests for PHP, Ruby, JS/TSX, and Vue SFC parsers and extract dispatch."""

from __future__ import annotations

from faultline import extract, jsonio, parse_php, parse_ruby, parse_ts


PHP_SAMPLE = b"""<?php
namespace OC\\Files;

use OCP\\IUser as User;
use OCP\\Files\\{Node, Folder as F};
use function strlen;
use const PHP_EOL;

require_once __DIR__ . '/helper.php';

#[NoAdminRequired]
#[Route('/api/files')]
class FileService extends BaseService implements IFileService, ILoggerAware {
    use LoggerTrait, CacheTrait;

    private string $root;

    public function __construct(private IUser $user, protected int $limit = 10) {}

    public function getFile(string $path): ?Node {
        if ($path === '') {
            return null;
        }
        return null;
    }
}

interface IFileService extends IBase {}
trait LoggerTrait {}
enum Status: string { case Open = 'open'; }
function top_helper(): void {}
"""


def test_parse_php():
    res = parse_php.parse(PHP_SAMPLE)
    assert res["errors"] is False
    assert res["package"] == "OC\\Files"

    imp_tuples = [(i["name"], i["alias"], i["kind"]) for i in res["imports"]]
    assert ("OCP\\IUser", "User", "use") in imp_tuples
    assert ("OCP\\Files\\Node", "", "use") in imp_tuples
    assert ("OCP\\Files\\Folder", "F", "use") in imp_tuples
    assert ("strlen", "", "use_function") in imp_tuples
    assert ("PHP_EOL", "", "use_const") in imp_tuples
    assert ("./helper.php", "", "require") in imp_tuples

    by_name = {t["name"]: t for t in res["types"]}
    assert set(by_name) == {"FileService", "IFileService", "LoggerTrait", "Status"}
    svc = by_name["FileService"]
    assert svc["kind"] == "class"
    assert svc["extends"] == ["BaseService"]
    assert svc["implements"] == ["IFileService", "ILoggerAware"]
    assert svc["uses"] == ["LoggerTrait", "CacheTrait"]
    assert svc["annotations"] == ["NoAdminRequired", "Route"]
    assert svc["request_mapping"] == ["/api/files"]
    assert svc["fields"] == ["root", "user", "limit"]
    assert [m["name"] for m in svc["methods"]] == ["__construct", "getFile"]
    assert by_name["IFileService"]["kind"] == "interface"
    assert by_name["LoggerTrait"]["kind"] == "trait"
    assert by_name["Status"]["kind"] == "enum"
    assert [f["name"] for f in res["functions"]] == ["top_helper"]

    # Determinism
    assert jsonio.dumps(res) == jsonio.dumps(parse_php.parse(PHP_SAMPLE))


def test_resolve_php_psr4_and_require():
    composer = '{"autoload": {"psr-4": {"OC\\\\": "lib/private/", "OCP\\\\": "lib/public/"}}}'
    psr4 = parse_php.load_psr4(composer)
    files = {"lib/private/Files/FileService.php", "lib/public/IUser.php", "lib/private/Files/helper.php"}
    assert parse_php.resolve_php_import("OC\\Files\\FileService", psr4, files) == "lib/private/Files/FileService.php"
    assert parse_php.resolve_php_import("\\OCP\\IUser", psr4, files) == "lib/public/IUser.php"
    assert parse_php.resolve_php_import("Vendor\\External\\Pkg", psr4, files) is None
    assert parse_php.resolve_php_require("./helper.php", "lib/private/Files/FileService.php", files) == (
        "lib/private/Files/helper.php"
    )


RUBY_SAMPLE = b"""# frozen_string_literal: true
require 'json'
require_relative './helper'

module Api
  module V1
    class NotesController < ApiController
      include Concerns::Trackable
      extend ClassMethods
      prepend Wrapper

      attr_accessor :name, :status
      attr_reader :id

      before_action :authorize
      has_many :comments
      belongs_to :user

      def index
        user = User.find(params[:id])
        Api::Notes::Service.call(user) if user
      end

      def self.recent
        Note.where(status: :open)
      end
    end
  end
end

class Compact::Widget < Base::Thing
  def run
    42
  end
end

def top_fn
  true
end
"""


def test_parse_ruby():
    res = parse_ruby.parse(RUBY_SAMPLE)
    assert res["errors"] is False
    assert res["package"] == "Api"

    imp_tuples = [(i["name"], i["kind"]) for i in res["imports"]]
    assert ("json", "require") in imp_tuples
    assert ("./helper", "require_relative") in imp_tuples
    assert ("Concerns::Trackable", "include") in imp_tuples
    assert ("ClassMethods", "extend") in imp_tuples
    assert ("Wrapper", "prepend") in imp_tuples

    by_name = {t["name"]: t for t in res["types"]}
    ctrl = by_name["Api::V1::NotesController"]
    assert ctrl["kind"] == "class"
    assert ctrl["superclass"] == "ApiController"
    assert ctrl["mixins"] == ["Concerns::Trackable", "ClassMethods", "Wrapper"]
    assert ctrl["fields"] == ["name", "status", "id"]
    assert ctrl["annotations"] == ["before_action", "belongs_to", "has_many"]
    assert [m["name"] for m in ctrl["methods"]] == ["index", "self.recent"]

    widget = by_name["Compact::Widget"]
    assert widget["superclass"] == "Base::Thing"
    assert [m["name"] for m in widget["methods"]] == ["run"]
    assert [f["name"] for f in res["functions"]] == ["top_fn"]

    ref_names = {r["name"] for r in res["const_refs"]}
    assert {"ApiController", "User", "Api::Notes::Service", "Note", "Base::Thing"} <= ref_names
    assert "Compact::Widget" not in ref_names

    # Determinism
    assert jsonio.dumps(res) == jsonio.dumps(parse_ruby.parse(RUBY_SAMPLE))


def test_resolve_ruby_imports():
    files = {
        "app/controllers/api/notes_controller.rb",
        "app/models/user.rb",
        "lib/osm/helper.rb",
    }
    load_paths = ["app/controllers", "app/models", "lib"]
    assert parse_ruby.const_to_relpath("Api::NotesController") == "api/notes_controller.rb"
    assert parse_ruby.resolve_ruby_import("Api::NotesController", "const", "app/models/user.rb", load_paths, files) == (
        "app/controllers/api/notes_controller.rb"
    )
    assert parse_ruby.resolve_ruby_import("osm/helper", "require", "app/models/user.rb", load_paths, files) == (
        "lib/osm/helper.rb"
    )
    assert parse_ruby.resolve_ruby_import("./helper", "require_relative", "lib/osm/main.rb", load_paths, files) == (
        "lib/osm/helper.rb"
    )


VUE_SAMPLE = b"""<template>
  <div class="files">{{ title }}</div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import FileRow from './FileRow.vue'

function formatSize(bytes: number): string {
  if (bytes > 1024) {
    return `${bytes} B`
  }
  return '0 B'
}
</script>

<style scoped>
.files { color: red; }
</style>
"""


def test_parse_vue_and_js():
    vue = parse_ts.parse_vue(VUE_SAMPLE)
    assert vue["errors"] is False
    assert [(i["name"], i["line"]) for i in vue["imports"]] == [
        ("vue", 6),
        ("./FileRow.vue", 7),
    ]
    assert vue["functions"] == [{"name": "formatSize", "start": 9, "end": 14}]

    js_src = b"""const utils = require('./utils');
export default function render(x) {
  return <div>{x}</div>;
}
"""
    js = parse_ts.parse(js_src, jsx=True)
    assert js["errors"] is False
    assert js["imports"] == [{"name": "./utils", "line": 1, "dynamic": False}]
    assert [f["name"] for f in js["functions"]] == ["render"]

    files = {"src/FileRow.vue", "src/utils.js", "src/components/index.tsx"}
    assert parse_ts.resolve_ts_import("./FileRow.vue", "src/App.vue", [], files) == "src/FileRow.vue"
    assert parse_ts.resolve_ts_import("./utils", "src/App.js", [], files) == "src/utils.js"
    assert parse_ts.resolve_ts_import("./components", "src/App.js", [], files) == "src/components/index.tsx"


def test_extract_dispatch_all_languages(tmp_path):
    (tmp_path / "Service.php").write_bytes(PHP_SAMPLE)
    (tmp_path / "notes_controller.rb").write_bytes(RUBY_SAMPLE)
    (tmp_path / "Files.vue").write_bytes(VUE_SAMPLE)
    (tmp_path / "app.js").write_text("const a = require('./b');\nfunction f(x) { return x ? 1 : 2; }\n")

    out = extract.extract_all(
        tmp_path,
        [
            ("Files.vue", "vue"),
            ("Service.php", "php"),
            ("app.js", "js"),
            ("notes_controller.rb", "ruby"),
        ],
    )
    by_path = {e["path"]: e for e in out}
    assert by_path["Service.php"]["ccn_total"] >= 3
    assert by_path["Service.php"]["worst_fn"]["name"] == "getFile"
    assert by_path["notes_controller.rb"]["ccn_total"] >= 4
    assert by_path["notes_controller.rb"]["worst_fn"]["name"] == "index"
    assert by_path["Files.vue"]["ccn_total"] >= 2
    assert by_path["Files.vue"]["worst_fn"]["name"] == "formatSize"
    assert by_path["Files.vue"]["worst_fn"]["start"] == 9
    assert by_path["app.js"]["ccn_total"] >= 2
