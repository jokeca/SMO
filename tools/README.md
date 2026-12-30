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
    ├── run_evaluation.py          # Evaluate all 16 matrices (~50% budget)
    ├── validate_two_stage.py      # Two-stage independent validation on all 16 matrices
    └── generate_validation_plan.py # Export pre-committed Stage-1/Stage-2 coordinates
```

## Setup

```bash
cd tools
pip install -r requirements.txt
```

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
