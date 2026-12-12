"""Dashboard summary, inventory health, and sales forecast read APIs."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math
import re
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.auth import as_utc, get_current_store, get_current_user, require_active_subscription
from api.db import get_db
from api.models import (
    AnalysisSnapshot,
    DatasetUpload,
    PosConnection,
    PurchaseOrder,
    Store,
    StoreSkuOverride,
    Subscription,
    User,
    utcnow,
)
from api.schemas import (
    DashboardImpactOut,
    DashboardReorderItem,
    DashboardSummaryOut,
    ForecastChartPointOut,
    ForecastDemandItemOut,
    ForecastFastMoverOut,
    ForecastInsightOut,
    ForecastModelBreakdownOut,
    ForecastOut,
    ForecastReliabilityOut,
    ForecastScenarioSummaryOut,
    ForecastSlowingItemOut,
    ImpactTrendPointOut,
    InventoryCountsOut,
    InventoryCoverageOut,
    InventoryItemOut,
    InventoryOut,
    InventoryPendingPoOut,
    OverstockItem,
)
from api.services.engine_adapter import VALID_HORIZONS, scale_horizon_items
from api.services.seasonal_advisory import build_seasonal_advisory
from src.optimizer import ScenarioParams, SkuInputItem, solve_ortools_mip

router = APIRouter(tags=["dashboard"])

_BANNED_TERMS_RE = re.compile(
    r"(or-tools|\bmip\b|safe greedy|walk-forward|\bwape\b|\bmape\b|\bp90\b|\bfifo\b|purchasecontext|ở sidebar|lightgbm|\bml\b)",
    re.IGNORECASE,
)


@dataclass
class _HorizonContext:
    horizon_days: int
    snapshot_dict: dict
    items: list[SkuInputItem]
    meta: dict[str, dict]


def _parse_horizon_query(horizon_days: int | None = Query(default=None)) -> int | None:
    """Validate optional horizon_days query parameter against supported windows."""
    if horizon_days is not None and horizon_days not in VALID_HORIZONS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Khung ngày dự kiến chỉ hỗ trợ 7, 14 hoặc 30 ngày.",
        )
    return horizon_days


def _resolve_horizon_days(horizon_days: int | None, store: Store) -> int:
    if horizon_days is not None:
        return int(horizon_days)
    if store.default_horizon_days in VALID_HORIZONS:
        return int(store.default_horizon_days)
    return 7


def _load_active_snapshot_context(
    db: Session,
    store: Store,
) -> tuple[AnalysisSnapshot | None, DatasetUpload | None, dict[str, dict]]:
    upload: DatasetUpload | None = None
    if store.active_upload_id is not None:
        upload = db.scalar(
            select(DatasetUpload).where(
                DatasetUpload.id == store.active_upload_id,
                DatasetUpload.store_id == store.id,
            )
        )
    if upload is None:
        upload = db.scalar(
            select(DatasetUpload)
            .where(DatasetUpload.store_id == store.id, DatasetUpload.status == "ready")
            .order_by(DatasetUpload.created_at.desc(), DatasetUpload.id.desc())
        )

    snap: AnalysisSnapshot | None = None
    if upload is not None:
        snap = db.scalar(
            select(AnalysisSnapshot)
            .where(
                AnalysisSnapshot.store_id == store.id,
                AnalysisSnapshot.upload_id == upload.id,
            )
            .order_by(AnalysisSnapshot.id.desc())
        )

    override_rows = db.scalars(
        select(StoreSkuOverride).where(StoreSkuOverride.store_id == store.id)
    ).all()
    sku_overrides = {
        row.sku: {
            "supplier_name": row.supplier_name,
            "purchase_unit_cost": row.purchase_unit_cost,
            "pack_size": row.pack_size,
            "minimum_order_qty": row.minimum_order_qty,
        }
        for row in override_rows
    }
    return snap, upload, sku_overrides


def _build_snapshot_dict(
    snap: AnalysisSnapshot | None,
    upload: DatasetUpload | None,
) -> dict:
    if snap is None:
        return {
            "overview": {},
            "monthly_summary": [],
            "sku_summary": [],
            "forecast": {},
            "stock_and_terms": {},
            "short_history_fallback": False,
            "stock_date": None,
            "sales_through": None,
        "inventory_confirmed": False,
        "purchase_terms_confirmed": False,
        "warnings": [],
        "coverage": {},
        "forecast_readiness": {},
    }

    overview = snap.overview_json or {}
    monthly_summary = list(overview.get("monthly_summary") or []) if isinstance(overview, dict) else []
    raw_date_max = overview.get("date_max")
    sales_through = raw_date_max if raw_date_max and raw_date_max != "—" else None
    forecast_json = snap.forecast_json or {}
    coverage_meta = (
        dict(overview.get("coverage") or {})
        if isinstance(overview, dict) and isinstance(overview.get("coverage"), dict)
        else {}
    )
    readiness_meta = (
        dict(forecast_json.get("readiness") or {})
        if isinstance(forecast_json, dict) and isinstance(forecast_json.get("readiness"), dict)
        else (
            dict(overview.get("forecast_readiness") or {})
            if isinstance(overview, dict) and isinstance(overview.get("forecast_readiness"), dict)
            else {}
        )
    )
    return {
        "overview": overview,
        "monthly_summary": monthly_summary,
        "sku_summary": snap.sku_summary_json or [],
        "forecast": forecast_json,
        "stock_and_terms": snap.stock_and_terms_json or {},
        "short_history_fallback": bool(snap.short_history_fallback),
        "stock_date": upload.stock_date if upload else None,
        "sales_through": sales_through,
        "inventory_confirmed": bool(upload.inventory_confirmed) if upload else False,
        "purchase_terms_confirmed": bool(upload.purchase_terms_confirmed) if upload else False,
        "warnings": list(upload.warnings_json or []) if upload else [],
        "coverage": coverage_meta,
        "forecast_readiness": readiness_meta,
    }


def _prepare_horizon_context(
    db: Session,
    store: Store,
    horizon_days: int | None,
) -> _HorizonContext:
    effective_horizon = _resolve_horizon_days(horizon_days, store)
    snap, upload, sku_overrides = _load_active_snapshot_context(db, store)
    snapshot_dict = _build_snapshot_dict(snap, upload)
    items, meta = scale_horizon_items(
        snapshot_dict,
        horizon_days=effective_horizon,
        risk_level="expected",
        sku_overrides=sku_overrides,
    )
    return _HorizonContext(
        horizon_days=effective_horizon,
        snapshot_dict=snapshot_dict,
        items=items,
        meta=meta,
    )


def _classify_inventory_status(meta_row: dict) -> Literal["low", "overstock", "healthy"]:
    """Classify SKU inventory health using Spec 7.3 thresholds."""
    days_of_cover = float(meta_row.get("days_of_cover") or 0.0)
    monthly_demand = float(meta_row.get("monthly_demand") or 0.0)
    opening_stock = float(meta_row.get("opening_stock") or 0.0)
    if monthly_demand > 0 and days_of_cover < 5:
        return "low"
    if opening_stock > 0 and days_of_cover > 45:
        return "overstock"
    return "healthy"


def _scale_budget_vnd(default_budget_vnd: int, horizon_days: int) -> float:
    base = max(0, int(default_budget_vnd))
    if base == 0 or horizon_days == 7:
        return float(base)
    scaled = base * (horizon_days / 7.0)
    if scaled >= 1_000_000:
        return float(round(scaled, -5))
    if scaled >= 100_000:
        return float(round(scaled, -4))
    return float(max(0, round(scaled, -3)))


def _format_selected_source_label(raw_source: str, short_history: bool) -> str:
    src = str(raw_source or "").strip()
    folded = src.casefold()
    if not src:
        return "Ước tính ngắn ngày" if short_history else "Tính theo mức bán trung bình"
    if folded == "ai" or "lightgbm" in folded or "walk-forward" in folded:
        return "Dự báo thông minh"
    if "fallback" in folded or "cơ sở" in folded or "baseline" in folded or "dữ liệu thưa" in folded:
        return "Tính theo mức bán trung bình"
    return src


def _format_days_label(days_of_cover: float) -> str:
    if abs(days_of_cover - round(days_of_cover)) < 1e-6:
        return str(int(round(days_of_cover)))
    return f"{days_of_cover:.1f}".replace(".", ",")


def _build_overstock_note(meta_row: dict) -> str:
    monthly_demand = float(meta_row.get("monthly_demand") or 0.0)
    days_of_cover = float(meta_row.get("days_of_cover") or 0.0)
    if monthly_demand <= 0:
        return "Bán chậm gần đây — cân nhắc khuyến mãi để giảm tồn"
    return f"Tồn kho đủ bán khoảng {_format_days_label(days_of_cover)} ngày — nên bán bớt trước khi nhập thêm"


def _sanitize_warnings(snapshot_dict: dict, has_items: bool) -> list[str]:
    warnings: list[str] = []
    for raw in snapshot_dict.get("warnings") or []:
        text = str(raw or "").strip()
        if not text:
            continue
        if _BANNED_TERMS_RE.search(text):
            continue
        warnings.append(text)

    if snapshot_dict.get("short_history_fallback"):
        short_msg = "Ước tính nhanh từ dữ liệu ngắn ngày (chưa đủ 1 tháng hóa đơn)."
        if short_msg not in warnings:
            warnings.append(short_msg)

    if not has_items:
        warnings.append(
            "Chưa có dữ liệu mặt hàng hợp lệ. Vui lòng kết nối và đồng bộ KiotViet ở mục Cài đặt."
        )

    return list(dict.fromkeys(warnings))


def _projected_revenue_vnd(meta: dict[str, dict]) -> float:
    return round(
        sum(float(m["scaled_demand"]) * float(m["ref_price"]) for m in meta.values()),
        2,
    )


def _build_chart_points(
    snapshot_dict: dict,
    meta: dict[str, dict],
    horizon_days: int,
    projected_revenue_vnd: float,
) -> list[ForecastChartPointOut]:
    overview = snapshot_dict.get("overview") or {}
    forecast = snapshot_dict.get("forecast") or {}
    sku_summary = snapshot_dict.get("sku_summary") or []
    complete_months = forecast.get("complete_months") or []
    active_days = max(int(forecast.get("active_days") or 1), 1)
    total_hist_rev = float(overview.get("total_revenue") or 0.0)

    if not meta and total_hist_rev <= 0:
        return []

    points: list[ForecastChartPointOut] = []
    hist_period_rev = round((total_hist_rev / active_days) * horizon_days, 2) if total_hist_rev > 0 else 0.0
    recent_3m_monthly_rev = sum(
        float(row.get("baseline_v1_avg") or 0.0) * float(row.get("ref_price") or 0.0)
        for row in sku_summary
        if str(row.get("sku") or "") in meta
    )
    recent_3m_period_rev = round(recent_3m_monthly_rev * (horizon_days / 30.0), 2)

    if len(complete_months) >= 3 and recent_3m_period_rev > 0:
        if hist_period_rev > 0:
            points.append(
                ForecastChartPointOut(
                    label="TB toàn kỳ",
                    revenue_vnd=hist_period_rev,
                    kind="actual",
                )
            )
        points.append(
            ForecastChartPointOut(
                label="TB 3 tháng",
                revenue_vnd=recent_3m_period_rev,
                kind="actual",
            )
        )
    else:
        hist_label = (
            f"TB {active_days} ngày qua"
            if len(complete_months) == 0
            else "TB lịch sử"
        )
        points.append(
            ForecastChartPointOut(
                label=hist_label,
                revenue_vnd=hist_period_rev,
                kind="actual",
            )
        )

    points.append(
        ForecastChartPointOut(
            label=f"Dự báo {horizon_days} ngày",
            revenue_vnd=projected_revenue_vnd,
            kind="forecast",
        )
    )
    return points


def _format_data_source_label(
    *,
    is_demo_mode: bool,
    pos_source: str | None = None,
    pos_connected: bool = False,
) -> str:
    if is_demo_mode:
        return "Dữ liệu mẫu trải nghiệm"
    if pos_connected:
        return "Lịch sử hóa đơn KiotViet"
    src = (pos_source or "").strip().lower()
    mapping = {
        "sapo": "Tệp Excel / CSV (Sapo)",
        "misa": "Tệp Excel / CSV (MISA eShop)",
        "sobanhang": "Tệp Excel / CSV (Sổ Bán Hàng)",
        "ipos": "Tệp Excel / CSV (iPOS)",
        "kiotviet": "Tệp Excel / CSV (xuất từ KiotViet)",
    }
    return mapping.get(src, "Tệp Excel / CSV tải lên")


def _build_reliability(
    snapshot_dict: dict,
    horizon_days: int,
    *,
    analyzed_sku_count: int = 0,
    is_demo_mode: bool = False,
    pos_source: str | None = None,
    pos_connected: bool = False,
    updated_at: object | None = None,
) -> ForecastReliabilityOut:
    forecast = snapshot_dict.get("forecast") or {}
    overview = snapshot_dict.get("overview") or {}
    complete_months = len(forecast.get("complete_months") or [])
    short_history = bool(snapshot_dict.get("short_history_fallback", False))

    sku_forecasts = forecast.get("sku_forecasts") or []
    model_counts: dict[str, int] = {}
    ml_sku_count = 0
    explicit_fallback_count = 0
    for row in sku_forecasts:
        if not isinstance(row, dict):
            continue
        src = str(row.get("selected_source") or "").strip()
        if not src:
            continue
        src_folded = src.casefold()
        if "fallback" in src_folded or "cơ sở" in src_folded or "baseline" in src_folded:
            explicit_fallback_count += 1
            display_src = "Ước tính ngắn ngày" if short_history else "Tính theo mức bán bình quân"
        else:
            ml_sku_count += 1
            display_src = "Dự báo thông minh"
        model_counts[display_src] = model_counts.get(display_src, 0) + 1

    unmatched_count = max(0, analyzed_sku_count - (ml_sku_count + explicit_fallback_count)) if analyzed_sku_count > 0 else 0
    fallback_sku_count = explicit_fallback_count + unmatched_count
    if unmatched_count > 0:
        fb_label = "Ước tính ngắn ngày" if short_history else "Tính theo mức bán bình quân"
        model_counts[fb_label] = model_counts.get(fb_label, 0) + unmatched_count

    model_breakdown = [
        ForecastModelBreakdownOut(model_name=name, sku_count=cnt)
        for name, cnt in sorted(model_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ]

    coverage = snapshot_dict.get("coverage") or (
        overview.get("coverage") if isinstance(overview, dict) else {}
    ) or {}
    readiness = (
        snapshot_dict.get("forecast_readiness")
        or (forecast.get("readiness") if isinstance(forecast, dict) else {})
        or (overview.get("forecast_readiness") if isinstance(overview, dict) else {})
        or {}
    )
    raw_obs_days = coverage.get("observed_sales_days")
    if raw_obs_days is None:
        raw_obs_days = readiness.get("observed_sales_days")
    if raw_obs_days is None and isinstance(overview, dict):
        raw_obs_days = overview.get("active_days")
    observed_sales_days = int(raw_obs_days if raw_obs_days is not None else 0)
    coverage_status = str(coverage.get("coverage_status") or "")
    if not coverage_status:
        if complete_months > 0:
            coverage_status = "verified_complete" if pos_connected else "observed_span_complete"
        elif observed_sales_days >= 14:
            coverage_status = "partial"
        else:
            coverage_status = "insufficient"

    ml_avail = bool(forecast.get("ml_available"))
    readiness_status = str(readiness.get("readiness_status") or "")
    readiness_label = str(readiness.get("readiness_label") or "")
    if not readiness_status:
        if observed_sales_days < 14 and (complete_months == 0 or coverage_status != "verified_complete"):
            readiness_status = "insufficient"
            readiness_label = "Chưa đủ lịch sử bán hàng"
        elif complete_months == 0:
            readiness_status = "short_history"
            readiness_label = "Ước tính nhanh từ dữ liệu ngắn ngày"
        elif complete_months >= 6 and ml_avail:
            readiness_status = "full_model"
            readiness_label = "Sẵn sàng dự báo đầy đủ đa tháng"
        else:
            readiness_status = "statistical_baseline"
            readiness_label = "Dự báo theo trung bình các tháng gần đây"

    if readiness_status == "insufficient" and complete_months == 0:
        method_label = "Chưa đủ lịch sử bán hàng"
        note = str(
            readiness.get("readiness_reason")
            or "Cửa hàng chưa có đủ 14 ngày bán hàng để ước tính ổn định. Vui lòng bổ sung thêm hóa đơn."
        )
    elif short_history or complete_months == 0:
        method_label = "Ước tính nhanh từ dữ liệu ngắn ngày"
        note = (
            "Chưa đủ 1 tháng hóa đơn đầy đủ nên hệ thống tạm tính theo tốc độ bán trung bình mỗi ngày. "
            "Khi có thêm hóa đơn, dự báo sẽ sát thực tế hơn."
        )
    elif complete_months >= 6 or ml_avail:
        method_label = "Dự báo từ lịch sử bán hàng đa tháng"
        note = (
            f"Tổng hợp từ {complete_months} tháng hóa đơn đầy đủ, phân tích lịch sử bán hàng "
            f"của từng mặt hàng rồi quy đổi sang khung {horizon_days} ngày tới."
        )
    else:
        method_label = "Dự báo theo trung bình các tháng gần đây"
        note = (
            f"Tính từ bình quân {complete_months} tháng hóa đơn đầy đủ gần nhất. "
            "Khi cửa hàng tích lũy từ 6 tháng đầy đủ trở lên, hệ thống sẽ tự động tính thêm yếu tố mùa vụ để dự báo sát thực tế hơn."
        )

    raw_date_min = str(overview.get("date_min") or "").strip()
    raw_date_max = str(overview.get("date_max") or "").strip()

    return ForecastReliabilityOut(
        complete_months=complete_months,
        method_label=method_label,
        note=note,
        short_history_fallback=short_history,
        analyzed_sku_count=analyzed_sku_count,
        ml_sku_count=ml_sku_count,
        fallback_sku_count=fallback_sku_count,
        data_source_label=_format_data_source_label(
            is_demo_mode=is_demo_mode,
            pos_source=pos_source,
            pos_connected=pos_connected,
        ),
        date_min=raw_date_min if raw_date_min and raw_date_min != "—" else None,
        date_max=raw_date_max if raw_date_max and raw_date_max != "—" else None,
        updated_at=updated_at,  # type: ignore[arg-type]
        model_breakdown=model_breakdown,
        readiness_status=readiness_status,
        readiness_label=readiness_label,
        coverage_status=coverage_status,
        observed_sales_days=observed_sales_days,
    )


@router.get("/dashboard/summary", response_model=DashboardSummaryOut)
def get_dashboard_summary(
    horizon_days: int | None = Depends(_parse_horizon_query),
    user: User = Depends(get_current_user),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> DashboardSummaryOut:
    """Return executive summary KPIs, prioritized reorder items, and overstock warnings."""
    ctx = _prepare_horizon_context(db, store, horizon_days)
    budget_vnd = _scale_budget_vnd(store.default_budget_vnd, ctx.horizon_days)

    spend_needed_vnd = 0.0
    recommended_full_spend_vnd = 0.0
    top_reorder_items: list[DashboardReorderItem] = []
    selected_reorder_skus: set[str] = set()
    full_reorder_skus: set[str] = set()

    if ctx.items:
        budget_res = solve_ortools_mip(
            ctx.items,
            ScenarioParams(name=f"Đề xuất {ctx.horizon_days} ngày", budget=budget_vnd),
            time_limit_ms=1500,
        )
        unconstrained_budget = max(
            1e12,
            sum(
                max(0, it.base_demand) * float(it.purchase_unit_cost or it.ref_cost)
                for it in ctx.items
            )
            * 2.0
            + 1_000_000.0,
        )
        full_res = solve_ortools_mip(
            ctx.items,
            ScenarioParams(name=f"Đủ nhu cầu {ctx.horizon_days} ngày", budget=unconstrained_budget),
            time_limit_ms=1500,
        )
        spend_needed_vnd = round(float(budget_res.kpis.get("purchase_cost") or 0.0), 2)
        recommended_full_spend_vnd = max(
            spend_needed_vnd,
            round(float(full_res.kpis.get("purchase_cost") or 0.0), 2),
        )

        if full_res.valid and len(full_res.plan_df) > 0:
            for row in full_res.plan_df.to_dict(orient="records"):
                if int(row.get("buy_qty") or 0) > 0:
                    full_reorder_skus.add(str(row["sku"]))

        if budget_res.valid and len(budget_res.plan_df) > 0:
            for row in budget_res.plan_df.to_dict(orient="records"):
                buy_qty = int(row.get("buy_qty") or 0)
                if buy_qty <= 0:
                    continue
                sku = str(row["sku"])
                selected_reorder_skus.add(sku)
                m = ctx.meta[sku]
                urgent = _classify_inventory_status(m) == "low"
                top_reorder_items.append(
                    DashboardReorderItem(
                        sku=sku,
                        product_name=str(m["product_name"]),
                        unit=str(m["unit"]),
                        supplier=str(m["supplier"]),
                        reason=str(m["reason"]),
                        order_qty=buy_qty,
                        subtotal_vnd=round(float(row.get("purchase_cost") or 0.0), 2),
                        urgent=urgent,
                        days_of_cover=float(m["days_of_cover"]),
                        pack_size=int(m["pack_size"]),
                        opening_stock=float(m["opening_stock"]),
                        incoming_stock=int(m["incoming_stock"]),
                    )
                )
            top_reorder_items.sort(
                key=lambda item: (not item.urgent, item.days_of_cover, -item.subtotal_vnd, item.sku)
            )
            top_reorder_items = top_reorder_items[:8]

    low_stock_count = 0
    urgent_low_stock_2d_count = 0
    min_low_days_of_cover: float | None = None
    unselected_low_stock_count = 0
    unselected_reason_flags: list[str] = []
    overstock_candidates: list[OverstockItem] = []
    overstock_capital_vnd = 0.0

    for sku, m in ctx.meta.items():
        bucket = _classify_inventory_status(m)
        if bucket == "low":
            low_stock_count += 1
            doc = float(m["days_of_cover"])
            if doc <= 2.0:
                urgent_low_stock_2d_count += 1
            if min_low_days_of_cover is None or doc < min_low_days_of_cover:
                min_low_days_of_cover = round(doc, 1)
            if sku not in selected_reorder_skus:
                unselected_low_stock_count += 1
                if sku in full_reorder_skus:
                    if "giới hạn ngân sách" not in unselected_reason_flags:
                        unselected_reason_flags.append("giới hạn ngân sách")
                elif int(m.get("incoming_stock") or 0) > 0:
                    if "đã có hàng đang về" not in unselected_reason_flags:
                        unselected_reason_flags.append("đã có hàng đang về")
                else:
                    if "quy cách kiện hoặc điều kiện đặt tối thiểu" not in unselected_reason_flags:
                        unselected_reason_flags.append("quy cách kiện hoặc điều kiện đặt tối thiểu")
        elif bucket == "overstock":
            capital = round(float(m["capital_vnd"]), 2)
            overstock_capital_vnd += capital
            overstock_candidates.append(
                OverstockItem(
                    sku=sku,
                    product_name=str(m["product_name"]),
                    unit=str(m["unit"]),
                    opening_stock=float(m["opening_stock"]),
                    days_of_cover=float(m["days_of_cover"]),
                    capital_vnd=capital,
                    note=_build_overstock_note(m),
                )
            )

    overstock_candidates.sort(
        key=lambda item: (-item.capital_vnd, -item.days_of_cover, item.sku)
    )

    missing_cost_count = 0
    last_synced_at: datetime | None = None
    if not store.is_demo_mode:
        pos_conn = db.scalar(select(PosConnection).where(PosConnection.store_id == store.id))
        if pos_conn is not None and pos_conn.last_synced_at is not None:
            last_synced_at = as_utc(pos_conn.last_synced_at)
        diag = pos_conn.last_sync_diagnostics_json if pos_conn and isinstance(pos_conn.last_sync_diagnostics_json, dict) else None
        if diag:
            try:
                missing_cost_count = max(0, int(diag.get("skipped_missing_cost_count") or 0))
            except (TypeError, ValueError):
                missing_cost_count = 0
    if last_synced_at is None and store.active_upload_id is not None:
        active_upload = db.scalar(
            select(DatasetUpload).where(
                DatasetUpload.id == store.active_upload_id,
                DatasetUpload.store_id == store.id,
            )
        )
        if active_upload is not None:
            last_synced_at = as_utc(active_upload.created_at)

    return DashboardSummaryOut(
        store_name=store.name,
        owner_name=user.full_name,
        is_demo_mode=bool(store.is_demo_mode),
        horizon_days=ctx.horizon_days,
        budget_vnd=budget_vnd,
        spend_needed_vnd=spend_needed_vnd,
        recommended_full_spend_vnd=recommended_full_spend_vnd,
        low_stock_count=low_stock_count,
        overstock_count=len(overstock_candidates),
        overstock_capital_vnd=round(overstock_capital_vnd, 2),
        projected_revenue_vnd=_projected_revenue_vnd(ctx.meta),
        reorder_total_count=len(selected_reorder_skus),
        top_reorder_items=top_reorder_items,
        overstock_items=overstock_candidates[:6],
        warnings=_sanitize_warnings(ctx.snapshot_dict, bool(ctx.items)),
        short_history_fallback=bool(ctx.snapshot_dict.get("short_history_fallback", False)),
        missing_cost_count=missing_cost_count,
        min_low_days_of_cover=min_low_days_of_cover,
        urgent_low_stock_2d_count=urgent_low_stock_2d_count,
        last_synced_at=last_synced_at,
        unselected_low_stock_count=unselected_low_stock_count,
        unselected_low_reasons=unselected_reason_flags,
        seasonal_advisory=build_seasonal_advisory(ctx.meta),
    )


_VN_TZ = timezone(timedelta(hours=7))


def _snapshot_health_metrics(
    snap: AnalysisSnapshot,
    upload: DatasetUpload | None,
    sku_overrides: dict[str, dict],
) -> tuple[float, int, int, float]:
    """Compute (overstock_capital_vnd, low_stock_count, total_skus, low_stock_rate_pct) for one snapshot."""
    snap_dict = _build_snapshot_dict(snap, upload)
    _items, meta = scale_horizon_items(
        snap_dict,
        horizon_days=7,
        risk_level="expected",
        sku_overrides=sku_overrides,
    )
    total_skus = len(meta)
    low_count = 0
    overstock_capital = 0.0
    for m in meta.values():
        bucket = _classify_inventory_status(m)
        if bucket == "low":
            low_count += 1
        elif bucket == "overstock":
            overstock_capital += float(m.get("capital_vnd") or 0.0)
    low_rate_pct = round((low_count / total_skus) * 100.0, 1) if total_skus > 0 else 0.0
    return round(overstock_capital, 2), low_count, total_skus, low_rate_pct


@router.get("/dashboard/impact", response_model=DashboardImpactOut)
def get_dashboard_impact(
    days: int = Query(default=30, ge=7, le=90),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> DashboardImpactOut:
    """Return real 30-day operational impact metrics derived strictly from PurchaseOrders and AnalysisSnapshots."""
    now = utcnow()
    cutoff = now - timedelta(days=int(days))

    orders = db.scalars(
        select(PurchaseOrder)
        .where(
            PurchaseOrder.store_id == store.id,
            PurchaseOrder.created_at >= cutoff,
            PurchaseOrder.status != "cancelled",
        )
        .order_by(PurchaseOrder.created_at.asc(), PurchaseOrder.id.asc())
    ).all()
    orders_used_count = len(orders)
    total_ordered_vnd = round(sum(float(o.total_cost_vnd or 0.0) for o in orders), 2)
    estimated_hours_saved = round(orders_used_count * 0.375, 1)
    time_saved_note = (
        "Ước tính tiết kiệm ~22,5 phút lập đơn cho mỗi đợt nhập đã chốt so với rà thủ công."
    )

    override_rows = db.scalars(
        select(StoreSkuOverride).where(StoreSkuOverride.store_id == store.id)
    ).all()
    sku_overrides = {
        row.sku: {
            "supplier_name": row.supplier_name,
            "purchase_unit_cost": row.purchase_unit_cost,
            "pack_size": row.pack_size,
            "minimum_order_qty": row.minimum_order_qty,
        }
        for row in override_rows
    }

    # Query lightweight snapshot metadata first to avoid deserializing multi-MB JSON blobs for skipped days
    snap_meta_rows = db.execute(
        select(AnalysisSnapshot.id, AnalysisSnapshot.upload_id, AnalysisSnapshot.created_at)
        .where(
            AnalysisSnapshot.store_id == store.id,
            AnalysisSnapshot.created_at >= cutoff,
        )
        .order_by(AnalysisSnapshot.created_at.asc(), AnalysisSnapshot.id.asc())
    ).all()

    if not snap_meta_rows:
        latest_meta = db.execute(
            select(AnalysisSnapshot.id, AnalysisSnapshot.upload_id, AnalysisSnapshot.created_at)
            .where(AnalysisSnapshot.store_id == store.id)
            .order_by(AnalysisSnapshot.created_at.desc(), AnalysisSnapshot.id.desc())
            .limit(1)
        ).all()
        snap_meta_rows = list(latest_meta)

    # Deduplicate same-day snapshots when multiple calendar days exist so the trend stays readable.
    distinct_days = {
        (as_utc(row.created_at) or now).astimezone(_VN_TZ).date() for row in snap_meta_rows
    }
    if len(distinct_days) >= 2:
        by_day: dict[str, Any] = {}
        for row in snap_meta_rows:
            day_key = (as_utc(row.created_at) or now).astimezone(_VN_TZ).date().isoformat()
            by_day[day_key] = row
        selected_meta = [by_day[k] for k in sorted(by_day.keys())]
    else:
        selected_meta = list(snap_meta_rows)

    if len(selected_meta) > 8:
        indices = [0] + [
            round(i * (len(selected_meta) - 1) / 7) for i in range(1, 7)
        ] + [len(selected_meta) - 1]
        seen_idx: set[int] = set()
        dedup_idx = [idx for idx in indices if not (idx in seen_idx or seen_idx.add(idx))]
        selected_meta = [selected_meta[idx] for idx in dedup_idx]

    selected_ids = [int(row.id) for row in selected_meta]
    selected_upload_ids = [int(row.upload_id) for row in selected_meta if row.upload_id is not None]
    snaps_by_id = (
        {
            s.id: s
            for s in db.scalars(
                select(AnalysisSnapshot).where(AnalysisSnapshot.id.in_(selected_ids))
            ).all()
        }
        if selected_ids
        else {}
    )
    uploads_by_id = (
        {
            u.id: u
            for u in db.scalars(
                select(DatasetUpload).where(DatasetUpload.id.in_(selected_upload_ids))
            ).all()
        }
        if selected_upload_ids
        else {}
    )
    selected_snaps = [snaps_by_id[sid] for sid in selected_ids if sid in snaps_by_id]

    trend_points: list[ImpactTrendPointOut] = []
    span_days = 0.0
    if len(selected_snaps) >= 2:
        first_ts = as_utc(selected_snaps[0].created_at) or now
        last_ts = as_utc(selected_snaps[-1].created_at) or now
        span_days = max(0.0, (last_ts - first_ts).total_seconds() / 86400.0)

    for idx, snap in enumerate(selected_snaps):
        ts = as_utc(snap.created_at) or now
        vn_dt = ts.astimezone(_VN_TZ)
        snap_upload = uploads_by_id.get(snap.upload_id) if snap.upload_id is not None else None
        overstock_cap, low_cnt, total_skus, low_rate = _snapshot_health_metrics(
            snap, snap_upload, sku_overrides
        )
        if idx == 0:
            label = "Đầu kỳ"
        elif span_days >= 14.0 and len(selected_snaps) <= 6:
            week_num = max(1, round((ts - (as_utc(selected_snaps[0].created_at) or now)).total_seconds() / (7 * 86400.0)))
            label = f"Tuần {week_num}"
        else:
            label = vn_dt.strftime("%d/%m")
        trend_points.append(
            ImpactTrendPointOut(
                label=label,
                captured_at=ts,
                overstock_capital_vnd=overstock_cap,
                low_stock_count=low_cnt,
                total_skus=total_skus,
                low_stock_rate_pct=low_rate,
            )
        )

    has_baseline = len(trend_points) >= 2
    current_overstock = trend_points[-1].overstock_capital_vnd if trend_points else 0.0
    current_low_rate = trend_points[-1].low_stock_rate_pct if trend_points else 0.0

    baseline_overstock = trend_points[0].overstock_capital_vnd if has_baseline else None
    overstock_delta = (
        round(current_overstock - baseline_overstock, 2)
        if has_baseline and baseline_overstock is not None
        else None
    )
    baseline_low_rate = trend_points[0].low_stock_rate_pct if has_baseline else None
    low_rate_delta = (
        round(current_low_rate - baseline_low_rate, 1)
        if has_baseline and baseline_low_rate is not None
        else None
    )

    baseline_note = (
        f"So sánh từ mốc đầu kỳ ({trend_points[0].captured_at.astimezone(_VN_TZ).strftime('%d/%m/%Y')}) "
        f"đến lần đồng bộ gần nhất ({trend_points[-1].captured_at.astimezone(_VN_TZ).strftime('%d/%m/%Y')})."
        if has_baseline
        else "Đang ghi nhận mốc đầu kỳ từ lần đồng bộ đầu tiên. Mức thay đổi vốn tồn và tỷ lệ thiếu hàng sẽ hiển thị sau các lần đồng bộ tiếp theo."
    )
    methodology_note = (
        "Số liệu được tổng hợp trực tiếp từ lịch sử đồng bộ và các đợt đơn nhập đã chốt trong hệ thống; "
        "kết quả kinh doanh thực tế còn phụ thuộc sức mua và quyết định vận hành của cửa hàng."
    )

    return DashboardImpactOut(
        window_days=int(days),
        orders_used_count=orders_used_count,
        total_ordered_vnd=total_ordered_vnd,
        estimated_hours_saved=estimated_hours_saved,
        time_saved_assumption_note=time_saved_note,
        snapshot_count=len(snap_meta_rows),
        has_baseline_comparison=has_baseline,
        current_overstock_capital_vnd=current_overstock,
        baseline_overstock_capital_vnd=baseline_overstock,
        overstock_capital_delta_vnd=overstock_delta,
        current_low_stock_rate_pct=current_low_rate,
        baseline_low_stock_rate_pct=baseline_low_rate,
        low_stock_rate_delta_pct=low_rate_delta,
        overstock_trend=trend_points,
        baseline_note=baseline_note,
        methodology_note=methodology_note,
    )


def _collect_pending_pos_by_sku(db: Session, store_id: int) -> dict[str, list[InventoryPendingPoOut]]:
    """Collect open KiotViet draft purchase orders pushed from RetailPilot grouped by SKU."""
    recent_orders = db.scalars(
        select(PurchaseOrder)
        .where(PurchaseOrder.store_id == store_id)
        .order_by(PurchaseOrder.created_at.desc(), PurchaseOrder.id.desc())
        .limit(30)
    ).all()

    by_sku: dict[str, list[InventoryPendingPoOut]] = {}
    for order in recent_orders:
        sync_map = order.kiotviet_po_sync_json if isinstance(order.kiotviet_po_sync_json, dict) else {}
        if not sync_map:
            continue
        draft_suppliers: dict[str, dict] = {}
        for sup_key, entry in sync_map.items():
            if not isinstance(entry, dict):
                continue
            if str(entry.get("status") or "").strip().lower() == "draft":
                draft_suppliers[str(sup_key).strip()] = entry
        if not draft_suppliers:
            continue

        for grp in order.supplier_groups_json or []:
            if not isinstance(grp, dict):
                continue
            sup_name = str(grp.get("supplier") or "").strip()
            entry = draft_suppliers.get(sup_name)
            if not entry:
                continue
            po_code = str(entry.get("po_code") or f"PO-{order.id:05d}").strip()
            display_supplier = str(entry.get("supplier_name") or sup_name).strip()
            for item in grp.get("items") or []:
                if not isinstance(item, dict):
                    continue
                sku = str(item.get("sku") or "").strip()
                try:
                    qty = int(round(float(item.get("order_qty") or 0)))
                except (TypeError, ValueError):
                    qty = 0
                if not sku or qty <= 0:
                    continue
                by_sku.setdefault(sku, []).append(
                    InventoryPendingPoOut(
                        po_code=po_code,
                        order_id=order.id,
                        supplier_name=display_supplier,
                        qty=qty,
                        status="draft",
                        created_at=order.created_at,
                    )
                )
    return by_sku


@router.get("/inventory", response_model=InventoryOut)
def get_inventory(
    horizon_days: int | None = Depends(_parse_horizon_query),
    status_filter: Literal["all", "low", "overstock", "healthy", "incoming"] = Query(
        default="all", alias="status"
    ),
    q: str = Query(default=""),
    supplier: str = Query(default=""),
    user: User = Depends(get_current_user),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> InventoryOut:
    """Return store-wide inventory status buckets, coverage scope, supplier list, and filtered SKU rows."""
    ctx = _prepare_horizon_context(db, store, horizon_days)
    is_owner = (getattr(user, "role", "owner") or "owner").strip().lower() == "owner"
    pending_pos_by_sku = _collect_pending_pos_by_sku(db, store.id)

    counts = {"low": 0, "overstock": 0, "healthy": 0, "incoming": 0}
    overstock_capital_vnd = 0.0
    total_capital_vnd = 0.0
    suppliers_set: set[str] = set()
    all_rows: list[InventoryItemOut] = []

    for sku, m in ctx.meta.items():
        bucket = _classify_inventory_status(m)
        counts[bucket] += 1
        inc_qty = int(m["incoming_stock"])
        if inc_qty > 0:
            counts["incoming"] += 1

        sup_name = str(m["supplier"])
        suppliers_set.add(sup_name)

        raw_cost = float(m["purchase_unit_cost"])
        raw_price = float(m["ref_price"])
        is_neg_margin = raw_cost > 0 and (raw_price - raw_cost) <= 0.0
        raw_capital = round(float(m["capital_vnd"]), 2)
        if is_owner:
            total_capital_vnd += raw_capital
            if bucket == "overstock":
                overstock_capital_vnd += raw_capital

        # Compute factual replenishment suggestion matching optimizer floor/pack/MOQ rules
        demand_ceil = int(math.ceil(max(0.0, float(m["scaled_demand"]))))
        available_qty = int(round(float(m["opening_stock"]))) + inc_qty
        unmet_need = max(0, demand_ceil - available_qty)
        pack_sz = max(1, int(m["pack_size"]))
        moq = max(1, int(m["minimum_order_qty"]))
        suggested_qty = 0
        if not is_neg_margin and bucket != "overstock" and unmet_need > 0:
            floored = (unmet_need // pack_sz) * pack_sz
            if floored >= moq:
                suggested_qty = floored
            elif bucket == "low":
                suggested_qty = max(moq, pack_sz)

        suggested_cost = round(suggested_qty * raw_cost, 2) if (is_owner and suggested_qty > 0) else 0.0

        all_rows.append(
            InventoryItemOut(
                sku=sku,
                product_name=str(m["product_name"]),
                unit=str(m["unit"]),
                supplier=sup_name,
                status=bucket,
                opening_stock=float(m["opening_stock"]),
                incoming_stock=inc_qty,
                days_of_cover=float(m["days_of_cover"]),
                capital_vnd=raw_capital if is_owner else 0.0,
                purchase_unit_cost=round(raw_cost, 2) if is_owner else 0.0,
                ref_price=round(raw_price, 2) if is_owner else 0.0,
                pack_size=pack_sz,
                minimum_order_qty=moq,
                scaled_demand=float(m["scaled_demand"]),
                reason=str(m["reason"]),
                is_negative_margin=is_neg_margin if is_owner else False,
                suggested_order_qty=suggested_qty,
                suggested_order_cost_vnd=suggested_cost,
                pending_pos=pending_pos_by_sku.get(sku, []),
            )
        )

    status_rank = {"low": 0, "overstock": 1, "healthy": 2}
    all_rows.sort(
        key=lambda item: (
            status_rank[item.status],
            item.days_of_cover if item.status == "low" else -item.capital_vnd,
            item.sku,
        )
    )

    q_norm = q.strip().casefold()
    sup_norm = supplier.strip().casefold()

    filtered: list[InventoryItemOut] = []
    for item in all_rows:
        if status_filter == "incoming":
            if item.incoming_stock <= 0:
                continue
        elif status_filter != "all" and item.status != status_filter:
            continue
        if sup_norm and item.supplier.casefold() != sup_norm:
            continue
        if q_norm:
            haystack = f"{item.sku} {item.product_name} {item.supplier}".casefold()
            if q_norm not in haystack:
                continue
        filtered.append(item)

    analyzed_count = len(all_rows)
    total_catalog = analyzed_count
    missing_cost_count = 0
    unsold_count = 0
    if not store.is_demo_mode:
        pos_conn = db.scalar(select(PosConnection).where(PosConnection.store_id == store.id))
        diag = (
            pos_conn.last_sync_diagnostics_json
            if pos_conn and isinstance(pos_conn.last_sync_diagnostics_json, dict)
            else None
        )
        if diag:
            try:
                missing_cost_count = max(0, int(diag.get("skipped_missing_cost_count") or 0))
            except (TypeError, ValueError):
                missing_cost_count = 0
            try:
                unsold_count = max(0, int(diag.get("skipped_unsold_count") or 0))
            except (TypeError, ValueError):
                unsold_count = 0
            try:
                raw_total = int(diag.get("total_catalog_skus") or 0)
                total_catalog = max(analyzed_count, raw_total)
            except (TypeError, ValueError):
                total_catalog = max(analyzed_count, analyzed_count + missing_cost_count + unsold_count)

    coverage = InventoryCoverageOut(
        total_catalog_skus=total_catalog,
        analyzed_skus=analyzed_count,
        missing_cost_count=missing_cost_count,
        unsold_count=unsold_count,
        needs_review_count=max(0, total_catalog - analyzed_count),
        is_demo_mode=bool(store.is_demo_mode),
    )

    return InventoryOut(
        horizon_days=ctx.horizon_days,
        counts=InventoryCountsOut(
            all=analyzed_count,
            low=counts["low"],
            overstock=counts["overstock"],
            healthy=counts["healthy"],
            incoming=counts["incoming"],
        ),
        overstock_capital_vnd=round(overstock_capital_vnd, 2),
        total_capital_vnd=round(total_capital_vnd, 2),
        coverage=coverage,
        suppliers=sorted(suppliers_set),
        items=filtered,
    )


def _build_forecast_insights(
    *,
    horizon_days: int,
    delta_pct: float | None,
    baseline_label: str,
    demand_items: list[ForecastDemandItemOut],
) -> list[ForecastInsightOut]:
    insights: list[ForecastInsightOut] = []

    if delta_pct is not None and baseline_label:
        abs_str = f"{abs(delta_pct):.1f}".replace(".", ",")
        if abs(delta_pct) <= 3.0:
            dir_text = "tăng" if delta_pct >= 0 else "giảm"
            insights.append(
                ForecastInsightOut(
                    tone="positive",
                    title="Nhu cầu tương đối ổn định",
                    detail=f"Doanh thu dự báo {dir_text} khoảng {abs_str}% {baseline_label}.",
                )
            )
        elif delta_pct > 3.0:
            insights.append(
                ForecastInsightOut(
                    tone="positive",
                    title="Nhu cầu có xu hướng tăng",
                    detail=f"Doanh thu dự báo tăng khoảng {abs_str}% {baseline_label} — nên chuẩn bị đủ hàng bán chạy.",
                )
            )
        else:
            insights.append(
                ForecastInsightOut(
                    tone="warning",
                    title="Nhu cầu có dấu hiệu chững lại",
                    detail=f"Doanh thu dự báo giảm khoảng {abs_str}% {baseline_label} — ưu tiên nhập gọn theo sức bán.",
                )
            )

    shortage_items = [
        it
        for it in demand_items
        if it.shortage_with_incoming > 0 and not it.is_negative_margin
    ]
    if shortage_items:
        top_names = ", ".join(it.product_name for it in shortage_items[:3])
        extra = f" và {len(shortage_items) - 3} mặt hàng khác" if len(shortage_items) > 3 else ""
        insights.append(
            ForecastInsightOut(
                tone="danger",
                title="Một số hàng bán tốt có nguy cơ thiếu",
                detail=f"Cần chú ý {top_names}{extra} đang thiếu hàng so với nhu cầu {horizon_days} ngày tới.",
            )
        )

    incoming_items = [it for it in demand_items if it.incoming_stock > 0]
    if incoming_items:
        insights.append(
            ForecastInsightOut(
                tone="neutral",
                title="Kiểm tra hàng đang chờ nhận",
                detail=(
                    f"Có {len(incoming_items)} mặt hàng đang có phiếu tạm chờ nhập trên KiotViet — "
                    "đối chiếu tiến độ giao hàng trước khi đặt bổ sung."
                ),
            )
        )

    overstock_items = [it for it in demand_items if it.status == "overstock"]
    if overstock_items:
        insights.append(
            ForecastInsightOut(
                tone="warning",
                title="Hạn chế bổ sung hàng tồn nhiều",
                detail=(
                    f"Có {len(overstock_items)} mặt hàng đang tồn đủ bán dài ngày — "
                    "ưu tiên sử dụng vốn cho nhóm hàng chưa đáp ứng đủ nhu cầu dự báo."
                ),
            )
        )

    return insights[:4]


@router.get("/forecast", response_model=ForecastOut)
def get_forecast(
    horizon_days: int | None = Depends(_parse_horizon_query),
    risk_level: Literal["conservative", "expected", "optimistic"] = Query(default="expected"),
    user: User = Depends(get_current_user),
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> ForecastOut:
    """Return horizon-scaled sales forecast, real demand scenarios, demand table, insights, and reliability."""
    is_owner = (getattr(user, "role", "owner") or "owner").strip().lower() == "owner"
    effective_horizon = _resolve_horizon_days(horizon_days, store)
    snap, upload, sku_overrides = _load_active_snapshot_context(db, store)
    snapshot_dict = _build_snapshot_dict(snap, upload)

    # Evaluate all 3 real engine demand scenarios (conservative / expected / optimistic)
    scenario_defs: tuple[tuple[Literal["conservative", "expected", "optimistic"], str, str], ...] = (
        ("conservative", "An toàn", "Chuẩn bị theo mức nhu cầu thấp hơn."),
        ("expected", "Kỳ vọng", "Sử dụng mức dự báo trung tâm."),
        ("optimistic", "Mở rộng", "Chuẩn bị cho kịch bản nhu cầu cao hơn."),
    )
    scenarios_out: list[ForecastScenarioSummaryOut] = []
    active_meta: dict[str, dict] = {}
    for rl, label, desc in scenario_defs:
        _, rl_meta = scale_horizon_items(
            snapshot_dict,
            horizon_days=effective_horizon,
            risk_level=rl,
            sku_overrides=sku_overrides,
        )
        rl_rev = _projected_revenue_vnd(rl_meta)
        scenarios_out.append(
            ForecastScenarioSummaryOut(
                risk_level=rl,
                label=label,
                description=desc,
                projected_revenue_vnd=rl_rev,
            )
        )
        if rl == risk_level:
            active_meta = rl_meta

    projected_rev = _projected_revenue_vnd(active_meta)
    projected_units = round(sum(float(m["scaled_demand"]) for m in active_meta.values()), 1)
    achievable_stock_only = round(
        sum(
            min(float(m["scaled_demand"]), float(m["opening_stock"])) * float(m["ref_price"])
            for m in active_meta.values()
        ),
        2,
    )
    achievable_with_incoming = round(
        sum(
            min(float(m["scaled_demand"]), float(m["opening_stock"]) + int(m["incoming_stock"]))
            * float(m["ref_price"])
            for m in active_meta.values()
        ),
        2,
    )

    chart_points = _build_chart_points(snapshot_dict, active_meta, effective_horizon, projected_rev)
    complete_months_count = len((snapshot_dict.get("forecast") or {}).get("complete_months") or [])
    last_actual = next((pt for pt in reversed(chart_points) if pt.kind == "actual"), None)
    if last_actual and last_actual.revenue_vnd > 0:
        comparison_delta_pct = round(
            ((projected_rev - last_actual.revenue_vnd) / last_actual.revenue_vnd) * 100.0,
            1,
        )
        comparison_baseline_label = (
            "so với trung bình 3 tháng gần nhất"
            if complete_months_count >= 3
            else "so với trung bình lịch sử"
        )
    else:
        comparison_delta_pct = None
        comparison_baseline_label = ""

    fc_by_sku = {
        str(r["sku"]): r
        for r in ((snapshot_dict.get("forecast") or {}).get("sku_forecasts") or [])
        if isinstance(r, dict) and r.get("sku")
    }

    demand_items: list[ForecastDemandItemOut] = []
    fast_movers: list[ForecastFastMoverOut] = []
    slowing_items: list[ForecastSlowingItemOut] = []

    for sku, m in active_meta.items():
        scaled_qty = float(m["scaled_demand"])
        opening_stock = float(m["opening_stock"])
        incoming_stock = int(m["incoming_stock"])
        ref_price = float(m["ref_price"])
        raw_cost = float(m["purchase_unit_cost"])
        bucket = _classify_inventory_status(m)
        is_neg_margin = raw_cost > 0 and (ref_price - raw_cost) <= 0.0
        proj_rev_sku = round(scaled_qty * ref_price, 2)

        shortage_no_inc = round(max(0.0, scaled_qty - opening_stock), 1)
        shortage_with_inc = round(max(0.0, scaled_qty - opening_stock - incoming_stock), 1)

        demand_ceil = int(math.ceil(max(0.0, scaled_qty)))
        available_qty = int(round(opening_stock)) + incoming_stock
        unmet_need = max(0, demand_ceil - available_qty)
        pack_sz = max(1, int(m["pack_size"]))
        moq = max(1, int(m["minimum_order_qty"]))
        suggested_qty = 0
        if not is_neg_margin and bucket != "overstock" and unmet_need > 0:
            floored = (unmet_need // pack_sz) * pack_sz
            if floored >= moq:
                suggested_qty = floored
            elif bucket == "low":
                suggested_qty = max(moq, pack_sz)

        raw_source = str((fc_by_sku.get(sku) or {}).get("selected_source") or "").strip()
        selected_model = _format_selected_source_label(
            raw_source,
            bool(snapshot_dict.get("short_history_fallback")),
        )

        demand_items.append(
            ForecastDemandItemOut(
                sku=sku,
                product_name=str(m["product_name"]),
                unit=str(m["unit"]),
                supplier=str(m["supplier"]),
                status=bucket,
                projected_qty=round(scaled_qty, 1),
                projected_revenue_vnd=proj_rev_sku,
                opening_stock=opening_stock,
                incoming_stock=incoming_stock,
                days_of_cover=float(m["days_of_cover"]),
                shortage_without_incoming=shortage_no_inc,
                shortage_with_incoming=shortage_with_inc,
                is_negative_margin=is_neg_margin if is_owner else False,
                suggested_order_qty=suggested_qty,
                pack_size=pack_sz,
                minimum_order_qty=moq,
                selected_model=selected_model,
                reason=str(m["reason"]),
            )
        )

        if scaled_qty > 0:
            fast_movers.append(
                ForecastFastMoverOut(
                    sku=sku,
                    product_name=str(m["product_name"]),
                    unit=str(m["unit"]),
                    projected_qty=round(scaled_qty, 1),
                    projected_revenue_vnd=proj_rev_sku,
                    reason=str(m["reason"]),
                )
            )
        if bucket == "overstock":
            slowing_items.append(
                ForecastSlowingItemOut(
                    sku=sku,
                    product_name=str(m["product_name"]),
                    unit=str(m["unit"]),
                    opening_stock=opening_stock,
                    days_of_cover=float(m["days_of_cover"]),
                    capital_vnd=round(float(m["capital_vnd"]), 2),
                )
            )

    demand_items.sort(key=lambda item: (-item.projected_revenue_vnd, -item.projected_qty, item.sku))
    fast_movers.sort(key=lambda item: (-item.projected_revenue_vnd, -item.projected_qty, item.sku))
    slowing_items.sort(key=lambda item: (-item.capital_vnd, -item.days_of_cover, item.sku))

    active_upload = (
        db.scalar(
            select(DatasetUpload).where(
                DatasetUpload.id == store.active_upload_id,
                DatasetUpload.store_id == store.id,
            )
        )
        if store.active_upload_id is not None
        else None
    )
    pos_conn = (
        db.scalar(select(PosConnection).where(PosConnection.store_id == store.id))
        if not store.is_demo_mode
        else None
    )
    effective_pos_source = (
        (active_upload.pos_source if active_upload else None)
        or store.pos_source
        or "excel"
    )
    is_live_pos_connected = bool(
        pos_conn is not None
        and not pos_conn.use_test_mode
        and bool(pos_conn.retailer_name or pos_conn.client_id_encrypted)
        and effective_pos_source == (pos_conn.provider or "kiotviet")
    )
    updated_at = (
        pos_conn.last_synced_at
        if is_live_pos_connected and pos_conn and pos_conn.last_synced_at
        else None
    ) or (snap.created_at if snap else None)

    reliability = _build_reliability(
        snapshot_dict,
        effective_horizon,
        analyzed_sku_count=len(demand_items),
        is_demo_mode=bool(store.is_demo_mode),
        pos_source=effective_pos_source,
        pos_connected=is_live_pos_connected,
        updated_at=updated_at,
    )
    insights = _build_forecast_insights(
        horizon_days=effective_horizon,
        delta_pct=comparison_delta_pct,
        baseline_label=comparison_baseline_label,
        demand_items=demand_items,
    )

    return ForecastOut(
        horizon_days=effective_horizon,
        risk_level=risk_level,
        projected_revenue_vnd=projected_rev,
        achievable_revenue_stock_only_vnd=achievable_stock_only,
        achievable_revenue_with_incoming_vnd=achievable_with_incoming,
        comparison_baseline_label=comparison_baseline_label,
        comparison_delta_pct=comparison_delta_pct,
        projected_units=projected_units,
        analyzed_sku_count=len(demand_items),
        scenarios=scenarios_out,
        chart_points=chart_points,
        demand_items=demand_items,
        insights=insights,
        fast_movers=fast_movers[:8],
        slowing_items=slowing_items[:8],
        reliability=reliability,
    )
