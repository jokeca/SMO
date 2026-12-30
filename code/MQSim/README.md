# MQSim with read-retry preparation

This directory contains the C++ simulator used for the paired Full and Reduced runs. Start with the [project instructions](../../README.md) for trace preparation and replay. The [device configuration](../config/device.xml), [workload template](../config/workload.xml) and [probability table](../config/chip_c_retry_system.csv) are separate inputs.

## Build

Run `make -j4` in this directory on Linux with GNU Make and a C++11 compiler. The build produces `./MQSim`. Use `make clean` before changing compilers or compilation flags. The Makefile preserves the optimization levels and object link order of the experimental build.

The supplied workload turns the device data cache off. GCC reports five missing-return warnings in legacy cache-policy helpers in `TSU_Priority_OutOfOrder.cpp`. These helpers are outside the replay path used here. Keep `Device_Level_Data_Caching_Mode` set to `TURNED_OFF` for this study.

## Native interface

MQSim accepts `./MQSim -i device.xml -w workload.xml`. The workload XML must refer to an existing MQSim trace and specify its request count. Use one NVMe scenario per process and a separate working directory for each run. Relative paths are resolved from the working directory. The retry extension is enabled at runtime when `NAND_RETRY_TABLE` is set.

| Environment variable | Meaning |
| --- | --- |
| `NAND_RETRY_TABLE` | CSV starting with `pe,retention_months,full,reduced`. |
| `NAND_RETRY_MODE` | Controller probability column, either `full` or `reduced`. |
| `NAND_RETRY_SEED` | Seed shared by both runs of a pair. |
| `NAND_RETRY_THRESHOLD` | Prepare when the controller probability is at least this threshold. The default is the preparation cost divided by the overlap. |
| `NAND_RETRY_PROFILE` | `event` for per-read sampling (default), or `resident` for conditions assigned by logical address. |
| `NAND_FIRST_WRITES` | Required for `resident`. CSV with `flow,lpa,first_write_request` and one-based request ordinals. |
| `NAND_VALID_PREFILL` | Set to `1` for valid-page preconditioning with page-level mapping. |
| `NAND_RETRY_SERIAL_NS` | Additional cost of an unprepared retry, default 90,000 ns. |
| `NAND_RETRY_PREP_NS` | Cost of preparing, default 5,000 ns. |
| `NAND_RETRY_SAVING_NS` | Gross overlap on a prepared retry, default 41,000 ns. |
| `NAND_RETRY_SUMMARY` | Aggregate counters, default `retry_summary.csv`. Per-condition counts use the same path with `.cells.csv` appended. |
| `NAND_HOST_IO` | Optional CSV of request arrivals, enqueue times and completions in nanoseconds. |

## How the paired simulation works

[Read_Retry_Experiment.cpp](src/ssd/Read_Retry_Experiment.cpp) uses the seed, flow, request ordinal and logical page to draw the same simulated retry event in each branch. Both compare a uniform draw with the measured probability in `full`. The controller separately compares its chosen column with the preparation threshold. For example, with the default timings a prepared retry adds 5 + 90 − 41 = 54 µs. The resulting net saving relative to an unprepared retry is 36 µs. Preparing a successful first read costs 5 µs.

The `resident` profile assigns P/E by logical block-sized region and retention age by logical page. A read following the first write to its logical page receives base timing and increments `fresh_excluded`. The `event` profile samples a table cell on each eligible page read.

[NVM_PHY_ONFI_NVDDR2.cpp](src/ssd/NVM_PHY_ONFI_NVDDR2.cpp) attaches the delay to the read command. [Flash_Chip.cpp](src/nvm_chip/flash_memory/Flash_Chip.cpp) includes it in die execution time. [IO_Flow_Base.cpp](src/host/IO_Flow_Base.cpp) records host completions, including queueing effects.

## Acknowledgments

The simulator builds on [MQSim](https://github.com/CMU-SAFARI/MQSim) by the SAFARI Research Group. See the [MQSim license](LICENSE.MQSim) and the [RapidXML license](src/utils/rapidxml/license.txt).

Arash Tavakkol, Juan Gómez-Luna, Mohammad Sadrosadati, Saugata Ghose and Onur Mutlu. [MQSim: A Framework for Enabling Realistic Studies of Modern Multi-Queue SSD Devices](https://people.inf.ethz.ch/omutlu/pub/MQSim-SSD-simulation-framework_fast18.pdf). FAST 2018.
