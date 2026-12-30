#!/usr/bin/env python3
"""Recompute the data for Figures 1–4 from the NAND measurement CSVs."""

import argparse
from pathlib import Path
import sys

import numpy as np
import pandas as pd

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import nandtools as nt


# Table 1 order determines how the shared random stream is consumed.
MATRICES = {
    "chipA_PE_DR_max_fbc_default_read": "A · DR D",
    "chipA_PE_DR_max_fbc_bestretry_read": "A · DR BR",
    "chipA_PT_RT_max_fbc_default_read_pe300": "A · T 300",
    "chipA_PT_RT_max_fbc_default_read_pe1k": "A · T 1k",
    "chipA_PT_RT_max_fbc_default_read_pe3k": "A · T 3k",
    "chipA_PT_RT_max_fbc_default_read_pe5k": "A · T 5k",
    "chipA_PT_RT_max_fbc_bestretry_read_pe300": "A · T BR 300",
    "chipB_PT_RT_max_fbc_default_read_pe300": "B · T 300",
    "chipB_PT_RT_max_fbc_default_read_pe5k": "B · T 5k",
    "chipC_PE_DR_retry_trigger_prob_default_read": "C · Retry",
    "chipC_PE_DR_soft_decode_trigger_prob_bestretry_read": "C · Soft",
    "chipC_PE_DR_uecc_prob": "C · UECC",
    "chipC_PE_DR_max_fbc": "C · Max",
    "chipC_PE_DR_avg_fbc": "C · Avg",
    "chipC_PE_open_ratio_max_fbc": "C · Open",
    "chipC_PE_DR_bestretry_max_fbc_no_last_wl": "C · BR ex. WL",
}
PANELS = ("chipA_PE_DR_max_fbc_default_read", "chipC_PE_DR_max_fbc",
          "chipA_PT_RT_max_fbc_default_read_pe5k")
RUNS = 30
SEED = 42


def errors(values, path, budget, model=nt.fit_log_additive, **kwargs):
    prediction = model(values, path[:budget], **kwargs)
    return nt.omission_errors(values, prediction, sorted(path[budget:]))


def random_stats(values, paths, budget):
    scores = np.array([errors(values, p, budget) for p in paths])
    return scores.mean(axis=0), scores.std(axis=0, ddof=0)


def comparisons(records, diagnostics):
    for mid, label in MATRICES.items():
        a = records[mid].values
        rows, cols = a.shape
        b = nt.default_budget_50pct(rows, cols)
        fixed = nt.coverage_aware_sequence(rows, cols)
        paths = nt.random_paths(rows, cols, RUNS)
        (rr, rm), (sr, sm) = random_stats(a, paths, b)
        cr, cm = errors(a, fixed, b)
        ir, im = errors(a, fixed, b, nt.fit_row_col_mean)
        fit = {"matrix_id": mid}
        nr, nm = errors(a, fixed, b, nt.fit_nuclear_norm_mc, seed=SEED, diagnostics=fit)
        diagnostics.append(fit)
        yield dict(matrix_id=mid, label=label, budget=b, cells=a.size,
                   cov_additive_rms=cr, cov_additive_max=cm, rand_mean_rms=rr,
                   rand_std_rms=sr, rand_mean_max=rm, rand_std_max=sm,
                   mean_imp_rms=ir, mean_imp_max=im, nuc_norm_mc_rms=nr, nuc_norm_mc_max=nm)


def budget_curves(records):
    for mid in PANELS:
        a = records[mid].values
        rows, cols = a.shape
        fixed = nt.coverage_aware_sequence(rows, cols)
        paths = nt.random_paths(rows, cols, RUNS)
        for b in range(rows + cols - 1, a.size):
            fixed_scores = errors(a, fixed, b)
            means, stds = random_stats(a, paths, b)
            row = dict(matrix_id=mid, budget=b, cells=a.size)
            for metric, score, avg, sd in zip(("rms", "max"), fixed_scores, means, stds):
                row[f"structured_{metric}"] = score
                row[f"random_mean_{metric}"] = avg
                row[f"random_band_low_{metric}"] = max(0.0, avg - sd)
                row[f"random_band_high_{metric}"] = avg + sd
            yield row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=TOOLS.parent / "data")
    parser.add_argument("--out-dir", type=Path, default=Path("output/figures"))
    parser.add_argument("--compare-protocols", action="store_true",
                        help="Also compare with one shared seed-42 stream in Table 1 order.")
    args = parser.parse_args()
    records = nt.load_all_matrices(str(args.data_dir))
    if set(records) != set(MATRICES):
        parser.error("Expected the 16 study matrices in data/metadata/matrices.csv.")
    diagnostics = []
    table = pd.DataFrame(comparisons(records, diagnostics))
    curves = pd.DataFrame(budget_curves(records))
    diagnostics = pd.DataFrame(diagnostics)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    table.to_csv(args.out_dir / "models_and_placement.csv", index=False)
    curves.to_csv(args.out_dir / "budget_curves.csv", index=False)
    diagnostics.to_csv(args.out_dir / "completion_fits.csv", index=False)

    models = table[["cov_additive_rms", "nuc_norm_mc_rms", "mean_imp_rms"]]
    print("Figure 1  Mean RMS and number of lowest errors")
    winners = models.idxmin(axis=1)
    for key in models:
        print(f"  {key}  {models[key].mean():.3f}  {(winners == key).sum()}/{len(table)}")
    print(f"  Completion fits reaching the cap before tolerance: "
          f"{(~diagnostics.converged).sum()}/{len(table)}")
    s, r = table.cov_additive_rms, table.rand_mean_rms
    print(f"Figure 2  Lower RMS on {(s < r).sum()}/{len(table)} matrices. "
          f"Mean RMS {r.mean():.6f} to {s.mean():.6f} ({100 * (1 - s.mean()/r.mean()):.2f}% reduction).")
    print(f"  Lower maximum deviation on {(table.cov_additive_max < table.rand_mean_max).sum()}/{len(table)} matrices.")
    print(f"Figures 3 and 4  {len(curves)} budget points. Half-budget RMS reductions")
    half_budget = table.set_index("matrix_id").budget
    by_budget = curves.set_index(["matrix_id", "budget"])
    for mid in PANELS:
        point = by_budget.loc[(mid, half_budget[mid])]
        print(f"  {mid}  {100 * (1 - point.structured_rms/point.random_mean_rms):.1f}%")

    if args.compare_protocols:
        # Replay the previous stream across all matrices without resetting it.
        rng = np.random.default_rng(SEED)
        check = table[["matrix_id", "budget", "cov_additive_rms", "rand_mean_rms"]].rename(
            columns={"cov_additive_rms": "structured_rms", "rand_mean_rms": "sweep_random_rms"})
        shared_means = []
        for mid in MATRICES:
            a = records[mid].values
            paths = nt.random_paths(*a.shape, RUNS, rng=rng)
            means, _ = random_stats(a, paths, half_budget[mid])
            shared_means.append(means[0])
        check["shared_random_rms"] = shared_means
        check["wins_shared"] = check.structured_rms < check.shared_random_rms
        check["wins_sweep"] = check.structured_rms < check.sweep_random_rms
        check.to_csv(args.out_dir / "protocol_comparison.csv", index=False)
        print(f"Sensitivity check  Shared seed-42 stream gives lower structured RMS on "
              f"{check.wins_shared.sum()}/{len(check)} matrices.")
    print(f"Saved CSV files in {args.out_dir}")


if __name__ == "__main__":
    main()
