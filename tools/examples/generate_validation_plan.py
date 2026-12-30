#!/usr/bin/env python3
"""Generate concrete Stage-1 and Stage-2 measurement coordinates for a given matrix_id."""

import argparse
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from nandtools import coverage_aware_sequence, load_all_matrices


def main() -> None:
    parser = argparse.ArgumentParser(description="Export pre-committed measurement plan.")
    parser.add_argument("--data-dir", default="../data", help="Path to data directory.")
    parser.add_argument("--matrix-id", required=True, help="Target matrix_id.")
    parser.add_argument("--val-k", type=int, default=3, help="Number of Stage-2 validation entries.")
    parser.add_argument("--out-csv", default=None, help="Optional output CSV path.")
    args = parser.parse_args()

    matrices = load_all_matrices(args.data_dir)
    if args.matrix_id not in matrices:
        raise KeyError(f"Unknown matrix_id: {args.matrix_id}")
    rec = matrices[args.matrix_id]

    b_min = rec.rows + rec.cols - 1
    seq = coverage_aware_sequence(rec.rows, rec.cols)

    records = []
    for step, (i, j) in enumerate(seq):
        if step < b_min:
            stage = "stage1_backbone"
        elif step < b_min + args.val_k:
            stage = "stage2_validation"
        else:
            stage = "unmeasured"
        records.append({
            "step": step,
            "stage": stage,
            "row_idx": i,
            "col_idx": j,
            rec.row_condition: rec.row_labels[i],
            rec.col_condition: rec.col_labels[j],
        })

    df = pd.DataFrame(records)
    print(df.to_string(index=False))
    if args.out_csv:
        os.makedirs(os.path.dirname(args.out_csv) or ".", exist_ok=True)
        df.to_csv(args.out_csv, index=False)
        print(f"Saved plan to {args.out_csv}")


if __name__ == "__main__":
    main()
