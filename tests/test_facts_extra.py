"""Extra facts: parse_java method facts, LCOM4, misplaced shares, cheapest cycle cuts, REST links."""

import json
from pathlib import Path

from faultline import facts_extra, parse_java

ORDER = b"""package shop.order;
@Service
class OrderService {
  private final Repo repo; private final Mailer mailer; private int count;
  public OrderService(Repo r, Mailer m) { this.repo = r; this.mailer = m; }
  public void place(Order o) { repo.save(o); count++; audit(); }
  private void audit() { this.count = count + 1; }
  public void notifyCustomer(Order o) { mailer.send(o); }
  public static OrderService of() { return null; }
  public int getCount() { return count; }
  public String toString() { return "x" + repo + mailer; }
}
"""

RESOURCE = b"""package shop.exam.web;
@RestController
@RequestMapping("api/exam/")
class ExamResource {
  @GetMapping("courses/{courseId}/exams/{examId}/announcements")
  public List<A> announcements(@PathVariable long courseId, @PathVariable long examId) { return null; }
  @PostMapping(value = Constants.EXAMS)
  public void create() {}
  @RequestMapping(method = RequestMethod.DELETE, path = {"courses/{id}", "legacy/{id}"})
  public void delete() {}
}
"""

CONSTANTS = b"""package shop;
class Constants {
  public static final String BASE = "courses/{courseId}";
  public static final String EXAMS = BASE + "/exams";
}
"""

SERVICE_TS = """import { HttpClient } from '@angular/common/http';
@Injectable({ providedIn: 'root' })
export class ExamManagementService {
    public resourceUrl = 'api/exam/courses';
    constructor(private http: HttpClient) {}
    announcements(courseId: number, examId: number) {
        return this.http.get<A[]>(`${this.resourceUrl}/${courseId}/exams/${examId}/announcements`);
    }
    create(courseId: number, exam: Exam) {
        return this.http.post<Exam>(this.resourceUrl + '/' + courseId + '/exams', exam, { observe: 'response' });
    }
    remove(id: number) {
        return this.http.delete<void>(`api/exam/courses/${id}`);
    }
    unknown(url: string) {
        return this.http.get(url);
    }
}
"""


def _cls(src: bytes, module: str, path: str) -> tuple[str, dict]:
    parsed = parse_java.parse(src)
    t = parsed["types"][0]
    fqn = f"{parsed['package']}.{t['name']}"
    return f"c:{fqn}", {"id": f"c:{fqn}", "name": t["name"], "kind": t["kind"], "types": parsed["types"],
                        "file": path, "module": module, "annotations": t["annotations"], "subpackage": ""}


def test_parse_java_method_facts():
    t = parse_java.parse(ORDER)["types"][0]
    m = {x["name"]: x for x in t["methods"]}
    assert m["OrderService"]["constructor"] and not m["place"]["constructor"]
    assert m["place"]["uses_fields"] == ["count", "repo"] and m["place"]["calls"] == ["audit"]
    assert m["audit"]["uses_fields"] == ["count"]                    # `this.count` and bare `count`
    assert m["of"]["static"]
    r = parse_java.parse(RESOURCE)["types"][0]
    assert r["request_mapping_raw"] == '"api/exam/"'
    rm = {x["name"]: x for x in r["methods"]}
    assert rm["announcements"]["mapping"]["verb"] == "GET"
    assert rm["delete"]["mapping"] == {"annotation": "RequestMapping", "verb": None,
                                       "raw": 'method = RequestMethod.DELETE, path = {"courses/{id}", "legacy/{id}"}'}


def test_lcom4():
    cid, c = _cls(ORDER, "order", "src/main/java/shop/order/OrderService.java")
    r = facts_extra.lcom4({cid: c})[cid]
    # place+audit share `count` (and call), notifyCustomer only uses `mailer`; of/getCount/toString/ctor excluded
    assert r == {"components": 2, "groups": [["audit", "place"], ["notifyCustomer"]], "method_count": 3}


def _model(tmp_path: Path):
    files = {"src/main/java/shop/order/OrderService.java": ORDER, "src/main/java/shop/exam/web/ExamResource.java": RESOURCE,
             "src/main/java/shop/Constants.java": CONSTANTS}
    classes = {}
    for path, src in files.items():
        p = tmp_path / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(src)
        module = path.split("/")[4] if path.count("/") > 4 else "(root)"
        cid, c = _cls(src, module, path)
        classes[cid] = c
    ts = tmp_path / "src/main/webapp/app/exam/exam-management.service.ts"
    ts.parent.mkdir(parents=True, exist_ok=True)
    ts.write_text(SERVICE_TS)
    ts_files = {"f:exam": {"file": "src/main/webapp/app/exam/exam-management.service.ts", "module": "exam",
                           "decls": ["class"], "types": [{"methods": [{"name": "x"}], "annotations": ["Injectable"]}]}}
    o, e, k = "c:shop.order.OrderService", "c:shop.exam.web.ExamResource", "c:shop.Constants"
    class_edges = {(o, e): 3, (e, o): 7, (e, k): 9}
    return {"classes": classes, "class_edges": class_edges, "ts_files": ts_files, "ts_edges": {}}


def test_misplaced_and_cycle_cuts(tmp_path):
    m = _model(tmp_path)
    mp = facts_extra.misplaced(m, tmp_path)
    exam = mp["c:shop.exam.web.ExamResource"]
    # the edge to Constants (static strings only) is a data-only edge, counted separately
    assert exam["own_module"] == "exam" and exam["edges_total"] == 2 and exam["data_only_edges"] == 1
    assert exam["by_module"] == [["order", 2]] and exam["own_share"] == 0.0 and exam["top_other"] == ["order", 1.0]
    cuts = facts_extra.cycle_cuts(m, [["m:order", "m:exam", 1], ["m:exam", "m:order", 1]])
    assert [c["edge"] for c in cuts] == [["m:exam", "m:order"], ["m:order", "m:exam"]]
    assert cuts[0]["imports"] == [{"from": "c:shop.exam.web.ExamResource", "to": "c:shop.order.OrderService",
                                   "file": "src/main/java/shop/exam/web/ExamResource.java", "line": 7}]


def test_rest_links(tmp_path):
    m = _model(tmp_path)
    r = facts_extra.rest(m["classes"], m["ts_files"], tmp_path)
    eps = {(e["method"], e["path"]) for e in r["endpoints"]}
    assert ("GET", "api/exam/courses/{}/exams/{}/announcements") in eps
    assert ("POST", "api/exam/courses/{}/exams") in eps                       # constant chain resolved
    assert {("DELETE", "api/exam/courses/{}"), ("DELETE", "api/exam/legacy/{}")} <= eps
    calls = {c["line"]: c for c in r["client_calls"]}
    assert len(calls) == 4 and sum(1 for c in calls.values() if c["path"] is None) == 1   # `get(url)`
    links = {ln["endpoint"] for ln in r["links"]}
    assert links == {"GET api/exam/courses/{}/exams/{}/announcements", "POST api/exam/courses/{}/exams",
                     "DELETE api/exam/courses/{}"}
    assert r["module_links"] == [["exam", "exam", 3]]
    assert r["match_rate"] == {"calls": 4, "resolved": 3, "matched": 3, "endpoints": 4,
                               "unresolved_server_mappings": 0}


def test_build_is_deterministic(tmp_path):
    m = _model(tmp_path)
    core = {"feedback_arc_set": [["m:exam", "m:order", 1]]}
    a = facts_extra.build({}, m, core, tmp_path)
    b = facts_extra.build({}, m, core, tmp_path)
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
