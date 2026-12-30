"""Omission error metrics defined in Section 3.5 of the paper."""

from __future__ import annotations

from typing import Sequence, Tuple

import numpy as np

Edge = Tuple[int, int]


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
