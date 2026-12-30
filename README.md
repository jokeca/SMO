# NAND reliability measurement and SSD simulation

This project studies which NAND reliability measurements can be omitted, how to check the resulting predictions, and when prediction errors change SSD behavior. It includes 16 complete matrices from three commercial TLC NAND chips, the reconstruction and validation tools, and a modified MQSim simulator.

The offline experiments compare predictions with measurements withheld from fitting. The SSD experiment uses a 5 × 4 read-retry probability table. It measures how a controller using ten measured conditions and ten reconstructed conditions behaves relative to a controller with all twenty measurements.

## Repository layout

| Directory | Contents |
| --- | --- |
| [data/](data/README.md) | 289 measured entries, condition labels, matrix metadata and a validation plan template |
| [tools/](tools/README.md) | Coverage-aware selection, randomized baselines, reconstruction models and independent validation |
| [code/](code/README.md) | MQSim source, SSD configuration, paired replay runner and 660 reference comparisons |
| [trace/](trace/README.md) | All 11 study workloads in compressed parts, an offline restore script, source formats and a synthetic example |

## Quick start

Run the commands below from the repository root on Linux. A clean installation was tested with Python 3.10, NumPy 2.2.6, pandas 2.3.3, GCC 11.4 and GNU Make 4.3. The C++ code requires C++11. The quick start works without external traces or source spreadsheets.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r tools/requirements.txt
python code/verify.py
make -C code/MQSim -j4
python code/run_pairs.py --demo
```

`verify.py` reconstructs the Chip C controller table from the supplied measurements and checks the archived study results. The demo then runs both controllers on a separate 512-request synthetic trace. Inspect `output/demo/results/paired.csv`. The default example has 384 host reads, 256 eligible NAND page reads, 128 reads of recently written pages, and 14 missed preparations. The demo is excluded from the study results.

## Evaluate the NAND matrices

The tools compare measurement placements at approximately half the original number of conditions. The log-domain additive model estimates row and column effects from a connected set of measurements. Each error is evaluated on the entries left out of fitting.

Run `python tools/examples/reproduce_figures.py` to regenerate the data for Figures 1–4 and the completion solver diagnostics in `output/figures/`. The [tools guide](tools/README.md) describes the measurement sequences and the optional sensitivity check.

```bash
python tools/examples/run_evaluation.py --data-dir data --n-random 30 \
    --compare-models --out-csv output/results_50pct.csv
python tools/examples/validate_two_stage.py --data-dir data --val-k 5 \
    --eps-rms 0.25 --eps-max 1.0
python tools/examples/generate_validation_plan.py --data-dir data \
    --matrix-id chipC_PE_DR_retry_trigger_prob_default_read \
    --val-k 5 --out-csv output/plan_chipC_retry.csv
```

The validation experiment fits a connected backbone of `rows + columns − 1` entries and checks additional points without refitting. For a 5 × 4 matrix and five validation points, the total measurement budget is 8 + 5 = 13. The separate MQSim experiment uses all ten selected points for fitting. Budget figures count measured conditions. Laboratory time also depends on how those conditions are produced.

## Replay the study workloads

The study covers three SYSTOR VDI LUNs, four MSR Cambridge volumes and four Alibaba Cloud disks. Their 5,841,838 requests are replayed over the complete selected windows. The [workload parts](trace/workloads/) include all 11 native traces and three inverse address maps. After the quick start, restore the two arrival schedules and run one Full/Reduced pair. No additional trace download is needed.

```bash
python trace/restore.py
python code/run_pairs.py --traces ali569
python code/verify.py --results output/study/results/paired.csv
```

The [restore script](trace/restore.py) uses Python's standard library and checks every reconstructed file against the study manifest. Allow at least 350 MiB of free space for the restored inputs. The [trace guide](trace/README.md) documents the windows, sources and conversion rules.

For a complete set of prepared inputs in `trace/inputs/`, run the full evaluation with the commands below. The defaults use one simulator process at a time. See the [replay guide](code/README.md) for external input directories, individual factors and resource limits.

```bash
python code/run_pairs.py --all
python code/verify.py --results output/study/results/paired.csv --complete
```

## Interpreting the results

Each pair shares the same trace, device, initial state and simulated retry events. Only the table used for the preparation decision changes. The [reference CSV](code/reference/paired.csv) contains 660 pairs from 11 workloads, five preparation thresholds, two arrival rates, two state models and three seeds. Percentage changes use Full as the denominator.

| Metric | Minimum change | Maximum change |
| --- | ---: | ---: |
| Mean host read latency | −1.77% | +0.99% |
| P99 host read latency | −4.75% | +2.60% |
| P99.9 host read latency | −5.92% | +4.38% |
| Completed IOPS | −0.48% | +0.78% |

These ranges describe the selected workloads and simulated recovery costs. The trace files carry host I/O requests. The simulator assigns wear and retention conditions and samples retry events using the measured probabilities. The study does not provide per-request hardware observations of retries.

## Acknowledgments

The simulator builds on [CMU-SAFARI MQSim](https://github.com/CMU-SAFARI/MQSim), described by Tavakkol et al. at [FAST 2018](https://www.usenix.org/conference/fast18/presentation/tavakkol). The distribution includes the upstream [MQSim license](code/MQSim/LICENSE.MQSim) and [RapidXML license](code/MQSim/src/utils/rapidxml/license.txt). Dataset sources and attribution are listed in the [trace guide](trace/README.md).
