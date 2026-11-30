"""Safe, order-independent, tenant/branch-scoped sales merge and deduplication engine."""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
from dataclasses import dataclass, field
import io
import math
import re
from typing import Any, Literal
import unicodedata

import numpy as np
import openpyxl

from src.analytics import forecast_unit_key
from src.cleaner import (
    _clean_str,
    _inventory_branch_key,
    _match_canonical_column,
    _norm_invoice_id,
    _parse_date,
    build_forecast_demand_target,
    is_cancelled_row,
    is_return_row,
    parse_number,
)
from src.config import EXCLUDED_NAME_PATTERNS
from src.spreadsheet_security import sanitize_spreadsheet_cell

CANONICAL_MERGED_HEADERS: tuple[str, ...] = (
    "Ngày bán",
    "Mã hóa đơn",
    "Mã hàng",
    "Tên hàng",
    "ĐVT",
    "Số lượng",
    "Thành tiền",
    "Giá vốn",
    "Đơn giá",
    "Chi nhánh",
    "Mã giao dịch",
    "Chiết khấu",
    "Chiết khấu (%)",
    "Thuế VAT",
    "Trạng thái",
    "Loại giao dịch",
)

_TEXT_HEADER_SET: set[str] = {
    "Mã hóa đơn",
    "Mã hàng",
    "Tên hàng",
    "ĐVT",
    "Chi nhánh",
    "Mã giao dịch",
    "Trạng thái",
    "Loại giao dịch",
    "Nhà cung cấp",
}


def xlsx_bytes_to_sanitized_csv_bytes(xlsx_bytes: bytes) -> bytes:
    """Convert normalized canonical .xlsx bytes to UTF-8-SIG CSV with formula-injection protection."""
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), data_only=True, read_only=True)
    try:
        preferred = ("01_transactions_clean", "Lich_su_ban_hang", "Ton_kho", "Dieu_kien_nhap")
        sheet_name = next((s for s in preferred if s in wb.sheetnames), wb.sheetnames[0])
        ws = wb[sheet_name]
        rows = list(ws.iter_rows(values_only=True))
    finally:
        wb.close()

    if not rows:
        return b""

    headers = [str(c if c is not None else "") for c in rows[0]]
    preserve_flags = [h not in _TEXT_HEADER_SET for h in headers]

    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(
        [sanitize_spreadsheet_cell(h, preserve_numbers=False) for h in headers]
    )
    for row in rows[1:]:
        safe_row = []
        for idx in range(len(headers)):
            val = row[idx] if idx < len(row) else None
            if val is None:
                safe_row.append("")
            else:
                safe_val = sanitize_spreadsheet_cell(val, preserve_numbers=preserve_flags[idx])
                safe_row.append("" if safe_val is None else safe_val)
        writer.writerow(safe_row)

    return out.getvalue().encode("utf-8-sig")


def _norm_token(text: str | None) -> str:
    if not text:
        return ""
    cleaned = unicodedata.normalize("NFC", str(text)).casefold()
    return re.sub(r"\s+", " ", cleaned).strip()


def _source_family(pos_source: str | None) -> str:
    norm = _norm_token(pos_source)
    if not norm or norm in {"standard", "other", "excel"}:
        return "excel"
    return norm


@dataclass(frozen=True)
class MergeIdentityScope:
    """Explicit tenant, branch, and POS source scope bounding merge identity."""

    store_id: int
    branch: str
    pos_source: str

    @property
    def branch_norm(self) -> str:
        return _inventory_branch_key(self.branch or "")

    @property
    def pos_source_norm(self) -> str:
        return _source_family(self.pos_source)


@dataclass
class MergeConflict:
    """Structured blocking error or non-blocking warning detected during merge."""

    code: str
    severity: Literal["blocking", "warning"]
    message: str
    invoice_id: str | None = None
    sku: str | None = None
    detail: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
            "invoice_id": self.invoice_id,
            "sku": self.sku,
            "detail": dict(self.detail),
        }


@dataclass
class CanonicalSalesLine:
    """Normalized representation of a single sales, return, or cancelled line item."""

    date: str | None
    invoice_id: str | None
    transaction_id: str | None
    branch: str | None
    sku: str | None
    sku_norm: str | None
    product_name: str
    unit: str | None
    unit_norm: str
    quantity: float
    unit_price: float
    revenue: float
    unit_cost: float | None
    discount: float | None
    discount_pct: float | None
    tax: float | None
    status: str | None
    tx_type: str | None
    is_cancelled: bool
    is_return: bool

    @property
    def branch_norm(self) -> str:
        return _inventory_branch_key(self.branch or "")

    @property
    def invoice_id_norm(self) -> str:
        return _norm_token(self.invoice_id)

    @property
    def bucket_key(self) -> tuple[str, str, bool]:
        return (self.sku_norm or "", self.unit_norm, self.is_return)

    def content_signature(self) -> tuple[Any, ...]:
        """Order-independent canonical signature of line semantics (excludes filename & row order)."""
        return (
            self.date or "",
            self.branch_norm,
            self.invoice_id_norm,
            self.sku_norm or "",
            self.unit_norm,
            round(float(self.quantity), 6),
            round(float(self.unit_price), 4) if math.isfinite(self.unit_price) else None,
            round(float(self.revenue), 4) if math.isfinite(self.revenue) else None,
            round(float(self.unit_cost), 6) if (self.unit_cost is not None and math.isfinite(self.unit_cost)) else None,
            round(float(self.discount), 4) if (self.discount is not None and math.isfinite(self.discount)) else None,
            round(float(self.discount_pct), 4) if (self.discount_pct is not None and math.isfinite(self.discount_pct)) else None,
            round(float(self.tax), 4) if (self.tax is not None and math.isfinite(self.tax)) else None,
            bool(self.is_cancelled),
            bool(self.is_return),
        )

    def full_digest_signature(self) -> tuple[Any, ...]:
        return (
            _norm_token(self.transaction_id),
            *self.content_signature(),
        )

    def as_cancelled_copy(self, cancelled_status: str | None = None) -> "CanonicalSalesLine":
        return CanonicalSalesLine(
            date=self.date,
            invoice_id=self.invoice_id,
            transaction_id=self.transaction_id,
            branch=self.branch,
            sku=self.sku,
            sku_norm=self.sku_norm,
            product_name=self.product_name,
            unit=self.unit,
            unit_norm=self.unit_norm,
            quantity=self.quantity,
            unit_price=self.unit_price,
            revenue=self.revenue,
            unit_cost=self.unit_cost,
            discount=self.discount,
            discount_pct=self.discount_pct,
            tax=self.tax,
            status=cancelled_status or "Đã hủy",
            tx_type=self.tx_type,
            is_cancelled=True,
            is_return=self.is_return,
        )


@dataclass
class SalesMergeResult:
    """Output of order-independent sales dataset reconciliation + accounting metrics."""

    merged_xlsx_bytes: bytes
    import_mode: Literal["merge_history", "replace_all"]
    scope: MergeIdentityScope
    exact_file_duplicate: bool
    new_invoice_count: int
    new_row_count: int
    duplicate_unchanged_rows: int
    updated_invoice_count: int
    updated_row_count: int
    cancelled_existing_invoices: int
    cancelled_new_ignored: int
    duplicate_cancelled_ignored: int
    return_rows_added: int
    duplicate_return_rows_skipped: int
    preserved_partial_invoice_lines: int
    partial_invoice_export_detected: bool
    unidentifiable_rows_count: int
    overlap_date_min: str | None
    overlap_date_max: str | None
    merged_date_min: str | None
    merged_date_max: str | None
    conflicts: list[MergeConflict] = field(default_factory=list)
    accounting: dict[str, Any] = field(default_factory=dict)

    @property
    def blocking_conflicts(self) -> list[MergeConflict]:
        return [c for c in self.conflicts if c.severity == "blocking"]

    @property
    def warnings(self) -> list[str]:
        return [c.message for c in self.conflicts if c.severity == "warning"]

    def to_summary_dict(self) -> dict[str, Any]:
        return {
            "import_mode": self.import_mode,
            "pos_source": self.scope.pos_source,
            "branch": self.scope.branch,
            "exact_file_duplicate": self.exact_file_duplicate,
            "new_invoice_count": self.new_invoice_count,
            "new_row_count": self.new_row_count,
            "duplicate_unchanged_rows": self.duplicate_unchanged_rows,
            "updated_invoice_count": self.updated_invoice_count,
            "updated_row_count": self.updated_row_count,
            "cancelled_existing_invoices": self.cancelled_existing_invoices,
            "cancelled_new_ignored": self.cancelled_new_ignored,
            "duplicate_cancelled_ignored": self.duplicate_cancelled_ignored,
            "return_rows_added": self.return_rows_added,
            "duplicate_return_rows_skipped": self.duplicate_return_rows_skipped,
            "preserved_partial_invoice_lines": self.preserved_partial_invoice_lines,
            "partial_invoice_export_detected": self.partial_invoice_export_detected,
            "unidentifiable_rows_count": self.unidentifiable_rows_count,
            "overlap_date_min": self.overlap_date_min,
            "overlap_date_max": self.overlap_date_max,
            "merged_date_min": self.merged_date_min,
            "merged_date_max": self.merged_date_max,
            "conflicts": [c.to_dict() for c in self.conflicts],
            "accounting": dict(self.accounting),
        }


def _safe_float_or_none(val: Any) -> float | None:
    num, _ = parse_number(val, locale="auto")
    if isinstance(num, float) and math.isnan(num):
        return None
    if not math.isfinite(float(num)):
        return None
    return float(num)


def _iter_canonical_rows(raw_bytes: bytes) -> list[list[Any]]:
    """Read rows from either canonical .xlsx or canonical UTF-8/CP1258 .csv bytes."""
    if raw_bytes.startswith(b"PK"):
        wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), data_only=True, read_only=True)
        try:
            preferred = ("01_transactions_clean", "Lich_su_ban_hang")
            sheet_name = next((s for s in preferred if s in wb.sheetnames), wb.sheetnames[0])
            ws = wb[sheet_name]
            return [list(r) for r in ws.iter_rows(values_only=True)]
        finally:
            wb.close()

    text: str | None = None
    for enc in ("utf-8-sig", "utf-8", "cp1258", "latin1"):
        try:
            text = raw_bytes.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if not text:
        return []
    sample = "\n".join(line for line in io.StringIO(text) if line.strip())
    head_lines = sample.splitlines()[:10]
    comma_hits = sum(line.count(",") for line in head_lines)
    semi_hits = sum(line.count(";") for line in head_lines)
    delim = ";" if semi_hits > comma_hits else ","
    return [list(r) for r in csv.reader(io.StringIO(text), delimiter=delim)]


def _parse_canonical_sales_lines(raw_bytes: bytes) -> list[CanonicalSalesLine]:
    """Parse a normalized canonical .xlsx or .csv dataset into CanonicalSalesLine items."""
    rows = _iter_canonical_rows(raw_bytes)
    header_map: dict[str, int] | None = None
    lines: list[CanonicalSalesLine] = []

    for row in rows:
        if header_map is None:
            raw_headers = [_clean_str(c) or "" for c in row]
            mapped: dict[str, int] = {}
            for idx, h in enumerate(raw_headers):
                if not h:
                    continue
                canon = _match_canonical_column(h)
                if canon and canon not in mapped:
                    mapped[canon] = idx
            if "quantity" in mapped and ("product_name" in mapped or "sku" in mapped):
                header_map = mapped
            continue

        def _get(key: str) -> Any:
            col_idx = header_map.get(key)
            return row[col_idx] if (col_idx is not None and col_idx < len(row)) else None

        pname = _clean_str(_get("product_name"))
        sku = _clean_str(_get("sku"))
        qty = _safe_float_or_none(_get("quantity"))
        if (not pname and not sku) or qty is None:
            continue
        if pname and any(pat in pname.lower() for pat in EXCLUDED_NAME_PATTERNS):
            continue

        dt = _parse_date(_get("date"))
        inv_id = _norm_invoice_id(_get("invoice_id"))
        tx_id = _norm_invoice_id(_get("transaction_id"))
        branch = _clean_str(_get("branch"))
        unit = _clean_str(_get("unit"))
        unit_norm = forecast_unit_key(unit)
        price = _safe_float_or_none(_get("unit_price"))
        rev = _safe_float_or_none(_get("revenue"))
        cost = _safe_float_or_none(_get("unit_cost"))
        discount = _safe_float_or_none(_get("discount"))
        discount_pct = _safe_float_or_none(_get("discount_pct"))
        tax = _safe_float_or_none(_get("tax"))
        status = _clean_str(_get("status"))
        tx_type = _clean_str(_get("tx_type"))

        if rev is None and price is not None:
            rev = price * qty
        if price is None and rev is not None and qty != 0:
            price = abs(rev) / abs(qty)

        eff_price = float(price) if price is not None else 0.0
        eff_rev = float(rev) if rev is not None else 0.0
        cancelled = is_cancelled_row(status, tx_type)
        is_ret = is_return_row(status, tx_type, qty, eff_rev)

        lines.append(
            CanonicalSalesLine(
                date=dt,
                invoice_id=inv_id,
                transaction_id=tx_id,
                branch=branch,
                sku=sku,
                sku_norm=sku.lower() if sku else None,
                product_name=pname or (sku or ""),
                unit=unit,
                unit_norm=unit_norm,
                quantity=float(qty),
                unit_price=eff_price,
                revenue=eff_rev,
                unit_cost=cost,
                discount=discount,
                discount_pct=discount_pct,
                tax=tax,
                status=status,
                tx_type=tx_type,
                is_cancelled=cancelled,
                is_return=is_ret,
            )
        )
    return lines


def _serialize_merged_lines_to_xlsx(lines: list[CanonicalSalesLine]) -> bytes:
    """Serialize canonical sales lines deterministically with formula-injection protection."""
    ordered = sorted(
        lines,
        key=lambda ln: (
            ln.date or "9999-99-99",
            ln.branch_norm,
            ln.invoice_id_norm,
            ln.sku_norm or "",
            ln.unit_norm,
            1 if ln.is_return else 0,
            1 if ln.is_cancelled else 0,
            _norm_token(ln.transaction_id),
            round(ln.quantity, 6),
            round(ln.revenue, 4),
        ),
    )

    wb = openpyxl.Workbook()
    try:
        ws = wb.active
        ws.title = "Lich_su_ban_hang"
        ws.append(list(CANONICAL_MERGED_HEADERS))

        for ln in ordered:
            raw_vals = [
                ln.date,
                ln.invoice_id,
                ln.sku,
                ln.product_name,
                ln.unit,
                ln.quantity,
                ln.revenue,
                ln.unit_cost,
                ln.unit_price,
                ln.branch,
                ln.transaction_id,
                ln.discount,
                ln.discount_pct,
                ln.tax,
                ln.status,
                ln.tx_type,
            ]
            sanitized = [
                sanitize_spreadsheet_cell(val, preserve_numbers=(hdr not in _TEXT_HEADER_SET))
                for hdr, val in zip(CANONICAL_MERGED_HEADERS, raw_vals)
            ]
            ws.append(sanitized)

        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()
    finally:
        wb.close()


def _compute_lines_accounting(lines: list[CanonicalSalesLine]) -> dict[str, Any]:
    """Compute unclamped gross, return, net sales, and separate forecast target from lines."""
    gross_qty = 0.0
    returned_qty = 0.0
    gross_rev = 0.0
    return_amt = 0.0
    cancelled_count = 0
    return_count = 0

    by_sku: dict[str, dict[str, Any]] = {}
    by_sku_date: dict[tuple[str, str], dict[str, Any]] = {}

    for ln in lines:
        if ln.is_cancelled:
            cancelled_count += 1
            continue
        sku_k = ln.sku_norm or ""
        dt_k = ln.date or ""

        if ln.is_return:
            if ln.quantity == 0 or not dt_k or not sku_k:
                continue
            return_count += 1
            rq = abs(float(ln.quantity))
            ra = abs(float(ln.revenue)) if ln.revenue != 0 else rq * abs(float(ln.unit_price))
            returned_qty += rq
            return_amt += ra
            s_entry = by_sku.setdefault(
                sku_k,
                {
                    "sku": ln.sku or "",
                    "sku_norm": sku_k,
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
            d_entry = by_sku_date.setdefault(
                (dt_k, sku_k),
                {
                    "date": dt_k,
                    "sku": ln.sku or "",
                    "sku_norm": sku_k,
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
        elif ln.quantity > 0 and ln.revenue > 0 and dt_k:
            q = float(ln.quantity)
            rev = float(ln.revenue)
            gross_qty += q
            gross_rev += rev
            if sku_k:
                s_entry = by_sku.setdefault(
                    sku_k,
                    {
                        "sku": ln.sku or "",
                        "sku_norm": sku_k,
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
                d_entry = by_sku_date.setdefault(
                    (dt_k, sku_k),
                    {
                        "date": dt_k,
                        "sku": ln.sku or "",
                        "sku_norm": sku_k,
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

    for entry in by_sku.values():
        entry["net_sales_qty"] = round(entry["gross_sales_qty"] - entry["returned_qty"], 6)
        entry["net_revenue"] = round(entry["gross_revenue"] - entry["return_amount"], 2)
        entry["forecast_target_qty"] = build_forecast_demand_target(
            entry["gross_sales_qty"],
            entry["returned_qty"],
            policy="net_non_negative",
        )

    for entry in by_sku_date.values():
        entry["net_sales_qty"] = round(entry["gross_sales_qty"] - entry["returned_qty"], 6)
        entry["net_revenue"] = round(entry["gross_revenue"] - entry["return_amount"], 2)

    return {
        "totals": {
            "gross_sales_qty": round(gross_qty, 6),
            "returned_qty": round(returned_qty, 6),
            "net_sales_qty": round(gross_qty - returned_qty, 6),
            "gross_revenue": round(gross_rev, 2),
            "return_amount": round(return_amt, 2),
            "net_revenue": round(gross_rev - return_amt, 2),
            "return_row_count": return_count,
            "cancelled_row_count": cancelled_count,
        },
        "by_sku": by_sku,
        "by_sku_date": [by_sku_date[k] for k in sorted(by_sku_date)],
    }


def _verify_transaction_ids(
    old_lines: list[CanonicalSalesLine],
    new_lines: list[CanonicalSalesLine],
) -> tuple[bool, list[MergeConflict]]:
    """Verify transaction_id is complete and internally unique across both files before trusting it."""
    conflicts: list[MergeConflict] = []
    any_old_tx = any(bool(ln.transaction_id) for ln in old_lines)
    any_new_tx = any(bool(ln.transaction_id) for ln in new_lines)
    if not (any_old_tx or any_new_tx):
        return False, conflicts

    all_old_have = bool(old_lines) and all(bool(ln.transaction_id) for ln in old_lines)
    all_new_have = bool(new_lines) and all(bool(ln.transaction_id) for ln in new_lines)
    if not (all_old_have and all_new_have):
        conflicts.append(
            MergeConflict(
                code="UNVERIFIED_TRANSACTION_ID",
                severity="warning",
                message="Cột Mã giao dịch không đầy đủ ở tất cả các dòng — hệ thống tự động chuyển sang đối chiếu theo hóa đơn và mặt hàng.",
            )
        )
        return False, conflicts

    def _has_internal_duplicates(lines: list[CanonicalSalesLine]) -> bool:
        seen: dict[tuple[str, str], tuple[Any, ...]] = {}
        for ln in lines:
            key = (ln.branch_norm, _norm_token(ln.transaction_id))
            sig = ln.content_signature()
            if key in seen:
                return True
            seen[key] = sig
        return False

    if _has_internal_duplicates(old_lines) or _has_internal_duplicates(new_lines):
        conflicts.append(
            MergeConflict(
                code="UNVERIFIED_TRANSACTION_ID",
                severity="warning",
                message="Phát hiện Mã giao dịch bị lặp trong cùng tệp — không dùng làm khóa duy nhất để tránh ghi đè nhầm.",
            )
        )
        return False, conflicts

    return True, conflicts


def _detect_effective_branch(lines: list[CanonicalSalesLine], declared_branch: str | None) -> tuple[str, list[str]]:
    """Return effective display branch name and sorted distinct branches found in lines."""
    distinct_by_norm: dict[str, str] = {}
    for ln in lines:
        if ln.branch and ln.branch_norm not in distinct_by_norm:
            distinct_by_norm[ln.branch_norm] = ln.branch
    declared = (declared_branch or "").strip()
    if declared:
        return declared, list(distinct_by_norm.values())
    if len(distinct_by_norm) == 1:
        return next(iter(distinct_by_norm.values())), list(distinct_by_norm.values())
    return "", list(distinct_by_norm.values())


def merge_sales_datasets(
    *,
    prev_sales_bytes: bytes | None,
    new_sales_bytes: bytes,
    store_id: int,
    new_pos_source: str,
    new_branch: str = "",
    prev_pos_source: str | None = None,
    prev_branch: str | None = None,
    prev_is_demo: bool = False,
    import_mode: Literal["merge_history", "replace_all"] = "merge_history",
    confirm_branch_switch: bool = False,
    confirm_source_switch: bool = False,
    allow_full_invoice_replacement: bool = False,
) -> SalesMergeResult:
    """Merge a normalized new sales workbook with active history while enforcing Section 9.1 rules."""
    new_lines = _parse_canonical_sales_lines(new_sales_bytes)
    eff_new_branch, new_file_branches = _detect_effective_branch(new_lines, new_branch)
    scope = MergeIdentityScope(store_id=store_id, branch=eff_new_branch, pos_source=new_pos_source)

    conflicts: list[MergeConflict] = []

    # Check internal declared vs file branch consistency on new upload.
    if new_branch.strip() and new_file_branches:
        decl_norm = _inventory_branch_key(new_branch)
        mismatched = [b for b in new_file_branches if _inventory_branch_key(b) != decl_norm]
        if mismatched:
            conflicts.append(
                MergeConflict(
                    code="BRANCH_MISMATCH_CONFIRMATION_REQUIRED",
                    severity="blocking",
                    message=(
                        f"File bán hàng chứa chi nhánh '{mismatched[0]}', khác với chi nhánh '{new_branch.strip()}' đã chọn."
                    ),
                    detail={"declared_branch": new_branch.strip(), "file_branches": new_file_branches},
                )
            )

    # Demo isolation or initial upload: zero mixing with prior demo data.
    if prev_is_demo or prev_sales_bytes is None:
        return _finalize_single_source_result(
            lines=new_lines,
            import_mode=import_mode,
            scope=scope,
            conflicts=conflicts,
        )

    old_lines = _parse_canonical_sales_lines(prev_sales_bytes)
    eff_old_branch, _ = _detect_effective_branch(old_lines, prev_branch)

    # Cross-source protection (e.g. Sapo -> MISA or KiotViet -> Excel).
    if prev_pos_source and _source_family(prev_pos_source) != _source_family(new_pos_source):
        if import_mode == "merge_history":
            conflicts.append(
                MergeConflict(
                    code="CROSS_SOURCE_MERGE_BLOCKED",
                    severity="blocking",
                    message=(
                        f"Không thể tự động gộp dữ liệu từ nguồn '{new_pos_source}' vào dữ liệu đang dùng từ nguồn '{prev_pos_source}'. "
                        "Vui lòng xác nhận chuyển nguồn và thay thế dữ liệu nếu bạn muốn đổi phần mềm nguồn."
                    ),
                    detail={"prev_pos_source": prev_pos_source, "new_pos_source": new_pos_source},
                )
            )
        elif not confirm_source_switch:
            conflicts.append(
                MergeConflict(
                    code="SOURCE_SWITCH_CONFIRMATION_REQUIRED",
                    severity="blocking",
                    message=(
                        f"Chuyển nguồn dữ liệu từ '{prev_pos_source}' sang '{new_pos_source}' cần bạn xác nhận thay thế dữ liệu hiện tại."
                    ),
                    detail={"prev_pos_source": prev_pos_source, "new_pos_source": new_pos_source},
                )
            )

    # Branch isolation protection: never auto-replace or cross-merge different branches.
    if eff_old_branch and eff_new_branch and _inventory_branch_key(eff_old_branch) != _inventory_branch_key(eff_new_branch):
        if import_mode == "merge_history" or not confirm_branch_switch:
            conflicts.append(
                MergeConflict(
                    code="BRANCH_MISMATCH_CONFIRMATION_REQUIRED",
                    severity="blocking",
                    message=(
                        f"Dữ liệu mới thuộc chi nhánh '{eff_new_branch}', khác với chi nhánh '{eff_old_branch}' đang hoạt động. "
                        "Hệ thống không tự động gộp hoặc thay thế nếu chưa có xác nhận chuyển chi nhánh."
                    ),
                    detail={"prev_branch": eff_old_branch, "new_branch": eff_new_branch},
                )
            )

    if any(c.severity == "blocking" for c in conflicts):
        return _finalize_single_source_result(
            lines=old_lines,
            import_mode=import_mode,
            scope=scope,
            conflicts=conflicts,
            already_blocked=True,
        )

    if import_mode == "replace_all":
        return _finalize_single_source_result(
            lines=new_lines,
            import_mode="replace_all",
            scope=scope,
            conflicts=conflicts,
        )

    return _merge_order_independent(
        old_lines=old_lines,
        new_lines=new_lines,
        scope=scope,
        initial_conflicts=conflicts,
        allow_full_invoice_replacement=allow_full_invoice_replacement,
    )


def _finalize_single_source_result(
    *,
    lines: list[CanonicalSalesLine],
    import_mode: Literal["merge_history", "replace_all"],
    scope: MergeIdentityScope,
    conflicts: list[MergeConflict],
    already_blocked: bool = False,
) -> SalesMergeResult:
    if already_blocked:
        merged_bytes = _serialize_merged_lines_to_xlsx(lines)
        dates = sorted({ln.date for ln in lines if ln.date})
        return SalesMergeResult(
            merged_xlsx_bytes=merged_bytes,
            import_mode=import_mode,
            scope=scope,
            exact_file_duplicate=False,
            new_invoice_count=0,
            new_row_count=0,
            duplicate_unchanged_rows=0,
            updated_invoice_count=0,
            updated_row_count=0,
            cancelled_existing_invoices=0,
            cancelled_new_ignored=0,
            duplicate_cancelled_ignored=0,
            return_rows_added=0,
            duplicate_return_rows_skipped=0,
            preserved_partial_invoice_lines=0,
            partial_invoice_export_detected=False,
            unidentifiable_rows_count=0,
            overlap_date_min=None,
            overlap_date_max=None,
            merged_date_min=dates[0] if dates else None,
            merged_date_max=dates[-1] if dates else None,
            conflicts=conflicts,
            accounting=_compute_lines_accounting(lines),
        )

    tx_verified, tx_conflicts = _verify_transaction_ids([], lines)
    all_conflicts = [*conflicts, *tx_conflicts]

    kept_lines: list[CanonicalSalesLine] = []
    seen_tx: dict[tuple[str, str], CanonicalSalesLine] = {}
    dup_skipped = 0
    dup_ret_skipped = 0
    dup_can_ignored = 0
    ret_added = 0
    can_ignored = 0
    active_added = 0
    inv_set: set[tuple[str, str]] = set()

    for ln in lines:
        if tx_verified and ln.transaction_id:
            tx_key = (ln.branch_norm, _norm_token(ln.transaction_id))
            if tx_key in seen_tx:
                if ln.is_cancelled:
                    dup_can_ignored += 1
                elif ln.is_return:
                    dup_ret_skipped += 1
                else:
                    dup_skipped += 1
                continue
            seen_tx[tx_key] = ln
        kept_lines.append(ln)
        if ln.is_cancelled:
            can_ignored += 1
        elif ln.is_return:
            ret_added += 1
        else:
            active_added += 1
            if ln.invoice_id:
                inv_set.add((ln.branch_norm, ln.invoice_id_norm))

    merged_bytes = _serialize_merged_lines_to_xlsx(kept_lines)
    dates = sorted({ln.date for ln in kept_lines if ln.date})
    return SalesMergeResult(
        merged_xlsx_bytes=merged_bytes,
        import_mode=import_mode,
        scope=scope,
        exact_file_duplicate=False,
        new_invoice_count=len(inv_set),
        new_row_count=active_added,
        duplicate_unchanged_rows=dup_skipped,
        updated_invoice_count=0,
        updated_row_count=0,
        cancelled_existing_invoices=0,
        cancelled_new_ignored=can_ignored,
        duplicate_cancelled_ignored=dup_can_ignored,
        return_rows_added=ret_added,
        duplicate_return_rows_skipped=dup_ret_skipped,
        preserved_partial_invoice_lines=0,
        partial_invoice_export_detected=False,
        unidentifiable_rows_count=0,
        overlap_date_min=None,
        overlap_date_max=None,
        merged_date_min=dates[0] if dates else None,
        merged_date_max=dates[-1] if dates else None,
        conflicts=all_conflicts,
        accounting=_compute_lines_accounting(kept_lines),
    )


def _merge_order_independent(
    *,
    old_lines: list[CanonicalSalesLine],
    new_lines: list[CanonicalSalesLine],
    scope: MergeIdentityScope,
    initial_conflicts: list[MergeConflict],
    allow_full_invoice_replacement: bool,
) -> SalesMergeResult:
    conflicts = list(initial_conflicts)

    old_dates = sorted({ln.date for ln in old_lines if ln.date})
    new_dates = sorted({ln.date for ln in new_lines if ln.date})
    overlap_min: str | None = None
    overlap_max: str | None = None
    if old_dates and new_dates:
        ov_lo = max(old_dates[0], new_dates[0])
        ov_hi = min(old_dates[-1], new_dates[-1])
        if ov_lo <= ov_hi:
            overlap_min, overlap_max = ov_lo, ov_hi

    # Order-independent whole-dataset duplicate check.
    old_digest = Counter(ln.full_digest_signature() for ln in old_lines)
    new_digest = Counter(ln.full_digest_signature() for ln in new_lines)
    if old_lines and new_lines and old_digest == new_digest:
        dup_can = sum(1 for ln in new_lines if ln.is_cancelled)
        dup_ret = sum(1 for ln in new_lines if ln.is_return and not ln.is_cancelled)
        dup_act = len(new_lines) - dup_can - dup_ret
        merged_bytes = _serialize_merged_lines_to_xlsx(old_lines)
        return SalesMergeResult(
            merged_xlsx_bytes=merged_bytes,
            import_mode="merge_history",
            scope=scope,
            exact_file_duplicate=True,
            new_invoice_count=0,
            new_row_count=0,
            duplicate_unchanged_rows=dup_act,
            updated_invoice_count=0,
            updated_row_count=0,
            cancelled_existing_invoices=0,
            cancelled_new_ignored=0,
            duplicate_cancelled_ignored=dup_can,
            return_rows_added=0,
            duplicate_return_rows_skipped=dup_ret,
            preserved_partial_invoice_lines=0,
            partial_invoice_export_detected=False,
            unidentifiable_rows_count=0,
            overlap_date_min=overlap_min,
            overlap_date_max=overlap_max,
            merged_date_min=old_dates[0] if old_dates else None,
            merged_date_max=old_dates[-1] if old_dates else None,
            conflicts=conflicts,
            accounting=_compute_lines_accounting(old_lines),
        )

    tx_verified, tx_conflicts = _verify_transaction_ids(old_lines, new_lines)
    conflicts.extend(tx_conflicts)

    if tx_verified:
        return _merge_by_verified_transaction_id(
            old_lines=old_lines,
            new_lines=new_lines,
            scope=scope,
            conflicts=conflicts,
            overlap_min=overlap_min,
            overlap_max=overlap_max,
        )

    return _merge_by_invoice_multiset(
        old_lines=old_lines,
        new_lines=new_lines,
        scope=scope,
        conflicts=conflicts,
        old_dates=old_dates,
        overlap_min=overlap_min,
        overlap_max=overlap_max,
        allow_full_invoice_replacement=allow_full_invoice_replacement,
    )


def _merge_by_verified_transaction_id(
    *,
    old_lines: list[CanonicalSalesLine],
    new_lines: list[CanonicalSalesLine],
    scope: MergeIdentityScope,
    conflicts: list[MergeConflict],
    overlap_min: str | None,
    overlap_max: str | None,
) -> SalesMergeResult:
    by_tx: dict[tuple[str, str], CanonicalSalesLine] = {}
    for ln in old_lines:
        by_tx[(ln.branch_norm, _norm_token(ln.transaction_id))] = ln

    new_inv_ids: set[tuple[str, str]] = set()
    updated_inv_ids: set[tuple[str, str]] = set()
    cancelled_existing_inv_ids: set[tuple[str, str]] = set()
    new_row_count = 0
    dup_unchanged = 0
    updated_row_count = 0
    cancelled_new_ignored = 0
    dup_cancelled_ignored = 0
    return_rows_added = 0
    dup_return_skipped = 0

    for ln in new_lines:
        tx_key = (ln.branch_norm, _norm_token(ln.transaction_id))
        old_ln = by_tx.get(tx_key)
        if old_ln is None:
            by_tx[tx_key] = ln
            if ln.is_cancelled:
                cancelled_new_ignored += 1
            elif ln.is_return:
                return_rows_added += 1
            else:
                new_row_count += 1
                if ln.invoice_id:
                    new_inv_ids.add((ln.branch_norm, ln.invoice_id_norm))
            continue

        if old_ln.content_signature() == ln.content_signature():
            if ln.is_cancelled:
                dup_cancelled_ignored += 1
            elif ln.is_return:
                dup_return_skipped += 1
            else:
                dup_unchanged += 1
            continue

        if ln.is_cancelled:
            if old_ln.is_cancelled:
                dup_cancelled_ignored += 1
            else:
                by_tx[tx_key] = old_ln.as_cancelled_copy(ln.status)
                if ln.invoice_id:
                    cancelled_existing_inv_ids.add((ln.branch_norm, ln.invoice_id_norm))
            continue

        if old_ln.bucket_key == ln.bucket_key:
            by_tx[tx_key] = ln
            updated_row_count += 1
            if ln.invoice_id:
                updated_inv_ids.add((ln.branch_norm, ln.invoice_id_norm))
        else:
            # Mismatched product on same TX ID -> preserve old, raise conflict warning.
            conflicts.append(
                MergeConflict(
                    code="TX_ID_CONFLICT",
                    severity="warning",
                    message=(
                        f"Mã giao dịch '{ln.transaction_id}' bị thay đổi mặt hàng ({old_ln.sku} -> {ln.sku}) — đã giữ nguyên dòng cũ."
                    ),
                    invoice_id=ln.invoice_id,
                    sku=ln.sku,
                )
            )

    merged_lines = list(by_tx.values())
    dates = sorted({ln.date for ln in merged_lines if ln.date})
    return SalesMergeResult(
        merged_xlsx_bytes=_serialize_merged_lines_to_xlsx(merged_lines),
        import_mode="merge_history",
        scope=scope,
        exact_file_duplicate=False,
        new_invoice_count=len(new_inv_ids),
        new_row_count=new_row_count,
        duplicate_unchanged_rows=dup_unchanged,
        updated_invoice_count=len(updated_inv_ids),
        updated_row_count=updated_row_count,
        cancelled_existing_invoices=len(cancelled_existing_inv_ids),
        cancelled_new_ignored=cancelled_new_ignored,
        duplicate_cancelled_ignored=dup_cancelled_ignored,
        return_rows_added=return_rows_added,
        duplicate_return_rows_skipped=dup_return_skipped,
        preserved_partial_invoice_lines=0,
        partial_invoice_export_detected=False,
        unidentifiable_rows_count=0,
        overlap_date_min=overlap_min,
        overlap_date_max=overlap_max,
        merged_date_min=dates[0] if dates else None,
        merged_date_max=dates[-1] if dates else None,
        conflicts=conflicts,
        accounting=_compute_lines_accounting(merged_lines),
    )


def _merge_by_invoice_multiset(
    *,
    old_lines: list[CanonicalSalesLine],
    new_lines: list[CanonicalSalesLine],
    scope: MergeIdentityScope,
    conflicts: list[MergeConflict],
    old_dates: list[str],
    overlap_min: str | None,
    overlap_max: str | None,
    allow_full_invoice_replacement: bool,
) -> SalesMergeResult:
    old_by_inv: dict[tuple[str, str], list[CanonicalSalesLine]] = defaultdict(list)
    new_by_inv: dict[tuple[str, str], list[CanonicalSalesLine]] = defaultdict(list)
    old_no_inv: list[CanonicalSalesLine] = []
    new_no_inv: list[CanonicalSalesLine] = []

    for ln in old_lines:
        if ln.invoice_id:
            old_by_inv[(ln.branch_norm, ln.invoice_id_norm)].append(ln)
        else:
            old_no_inv.append(ln)

    for ln in new_lines:
        if ln.invoice_id:
            new_by_inv[(ln.branch_norm, ln.invoice_id_norm)].append(ln)
        else:
            new_no_inv.append(ln)

    merged_lines: list[CanonicalSalesLine] = []
    new_invoice_count = 0
    new_row_count = 0
    dup_unchanged = 0
    updated_inv_ids: set[tuple[str, str]] = set()
    updated_row_count = 0
    cancelled_existing_invoices = 0
    cancelled_new_ignored = 0
    dup_cancelled_ignored = 0
    return_rows_added = 0
    dup_return_skipped = 0
    preserved_partial_lines = 0
    partial_invoice_samples: list[str] = []
    ambiguous_conflict_samples: list[str] = []

    all_inv_keys = set(old_by_inv.keys()) | set(new_by_inv.keys())
    for inv_key in all_inv_keys:
        o_rows = old_by_inv.get(inv_key, [])
        n_rows = new_by_inv.get(inv_key, [])

        if o_rows and not n_rows:
            merged_lines.extend(o_rows)
            continue

        if n_rows and not o_rows:
            merged_lines.extend(n_rows)
            if all(r.is_cancelled for r in n_rows):
                cancelled_new_ignored += len(n_rows)
            else:
                has_active = False
                for r in n_rows:
                    if r.is_cancelled:
                        cancelled_new_ignored += 1
                    elif r.is_return:
                        return_rows_added += 1
                    else:
                        new_row_count += 1
                        has_active = True
                if has_active:
                    new_invoice_count += 1
            continue

        # Invoice exists in BOTH old and new:
        # Case 1: Full invoice cancellation marker in new file -> idempotently cancel old lines.
        if all(r.is_cancelled for r in n_rows):
            if all(r.is_cancelled for r in o_rows):
                merged_lines.extend(o_rows)
                dup_cancelled_ignored += len(n_rows)
            else:
                cancel_status = next((r.status for r in n_rows if r.status), "Đã hủy")
                merged_lines.extend(r.as_cancelled_copy(cancel_status) for r in o_rows)
                cancelled_existing_invoices += 1
            continue

        # Case 2: Active/return lines present in new -> reconcile per (sku_norm, unit_norm, is_return)
        # using order-independent multiset matching, NEVER dropping omitted SKUs on partial exports.
        old_buckets: dict[tuple[str, str, bool], list[CanonicalSalesLine]] = defaultdict(list)
        new_buckets: dict[tuple[str, str, bool], list[CanonicalSalesLine]] = defaultdict(list)
        for r in o_rows:
            old_buckets[r.bucket_key].append(r)
        for r in n_rows:
            new_buckets[r.bucket_key].append(r)

        inv_display = o_rows[0].invoice_id or n_rows[0].invoice_id or ""
        missing_in_new = [bk for bk in old_buckets if bk not in new_buckets]
        if missing_in_new and not allow_full_invoice_replacement:
            for bk in missing_in_new:
                preserved_rows = old_buckets[bk]
                merged_lines.extend(preserved_rows)
                preserved_partial_lines += len(preserved_rows)
            if inv_display and len(partial_invoice_samples) < 5:
                partial_invoice_samples.append(inv_display)
        elif missing_in_new and allow_full_invoice_replacement:
            # Explicit full-invoice replacement opted in: omitted lines replaced cleanly.
            pass

        for bk, n_list in new_buckets.items():
            o_list = old_buckets.get(bk, [])
            if not o_list:
                merged_lines.extend(n_list)
                for r in n_list:
                    if r.is_cancelled:
                        cancelled_new_ignored += 1
                    elif r.is_return:
                        return_rows_added += 1
                    else:
                        new_row_count += 1
                continue

            # Multiset exact signature matching (completely invariant to file row ordering!)
            n_sig_counts: dict[tuple[Any, ...], list[CanonicalSalesLine]] = defaultdict(list)
            for r in n_list:
                n_sig_counts[r.content_signature()].append(r)

            rem_old: list[CanonicalSalesLine] = []
            for o_r in o_list:
                sig = o_r.content_signature()
                if n_sig_counts.get(sig):
                    # Exact match (preserving identical duplicate lines up to min(old, new))
                    n_sig_counts[sig].pop()
                    merged_lines.append(o_r)
                    if o_r.is_cancelled:
                        dup_cancelled_ignored += 1
                    elif o_r.is_return:
                        dup_return_skipped += 1
                    else:
                        dup_unchanged += 1
                else:
                    rem_old.append(o_r)

            rem_new: list[CanonicalSalesLine] = []
            for leftover in n_sig_counts.values():
                rem_new.extend(leftover)

            if not rem_old and rem_new:
                merged_lines.extend(rem_new)
                for r in rem_new:
                    if r.is_cancelled:
                        cancelled_new_ignored += 1
                    elif r.is_return:
                        return_rows_added += 1
                    else:
                        new_row_count += 1
            elif rem_old and not rem_new:
                # Never drop valid old lines just because partial export omitted extra lines!
                merged_lines.extend(rem_old)
                preserved_partial_lines += len(rem_old)
            elif len(rem_old) == 1 and len(rem_new) == 1:
                o_single = rem_old[0]
                n_single = rem_new[0]
                if n_single.is_cancelled and not o_single.is_cancelled:
                    merged_lines.append(o_single.as_cancelled_copy(n_single.status))
                    cancelled_existing_invoices += 1
                elif n_single.is_cancelled and o_single.is_cancelled:
                    merged_lines.append(o_single)
                    dup_cancelled_ignored += 1
                else:
                    merged_lines.append(n_single)
                    updated_row_count += 1
                    updated_inv_ids.add(inv_key)
            elif rem_old and rem_new:
                # Multiple ambiguous edits on same (invoice, sku, unit) without transaction_id ->
                # preserve old lines untouched and report conflict instead of guessing.
                merged_lines.extend(rem_old)
                if inv_display and len(ambiguous_conflict_samples) < 5:
                    ambiguous_conflict_samples.append(f"{inv_display} ({rem_old[0].sku or ''})")

    # Bucket C: lines without invoice_id and without verified transaction_id.
    merged_lines.extend(old_no_inv)
    unidentifiable_overlap_rows = 0
    if new_no_inv:
        old_min_d = old_dates[0] if old_dates else None
        old_max_d = old_dates[-1] if old_dates else None
        for r in new_no_inv:
            merged_lines.append(r)
            if r.is_cancelled:
                cancelled_new_ignored += 1
            elif r.is_return:
                return_rows_added += 1
            else:
                new_row_count += 1
            if old_min_d and old_max_d and r.date and old_min_d <= r.date <= old_max_d:
                unidentifiable_overlap_rows += 1

    if preserved_partial_lines > 0 and partial_invoice_samples:
        sample_str = ", ".join(partial_invoice_samples)
        conflicts.append(
            MergeConflict(
                code="PARTIAL_INVOICE_PRESERVED",
                severity="warning",
                message=(
                    f"Phát hiện {preserved_partial_lines} dòng hàng trong hóa đơn cũ ({sample_str}) không xuất hiện ở file mới "
                    "(do xuất một phần/theo ngành hàng) — hệ thống đã giữ nguyên lịch sử hợp lệ thay vì xóa."
                ),
                detail={"preserved_lines": preserved_partial_lines, "sample_invoices": partial_invoice_samples},
            )
        )

    if ambiguous_conflict_samples:
        conflicts.append(
            MergeConflict(
                code="AMBIGUOUS_LINE_CONFLICT",
                severity="warning",
                message=(
                    f"Có {len(ambiguous_conflict_samples)} hóa đơn chứa nhiều dòng trùng mã hàng thay đổi đồng thời ({', '.join(ambiguous_conflict_samples)}) "
                    "nhưng thiếu Mã giao dịch — đã giữ nguyên dữ liệu cũ."
                ),
            )
        )

    if unidentifiable_overlap_rows > 0:
        conflicts.append(
            MergeConflict(
                code="UNIDENTIFIABLE_OVERLAP_CONFLICT",
                severity="warning",
                message=(
                    f"Phát hiện {unidentifiable_overlap_rows} dòng không có Mã hóa đơn/Mã giao dịch nằm trong khoảng ngày cũ "
                    f"({overlap_min or ''} đến {overlap_max or ''}) — không tự động xóa để tránh mất giao dịch giống nhau hợp lệ."
                ),
                detail={"unidentifiable_rows": unidentifiable_overlap_rows},
            )
        )

    dates = sorted({ln.date for ln in merged_lines if ln.date})
    return SalesMergeResult(
        merged_xlsx_bytes=_serialize_merged_lines_to_xlsx(merged_lines),
        import_mode="merge_history",
        scope=scope,
        exact_file_duplicate=False,
        new_invoice_count=new_invoice_count,
        new_row_count=new_row_count,
        duplicate_unchanged_rows=dup_unchanged,
        updated_invoice_count=len(updated_inv_ids),
        updated_row_count=updated_row_count,
        cancelled_existing_invoices=cancelled_existing_invoices,
        cancelled_new_ignored=cancelled_new_ignored,
        duplicate_cancelled_ignored=dup_cancelled_ignored,
        return_rows_added=return_rows_added,
        duplicate_return_rows_skipped=dup_return_skipped,
        preserved_partial_invoice_lines=preserved_partial_lines,
        partial_invoice_export_detected=bool(preserved_partial_lines > 0 and partial_invoice_samples),
        unidentifiable_rows_count=unidentifiable_overlap_rows,
        overlap_date_min=overlap_min,
        overlap_date_max=overlap_max,
        merged_date_min=dates[0] if dates else None,
        merged_date_max=dates[-1] if dates else None,
        conflicts=conflicts,
        accounting=_compute_lines_accounting(merged_lines),
    )
