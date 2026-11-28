"""System components inside every artifact (ADR 0011): folder hypothesis + deterministic clustering.

The components are the graph's nodes (`component_map`); declared modules (`module_map`) are kept as the reference
the lens compares against.

Per artifact (executable or library):
  1. graph     undirected, weighted graph over entities (Java classes / TS files) from import edges.
               Shared-code rule (ADR 0013 / 0015): edges INTO data-only types (records, DTOs, accessor-only
               interfaces, entities, plain TS types) and INTO stateless static utilities are DROPPED from the
               clustering graph (weight 0), so shared code never ties components together. They are still
               counted in `component_edges` (as data_only / utility) so nothing disappears from the facts.
  2. cluster   Louvain modularity optimisation in pure Python, fully deterministic: nodes are visited in
               sorted order, ties go to the current community, then to the smallest label; no randomness.
               The initial partition is the folder partition (top-level module / feature folder), i.e. the
               developers' declared structure is the starting hypothesis.
  3. aggregate communities → components, named by their dominant folder.
  4. compare   with the folder partition: adjusted Rand index, share of entities in their folder's home
               component; disagreements (split / merge / misplaced) are listed as facts.

Facts only: no thresholds decide anything. `max_listed` only caps how many misplaced entities are listed
(the full count is always reported). `resolution` (default 1.0) is a provisional parameter.
"""

from __future__ import annotations

import hashlib
import posixpath
from collections import Counter, defaultdict
from pathlib import Path

from . import deploy, units

RESOLUTION = 1.0          # provisional Louvain resolution (ADR 0011: parameters reviewed with the team)
MAX_LISTED = 50           # listing cap for misplaced entities (display only, totals always reported)
MAX_PASSES = 50
LENS_RUNS = 10            # K deterministic node orders for lens support (salts 0..K-1)
SAMPLES = 5               # sample import lines per evidence item (display only)


# ---- deterministic Louvain ------------------------------------------------------------------------

def order_key(salt: int | None):
    """Sort key for a node order: None = plain sorted order (the base run); an int salt orders by
    sha1(f"{salt}|{id}"), a fixed, reproducible permutation (lens support runs)."""
    if salt is None:
        return None
    return lambda x: hashlib.sha1(f"{salt}|{x}".encode()).hexdigest()


def _local_moving(nodes: list[str], adj: dict[str, dict[str, float]], labels: dict[str, str],
                  resolution: float, key=None) -> bool:
    """One Louvain phase: move nodes between communities while modularity improves. Returns True if moved.
    Nodes are visited in the given order; candidate communities in `key` order (ties → current community,
    then the first candidate in that order)."""
    deg = {n: sum(adj[n].values()) + adj[n].get(n, 0.0) for n in nodes}   # self-loop counted twice
    two_m = sum(deg.values())
    if two_m == 0:
        return False
    tot = defaultdict(float)
    for n in nodes:
        tot[labels[n]] += deg[n]
    moved_any = False
    for _ in range(MAX_PASSES):
        moved = False
        for n in nodes:
            own = labels[n]
            k = deg[n]
            links = defaultdict(float)
            for nb, w in adj[n].items():
                if nb != n:
                    links[labels[nb]] += w
            tot[own] -= k
            best, best_gain = own, links.get(own, 0.0) - resolution * tot[own] * k / two_m
            for c in sorted(links, key=key):
                if c == own:
                    continue
                gain = links[c] - resolution * tot[c] * k / two_m
                if gain > best_gain + 1e-12:
                    best, best_gain = c, gain
            tot[best] += k
            if best != own:
                labels[n] = best
                moved = moved_any = True
        if not moved:
            break
    return moved_any


def _aggregate(nodes: list[str], adj: dict[str, dict[str, float]], labels: dict[str, str]) -> dict[str, dict[str, float]]:
    agg: dict[str, dict[str, float]] = {g: {} for g in sorted(set(labels[n] for n in nodes))}
    for n in nodes:
        for nb, w in adj[n].items():
            a, b = labels[n], labels[nb]
            if nb == n:
                agg[a][a] = agg[a].get(a, 0.0) + w
            elif a == b:
                agg[a][a] = agg[a].get(a, 0.0) + w / 2   # internal edge, seen from both ends
            else:
                agg[a][b] = agg[a].get(b, 0.0) + w
    return agg


def louvain(nodes: list[str], edges: dict[tuple[str, str], float], initial: dict[str, str],
            resolution: float = RESOLUTION, salt: int | None = None) -> tuple[dict[str, str], int]:
    """Deterministic multi-level Louvain seeded with `initial` labels. Returns (original node → label, levels).
    `salt` picks the node order on every level (see `order_key`); the default is the sorted order."""
    key = order_key(salt)
    nodes = sorted(nodes, key=key)
    adj: dict[str, dict[str, float]] = {n: {} for n in nodes}
    for (a, b), w in sorted(edges.items()):
        if w <= 0:
            continue
        if a == b:
            adj[a][a] = adj[a].get(a, 0.0) + w
        else:
            adj[a][b] = adj[a].get(b, 0.0) + w
            adj[b][a] = adj[b].get(a, 0.0) + w
    node_of = {n: n for n in nodes}                 # original node → node of the current level
    labels = {n: initial[n] for n in nodes}
    cur_nodes, cur_adj, levels = nodes, adj, 0
    while True:
        levels += 1
        _local_moving(cur_nodes, cur_adj, labels, resolution, key)
        node_of = {o: labels[node_of[o]] for o in nodes}
        groups = sorted(set(labels.values()))
        if len(groups) == len(cur_nodes) or levels >= MAX_PASSES:
            break                                    # nothing merged on this level
        cur_adj = _aggregate(cur_nodes, cur_adj, labels)
        cur_nodes = sorted(groups, key=key)
        labels = {g: g for g in groups}
    return node_of, levels


def connected_seed(nodes: list[str], edges: dict[tuple[str, str], float], folder: dict[str, str]) -> dict[str, str]:
    """Seed partition: each folder split into its connected parts (within the folder, on clustering edges).
    Louvain only moves nodes towards neighbouring communities, so a folder holding disconnected parts could
    never be split otherwise (the refinement idea of Leiden). Isolated nodes and islands (parts with no
    clustering edge leaving them) stay with the folder; other parts are labelled folder~2, … by size."""
    nbr, outside = defaultdict(set), defaultdict(set)
    for (a, b), w in edges.items():
        if w <= 0 or a == b:
            continue
        if folder[a] == folder[b]:
            nbr[a].add(b)
            nbr[b].add(a)
        else:
            outside[a].add(b)
            outside[b].add(a)
    seen, parts = set(), defaultdict(list)
    for n in sorted(nodes):
        if n in seen or not nbr[n]:
            continue
        stack, comp = [n], []
        seen.add(n)
        while stack:
            x = stack.pop()
            comp.append(x)
            for y in sorted(nbr[x]):
                if y not in seen:
                    seen.add(y)
                    stack.append(y)
        parts[folder[n]].append(sorted(comp))
    label = {}
    for f, comps in parts.items():
        comps.sort(key=lambda c: (-len(c), c[0]))
        k = 1
        for i, c in enumerate(comps):
            # an island (no clustering edge leaving the part) has no evidence against its folder: keep the label
            island = not any(outside[x] for x in c)
            if i > 0 and not island:
                k += 1
            for x in c:
                label[x] = f if i == 0 or island else f"{f}~{k}"
    for n in nodes:
        label.setdefault(n, folder[n])
    return label


# ---- agreement ------------------------------------------------------------------------------------

def adjusted_rand_index(a: dict[str, str], b: dict[str, str]) -> float:
    keys = sorted(a)
    if len(keys) < 2:
        return 1.0
    comb = lambda n: n * (n - 1) / 2
    cont = Counter((a[k], b[k]) for k in keys)
    sa, sb = Counter(a[k] for k in keys), Counter(b[k] for k in keys)
    index = sum(comb(v) for v in cont.values())
    ea, eb, total = sum(comb(v) for v in sa.values()), sum(comb(v) for v in sb.values()), comb(len(keys))
    expected = ea * eb / total if total else 0.0
    max_index = (ea + eb) / 2
    return round((index - expected) / (max_index - expected), 4) if max_index != expected else 1.0


# ---- per artifact -------------------------------------------------------------------------------------

def _owner(path: str, arts: list[dict]) -> str | None:
    return units.owner_of(path, arts)


def _artifact_graph(ents: dict[str, dict], edges: dict[tuple[str, str], int], shared: dict[str, str]):
    """Clustering graph of one artifact: (ids, folder, undirected behaviour graph, directed edge kinds)."""
    ids = sorted(ents)
    folder = {e: ents[e]["module"] for e in ids}
    graph = defaultdict(float)
    kinds = defaultdict(lambda: {"data_only": 0, "utility": 0, "behaviour": 0})
    for (a, b) in sorted(edges):
        if a not in ents or b not in ents or a == b:
            continue
        kind = shared.get(b, "behaviour")
        if kind == "behaviour":
            key = (a, b) if a < b else (b, a)
            graph[key] += 1.0
        kinds[(a, b)][kind] += 1
    return ids, folder, dict(graph), kinds


def _cluster_artifact(art: dict, ents: dict[str, dict], edges: dict[tuple[str, str], int],
                      shared: dict[str, str], resolution: float, max_listed: int) -> dict:
    ids, folder, graph, kinds = _artifact_graph(ents, edges, shared)
    labels, levels = louvain(ids, graph, connected_seed(ids, graph, folder), resolution)

    # components named by dominant folder; if several communities share a dominant folder, refine by next
    # subpath segment inside that folder before falling back to #2, #3 …
    comm_members = defaultdict(list)
    for e in ids:
        comm_members[labels[e]].append(e)
    order = sorted(comm_members, key=lambda c: (-len(comm_members[c]), c))
    dom_of = {c: sorted(Counter(folder[e] for e in comm_members[c]).items(), key=lambda t: (-t[1], t[0]))[0][0]
              for c in order}
    dom_counts = Counter(dom_of.values())
    name_of, used = {}, Counter()

    def _subpath_label(dom: str, mem: list[str]) -> str | None:
        prefix = dom.rstrip("/") + "/"
        subs = Counter()
        for e in mem:
            f = ents[e]["file"]
            if f.startswith(prefix):
                rest = f[len(prefix):]
                if "/" in rest:
                    subs[rest.split("/", 1)[0]] += 1
        if not subs:
            return None
        top, cnt = sorted(subs.items(), key=lambda t: (-t[1], t[0]))[0]
        return f"{dom}/{top}" if cnt >= 2 else None

    for c in order:
        dom = dom_of[c]
        cand = dom
        if dom_counts[dom] > 1 and used[dom] >= 1:
            sub = _subpath_label(dom, comm_members[c])
            if sub and used[sub] == 0:
                cand = sub
        used[cand] += 1
        name_of[c] = cand if used[cand] == 1 else f"{cand}#{used[cand]}"
    aname = art["name"]
    comp_of = {e: f"comp:{aname}:{name_of[labels[e]]}" for e in ids}

    components = []
    for c in sorted(order, key=lambda c: name_of[c]):
        mem = sorted(comm_members[c])
        fc = sorted(Counter(folder[e] for e in mem).items(), key=lambda t: (-t[1], t[0]))
        components.append({"id": f"comp:{aname}:{name_of[c]}", "name": name_of[c], "members": mem,
                           "folders": [[f, n] for f, n in fc], "files": len({ents[e]["file"] for e in mem}),
                           "loc": sum(ents[e]["loc"] for e in mem)})

    cedges = defaultdict(lambda: {"data_only": 0, "utility": 0, "behaviour": 0})
    for (a, b), k in kinds.items():
        ca, cb = comp_of[a], comp_of[b]
        if ca != cb:
            for kk, v in k.items():
                cedges[(ca, cb)][kk] += v
    component_edges = [[a, b, sum(v.values()), dict(v)] for (a, b), v in sorted(cedges.items())]

    # agreement with the folder partition (= Artemis's declared modules for the server)
    home = {}      # folder → component holding the plurality of its members
    by_folder = defaultdict(Counter)
    for e in ids:
        by_folder[folder[e]][comp_of[e]] += 1
    for f, cnt in by_folder.items():
        home[f] = sorted(cnt.items(), key=lambda t: (-t[1], t[0]))[0][0]
    in_home = sum(1 for e in ids if comp_of[e] == home[folder[e]])
    agreement = {"adjusted_rand_index": adjusted_rand_index(folder, comp_of),
                 "share_in_folder_home_component": round(in_home / len(ids), 4) if ids else 1.0,
                 "folders": len(by_folder), "components": len(components)}

    disagreements = []
    dominant = {c["id"]: c["folders"][0][0] for c in components}
    for f in sorted(by_folder):        # split: a folder is the dominant folder of several components
        comps = sorted(c for c, d in dominant.items() if d == f)
        if len(comps) > 1:
            disagreements.append({"kind": "split", "folder": f, "components": comps,
                                  "evidence": [[c, by_folder[f][c]] for c in comps]})
    homes = defaultdict(list)           # merge: one component is the home of several folders
    for f, c in home.items():
        homes[c].append(f)
    for c in sorted(homes):
        if len(homes[c]) > 1:
            disagreements.append({"kind": "merge", "component": c, "folders": sorted(homes[c]),
                                  "evidence": [[f, by_folder[f][c]] for f in sorted(homes[c])]})
    # misplaced: entity not in its folder's home component; evidence = behaviour links to each side
    nbr = defaultdict(Counter)
    for (a, b), w in graph.items():
        nbr[a][comp_of[b]] += w
        nbr[b][comp_of[a]] += w
    misplaced = []
    for e in ids:
        if comp_of[e] != home[folder[e]]:
            misplaced.append({"kind": "misplaced", "entity": e, "folder": folder[e], "component": comp_of[e],
                              "folder_home": home[folder[e]],
                              "evidence": {"links_to_component": nbr[e][comp_of[e]],
                                           "links_to_folder_home": nbr[e][home[folder[e]]]}})
    misplaced.sort(key=lambda d: (-(d["evidence"]["links_to_component"] - d["evidence"]["links_to_folder_home"]),
                                  d["entity"]))
    return {"artifact": art["id"], "entities": len(ids), "clustering_edges": len(graph), "levels": levels,
            "folder_partition": [[f, sum(by_folder[f].values())] for f in sorted(by_folder)],
            "components": components, "component_edges": component_edges, "agreement": agreement,
            "disagreements": disagreements + misplaced[:max_listed], "misplaced_total": len(misplaced)}


# ---- entry point ----------------------------------------------------------------------------------

def shared_kinds(m: dict, worktree: Path) -> dict[str, str]:
    """Shared-code rule (ADR 0013 / 0015): entity id → "data_only" | "utility" for shared code."""
    classes, ts_files = m["classes"], m["ts_files"]
    shared: dict[str, str] = {}
    for cid in sorted(classes):
        c = classes[cid]
        if c.get("lang") == "php" and c.get("kind") in ("interface", "enum"):
            shared[cid] = "data_only"
            continue
        lines = deploy.read(worktree, c["file"]).splitlines()
        if units.java_data_only(c, lines):
            shared[cid] = "data_only"
        elif units.java_static_utility(c, lines):
            shared[cid] = "utility"
    for fid in sorted(ts_files):
        if units.ts_data_only(ts_files[fid]):
            shared[fid] = "data_only"
    return shared


def build(cfg: dict, m: dict, unit_view: dict, worktree: Path, resolution: float = RESOLUTION,
          max_listed: int = MAX_LISTED, shared: dict[str, str] | None = None) -> dict:
    arts = list(unit_view["artifacts"])
    classes, ts_files = m["classes"], m["ts_files"]
    shared = shared_kinds(m, worktree) if shared is None else shared
    per_art = defaultdict(dict)
    for cid in sorted(classes):
        c = classes[cid]
        if not c.get("generated"):
            a = _owner(c["file"], arts)
            if a:
                per_art[a][cid] = c
    for fid in sorted(ts_files):
        f = ts_files[fid]
        if not f.get("generated"):
            a = _owner(f["file"], arts)
            if a:
                per_art[a][fid] = f
    edges = {**m["class_edges"], **m["ts_edges"]}
    out = []
    for a in sorted(arts, key=lambda x: x["id"]):
        if per_art.get(a["id"]):
            out.append(_cluster_artifact(a, per_art[a["id"]], edges, shared, resolution, max_listed))
    return {
        "method": {"algorithm": "louvain, deterministic (sorted node order; ties → current community, then "
                                "smallest label), seeded with the folder partition",
                   "resolution": resolution, "resolution_status": "provisional",
                   "shared_code_rule": "edges into data-only types and stateless static utilities are dropped "
                                       "from the clustering graph; counted in component_edges",
                   "max_listed_misplaced": max_listed, "listing_cap_is_display_only": True},
        "per_artifact": out,
        "client_server_pairs": [],
    }


def client_server_pairs(comp_view: dict, rest: dict, m: dict) -> list[list]:
    """REST links (client file -> server endpoint class) lifted to component level:
    [[client component, server component, number of linked calls]] sorted by count, then ids."""
    comp_of = {}
    for art in comp_view["per_artifact"]:
        for c in art["components"]:
            for e in c["members"]:
                comp_of[e] = c["id"]
    pairs = {}
    for link in rest.get("links", []):
        client = comp_of.get(f"f:{link['client_file']}")
        server = comp_of.get(link.get("server_class", ""))
        if client and server:
            pairs[(client, server)] = pairs.get((client, server), 0) + 1
    return [[a, b, n] for (a, b), n in sorted(pairs.items(), key=lambda t: (-t[1], t[0]))]


# ---- module map: graph facts over a partition of entities (ADR 0018) -----------------------------------

ROOT_MODULE = "(root)"


def declared_groups(m: dict, unit_view: dict) -> dict[str, dict]:
    """The declared partition (ADR 0018): every Java class / TS file belongs to its declared module. Web (TS)
    modules carry the tier suffix ` (web)`, because server and client share folder names (`exam`, `exam (web)`).
    Returns node id → {members, artifact, files, loc, folders}."""
    arts = unit_view.get("artifacts", [])
    groups: dict[str, dict] = {}
    for ents, web in ((m["classes"], False), (m["ts_files"], True)):
        for eid in sorted(ents):
            e = ents[eid]
            nid = "m:" + e["module"] + (" (web)" if web else "")
            g = groups.setdefault(nid, {"members": [], "owners": Counter(), "files": set(), "loc": 0,
                                        "module": e["module"], "lang": e["lang"]})
            g["members"].append(eid)
            g["owners"][_owner(e["file"], arts) or ""] += 1
            g["files"].add(e["file"])
            g["loc"] += e["loc"]
    out = {}
    for nid in sorted(groups):
        g = groups[nid]
        owner = sorted(g["owners"].items(), key=lambda t: (-t[1], t[0]))[0][0]
        out[nid] = {"members": g["members"], "artifact": owner or None, "files": len(g["files"]), "loc": g["loc"],
                    "folders": [[g["module"], len(g["members"])]], "module": g["module"], "lang": g["lang"]}
    return out


def component_groups(comp_view: dict, m: dict, unit_view: dict) -> dict[str, dict]:
    """The component partition: every clustered entity belongs to its Louvain component (`build`). Node id
    `m:<component name>`; components of a browser artifact carry ` (web)` (server and client share folder names);
    a name used in several artifacts gets ` [<artifact name>]`. Returns node id → {members, artifact, files, loc,
    folders, component, lang} in the shape of `declared_groups`, so `partition_graph` computes the same facts."""
    arts = {a["id"]: a for a in unit_view.get("artifacts", [])}
    named = []
    for art in sorted(comp_view["per_artifact"], key=lambda x: x["artifact"]):
        a = arts.get(art["artifact"], {})
        web = " (web)" if a.get("runtime") == "browser" else ""
        for c in art["components"]:
            named.append((c["name"] + web, a.get("name", art["artifact"]), art["artifact"], c))
    uses = Counter(n for n, _, _, _ in named)
    out = {}
    for name, aname, aid, c in named:
        nid = "m:" + (name if uses[name] == 1 else f"{name} [{aname}]")
        langs = Counter((m["classes"].get(e) or m["ts_files"].get(e) or {}).get("lang", "") for e in c["members"])
        lang = sorted(langs.items(), key=lambda t: (-t[1], t[0]))[0][0]
        out[nid] = {"members": c["members"], "artifact": aid, "files": c["files"], "loc": c["loc"],
                    "folders": c["folders"], "component": c["id"], "lang": lang}
    return dict(sorted(out.items()))


def component_map(comp_view: dict, m: dict, unit_view: dict, cfg: dict, rest: dict, shared: dict[str, str]) -> dict:
    """The graph: graph facts over the Louvain components of every artifact, with REST edges."""
    groups = component_groups(comp_view, m, unit_view)
    entity_node = {e: nid for nid, g in groups.items() for e in g["members"]}
    return partition_graph(groups, {**m, "_shared_kinds": shared}, cfg, rest_pairs(entity_node, rest))


def rest_pairs(entity_node: dict[str, str], rest: dict) -> dict[tuple[str, str], int]:
    """REST links (client file → server endpoint class) lifted to node level: {(client, server): calls}."""
    pairs: dict[tuple[str, str], int] = defaultdict(int)
    for link in rest.get("links", []):
        a, b = entity_node.get(f"f:{link['client_file']}"), entity_node.get(link.get("server_class", ""))
        if a and b:
            pairs[(a, b)] += 1
    return dict(sorted(pairs.items()))


def partition_graph(groups: dict[str, dict], m: dict, cfg: dict, rest: dict[tuple[str, str], int]) -> dict:
    """Node-level graph facts for a partition of entities (node id → group with members): size, fan-in/out,
    exposure, boundary breaks, cycle membership, layer, top classes; import edges aggregated with data-only /
    utility / behaviour counts (shared-code kinds), plus client→server REST edges (kind "rest"); SCCs and the
    feedback arc set on import edges, layers on imports + REST, boundary-break campaigns, and the entity → node map.
    Deterministic, facts only."""
    from . import graphalgo

    classes, ts_files = m["classes"], m["ts_files"]
    entity_node = {e: nid for nid in sorted(groups) for e in groups[nid]["members"]}
    nodes = sorted(groups)
    shared = m.get("_shared_kinds", {})
    imports: dict[tuple[str, str], dict] = defaultdict(lambda: {"weight": 0, "data_only": 0, "utility": 0,
                                                                 "behaviour": 0})
    for edges in (m["class_edges"], m["ts_edges"]):
        for (a, b) in sorted(edges):
            ca, cb = entity_node.get(a), entity_node.get(b)
            if ca and cb and ca != cb:
                rec = imports[(ca, cb)]
                rec["weight"] += 1
                rec[shared.get(b, "behaviour")] += 1
    weights = {k: v["weight"] for k, v in sorted(imports.items())}
    rest = {k: n for k, n in rest.items() if k[0] in groups and k[1] in groups}
    sccs = graphalgo.sccs(nodes, weights)
    _, back = graphalgo.feedback_arc_set(nodes, weights)
    back_set = set(back)
    union = dict(weights)
    for k, n in rest.items():
        union[k] = union.get(k, 0) + n
    layer = graphalgo.layers(nodes, union, back)
    # cycles are reported per artifact (import edges never cross tiers, so every SCC lies inside one artifact);
    # `in_largest_scc` = in the largest cycle of the node's own artifact, `scc` = index into `sccs`
    cyc = [s for s in sccs if len(s) > 1]
    scc_of = {n: i for i, s in enumerate(cyc) for n in s}
    largest_by_art: dict[str, int] = {}
    for i, s in enumerate(cyc):
        art = groups[s[0]]["artifact"] or ""
        if art not in largest_by_art or len(s) > len(cyc[largest_by_art[art]]):
            largest_by_art[art] = i
    largest = {n for i in largest_by_art.values() for n in cyc[i]}
    instab = graphalgo.instability(nodes, weights)
    prop_cost = graphalgo.propagation_cost(nodes, weights)
    entity_edges = [(a, b, 1) for edges in (m["class_edges"], m["ts_edges"]) for (a, b) in sorted(edges)]
    mod_q = graphalgo.newman_modularity(entity_edges, entity_node)

    # boundary breaks: a class import across nodes that the repo rule forbids (rules.compile; Artemis: into a
    # non-allowed subpackage), sources in the Java root package excluded (they are the application shell)
    from . import rules as rules_mod
    rule = rules_mod.compile(cfg)
    breaks = defaultdict(list)
    referenced = set()
    cross = 0
    fan_in, fan_out = defaultdict(set), defaultdict(set)
    for edges in (m["class_edges"], m["ts_edges"]):
        for (a, b), line in sorted(edges.items()):
            ca, cb = entity_node.get(a), entity_node.get(b)
            if not ca or not cb or ca == cb:
                continue
            fan_in[cb].add(ca)
            fan_out[ca].add(cb)
            if a in classes and classes[a]["module"] == ROOT_MODULE:
                continue   # the Java root package is the application shell: not a cross-module use (as analyze)
            cross += 1
            referenced.add(b)
            if a in classes and b in classes and rule.violates(classes[a], classes[b]):
                breaks[cb].append((a, b, line))
    enforced = set(m.get("enforced", []))
    name_of = {**{k: v["name"] for k, v in classes.items()}, **{k: v["name"] for k, v in ts_files.items()}}
    src_nodes = defaultdict(set)
    for edges in (m["class_edges"], m["ts_edges"]):
        for (a, b) in edges:
            ca, cb = entity_node.get(a), entity_node.get(b)
            if ca and cb and ca != cb:
                src_nodes[b].add(ca)

    out_nodes = []
    for nid in nodes:
        g = groups[nid]
        mem = g["members"]
        out_nodes.append({
            "id": nid, "name": nid[2:], "artifact": g["artifact"], "lang": g.get("lang", ""), "layer": layer[nid],
            "instability": instab[nid],
            "classes": len(mem), "loc": g["loc"], "files": g["files"], "folders": g["folders"],
            "exposure": round(sum(1 for e in mem if e in referenced) / len(mem), 4) if mem else 0.0,
            "fan_in_modules": len(fan_in[nid]), "fan_out_modules": len(fan_out[nid]),
            "boundary_breaks_in": len(breaks[nid]), "in_largest_scc": nid in largest, "scc": scc_of.get(nid),
            "has_rule_test": g.get("lang") == "java" and bool(g["folders"]) and
                             all(f in enforced for f, _ in g["folders"]),
            "back_edge_weight": sum(w for (a, b), w in weights.items() if a == nid and (a, b) in back_set),
            "top_classes": [name_of.get(e, e) for e in sorted(mem, key=lambda e: (-len(src_nodes[e]), e))[:8]],
            "evidence": _node_evidence(nid, breaks[nid], fan_in[nid], fan_out[nid], imports, classes, ts_files),
        })

    breaks_by_edge = Counter((entity_node[a], entity_node[b]) for nid in breaks for a, b, _ in breaks[nid])
    sdp_violations = 0
    edges_out = []
    for (a, b), w in sorted(weights.items()):
        is_back = (a, b) in back_set
        brks = breaks_by_edge.get((a, b), 0)
        is_sdp = instab[a] < instab[b]
        if is_sdp:
            sdp_violations += 1
        flags = []
        if is_back:
            flags.append("cycle_edge")
        if brks > 0:
            flags.append("layer_violation")
        if is_sdp:
            flags.append("sdp_violation")
        edges_out.append([a, b, w, {"back_edge": is_back, "breaks": brks, "sdp_violation": is_sdp,
                                    "flags": flags, "kind": "imports",
                                    **{k: v for k, v in imports[(a, b)].items() if k != "weight"}}])
    edges_out += [[a, b, n, {"back_edge": False, "breaks": 0, "sdp_violation": False, "flags": [], "kind": "rest"}]
                  for (a, b), n in sorted(rest.items())]

    by_id = {n["id"]: n for n in out_nodes}
    campaigns = []
    for nid in sorted(breaks):
        items = breaks[nid]
        src = Counter(entity_node[a][2:] for a, _, _ in items)
        tgt = Counter(classes[b]["name"] for _, b, _ in items)
        sub = Counter(classes[b]["subpackage"] or "(module root)" for _, b, _ in items)
        campaigns.append({
            "id": f"camp:{rule.campaign[0]}:{nid[2:]}", "target_module": nid[2:],
            "title": rule.campaign[1].format(target=nid[2:]), "violations": len(items),
            "enforced": by_id[nid]["has_rule_test"], "source_modules": len(src),
            "top_sources": [[k, v] for k, v in sorted(src.items(), key=lambda t: (-t[1], t[0]))[:5]],
            "top_targets": [[k, v] for k, v in sorted(tgt.items(), key=lambda t: (-t[1], t[0]))[:5]],
            "target_subpackages": [[k, v] for k, v in sorted(sub.items(), key=lambda t: (-t[1], t[0]))[:5]],
        })
    campaigns.sort(key=lambda c: (-c["violations"], c["id"]))
    return {
        "nodes": out_nodes, "edges": edges_out,
        "sccs": cyc,
        "feedback_arc_set": [[a, b, weights[(a, b)]] for a, b in back],
        "campaigns": campaigns,
        "entity_node": dict(sorted(entity_node.items())),
        "counts": {"modules": len(nodes), "import_edges": len(weights), "rest_edges": len(rest),
                   "largest_scc": max((len(s) for s in cyc), default=0),
                   "largest_scc_by_artifact": {a: len(cyc[i]) for a, i in sorted(largest_by_art.items())},
                   "back_edges": len(back), "cross_module_imports": cross,
                   "sdp_violations": sdp_violations, "propagation_cost": prop_cost, "modularity_q": mod_q,
                   "boundary_breaks": sum(len(v) for v in breaks.values())},
    }


def _node_evidence(nid, brk, fin, fout, imports, classes, ts_files) -> dict:
    """Traceable evidence for a node's facts: breaking import lines, and the heaviest neighbours."""
    file_of = lambda e: (classes.get(e) or ts_files.get(e) or {}).get("file")
    ev = {}
    if brk:
        ev["boundary_breaks_in"] = [{"entity": a, "file": file_of(a), "line": line, "target": b}
                                    for a, b, line in sorted(brk, key=lambda t: (t[1], t[0]))[:5]] + \
                                   [{"note": f"evidence lines are in the importing files; {len(brk)} total"}]
    if fin:
        ev["fan_in_modules"] = [{"module": x, "imports": imports[(x, nid)]["weight"]}
                                for x in sorted(fin, key=lambda x: (-imports[(x, nid)]["weight"], x))[:8]]
    if fout:
        ev["fan_out_modules"] = [{"module": x, "imports": imports[(nid, x)]["weight"]}
                                 for x in sorted(fout, key=lambda x: (-imports[(nid, x)]["weight"], x))[:8]]
    return ev


def module_map(m: dict, unit_view: dict, cfg: dict, rest: dict, shared: dict[str, str]) -> dict:
    """The map (ADR 0018): graph facts over the declared modules of every language, with REST edges."""
    groups = declared_groups(m, unit_view)
    entity_node = {e: nid for nid, g in groups.items() for e in g["members"]}
    return partition_graph(groups, {**m, "_shared_kinds": shared}, cfg, rest_pairs(entity_node, rest))


# ---- clustering lens (ADR 0018): fused / split / misplaced declared modules, with support -------------

def _fid(kind: str, *parts: str) -> str:
    return f"lens:{kind}:" + hashlib.sha1("|".join(parts).encode()).hexdigest()[:12]


def _lens_name(nid: str) -> str:
    return nid[2:] if nid.startswith("m:") else nid


def _plural(cnt: Counter) -> str:
    return sorted(cnt.items(), key=lambda t: (-t[1], t[0]))[0][0]


def _run_facts(ids: list[str], node: dict[str, str], labels: dict[str, str]) -> dict:
    """Declared-module view of one partition: home (plurality cluster) of every module, the modules homed in
    each cluster, the dominant module of each cluster, and the clusters a module dominates."""
    by_mod: dict[str, Counter] = defaultdict(Counter)
    by_clu: dict[str, Counter] = defaultdict(Counter)
    for e in ids:
        by_mod[node[e]][labels[e]] += 1
        by_clu[labels[e]][node[e]] += 1
    home = {x: _plural(c) for x, c in by_mod.items()}
    homed = defaultdict(list)
    for x in sorted(home):
        homed[home[x]].append(x)
    dominated = defaultdict(list)
    for c in sorted(by_clu):
        dominated[_plural(by_clu[c])].append(c)
    return {"home": home, "homed": homed, "dominated": dominated, "by_mod": by_mod, "by_clu": by_clu}


def _samples(items: list[tuple[str, str, int]], file_of) -> list[dict]:
    return [{"entity": a, "file": file_of(a), "line": line, "target": b} for a, b, line in items[:SAMPLES]]


def _fused_fact(artifact, c, mem, pair_lines, medges, mnodes, bf, rf, sup, file_of) -> dict:
    pairs = []
    for i, x in enumerate(mem):
        for y in mem[i + 1:]:
            xy, yx = pair_lines.get((x, y), []), pair_lines.get((y, x), [])
            wxy, mxy = medges.get((x, y), (0, {}))
            wyx, myx = medges.get((y, x), (0, {}))
            if not (xy or yx or wxy or wyx):
                continue
            pairs.append({"a": x, "b": y,
                          "behaviour_a_to_b": len(xy), "behaviour_b_to_a": len(yx),
                          "imports_a_to_b": wxy, "imports_b_to_a": wyx,
                          "breaks_a_to_b": mxy.get("breaks", 0), "breaks_b_to_a": myx.get("breaks", 0),
                          "samples_a_to_b": _samples(xy, file_of), "samples_b_to_a": _samples(yx, file_of)})
    sccs = {mnodes.get(x, {}).get("scc") for x in mem}
    return {
        "id": _fid("fused", artifact, *mem), "name": " + ".join(_lens_name(x) for x in mem),
        "modules": mem,
        "sizes": [[x, bf["by_mod"][x][c], sum(bf["by_mod"][x].values())] for x in mem],
        "behaviour_edges_between": sum(p["behaviour_a_to_b"] + p["behaviour_b_to_a"] for p in pairs),
        "boundary_breaks_between": sum(p["breaks_a_to_b"] + p["breaks_b_to_a"] for p in pairs),
        "same_scc": len(sccs) == 1 and None not in sccs, "pairs": pairs,
        "support": sup(lambda i: len({rf[i]["home"][x] for x in mem}) == 1)}


def lens(comp_view: dict, module_map: dict, m: dict, shared: dict[str, str], resolution: float = RESOLUTION,
         k: int = LENS_RUNS, max_listed: int = MAX_LISTED) -> dict:
    """The clustering read against the declared modules (ADR 0018). Facts only, per clustered artifact.

    Inputs: `comp_view` from `build` (which artifacts are clustered and their entities), `module_map` from
    `module_map` (entity → declared module node, edge breaks, cycles), the model `m` and the shared-code kinds.
    The base run is the Louvain of `build` (sorted node order); K support runs repeat it with node orders
    sha1(f"{salt}|{id}"), salts 0..K-1, same seed and graph. A module's *home* in a run is the cluster holding
    the plurality of its members in the artifact (ties → smallest cluster label).

    - fused: ≥2 declared modules with the same home that are connected by behaviour edges among themselves
      (a home shared only through third parties is listed under `co_clustered_without_edges`). Evidence: behaviour import edges between every ordered
      pair of members (count + sample lines), all import weights and boundary breaks between them (module_map
      edges), and whether all members lie in one cycle (module_map `scc`).
    - split: a declared module that is the dominant module (plurality) of ≥2 clusters, i.e. it falls into
      several parts of its own. Evidence: every cluster holding its members, with sizes and the modules homed
      there, and its behaviour edges inside each part versus between parts.
    - misplaced: an entity whose cluster is not its module's home and not dominated by its own module (that
      would be a part of a split). Evidence: behaviour links to its cluster and
      to its module's home, the modules homed in its cluster (the modules it is pulled towards), and its
      behaviour links per declared module.
    - support: share of the K runs in which the same fact holds (fused: all members share one home; split:
      the module again dominates ≥2 clusters; misplaced: the entity again sits outside its module's home and its parts).
    - stability: mean pairwise adjusted Rand index of the K runs, and each run's ARI against the base run.

    Facts are named by member modules only (never by a dominant folder) and carry stable ids
    `lens:<kind>:<sha1>[:12]`. `max_listed` caps only the listed misplaced entities (total always given)."""
    classes, ts_files = m["classes"], m["ts_files"]
    node = module_map["entity_node"]
    mnodes = {n["id"]: n for n in module_map["nodes"]}
    medges = {(a, b): (w, meta) for a, b, w, meta in module_map["edges"] if meta["kind"] == "imports"}
    file_of = lambda e: (classes.get(e) or ts_files.get(e) or {}).get("file")
    edges = {**m["class_edges"], **m["ts_edges"]}
    out = []
    for art in comp_view["per_artifact"]:
        members = sorted(e for c in art["components"] for e in c["members"])
        ents = {e: classes.get(e) or ts_files[e] for e in members}
        ids, folder, graph, _ = _artifact_graph(ents, edges, shared)
        seed = connected_seed(ids, graph, folder)
        base, _ = louvain(ids, graph, seed, resolution)
        runs = [louvain(ids, graph, seed, resolution, salt=s)[0] for s in range(k)]
        bf, rf = _run_facts(ids, node, base), [_run_facts(ids, node, r) for r in runs]
        sup = lambda pred: round(sum(1 for i in range(k) if pred(i)) / k, 4) if k else 1.0

        # behaviour import lines between declared modules, and per entity behaviour links
        pair_lines: dict[tuple[str, str], list] = defaultdict(list)
        inner: dict[str, list] = defaultdict(list)
        for (a, b), line in sorted(edges.items()):
            if a not in ents or b not in ents or a == b or shared.get(b, "behaviour") != "behaviour":
                continue
            if node[a] != node[b]:
                pair_lines[(node[a], node[b])].append((a, b, line))
            else:
                inner[node[a]].append((a, b))
        nbr: dict[str, Counter] = defaultdict(Counter)
        for (a, b), w in graph.items():
            nbr[a][b] += w
            nbr[b][a] += w

        fused, unconnected = [], []
        for c in sorted(bf["homed"]):
            homed = bf["homed"][c]
            if len(homed) < 2:
                continue
            # a fused fact needs its members connected by behaviour edges among themselves; modules that only
            # share a cluster through third parties are listed as co-clustered without edges, never as fused
            adj = defaultdict(set)
            for i, x in enumerate(homed):
                for y in homed[i + 1:]:
                    if pair_lines.get((x, y)) or pair_lines.get((y, x)):
                        adj[x].add(y)
                        adj[y].add(x)
            groups, seen = [], set()
            for x in homed:
                if x in seen:
                    continue
                stack, comp = [x], []
                seen.add(x)
                while stack:
                    v = stack.pop()
                    comp.append(v)
                    for w in sorted(adj[v]):
                        if w not in seen:
                            seen.add(w)
                            stack.append(w)
                groups.append(sorted(comp))
            alone = sorted(g[0] for g in groups if len(g) == 1)
            if alone:
                unconnected.append({"modules": alone, "cluster_modules": homed})
            for mem in (g for g in groups if len(g) > 1):
                fused.append(_fused_fact(art["artifact"], c, mem, pair_lines, medges, mnodes, bf, rf, sup, file_of))

        split = []
        for x in sorted(bf["dominated"]):
            if len(bf["dominated"][x]) < 2:
                continue
            parts_of = {e: base[e] for e in ids if node[e] == x}
            parts = []
            for c in sorted(bf["by_mod"][x], key=lambda c: (-bf["by_mod"][x][c], c)):
                parts.append({"size": bf["by_mod"][x][c], "cluster_size": sum(bf["by_clu"][c].values()),
                              "dominated_by_module": c in bf["dominated"][x],
                              "modules_homed_there": bf["homed"].get(c, []),
                              "edges_inside": sum(1 for a, b in inner[x] if parts_of[a] == parts_of[b] == c)})
            split.append({
                "id": _fid("split", art["artifact"], x), "name": _lens_name(x), "module": x,
                "size": sum(bf["by_mod"][x].values()), "parts": parts,
                "edges_inside_parts": sum(1 for a, b in inner[x] if parts_of[a] == parts_of[b]),
                "edges_between_parts": sum(1 for a, b in inner[x] if parts_of[a] != parts_of[b]),
                "support": sup(lambda i, x=x: len(rf[i]["dominated"].get(x, [])) >= 2)})

        misplaced = []
        for e in ids:
            x, c = node[e], base[e]
            h = bf["home"][x]
            if c == h or c in bf["dominated"].get(x, ()):
                continue        # at home, or in a part of its own module (a split, not a misplacement)
            towards = [y for y in bf["homed"].get(c, []) if y != x] or [_plural(bf["by_clu"][c])]
            by_mod = Counter()
            for o, w in nbr[e].items():
                by_mod[node[o]] += w
            misplaced.append({
                "id": _fid("misplaced", art["artifact"], e), "entity": e, "file": file_of(e), "module": x,
                "towards": towards, "name": f"{_lens_name(x)} → " + " + ".join(_lens_name(y) for y in towards),
                "evidence": {"links_to_cluster": sum(w for o, w in nbr[e].items() if base[o] == c),
                             "links_to_module_home": sum(w for o, w in nbr[e].items() if base[o] == h),
                             "links_by_module": [[y, n] for y, n in sorted(by_mod.items(),
                                                                           key=lambda t: (-t[1], t[0]))[:SAMPLES]]},
                "support": sup(lambda i, e=e, x=x: runs[i][e] != rf[i]["home"][x]
                                                    and runs[i][e] not in rf[i]["dominated"].get(x, ()))})
        misplaced.sort(key=lambda d: (-(d["evidence"]["links_to_cluster"] - d["evidence"]["links_to_module_home"]),
                                      d["entity"]))

        decl = {e: node[e] for e in ids}
        aris = [adjusted_rand_index(runs[i], runs[j]) for i in range(k) for j in range(i + 1, k)]
        in_home = sum(1 for e in ids if base[e] == bf["home"][node[e]])
        out.append({
            "artifact": art["artifact"], "entities": len(ids), "clustering_edges": len(graph),
            "clusters": len(bf["by_clu"]), "declared_modules": len(bf["by_mod"]),
            "agreement": {"adjusted_rand_index": adjusted_rand_index(decl, base),
                          "share_in_module_home": round(in_home / len(ids), 4) if ids else 1.0},
            "stability": {"runs": k, "mean_pairwise_ari": round(sum(aris) / len(aris), 4) if aris else 1.0,
                          "ari_vs_base": [adjusted_rand_index(base, r) for r in runs]},
            "fused": fused, "co_clustered_without_edges": unconnected, "split": split, "misplaced": misplaced[:max_listed],
            "misplaced_total": len(misplaced),
            "counts": {"fused": len(fused), "split": len(split), "misplaced": len(misplaced)}})
    return {"method": {"base": "louvain of components.build (sorted node order), seeded with declared folders",
                       "support_runs": k, "support_orders": "nodes sorted by sha1(f'{salt}|{id}'), salts 0..K-1",
                       "support_measures": "sensitivity to node order only; every run starts from the same "
                                           "declared-folder seed, which biases runs towards the declared modules",
                       "resolution": resolution, "home": "cluster holding the plurality of a module's members",
                       "max_listed_misplaced": max_listed, "listing_cap_is_display_only": True},
            "per_artifact": out}
