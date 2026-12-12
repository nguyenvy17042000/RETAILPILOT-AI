"""Pure-Python adapter bridging FastAPI backend and untouched retailpilot_ai/src modules."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
import hashlib
import math
from typing import Any, Callable, Literal, TypeVar

import numpy as np
import pandas as pd

from src.analytics import (
    build_monthly_summary,
    build_overview_stats,
    build_sku_summary,
    detect_anomalies,
    forecast_unit_key,
)
from src.cleaner import CleanDataset, build_coverage_metadata, ingest_files
from src.forecasting import ForecastResult, run_forecasting_pipeline
from src.optimizer import SkuInputItem
from src.planning_inputs import (
    InputReconciliation,
    PlanningFile,
    read_planning_file,
    reconcile_planning_inputs,
    stock_matches_sales_cutoff,
)
from src.simulator import build_sku_items
from src.unit_normalizer import normalize_bundle_units


DEFAULT_SUPPLIER_LABEL = "Nhà cung cấp chung"
VALID_HORIZONS = frozenset(range(1, 91))
VALID_RISK_LEVELS = {"conservative", "expected", "optimistic"}
_BRANCH_CONFLICT_MSG = "Các file có nhiều chi nhánh hoặc chi nhánh không khớp."
_T = TypeVar("_T")


@dataclass
class AnalysisBundle:
    """Complete JSON-safe analysis result from uploading sales, stock, and optional terms files."""

    status: Literal["ready", "needs_fix", "failed"]
    data_sha256: str
    ready_skus: list[str]
    has_terms_file: bool
    inventory_confirmed: bool
    purchase_terms_confirmed: bool
    short_history_fallback: bool
    branch: str | None
    stock_date: str | None
    reconciliation_issues: list[dict]
    warnings: list[str]
    snapshot_dict: dict
    coverage_status: str = "insufficient"
    readiness_status: str = "insufficient"
    observed_sales_days: int = 0
    sales_coverage_start: str | None = None
    sales_coverage_end: str | None = None


def _json_safe(value: Any) -> Any:
    """Recursively convert pandas/numpy/date objects to strictly JSON-serializable Python values."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        fval = float(value)
        return None if not math.isfinite(fval) else fval
    if isinstance(value, (pd.Timestamp, datetime, date)):
        return value.date().isoformat() if isinstance(value, (pd.Timestamp, datetime)) else value.isoformat()
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, set):
        return [_json_safe(v) for v in sorted(value)]
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return value


def _compute_bundle_sha256(
    sales_file: tuple[str, bytes],
    stock_file: tuple[str, bytes],
    terms_file: tuple[str, bytes] | None,
) -> str:
    hasher = hashlib.sha256()
    for file_tuple in (sales_file, stock_file, terms_file):
        if file_tuple is None:
            continue
        fname, raw = file_tuple
        hasher.update(str(fname).encode("utf-8"))
        hasher.update(bytes(raw))
    return hasher.hexdigest()


def _sales_units_by_sku(sales_ds: CleanDataset) -> dict[str, set[str]]:
    df = sales_ds.clean_df
    eligible = df[df["use_for_sku"] & df["sku"].notna()]
    units: dict[str, set[str]] = defaultdict(set)
    for sku, unit in eligible[["sku", "unit"]].itertuples(index=False, name=None):
        units[str(sku)].add(forecast_unit_key(unit))
    return units


def _match_stock_records(
    sales_units: dict[str, set[str]],
    stock_pf: PlanningFile,
    rec: InputReconciliation,
    branch_conflict: bool,
) -> tuple[dict[str, dict], dict[str, float]]:
    """Retain unit-matched stock records even when stock_date drifts > 1 day from sales_through."""
    if branch_conflict:
        return {}, {}
    if rec.matched_stock:
        return dict(rec.matched_stock), {sku: float(val) for sku, val in rec.stock_values.items()}

    matched_stock: dict[str, dict] = {}
    stock_values: dict[str, float] = {}
    for sku, known_units in sales_units.items():
        record = stock_pf.records.get(sku)
        if record is None:
            continue
        eligible_units = known_units - {"—"}
        if forecast_unit_key(record.get("unit")) in eligible_units:
            matched_stock[sku] = record
            stock_values[sku] = float(record["stock"])
    return matched_stock, stock_values


def _synthesize_default_terms(
    sku_rows_by_sku: dict[str, dict],
    ready_skus: list[str],
) -> dict[str, dict]:
    """Build default purchase terms for 2-file uploads without a terms file."""
    terms: dict[str, dict] = {}
    for sku in ready_skus:
        row = sku_rows_by_sku[sku]
        ref_cost = row.get("ref_cost")
        total_qty = float(row.get("total_qty") or 0.0)
        total_rev = float(row.get("total_revenue") or 0.0)
        ref_price = float(row.get("ref_price") or 0.0)
        avg_unit_price = (total_rev / total_qty) if total_qty > 0 else ref_price
        price = (
            float(ref_cost)
            if (ref_cost is not None and math.isfinite(float(ref_cost)) and float(ref_cost) > 0)
            else round(0.75 * avg_unit_price, 2)
        )
        terms[sku] = {
            "unit": str(row.get("unit") or "Cái"),
            "price": price,
            "pack": 1,
            "minimum": 1,
            "supplier": "",
            "quote_date": None,
            "lead_days": None,
        }
    return terms


def _evaluate_stock_date(
    stock_pf: PlanningFile,
    stock_date: str | None,
    sales_through: str | None,
    branch_conflict: bool,
) -> tuple[bool, list[str]]:
    """Determine inventory confirmation status and plain-Vietnamese drift warnings."""
    if branch_conflict:
        return False, [
            "File bán hàng và file tồn kho khác chi nhánh — bạn kiểm tra lại để tránh nhầm số tồn."
        ]
    if stock_date and sales_through:
        if stock_matches_sales_cutoff(stock_date, sales_through):
            return True, []
        drift_days = abs((pd.Timestamp(stock_date) - pd.Timestamp(sales_through)).days)
        return False, [
            f"Ngày chốt tồn lệch {drift_days} ngày so với ngày bán gần nhất — bạn nhớ kiểm tra lại số tồn thực tế."
        ]
    if len(stock_pf.dates) > 1:
        return False, ["File tồn kho có nhiều ngày chốt tồn khác nhau — bạn nhớ kiểm tra lại số tồn thực tế."]
    return False, ["File tồn kho chưa có ngày chốt tồn — bạn nhớ kiểm tra lại số tồn thực tế."]


def _empty_snapshot(warnings: list[str]) -> dict:
    return _json_safe({
        "overview": {},
        "monthly_summary": [],
        "sku_summary": [],
        "forecast": {
            "target_period": None,
            "partial_reference_period": None,
            "complete_months": [],
            "ml_available": False,
            "status_message": "",
            "sku_forecasts": [],
            "tier_b_forecasts": [],
            "active_days": 1,
        },
        "stock_and_terms": {
            "ready_skus": [],
            "stock_values": {},
            "matched_stock": {},
            "matched_terms": {},
            "target_period": None,
            "has_partial": False,
        },
        "short_history_fallback": False,
        "sales_through": None,
        "stock_date": None,
        "branch": None,
        "inventory_confirmed": False,
        "purchase_terms_confirmed": False,
        "warnings": warnings,
        "coverage": {},
        "forecast_readiness": {
            "readiness_status": "insufficient",
            "readiness_label": "Chưa đủ dữ liệu bán hàng",
            "readiness_reason": "Chưa có dữ liệu hóa đơn hợp lệ để lập dự báo.",
            "complete_months_count": 0,
            "observed_sales_days": 0,
            "coverage_status": "insufficient",
            "sku_tier_counts": {},
            "by_sku": {},
        },
    })


def _failed_or_needs_fix_bundle(
    status: Literal["needs_fix", "failed"],
    sha256: str,
    has_terms_file: bool,
    warnings: list[str],
    issues: list[dict],
    branch: str | None = None,
    stock_date: str | None = None,
) -> AnalysisBundle:
    return AnalysisBundle(
        status=status,
        data_sha256=sha256,
        ready_skus=[],
        has_terms_file=has_terms_file,
        inventory_confirmed=False,
        purchase_terms_confirmed=False,
        short_history_fallback=False,
        branch=branch,
        stock_date=stock_date,
        reconciliation_issues=_json_safe(issues),
        warnings=list(warnings),
        snapshot_dict=_empty_snapshot(warnings),
    )


def _safe_parse_input(
    reader: Callable[[], _T],
    filename: str,
    file_label: str,
    sha256: str,
    has_terms: bool,
) -> tuple[_T | None, AnalysisBundle | None]:
    """Run a file parser and translate structural or binary read errors into an AnalysisBundle."""
    try:
        return reader(), None
    except ValueError as exc:
        msg = str(exc)
        return None, _failed_or_needs_fix_bundle(
            "needs_fix", sha256, has_terms, [msg], [{"File": filename, "Dòng": None, "Mã hàng": None, "Cần xử lý": msg}]
        )
    except Exception:
        msg = f"Không thể đọc {file_label} '{filename}'. Vui lòng kiểm tra lại định dạng tệp."
        return None, _failed_or_needs_fix_bundle(
            "failed", sha256, has_terms, [msg], [{"File": filename, "Dòng": None, "Mã hàng": None, "Cần xử lý": msg}]
        )


def evaluate_forecast_readiness(
    *,
    complete_months_count: int,
    observed_sales_days: int,
    coverage_status: str,
    ml_available: bool = False,
    sku_rows: list[dict] | None = None,
    fc_rows: list[dict] | None = None,
) -> dict[str, Any]:
    """Classify store and per-SKU forecast readiness in plain Vietnamese without technical jargon."""
    if observed_sales_days < 14 and (complete_months_count == 0 or coverage_status != "verified_complete"):
        readiness_status = "insufficient"
        readiness_label = "Chưa đủ lịch sử bán hàng"
        readiness_reason = (
            f"Cửa hàng mới có {observed_sales_days} ngày phát sinh hóa đơn "
            "(cần tối thiểu 14 ngày để ước tính nhanh đáng tin cậy)."
        )
    elif complete_months_count == 0:
        readiness_status = "short_history"
        readiness_label = "Ước tính nhanh từ dữ liệu ngắn ngày"
        readiness_reason = (
            f"Đã ghi nhận {observed_sales_days} ngày bán hàng nhưng chưa đủ 1 tháng hóa đơn đầy đủ."
        )
    elif complete_months_count >= 6 and ml_available:
        readiness_status = "full_model"
        readiness_label = "Sẵn sàng dự báo đầy đủ đa tháng"
        readiness_reason = (
            f"Đã có {complete_months_count} tháng hóa đơn đầy đủ để phân tích xu hướng và mùa vụ."
        )
    else:
        readiness_status = "statistical_baseline"
        readiness_label = "Dự báo theo trung bình các tháng gần đây"
        if complete_months_count < 6:
            readiness_reason = (
                f"Đang tính theo {complete_months_count} tháng hóa đơn đầy đủ. "
                "Khi tích lũy từ 6 tháng trở lên, dự báo sẽ tính thêm mùa vụ sát hơn."
            )
        else:
            readiness_reason = (
                f"Đang dùng bình quân ổn định trên {complete_months_count} tháng hóa đơn đầy đủ."
            )

    if coverage_status == "verified_complete":
        verification_note = "Khoảng dữ liệu đã có xác nhận đầy đủ theo ngày bắt đầu và kết thúc."
    elif coverage_status == "observed_span_complete":
        verification_note = (
            "Độ đầy đủ tháng được ước tính từ các ngày xuất hiện trong file; "
            "chưa có xác nhận bao phủ trọn kỳ từ phần mềm bán hàng."
        )
    else:
        verification_note = "Dữ liệu hiện có chưa bao phủ đủ ít nhất một tháng trọn vẹn."

    fc_by_sku = {str(r.get("sku")): r for r in (fc_rows or []) if isinstance(r, dict) and r.get("sku")}
    by_sku: dict[str, dict[str, Any]] = {}
    tier_counts: dict[str, int] = {
        "insufficient": 0,
        "short_history": 0,
        "statistical_baseline": 0,
        "full_model": 0,
    }
    for s_row in sku_rows or []:
        if not isinstance(s_row, dict) or not s_row.get("sku"):
            continue
        sku = str(s_row["sku"])
        fc = fc_by_sku.get(sku) or {}
        sku_months = int(fc.get("active_complete_months") or s_row.get("active_complete_months") or 0)
        tier_code = str(fc.get("tier_code") or "").strip().upper()
        sel_src = str(fc.get("selected_source") or "").casefold()

        if observed_sales_days < 14 and (complete_months_count == 0 or coverage_status != "verified_complete"):
            sku_tier = "insufficient"
        elif complete_months_count == 0:
            sku_tier = "short_history"
        elif tier_code == "A" or (
            sku_months >= 6
            and bool(fc)
            and "fallback" not in sel_src
            and "baseline" not in sel_src
            and "cơ sở" not in sel_src
        ):
            sku_tier = "full_model"
        elif sku_months >= 1:
            sku_tier = "statistical_baseline"
        elif float(s_row.get("partial_month_actual") or 0.0) > 0:
            sku_tier = "short_history"
        else:
            sku_tier = "insufficient"

        tier_counts[sku_tier] = tier_counts.get(sku_tier, 0) + 1
        by_sku[sku] = {
            "readiness_status": sku_tier,
            "active_complete_months": sku_months,
        }

    return {
        "readiness_status": readiness_status,
        "readiness_label": readiness_label,
        "readiness_reason": readiness_reason,
        "verification_note": verification_note,
        "complete_months_count": int(complete_months_count),
        "observed_sales_days": int(observed_sales_days),
        "coverage_status": coverage_status,
        "sku_tier_counts": tier_counts,
        "by_sku": by_sku,
    }


def _serialize_forecast_payload(
    fc_res: ForecastResult | None,
    active_days: int,
    short_history_fallback: bool,
) -> dict:
    if fc_res is None:
        return {
            "target_period": None,
            "partial_reference_period": None,
            "complete_months": [],
            "ml_available": False,
            "status_message": "Ước tính nhanh từ dữ liệu ngắn ngày (chưa đủ 1 tháng hóa đơn).",
            "sku_forecasts": [],
            "tier_b_forecasts": [],
            "active_days": active_days,
        }

    # Omit technical metrics (e.g. WAPE/walk-forward text) from serialized forecast rows.
    sku_fc_cols = [
        "sku",
        "product_name",
        "tier_code",
        "active_complete_months",
        "selected_source",
        "forecast_conservative",
        "forecast_expected",
        "forecast_optimistic",
        "demand_conservative",
        "demand_expected",
        "demand_optimistic",
        "baseline_v1_avg",
        "baseline_v1_demand",
        "partial_month_actual",
    ]
    sku_fc_rows: list[dict] = []
    if len(fc_res.sku_forecasts_df) > 0:
        cols = [c for c in sku_fc_cols if c in fc_res.sku_forecasts_df.columns]
        sku_fc_rows = fc_res.sku_forecasts_df[cols].to_dict(orient="records")

    tier_b_rows: list[dict] = []
    if len(fc_res.tier_b_forecasts_df) > 0:
        tb_cols = [
            c
            for c in (
                "sku",
                "product_name",
                "active_complete_months",
                "forecast_expected",
                "demand_expected",
                "partial_month_actual",
                "note_vi",
            )
            if c in fc_res.tier_b_forecasts_df.columns
        ]
        tier_b_rows = fc_res.tier_b_forecasts_df[tb_cols].to_dict(orient="records")

    if short_history_fallback:
        status_msg = "Ước tính nhanh từ dữ liệu ngắn ngày (chưa đủ 1 tháng hóa đơn)."
    elif fc_res.ml_available:
        status_msg = f"Ước lượng sức bán từ {len(fc_res.complete_months)} tháng bán hàng đầy đủ."
    else:
        status_msg = "Ước lượng sức bán theo trung bình các tháng gần đây."

    return {
        "target_period": fc_res.target_period,
        "partial_reference_period": fc_res.partial_reference_period,
        "complete_months": list(fc_res.complete_months),
        "ml_available": bool(fc_res.ml_available),
        "status_message": status_msg,
        "sku_forecasts": sku_fc_rows,
        "tier_b_forecasts": tier_b_rows,
        "active_days": active_days,
    }


def run_upload_analysis(
    sales_file: tuple[str, bytes],
    stock_file: tuple[str, bytes],
    terms_file: tuple[str, bytes] | None = None,
    declared_branch: str = "",
    declared_date: str | None = None,
    *,
    keep_suspected_duplicates: bool = True,
    sales_coverage_start: str | None = None,
    sales_coverage_end: str | None = None,
) -> AnalysisBundle:
    """Run full cleaning, reconciliation, analytics, and forecasting pipeline for uploaded files."""
    sha256 = _compute_bundle_sha256(sales_file, stock_file, terms_file)
    has_terms = terms_file is not None

    sales_ds, err_bundle = _safe_parse_input(
        lambda: ingest_files(
            sales_file,
            keep_suspected_duplicates=keep_suspected_duplicates,
            sales_coverage_start=sales_coverage_start,
            sales_coverage_end=sales_coverage_end,
        ),
        sales_file[0],
        "file hóa đơn",
        sha256,
        has_terms,
    )
    if err_bundle is not None:
        return err_bundle
    assert sales_ds is not None

    if sales_ds.clean_df.empty:
        msg = "Không tìm thấy dòng bán hàng hợp lệ trong file hóa đơn."
        return _failed_or_needs_fix_bundle(
            "needs_fix", sha256, has_terms, [msg], [{"File": sales_file[0], "Dòng": None, "Mã hàng": None, "Cần xử lý": msg}]
        )

    stock_pf, err_bundle = _safe_parse_input(
        lambda: read_planning_file(stock_file, "stock"), stock_file[0], "file tồn kho", sha256, has_terms
    )
    if err_bundle is not None:
        return err_bundle
    assert stock_pf is not None

    terms_pf: PlanningFile | None = None
    if terms_file is not None:
        terms_pf, err_bundle = _safe_parse_input(
            lambda: read_planning_file(terms_file, "terms"), terms_file[0], "file điều kiện nhập", sha256, has_terms
        )
        if err_bundle is not None:
            return err_bundle

    # Standardize mixed retail units (e.g., 6 lon = 1 lốc, gạo -> Kg) BEFORE reconciliation & forecasting
    sales_ds, stock_pf, terms_pf, unit_normalizations = normalize_bundle_units(
        sales_ds, stock_pf, terms_pf
    )
    assert stock_pf is not None

    rec = reconcile_planning_inputs(
        sales_ds,
        stock_pf,
        terms_pf,
        declared_branch=declared_branch,
        declared_date=declared_date,
    )
    branch_conflict = any(issue.get("Cần xử lý") == _BRANCH_CONFLICT_MSG for issue in rec.issues)
    sales_through = sales_ds.sales_coverage_end or str(sales_ds.clean_df["date"].max())

    monthly_df = build_monthly_summary(sales_ds)
    sku_df = build_sku_summary(sales_ds)
    anomalies = detect_anomalies(sales_ds)
    overview_stats, _ = build_overview_stats(sales_ds, monthly_df, sku_df, anomalies)
    acct = sales_ds.sales_accounting or {}
    acct_totals = dict(acct.get("totals") or {})
    overview_stats["sales_accounting"] = acct_totals
    overview_stats["sales_accounting_by_sku"] = list((acct.get("by_sku") or {}).values())
    overview_stats["sales_accounting_by_sku_date"] = list(acct.get("by_sku_date") or [])

    sales_units = _sales_units_by_sku(sales_ds)
    matched_stock, stock_values = _match_stock_records(sales_units, stock_pf, rec, branch_conflict)

    sku_rows = sku_df.to_dict(orient="records") if len(sku_df) > 0 else []
    sku_rows_by_sku = {str(r["sku"]): r for r in sku_rows}
    acct_by_sku = acct.get("by_sku") or {}
    for row in sku_rows:
        qty = float(row.get("total_qty") or 0.0)
        rev = float(row.get("total_revenue") or 0.0)
        row["avg_unit_price"] = (rev / qty) if qty > 0 else float(row.get("ref_price") or 0.0)
        s_acct = acct_by_sku.get(str(row.get("sku_norm") or "").lower()) or acct_by_sku.get(
            str(row.get("sku") or "").lower()
        )
        if s_acct:
            row["gross_sales_qty"] = float(s_acct["gross_sales_qty"])
            row["returned_qty"] = float(s_acct["returned_qty"])
            row["net_sales_qty"] = float(s_acct["net_sales_qty"])
            row["gross_revenue"] = float(s_acct["gross_revenue"])
            row["return_amount"] = float(s_acct["return_amount"])
            row["net_revenue"] = float(s_acct["net_revenue"])
            row["forecast_target_qty"] = float(s_acct["forecast_target_qty"])

    if branch_conflict:
        ready_skus: list[str] = []
        matched_terms: dict[str, dict] = {}
    elif has_terms:
        raw_ready = {
            sku
            for sku in (set(matched_stock.keys()) & set(rec.matched_terms.keys()) & set(sku_rows_by_sku.keys()))
            if forecast_unit_key(matched_stock[sku]["unit"]) == forecast_unit_key(rec.matched_terms[sku]["unit"])
        }
        ready_skus = [str(r["sku"]) for r in sku_rows if str(r["sku"]) in raw_ready]
        matched_terms = {sku: dict(rec.matched_terms[sku]) for sku in ready_skus}
    else:
        raw_ready = set(matched_stock.keys()) & set(sku_rows_by_sku.keys())
        ready_skus = [str(r["sku"]) for r in sku_rows if str(r["sku"]) in raw_ready]
        matched_terms = _synthesize_default_terms(sku_rows_by_sku, ready_skus)

    # Filter out SKUs that have neither valid cost nor positive price (cannot compute unit cost)
    filtered_ready: list[str] = []
    for sku in ready_skus:
        s_row = sku_rows_by_sku[sku]
        t_row = matched_terms.get(sku, {})
        ref_cost = s_row.get("ref_cost")
        term_price = t_row.get("price")
        has_pos_cost = ref_cost is not None and math.isfinite(float(ref_cost)) and float(ref_cost) > 0
        has_pos_term = term_price is not None and math.isfinite(float(term_price)) and float(term_price) > 0
        if has_pos_cost or has_pos_term:
            filtered_ready.append(sku)
    ready_skus = filtered_ready
    matched_stock = {sku: matched_stock[sku] for sku in ready_skus}
    stock_values = {sku: stock_values[sku] for sku in ready_skus}
    matched_terms = {sku: matched_terms[sku] for sku in ready_skus}

    inv_confirmed, warnings = _evaluate_stock_date(stock_pf, rec.stock_date, sales_through, branch_conflict)
    if not ready_skus:
        inv_confirmed = False
        if not warnings:
            warnings.append("Chưa có mặt hàng nào khớp hợp lệ giữa file hóa đơn và file tồn kho.")

    purchase_terms_confirmed = bool(has_terms and len(ready_skus) > 0 and not branch_conflict)

    row_issue_count = sum(1 for issue in rec.issues if issue.get("Mã hàng") is not None or issue.get("Dòng") is not None)
    if ready_skus and row_issue_count > 0:
        warnings.append(
            f"Có {row_issue_count} dòng cần kiểm tra thêm trong file, hệ thống vẫn giữ {len(ready_skus)} mặt hàng hợp lệ."
        )

    fc_res: ForecastResult | None = None
    if len(sku_df) > 0:
        fc_res = run_forecasting_pipeline(sales_ds, sku_df)

    valid_dates = pd.to_datetime(sales_ds.clean_df["date"].dropna())
    active_days = max((valid_dates.max().date() - valid_dates.min().date()).days + 1, 1) if len(valid_dates) > 0 else 1

    short_history_fallback = bool(
        len(sku_rows) > 0
        and (fc_res is None or len(fc_res.complete_months) == 0 or fc_res.sku_forecasts_df.empty)
    )
    if short_history_fallback:
        for row in sku_rows:
            row["short_history_monthly_demand"] = (float(row.get("total_qty") or 0.0) / active_days) * 30.0
        warnings.append("Ước tính nhanh từ dữ liệu ngắn ngày (chưa đủ 1 tháng hóa đơn).")

    status: Literal["ready", "needs_fix", "failed"] = "ready" if len(ready_skus) >= 1 else "needs_fix"

    forecast_payload = _serialize_forecast_payload(fc_res, active_days, short_history_fallback)
    forecast_payload["seasonality_diagnostics"] = _json_safe(
        fc_res.seasonality_diagnostics if fc_res is not None else {}
    )
    coverage_meta = dict(
        sales_ds.coverage_metadata
        or build_coverage_metadata(
            sales_ds.clean_df,
            sales_coverage_start=sales_coverage_start,
            sales_coverage_end=sales_coverage_end,
        )
    )
    observed_sales_days = int(coverage_meta.get("observed_sales_days") or 0)
    cov_status = str(coverage_meta.get("coverage_status") or "insufficient")
    readiness = evaluate_forecast_readiness(
        complete_months_count=len(forecast_payload.get("complete_months") or []),
        observed_sales_days=observed_sales_days,
        coverage_status=cov_status,
        ml_available=bool(forecast_payload.get("ml_available", False)),
        sku_rows=sku_rows,
        fc_rows=forecast_payload.get("sku_forecasts") or [],
    )
    overview_stats["coverage"] = coverage_meta
    overview_stats["forecast_readiness"] = {k: v for k, v in readiness.items() if k != "by_sku"}
    forecast_payload["readiness"] = readiness

    stock_and_terms_payload = {
        "ready_skus": ready_skus,
        "stock_values": stock_values,
        "matched_stock": matched_stock,
        "matched_terms": matched_terms,
        "target_period": fc_res.target_period if fc_res is not None else None,
        "has_partial": bool(fc_res is not None and fc_res.partial_reference_period is not None),
    }

    snapshot_dict = _json_safe({
        "overview": overview_stats,
        "monthly_summary": monthly_df.to_dict(orient="records") if len(monthly_df) > 0 else [],
        "sku_summary": sku_rows,
        "forecast": forecast_payload,
        "stock_and_terms": stock_and_terms_payload,
        "short_history_fallback": short_history_fallback,
        "sales_through": sales_through,
        "stock_date": rec.stock_date,
        "branch": rec.branch,
        "inventory_confirmed": inv_confirmed,
        "purchase_terms_confirmed": purchase_terms_confirmed,
        "warnings": warnings,
        "coverage": coverage_meta,
        "forecast_readiness": readiness,
        "unit_normalizations": unit_normalizations,
    })

    return AnalysisBundle(
        status=status,
        data_sha256=sha256,
        ready_skus=ready_skus,
        has_terms_file=has_terms,
        inventory_confirmed=inv_confirmed,
        purchase_terms_confirmed=purchase_terms_confirmed,
        short_history_fallback=short_history_fallback,
        branch=rec.branch,
        stock_date=rec.stock_date,
        reconciliation_issues=_json_safe(rec.issues),
        warnings=list(warnings),
        snapshot_dict=snapshot_dict,
        coverage_status=cov_status,
        readiness_status=str(readiness["readiness_status"]),
        observed_sales_days=observed_sales_days,
        sales_coverage_start=coverage_meta.get("coverage_start"),
        sales_coverage_end=coverage_meta.get("coverage_end"),
    )


def _format_num(value: float) -> str:
    if abs(value - round(value)) < 1e-6:
        return str(int(round(value)))
    return f"{value:.1f}".replace(".", ",")


def _build_plain_reason(opening_stock: float, unit: str, monthly_demand: float, days_of_cover: float) -> str:
    daily_rate = monthly_demand / 30.0
    if daily_rate <= 0:
        if opening_stock > 0:
            return f"Bán chậm gần đây, đang còn {_format_num(opening_stock)} {unit}"
        return "Chưa phát sinh bán gần đây"

    stock_str = _format_num(opening_stock)
    days_str = _format_num(days_of_cover)
    if days_of_cover < 5:
        return f"Còn {stock_str} {unit}, hết trong {days_str} ngày"
    if days_of_cover < 15:
        return "Bán chạy gần đây"
    if days_of_cover <= 45:
        return "Dự phòng bán đều"
    return f"Đang tồn nhiều ({days_str} ngày bán)"


def _resolve_monthly_demand(
    sku: str,
    s_row: dict,
    fc_by_sku: dict[str, dict],
    norm_risk: str,
    short_history: bool,
    active_days: int,
    partial_days: int = 15,
) -> float:
    """Resolve monthly demand from Tier A forecast, short-history daily rate, partial-month new SKU, or Tier B/C baseline."""
    if sku in fc_by_sku:
        fc_row = fc_by_sku[sku]
        f_val = fc_row.get(f"forecast_{norm_risk}")
        d_val = fc_row.get(f"demand_{norm_risk}")
        monthly_demand = float(f_val) if (f_val is not None and float(f_val) > 0) else float(d_val or 0.0)
    elif short_history:
        if s_row.get("short_history_monthly_demand") is not None:
            monthly_demand = float(s_row["short_history_monthly_demand"])
        else:
            monthly_demand = (float(s_row.get("total_qty") or 0.0) / active_days) * 30.0
    else:
        monthly_demand = float(s_row.get("baseline_v1_demand") or 0.0)

    # New SKU introduced during the current partial month (0 prior complete months, >0 partial-month sales)
    if monthly_demand <= 0 and int(s_row.get("active_complete_months") or 0) == 0:
        partial_actual = float(s_row.get("partial_month_actual") or 0.0)
        if partial_actual > 0:
            risk_mult = {"conservative": 0.85, "expected": 1.0, "optimistic": 1.15}.get(norm_risk, 1.0)
            monthly_demand = (partial_actual / max(partial_days, 1)) * 30.0 * risk_mult

    return max(0.0, monthly_demand)


def _resolve_sku_terms(
    s_row: dict,
    t_row: dict,
    ov: dict,
) -> tuple[str, float, float, int, int]:
    """Resolve supplier, reference cost, effective purchase unit cost, pack size, and MOQ."""
    supplier = str(t_row.get("supplier") or "").strip()
    if ov.get("supplier_name") is not None and str(ov["supplier_name"]).strip():
        supplier = str(ov["supplier_name"]).strip()
    if not supplier:
        supplier = DEFAULT_SUPPLIER_LABEL

    raw_price = t_row.get("price")
    purchase_unit_cost = float(raw_price) if (raw_price is not None and float(raw_price) > 0) else None
    if ov.get("purchase_unit_cost") is not None and float(ov["purchase_unit_cost"]) > 0:
        purchase_unit_cost = float(ov["purchase_unit_cost"])

    pack_size = int(t_row.get("pack") or 1)
    if ov.get("pack_size") is not None and int(ov["pack_size"]) >= 1:
        pack_size = int(ov["pack_size"])

    moq = int(t_row.get("minimum") or 1)
    if ov.get("minimum_order_qty") is not None and int(ov["minimum_order_qty"]) >= 1:
        moq = int(ov["minimum_order_qty"])

    raw_ref_cost = s_row.get("ref_cost")
    ref_price = float(s_row.get("ref_price") or 0.0)
    if raw_ref_cost is not None and math.isfinite(float(raw_ref_cost)) and float(raw_ref_cost) > 0:
        ref_cost = float(raw_ref_cost)
    elif purchase_unit_cost is not None and purchase_unit_cost > 0:
        ref_cost = purchase_unit_cost
    else:
        avg_price = float(s_row.get("avg_unit_price") or ref_price)
        ref_cost = round(0.75 * avg_price, 2)

    if purchase_unit_cost is None:
        purchase_unit_cost = ref_cost
    return supplier, ref_cost, purchase_unit_cost, pack_size, moq


def scale_horizon_items(
    snapshot: dict,
    horizon_days: int = 7,
    risk_level: str = "expected",
    sku_overrides: dict[str, dict] | None = None,
) -> tuple[list[SkuInputItem], dict[str, dict]]:
    """Scale monthly SKU demand into 7/14/30-day SkuInputItems and return UI/order metadata."""
    if isinstance(horizon_days, bool) or not isinstance(horizon_days, int) or horizon_days not in VALID_HORIZONS:
        raise ValueError("Khung ngày dự kiến chỉ hỗ trợ từ 1 đến 90 ngày.")

    norm_risk = "expected" if risk_level == "balanced" else risk_level
    if norm_risk not in VALID_RISK_LEVELS:
        raise ValueError("Mức độ dự phòng sức bán không hợp lệ (chỉ hỗ trợ An toàn, Kỳ vọng hoặc Mở rộng).")

    sku_summary_rows = snapshot.get("sku_summary") or []
    sku_by_id = {str(r["sku"]): dict(r) for r in sku_summary_rows if r.get("sku")}

    forecast = snapshot.get("forecast") or {}
    fc_by_sku = {str(r["sku"]): r for r in (forecast.get("sku_forecasts") or []) if r.get("sku")}
    active_days = max(int(forecast.get("active_days") or 1), 1)
    short_history = bool(snapshot.get("short_history_fallback", False))

    stock_and_terms = snapshot.get("stock_and_terms") or {}
    ready_skus = [str(s) for s in (stock_and_terms.get("ready_skus") or []) if str(s) in sku_by_id]
    stock_values = {str(k): float(v) for k, v in (stock_and_terms.get("stock_values") or {}).items()}
    matched_stock = stock_and_terms.get("matched_stock") or {}
    matched_terms = stock_and_terms.get("matched_terms") or {}
    overrides = sku_overrides or {}

    stock_date = snapshot.get("stock_date")
    sales_through = snapshot.get("sales_through")
    inv_confirmed = bool(snapshot.get("inventory_confirmed", False))
    horizon_end: str | None = None
    order_date: date | None = None
    if stock_date:
        sd = date.fromisoformat(str(stock_date))
        order_date = sd
        horizon_end = (sd + timedelta(days=horizon_days)).isoformat()
    elif sales_through:
        order_date = date.fromisoformat(str(sales_through)) + timedelta(days=1)

    demand_map: dict[str, int] = {}
    stock_map: dict[str, float] = {}
    effective_terms: dict[str, dict] = {}
    incoming_map: dict[str, int] = {}
    order_arrivals: dict[str, str] = {}
    meta_by_sku: dict[str, dict] = {}
    prepared_summary_rows: list[dict] = []

    partial_days = 15
    if sales_through:
        try:
            partial_days = max(1, min(30, date.fromisoformat(str(sales_through)[:10]).day))
        except ValueError:
            partial_days = 15

    for sku in ready_skus:
        s_row = sku_by_id[sku]
        t_row = dict(matched_terms.get(sku) or {})
        st_row = matched_stock.get(sku) or {}
        ov = overrides.get(sku) or {}

        monthly_demand = _resolve_monthly_demand(
            sku, s_row, fc_by_sku, norm_risk, short_history, active_days, partial_days=partial_days
        )
        scaled_demand = monthly_demand * (horizon_days / 30.0)
        base_demand = int(math.ceil(round(scaled_demand, 6))) if scaled_demand > 0 else 0
        demand_map[sku] = base_demand

        opening_stock = float(stock_values.get(sku, 0.0))
        stock_map[sku] = opening_stock

        supplier, ref_cost, purchase_unit_cost, pack_size, moq = _resolve_sku_terms(s_row, t_row, ov)
        ref_price = float(s_row.get("ref_price") or 0.0)

        s_row["ref_cost"] = ref_cost
        s_row["has_valid_cost"] = ref_cost > 0
        if "baseline_v1_demand" not in s_row or s_row["baseline_v1_demand"] is None:
            s_row["baseline_v1_demand"] = base_demand
        prepared_summary_rows.append(s_row)

        effective_terms[sku] = {
            "price": purchase_unit_cost,
            "pack": pack_size,
            "minimum": moq,
            "supplier": supplier,
        }

        inc_qty = 0
        if inv_confirmed and stock_date and horizon_end and st_row.get("arrival") and st_row.get("incoming") is not None:
            inc_val = float(st_row["incoming"])
            if stock_date <= str(st_row["arrival"]) <= horizon_end and inc_val.is_integer() and inc_val > 0:
                inc_qty = int(inc_val)
                incoming_map[sku] = inc_qty

        if order_date is not None and t_row.get("lead_days") is not None:
            lead = int(t_row["lead_days"])
            order_arrivals[sku] = (order_date + timedelta(days=min(lead, (date.max - order_date).days))).isoformat()

        daily_rate = monthly_demand / 30.0
        days_of_cover = round(opening_stock / daily_rate, 1) if daily_rate > 0 else 999.0
        unit_label = str(s_row.get("unit") or "Cái")
        product_name = str(s_row.get("product_name") or sku)

        meta_by_sku[sku] = {
            "product_name": product_name,
            "unit": unit_label,
            "supplier": supplier,
            "reason": _build_plain_reason(opening_stock, unit_label, monthly_demand, days_of_cover),
            "days_of_cover": days_of_cover,
            "capital_vnd": round(opening_stock * ref_cost, 2),
            "monthly_demand": round(monthly_demand, 6),
            "scaled_demand": round(scaled_demand, 6),
            "opening_stock": opening_stock,
            "incoming_stock": inc_qty,
            "ref_price": ref_price,
            "purchase_unit_cost": purchase_unit_cost,
            "pack_size": pack_size,
            "minimum_order_qty": moq,
        }

    if not prepared_summary_rows:
        return [], {}

    summary_df = pd.DataFrame(prepared_summary_rows)
    items = build_sku_items(
        summary_df,
        [str(r["sku"]) for r in prepared_summary_rows],
        demand_map,
        stock_map=stock_map,
        purchase_terms=effective_terms,
        incoming_stock=incoming_map,
        order_arrivals=order_arrivals,
        target_end=horizon_end if (inv_confirmed and horizon_end) else None,
    )
    ordered_meta = {it.sku: meta_by_sku[it.sku] for it in items}
    return items, ordered_meta
