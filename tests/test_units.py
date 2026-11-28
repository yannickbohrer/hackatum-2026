"""Artifacts, runtime-role candidates (signals A/B/C), data-only detection, dev-tool kinds, variants."""

import json
from pathlib import Path

from faultline import parse_java, units

JAVA = {
    # name: (module, subpackage, source)
    "App": ("(root)", "", "class App {\n public static void main(String[] args) {\n run();\n }\n}"),
    "OrderService": ("order", "service", "@Service\nclass OrderService {\n Repo repo;\n public void placeOrder() {\n"
                                         " repo.save();\n check();\n }\n}"),
    "OrderDTO": ("order", "dto", "record OrderDTO(long id) {}"),
    "Job": ("worker", "domain", "class Job {\n long id;\n public long getId() {\n return id;\n }\n"
                                " public void setId(long id) {\n this.id = id;\n }\n}"),
    "JobView": ("worker", "dto", "interface JobView {\n long id();\n String name();\n}"),
    "Limits": ("worker", "dto", "final class Limits {\n public static final int MAX = 5;\n private Limits() {\n }\n"
                                " public static int cap(int x) {\n return Math.min(x, MAX);\n }\n}"),
    "WorkerService": ("worker", "service", "@Service\nclass WorkerService {\n void run() {\n go();\n }\n}"),
    "Queue": ("queue", "service", "class Queue {\n void send() {\n x();\n }\n}"),
    "Report": ("report", "service", "class Report {\n void render() {\n y();\n }\n}"),
    # decoys for data-only detection
    "FeedbackService": ("order", "service", "class FeedbackService {\n Repo repo;\n"
                                            " public Feedback copyFeedback(Feedback f) {\n Feedback c = new Feedback();\n"
                                            " c.setText(f.getText());\n return repo.save(c);\n }\n}"),
    "SmartDTO": ("order", "dto", "class SmartDTO {\n int a;\n public int getA() {\n if (a > 0) {\n return a;\n }\n"
                                 " return 0;\n }\n}"),
    "NotFoundException": ("order", "exception", "class NotFoundException {\n NotFoundException(String m) {\n }\n}"),
    "Port": ("order", "api", "interface Port {\n void handle(String event);\n}"),
}


def _cls(name: str):
    module, sub, src = JAVA[name]
    fqn = f"shop.{module}.{sub}.{name}" if sub else f"shop.{name}"
    t = parse_java.parse(src.encode())["types"][0]
    return f"c:{fqn}", {
        "id": f"c:{fqn}", "fqn": fqn, "name": name, "file": f"src/main/java/{fqn.replace('.', '/')}.java",
        "lang": "java", "module": module, "subpackage": sub, "kind": t["kind"], "annotations": t["annotations"],
        "profile": None, "types": [t], "loc": len(src.splitlines()), "generated": False,
    }, src


def _setup(tmp_path: Path):
    classes, ids = {}, {}
    for name in JAVA:
        cid, rec, src = _cls(name)
        classes[cid], ids[name] = rec, cid
        p = tmp_path / rec["file"]
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(src)
    edges = {
        (ids["Queue"], ids["Job"]): 3,                     # queue → worker only via a data-only type
        (ids["Queue"], ids["JobView"]): 3,                 # … via an accessor-only interface (contract)
        (ids["Queue"], ids["Limits"]): 3,                  # … and a stateless static utility (shared code)
        (ids["WorkerService"], ids["OrderService"]): 4,    # worker calls *out* into order: must not matter
        (ids["Report"], ids["OrderService"]): 5,           # report calls order's behaviour
        (ids["Report"], ids["Port"]): 5,                   # an interface with parameters is behaviour
        (ids["App"], ids["Report"]): 6,
    }
    extra = {"deploy/Dockerfile": "# CMD java -jar commented.war\nRUN ./gradlew bootJar\nCMD java -jar app.jar\n",
             "deploy/Procfile": "worker: java -cp app.jar shop.worker.Main\n",
             "src/main/resources/application.yml": "# prometheus is mentioned only in a comment\njenkins:\n  url: x\n",
             "src/main/resources/i18n/de/texts.json": "{\"x\": \"Grafana\"}"}
    for f, t in extra.items():
        p = tmp_path / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(t)
    files = sorted([c["file"] for c in classes.values()] + list(extra))
    svc = lambda name, image, ctx=None, df="", cmd="": {"name": name, "image": image, "build_context": ctx,
                                                        "dockerfile": df, "extends": "", "command": cmd}
    deployables = {
        "non_product_globs": [],
        "build": [{"id": "build:gradle:Shop", "kind": "gradle", "name": "Shop", "root": "", "plugins": ["java"],
                   "executable": True,
                   "external_deps": ["io.micrometer:micrometer-registry-prometheus", "org.postgresql:postgresql"]}],
        "compose": [{"file": "deploy/compose.yml", "services": [
            svc("app", "", "", "deploy/Dockerfile"), svc("grafana", "grafana/grafana:11"),
            svc("prometheus", "prom/prometheus"), svc("jenkins", "jenkins/jenkins")]}],
    }
    m = {"classes": classes, "class_edges": edges, "ts_files": {}, "ts_edges": {}, "files": files}
    return units.build({}, deployables, m, tmp_path)


def test_data_only_detection():
    rec = {n: _cls(n)[1] for n in JAVA}
    lines = {n: JAVA[n][2].splitlines() for n in JAVA}
    data = lambda n: units.java_data_only(rec[n], lines[n])
    assert data("OrderDTO") and data("Job") and data("JobView") and data("NotFoundException")
    assert not data("OrderService")       # DI-annotated
    assert not data("FeedbackService")    # copy* method with logic: names don't decide
    assert not data("SmartDTO")           # *DTO with logic
    assert not data("Port")               # interface method with parameters: behaviour
    assert units.java_static_utility(rec["Limits"], lines["Limits"])
    assert not units.java_static_utility(rec["Job"], lines["Job"])
    assert units.ts_data_only({"decls": ["interface", "type", "const"], "types": []})
    assert units.ts_data_only({"decls": ["class"], "types": [{"methods": [], "annotations": []}]})
    assert not units.ts_data_only({"decls": ["const_fn"], "types": []})     # export const guard = () => …
    assert not units.ts_data_only({"decls": ["class"], "types": [{"methods": [{"name": "f"}], "annotations": []}]})
    assert not units.ts_data_only({"decls": ["class"], "types": [{"methods": [], "annotations": ["Injectable"]}]})


def test_signals_and_variants(tmp_path):
    u = _setup(tmp_path)
    assert [a["id"] for a in u["artifacts"]] == ["art:gradle:Shop"]
    c = {x["id"]: x for x in u["candidates"]}

    art = c["art:gradle:Shop"]["signals"]
    assert art["A"]["pass"] and art["B"]["pass"] and art["C"]["pass"]       # compose builds it; main(); CMD

    worker = c["mod:Shop:worker"]["signals"]
    assert worker["A"]["pass"] and "Procfile" in worker["A"]["evidence"][0]  # launched via its main class
    assert worker["C"]["pass"]
    assert (worker["C"]["inbound_data_only_edges"], worker["C"]["inbound_utility_edges"]) == (2, 1)
    assert not worker["B"]["pass"]

    order = c["mod:Shop:order"]["signals"]
    assert not order["C"]["pass"] and order["C"]["inbound_behaviour_edges"] == 3
    assert not order["A"]["pass"]                                            # no name matching any more

    assert c["mod:Shop:(root)"]["signals"]["B"]["pass"]
    v = u["variants"]
    assert v["all_three"]["components"] == ["art:gradle:Shop"]
    assert set(v["two_of_three"]["components"]) == {"art:gradle:Shop", "mod:Shop:worker", "mod:Shop:(root)"}
    assert ["mod:Shop:worker", "art:gradle:Shop"] in v["two_of_three"]["nested_pairs"]
    assert v["any_one"]["count"] >= v["two_of_three"]["count"] >= v["all_three"]["count"]
    assert all("reference" not in x for x in v.values())                     # evaluation never stored


def test_dev_tool_kinds(tmp_path):
    s = {x["name"]: x["dev_tool"] for x in _setup(tmp_path)["external_services"]}
    assert s["grafana"]["kind"] == "lingering"            # only an i18n text mentions it
    assert s["prometheus"]["kind"] == "lingering"         # comment only; the exporter lib only exposes to it
    assert s["prometheus"]["exposes_to"]
    assert s["jenkins"]["kind"] == "prod_critical"        # configured in product config


def test_framework_verification_mapping():
    files_of = {"art:gradle:Shop": ["src/main/java/shop/worker/A.java", "src/main/java/shop/order/B.java"],
                "mod:Shop:worker": ["src/main/java/shop/worker/A.java"],
                "mod:Shop:order": ["src/main/java/shop/order/B.java"], "mod:web:worker": ["web/worker/x.ts"]}
    cands = [{"id": "art:gradle:Shop", "level": "artifact", "name": "Shop"},
             {"id": "mod:Shop:worker", "level": "module", "name": "worker", "lang": "java"},
             {"id": "mod:Shop:order", "level": "module", "name": "order", "lang": "java"},
             {"id": "mod:web:worker", "level": "module", "name": "worker", "lang": "ts"}]
    detected = [{"framework": "spring", "evidence": [], "roles": [
        {"name": "worker", "kind": "process", "code": ["src/main/java/shop/worker/"], "deployed_alone": True},
        {"name": "main", "kind": "process", "code": ["src/main/java/shop/"], "deployed_alone": True},
        {"name": "flag", "kind": "switch", "code": ["src/main/java/shop/order/"], "deployed_alone": None}]}]
    units.attach_frameworks(cands, files_of, detected)
    c = {x["id"]: x["framework"] for x in cands}
    assert c["mod:Shop:worker"] == {"spring:worker": "process (deployed alone)"}
    assert c["mod:Shop:order"] == {"spring:flag": "switch"}           # parent-dir role "main" isn't dedicated
    assert c["mod:web:worker"] == {}                                    # Spring says nothing about TS code
    assert set(c["art:gradle:Shop"]) == {"spring:worker", "spring:main"}


def test_units_build_is_deterministic(tmp_path):
    assert json.dumps(_setup(tmp_path), sort_keys=True) == json.dumps(_setup(tmp_path), sort_keys=True)


def test_roles_from_production_deployment(tmp_path):
    art = {"id": "art:gradle:Shop", "name": "Shop", "type": "executable", "runtime": "server"}
    assert units._launches_artifact("sh -c exec java -jar /opt/app/Shop.jar", art)
    assert not units._launches_artifact("java -jar /opt/app/Other.jar", art)
    assert not units._launches_artifact("postgres -c max_connections=10", art)
    dep = {"k8s": [
        {"file": "helm/core.yaml", "kind": "StatefulSet", "name": "core", "containers": [
            {"name": "app", "image": "x", "command": "java -jar /opt/Shop.jar", "env": {"P": "prod,core", "TZ": "UTC"}}]},
        {"file": "helm/worker.yaml", "kind": "StatefulSet", "name": "worker", "containers": [
            {"name": "w", "image": "x", "command": "java -jar /opt/Shop.jar", "env": {"P": "prod,worker", "TZ": "UTC"}}]},
        {"file": "helm/db.yaml", "kind": "StatefulSet", "name": "db", "containers": [
            {"name": "pg", "image": "postgres", "command": "postgres", "env": {}}]}]}
    roles = units.deployment_roles(dep, [art])
    assert len(roles) == 1 and [w["workload"] for w in roles[0]["workloads"]] == ["core", "worker"]
    assert roles[0]["distinguishing_keys"] == ["P"]                 # TZ is the same everywhere


def test_shared_code_marking(tmp_path):
    u = _setup(tmp_path)
    worker = next(c for c in u["candidates"] if c["id"] == "mod:Shop:worker")
    # Job/JobView/Limits are used only by `queue`, i.e. by one other unit: not shared kernel
    assert worker["signals"]["C"]["shared_code_provided"] is None
    assert u["data_only_stats"]["shared_entities"] == 0
