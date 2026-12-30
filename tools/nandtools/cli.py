"""Command-line interface for nandtools (inspect, sweep, validate)."""

from __future__ import annotations

import argparse
import os

import numpy as np
import pandas as pd

from .data_loader import default_budget_50pct, load_matrix_csv
from .metrics import omission_errors
from .models import fit_log_additive
from .patterns import coverage_aware_sequence, random_paths


def cmd_inspect(args: argparse.Namespace) -> None:
    rec = load_matrix_csv(args.matrix)
    r, c = rec.rows, rec.cols
    n = r * c
    b_min = r + c - 1
    b_50 = default_budget_50pct(r, c)
    print(f"Matrix: {args.matrix}")
    print(f"Shape: {r} x {c} ({n} entries)")
    print(f"Min/Max value: {rec.values.min():.4f} / {rec.values.max():.4f}")
    print(f"Min identifiable budget (I+J-1): {b_min}")
    print(f"Default ~50% budget: {b_50} ({100.0 * (1 - b_50 / n):.1f}% reduction)")


def cmd_sweep(args: argparse.Namespace) -> None:
    rec = load_matrix_csv(args.matrix)
    r, c = rec.rows, rec.cols
    n = r * c
    b_min = r + c - 1
    seq_cov = coverage_aware_sequence(r, c)
    all_edges = [(i, j) for i in range(r) for j in range(c)]
    rng = None if args.seed is None else np.random.default_rng(args.seed)
    rand_seqs = random_paths(r, c, args.random_runs, rng)

    rows_out = []
    for b in range(b_min, n):
        tr_cov = seq_cov[:b]
        ho_cov = [e for e in all_edges if e not in set(tr_cov)]
        pred_cov = fit_log_additive(rec.values, tr_cov)
        cov_rms, cov_max = omission_errors(rec.values, pred_cov, ho_cov)

        rand_rms, rand_max = [], []
        for s_r in rand_seqs:
            tr_r = s_r[:b]
            ho_r = [e for e in all_edges if e not in set(tr_r)]
            pr_r = fit_log_additive(rec.values, tr_r)
            rr, rm = omission_errors(rec.values, pr_r, ho_r)
            rand_rms.append(rr)
            rand_max.append(rm)

        rows_out.append({
            "budget": b,
            "ratio": round(b / n, 4),
            "cov_rms": round(cov_rms, 6),
            "cov_max": round(cov_max, 6),
            "rand_mean_rms": round(float(np.mean(rand_rms)), 6),
            "rand_std_rms": round(float(np.std(rand_rms)), 6),
            "rand_mean_max": round(float(np.mean(rand_max)), 6),
        })

    df = pd.DataFrame(rows_out)
    os.makedirs(args.out, exist_ok=True)
    out_path = os.path.join(args.out, "sweep_summary.csv")
    df.to_csv(out_path, index=False)
    print(df.to_string(index=False))
    print(f"Saved sweep results to {out_path}")


def cmd_validate(args: argparse.Namespace) -> None:
    rec = load_matrix_csv(args.matrix)
    r, c = rec.rows, rec.cols
    b_min = r + c - 1
    seq = coverage_aware_sequence(r, c)
    stage1 = seq[:b_min]
    holdout_1 = seq[b_min:]
    val_k = min(args.validation_count, len(holdout_1))
    val_set = holdout_1[:val_k]

    pred = fit_log_additive(rec.values, stage1)
    v_rms, v_max = omission_errors(rec.values, pred, val_set)
    h_rms, h_max = omission_errors(rec.values, pred, holdout_1)
    r_rms = (v_rms / h_rms) if h_rms > 0 else float("nan")
    r_max = (v_max / h_max) if h_max > 0 else float("nan")
    accepted = (v_rms <= args.eps_rms) and (v_max <= args.eps_max)

    df = pd.DataFrame([{
        "matrix": os.path.basename(args.matrix),
        "B_stage1": b_min,
        "validation_k": val_k,
        "B_total": b_min + val_k,
        "V_rms": round(v_rms, 6),
        "H1_rms": round(h_rms, 6),
        "R_rms": round(r_rms, 4),
        "V_max": round(v_max, 6),
        "H1_max": round(h_max, 6),
        "R_max": round(r_max, 4),
        "decision": "ACCEPT" if accepted else "REJECT_FALLBACK",
    }])
    os.makedirs(args.out, exist_ok=True)
    out_path = os.path.join(args.out, "validation_summary.csv")
    df.to_csv(out_path, index=False)
    print(df.to_string(index=False))
    print(f"Saved validation results to {out_path}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m nandtools.cli", description="NAND characterization CLI.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_ins = sub.add_parser("inspect", help="Inspect a 2D numeric matrix CSV.")
    p_ins.add_argument("matrix", help="Path to headerless 2D numeric CSV.")
    p_ins.set_defaults(func=cmd_inspect)

    p_swp = sub.add_parser("sweep", help="Sweep measurement budget from I+J-1 to IJ-1.")
    p_swp.add_argument("--matrix", required=True, help="Path to headerless 2D numeric CSV.")
    p_swp.add_argument("--out", required=True, help="Output directory.")
    p_swp.add_argument("--random-runs", type=int, default=30, help="Number of random sequences.")
    p_swp.add_argument("--seed", type=int, help="Use the earlier shared stream instead of the paper paths.")
    p_swp.set_defaults(func=cmd_sweep)

    p_val = sub.add_parser("validate", help="Run two-stage independent validation on a 2D matrix CSV.")
    p_val.add_argument("--matrix", required=True, help="Path to headerless 2D numeric CSV.")
    p_val.add_argument("--out", required=True, help="Output directory.")
    p_val.add_argument("--validation-count", type=int, default=3, help="Stage-2 validation budget k.")
    p_val.add_argument("--eps-rms", type=float, default=0.25, help="RMS acceptance threshold.")
    p_val.add_argument("--eps-max", type=float, default=1.0, help="Max deviation acceptance threshold.")
    p_val.set_defaults(func=cmd_validate)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
