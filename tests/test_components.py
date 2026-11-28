"""Components inside executable artifacts: deterministic Louvain seeded with folders, shared-code rule,
agreement with folders, disagreements (split / merge / misplaced)."""

import json
from pathlib import Path

from faultline import components


def _cls(cid: str, module: str, kind: str = "class", fields=(), methods=()):
    name = cid.split(".")[-1]
    return {"id": cid, "name": name, "file": f"src/main/java/{cid[2:].replace('.', '/')}.java", "module": module,
            "kind": kind, "annotations": [], "loc": 10, "generated": False,
            "types": [{"name": name, "kind": kind, "methods": list(methods), "fields": list(fields), "annotations": []}]}


def _clique(prefix: str, n: int):
    ids = [f"c:{prefix}{i}" for i in range(n)]
    return ids, {(a, b): 1 for i, a in enumerate(ids) for b in ids[i + 1:]}


def _setup(tmp_path: Path, hub: bool = False):
    left, el = _clique("shop.L", 6)
    right, er = _clique("shop.R", 6)
    folders = {}
    for cid in left:
        folders[cid] = "orders"
    for cid in right:
        folders[cid] = "billing"
    folders["c:shop.L5"] = "billing"          # misplaced: lives in billing's folder, belongs to the left cluster
    for cid in ["c:shop.L0", "c:shop.L1", "c:shop.L2"]:
        folders[cid] = "orders"
    classes = {cid: _cls(cid, folders[cid]) for cid in left + right}
    for cid in left + right:   # behaviour classes: a method with a real body
        classes[cid]["types"][0]["methods"] = [{"name": "run", "start": 2, "end": 4}]
    edges = {**el, **er}
    if hub:   # a data-only record imported by everybody must not glue the clusters
        classes["c:shop.Shared"] = _cls("c:shop.Shared", "common", kind="record")
        for cid in left + right:
            edges[(cid, "c:shop.Shared")] = 1
    for c in classes.values():
        p = tmp_path / c["file"]
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("class X {\n void run() {\n a();\n b();\n }\n}\n" if c["kind"] == "class" else "record X() {}\n")
    m = {"classes": classes, "class_edges": edges, "ts_files": {}, "ts_edges": {}, "files": sorted(c["file"] for c in classes.values())}
    unit_view = {"artifacts": [{"id": "art:gradle:Shop", "name": "Shop", "type": "executable",
                                "source_roots": ["src/main/java"]}]}
    return components.build({}, m, unit_view, tmp_path)


def test_clusters_follow_dependencies_not_folders(tmp_path):
    out = _setup(tmp_path)
    art = out["per_artifact"][0]
    comps = {c["name"]: set(c["members"]) for c in art["components"]}
    assert comps["orders"] == {f"c:shop.L{i}" for i in range(6)}       # L5 pulled into the left cluster
    assert comps["billing"] == {f"c:shop.R{i}" for i in range(6)}
    mis = [d for d in art["disagreements"] if d["kind"] == "misplaced"]
    assert [d["entity"] for d in mis] == ["c:shop.L5"] and mis[0]["folder"] == "billing"
    assert art["misplaced_total"] == 1
    assert 0 < art["agreement"]["adjusted_rand_index"] < 1
    assert out["client_server_pairs"] == []


def test_data_only_hub_does_not_merge_clusters(tmp_path):
    art = _setup(tmp_path, hub=True)["per_artifact"][0]
    names = {c["name"] for c in art["components"]}
    assert {"orders", "billing"} <= names                               # still two clusters
    shared_edges = [e for e in art["component_edges"] if e[3]["data_only"]]
    assert shared_edges and all(e[3]["behaviour"] == 0 for e in shared_edges)   # still counted, as data_only


def test_split_and_merge_are_reported():
    # folder "a" holds two disconnected cliques → split; folders "b" and "c" are one clique → merge
    left, el = _clique("x.A", 4)
    right, er = _clique("x.B", 4)
    mid, em = _clique("x.C", 4)
    folder = {**{n: "a" for n in left + right}, **{n: ("b" if i < 2 else "c") for i, n in enumerate(mid)}}
    nodes, edges = left + right + mid, {**el, **er, **em, (right[0], mid[0]): 1}   # right part links outside
    labels, _ = components.louvain(nodes, edges, components.connected_seed(nodes, edges, folder))
    assert len({labels[n] for n in left}) == 1 and labels[left[0]] != labels[right[0]]
    assert len({labels[n] for n in mid}) == 1
    # an island (a disconnected part without any outside link) stays with its folder
    island_edges = {**el, **er}
    seed = components.connected_seed(left + right, island_edges, {n: "a" for n in left + right})
    assert set(seed.values()) == {"a"}


def test_deterministic(tmp_path):
    a = json.dumps(_setup(tmp_path, hub=True), sort_keys=True)
    b = json.dumps(_setup(tmp_path, hub=True), sort_keys=True)
    assert a == b


def test_adjusted_rand_index():
    same = {"a": "x", "b": "x", "c": "y"}
    assert components.adjusted_rand_index(same, {"a": 1, "b": 1, "c": 2}) == 1.0
    assert components.adjusted_rand_index({"a": "x", "b": "x", "c": "y", "d": "y"},
                                          {"a": 1, "b": 2, "c": 1, "d": 2}) < 0.01
