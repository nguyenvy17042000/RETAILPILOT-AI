"""Automated data ingestion, PII filtering, 3-tier cleaning, and exception tracking."""
from __future__ import annotations

import datetime
import hashlib
import io
import os
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Literal, Sequence, Tuple, Union

import numpy as np
import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
import pandas as pd

from src.config import (
    CANONICAL_COLUMN_ALIASES,
    CUSTOMER_INPUT_COLUMNS,
    ERROR_TOKENS,
    EXCLUDED_NAME_PATTERNS,
    HIGH_MARGIN_THRESHOLD,
    MULTIPLICATION_ABS_TOL,
    MULTIPLICATION_REL_TOL,
    to_long_path,
)
from src.spreadsheet_security import sanitize_dataframe_for_export

FileInput = Union[str, Path, Tuple[str, bytes]]

RETURNS_DF_COLUMNS: list[str] = [
    "source_file",
    "source_row",
    "date",
    "year_month",
    "invoice_id",
    "transaction_id",
    "branch",
    "sku",
    "sku_norm",
    "product_name",
    "unit",
    "returned_qty",
    "unit_price",
    "return_amount",
    "unit_cost",
    "status",
    "tx_type",
]

CANCELLED_DF_COLUMNS: list[str] = [
    "source_file",
    "source_row",
    "date",
    "year_month",
    "invoice_id",
    "transaction_id",
    "branch",
    "sku",
    "sku_norm",
    "product_name",
    "unit",
    "quantity",
    "unit_price",
    "revenue",
    "status",
    "tx_type",
]

_CANCELLED_STATUS_TOKENS: set[str] = {
    "đã hủy",
    "đã huỷ",
    "hủy",
    "huỷ",
    "da huy",
    "huy",
    "cancelled",
    "canceled",
    "void",
    "voided",
    "hủy đơn",
    "huỷ đơn",
    "huy don",
}

_RETURN_STATUS_TOKENS: set[str] = {
    "trả hàng",
    "tra hang",
    "hoàn trả",
    "hoan tra",
    "phiếu trả hàng",
    "phieu tra hang",
    "khách trả hàng",
    "khach tra hang",
    "đã trả hàng",
    "da tra hang",
    "return",
    "returned",
    "refund",
    "refunded",
}


def _norm_status_token(val: Any) -> str:
    s = _clean_str(val)
    if not s:
        return ""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", s).casefold()).strip()


def is_cancelled_row(status_val: Any, tx_type_val: Any = None) -> bool:
    """Return True when row status/type marks the invoice/line as cancelled/voided."""
    for raw in (status_val, tx_type_val):
        tok = _norm_status_token(raw)
        if tok in _CANCELLED_STATUS_TOKENS:
            return True
    return False


def is_return_row(
    status_val: Any,
    tx_type_val: Any = None,
    quantity: Any = None,
    revenue: Any = None,
) -> bool:
    """Return True when row represents a customer return (explicit status or negative qty/rev)."""
    if is_cancelled_row(status_val, tx_type_val):
        return False
    for raw in (status_val, tx_type_val):
        tok = _norm_status_token(raw)
        if tok in _RETURN_STATUS_TOKENS:
            return True
    qty_neg = quantity is not None and not pd.isna(quantity) and float(quantity) < 0
    rev_neg = revenue is not None and not pd.isna(revenue) and float(revenue) < 0
    return bool(qty_neg or rev_neg)


@dataclass
class CleanDataset:
    """Canonical cleaned dataset + traceable exceptions, returns/cancelled logs, and metadata."""
    clean_df: pd.DataFrame
    exceptions_df: pd.DataFrame
    raw_candidate_count: int
    source_files: list[str]
    dropped_columns: list[str] = field(default_factory=list)
    data_sha256: str = ""
    has_unit_cost: bool = True
    number_locale: str = "auto"
    keep_suspected_duplicates: bool = False
    suspected_duplicate_count: int = 0
    ambiguous_number_count: int = 0
    branches: tuple[str, ...] = ()
    sales_coverage_start: str | None = None
    sales_coverage_end: str | None = None
    returns_df: pd.DataFrame = field(default_factory=lambda: pd.DataFrame(columns=RETURNS_DF_COLUMNS))
    cancelled_df: pd.DataFrame = field(default_factory=lambda: pd.DataFrame(columns=CANCELLED_DF_COLUMNS))
    sales_accounting: dict = field(default_factory=dict)
    coverage_metadata: dict[str, Any] = field(default_factory=dict)


def _clean_str(val) -> str | None:
    if val is None:
        return None
    if isinstance(val, float) and np.isnan(val):
        return None
    if pd.isna(val):
        return None
    s = str(val)
    if s.strip().upper() in ERROR_TOKENS:
        return None
    s = s.replace("_x000D_", " ").replace("\r", " ").replace("\n", " ").replace("\xad", "")
    s = re.sub(r"\s+", " ", s).strip()
    return s if s else None


_CURRENCY_HINT_RE = re.compile(r"(vnđ|vnd|₫|đ)", flags=re.IGNORECASE)
_CURRENCY_STRIP_RE = re.compile(r"(vnđ|vnd|usd|₫|đ|\$|%)", flags=re.IGNORECASE)


def parse_number(val, locale: str = "auto") -> tuple[float, bool]:
    """
    Locale-aware numeric/currency parser returning (value, is_ambiguous).
    Handles Vietnamese ('1.000.000', '1,5', '1.250.000,50 đ') and US ('1,000,000', '1,250.50')
    formats cleanly, and flags ambiguous single-separator 3-digit strings (e.g. '150.000' or
    '150,000' without explicit locale/currency suffix) instead of silently guessing.
    """
    if val is None or isinstance(val, bool):
        return np.nan, False
    if isinstance(val, (int, float, np.number)):
        f = float(val)
        return (np.nan, False) if np.isnan(f) else (f, False)

    s = _clean_str(val)
    if s is None:
        return np.nan, False

    loc = (locale or "auto").strip().lower()
    if loc not in ("auto", "vn", "us"):
        loc = "auto"

    has_vnd_hint = bool(_CURRENCY_HINT_RE.search(s))
    s_work = _CURRENCY_STRIP_RE.sub("", s).replace("\u00a0", " ").strip()
    if not s_work:
        return np.nan, False

    neg = False
    if s_work.startswith("(") and s_work.endswith(")"):
        neg = True
        s_work = s_work[1:-1].strip()
    if s_work.startswith("-"):
        neg = not neg
        s_work = s_work[1:].strip()
    elif s_work.startswith("+"):
        s_work = s_work[1:].strip()

    # Allow internal space grouping like "1 500 000"
    s_work = re.sub(r"\s+", "", s_work)
    if not s_work or not re.fullmatch(r"[0-9.,]+", s_work):
        # Fallback for scientific notation like "1.5e+05"
        try:
            f = float(s_work)
            return (-f if neg else f), False
        except ValueError:
            return np.nan, False

    n_dot = s_work.count(".")
    n_comma = s_work.count(",")
    ambiguous = False

    if n_dot == 0 and n_comma == 0:
        norm = s_work
    elif n_dot > 0 and n_comma > 0:
        # Both separators present -> last separator is unambiguously decimal
        if s_work.rfind(",") > s_work.rfind("."):
            int_part, frac_part = s_work.rsplit(",", 1)
            if not re.fullmatch(r"\d{1,3}(\.\d{3})+", int_part):
                return np.nan, False
            norm = int_part.replace(".", "") + "." + frac_part
        else:
            int_part, frac_part = s_work.rsplit(".", 1)
            if not re.fullmatch(r"\d{1,3}(,\d{3})+", int_part):
                return np.nan, False
            norm = int_part.replace(",", "") + "." + frac_part
    elif n_dot > 1 and n_comma == 0:
        if not re.fullmatch(r"\d{1,3}(\.\d{3})+", s_work):
            return np.nan, False
        norm = s_work.replace(".", "")
    elif n_comma > 1 and n_dot == 0:
        if not re.fullmatch(r"\d{1,3}(,\d{3})+", s_work):
            return np.nan, False
        norm = s_work.replace(",", "")
    elif n_comma == 1 and n_dot == 0:
        left, right = s_work.split(",", 1)
        if not left or not right:
            return np.nan, False
        if len(right) != 3 or left == "0" or len(left) > 3:
            # Unambiguous decimal comma (e.g. '1,5', '0,500', '1234,500')
            norm = f"{left}.{right}"
        else:
            # Pattern like '150,000' or '1,250'
            if loc == "vn" and not has_vnd_hint:
                norm = f"{left}.{right}"
            elif loc == "us" or has_vnd_hint:
                norm = f"{left}{right}"
            else:
                norm = f"{left}{right}"
                ambiguous = True
    else:
        # n_dot == 1 and n_comma == 0
        left, right = s_work.split(".", 1)
        if not left or not right:
            return np.nan, False
        if len(right) != 3 or left == "0" or len(left) > 3:
            # Unambiguous decimal dot (e.g. '1.5', '0.500', '1234.500')
            norm = s_work
        else:
            # Pattern like '150.000' or '1.250'
            if loc == "vn" or has_vnd_hint:
                norm = f"{left}{right}"
            elif loc == "us":
                norm = s_work
            else:
                norm = s_work
                ambiguous = True

    try:
        val_f = float(norm)
        return (-val_f if neg else val_f), ambiguous
    except ValueError:
        return np.nan, False


def _to_float(val, locale: str = "auto") -> float:
    return parse_number(val, locale=locale)[0]


def _parse_date(val) -> str | None:
    if val is None or (isinstance(val, float) and np.isnan(val)):
        return None
    if isinstance(val, pd.Timestamp):
        return None if pd.isna(val) else val.date().isoformat()
    if isinstance(val, datetime.datetime):
        return val.date().isoformat()
    if isinstance(val, datetime.date):
        return val.isoformat()
    if isinstance(val, (int, float, np.number)) and not np.isnan(val):
        fval = float(val)
        if 30000 <= fval <= 60000:
            d = datetime.date(1899, 12, 30) + datetime.timedelta(days=int(fval))
            return d.isoformat()
        return None
    s = _clean_str(val)
    if not s:
        return None
    # Date-only analytics retain the local calendar day from timestamps.
    s_short = re.split(r"[T ]", s, maxsplit=1)[0]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.datetime.strptime(s_short, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _norm_invoice_id(val) -> str | None:
    if val is None:
        return None
    if isinstance(val, (int, np.integer)):
        return str(int(val))
    if isinstance(val, (float, np.floating)):
        if np.isnan(val):
            return None
        if abs(float(val) - round(float(val))) < 1e-9:
            return str(int(round(float(val))))
        return str(val)
    return _clean_str(val)


def _natural_file_key(name: str) -> tuple[int, str]:
    m = re.search(r"\((\d+)\)", name)
    return (int(m.group(1)) if m else 9999, name.lower())


def _match_canonical_column(header_text: str) -> str | None:
    norm = re.sub(r"\s+", " ", header_text.strip().lower())
    if not norm or norm in ("tt", "stt", "tỷ lệ lãi/lỗ", "ty le lai/lo"):
        return None
    for canonical, aliases in CANONICAL_COLUMN_ALIASES.items():
        if norm in aliases:
            return canonical
    # Safe substring fallback for common Vietnamese invoice headers
    if "hóa đơn" in norm or "hoa don" in norm:
        return "invoice_id"
    if "ngày" in norm or "ngay" in norm:
        return "date"
    if "mã hàng" in norm or "mã sản phẩm" in norm or "mã sku" in norm or norm == "sku":
        return "sku"
    if "mặt hàng" in norm or "tên sản phẩm" in norm or "tên hàng" in norm:
        return "product_name"
    if "đvt" in norm or "đơn vị tính" in norm:
        return "unit"
    if "số lượng" in norm:
        return "quantity"
    if "đơn giá" in norm or "giá bán" in norm:
        return "unit_price"
    if "thành tiền" in norm:
        return "revenue"
    if "giá vốn" in norm or "giá nhập" in norm:
        return "unit_cost"
    if "lãi lỗ" in norm and "tỷ lệ" not in norm:
        return "source_profit"
    if "mã giao dịch" in norm or "ma giao dich" in norm or "id giao dịch" in norm:
        return "transaction_id"
    if "chiết khấu" in norm or "chiet khau" in norm or "giảm giá" in norm or "giam gia" in norm:
        if "%" in norm or "tỷ lệ" in norm or "ty le" in norm:
            return "discount_pct"
        return "discount"
    # Strictly exclude PII tax codes like "mã số thuế" / "mst"
    if ("thuế" in norm or "thue" in norm or "vat" in norm) and ("mã số" not in norm and "ma so" not in norm and "mst" not in norm):
        return "tax"
    return None


def _extract_candidates_from_rows(
    rows_iter: Iterable[tuple[int, Sequence]],
    source_name: str,
    number_locale: str = "auto",
) -> tuple[list[dict], list[str], bool]:
    """Scan tabular rows, locate header dynamically, enforce column whitelist, and extract candidate rows."""
    header_idx = None
    col_map: dict[str, int] = {}
    dropped_cols: list[str] = []
    candidates: list[dict] = []

    for r_idx, row in rows_iter:
        if header_idx is None:
            raw_headers = [_clean_str(c) or "" for c in row]
            mapped: dict[str, int] = {}
            unmapped: list[str] = []
            for c_i, h in enumerate(raw_headers):
                if not h:
                    continue
                canon = _match_canonical_column(h)
                if canon and canon not in mapped:
                    mapped[canon] = c_i
                elif h.strip().lower() not in ("tt", "stt", "tỷ lệ lãi/lỗ", "ty le lai/lo"):
                    unmapped.append(h)
            # Valid header row must contain at least quantity + (product_name or sku)
            if "quantity" in mapped and ("product_name" in mapped or "sku" in mapped):
                header_idx = r_idx
                col_map = mapped
                dropped_cols = unmapped
            continue

        def get(key: str):
            idx = col_map.get(key)
            return row[idx] if (idx is not None and idx < len(row)) else None

        pname = _clean_str(get("product_name"))
        sku_raw = _clean_str(get("sku"))
        qty, qty_amb = parse_number(get("quantity"), locale=number_locale)

        # Candidate rule (Round 1 Sheet 08): must have product name (or SKU) and numeric quantity
        if (not pname and not sku_raw) or np.isnan(qty):
            continue
        if pname and any(pat in pname.lower() for pat in EXCLUDED_NAME_PATTERNS):
            continue

        dt = _parse_date(get("date"))
        inv = _norm_invoice_id(get("invoice_id"))
        tx_id = _norm_invoice_id(get("transaction_id"))
        unit = _clean_str(get("unit"))
        price, price_amb = parse_number(get("unit_price"), locale=number_locale)
        rev, rev_amb = parse_number(get("revenue"), locale=number_locale)
        cost, cost_amb = parse_number(get("unit_cost"), locale=number_locale)
        src_prof, _ = parse_number(get("source_profit"), locale=number_locale)
        discount_amt, disc_amb = parse_number(get("discount"), locale=number_locale)
        discount_pct, dpct_amb = parse_number(get("discount_pct"), locale=number_locale)
        tax_amt, tax_amb = parse_number(get("tax"), locale=number_locale)
        has_ambiguous_num = any((qty_amb, price_amb, rev_amb, cost_amb, disc_amb, dpct_amb, tax_amb))

        # Derive missing price or revenue if only one of the two columns was supplied in a custom file
        if "revenue" not in col_map and not np.isnan(price) and not np.isnan(qty):
            gross_est = price * qty
            d_eff = 0.0
            if not np.isnan(discount_amt):
                d_eff = abs(discount_amt)
            elif not np.isnan(discount_pct):
                d_eff = gross_est * (discount_pct / 100.0 if abs(discount_pct) > 1.0 else abs(discount_pct))
            t_eff = tax_amt if not np.isnan(tax_amt) else 0.0
            rev = gross_est - d_eff + t_eff
        elif "unit_price" not in col_map and not np.isnan(rev) and not np.isnan(qty) and qty != 0:
            price = abs(rev) / abs(qty)

        src_file_val = _clean_str(get("source_file")) or source_name
        src_row_raw = _to_float(get("source_row"), locale=number_locale)
        src_row_val = int(round(src_row_raw)) if not np.isnan(src_row_raw) else r_idx

        candidates.append({
            "source_file": src_file_val,
            "source_row": src_row_val,
            "date": dt,
            "year_month": dt[:7] if dt else None,
            "invoice_id": inv,
            "transaction_id": tx_id,
            "branch": _clean_str(get("branch")),
            "status": _clean_str(get("status")),
            "tx_type": _clean_str(get("tx_type")),
            "sku": sku_raw,
            "sku_norm": sku_raw.lower() if sku_raw else None,
            "product_name": pname or sku_raw,
            "unit": unit,
            "quantity": qty,
            "unit_price": price,
            "revenue": rev,
            "unit_cost": cost,
            "source_profit": src_prof,
            "discount": discount_amt,
            "discount_pct": discount_pct,
            "tax": tax_amt,
            "has_ambiguous_num": has_ambiguous_num,
        })

    has_cost_col = "unit_cost" in col_map
    return candidates, dropped_cols, has_cost_col


def _read_excel_bytes(fname: str, data: bytes, number_locale: str = "auto") -> tuple[list[dict], list[str], bool]:
    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    try:
        # Prefer known sheet names if this is a multi-sheet workbook
        preferred = ("01_transactions_clean", "01_GIAO_DICH_HOP_LE", "Lich_su_ban_hang")
        sheet_name = next((s for s in preferred if s in wb.sheetnames), wb.sheetnames[0])
        ws = wb[sheet_name]
        rows_iter = enumerate(ws.iter_rows(values_only=True), start=1)
        return _extract_candidates_from_rows(rows_iter, os.path.basename(fname), number_locale=number_locale)
    finally:
        wb.close()


def _read_csv_bytes(fname: str, data: bytes, number_locale: str = "auto") -> tuple[list[dict], list[str], bool]:
    # Try UTF-8-SIG then cp1258/latin1 fallback
    text = None
    for enc in ("utf-8-sig", "utf-8", "cp1258", "latin1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise ValueError(f"Không thể giải mã file CSV: {fname}")
    df_raw = pd.read_csv(io.StringIO(text), header=None, dtype=object)
    rows_iter = ((idx + 1, row) for idx, row in enumerate(df_raw.itertuples(index=False, name=None)))
    return _extract_candidates_from_rows(rows_iter, os.path.basename(fname), number_locale=number_locale)


def _load_prebuilt_clean_workbook(fname: str, data: bytes, sha: str) -> CleanDataset | None:
    """Fast-path if uploading our own exported retailpilot_clean.xlsx (contains clean + exceptions)."""
    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    try:
        has_clean = "01_transactions_clean" in wb.sheetnames
        has_exc = "02_transactions_exceptions" in wb.sheetnames
        if not (has_clean and has_exc):
            return None
    finally:
        wb.close()

    # Load clean sheet (header on row 3 -> header=2 in 0-indexed pandas)
    df_c = pd.read_excel(io.BytesIO(data), sheet_name="01_transactions_clean", header=2)
    df_e = pd.read_excel(io.BytesIO(data), sheet_name="02_transactions_exceptions", header=2)

    rename_clean = {
        "File nguồn": "source_file",
        "Dòng nguồn": "source_row",
        "Ngày (YYYY-MM-DD)": "date",
        "Tháng": "year_month",
        "Đủ tháng?": "is_complete_period",
        "Hóa đơn": "invoice_id",
        "Mã SKU": "sku",
        "SKU chuẩn thường": "sku_norm",
        "Tên sản phẩm": "product_name",
        "ĐVT": "unit",
        "Số lượng": "quantity",
        "Giá bán/đv (VND)": "unit_price",
        "Thành tiền (VND)": "revenue",
        "Giá vốn/đv (VND)": "unit_cost",
        "Lãi gộp tính lại (VND)": "gross_profit",
        "Dùng tính doanh thu?": "use_for_revenue",
        "Dùng phân tích SKU?": "use_for_sku",
        "Dùng tính lãi gộp?": "use_for_profit",
        "Cảnh báo": "warning_flags",
    }
    rename_exc = {
        "File nguồn": "source_file",
        "Dòng nguồn": "source_row",
        "Ngày": "date",
        "Hóa đơn": "invoice_id",
        "Mã SKU": "sku",
        "Tên sản phẩm": "product_name",
        "Số lượng": "quantity",
        "Đơn giá (VND)": "unit_price",
        "Thành tiền (VND)": "revenue",
        "Giá vốn/đv (VND)": "unit_cost",
        "Giữ ở doanh thu?": "included_in_clean",
        "Dùng tính doanh thu?": "use_for_revenue",
        "Dùng phân tích SKU?": "use_for_sku",
        "Dùng tính lãi gộp?": "use_for_profit",
        "Lý do tách ngoại lệ": "error_reasons",
    }
    df_c = df_c.rename(columns=rename_clean)
    df_e = df_e.rename(columns=rename_exc)
    if "date" not in df_c.columns:
        return None

    df_c = df_c.dropna(subset=["date"]).copy()
    df_c["date"] = df_c["date"].astype(str).str.slice(0, 10)
    df_c["year_month"] = df_c["date"].str.slice(0, 7)
    for col in ("source_row", "quantity", "unit_price", "revenue", "unit_cost", "gross_profit"):
        if col in df_c.columns:
            df_c[col] = pd.to_numeric(df_c[col], errors="coerce")
    for col in ("sku", "sku_norm", "invoice_id", "product_name", "unit"):
        if col in df_c.columns:
            df_c[col] = df_c[col].apply(_clean_str)
    df_c["is_complete_period"] = df_c["is_complete_period"].astype(str).str.upper().isin(["CÓ", "TRUE", "1"])
    if "use_for_revenue" in df_c.columns:
        df_c["use_for_revenue"] = df_c["use_for_revenue"].astype(str).str.upper().isin(["CÓ", "TRUE", "1"])
    else:
        df_c["use_for_revenue"] = True
    df_c["use_for_sku"] = df_c["use_for_sku"].astype(str).str.upper().isin(["CÓ", "TRUE", "1"])
    df_c["use_for_profit"] = df_c["use_for_profit"].astype(str).str.upper().isin(["CÓ", "TRUE", "1"])
    df_c["warning_flags"] = df_c.get("warning_flags", "").fillna("").astype(str)

    if len(df_e) > 0:
        df_e = df_e.dropna(how="all").copy()
        for col in ("included_in_clean", "use_for_revenue", "use_for_sku", "use_for_profit"):
            if col in df_e.columns:
                df_e[col] = df_e[col].astype(str).str.upper().isin(["CÓ", "TRUE", "1"])
        if "use_for_revenue" not in df_e.columns and "included_in_clean" in df_e.columns:
            df_e["use_for_revenue"] = df_e["included_in_clean"]
        df_e["error_reasons"] = df_e.get("error_reasons", "").fillna("").astype(str)

    excluded_count = int((~df_e["included_in_clean"]).sum()) if len(df_e) > 0 and "included_in_clean" in df_e.columns else 0
    df_ret_empty = pd.DataFrame(columns=RETURNS_DF_COLUMNS)
    df_can_empty = pd.DataFrame(columns=CANCELLED_DF_COLUMNS)
    df_c_clean = df_c.reset_index(drop=True)
    return CleanDataset(
        clean_df=df_c_clean,
        exceptions_df=df_e.reset_index(drop=True),
        raw_candidate_count=len(df_c_clean) + excluded_count,
        source_files=sorted(df_c_clean["source_file"].dropna().astype(str).unique().tolist()),
        dropped_columns=[],
        data_sha256=sha,
        has_unit_cost=df_c_clean["unit_cost"].notna().any(),
        returns_df=df_ret_empty,
        cancelled_df=df_can_empty,
        sales_accounting=build_sales_accounting(df_c_clean, df_ret_empty, df_can_empty),
        coverage_metadata=build_coverage_metadata(df_c_clean),
    )


def _sales_coverage_start(clean_df: pd.DataFrame, declared_start: str | None) -> str | None:
    if clean_df.empty:
        return None
    earliest_sale = str(clean_df["date"].min())
    if declared_start is None:
        return earliest_sale
    start = _parse_date(declared_start)
    if start is None or start > earliest_sale:
        raise ValueError("Ngày bắt đầu dữ liệu bán hàng phải hợp lệ và không sau ngày bán đầu tiên.")
    return start


def _sales_coverage(clean_df: pd.DataFrame, declared: str | None) -> str | None:
    if clean_df.empty:
        return None
    latest_sale = str(clean_df["date"].max())
    if declared is None:
        return latest_sale
    cutoff = _parse_date(declared)
    if cutoff is None or cutoff < latest_sale:
        raise ValueError("Ngày dữ liệu bán hàng phải hợp lệ và từ ngày bán cuối trở đi.")
    return cutoff


def build_coverage_metadata(
    clean_df: pd.DataFrame,
    sales_coverage_start: str | None = None,
    sales_coverage_end: str | None = None,
) -> dict[str, Any]:
    """Compute honest month completeness and observation coverage without fabricating zero-sale rows."""
    zero_day_note = "Các ngày không có giao dịch không tự động tạo bản ghi doanh thu."
    if clean_df.empty:
        return {
            "coverage_start": None,
            "coverage_end": None,
            "sales_coverage_start": None,
            "sales_coverage_end": None,
            "verified_bounds": False,
            "observed_sales_days": 0,
            "calendar_days": 0,
            "complete_months": [],
            "partial_months": [],
            "months": [],
            "coverage_status": "insufficient",
            "zero_day_note": zero_day_note,
            "zero_day_fabrication": False,
        }

    eff_start = _sales_coverage_start(clean_df, sales_coverage_start)
    eff_end = _sales_coverage(clean_df, sales_coverage_end)
    assert eff_start is not None and eff_end is not None

    has_verified_start = sales_coverage_start is not None
    has_verified_end = sales_coverage_end is not None
    verified_bounds = has_verified_start and has_verified_end

    obs_dates_all = sorted({str(d) for d in clean_df["date"].dropna().astype(str)})
    observed_sales_days = len(obs_dates_all)
    calendar_days = max((datetime.date.fromisoformat(eff_end) - datetime.date.fromisoformat(eff_start)).days + 1, 1)

    sorted_months = sorted({str(m) for m in clean_df["year_month"].dropna().astype(str) if m})
    raw_stats: list[dict[str, Any]] = []
    for ym in sorted_months:
        period = pd.Period(ym, freq="M")
        m_start = period.start_time.date()
        m_end = period.end_time.date()
        days_in_month = m_end.day
        m_dates = sorted(
            {
                datetime.date.fromisoformat(str(d))
                for d in clean_df.loc[clean_df["year_month"].eq(ym), "date"].dropna().astype(str)
            }
        )
        obs_days = len(m_dates)
        first_obs = m_dates[0]
        last_obs = m_dates[-1]
        first_obs_day = first_obs.day
        last_obs_day = last_obs.day
        remaining_days_from_first = days_in_month - first_obs_day + 1
        max_internal_gap = (
            max((m_dates[i] - m_dates[i - 1]).days - 1 for i in range(1, obs_days))
            if obs_days >= 2
            else 0
        )
        raw_stats.append(
            {
                "ym": ym,
                "m_start": m_start,
                "m_end": m_end,
                "days_in_month": days_in_month,
                "obs_days": obs_days,
                "first_obs": first_obs,
                "last_obs": last_obs,
                "first_obs_day": first_obs_day,
                "last_obs_day": last_obs_day,
                "remaining_days_from_first": remaining_days_from_first,
                "max_internal_gap": max_internal_gap,
            }
        )

    first_ym = sorted_months[0] if sorted_months else None
    months_info: list[dict[str, Any]] = []
    complete_months: list[str] = []
    partial_months: list[str] = []

    for idx, st in enumerate(raw_stats):
        ym = st["ym"]
        m_start = st["m_start"]
        m_end = st["m_end"]
        days_in_month = st["days_in_month"]
        obs_days = st["obs_days"]
        first_obs_day = st["first_obs_day"]
        remaining_days_from_first = st["remaining_days_from_first"]
        max_internal_gap = st["max_internal_gap"]

        if has_verified_start:
            partial_start = eff_start[:7] == ym and eff_start > m_start.isoformat()
        else:
            later_months = raw_stats[idx + 1 :]
            any_later_starts_early = any(m["first_obs_day"] <= 7 for m in later_months)
            max_later_obs = max((m["obs_days"] for m in later_months), default=0)
            if ym == first_ym and first_obs_day > 7 and len(raw_stats) > 1:
                partial_start = bool(
                    any_later_starts_early
                    or (max_later_obs > obs_days and remaining_days_from_first < 18)
                )
            else:
                partial_start = False

        partial_end = bool(ym == eff_end[:7] and eff_end < m_end.isoformat())
        suspected_incomplete_gap = bool(
            not verified_bounds
            and not partial_start
            and not partial_end
            and max_internal_gap >= 18
        )

        if partial_start or partial_end:
            is_complete = False
            status = "partial"
        elif suspected_incomplete_gap:
            is_complete = False
            status = "suspected_incomplete"
        elif verified_bounds:
            is_complete = True
            status = "verified_complete"
        else:
            is_complete = True
            status = "observed_span_complete"

        if is_complete:
            complete_months.append(ym)
        else:
            partial_months.append(ym)

        months_info.append(
            {
                "year_month": ym,
                "status": status,
                "is_complete": is_complete,
                "observed_sales_days": obs_days,
                "calendar_days": days_in_month,
                "first_observed_date": st["first_obs"].isoformat(),
                "last_observed_date": st["last_obs"].isoformat(),
                "max_internal_gap_days": max_internal_gap,
                "partial_start": partial_start,
                "partial_end": partial_end,
                "suspected_incomplete_gap": suspected_incomplete_gap,
            }
        )

    if verified_bounds and complete_months:
        coverage_status = "verified_complete"
    elif complete_months:
        coverage_status = "observed_span_complete"
    elif observed_sales_days >= 14:
        coverage_status = "partial"
    else:
        coverage_status = "insufficient"

    return {
        "coverage_start": eff_start,
        "coverage_end": eff_end,
        "sales_coverage_start": sales_coverage_start if has_verified_start else None,
        "sales_coverage_end": sales_coverage_end if has_verified_end else None,
        "verified_bounds": verified_bounds,
        "observed_sales_days": observed_sales_days,
        "calendar_days": calendar_days,
        "complete_months": complete_months,
        "partial_months": partial_months,
        "months": months_info,
        "coverage_status": coverage_status,
        "zero_day_note": zero_day_note,
        "zero_day_fabrication": False,
    }


def _closed_months_at(
    clean_df: pd.DataFrame,
    cutoff: str | None,
    sales_coverage_start: str | None = None,
    *,
    coverage_meta: dict[str, Any] | None = None,
) -> pd.Series:
    if clean_df.empty:
        return pd.Series(dtype=bool, index=clean_df.index)
    meta = coverage_meta or build_coverage_metadata(
        clean_df,
        sales_coverage_start=sales_coverage_start,
        sales_coverage_end=cutoff,
    )
    complete_set = set(meta.get("complete_months") or [])
    return clean_df["year_month"].isin(complete_set)


def build_forecast_demand_target(
    gross_sales_qty: float,
    returned_qty: float,
    *,
    policy: Literal["net_non_negative", "gross"] = "net_non_negative",
) -> float:
    """Compute a separate non-negative forecast target without mutating accounting net sales."""
    if policy == "gross":
        return max(0.0, float(gross_sales_qty))
    return max(0.0, float(gross_sales_qty) - float(returned_qty))


def build_sales_accounting(
    clean_df: pd.DataFrame,
    returns_df: pd.DataFrame,
    cancelled_df: pd.DataFrame,
    *,
    target_policy: Literal["net_non_negative", "gross"] = "net_non_negative",
) -> dict[str, Any]:
    """Build unclamped gross/return/net accounting metrics separated from forecast targets."""
    gross_qty = float(clean_df["quantity"].sum()) if len(clean_df) > 0 else 0.0
    gross_rev = float(clean_df["revenue"].sum()) if len(clean_df) > 0 else 0.0
    ret_qty = float(returns_df["returned_qty"].sum()) if len(returns_df) > 0 else 0.0
    ret_amt = float(returns_df["return_amount"].sum()) if len(returns_df) > 0 else 0.0
    net_qty = gross_qty - ret_qty
    net_rev = gross_rev - ret_amt

    sku_map: dict[str, dict[str, Any]] = {}
    date_sku_map: dict[tuple[str, str], dict[str, Any]] = {}
    month_sku_map: dict[tuple[str, str], dict[str, Any]] = {}

    if len(clean_df) > 0:
        for r in clean_df.itertuples(index=False):
            sku = getattr(r, "sku", None)
            sku_norm = getattr(r, "sku_norm", None) or (str(sku).lower() if sku else None)
            if not sku or not sku_norm:
                continue
            q = float(getattr(r, "quantity", 0.0) or 0.0)
            rev = float(getattr(r, "revenue", 0.0) or 0.0)
            dt = str(getattr(r, "date", "") or "")
            ym = str(getattr(r, "year_month", "") or dt[:7])

            s_entry = sku_map.setdefault(
                sku_norm,
                {
                    "sku": str(sku),
                    "sku_norm": str(sku_norm),
                    "gross_sales_qty": 0.0,
                    "returned_qty": 0.0,
                    "net_sales_qty": 0.0,
                    "gross_revenue": 0.0,
                    "return_amount": 0.0,
                    "net_revenue": 0.0,
                    "forecast_target_qty": 0.0,
                },
            )
            s_entry["gross_sales_qty"] += q
            s_entry["gross_revenue"] += rev

            if dt:
                d_entry = date_sku_map.setdefault(
                    (dt, str(sku_norm)),
                    {
                        "date": dt,
                        "sku": str(sku),
                        "sku_norm": str(sku_norm),
                        "gross_sales_qty": 0.0,
                        "returned_qty": 0.0,
                        "net_sales_qty": 0.0,
                        "gross_revenue": 0.0,
                        "return_amount": 0.0,
                        "net_revenue": 0.0,
                    },
                )
                d_entry["gross_sales_qty"] += q
                d_entry["gross_revenue"] += rev

            if ym:
                m_entry = month_sku_map.setdefault(
                    (ym, str(sku_norm)),
                    {
                        "year_month": ym,
                        "sku": str(sku),
                        "sku_norm": str(sku_norm),
                        "gross_sales_qty": 0.0,
                        "returned_qty": 0.0,
                        "net_sales_qty": 0.0,
                        "gross_revenue": 0.0,
                        "return_amount": 0.0,
                        "net_revenue": 0.0,
                        "forecast_target_qty": 0.0,
                    },
                )
                m_entry["gross_sales_qty"] += q
                m_entry["gross_revenue"] += rev

    if len(returns_df) > 0:
        for r in returns_df.itertuples(index=False):
            sku = getattr(r, "sku", None)
            sku_norm = getattr(r, "sku_norm", None) or (str(sku).lower() if sku else None)
            if not sku or not sku_norm:
                continue
            rq = abs(float(getattr(r, "returned_qty", 0.0) or 0.0))
            ra = abs(float(getattr(r, "return_amount", 0.0) or 0.0))
            dt = str(getattr(r, "date", "") or "")
            ym = str(getattr(r, "year_month", "") or dt[:7])

            s_entry = sku_map.setdefault(
                sku_norm,
                {
                    "sku": str(sku),
                    "sku_norm": str(sku_norm),
                    "gross_sales_qty": 0.0,
                    "returned_qty": 0.0,
                    "net_sales_qty": 0.0,
                    "gross_revenue": 0.0,
                    "return_amount": 0.0,
                    "net_revenue": 0.0,
                    "forecast_target_qty": 0.0,
                },
            )
            s_entry["returned_qty"] += rq
            s_entry["return_amount"] += ra

            if dt:
                d_entry = date_sku_map.setdefault(
                    (dt, str(sku_norm)),
                    {
                        "date": dt,
                        "sku": str(sku),
                        "sku_norm": str(sku_norm),
                        "gross_sales_qty": 0.0,
                        "returned_qty": 0.0,
                        "net_sales_qty": 0.0,
                        "gross_revenue": 0.0,
                        "return_amount": 0.0,
                        "net_revenue": 0.0,
                    },
                )
                d_entry["returned_qty"] += rq
                d_entry["return_amount"] += ra

            if ym:
                m_entry = month_sku_map.setdefault(
                    (ym, str(sku_norm)),
                    {
                        "year_month": ym,
                        "sku": str(sku),
                        "sku_norm": str(sku_norm),
                        "gross_sales_qty": 0.0,
                        "returned_qty": 0.0,
                        "net_sales_qty": 0.0,
                        "gross_revenue": 0.0,
                        "return_amount": 0.0,
                        "net_revenue": 0.0,
                        "forecast_target_qty": 0.0,
                    },
                )
                m_entry["returned_qty"] += rq
                m_entry["return_amount"] += ra

    for entry in sku_map.values():
        entry["net_sales_qty"] = entry["gross_sales_qty"] - entry["returned_qty"]
        entry["net_revenue"] = entry["gross_revenue"] - entry["return_amount"]
        entry["forecast_target_qty"] = build_forecast_demand_target(
            entry["gross_sales_qty"],
            entry["returned_qty"],
            policy=target_policy,
        )

    for entry in date_sku_map.values():
        entry["net_sales_qty"] = entry["gross_sales_qty"] - entry["returned_qty"]
        entry["net_revenue"] = entry["gross_revenue"] - entry["return_amount"]

    for entry in month_sku_map.values():
        entry["net_sales_qty"] = entry["gross_sales_qty"] - entry["returned_qty"]
        entry["net_revenue"] = entry["gross_revenue"] - entry["return_amount"]
        entry["forecast_target_qty"] = build_forecast_demand_target(
            entry["gross_sales_qty"],
            entry["returned_qty"],
            policy=target_policy,
        )

    return {
        "totals": {
            "gross_sales_qty": round(gross_qty, 6),
            "returned_qty": round(ret_qty, 6),
            "net_sales_qty": round(net_qty, 6),
            "gross_revenue": round(gross_rev, 2),
            "return_amount": round(ret_amt, 2),
            "net_revenue": round(net_rev, 2),
            "return_row_count": int(len(returns_df)),
            "cancelled_row_count": int(len(cancelled_df)),
        },
        "by_sku": sku_map,
        "by_sku_date": [date_sku_map[k] for k in sorted(date_sku_map)],
        "by_sku_month": [month_sku_map[k] for k in sorted(month_sku_map)],
    }


def clean_candidates(
    candidates: list[dict],
    source_files: list[str],
    dropped_columns: list[str],
    data_sha256: str,
    has_cost_col: bool = True,
    number_locale: str = "auto",
    keep_suspected_duplicates: bool = False,
    incomplete_months_override: set[str] | None = None,
    sales_coverage_start: str | None = None,
    sales_coverage_end: str | None = None,
) -> CleanDataset:
    """Apply 3-tier cleaning, explicit usage flags, cancelled/return tracking, duplicate quarantine, and anomaly flags."""
    if not candidates:
        empty_clean = pd.DataFrame(columns=[
            "source_file", "source_row", "date", "year_month", "is_complete_period",
            "invoice_id", "sku", "sku_norm", "product_name", "unit",
            "quantity", "unit_price", "revenue", "unit_cost", "gross_profit",
            "source_profit", "profit_diff",
            "use_for_revenue", "use_for_sku", "use_for_profit", "warning_flags",
        ])
        empty_exc = pd.DataFrame(columns=[
            "source_file", "source_row", "date", "invoice_id", "sku", "product_name",
            "quantity", "unit_price", "revenue", "unit_cost",
            "included_in_clean", "use_for_revenue", "use_for_sku", "use_for_profit", "error_reasons",
        ])
        empty_returns = pd.DataFrame(columns=RETURNS_DF_COLUMNS)
        empty_cancelled = pd.DataFrame(columns=CANCELLED_DF_COLUMNS)
        return CleanDataset(
            empty_clean, empty_exc, 0, source_files, dropped_columns, data_sha256, has_cost_col,
            number_locale=number_locale, keep_suspected_duplicates=keep_suspected_duplicates,
            returns_df=empty_returns,
            cancelled_df=empty_cancelled,
            sales_accounting=build_sales_accounting(empty_clean, empty_returns, empty_cancelled),
        )

    df_all = pd.DataFrame(candidates)
    clean_rows: list[dict] = []
    exc_rows: list[dict] = []
    return_rows: list[dict] = []
    cancelled_rows: list[dict] = []
    seen_tx_ids: dict[tuple[str, str], tuple[str, int, tuple]] = {}
    seen_return_tx_ids: set[tuple[str, str]] = set()
    seen_cancelled_tx_ids: set[tuple[str, str]] = set()
    seen_keys: dict[tuple, tuple[str, int]] = {}
    suspected_dup_count = 0
    ambiguous_num_count = 0

    for _, r in df_all.iterrows():
        reasons: list[str] = []
        date_ok = pd.notna(r["date"]) and str(r["date"]).strip() != ""
        has_sku = pd.notna(r["sku"]) and str(r["sku"]).strip() != ""
        has_inv = pd.notna(r["invoice_id"]) and str(r["invoice_id"]).strip() != ""
        tx_id_raw = r.get("transaction_id", None)
        has_tx_id = pd.notna(tx_id_raw) and str(tx_id_raw).strip() != ""
        branch_key = _inventory_branch_key(_clean_str(r.get("branch")) or "")
        status_raw = r.get("status")
        tx_type_raw = r.get("tx_type")

        # Cancelled invoices: log once (deduped by transaction_id) and exclude from clean gross sales.
        if is_cancelled_row(status_raw, tx_type_raw):
            if has_tx_id:
                cancel_tx_key = (branch_key, str(tx_id_raw))
                if cancel_tx_key in seen_cancelled_tx_ids:
                    exc_rows.append({
                        "source_file": r["source_file"],
                        "source_row": int(r["source_row"]),
                        "date": r["date"] if date_ok else None,
                        "invoice_id": r["invoice_id"] if has_inv else None,
                        "sku": r["sku"] if has_sku else None,
                        "product_name": r["product_name"],
                        "quantity": r["quantity"],
                        "unit_price": r["unit_price"],
                        "revenue": r["revenue"],
                        "unit_cost": r["unit_cost"],
                        "included_in_clean": False,
                        "use_for_revenue": False,
                        "use_for_sku": False,
                        "use_for_profit": False,
                        "error_reasons": f"TRUNG_LAP_HOA_DON_DA_HUY (mã {tx_id_raw})",
                    })
                    continue
                seen_cancelled_tx_ids.add(cancel_tx_key)

            cancelled_rows.append({
                "source_file": r["source_file"],
                "source_row": int(r["source_row"]),
                "date": r["date"] if date_ok else None,
                "year_month": str(r["date"])[:7] if date_ok else None,
                "invoice_id": r["invoice_id"] if has_inv else None,
                "transaction_id": tx_id_raw if has_tx_id else None,
                "branch": _clean_str(r.get("branch")),
                "sku": r["sku"] if has_sku else None,
                "sku_norm": str(r["sku"]).lower() if has_sku else None,
                "product_name": r["product_name"],
                "unit": r["unit"] if pd.notna(r["unit"]) else None,
                "quantity": float(r["quantity"]) if pd.notna(r["quantity"]) else np.nan,
                "unit_price": float(r["unit_price"]) if pd.notna(r["unit_price"]) else np.nan,
                "revenue": float(r["revenue"]) if pd.notna(r["revenue"]) else np.nan,
                "status": _clean_str(status_raw),
                "tx_type": _clean_str(tx_type_raw),
            })
            exc_rows.append({
                "source_file": r["source_file"],
                "source_row": int(r["source_row"]),
                "date": r["date"] if date_ok else None,
                "invoice_id": r["invoice_id"] if has_inv else None,
                "sku": r["sku"] if has_sku else None,
                "product_name": r["product_name"],
                "quantity": r["quantity"],
                "unit_price": r["unit_price"],
                "revenue": r["revenue"],
                "unit_cost": r["unit_cost"],
                "included_in_clean": False,
                "use_for_revenue": False,
                "use_for_sku": False,
                "use_for_profit": False,
                "error_reasons": "HOA_DON_DA_HUY",
            })
            continue

        # Customer return lines: preserve unclamped accounting magnitudes without corrupting gross sales.
        if is_return_row(status_raw, tx_type_raw, r["quantity"], r["revenue"]) and date_ok and has_sku:
            qty_raw = float(r["quantity"]) if pd.notna(r["quantity"]) else 0.0
            if qty_raw != 0.0:
                if has_tx_id:
                    ret_tx_key = (branch_key, str(tx_id_raw))
                    if ret_tx_key in seen_return_tx_ids:
                        exc_rows.append({
                            "source_file": r["source_file"],
                            "source_row": int(r["source_row"]),
                            "date": r["date"],
                            "invoice_id": r["invoice_id"] if has_inv else None,
                            "sku": r["sku"],
                            "product_name": r["product_name"],
                            "quantity": r["quantity"],
                            "unit_price": r["unit_price"],
                            "revenue": r["revenue"],
                            "unit_cost": r["unit_cost"],
                            "included_in_clean": False,
                            "use_for_revenue": False,
                            "use_for_sku": False,
                            "use_for_profit": False,
                            "error_reasons": f"TRUNG_LAP_TRA_HANG (mã {tx_id_raw})",
                        })
                        continue
                    seen_return_tx_ids.add(ret_tx_key)

                ret_qty = abs(qty_raw)
                price_raw = abs(float(r["unit_price"])) if pd.notna(r["unit_price"]) else np.nan
                if pd.notna(r["revenue"]) and float(r["revenue"]) != 0.0:
                    ret_amt = abs(float(r["revenue"]))
                elif not np.isnan(price_raw):
                    ret_amt = ret_qty * price_raw
                else:
                    ret_amt = 0.0

                return_rows.append({
                    "source_file": r["source_file"],
                    "source_row": int(r["source_row"]),
                    "date": str(r["date"]),
                    "year_month": str(r["date"])[:7],
                    "invoice_id": r["invoice_id"] if has_inv else None,
                    "transaction_id": tx_id_raw if has_tx_id else None,
                    "branch": _clean_str(r.get("branch")),
                    "sku": str(r["sku"]),
                    "sku_norm": str(r["sku"]).lower(),
                    "product_name": r["product_name"],
                    "unit": r["unit"] if pd.notna(r["unit"]) else None,
                    "returned_qty": ret_qty,
                    "unit_price": price_raw,
                    "return_amount": ret_amt,
                    "unit_cost": float(r["unit_cost"]) if pd.notna(r["unit_cost"]) else np.nan,
                    "status": _clean_str(status_raw),
                    "tx_type": _clean_str(tx_type_raw),
                })
                exc_rows.append({
                    "source_file": r["source_file"],
                    "source_row": int(r["source_row"]),
                    "date": str(r["date"]),
                    "invoice_id": r["invoice_id"] if has_inv else None,
                    "sku": r["sku"],
                    "product_name": r["product_name"],
                    "quantity": r["quantity"],
                    "unit_price": r["unit_price"],
                    "revenue": r["revenue"],
                    "unit_cost": r["unit_cost"],
                    "included_in_clean": False,
                    "use_for_revenue": False,
                    "use_for_sku": False,
                    "use_for_profit": False,
                    "error_reasons": "HANG_TRA_LAI",
                })
                continue

        qty_ok = pd.notna(r["quantity"]) and float(r["quantity"]) > 0
        price_ok = pd.notna(r["unit_price"]) and float(r["unit_price"]) > 0
        rev_ok = pd.notna(r["revenue"]) and float(r["revenue"]) > 0
        has_amb_num = bool(r.get("has_ambiguous_num", False))
        if has_amb_num:
            ambiguous_num_count += 1

        mult_ok = False
        gross_est = np.nan
        if qty_ok and price_ok and rev_ok:
            gross_est = float(r["quantity"]) * float(r["unit_price"])
            tol = max(MULTIPLICATION_ABS_TOL, MULTIPLICATION_REL_TOL * abs(float(r["revenue"])))
            mult_ok = abs(float(r["revenue"]) - gross_est) <= tol
            if not mult_ok:
                disc_val = r.get("discount", np.nan)
                dpct_val = r.get("discount_pct", np.nan)
                tax_val = r.get("tax", np.nan)
                has_disc = pd.notna(disc_val)
                has_dpct = pd.notna(dpct_val)
                has_tax = pd.notna(tax_val)
                if has_disc or has_dpct or has_tax:
                    d_eff = 0.0
                    if has_disc:
                        d_eff = abs(float(disc_val))
                    elif has_dpct:
                        dp = abs(float(dpct_val))
                        d_eff = gross_est * (dp / 100.0 if dp > 1.0 else dp)
                    t_eff = float(tax_val) if has_tax else 0.0
                    net_est = gross_est - d_eff + t_eff
                    mult_ok = abs(float(r["revenue"]) - net_est) <= tol

        if not date_ok:
            reasons.append("THIEU_NGAY")
        if not qty_ok:
            reasons.append("SO_LUONG_KHONG_DUONG")
        if not rev_ok:
            if qty_ok and pd.notna(r["revenue"]) and float(r["revenue"]) == 0.0:
                reasons.append("THANH_TIEN_KHONG_DUONG (nghi hàng tặng/0 đồng)")
            else:
                reasons.append("THANH_TIEN_KHONG_DUONG")
        if not price_ok:
            reasons.append("THIEU_DON_GIA")
        elif qty_ok and rev_ok and not mult_ok:
            if not np.isnan(gross_est) and float(r["revenue"]) < gross_est:
                reasons.append("SAI_LECH_CAN_XAC_MINH_CHIET_KHAU")
            else:
                reasons.append("SAI_LECH_CAN_XAC_MINH_PHEP_NHAN")

        has_sku = pd.notna(r["sku"]) and str(r["sku"]).strip() != ""
        has_cost = pd.notna(r["unit_cost"])
        cost_pos = has_cost and float(r["unit_cost"]) > 0
        cost_zero = has_cost and float(r["unit_cost"]) == 0
        has_inv = pd.notna(r["invoice_id"]) and str(r["invoice_id"]).strip() != ""
        tx_id_raw = r.get("transaction_id", None)
        has_tx_id = pd.notna(tx_id_raw) and str(tx_id_raw).strip() != ""

        if not has_sku:
            reasons.append("THIEU_MA_HANG")
        if has_cost_col and not has_cost:
            reasons.append("THIEU_GIA_VON")
        if not has_inv:
            reasons.append("THIEU_SO_HOA_DON")
        if has_amb_num:
            reasons.append("DINH_DANG_SO_MO_HO")

        initial_valid = date_ok and qty_ok and price_ok and rev_ok and mult_ok

        if initial_valid:
            # An import represents one sales system; explicit line IDs are scoped by branch.
            if has_tx_id:
                tx_key = (_inventory_branch_key(_clean_str(r.get("branch")) or ""), str(tx_id_raw))
                identity_fields = ("date", "invoice_id", "sku", "unit", "quantity", "unit_price", "revenue", "unit_cost")
                signature = tuple(None if pd.isna(r[k]) else r[k] for k in identity_fields)
                if tx_key in seen_tx_ids:
                    orig_file, orig_row, orig_signature = seen_tx_ids[tx_key]
                    reason = "TRUNG_LAP_CHAC_CHAN" if signature == orig_signature else "XUNG_DOT_MA_GIAO_DICH"
                    exc_rows.append({
                        "source_file": r["source_file"],
                        "source_row": int(r["source_row"]),
                        "date": r["date"],
                        "invoice_id": r["invoice_id"] if has_inv else None,
                        "sku": r["sku"] if has_sku else None,
                        "product_name": r["product_name"],
                        "quantity": r["quantity"],
                        "unit_price": r["unit_price"],
                        "revenue": r["revenue"],
                        "unit_cost": r["unit_cost"],
                        "included_in_clean": False,
                        "use_for_revenue": False,
                        "use_for_sku": False,
                        "use_for_profit": False,
                        "error_reasons": f"{reason} (mã {tx_id_raw}, đối chiếu {orig_file} · dòng {orig_row})",
                    })
                    continue
                seen_tx_ids[tx_key] = (str(r["source_file"]), int(r["source_row"]), signature)

            # 2) Suspected duplicate (when source lacks unique transaction_id)
            suspected_dup_orig_row: int | None = None
            if not has_tx_id:
                dedup_key = (
                    str(r["source_file"]),
                    str(r["date"]),
                    None if not has_inv else str(r["invoice_id"]),
                    None if not has_sku else str(r["sku"]),
                    str(r["product_name"]),
                    None if pd.isna(r["unit"]) else str(r["unit"]),
                    round(float(r["quantity"]), 6),
                    round(float(r["unit_price"]), 4),
                    round(float(r["revenue"]), 4),
                    None if not has_cost else round(float(r["unit_cost"]), 6),
                )
                if dedup_key in seen_keys:
                    _, orig_row = seen_keys[dedup_key]
                    suspected_dup_count += 1
                    if not keep_suspected_duplicates:
                        exc_rows.append({
                            "source_file": r["source_file"],
                            "source_row": int(r["source_row"]),
                            "date": r["date"],
                            "invoice_id": r["invoice_id"] if has_inv else None,
                            "sku": r["sku"] if has_sku else None,
                            "product_name": r["product_name"],
                            "quantity": r["quantity"],
                            "unit_price": r["unit_price"],
                            "revenue": r["revenue"],
                            "unit_cost": r["unit_cost"],
                            "included_in_clean": False,
                            "use_for_revenue": False,
                            "use_for_sku": False,
                            "use_for_profit": False,
                            "error_reasons": f"NGHI_TRUNG_LAP (tạm cách ly chờ xác nhận; trùng dòng nguồn {orig_row} của cùng tệp)",
                        })
                        continue
                    suspected_dup_orig_row = orig_row
                else:
                    seen_keys[dedup_key] = (str(r["source_file"]), int(r["source_row"]))

            use_revenue = True
            use_sku = use_revenue and has_sku
            use_profit = use_sku and cost_pos
            gp = (float(r["revenue"]) - float(r["quantity"]) * float(r["unit_cost"])) if use_profit else np.nan
            src_p = r["source_profit"]
            pdiff = (gp - float(src_p)) if (use_profit and pd.notna(src_p)) else np.nan

            wflags: list[str] = []
            if use_profit and gp < 0:
                wflags.append("BAN_DUOI_GIA_VON")
            if use_profit and float(r["revenue"]) > 0 and (gp / float(r["revenue"])) > HIGH_MARGIN_THRESHOLD:
                wflags.append("BIEN_LAI_BAT_THUONG")
            if has_sku and cost_zero:
                wflags.append("GIA_VON_BANG_0")
            if not has_sku:
                wflags.append("THIEU_MA_GIA_VON")
            if has_amb_num:
                wflags.append("DINH_DANG_SO_MO_HO")
            if suspected_dup_orig_row is not None:
                wflags.append("NGHI_TRUNG_LAP_DA_DUYET")

            clean_rows.append({
                "source_file": r["source_file"],
                "source_row": int(r["source_row"]),
                "date": str(r["date"]),
                "year_month": str(r["date"])[:7],
                "invoice_id": r["invoice_id"] if has_inv else None,
                "sku": r["sku"] if has_sku else None,
                "sku_norm": str(r["sku"]).lower() if has_sku else None,
                "product_name": r["product_name"],
                "unit": r["unit"] if pd.notna(r["unit"]) else None,
                "quantity": float(r["quantity"]),
                "unit_price": float(r["unit_price"]),
                "revenue": float(r["revenue"]),
                "unit_cost": float(r["unit_cost"]) if has_cost else np.nan,
                "gross_profit": gp,
                "source_profit": float(src_p) if pd.notna(src_p) else np.nan,
                "profit_diff": pdiff,
                "use_for_revenue": use_revenue,
                "use_for_sku": use_sku,
                "use_for_profit": use_profit,
                "warning_flags": "; ".join(wflags),
            })

            soft_reasons = list(reasons)
            if has_sku and cost_zero:
                soft_reasons.append("GIA_VON_BANG_0")
            if suspected_dup_orig_row is not None:
                soft_reasons.append(
                    f"NGHI_TRUNG_LAP_DA_DUYET (người dùng xác nhận giữ; trùng nội dung dòng nguồn {suspected_dup_orig_row})"
                )
            if soft_reasons:
                exc_rows.append({
                    "source_file": r["source_file"],
                    "source_row": int(r["source_row"]),
                    "date": str(r["date"]),
                    "invoice_id": r["invoice_id"] if has_inv else None,
                    "sku": r["sku"] if has_sku else None,
                    "product_name": r["product_name"],
                    "quantity": float(r["quantity"]),
                    "unit_price": float(r["unit_price"]),
                    "revenue": float(r["revenue"]),
                    "unit_cost": float(r["unit_cost"]) if has_cost else np.nan,
                    "included_in_clean": True,
                    "use_for_revenue": use_revenue,
                    "use_for_sku": use_sku,
                    "use_for_profit": use_profit,
                    "error_reasons": "; ".join(soft_reasons),
                })
        else:
            exc_rows.append({
                "source_file": r["source_file"],
                "source_row": int(r["source_row"]),
                "date": r["date"] if date_ok else None,
                "invoice_id": r["invoice_id"] if has_inv else None,
                "sku": r["sku"] if has_sku else None,
                "product_name": r["product_name"],
                "quantity": r["quantity"],
                "unit_price": r["unit_price"],
                "revenue": r["revenue"],
                "unit_cost": r["unit_cost"],
                "included_in_clean": False,
                "use_for_revenue": False,
                "use_for_sku": False,
                "use_for_profit": False,
                "error_reasons": "; ".join(reasons),
            })

    df_clean = pd.DataFrame(clean_rows)
    df_exc = pd.DataFrame(exc_rows) if exc_rows else pd.DataFrame(columns=[
        "source_file", "source_row", "date", "invoice_id", "sku", "product_name",
        "quantity", "unit_price", "revenue", "unit_cost",
        "included_in_clean", "use_for_revenue", "use_for_sku", "use_for_profit", "error_reasons",
    ])
    df_returns = pd.DataFrame(return_rows) if return_rows else pd.DataFrame(columns=RETURNS_DF_COLUMNS)
    df_cancelled = pd.DataFrame(cancelled_rows) if cancelled_rows else pd.DataFrame(columns=CANCELLED_DF_COLUMNS)

    coverage_start = _sales_coverage_start(df_clean, sales_coverage_start)
    coverage_end = _sales_coverage(df_clean, sales_coverage_end)
    coverage_meta = build_coverage_metadata(
        df_clean,
        sales_coverage_start=sales_coverage_start,
        sales_coverage_end=sales_coverage_end,
    )
    if len(df_clean) > 0:
        if incomplete_months_override is not None:
            inc_set = {str(m) for m in incomplete_months_override}
            df_clean["is_complete_period"] = ~df_clean["year_month"].isin(inc_set)
            all_yms = [m["year_month"] for m in coverage_meta["months"]]
            coverage_meta["complete_months"] = [ym for ym in all_yms if ym not in inc_set]
            coverage_meta["partial_months"] = [ym for ym in all_yms if ym in inc_set]
            for m in coverage_meta["months"]:
                ym_val = m["year_month"]
                m["is_complete"] = ym_val not in inc_set
                if ym_val in inc_set:
                    m["status"] = "partial"
                elif coverage_meta["verified_bounds"]:
                    m["status"] = "verified_complete"
                else:
                    m["status"] = "observed_span_complete"
            if coverage_meta["verified_bounds"] and coverage_meta["complete_months"]:
                coverage_meta["coverage_status"] = "verified_complete"
            elif coverage_meta["complete_months"]:
                coverage_meta["coverage_status"] = "observed_span_complete"
        else:
            df_clean["is_complete_period"] = _closed_months_at(
                df_clean,
                coverage_end,
                sales_coverage_start=sales_coverage_start,
                coverage_meta=coverage_meta,
            )
    else:
        df_clean["is_complete_period"] = pd.Series(dtype=bool)

    accounting = build_sales_accounting(df_clean, df_returns, df_cancelled)

    return CleanDataset(
        clean_df=df_clean.reset_index(drop=True),
        exceptions_df=df_exc.reset_index(drop=True),
        raw_candidate_count=len(df_all),
        source_files=source_files,
        dropped_columns=sorted(set(dropped_columns)),
        data_sha256=data_sha256,
        has_unit_cost=has_cost_col and (df_clean["unit_cost"].notna().any() if len(df_clean) > 0 else False),
        number_locale=number_locale,
        keep_suspected_duplicates=keep_suspected_duplicates,
        suspected_duplicate_count=suspected_dup_count,
        ambiguous_number_count=ambiguous_num_count,
        branches=tuple(sorted({row["branch"] for row in candidates if row.get("branch")})),
        sales_coverage_start=coverage_start if sales_coverage_start is not None else None,
        sales_coverage_end=coverage_end if sales_coverage_end is not None else None,
        returns_df=df_returns.reset_index(drop=True),
        cancelled_df=df_cancelled.reset_index(drop=True),
        sales_accounting=accounting,
        coverage_metadata=coverage_meta,
    )


def ingest_files(
    inputs: FileInput | Sequence[FileInput],
    number_locale: str = "auto",
    keep_suspected_duplicates: bool = False,
    incomplete_months_override: set[str] | None = None,
    sales_coverage_start: str | None = None,
    sales_coverage_end: str | None = None,
) -> CleanDataset:
    """Ingest 1 or many files (.zip, .xlsx, .csv) as paths or (filename, bytes) tuples."""
    if isinstance(inputs, (str, Path)) or (isinstance(inputs, tuple) and len(inputs) == 2 and isinstance(inputs[1], (bytes, bytearray))):
        items: list[FileInput] = [inputs]  # type: ignore[list-item]
    else:
        items = list(inputs)  # type: ignore[arg-type]

    # Expand files into (filename, bytes)
    expanded: list[tuple[str, bytes]] = []
    hasher = hashlib.sha256()

    for it in items:
        if isinstance(it, (str, Path)):
            lp = to_long_path(it)
            fname = os.path.basename(str(it))
            with open(lp, "rb") as f:
                raw_bytes = f.read()
        else:
            fname, raw_bytes = it[0], bytes(it[1])

        hasher.update(fname.encode("utf-8"))
        hasher.update(raw_bytes)

        if fname.lower().endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as z:
                inner_names = sorted(
                    [n for n in z.namelist() if n.lower().endswith((".xlsx", ".csv")) and not os.path.basename(n).startswith("~$")],
                    key=_natural_file_key,
                )
                for inner in inner_names:
                    expanded.append((os.path.basename(inner), z.read(inner)))
        else:
            expanded.append((os.path.basename(fname), raw_bytes))

    sha = hasher.hexdigest()

    # Fast-path: single prebuilt canonical workbook exported by RetailPilot AI
    if len(expanded) == 1 and expanded[0][0].lower().endswith(".xlsx"):
        prebuilt = _load_prebuilt_clean_workbook(expanded[0][0], expanded[0][1], sha)
        if prebuilt is not None:
            frame = prebuilt.clean_df
            if sales_coverage_start is not None:
                prebuilt.sales_coverage_start = _sales_coverage_start(frame, sales_coverage_start)
            if sales_coverage_end is not None:
                prebuilt.sales_coverage_end = _sales_coverage(frame, sales_coverage_end)
            cov_meta = build_coverage_metadata(
                frame,
                sales_coverage_start=sales_coverage_start,
                sales_coverage_end=sales_coverage_end,
            )
            if not frame.empty and incomplete_months_override is not None:
                frame["is_complete_period"] = ~frame["year_month"].isin(incomplete_months_override)
            elif not frame.empty and (sales_coverage_end is not None or sales_coverage_start is not None):
                frame["is_complete_period"] = _closed_months_at(
                    frame,
                    prebuilt.sales_coverage_end,
                    sales_coverage_start=sales_coverage_start,
                    coverage_meta=cov_meta,
                )
            prebuilt.coverage_metadata = cov_meta
            return prebuilt

    # Sort multiple files naturally (XUAT HOA DON (1)..(10))
    expanded.sort(key=lambda x: _natural_file_key(x[0]))

    all_candidates: list[dict] = []
    all_dropped: list[str] = []
    source_files: list[str] = []
    any_cost_col = False

    for fname, raw_bytes in expanded:
        source_files.append(fname)
        if fname.lower().endswith(".csv"):
            cands, dropped, has_cost = _read_csv_bytes(fname, raw_bytes, number_locale=number_locale)
        elif fname.lower().endswith(".xlsx"):
            cands, dropped, has_cost = _read_excel_bytes(fname, raw_bytes, number_locale=number_locale)
        else:
            raise ValueError(f"Định dạng file chưa hỗ trợ: {fname} (chỉ hỗ trợ .xlsx, .csv, .zip)")
        all_candidates.extend(cands)
        all_dropped.extend(dropped)
        any_cost_col = any_cost_col or has_cost

    return clean_candidates(
        candidates=all_candidates,
        source_files=source_files,
        dropped_columns=all_dropped,
        data_sha256=sha,
        has_cost_col=any_cost_col,
        number_locale=number_locale,
        keep_suspected_duplicates=keep_suspected_duplicates,
        incomplete_months_override=incomplete_months_override,
        sales_coverage_start=sales_coverage_start,
        sales_coverage_end=sales_coverage_end,
    )


def _style_worksheet(ws, title: str, subtitle: str, money_cols: set[str], int_cols: set[str]) -> None:
    ws.insert_rows(1, 2)
    ws["A1"] = title
    ws["A1"].font = Font(name="Calibri", size=13, bold=True, color="0F2942")
    ws["A2"] = subtitle
    ws["A2"].font = Font(name="Calibri", size=10, italic=True, color="475569")

    hdr_fill = PatternFill("solid", fgColor="0F2942")
    hdr_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    thin = Side(border_style="thin", color="CBD5E1")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    headers = {}
    for col_idx in range(1, ws.max_column + 1):
        cell = ws.cell(row=3, column=col_idx)
        cell.fill = hdr_fill
        cell.font = hdr_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border
        headers[col_idx] = str(cell.value or "")
    ws.row_dimensions[3].height = 26
    ws.freeze_panes = "A4"

    warn_fill = PatternFill("solid", fgColor="FEF3C7")
    for r_idx in range(4, ws.max_row + 1):
        is_warn = False
        for c_idx in range(1, ws.max_column + 1):
            cell = ws.cell(row=r_idx, column=c_idx)
            cell.font = Font(name="Calibri", size=10)
            cell.border = border
            hname = headers[c_idx]
            if hname in money_cols and isinstance(cell.value, (int, float)):
                cell.number_format = "#,##0.00"
            elif hname in int_cols and isinstance(cell.value, (int, float)):
                cell.number_format = "#,##0"
            if hname in ("Cảnh báo", "Lý do tách ngoại lệ") and cell.value:
                is_warn = True
        if is_warn:
            for c_idx in range(1, ws.max_column + 1):
                ws.cell(row=r_idx, column=c_idx).fill = warn_fill

    for col_idx in range(1, ws.max_column + 1):
        max_len = len(headers[col_idx])
        for r_idx in range(4, min(ws.max_row + 1, 100)):
            val = ws.cell(row=r_idx, column=col_idx).value
            if val is not None:
                max_len = max(max_len, len(str(val)))
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 3, 12), 44)


def export_clean_workbook(
    dataset: CleanDataset,
    overview_df: pd.DataFrame,
    monthly_df: pd.DataFrame,
    sku_df: pd.DataFrame,
    out_path: str | Path,
) -> Path:
    """Export official styled 5-sheet canonical Excel workbook."""
    out_p = Path(out_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)

    df_c = dataset.clean_df.copy()
    clean_export = pd.DataFrame({
        "File nguồn": df_c["source_file"],
        "Dòng nguồn": df_c["source_row"],
        "Ngày (YYYY-MM-DD)": df_c["date"],
        "Tháng": df_c["year_month"],
        "Đủ tháng?": np.where(df_c["is_complete_period"], "CÓ", "KHÔNG"),
        "Hóa đơn": df_c["invoice_id"],
        "Mã SKU": df_c["sku"],
        "SKU chuẩn thường": df_c["sku_norm"],
        "Tên sản phẩm": df_c["product_name"],
        "ĐVT": df_c["unit"],
        "Số lượng": df_c["quantity"],
        "Giá bán/đv (VND)": df_c["unit_price"],
        "Thành tiền (VND)": df_c["revenue"],
        "Giá vốn/đv (VND)": df_c["unit_cost"],
        "Lãi gộp tính lại (VND)": df_c["gross_profit"],
        "Dùng tính doanh thu?": np.where(df_c["use_for_revenue"] if "use_for_revenue" in df_c.columns else True, "CÓ", "KHÔNG"),
        "Dùng phân tích SKU?": np.where(df_c["use_for_sku"], "CÓ", "KHÔNG"),
        "Dùng tính lãi gộp?": np.where(df_c["use_for_profit"], "CÓ", "KHÔNG"),
        "Cảnh báo": df_c["warning_flags"],
    })

    df_e = dataset.exceptions_df.copy()
    exc_export = pd.DataFrame({
        "File nguồn": df_e["source_file"],
        "Dòng nguồn": df_e["source_row"],
        "Ngày": df_e["date"],
        "Hóa đơn": df_e["invoice_id"],
        "Mã SKU": df_e["sku"],
        "Tên sản phẩm": df_e["product_name"],
        "Số lượng": df_e["quantity"],
        "Đơn giá (VND)": df_e["unit_price"],
        "Thành tiền (VND)": df_e["revenue"],
        "Giá vốn/đv (VND)": df_e["unit_cost"],
        "Giữ ở doanh thu?": np.where(df_e["included_in_clean"], "CÓ", "KHÔNG"),
        "Dùng phân tích SKU?": np.where(df_e["use_for_sku"], "CÓ", "KHÔNG"),
        "Dùng tính lãi gộp?": np.where(df_e["use_for_profit"], "CÓ", "KHÔNG"),
        "Lý do tách ngoại lệ": df_e["error_reasons"],
    })

    with pd.ExcelWriter(out_p, engine="openpyxl") as writer:
        sanitize_dataframe_for_export(overview_df).to_excel(writer, sheet_name="00_TONG_QUAN", index=False)
        sanitize_dataframe_for_export(
            clean_export,
            text_columns={"File nguồn", "Hóa đơn", "Mã SKU", "SKU chuẩn thường", "Tên sản phẩm", "ĐVT", "Cảnh báo"},
        ).to_excel(writer, sheet_name="01_transactions_clean", index=False)
        sanitize_dataframe_for_export(
            exc_export,
            text_columns={"File nguồn", "Hóa đơn", "Mã SKU", "Tên sản phẩm", "Lý do tách ngoại lệ"},
        ).to_excel(writer, sheet_name="02_transactions_exceptions", index=False)
        sanitize_dataframe_for_export(monthly_df).to_excel(writer, sheet_name="03_monthly_summary", index=False)
        sanitize_dataframe_for_export(sku_df, text_columns={"sku", "product_name"}).to_excel(
            writer, sheet_name="04_sku_summary", index=False
        )

    wb = openpyxl.load_workbook(out_p)
    sub = f"RETAILPILOT AI — Chuẩn hóa tự động ({len(dataset.source_files)} file nguồn | SHA-256: {dataset.data_sha256[:12]})"
    _style_worksheet(wb["00_TONG_QUAN"], "00 | TỔNG QUAN KIỂM SOÁT DỮ LIỆU CHUẨN", sub, set(), set())
    _style_worksheet(
        wb["01_transactions_clean"],
        f"01 | GIAO DỊCH HỢP LỆ ({len(clean_export):,} dòng)",
        sub,
        {"Giá bán/đv (VND)", "Thành tiền (VND)", "Giá vốn/đv (VND)", "Lãi gộp tính lại (VND)"},
        {"Dòng nguồn", "Số lượng"},
    )
    _style_worksheet(
        wb["02_transactions_exceptions"],
        f"02 | NGOẠI LỆ CẦN XÁC MINH ({len(exc_export):,} dòng)",
        sub,
        {"Đơn giá (VND)", "Thành tiền (VND)", "Giá vốn/đv (VND)"},
        {"Dòng nguồn", "Số lượng"},
    )
    _style_worksheet(
        wb["03_monthly_summary"],
        "03 | TỔNG HỢP KINH DOANH THEO THÁNG",
        sub,
        {"Giá trị bán (VND)", "Giá trị bán đủ giá vốn (VND)", "Lãi gộp đủ giá vốn (VND)"},
        {"Dòng hợp lệ", "Dòng đủ mã", "Số SKU gốc", "Tổng SL"},
    )
    _style_worksheet(
        wb["04_sku_summary"],
        f"04 | TỔNG HỢP SẢN PHẨM & PHÂN HẠNG AI ({len(sku_df):,} SKU)",
        sub,
        {"Doanh thu (VND)", "Lãi gộp đủ vốn (VND)", "Trung vị giá bán (VND)", "Trung vị giá vốn (VND)"},
        {"Số tháng đủ", "Tổng số tháng", "Số dòng GD", "Tổng SL bán"},
    )
    wb.save(out_p)
    return out_p


def export_customer_template_bytes(fmt: str = "xlsx") -> bytes:
    """Return a clean downloadable customer input template (9 standard columns + 2 example rows)."""
    sample = pd.DataFrame([
        {
            "Ngày giao dịch": "2026-01-05",
            "Số hóa đơn": "HD001",
            "Mã sản phẩm (SKU)": "SKU_MAU_01",
            "Tên sản phẩm": "Phễu thu sàn Inox 304 phi 90 (dòng mẫu)",
            "ĐVT": "Cái",
            "Số lượng": 10,
            "Đơn giá bán (VND)": 85000,
            "Thành tiền (VND)": 850000,
            "Giá vốn (VND)": 53000,
        },
        {
            "Ngày giao dịch": "2026-01-12",
            "Số hóa đơn": "HD002",
            "Mã sản phẩm (SKU)": "SKU_MAU_02",
            "Tên sản phẩm": "Vòi xịt vệ sinh (dòng mẫu)",
            "ĐVT": "Bộ",
            "Số lượng": 5,
            "Đơn giá bán (VND)": 275000,
            "Thành tiền (VND)": 1375000,
            "Giá vốn (VND)": 220000,
        },
    ], columns=CUSTOMER_INPUT_COLUMNS)

    if fmt.lower() == "csv":
        return sample.to_csv(index=False).encode("utf-8-sig")

    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        sample.to_excel(writer, sheet_name="Lich_su_ban_hang", index=False)
    return buf.getvalue()


def export_inventory_template_bytes(sku_rows: pd.DataFrame) -> bytes:
    """Return a downloadable opening-stock Excel template for the selected SKUs."""
    out = pd.DataFrame({
        "Mã sản phẩm (SKU)": sku_rows["sku"].values,
        "Tên sản phẩm": sku_rows["product_name"].values,
        "Tồn kho đầu kỳ": [0] * len(sku_rows),
    })
    safe_out = sanitize_dataframe_for_export(
        out,
        text_columns={"Mã sản phẩm (SKU)", "Tên sản phẩm"},
    )
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        safe_out.to_excel(writer, sheet_name="Ton_kho_dau_ky", index=False)
    return buf.getvalue()


def _inventory_branch_key(branch: str) -> str:
    return " ".join(unicodedata.normalize("NFC", branch).casefold().split())


def parse_inventory_upload(
    fname: str, raw_bytes: bytes, *, expected_branch: str | None = None,
) -> dict[str, float]:
    """Parse quantities and check any branch declared in the file against the plan."""
    if fname.lower().endswith(".csv"):
        df = pd.read_csv(io.BytesIO(raw_bytes), dtype=object, keep_default_na=False)
    else:
        df = pd.read_excel(io.BytesIO(raw_bytes), dtype=object, keep_default_na=False)

    columns = {str(c).strip().casefold(): c for c in df.columns}
    sku_col = next((columns[h] for h in CANONICAL_COLUMN_ALIASES["sku"] if h in columns), None)
    stock_headers = ("có thể bán", "tồn kho đầu kỳ", "tồn kho hiện tại", "tồn kho", "stock", "inventory")
    stock_col = next((columns[h] for h in stock_headers if h in columns), None)
    if stock_col is None:
        # Preserve older custom stock templates with a single unqualified stock field.
        stock_candidates = [
            column for header, column in columns.items()
            if re.search(r"\b(tồn|stock|inventory)\b", header)
            and not re.search(r"ngày|giá trị|nhỏ nhất|lớn nhất|tối thiểu|tối đa|date|min|max", header)
        ]
        if len(stock_candidates) == 1:
            stock_col = stock_candidates[0]
    if sku_col is None or stock_col is None:
        raise ValueError("File cần cột 'Mã hàng' hoặc 'SKU' và một cột số lượng tồn kho.")
    if "chi nhánh" in columns:
        branches = {}
        for value in df[columns["chi nhánh"]]:
            branch = _clean_str(value)
            if branch:
                branches[_inventory_branch_key(branch)] = branch
        if len(branches) > 1:
            raise ValueError("File tồn kho có nhiều chi nhánh. Hãy xuất một chi nhánh cho mỗi kế hoạch.")
        if branches and expected_branch and _inventory_branch_key(expected_branch) not in branches:
            actual_branch = next(iter(branches.values()))
            raise ValueError(f"File tồn kho thuộc chi nhánh {actual_branch}, kế hoạch thuộc chi nhánh {expected_branch}.")

    res: dict[str, float] = {}
    for _, r in df.iterrows():
        s = _clean_str(r[sku_col])
        v = _to_float(r[stock_col])
        if s and not np.isnan(v):
            if s in res and res[s] != v:
                raise ValueError(f"Mã hàng {s} có nhiều số tồn khác nhau. Hãy kiểm tra chi nhánh và ĐVT.")
            res[s] = float(v)
    return res
