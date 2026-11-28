"""Architecture rule kinds (ADR 0018): allowed_subpackages, forbidden_namespace, layers."""

from faultline import rules


def _e(module, lang="java", subpackage="", fqn="", file="", name=""):
    return {"module": module, "lang": lang, "subpackage": subpackage, "fqn": fqn, "file": file, "name": name}


def test_allowed_subpackages():
    r = rules.compile({"rules": {"kind": "allowed_subpackages", "allowed": ["api", "dto"]}})
    assert r.violates(_e("exam"), _e("quiz", subpackage="service"))
    assert not r.violates(_e("exam"), _e("quiz", subpackage="api"))
    assert not r.violates(_e("(root)"), _e("quiz", subpackage="service"))      # application shell exempt
    assert not r.violates(_e("x", lang="ts"), _e("y", lang="ts"))


def test_forbidden_namespace():
    r = rules.compile({"rules": {"kind": "forbidden_namespace", "sources": ["apps/*"], "forbidden": ["OC\\"],
                                 "except": ["OC\\Hooks\\"]}})
    assert r.violates(_e("apps/files", lang="php"), _e("lib/private/Files", lang="php", fqn="OC\\Files\\View"))
    assert not r.violates(_e("apps/files", lang="php"), _e("lib/public", lang="php", fqn="OCP\\Files\\IRootFolder"))
    assert not r.violates(_e("apps/files", lang="php"), _e("lib/private", lang="php", fqn="OC\\Hooks\\Emitter"))
    assert not r.violates(_e("core", lang="php"), _e("lib/private/Files", lang="php", fqn="OC\\Files\\View"))


def test_layers():
    r = rules.compile({"rules": {"kind": "layers",
                                 "layers": {"model": ["app/models/*"], "controller": ["app/controllers/*"]},
                                 "forbidden": [["model", "controller"], ["controller", "controller"]],
                                 "except": ["ApplicationController"]}})
    m = _e("nodes", lang="ruby", file="app/models/node.rb")
    c = _e("ways", lang="ruby", file="app/controllers/ways_controller.rb", name="WaysController")
    base = _e("(root)", lang="ruby", file="app/controllers/application_controller.rb", name="ApplicationController")
    assert r.violates(m, c)
    assert not r.violates(c, m)
    assert r.violates(_e("nodes", lang="ruby", file="app/controllers/nodes_controller.rb"), c)
    assert not r.violates(c, base)


def test_no_rules():
    assert not rules.compile({}).violates(_e("a"), _e("b"))
