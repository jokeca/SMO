"""Reconstruction models: log-domain additive, row/col mean imputation, nuclear-norm MC."""

from __future__ import annotations

from typing import Optional, Sequence, Tuple

import numpy as np

Edge = Tuple[int, int]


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
    return np.exp(mu + alpha[:, None] + beta[None, :])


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
    diagnostics: Optional[dict] = None,
) -> np.ndarray:
    X = np.where(mask, y_obs, np.mean(y_obs[mask]))
    steps, converged = 0, False
    for steps in range(1, max_iter + 1):
        G = np.where(mask, X - y_obs, 0.0)
        Z = X - G
        u, s, vt = np.linalg.svd(Z, full_matrices=False)
        s_thresh = np.maximum(s - lam, 0.0)
        X_new = (u * s_thresh) @ vt
        if np.linalg.norm(X_new - X) <= tol * max(1.0, np.linalg.norm(X)):
            X = X_new
            converged = True
            break
        X = X_new
    if diagnostics is not None:
        diagnostics.update(selected_lambda=lam, steps=steps, converged=converged)
    return X


def fit_nuclear_norm_mc(
    values: np.ndarray,
    train_edges: Sequence[Edge],
    lambdas: Sequence[float] = (0.05, 0.1, 0.2, 0.5, 1.0, 2.0),
    seed: int = 0,
    diagnostics: Optional[dict] = None,
) -> np.ndarray:
    """Select lambda internally and optionally record final-fit stopping information."""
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

    X_full = _svt_complete_log(y, mask, best_lam, diagnostics=diagnostics)
    return np.exp(X_full)
