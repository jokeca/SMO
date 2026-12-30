"""nandtools: Measurement-efficient NAND flash reliability characterization library."""

from .data_loader import MatrixRecord, default_budget_50pct, load_all_matrices, load_matrix_csv
from .metrics import omission_errors
from .models import fit_log_additive, fit_nuclear_norm_mc, fit_row_col_mean
from .patterns import coverage_aware_sequence, random_connected_sequence, random_paths

__all__ = [
    "MatrixRecord",
    "default_budget_50pct",
    "load_all_matrices",
    "load_matrix_csv",
    "coverage_aware_sequence",
    "random_connected_sequence",
    "random_paths",
    "fit_log_additive",
    "fit_row_col_mean",
    "fit_nuclear_norm_mc",
    "omission_errors",
]
