"""Clustering lens (ADR 0018): fused / split / misplaced declared modules, support over K node orders,
member-based names, determinism."""

import json

from faultline import components


def _cls(cid: str, module: str):
    return {"id": cid, "name": cid.split(".")[-1], "file": f"src/main/java/{cid[2:].replace('.', '/')}.java",
            "module": module, "subpackage": "service", "lang": "java", "kind": "class", "loc": 10,
            "generated": False}


def _clique(prefix: str, n: int):
    ids = [f"c:{prefix}{i}" for i in range(n)]
    return ids, {(a, b): i + 1 for i, a in enumerate(ids) for b in ids[i + 1:]}


def _lens(tmp_path, folders: dict[str, str], edges: dict, k: int = 10):
    classes = {c: _cls(c, f) for c, f in folders.items()}
    m = {"classes": classes, "class_edges": edges, "ts_files": {}, "ts_edges": {}, "enforced": [],
         "files": sorted(c["file"] for c in classes.values())}
    uv = {"artifacts": [{"id": "art:gradle:Shop", "name": "Shop", "type": "executable",
                         "source_roots": ["src/main/java"]}]}
    cv = components.build({}, m, uv, tmp_path, shared={})
    mm = components.module_map(m, uv, {}, {"links": []}, {})
    return components.lens(cv, mm, m, {}, k=k)["per_artifact"][0], cv


def _clean(tmp_path):
    """Two clean clusters (orders, billing), one clique declared as two folders (cart + checkout → fused),
    a billing class living in orders' folder (misplaced), and a folder `ship` in two linked parts (split)."""
    orders, eo = _clique("shop.O", 6)
    billing, eb = _clique("shop.B", 6)
    cart, ec = _clique("shop.C", 6)
    s1, es1 = _clique("shop.S", 5)
    s2, es2 = _clique("shop.T", 5)
    folders = {**{c: "orders" for c in orders}, **{c: "billing" for c in billing},
               **{c: ("cart" if i < 3 else "checkout") for i, c in enumerate(cart)},
               **{c: "ship" for c in s1 + s2}}
    folders["c:shop.B5"] = "orders"                                    # misplaced
    edges = {**eo, **eb, **ec, **es1, **es2, (s2[0], billing[0]): 1, (s1[0], orders[0]): 1}
    return _lens(tmp_path, folders, edges)


def test_clean_fixture_detects_fused_split_misplaced_with_full_support(tmp_path):
    art, cv = _clean(tmp_path)
    assert [f["modules"] for f in art["fused"]] == [["m:cart", "m:checkout"]]
    f = art["fused"][0]
    assert f["name"] == "cart + checkout" and f["support"] == 1.0
    assert f["id"].startswith("lens:fused:") and len(f["id"]) == len("lens:fused:") + 12
    p = f["pairs"][0]
    assert p["behaviour_a_to_b"] == 9 and p["behaviour_b_to_a"] == 0                 # 3 x 3 cart → checkout lines
    assert p["samples_a_to_b"][0]["file"].endswith("shop/C0.java") and p["samples_a_to_b"][0]["line"] >= 1
    assert [s["module"] for s in art["split"]] == ["m:ship"]
    s = art["split"][0]
    assert s["support"] == 1.0 and [pt["size"] for pt in s["parts"]] == [5, 5]
    assert s["edges_between_parts"] == 0 and s["edges_inside_parts"] == 20
    assert [x["entity"] for x in art["misplaced"]] == ["c:shop.B5"]
    mis = art["misplaced"][0]
    assert mis["module"] == "m:orders" and mis["towards"] == ["m:billing"] and mis["support"] == 1.0
    assert mis["evidence"]["links_to_cluster"] == 5 and mis["evidence"]["links_to_module_home"] == 0
    assert art["stability"]["mean_pairwise_ari"] == 1.0 and set(art["stability"]["ari_vs_base"]) == {1.0}
    # names come from member modules, never from the clustering's dominant-folder component names
    comp_names = {c["name"] for c in cv["per_artifact"][0]["components"]}
    assert "cart + checkout" not in comp_names and "cart" in comp_names | {"checkout"}


def test_ambiguous_node_has_partial_support(tmp_path):
    """A one-class folder `glue` tied equally to two cliques: where it lands depends on the node order."""
    a, ea = _clique("x.A", 5)
    b, eb = _clique("x.B", 5)
    folders = {**{c: "a" for c in a}, **{c: "b" for c in b}, "c:x.G": "glue"}
    edges = {**ea, **eb, ("c:x.G", a[0]): 1, ("c:x.G", b[0]): 1}
    art, _ = _lens(tmp_path, folders, edges)
    [f] = art["fused"]
    assert set(f["modules"]) & {"m:a", "m:b"} and "m:glue" in f["modules"]
    assert 0 < f["support"] < 1
    homes = set()
    for salt in range(10):   # the order really moves the node: both cliques receive it under some salt
        labels, _ = components.louvain(sorted(folders), {k: 1.0 for k in edges}, folders, salt=salt)
        homes.add(labels[a[0]] == labels["c:x.G"])
    assert homes == {True, False}


def test_default_order_is_the_sorted_base_run(tmp_path):
    art, cv = _clean(tmp_path)
    nodes = sorted({x for e in [("c:a", "c:b"), ("c:b", "c:c")] for x in e})
    edges = {("c:a", "c:b"): 1.0, ("c:b", "c:c"): 1.0}
    seed = {n: n for n in nodes}
    assert components.louvain(nodes, edges, seed) == components.louvain(nodes, edges, seed, salt=None)
    assert art["agreement"]["adjusted_rand_index"] == cv["per_artifact"][0]["agreement"]["adjusted_rand_index"]


def test_lens_deterministic(tmp_path):
    a = json.dumps(_clean(tmp_path)[0], sort_keys=True)
    b = json.dumps(_clean(tmp_path)[0], sort_keys=True)
    assert a == b


def test_fused_requires_edges_between_members():
    """Two modules that share a cluster only through a third one are not fused (no edge between them)."""
    from collections import defaultdict
    hub = [f"c:h{i}" for i in range(6)]
    a, b = ["c:a0", "c:a1"], ["c:b0", "c:b1"]
    folder = {**{x: "hub" for x in hub}, **{x: "a" for x in a}, **{x: "b" for x in b}}
    edges = {(x, y): 1 for i, x in enumerate(hub) for y in hub[i + 1:]}
    for x in a + b:
        for h in hub[:4]:
            edges[(x, h)] = 1
    edges[("c:a0", "c:a1")] = 1
    edges[("c:b0", "c:b1")] = 1
    classes = {x: {"id": x, "name": x[2:], "file": f"src/main/java/{x[2:]}.java", "module": folder[x], "lang": "java",
                   "kind": "class", "loc": 1, "generated": False, "subpackage": ""} for x in folder}
    m = {"classes": classes, "ts_files": {}, "class_edges": edges, "ts_edges": {}, "enforced": []}
    uv = {"artifacts": [{"id": "art:x", "name": "X", "type": "executable", "source_roots": ["src/main/java"]}]}
    import pathlib, tempfile
    with tempfile.TemporaryDirectory() as d:
        comp = components.build({}, m, uv, pathlib.Path(d), shared={})
        mm = components.module_map(m, uv, {}, {}, {})
        out = components.lens(comp, mm, m, {}, k=3)
    art = out["per_artifact"][0]
    for f in art["fused"]:
        assert f["behaviour_edges_between"] > 0, f["name"]
        assert not {"m:a", "m:b"} <= set(f["modules"]) or any(
            p["behaviour_a_to_b"] + p["behaviour_b_to_a"] for p in f["pairs"] if {p["a"], p["b"]} == {"m:a", "m:b"})
