"""Spreadsheet formula-injection sanitization helpers shared across Excel and CSV exporters."""
from __future__ import annotations

import math
import re
from typing import Any

import numpy as np
import pandas as pd

FORMULA_PREFIXES: tuple[str, ...] = ("=", "+", "-", "@", "\t", "\r")
_PLAIN_NEGATIVE_NUM_RE = re.compile(r"-\d+(?:\.\d+)?")


def sanitize_spreadsheet_cell(value: Any, *, preserve_numbers: bool = True) -> Any:
    """Neutralize spreadsheet formula-injection payloads before writing to .xlsx or .csv."""
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        fval = float(value)
        return None if (math.isnan(fval) or math.isinf(fval)) else fval

    raw = str(value)
    if not raw:
        return raw

    if raw[0] in ("\t", "\r", "\n"):
        return "'" + raw

    stripped = raw.lstrip(" \t\r\n")
    if not stripped:
        return raw

    if stripped[0] in ("=", "+", "-", "@"):
        if preserve_numbers and raw == stripped and _PLAIN_NEGATIVE_NUM_RE.fullmatch(stripped):
            return raw
        return "'" + raw

    return raw


def sanitize_spreadsheet_text(value: Any) -> str:
    """Convert any value to a sanitized text cell that cannot trigger Excel formulas."""
    if value is None:
        return ""
    sanitized = sanitize_spreadsheet_cell(str(value), preserve_numbers=False)
    return "" if sanitized is None else str(sanitized)


def sanitize_dataframe_for_export(
    df: pd.DataFrame,
    *,
    text_columns: set[str] | None = None,
) -> pd.DataFrame:
    """Return a copy of df with all string/object columns protected against formula injection."""
    out = df.copy()
    strict_text_cols = set(text_columns or ())

    # Sanitize column headers themselves in case a dynamic header came from user input.
    out.columns = [
        sanitize_spreadsheet_text(col) if isinstance(col, str) else col
        for col in out.columns
    ]

    for col in out.columns:
        is_text_col = str(col) in strict_text_cols
        series = out[col]
        if is_text_col or series.dtype == object or pd.api.types.is_string_dtype(series):
            out[col] = series.map(
                lambda cell: sanitize_spreadsheet_cell(cell, preserve_numbers=not is_text_col)
            )
    return out
