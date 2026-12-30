# NAND reliability matrices

The dataset contains 289 measurements in 16 complete matrices. Each CSV row represents one operating condition. The chip and vendor labels are pseudonyms. Chips A and B belong to the same vendor group. Chip C belongs to a second group. Source workbook and worksheet names are omitted.

| File | Chip | Vendor group | Matrices | Rows |
| --- | --- | --- | ---: | ---: |
| [chipA.csv](chips/chipA.csv) | Chip A | Vendor1 | 7 | 112 |
| [chipB.csv](chips/chipB.csv) | Chip B | Vendor1 | 2 | 32 |
| [chipC.csv](chips/chipC.csv) | Chip C | Vendor2 | 7 | 145 |

## Using the data

The [matrix index](metadata/matrices.csv) identifies each measurement grid, metric, read endpoint, slice, and unit. The [conditions file](metadata/conditions.csv) specifies row and column order. Join these tables with a chip CSV using `matrix_id`. The tools read the CSVs directly. No external spreadsheets are required.

The chip CSV fields are `chip`, `vendor`, `matrix_id`, `domain`, `indicator`, `endpoint`, `slice`, `row_condition`, `row_level`, `col_condition`, `col_level`, `value` and `value_unit`.

- FBC values are in bit/KB. Retry, soft-decode and UECC values are probabilities.
- `endpoint=unspecified` indicates that the measurement did not distinguish default and best-retry reads.
- Slices such as `pe300` and `pe5k` identify a P/E level for a temperature grid.
- Preserve the level labels, including `1K`, `3M`, `-25` and `1%`. Use the metadata order when reconstructing a matrix.

The [validation plan template](validation/validation_plans_template.csv) lists the initial measurement budget. Choose the validation budget before measuring additional conditions. The [tools guide](../tools/README.md) describes the workflow.
