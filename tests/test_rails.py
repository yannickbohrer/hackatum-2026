"""Rails mini fixture (Phase 5): resource modules, the layer rule, association and Sprockets edges."""

from __future__ import annotations

import json

from faultline import components, model_ruby, rules

FILES = {
    "app/models/application_record.rb": "class ApplicationRecord < ActiveRecord::Base\n  self.abstract_class = true\nend\n",
    "app/models/changeset.rb": (
        "class Changeset < ApplicationRecord\n"
        "  belongs_to :user\n"
        "  has_many :tags, :class_name => \"ChangesetTag\"\n"
        "  has_many :comments, class_name: \"ChangesetComment\"\n"
        "  belongs_to :target, :polymorphic => true\n"
        "  def url\n"
        "    ChangesetsController.new.url_for(self)\n"      # model → controller: a layer-rule break
        "  end\n"
        "end\n"),
    "app/models/changeset_tag.rb": "class ChangesetTag < ApplicationRecord\n  belongs_to :changeset\nend\n",
    "app/models/changeset_comment.rb": "class ChangesetComment < ApplicationRecord\n  belongs_to :changeset\nend\n",
    "app/models/user.rb": "class User < ApplicationRecord\n  has_many :changesets\nend\n",
    "app/controllers/application_controller.rb": "class ApplicationController < ActionController::Base\nend\n",
    "app/controllers/api_controller.rb": "class ApiController < ApplicationController\nend\n",
    "app/controllers/changesets_controller.rb": (
        "class ChangesetsController < ApplicationController\n"
        "  include ChangesetsHelper\n"
        "  def index\n    @changesets = Changeset.all\n  end\nend\n"),
    "app/controllers/changeset_comments_controller.rb": "class ChangesetCommentsController < ApplicationController\nend\n",
    "app/controllers/users_controller.rb": "class UsersController < ApplicationController\nend\n",
    "app/controllers/api/changesets_controller.rb": (
        "module Api\n  class ChangesetsController < ApiController\n"
        "    def show\n      Changeset.find(params[:id])\n    end\n  end\nend\n"),
    "app/controllers/api/versions_controller.rb": "module Api\n  class VersionsController < ApiController\n  end\nend\n",
    "app/helpers/changesets_helper.rb": "module ChangesetsHelper\n  def changeset_title(c)\n    c.id\n  end\nend\n",
    "app/helpers/title_helper.rb": "module TitleHelper\nend\n",
    "app/views/changesets/index.html.erb": "<h1>x</h1>\n",
    "app/assets/javascripts/application.js": "//= require jquery3\n//= require index_modules/changeset\n",
    "app/assets/javascripts/index_modules/changeset.js": "export default function () { return 1; }\n",
    "lib/bounding_box.rb": "class BoundingBox\n  def scale\n    Changeset::SCALE\n  end\nend\n",
}

CFG = {
    "name": "railsmini",
    "ruby": {"roots": ["app", "lib"], "js_root": "app/assets/javascripts", "shared_module": "application",
             "fold_namespaces": ["api"], "inflections": {}},
    "rules": {"kind": "layers",
              "layers": {"model": ["app/models/*"], "controller": ["app/controllers/*_controller.rb"],
                         "helper": ["app/helpers/*"], "lib": ["lib/*"]},
              "forbidden": [["model", "controller"], ["model", "helper"], ["controller", "controller"],
                            ["lib", "model"]],
              "except": ["ApplicationController", "ApiController"]},
}


def _build(tmp_path):
    for rel, text in FILES.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return model_ruby.build(CFG, tmp_path, sorted(FILES), [])


def test_resource_modules(tmp_path):
    rb = _build(tmp_path)
    mod = {c["file"]: c["module"] for c in rb["classes"].values()}
    # model + its prefix model + web controller + api controller + helper form one resource module
    for f in ("app/models/changeset.rb", "app/models/changeset_tag.rb", "app/controllers/changesets_controller.rb",
              "app/controllers/api/changesets_controller.rb", "app/helpers/changesets_helper.rb"):
        assert mod[f] == "changesets", f
    assert mod["app/models/changeset_comment.rb"] == "changeset_comments"   # has its own controller
    assert mod["app/models/user.rb"] == mod["app/controllers/users_controller.rb"] == "users"
    assert mod["app/controllers/api/versions_controller.rb"] == "api"      # no resource outside api/
    assert mod["app/controllers/api_controller.rb"] == "api"
    for f in ("app/models/application_record.rb", "app/controllers/application_controller.rb",
              "app/helpers/title_helper.rb"):
        assert mod[f] == "application", f
    assert mod["lib/bounding_box.rb"] == "lib"
    js = {f["file"]: f["module"] for f in rb["ts_files"].values()}
    assert js["app/assets/javascripts/index_modules/changeset.js"] == "changesets"
    assert rb["classes"]["c:Api::ChangesetsController"]["name"] == "ChangesetsController"


def test_association_and_reference_edges(tmp_path):
    rb = _build(tmp_path)
    e = rb["class_edges"]
    assert ("c:Changeset", "c:ChangesetTag") in e          # has_many with class_name
    assert e[("c:Changeset", "c:ChangesetTag")] == 3
    assert ("c:Changeset", "c:ChangesetComment") in e      # class_name: (new hash syntax)
    assert ("c:User", "c:Changeset") in e                  # has_many :changesets → Changeset
    assert ("c:Changeset", "c:User") in e                  # belongs_to :user
    assert ("c:Api::ChangesetsController", "c:ApiController") in e   # superclass, lexical lookup
    assert ("c:Api::ChangesetsController", "c:Changeset") in e
    assert ("c:ChangesetsController", "c:ChangesetsHelper") in e     # include
    assert ("c:BoundingBox", "c:Changeset") in e           # Changeset::SCALE is a use of Changeset
    st = rb["stats"]
    assert st["associations"] == 7 and st["associations_polymorphic"] == 1 and st["associations_resolved"] == 6
    # Sprockets: the in-repo require resolves, the gem asset (jquery3) does not
    assert ("f:app/assets/javascripts/application.js", "f:app/assets/javascripts/index_modules/changeset.js") \
        in rb["ts_edges"]
    assert st["js_directives"] == 2 and st["js_directives_resolved"] == 1


def test_layer_rule(tmp_path):
    rb = _build(tmp_path)
    c, rule = rb["classes"], rules.compile(CFG)
    assert rule.violates(c["c:Changeset"], c["c:ChangesetsController"])          # model → controller
    assert not rule.violates(c["c:ChangesetsController"], c["c:Changeset"])      # controller → model is fine
    assert not rule.violates(c["c:Api::ChangesetsController"], c["c:ApiController"])   # excepted base
    assert not rule.violates(c["c:ApiController"], c["c:ApplicationController"])
    assert rule.violates(c["c:BoundingBox"], c["c:Changeset"])                    # lib → model
    # the map counts the cross-module break, deterministically
    m = {"classes": c, "class_edges": rb["class_edges"], "ts_files": rb["ts_files"], "ts_edges": rb["ts_edges"]}
    groups = components.declared_groups(m, {"artifacts": []})
    assert "m:changesets" in groups and "m:changesets (web)" in groups
    g1 = components.partition_graph(groups, m, CFG, {})
    g2 = components.partition_graph(groups, m, CFG, {})
    assert json.dumps(g1, sort_keys=True, default=str) == json.dumps(g2, sort_keys=True, default=str)
    brk = {n["id"]: n["boundary_breaks_in"] for n in g1["nodes"]}
    assert brk["m:changesets"] == 1                       # lib/bounding_box.rb → Changeset (cross-module)
    # model → own controller is in the same resource module: a layer break, but not across modules
    assert g1["counts"]["boundary_breaks"] == 1


def test_inflection():
    assert model_ruby.singularize("diary_entries") == "diary_entry"
    assert model_ruby.singularize("searches") == "search"
    assert model_ruby.singularize("statuses") == "status"
    assert model_ruby.singularize("acls") == "acl"
    assert model_ruby.singularize("people", {"person": "people"}) == "person"
    assert model_ruby.pluralize("community") == "communities"
    assert model_ruby.pluralize("box") == "boxes"
    assert model_ruby.pluralize("person", {"person": "people"}) == "people"
    assert model_ruby.camelize("old_node_tag") == "OldNodeTag"
