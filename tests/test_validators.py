"""Validators drop judgments that cite outside snippets, invent names or numbers, or break tactic rules."""

import copy

from faultline.explain import stub_judge, validate_judgment

PAYLOAD = {
    "finding": {"rank": 1, "dimension": "coupling", "score": 1.2,
                "entity": {"id": "c:a.b.Foo", "kind": "class", "name": "Foo", "module": "core", "file": "Foo.java"}},
    "facts": [{"id": "exposure", "value": 12, "percentile": 0.99, "converging": True,
               "label": "12% of its classes are used by other modules"},
              {"id": "fan_in_modules", "value": 7, "percentile": 0.98, "converging": True,
               "label": "imported from 7 other modules"}],
    "snippets": [{"id": "s1", "file": "Foo.java", "start": 10, "end": 14,
                  "code": "10: public class Foo {\n11:   void save() { repo.persist(x); }\n12:   int load() { return 1; }\n13:   void notifyAll2() { bus.send(); }\n14: }"}],
    "modules": ["core", "exam"],
}
MODULES = ["core", "exam"]


def ok_judgment():
    return stub_judge(copy.deepcopy(PAYLOAD))


def test_stub_passes():
    errs, stats = validate_judgment(ok_judgment(), PAYLOAD, MODULES)
    assert errs == [] and stats == {"total": 2, "verified": 2}


def test_citation_outside_snippet_is_dropped():
    j = ok_judgment()
    j["root_cause_diagnosis"]["citations"] = [{"snippet": "s1", "start": 9, "end": 12}]
    assert any("citation" in e for e in validate_judgment(j, PAYLOAD, MODULES)[0])


def test_invented_identifier_is_dropped():
    j = ok_judgment()
    j["root_cause_diagnosis"]["text"] = "`Foo.deleteEverything` mixes concerns"
    assert any("deleteEverything" in e for e in validate_judgment(j, PAYLOAD, MODULES)[0])


def test_invented_number_is_dropped():
    j = ok_judgment()
    j["symptom_summary"] = "Imported by 284 classes."
    assert any("284" in e for e in validate_judgment(j, PAYLOAD, MODULES)[0])


def test_tactic_rules():
    j = ok_judgment()
    j["first_cut_refactor"]["tactic"] = "invert_dependency"
    assert any("back-edge" in e for e in validate_judgment(j, PAYLOAD, MODULES)[0])
    j["first_cut_refactor"]["tactic"] = "split_class"
    j["first_cut_refactor"]["method_groups"] = [["save"], ["load"]]
    assert validate_judgment(j, PAYLOAD, MODULES)[0] == []
    j["first_cut_refactor"]["method_groups"] = [["save"], ["ghost"]]
    assert validate_judgment(j, PAYLOAD, MODULES)[0]
    j["first_cut_refactor"]["tactic"] = "move_class"
    j["first_cut_refactor"]["target_module"] = "nowhere"
    assert any("move_class" in e for e in validate_judgment(j, PAYLOAD, MODULES)[0])
