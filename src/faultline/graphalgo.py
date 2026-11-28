"""Deterministic graph algorithms. Every function sorts its inputs first."""

from __future__ import annotations


def sccs(nodes: list[str], edges: dict[tuple[str, str], int]) -> list[list[str]]:
    """Tarjan (iterative). Returns components sorted by size desc, then first member."""
    succ: dict[str, list[str]] = {n: [] for n in sorted(nodes)}
    for (a, b) in sorted(edges):
        succ[a].append(b)
    index, low, on, stack, out = {}, {}, set(), [], []
    counter = 0
    for start in sorted(succ):
        if start in index:
            continue
        work = [(start, 0)]
        while work:
            v, i = work.pop()
            if i == 0:
                index[v] = low[v] = counter
                counter += 1
                stack.append(v)
                on.add(v)
            recurse = False
            for j in range(i, len(succ[v])):
                w = succ[v][j]
                if w not in index:
                    work.append((v, j + 1))
                    work.append((w, 0))
                    recurse = True
                    break
                if w in on:
                    low[v] = min(low[v], index[w])
            if recurse:
                continue
            if low[v] == index[v]:
                comp = []
                while True:
                    w = stack.pop()
                    on.discard(w)
                    comp.append(w)
                    if w == v:
                        break
                out.append(sorted(comp))
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[v])
    return sorted(out, key=lambda c: (-len(c), c[0]))


def feedback_arc_set(nodes: list[str], edges: dict[tuple[str, str], int]) -> tuple[list[str], list[tuple[str, str]]]:
    """Greedy Eades–Lin–Smyth on a weighted digraph.

    Returns (vertex order, back edges). Removing the back edges leaves a DAG; the heuristic
    keeps heavy edges forward, so the back edges are the light 'upward' imports.
    """
    remaining = set(nodes)
    out_w = {n: {} for n in nodes}
    in_w = {n: {} for n in nodes}
    for (a, b), w in sorted(edges.items()):
        if a != b:
            out_w[a][b] = w
            in_w[b][a] = w

    def degree(n, table):
        return sum(w for m, w in table[n].items() if m in remaining)

    s1, s2 = [], []
    while remaining:
        progress = True
        while progress:
            progress = False
            for n in sorted(remaining):
                if n in remaining and degree(n, out_w) == 0:
                    s2.insert(0, n); remaining.discard(n); progress = True
            for n in sorted(remaining):
                if n in remaining and degree(n, in_w) == 0:
                    s1.append(n); remaining.discard(n); progress = True
        if remaining:
            u = min(remaining, key=lambda n: (-(degree(n, out_w) - degree(n, in_w)), n))
            s1.append(u)
            remaining.discard(u)
    order = _sift(s1 + s2, out_w, in_w)
    pos = {n: i for i, n in enumerate(order)}
    back = sorted((a, b) for (a, b) in edges if a != b and pos[a] > pos[b])
    return order, back


def _sift(order: list[str], out_w: dict, in_w: dict, max_passes: int = 20) -> list[str]:
    """Local refinement of the ELS order: move single vertices to the position that minimises
    the total back-edge weight. Deterministic (sorted vertices, strict improvement, earliest
    best position)."""
    for _ in range(max_passes):
        improved = False
        for v in sorted(order):
            rest = [u for u in order if u != v]
            # cost(p) = weight of v's out-edges to vertices before p + in-edges from vertices at/after p
            cost = sum(in_w[v].get(u, 0) for u in rest)
            best_p, best = 0, cost
            for p, u in enumerate(rest, 1):
                cost += out_w[v].get(u, 0) - in_w[v].get(u, 0)
                if cost < best:
                    best_p, best = p, cost
            current_p = order.index(v)
            cur_cost = sum(out_w[v].get(u, 0) for u in rest[:current_p]) + sum(in_w[v].get(u, 0) for u in rest[current_p:])
            if best < cur_cost:
                order = rest[:best_p] + [v] + rest[best_p:]
                improved = True
        if not improved:
            break
    return order


def layers(nodes: list[str], edges: dict[tuple[str, str], int], back: list[tuple[str, str]]) -> dict[str, int]:
    """Longest path to a sink in the DAG left after removing back edges. 0 = bottom layer."""
    cut = set(back)
    succ = {n: sorted(b for (a, b) in edges if a == n and a != b and (a, b) not in cut) for n in nodes}
    layer: dict[str, int] = {}

    def visit(n):
        stack = [(n, False)]
        while stack:
            v, done = stack.pop()
            if v in layer:
                continue
            if done:
                layer[v] = 1 + max((layer[w] for w in succ[v]), default=-1)
                continue
            stack.append((v, True))
            stack.extend((w, False) for w in succ[v] if w not in layer)

    for n in sorted(nodes):
        visit(n)
    return layer
