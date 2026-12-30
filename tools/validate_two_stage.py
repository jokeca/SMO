#!/usr/bin/env python3
"""Two-stage independent validation protocol (Section 4 of the paper).

Stage 1: Fit the log-domain additive model on the minimal connected backbone (I + J - 1).
Stage 2: Audit predictions on a disjoint validation subset V of size k selected by
         continuing the coverage-aware degree-based sequence.
"""

import argparse
import pandas as pd

from nand_recon import (
    coverage_aware_sequence,
    fit_log_additive,
    load_all_matrices,
    omission_errors,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run two-stage validation protocol.")
    parser.add_argument("--data-dir", default="../data", help="Path to data directory.")
    parser.add_argument("--matrix-id", default=None, help="Single matrix_id (default: all 16).")
    parser.add_argument("--val-k", type=int, default=3, help="Stage-2 validation budget k = |V|.")
    parser.add_argument("--eps-rms", type=float, default=0.25, help="RMS error acceptance threshold.")
    parser.add_argument("--eps-max", type=float, default=1.0, help="Max multiplicative deviation threshold.")
    args = parser.parse_args()

    matrices = load_all_matrices(args.data_dir)
    target_ids = [args.matrix_id] if args.matrix_id else list(matrices.keys())

    rows_out = []
    for mid in target_ids:
        rec = matrices[mid]
        r, c = rec.rows, rec.cols
        b_min = r + c - 1
        seq = coverage_aware_sequence(r, c)
        stage1_train = seq[:b_min]
        holdout_1 = seq[b_min:]
        val_k = min(args.val_k, len(holdout_1))
        val_set = holdout_1[:val_k]

        pred = fit_log_additive(rec.values, stage1_train)
        v_rms, v_max = omission_errors(rec.values, pred, val_set)
        h_rms, h_max = omission_errors(rec.values, pred, holdout_1)

        r_rms = (v_rms / h_rms) if h_rms > 0 else float("nan")
        r_max = (v_max / h_max) if h_max > 0 else float("nan")
        accepted = (v_rms <= args.eps_rms) and (v_max <= args.eps_max)

        rows_out.append({
            "matrix_id": mid,
            "B_stage1": b_min,
            "val_k": val_k,
            "B_total": b_min + val_k,
            "V_rms": round(v_rms, 4),
            "H1_rms": round(h_rms, 4),
            "R_rms": round(r_rms, 3),
            "V_max": round(v_max, 4),
            "H1_max": round(h_max, 4),
            "R_max": round(r_max, 3),
            "decision": "ACCEPT" if accepted else "REJECT_FALLBACK",
        })

    print(pd.DataFrame(rows_out).to_string(index=False))


if __name__ == "__main__":
    main()
