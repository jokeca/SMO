# Workloads for the MQSim evaluation

The study replayed 5,841,838 requests across 11 selected windows, including 3,732,165 reads and 2,109,673 writes. Each replay covers the entire selected window in arrival order. The 22 replay files for the two rates total 343,937,610 bytes (328 MiB). The [workloads directory](workloads/) contains the compressed native inputs and inverse maps.

[manifest.json](manifest.json) records the reference SHA-256 digests, byte counts, original time units, read/write counts, and replay filenames. [demo/](demo/) contains a separate synthetic 512-request example for the [quick start](../README.md). It contributes no requests to the study.

## Restore the included workloads

Run this command from the repository root. The script uses only the Python standard library, including `lzma`. It requires no network access or external dataset archive.

```bash
python3 trace/restore.py
```

The script reads each workload's numbered XZ parts in order, restores the native timestamps, generates the 40,000 requests/s schedule, and decompresses the three inverse maps. It verifies all 22 traces and three maps against the reference manifest before installing them in `trace/inputs/`. It keeps matching replay files and stops on conflicting ones. Use `--output /path/to/inputs` for another destination.

To check installed files again or run one pair with the [built simulator](../code/README.md), use the following commands.

```bash
python3 trace/prepare.py --verify
python3 code/run_pairs.py --traces ali569
python3 code/verify.py --results output/study/results/paired.csv
```

## Selected windows

Paths are relative to the archive passed to `--source-root`. Several filenames ending in `.csv` refer to five-column, whitespace-separated derivatives. The hours column shows elapsed time between the first and last arrivals.

| Trace ID | Five-column input | Requests | Reads | Read share | Hours |
|---|---|---:|---:|---:|---:|
| `lun1` | `sortedTrace/1617_1.csv` | 441,199 | 180,571 | 40.93% | 1.000 |
| `lun2` | `sortedTrace/1617_2.csv` | 672,580 | 332,336 | 49.41% | 1.000 |
| `lun4` | `sortedTrace/1617_4.csv` | 966,916 | 652,785 | 67.51% | 0.998 |
| `msrc_hm1` | `verified_sources/hm_1.trace` | 609,311 | 580,896 | 95.34% | 165.440 |
| `msrc_mds1` | `sortedTrace/mds_1.csv` | 1,637,711 | 1,521,035 | 92.88% | 166.711 |
| `msrc_rsrch2` | `sortedTrace/rsrch_2.csv` | 207,587 | 136,364 | 65.69% | 162.746 |
| `msrc_web1` | `sortedTrace/web_1.csv` | 160,891 | 87,058 | 54.11% | 167.925 |
| `ali13` | `24hour_200G/Ali_24h_13` | 468,242 | 4,718 | 1.01% | 24.000 |
| `ali44` | `trace/44_0_24.csv` | 152,454 | 79,273 | 52.00% | 23.995 |
| `ali221` | `24hour_200G/Ali_24h_221` | 437,093 | 140,152 | 32.06% | 24.000 |
| `ali569` | `trace/569_0_24.csv` | 87,854 | 16,977 | 19.32% | 23.999 |

## Optional conversion from external source data

Run the following examples from the repository root with Python 3.9 or later. [prepare.py](prepare.py) uses only the standard library. Supply files locally under the terms of the respective datasets. The script makes no network requests.

To build a subset, place each input at the relative path above and select the corresponding IDs. Omit `--traces` to prepare all 11 volumes from a complete archive.

```bash
python3 trace/prepare.py --source-root /path/to/archive --traces msrc_rsrch2 ali569 lun1
python3 trace/prepare.py --verify
```

By default the script creates `trace/inputs/` with `<id>_native.trace`, `<id>_40k.trace`, inverse LUN maps, and a manifest listing the prepared volumes. Successive calls can add more volumes to the same directory. The script validates the source digests of five-column inputs and the digests of all generated replay files and maps before installing a batch.

Use `--output` on either command to select another replay directory. For an existing prepared directory containing its manifest, run the verification command alone.

```bash
python3 trace/prepare.py --verify --output /path/to/inputs
```

## Source formats and limits

### MSR Cambridge

The [MSR Cambridge study](https://www.usenix.org/legacy/event/fast08/tech/full_papers/narayanan/narayanan_html/index.html) describes the server traces. The four selected volumes were checked against all corresponding records in the [MSR ZIP mirror](https://s3.amazonaws.com/cache-datasets/cache_dataset_txt/2008_msr/msr.zip).

The script can read the original seven-column CSVs directly. Place `msr.zip` in the source directory or extract the selected members to `msr/hm_1.csv`, `msr/mds_1.csv`, `msr/rsrch_2.csv`, and `msr/web_1.csv` under that directory. An existing five-column file at a path from the table takes precedence. Use the original `hm_1` member if the only local copy has six fields, rounded timestamps, or a renumbered device.

```bash
python3 trace/prepare.py --source-root /path/to/msr-archive --traces msrc_rsrch2
```

The converter preserves the original device ID and integer FILETIME values. It multiplies timestamp differences by 100 to obtain nanoseconds and divides byte offsets and lengths by 512.

### Alibaba Cloud

The original Alibaba Block Traces dataset is provided by Alibaba Group under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The replay files select one day per disk, convert units and device IDs, and provide both arrival rates.

The [publisher's block trace documentation](https://github.com/alibaba/block-traces) describes the fields. Each selected disk covers its first 24 hours, starting at its first recorded request. The local one-day inputs were checked against prefixes of the [public CSV mirror](https://s3.amazonaws.com/cache-datasets/cache_dataset_txt/2020_alibabaBlock/alibabaBlock2020.csv.zst) for disks 13, 44, 221, and 569 (145, 141, 21,758, and 941 records respectively). The reference digests cover the complete study inputs. Public copies may differ beyond the verified prefixes.

The optional CSV importer accepts time-ordered, headerless records with fields `disk,operation,offset_bytes,length_bytes,time_us`. It filters by disk, converts microseconds to nanoseconds and bytes to sectors, and assigns device ID 0 within each single-disk trace. It accepts a plain file or a stream decompressed by an external tool.

```bash
python3 trace/prepare.py --alibaba-csv /path/to/alibabaBlock2020.csv --traces ali569
zstd -dc /path/to/alibabaBlock2020.csv.zst | python3 trace/prepare.py --alibaba-csv -
```

### SYSTOR enterprise VDI

The three logical units share one site and one capture hour, **16 February 2016, 17:00–18:00 JST**. Their window labels are `2016021617-LUN1`, `2016021617-LUN2`, and `2016021617-LUN4`. The [distribution README](https://s3.amazonaws.com/cache-datasets/cache_dataset_txt/2017_systor/README.txt) documents additional February captures and the time zone. The [SYSTOR paper](https://doi.org/10.1145/3078468.3078479) analyzes a different interval.

The included parts preserve the exact study order. Rebuilding from external sources requires the three five-column derivatives in the table. The public merged per-LUN files checked for this study start on February 22 JST. A second local copy of the selected hour preserved arrival intervals and the multiset of operations but assigned some operations to different timestamps. The original six-field records for the extra hour were unavailable for an independent check. The source hashes distinguish the particular ordering used in the experiments.

## Replay semantics

Each line in a replay file contains five space-separated integers.

```text
arrival_ns device_id start_lba sector_count operation
```

Sectors are 512 bytes. Operation 0 is a write and 1 is a read. The first arrival is at zero. The native replay preserves each relative arrival time `t` in nanoseconds. For a window of `N` requests and duration `D` nanoseconds, the pressure replay uses `floor(t × (N − 1) × 25000 / D)`. This gives an offered rate of 40,000 requests/s. Completed throughput depends on the simulated device. Tied requests keep their order.

MSR and Alibaba keep their original LBAs. To fit the VDI volumes on the simulated drive, the converter ranks touched 9 MiB regions (18,432 sectors each) in ascending order and preserves offsets within them. This preserves overlaps and contiguous requests while changing the gaps between distant regions. Each `lunX_original_blocks.txt` lists the original region numbers indexed by zero-based replay region. To recover an original LBA, multiply its listed region number by 18,432 and add the replay LBA modulo 18,432.

## Attribution

The conversion script translated the selected study windows into five-column MQSim input files. Timestamps are relative nanoseconds, addresses and lengths use 512-byte sectors, and the operation field uses 0 for writes and 1 for reads. Please credit the original providers when using these workloads.

- **SYSTOR VDI** — Fujitsu Laboratories, Chunghan Lee et al., [Understanding Storage Traffic Characteristics on Enterprise Virtual Desktop Infrastructure](https://doi.org/10.1145/3078468.3078479), SYSTOR 2017. The data come from the [additional February captures](https://s3.amazonaws.com/cache-datasets/cache_dataset_txt/2017_systor/README.txt). The conversion compacts touched 9 MiB address regions and includes inverse maps. The supplied five-column derivatives determine the timestamp and operation ordering for this hour.
- **MSR Cambridge** — Microsoft Research Cambridge, Dushyanth Narayanan, Austin Donnelly and Antony Rowstron, [Write Off-Loading: Practical Power Management for Enterprise Storage](https://www.usenix.org/legacy/event/fast08/tech/full_papers/narayanan/narayanan_html/index.html), FAST 2008. The conversion preserves original addresses and converts 100 ns FILETIME intervals to nanoseconds.
- **Alibaba Block Traces** — [Alibaba Group, January 2020](https://github.com/alibaba/block-traces), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The conversion selected one day from each of four disks, set each single-disk device ID to 0, converted units and generated both arrival schedules.

The CC BY 4.0 statement applies to the Alibaba data. No additional license is granted here for the MSR Cambridge or SYSTOR data. Please consult the original providers' terms for further use and redistribution.
