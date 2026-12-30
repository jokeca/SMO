# Characterization & Validation Tools

This directory provides reproducible Python scripts for the measurement-efficient NAND flash reliability characterization workflow described in the paper:

- **Coverage-aware structured measurement selection** (connected bipartite spanning tree + balanced degree coverage)
- **Log-domain additive reconstruction** (`ln F_ij ~= mu + alpha_i + beta_j`)
- **Baseline reconstruction models** (row/column mean imputation and log-domain nuclear-norm matrix completion)
- **Two-stage independent validation** (disjoint Stage-1 backbone fitting and Stage-2 auditing with accept/fallback decisions)

## Contents

- `nand_recon.py`: Core library (data loader, placement strategies, reconstruction models, error metrics).
- `run_evaluation.py`: Evaluates coverage-aware placement vs. 30 randomized connected sequences at ~50% budgets across all 16 matrices (Table 2, Figure 1–2).
- `validate_two_stage.py`: Runs the two-stage independent validation protocol and reports validation-to-omission error ratios `R_E` and accept/reject decisions (Section 4).
- `generate_validation_plan.py`: Exports concrete, pre-committed Stage-1 and Stage-2 measurement coordinates (with condition labels) for a given `matrix_id`.
- `requirements.txt`: Minimal Python dependencies (`numpy`, `pandas`).

## Setup

```bash
pip install -r requirements.txt
```

The scripts assume the repository layout places `data/` alongside `tools/`:

```text
repo/
├── README.md
├── data/
├── tools/
├── code/
└── trace/
```

If your `data/` directory is elsewhere, pass `--data-dir /path/to/data`.

## Quick Start

Run these commands from `tools/`. See the [project README](../README.md) for equivalent commands from the repository root.

### 1. Evaluate all 16 matrices (~50% budget)
```bash
python3 run_evaluation.py --data-dir ../data --n-random 30 --compare-models --out-csv results_50pct.csv
```

### 2. Run the two-stage independent validation protocol
```bash
python3 validate_two_stage.py --data-dir ../data --val-k 3 --eps-rms 0.25 --eps-max 1.0
```

The example uses three validation points. Use `--val-k 5` for the validation ratios in Figure 8.

### 3. Generate a pre-committed measurement plan for one matrix
```bash
python3 generate_validation_plan.py --data-dir ../data     --matrix-id chipC_PE_DR_retry_trigger_prob_default_read     --val-k 3 --out-csv plan_chipC_retry.csv
```
