"""Read and reconcile store inputs before they are used for planning."""
from __future__ import annotations

import io
import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Literal

import pandas as pd

from src.analytics import forecast_unit_key
from src.cleaner import CleanDataset, _clean_str, _parse_date, parse_number
from src.config import CANONICAL_COLUMN_ALIASES


@dataclass
class PlanningFile:
    name: str
    records: dict[str, dict]
    sku_count: int
    branches: set[str]
    dates: set[str]
    issues: list[dict]
    blank_stock_skus: list[str] = field(default_factory=list)
    confirmed_zero_stock_skus: list[str] = field(default_factory=list)


@dataclass
class InputReconciliation:
    ready_skus: set[str]
    stock_values: dict[str, float]
    unlinked_sale_rows: int
    branch: str | None
    stock_date: str | None
    issues: list[dict]
    matched_terms: dict[str, dict] = field(default_factory=dict)
    matched_stock: dict[str, dict] = field(default_factory=dict)


_COMMON = {
    "sku": CANONICAL_COLUMN_ALIASES["sku"],
    "unit": CANONICAL_COLUMN_ALIASES["unit"],
    "branch": ("chi nhánh",),
}
_STOCK = {
    "stock": ("có thể bán", "tồn kho đầu kỳ", "tồn kho hiện tại", "tồn kho", "stock"),
    "date": ("ngày chốt tồn", "ngày tồn kho"),
    "incoming": ("sl đang về", "số lượng đang về"),
    "arrival": ("dự kiến nhập", "ngày dự kiến nhận"),
}
_TERMS = {
    "price": ("giá nhập hiện tại", "giá nhập hiện tại (vnd/đvt)", "giá báo hiện tại"),
    "pack": ("số đvt mỗi kiện", "số đơn vị mỗi kiện"),
    "minimum": ("sl đặt tối thiểu", "sl đặt tối thiểu (đvt)", "số lượng đặt tối thiểu", "moq"),
    "supplier": ("mã nhà cung cấp", "nhà cung cấp"),
    "quote_date": ("ngày báo giá",),
    "lead_days": ("thời gian giao (ngày)", "thời gian giao"),
}
_LABELS = {
    "sku": "Mã hàng", "unit": "ĐVT", "stock": "Tồn kho",
    "price": "Giá nhập hiện tại", "pack": "Số ĐVT mỗi kiện", "minimum": "SL đặt tối thiểu",
    "incoming": "SL đang về", "lead_days": "Thời gian giao",
}


_BLANK_NUMERIC_TOKENS = {"", "-", "--", "—", "–", "n/a", "na", "null", "none", "nan"}


def _is_blank_numeric_cell(value: object) -> bool:
    cleaned = _clean_str(value)
    if not cleaned:
        return True
    return cleaned.casefold() in _BLANK_NUMERIC_TOKENS


def _issue(
    file: str,
    message: str,
    row: int | None = None,
    sku: str | None = None,
    code: str | None = None,
) -> dict:
    entry = {"File": file, "Dòng": row, "Mã hàng": sku, "Cần xử lý": message}
    if code:
        entry["Mã lỗi"] = code
    return entry


def read_planning_file(
    source: tuple[str, bytes], kind: Literal["stock", "terms"], number_locale: str = "auto",
) -> PlanningFile:
    name, content = source
    options = {"dtype": object, "keep_default_na": False}
    if name.lower().endswith(".csv"):
        frame = pd.read_csv(io.BytesIO(content), **options)
    else:
        frame = pd.read_excel(io.BytesIO(content), **options)
    fields = _STOCK if kind == "stock" else _TERMS
    columns = {str(col).strip().casefold(): col for col in frame.columns}
    mapping = {
        key: next((columns[alias] for alias in aliases if alias in columns), None)
        for key, aliases in {**_COMMON, **fields}.items()
    }
    required_numbers = ("stock",) if kind == "stock" else ("price", "pack", "minimum")
    missing = [_LABELS[key] for key in ("sku", "unit", *required_numbers) if mapping[key] is None]
    if missing:
        raise ValueError("Thiếu cột " + ", ".join(missing) + ".")

    records: dict[str, dict] = {}
    seen: set[str] = set()
    branches: set[str] = set()
    dates: set[str] = set()
    issues: list[dict] = []
    blank_stock_skus: list[str] = []
    confirmed_zero_stock_skus: list[str] = []
    for i, raw in enumerate(frame.to_dict("records"), start=2):
        values = {key: raw.get(col) for key, col in mapping.items()}
        if not any(_clean_str(value) for value in values.values()):
            continue
        branch = _clean_str(values["branch"])
        if branch:
            branches.add(branch)
        values["branch"] = branch
        sku = _clean_str(values["sku"])
        if not sku:
            issues.append(_issue(name, "Thiếu mã hàng.", i))
            continue
        if sku in seen:
            records.pop(sku, None)
            issues.append(_issue(name, "Mã hàng bị lặp. Giữ một dòng đã xác nhận cho mỗi mã.", i, sku))
            continue
        seen.add(sku)
        errors: list[tuple[str, str | None]] = []
        values["unit"] = _clean_str(values["unit"])
        if not values["unit"]:
            errors.append(("Thiếu ĐVT.", None))
        for key in ("date", "arrival", "quote_date"):
            if key in values:
                original = _clean_str(values[key])
                values[key] = _parse_date(values[key]) if original else None
                if original and values[key] is None:
                    errors.append((f"Ngày không hợp lệ ở cột {mapping[key]}.", None))
        if values.get("date"):
            dates.add(values["date"])
        for key in (*required_numbers, "incoming", "lead_days"):
            if key not in values:
                continue
            if _is_blank_numeric_cell(values[key]):
                values[key] = None
                if key == "stock":
                    blank_stock_skus.append(sku)
                    errors.append((
                        "Ô Tồn kho đang để trống (chưa rõ tồn kho — hệ thống KHÔNG tự coi là 0/hết hàng; hãy điền số 0 nếu thực sự đã hết hàng).",
                        "BLANK_STOCK_CELL",
                    ))
                elif key in required_numbers:
                    errors.append((f"Thiếu {_LABELS[key]}.", None))
                continue
            value, ambiguous = parse_number(values[key], locale=number_locale)
            integral = key in {"pack", "minimum", "lead_days"}
            positive = key in {"price", "pack", "minimum"}
            if (ambiguous or not math.isfinite(value) or value < 0
                    or (positive and value == 0) or (integral and not value.is_integer())):
                err_code = "INVALID_STOCK_VALUE" if key == "stock" else None
                errors.append((f"{_LABELS[key]} không hợp lệ hoặc có định dạng số mơ hồ.", err_code))
            else:
                values[key] = value
                if key == "stock":
                    if value == 0:
                        values["stock_status"] = "confirmed_out_of_stock"
                        confirmed_zero_stock_skus.append(sku)
                    else:
                        values["stock_status"] = "in_stock"
        if kind == "stock":
            has_incoming = isinstance(values["incoming"], (int, float)) and values["incoming"] > 0
            if has_incoming != bool(values["arrival"]):
                errors.append(("Số lượng đang về và ngày dự kiến nhập cần khớp.", None))
            if values["arrival"] and values["date"] and values["arrival"] < values["date"]:
                errors.append(("Ngày dự kiến nhập đứng trước ngày chốt tồn.", None))
        for message, code in errors:
            issues.append(_issue(name, message, i, sku, code=code))
        if not errors:
            records[sku] = {**values, "row": i}
    return PlanningFile(
        name,
        records,
        len(seen),
        branches,
        dates,
        issues,
        blank_stock_skus=blank_stock_skus,
        confirmed_zero_stock_skus=confirmed_zero_stock_skus,
    )


def _unit_key(value: str | None) -> str:
    return forecast_unit_key(value)


def stock_matches_sales_cutoff(stock_date: str, sales_through: str) -> bool:
    return (pd.Timestamp(stock_date) - pd.Timestamp(sales_through)).days in (0, 1)


def reconcile_planning_inputs(
    sales: CleanDataset, stock: PlanningFile | None, terms: PlanningFile | None,
    declared_branch: str = "", declared_date: str | None = None,
) -> InputReconciliation:
    issues = [issue for file in (stock, terms) if file for issue in file.issues]
    sales_rows = sales.clean_df
    eligible = sales_rows[sales_rows["use_for_sku"] & sales_rows["sku"].notna()]
    units = defaultdict(set)
    for sku, unit in eligible[["sku", "unit"]].itertuples(index=False, name=None):
        units[sku].add(_unit_key(unit))
    unlinked_rows = int((sales_rows["sku"].isna() & sales_rows["use_for_revenue"]).sum())

    branches = set(sales.branches)
    for file in (stock, terms):
        if file:
            branches.update(file.branches)
    if declared_branch.strip():
        branches.add(declared_branch.strip())
    branch = next(iter(branches)) if len(branches) == 1 else None
    branch_conflict = len(branches) > 1
    if branch_conflict:
        issues.append(_issue("Đối chiếu", "Các file có nhiều chi nhánh hoặc chi nhánh không khớp."))
    elif (stock or terms) and not branch:
        issues.append(_issue("Đối chiếu", "Chưa có thông tin để xác nhận chi nhánh."))

    dates = (stock.dates.copy() if stock else set())
    if stock and declared_date:
        dates.add(declared_date)
    stock_date = next(iter(dates)) if len(dates) == 1 else None
    sales_through = sales.sales_coverage_end or sales_rows["date"].max()
    dates_ok = bool(stock_date and stock_matches_sales_cutoff(stock_date, sales_through))
    if stock and not dates_ok:
        issues.append(_issue(stock.name, "Ngày chốt tồn phải cùng ngày hoặc liền sau ngày dữ liệu bán bao phủ."))

    matched = {"stock": {}, "terms": {}}
    for kind, file, label in (("stock", stock, "tồn kho"), ("terms", terms, "điều kiện nhập")):
        if file is None:
            continue
        rejected = {issue["Mã hàng"] for issue in file.issues}
        for sku in sorted(units):
            record = file.records.get(sku)
            if record is None:
                if sku not in rejected:
                    issues.append(_issue(file.name, f"Chưa có dòng {label} cho mã bán hàng.", sku=sku))
                continue
            known_units = units[sku] - {"—"}
            if _unit_key(record["unit"]) not in known_units:
                message = "Lịch sử bán chưa có ĐVT để đối chiếu." if not known_units else "ĐVT chưa khớp với lịch sử bán."
                issues.append(_issue(file.name, message, record["row"], sku))
                continue
            matched[kind][sku] = record
        for sku in sorted(file.records.keys() - units.keys()):
            issues.append(_issue(file.name, "Mã chưa xuất hiện trong lịch sử bán.", file.records[sku]["row"], sku))

    stock_values = {sku: row["stock"] for sku, row in matched["stock"].items()} if dates_ok and not branch_conflict else {}
    ready = set()
    for sku in sorted(stock_values.keys() & matched["terms"].keys()):
        stock_row = matched["stock"][sku]
        terms_row = matched["terms"][sku]
        if _unit_key(stock_row["unit"]) == _unit_key(terms_row["unit"]):
            ready.add(sku)
        else:
            issues.append(_issue(terms.name, "ĐVT điều kiện nhập khác ĐVT tồn kho.", terms_row["row"], sku))
    return InputReconciliation(
        ready, stock_values, unlinked_rows, branch, stock_date, issues,
        matched_terms=matched["terms"] if not branch_conflict else {},
        matched_stock={sku: matched["stock"][sku] for sku in stock_values},
    )
