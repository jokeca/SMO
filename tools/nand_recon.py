"""Core library for measurement-efficient NAND flash reliability characterization.

Implements:
- Data loading for the 16 complete matrices in ../data/
- Coverage-aware structured measurement selection (bipartite spanning tree + degree balancing)
- Randomized connected measurement selection (Kruskal spanning tree + random tail)
- Log-domain additive reconstruction (least squares with alpha_0 = beta_0 = 0)
- Baseline reconstruction models: row/column mean imputation and log-domain nuclear-norm completion
- Omission error metrics: E_RMS^{omit} and E_max^{omit}
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

Edge = Tuple[int, int]


@dataclass
class MatrixRecord:
    matrix_id: str
    chip: str
    vendor: str
    part: str
    domain: str
    indicator: str
    endpoint: str
    slice_name: str
    rows: int
    cols: int
    row_condition: str
    col_condition: str
    row_labels: List[str]
    col_labels: List[str]
    value_unit: str
    values: np.ndarray  # shape (rows, cols), strictly positive float64


def default_budget_50pct(rows: int, cols: int) -> int:
    """Budget rule from Table 2: B_A ~= N/2 and B_A >= I + J - 1."""
    n = rows * cols
    b_min = rows + cols - 1
    b_half = (n + 1) // 2  # 4x4->8, 5x4->10, 4x5->10, 5x5->13
    return max(b_min, b_half)


def load_all_matrices(data_dir: str = "../data") -> Dict[str, MatrixRecord]:
    """Load all 16 matrices from data/chips/*.csv using metadata/."""
    meta_path = os.path.join(data_dir, "metadata", "matrices.csv")
    cond_path = os.path.join(data_dir, "metadata", "conditions.csv")
    chips_dir = os.path.join(data_dir, "chips")

    meta_df = pd.read_csv(meta_path)
    cond_df = pd.read_csv(cond_path)

    chip_frames = []
    for fname in sorted(os.listdir(chips_dir)):
        if fname.endswith(".csv") and not fname.startswith("."):
            chip_frames.append(pd.read_csv(os.path.join(chips_dir, fname)))
    if not chip_frames:
        raise FileNotFoundError(f"No chip CSV files found in {chips_dir}")
    all_df = pd.concat(chip_frames, ignore_index=True)

    # Normalize label strings to avoid int/str mismatch (e.g., "-25" vs -25)
    cond_df["level_label_str"] = cond_df["level_label"].astype(str)
    all_df["row_level_str"] = all_df["row_level"].astype(str)
    all_df["col_level_str"] = all_df["col_level"].astype(str)

    records: Dict[str, MatrixRecord] = {}
    for _, mrow in meta_df.iterrows():
        mid = str(mrow["matrix_id"])
        mc = cond_df[cond_df["matrix_id"] == mid]
        row_labels = (
            mc[mc["dimension"] == "row"]
            .sort_values("level_index")["level_label_str"]
            .tolist()
        )
        col_labels = (
            mc[mc["dimension"] == "col"]
            .sort_values("level_index")["level_label_str"]
            .tolist()
        )

        sub = all_df[all_df["matrix_id"] == mid]
        r_idx = {lbl: i for i, lbl in enumerate(row_labels)}
        c_idx = {lbl: j for j, lbl in enumerate(col_labels)}

        rows, cols = len(row_labels), len(col_labels)
        mat = np.full((rows, cols), np.nan, dtype=np.float64)
        for _, drow in sub.iterrows():
            i = r_idx[drow["row_level_str"]]
            j = c_idx[drow["col_level_str"]]
            mat[i, j] = float(drow["value"])

        if np.isnan(mat).any():
            raise ValueError(f"Matrix {mid} has missing entries.")
        if (mat <= 0).any():
            raise ValueError(f"Matrix {mid} has non-positive entries.")

        records[mid] = MatrixRecord(
            matrix_id=mid,
            chip=str(mrow["chip"]),
            vendor=str(mrow["vendor"]),
            part=str(mrow["part"]) if "part" in mrow and pd.notna(mrow["part"]) else "unspecified",
            domain=str(mrow["domain"]),
            indicator=str(mrow["indicator"]),
            endpoint=str(mrow["endpoint"]),
            slice_name=str(mrow["slice"]),
            rows=rows,
            cols=cols,
            row_condition=str(mrow["row_condition"]),
            col_condition=str(mrow["col_condition"]),
            row_labels=row_labels,
            col_labels=col_labels,
            value_unit=str(mrow["value_unit"]),
            values=mat,
        )
    return records


def coverage_aware_sequence(rows: int, cols: int) -> List[Edge]:
    """Deterministic, value-independent coverage-aware nested measurement sequence.

    1) Spanning tree backbone starting from row vertex 0:
       At each step select an unmeasured edge connecting an in-component vertex
       to an out-of-component vertex, choosing the edge incident to the
       in-component vertex with smallest measured degree (ties broken by
       row-major order (i, j)).
    2) Remaining entries:
       Iteratively select the unmeasured edge (i, j) minimizing deg(row i) + deg(col j),
       ties broken by row-major order (i, j).
    """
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


def fit_log_additive(
    values: np.ndarray,
    train_edges: Sequence[Edge],
) -> np.ndarray:
    """Fit Y_{ij} = ln F_{ij} ~= mu + alpha_i + beta_j with alpha_0 = beta_0 = 0."""
    rows, cols = values.shape
    n_obs = len(train_edges)
    n_params = 1 + (rows - 1) + (cols - 1)
    A = np.zeros((n_obs, n_params), dtype=np.float64)
    y = np.zeros(n_obs, dtype=np.float64)

    for k, (i, j) in enumerate(train_edges):
        A[k, 0] = 1.0
        if i > 0:
            A[k, i] = 1.0
        if j > 0:
            A[k, rows + j - 1] = 1.0
        y[k] = np.log(values[i, j])

    theta, _, _, _ = np.linalg.lstsq(A, y, rcond=None)
    mu = theta[0]
    alpha = np.concatenate(([0.0], theta[1:rows]))
    beta = np.concatenate(([0.0], theta[rows:]))
    y_hat = mu + alpha[:, None] + beta[None, :]
    return np.exp(y_hat)


def fit_row_col_mean(
    values: np.ndarray,
    train_edges: Sequence[Edge],
) -> np.ndarray:
    """Row/column mean imputation baseline (computed in value domain)."""
    rows, cols = values.shape
    mask = np.zeros((rows, cols), dtype=bool)
    for i, j in train_edges:
        mask[i, j] = True

    global_mean = float(np.mean(values[mask]))
    row_means = np.array(
        [np.mean(values[i, mask[i]]) if mask[i].any() else np.nan for i in range(rows)],
        dtype=np.float64,
    )
    col_means = np.array(
        [np.mean(values[mask[:, j], j]) if mask[:, j].any() else np.nan for j in range(cols)],
        dtype=np.float64,
    )

    f_hat = values.copy()
    for i in range(rows):
        for j in range(cols):
            if mask[i, j]:
                continue
            rm, cm = row_means[i], col_means[j]
            if not np.isnan(rm) and not np.isnan(cm):
                f_hat[i, j] = 0.5 * (rm + cm)
            elif not np.isnan(rm):
                f_hat[i, j] = rm
            elif not np.isnan(cm):
                f_hat[i, j] = cm
            else:
                f_hat[i, j] = global_mean
    return np.maximum(f_hat, 1e-12)


def _svt_complete_log(
    y_obs: np.ndarray,
    mask: np.ndarray,
    lam: float,
    max_iter: int = 300,
    tol: float = 1e-5,
) -> np.ndarray:
    """Solve min_X 0.5 ||P_mask(X - Y)||_F^2 + lam ||X||_* via proximal gradient (SVT)."""
    X = np.where(mask, y_obs, np.mean(y_obs[mask]))
    for _ in range(max_iter):
        G = np.where(mask, X - y_obs, 0.0)
        Z = X - G
        u, s, vt = np.linalg.svd(Z, full_matrices=False)
        s_thresh = np.maximum(s - lam, 0.0)
        X_new = (u * s_thresh) @ vt
        if np.linalg.norm(X_new - X) <= tol * max(1.0, np.linalg.norm(X)):
            X = X_new
            break
        X = X_new
    return X


def fit_nuclear_norm_mc(
    values: np.ndarray,
    train_edges: Sequence[Edge],
    lambdas: Sequence[float] = (0.05, 0.1, 0.2, 0.5, 1.0, 2.0),
    seed: int = 0,
) -> np.ndarray:
    """Log-domain nuclear-norm regularized matrix completion with internal lambda selection."""
    rows, cols = values.shape
    y = np.log(values)
    mask = np.zeros((rows, cols), dtype=bool)
    for i, j in train_edges:
        mask[i, j] = True

    rng = np.random.default_rng(seed)
    best_lam = lambdas[0]
    if len(train_edges) >= 4:
        perm = rng.permutation(len(train_edges))
        n_val = max(1, len(train_edges) // 5)
        val_edges = [train_edges[idx] for idx in perm[:n_val]]
        sub_mask = mask.copy()
        for i, j in val_edges:
            sub_mask[i, j] = False
        best_err = float("inf")
        for lam in lambdas:
            X_sub = _svt_complete_log(y, sub_mask, lam)
            err = float(np.sqrt(np.mean([(X_sub[i, j] - y[i, j]) ** 2 for i, j in val_edges])))
            if err < best_err:
                best_err = err
                best_lam = lam

    X_full = _svt_complete_log(y, mask, best_lam)
    return np.exp(X_full)


def omission_errors(
    values: np.ndarray,
    predicted: np.ndarray,
    eval_edges: Sequence[Edge],
) -> Tuple[float, float]:
    """Return (E_RMS^{omit}, E_max^{omit}) over eval_edges."""
    if not eval_edges:
        return 0.0, 0.0
    diffs = np.array(
        [np.log(predicted[i, j]) - np.log(values[i, j]) for i, j in eval_edges],
        dtype=np.float64,
    )
    e_rms = float(np.sqrt(np.mean(diffs ** 2)))
    e_max = float(np.exp(np.max(np.abs(diffs))) - 1.0)
    return e_rms, e_max
