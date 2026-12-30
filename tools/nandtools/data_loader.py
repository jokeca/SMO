"""Data loaders for both the 16-matrix dataset directory and standalone 2D matrix CSVs."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Dict, List

import numpy as np
import pandas as pd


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


def load_matrix_csv(csv_path: str) -> MatrixRecord:
    """Load a standalone headerless 2D numeric CSV (e.g., examples/synthetic_5x4.csv)."""
    mat = np.loadtxt(csv_path, delimiter=",", dtype=np.float64)
    if mat.ndim != 2:
        raise ValueError(f"Expected a 2D matrix in {csv_path}, got shape {mat.shape}")
    if (mat <= 0).any():
        raise ValueError(f"Matrix in {csv_path} contains non-positive entries.")
    rows, cols = mat.shape
    stem = os.path.splitext(os.path.basename(csv_path))[0]
    return MatrixRecord(
        matrix_id=stem,
        chip="synthetic",
        vendor="synthetic",
        part="synthetic",
        domain="generic",
        indicator="value",
        endpoint="unspecified",
        slice_name="slice_000",
        rows=rows,
        cols=cols,
        row_condition="row",
        col_condition="col",
        row_labels=[str(i) for i in range(rows)],
        col_labels=[str(j) for j in range(cols)],
        value_unit="unit",
        values=mat,
    )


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
