# Characterization & Validation Tools (`tools/`)

This directory is organized into two subdirectories:

```text
tools/
├── README.md
├── requirements.txt
├── nandtools/                     # Core Python package & CLI
│   ├── __init__.py
│   ├── cli.py                     # CLI: inspect, sweep, validate
│   ├── data_loader.py             # Load ../data/ (16 matrices) or standalone 2D CSVs
│   ├── patterns.py                # Coverage-aware & randomized connected sequences
│   ├── models.py                  # Log-additive, row/col mean, nuclear-norm MC
│   └── metrics.py                 # E_RMS^{omit} and E_max^{omit}
└── examples/                      # Quick-start synthetic example & paper scripts
    ├── synthetic_5x4.csv          # Standalone 5x4 synthetic matrix
    ├── reproduce_figures.py       # Source data for Figures 1–4
    ├── run_evaluation.py          # Evaluate all 16 matrices (~50% budget)
    ├── validate_two_stage.py      # Two-stage independent validation on all 16 matrices
    └── generate_validation_plan.py # Export pre-committed Stage-1/Stage-2 coordinates
```

## Setup

```bash
cd tools
pip install -r requirements.txt
```

## Reproduce Figures 1–4

From the repository root, run

```bash
python3 tools/examples/reproduce_figures.py
```

The script reads the 16 measurement matrices from `data/` and writes three CSV files under `output/figures/`. Use `--out-dir` to change the destination.

| File | Computation |
| --- | --- |
| `models_and_placement.csv` | Figures 1 and 2. Compare three models on identical coverage-aware measurements, then compare placements with the additive model fixed. |
| `budget_curves.csv` | Figures 3 and 4. Reuse each path's prefixes across all budgets for the three representative matrices in panel order. |
| `completion_fits.csv` | Figure 1. Selected penalty, iteration count and stopping status for each final nuclear-norm fit. |

Figure 1 fits all three models on the same coverage-aware measurements. For nuclear-norm completion, each matrix uses seed 42 for the internal validation split. Select the penalty by validation RMS log error, then refit on all measured entries. The 300-iteration cap can stop a fit before it meets the tolerance.

Figures 2–4 use the same randomization procedure. Each matrix uses NumPy PCG64 seeds 0–29, one per sequence. Permute all edges, build a spanning tree with Kruskal's algorithm, then reshuffle the rejected edges in encounter order using the same generator. Append them to the tree. Matrices of the same shape share paths. The budget sweep reuses these sequences, so the half-budget points agree with Figure 2.

Each path is scored on its own omitted entries. The maximum deviation is `exp(max(abs(log(predicted) - log(measured)))) - 1`. Error bars and bands use one population standard deviation across paths. Their lower endpoints are clipped at zero for display. The summary gives each matrix equal weight and compares unrounded errors.

Add `--compare-protocols` to write `protocol_comparison.csv`. The paper uses the `sweep` columns. The `shared` columns use one seed-42 stream in Table 1 order and keep the rejected edges in their first permutation order. This sensitivity check changes only the random baseline. In `run_evaluation.py` and `nandtools.cli sweep`, omit `--seed` for the paper procedure. An explicit `--seed 42` selects the shared stream used by earlier releases. For the shared-stream comparison, run all matrices together.

## 1. CLI Quick Start (Synthetic Example)

Run from the `tools/` directory:

```bash
python3 -m nandtools.cli inspect examples/synthetic_5x4.csv
python3 -m nandtools.cli sweep --matrix examples/synthetic_5x4.csv --out example_output --random-runs 30
python3 -m nandtools.cli validate --matrix examples/synthetic_5x4.csv --out example_validation --validation-count 3
```

## 2. Paper Dataset Scripts (`../data/`)

The examples below use three validation points. Use `--val-k 5` for the validation ratios in Figure 8. The holdout must contain at least one validation point.

Run from the `tools/` directory:

```bash
# Evaluate all 16 matrices at ~50% budget (+ baseline model comparison)
python3 examples/run_evaluation.py --data-dir ../data --n-random 30 --compare-models --out-csv results_50pct.csv

# Run the two-stage independent validation protocol on all 16 matrices
python3 examples/validate_two_stage.py --data-dir ../data --val-k 3 --eps-rms 0.25 --eps-max 1.0

# Export a pre-committed measurement plan for one matrix
python3 examples/generate_validation_plan.py --data-dir ../data \
    --matrix-id chipC_PE_DR_retry_trigger_prob_default_read \
    --val-k 3 --out-csv plan_chipC_retry.csv
```
