# Paired MQSim experiments

Run these commands from the [repository root](../README.md) after installing the Python dependencies. The [simulator README](MQSim/README.md) describes the C++ hooks, build settings and environment variables. The Python runner sets these variables separately for each branch.

## Build and run

```bash
make -C code/MQSim -j4
python3 code/run_pairs.py --demo
```

The demo needs only [the bundled synthetic trace](../trace/demo/demo_native.trace). It exercises reads of existing data and reads after writes. Its results go to `output/demo/`.

For a real workload, [prepare the study inputs](../trace/README.md) or supply a directory containing the prepared `.trace` files. The example below runs one pair and compares it to the matching row in the reference CSV.

```bash
python3 code/run_pairs.py --inputs /path/to/inputs --traces ali569
python3 code/verify.py --results output/study/results/paired.csv
```

The runner verifies each selected input against the SHA-256 in [the study manifest](../trace/manifest.json). The default input directory is `trace/inputs/`. The default comparison for a named workload uses the native rate, the resident profile, threshold 0.30 and seed 17.

| Factor | Command-line values | Interpretation |
| --- | --- | --- |
| `--traces` | [11 IDs](../trace/README.md#selected-windows) | One complete capture window per ID |
| `--rates` | `native 40k` | Original arrival intervals or intervals scaled to 40,000 offered IOPS |
| `--profiles` | `resident per_read` | Address-based assignment or a new draw for every eligible page read |
| `--thresholds` | `cost 020 030 040 060` | 5/41, 0.20, 0.30, 0.40, 0.60 |
| `--seeds` | `17 43 101` | Seed shared by both branches for conditions and events |

For example, compare both state models and rates at two thresholds on one volume. A separate output directory keeps this subset distinct.

```bash
python3 code/run_pairs.py --traces msrc_rsrch2 --rates native 40k \
    --profiles resident per_read --thresholds cost 030 --seeds 17 43 101 \
    --output output/subset
python3 code/verify.py --results output/subset/results/paired.csv
```

Use `--all` to enable every level of every factor. Explicit factor arguments narrow that selection. The full grid contains 660 pairs and invokes MQSim 1,320 times.

```bash
python3 code/run_pairs.py --inputs /path/to/inputs --all --workers 1
python3 code/verify.py --results output/study/results/paired.csv --complete
```

Each worker runs the two branches in sequence. One workload is loaded at a time. Use `--scratch` for temporary host completion logs and `--output` for persistent results. Rerunning the same command reuses completed branches when their input signatures match. If the executable, runner, configuration or inputs change, use a new output directory. Rebuild the CSV summaries from complete pairs with `python3 code/run_pairs.py --collect-only --output output/study`.

On Linux with a user systemd manager and memory control enabled, the following example caps the simulation and its children at 50 GB in total. Replace the input directory with the location of the prepared files.

```bash
systemd-run --user --wait --pipe --collect --working-directory="$PWD" \
    -p MemoryMax=50000000000 -p MemorySwapMax=0 \
    --setenv=OPENBLAS_NUM_THREADS=1 --setenv=OMP_NUM_THREADS=1 \
    "$(command -v python3)" code/run_pairs.py --inputs /path/to/inputs --all --workers 1
```

## Experimental setup

The [device XML](config/device.xml) specifies an NVMe TLC SSD with 4 channels, 2 chips per channel, 2 dies per chip, 2 planes per die, 1,888 blocks per plane and 576 pages per block. Pages are 16 KiB. Raw capacity is 531 GiB with 7% overprovisioning. The configuration uses a queue depth of 64, a fetch size of 16, ideal page mapping and device seed 321. Read, program and erase times are 90 µs, 700 µs and 5 ms.

The [workload XML](config/workload.xml) uses one flow, disables the data cache, and replays the selected window once. The runner sets the request count and binds `input.trace` inside each temporary working directory. The simulator fills valid pages directly to 70% initial logical occupancy. The setup does not simulate a prior write history.

The [retry table](config/chip_c_retry_system.csv) contains 20 measured probabilities from Chip C. In the `reduced` column, `fit=1` retains the original measurement and `fit=0` uses the prediction. The `model_prediction` column records the fit at every condition for inspection. Run `python3 code/verify.py` to check this table against the CSV data and the [reconstruction code](../tools/nand_recon.py).

For each eligible NAND page read, both branches sample the same uniform value `u` using the seed, request ordinal, logical page address and flow. A retry occurs when `u < p`, where `p` always comes from the measured table. The controller prepares when `q >= threshold`. Full uses `q = p` and Reduced uses the `reduced` column. The delay is added to NAND service time.

| Controller action | Initial read succeeds | Simulated retry occurs |
| --- | ---: | ---: |
| Skip preparation | +0 µs | +90 µs |
| Prepare | +5 µs | +54 µs |

The model charges 5 µs to prepare and overlaps 41 µs on a retry, giving a net saving of 36 µs and a break-even threshold of 5/41. These are timing assumptions informed by [Park et al., ASPLOS 2021, sections 6–7](https://people.inf.ethz.ch/~omutlu/pub/Reducing-SSD-Read-Latency-by-Optimizing-Read-Retry_asplos21.pdf). The simulation represents one retry through an equivalent delay. It does not implement a vendor firmware pipeline.

In `resident`, the P/E level is fixed per 576-page logical region and retention age per logical page. The first write to any part of a page causes subsequent reads of that page to use base timing. Such reads count toward host latency and are excluded from retry decisions. In `per_read`, each page read draws one of the 20 conditions uniformly. Both profiles are modeling assumptions.

## Outputs and checks

| Path relative to the output directory | Contents |
| --- | --- |
| `results/paired.csv` | One comparison per completed pair, including host latency, throughput and decision differences |
| `results/runs.csv` | Per-branch metrics and retry counters |
| `runs/<profile>/<label>/` | Workload and report XML, simulator log, input fingerprints, per-condition counts and compressed read latencies in ns |
| `first_writes/` | First host write ordinal per logical page for address-based replay |

The runner checks request order and completion accounting, per-condition action counts, shared retry events and the additional page service time implied by the decisions. Identical decisions must yield identical host timing logs.

The [reference CSV](reference/paired.csv) contains the full-window columns common to both original experiment batches. Its key is `trace, rate, profile, threshold_name, seed`. The comparison script checks the supplied subset by key. With `--complete` it also requires every reference key. Counts are checked exactly and floating-point metrics use relative tolerance `1e-9` and absolute tolerance `1e-8`.

- Host read latency spans arrival to completion and includes queueing. IOPS and MiB/s cover all host operations over the full replay interval.
- `*_delta_pct` equals `100 × (Reduced / Full − 1)`. The `small_change` flag requires both mean and P99 latency changes to be strictly below 5% in absolute value.
- `false_positive` counts additional preparations and `false_negative` counts missed preparations relative to Full. `mismatch_pct` divides their sum by `nand_reads`, the eligible NAND page reads. `fresh_excluded` is reported separately.
- The optional `trim_*` fields in new runs exclude the first 5,000 host requests. They are blank when the remaining segment is empty.
