"""Measurement placement patterns on the bipartite condition graph."""

from __future__ import annotations

from typing import List, Optional, Tuple

import numpy as np

Edge = Tuple[int, int]


def coverage_aware_sequence(rows: int, cols: int) -> List[Edge]:
    """Deterministic, value-independent coverage-aware nested measurement sequence."""
    in_rows = {0}
    in_cols = set()
    row_deg = [0] * rows
    col_deg = [0] * cols
    selected: List[Edge] = []
    selected_set = set()

    total_vertices = rows + cols
    while len(in_rows) + len(in_cols) < total_vertices:
        best_key = None
        best_edge: Optional[Edge] = None
        for i in range(rows):
            for j in range(cols):
                if (i, j) in selected_set:
                    continue
                r_in = i in in_rows
                c_in = j in in_cols
                if r_in == c_in:
                    continue
                in_deg = row_deg[i] if r_in else col_deg[j]
                key = (in_deg, i, j)
                if best_key is None or key < best_key:
                    best_key = key
                    best_edge = (i, j)
        assert best_edge is not None
        i, j = best_edge
        selected.append(best_edge)
        selected_set.add(best_edge)
        in_rows.add(i)
        in_cols.add(j)
        row_deg[i] += 1
        col_deg[j] += 1

    while len(selected) < rows * cols:
        best_key = None
        best_edge = None
        for i in range(rows):
            for j in range(cols):
                if (i, j) in selected_set:
                    continue
                key = (row_deg[i] + col_deg[j], i, j)
                if best_key is None or key < best_key:
                    best_key = key
                    best_edge = (i, j)
        assert best_edge is not None
        i, j = best_edge
        selected.append(best_edge)
        selected_set.add(best_edge)
        row_deg[i] += 1
        col_deg[j] += 1

    return selected


def random_connected_sequence(rows: int, cols: int, rng: np.random.Generator) -> List[Edge]:
    """Randomized nested sequence: Kruskal spanning tree + remaining edges in shuffled order."""
    all_edges: List[Edge] = [(i, j) for i in range(rows) for j in range(cols)]
    perm = rng.permutation(len(all_edges))
    shuffled = [all_edges[idx] for idx in perm]

    parent = list(range(rows + cols))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> bool:
        ra, rb = find(a), find(b)
        if ra == rb:
            return False
        parent[rb] = ra
        return True

    tree: List[Edge] = []
    rest: List[Edge] = []
    for i, j in shuffled:
        if union(i, rows + j):
            tree.append((i, j))
        else:
            rest.append((i, j))
    return tree + rest
