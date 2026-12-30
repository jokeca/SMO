#!/usr/bin/env python3
"""Evaluate coverage-aware structured vs. randomized measurement placement
and optional reconstruction model baselines across the 16 NAND matrices in ../data/.
"""

import argparse
import os
import sys
from typing import List

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from nandtools import (
    coverage_aware_sequence,
    default_budget_50pct,
    fit_log_additive,
    fit_nuclear_norm_mc,
    fit_row_col_mean,
    load_all_matrices,
    omission_errors,
    random_paths,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate NAND matrix reconstruction.")
    parser.add_argument("--data-dir", default="../data", help="Path to data directory.")
    parser.add_argument("--matrix-id", default=None, help="Evaluate a single matrix_id (default: all 16).")
    parser.add_argument("--n-random", type=int, default=30, help="Number of randomized sequences.")
    parser.add_argument("--seed", type=int, help="Use the earlier shared random stream instead of the paper paths. Sets the model validation seed as well.")
    parser.add_argument("--compare-models", action="store_true", help="Also compare mean imputation & matrix completion.")
    parser.add_argument("--out-csv", default=None, help="Optional path to save summary CSV.")
    args = parser.parse_args()

    matrices = load_all_matrices(args.data_dir)
    if args.matrix_id is not None:
        if args.matrix_id not in matrices:
            raise KeyError(f"Unknown matrix_id: {args.matrix_id}")
        target_ids = [args.matrix_id]
    else:
        target_ids = list(matrices.keys())

    rng = None if args.seed is None else np.random.default_rng(args.seed)
    validation_seed = 42 if args.seed is None else args.seed
    rows_out: List[dict] = []

    for mid in target_ids:
        rec = matrices[mid]
        r, c = rec.rows, rec.cols
        budget = default_budget_50pct(r, c)
        all_edges = [(i, j) for i in range(r) for j in range(c)]

        seq_cov = coverage_aware_sequence(r, c)
        train_cov = seq_cov[:budget]
        hold_cov = [e for e in all_edges if e not in set(train_cov)]

        pred_add = fit_log_additive(rec.values, train_cov)
        cov_rms, cov_max = omission_errors(rec.values, pred_add, hold_cov)

        rand_rms_list, rand_max_list = [], []
        for seq_r in random_paths(r, c, args.n_random, rng):
            tr_r = seq_r[:budget]
            ho_r = [e for e in all_edges if e not in set(tr_r)]
            pr_r = fit_log_additive(rec.values, tr_r)
            rr, rm = omission_errors(rec.values, pr_r, ho_r)
            rand_rms_list.append(rr)
            rand_max_list.append(rm)

        entry = {
            "matrix_id": mid,
            "size": f"{r}x{c}",
            "budget": budget,
            "cov_additive_rms": round(cov_rms, 4),
            "cov_additive_max": round(cov_max, 4),
            "rand_mean_rms": round(float(np.mean(rand_rms_list)), 4),
            "rand_std_rms": round(float(np.std(rand_rms_list)), 4),
            "rand_mean_max": round(float(np.mean(rand_max_list)), 4),
            "cov_beats_rand_mean": cov_rms < float(np.mean(rand_rms_list)),
        }

        if args.compare_models:
            pred_mean = fit_row_col_mean(rec.values, train_cov)
            m_rms, _ = omission_errors(rec.values, pred_mean, hold_cov)
            pred_mc = fit_nuclear_norm_mc(rec.values, train_cov, seed=validation_seed)
            mc_rms, _ = omission_errors(rec.values, pred_mc, hold_cov)
            entry["mean_imp_rms"] = round(m_rms, 4)
            entry["nuc_norm_mc_rms"] = round(mc_rms, 4)

        rows_out.append(entry)

    df = pd.DataFrame(rows_out)
    print(df.to_string(index=False))
    if len(df) > 1:
        wins = int(df["cov_beats_rand_mean"].sum())
        print(f"\nCoverage-aware beats mean of {args.n_random} random sequences: {wins}/{len(df)} matrices")
        if args.compare_models:
            print(
                f"Mean RMS across {len(df)} matrices -> "
                f"Additive: {df['cov_additive_rms'].mean():.3f}, "
                f"MeanImp: {df['mean_imp_rms'].mean():.3f}, "
                f"NucNormMC: {df['nuc_norm_mc_rms'].mean():.3f}"
            )

    if args.out_csv:
        os.makedirs(os.path.dirname(args.out_csv) or ".", exist_ok=True)
        df.to_csv(args.out_csv, index=False)
        print(f"Saved summary to {args.out_csv}")


if __name__ == "__main__":
    main()
