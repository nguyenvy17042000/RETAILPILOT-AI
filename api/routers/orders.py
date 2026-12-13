"""2-step purchase order builder, confirmation, and Zalo/Excel/PDF export endpoints."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import logging
import threading
from typing import Any
import urllib.error

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import JSONResponse
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from api.auth import (
    get_app_settings,
    get_current_store,
    get_current_user,
    require_active_subscription,
    require_paid_plan_for_kiotviet,
    require_store_owner,
)
from api.db import get_db
from api.models import (
    AnalysisSnapshot,
    DatasetUpload,
    PosConnection,
    PurchaseOrder,
    Store,
    Subscription,
    User,
    utcnow,
)
from api.routers.dashboard import (
    _build_snapshot_dict,
    _classify_inventory_status,
    _load_active_snapshot_context,
)
from api.schemas import (
    KiotVietPoSyncEntryOut,
    OrderBudgetComparisonTierOut,
    OrderCompareBudgetsRequest,
    OrderCompareBudgetsResponse,
    OrderCreateRequest,
    OrderOptimizeRequest,
    OrderOptimizeResponse,
    OrderPlanItemOut,
    OrderPreviewExportRequest,
    OrderPushKiotVietRequest,
    OrderPushKiotVietResponse,
    OrderReceiveRequest,
    OrderReceiveResponse,
    OrderReconcileKiotVietResponse,
    OrderZaloTextOut,
    PresetOptionOut,
    PurchaseOrderOut,
    SupplierGroupOut,
    ZaloSupplierGroupOut,
)
from api.services.copilot_service import format_vnd_compact, sanitize_plain_vietnamese
from api.services.engine_adapter import DEFAULT_SUPPLIER_LABEL, _json_safe, scale_horizon_items
from api.services.seasonal_advisory import build_seasonal_advisory
from api.services.feature_flags import is_feature_enabled, resolve_effective_plan_code
from api.services.kiotviet_po_service import (
    KiotVietPoUpstreamError,
    KiotVietPoValidationError,
    _map_kiotviet_po_status,
    build_kiotviet_import_excel_bytes,
    build_kiotviet_import_zip_bytes,
    find_existing_kiotviet_pos_for_order,
    push_supplier_draft_po_to_kiotviet,
    resolve_kiotviet_supplier,
    slugify_ascii_filename,
)
from api.services.pdf_export import build_purchase_order_pdf_bytes
from api.services.pos_sync_service import (
    KIOTVIET_API_BASE,
    _kiotviet_fetch_all_pages,
    _kiotviet_get_json,
    _kiotviet_get_token,
    _safe_float,
    decrypt_credentials,
)
from api.services.rate_limit import enforce_rate_limit
from src.optimizer import (
    OptimizationResult,
    ScenarioParams,
    evaluate_manual_plan,
    solve_ortools_mip,
)
from src.simulator import build_audit_payload, compute_approval_stamp, export_order_excel_bytes

router = APIRouter(prefix="/orders", tags=["orders"])
logger = logging.getLogger("retailpilot.orders")
_KIOTVIET_PUSH_LOCK = threading.Lock()
_KIOTVIET_PUSH_IN_FLIGHT: set[tuple[int, str]] = set()
_KIOTVIET_CREATING_STALE_SECONDS = 120

_VN_TZ = timezone(timedelta(hours=7))

_PLAN_DF_COLUMNS = [
    "sku",
    "product_name",
    "unit",
    "base_demand",
    "demand",
    "opening_stock",
    "incoming_stock",
    "order_arrival",
    "delivery_violation",
    "pack_size",
    "minimum_order_qty",
    "cost_source",
    "pack_violation",
    "stock_cost",
    "unmet_need",
    "adj_cost",
    "adj_price",
    "unit_profit",
    "roi_pct",
    "is_negative_margin",
    "buy_qty",
    "purchase_cost",
    "sold_qty",
    "sold_from_stock",
    "sold_from_buy",
    "unmet_qty",
    "over_order_qty",
    "revenue",
    "gross_profit",
]


@dataclass
class _ComputedOrderPlan:
    response: OrderOptimizeResponse
    opt_result: OptimizationResult | None
    upload: DatasetUpload | None
    inventory_confirmed: bool
    purchase_terms_confirmed: bool


def _format_vn_date(dt: datetime | None) -> str:
    if dt is None:
        local_dt = datetime.now(_VN_TZ)
    elif dt.tzinfo is None:
        local_dt = dt.replace(tzinfo=timezone.utc).astimezone(_VN_TZ)
    else:
        local_dt = dt.astimezone(_VN_TZ)
    return local_dt.strftime("%d/%m/%Y")


def format_zalo_group_text(
    *,
    store_name: str,
    order_date: datetime | None,
    horizon_days: int,
    supplier: str,
    items: list[dict[str, Any]],
    group_total_vnd: float,
) -> str:
    """Format copy-ready Vietnamese Zalo order message for one supplier."""
    date_str = _format_vn_date(order_date)
    lines = [
        f"ĐƠN NHẬP HÀNG — {store_name} ({date_str}, dự kiến {horizon_days} ngày)",
        f"Nhà cung cấp: {supplier}",
    ]
    for it in items:
        qty = int(it["order_qty"])
        subtotal = float(it["subtotal_vnd"])
        lines.append(
            f"- {it['product_name']}: {qty} {it['unit']} ({format_vnd_compact(subtotal)})"
        )
    lines.append(f"Tổng tạm tính: {format_vnd_compact(group_total_vnd)}")
    return sanitize_plain_vietnamese("\n".join(lines))


def _build_presets(recommended_spend: float) -> dict[str, PresetOptionOut]:
    saving_budget = float(max(100_000, round(0.70 * recommended_spend, -3)))
    balanced_budget = float(max(saving_budget, round(recommended_spend, -3)))
    strong_budget = float(max(balanced_budget, round(1.30 * recommended_spend, -3)))
    return {
        "saving": PresetOptionOut(
            budget_vnd=saving_budget,
            label="Tiết kiệm",
            description="Ưu tiên hàng cần nhập gấp",
        ),
        "balanced": PresetOptionOut(
            budget_vnd=balanced_budget,
            label="Cân bằng",
            description="Hướng tới đáp ứng nhu cầu dự báo",
        ),
        "strong": PresetOptionOut(
            budget_vnd=strong_budget,
            label="Mở rộng",
            description="Thêm vốn để dự phòng nhu cầu",
        ),
    }


def _format_days_plain(days: float) -> str:
    if days >= 90:
        return "trên 90 ngày"
    if abs(days - round(days)) < 1e-6:
        return f"{int(round(days))} ngày"
    return f"{days:.1f}".replace(".", ",") + " ngày"


def _explain_order_item_decision(
    *,
    buy_qty: int,
    recommended_qty: int,
    ref_buy_qty: int,
    inv_status: str,
    unmet_need: int,
    demand: int,
    opening_stock: float,
    incoming_stock: int,
    days_of_cover: float,
    pack_size: int,
    minimum_order_qty: int,
    is_negative_margin: bool,
    delivery_violation: bool,
    delivery_in_period: bool,
    over_order_qty: int,
    unit: str,
    purchase_unit_cost: float,
    ref_price: float,
    horizon_days: int,
    is_manual_override: bool,
    fallback_reason: str,
) -> tuple[list[str], str]:
    """Derive deterministic, factual optimizer reason codes and plain-Vietnamese explanation."""
    if buy_qty > 0:
        if is_manual_override and buy_qty != recommended_qty:
            codes = ["manual_override"]
            if over_order_qty > 0:
                codes.append("over_demand")
                msg = (
                    f"Chỉnh thủ công từ {recommended_qty} lên {buy_qty} {unit} "
                    f"(vượt nhu cầu dự kiến {over_order_qty} {unit})."
                )
            elif buy_qty > recommended_qty:
                msg = f"Đã tăng thủ công từ gợi ý {recommended_qty} lên {buy_qty} {unit}."
            else:
                msg = f"Đã giảm thủ công từ gợi ý {recommended_qty} còn {buy_qty} {unit}."
            return codes, sanitize_plain_vietnamese(msg)

        if inv_status == "low":
            return (
                ["low_stock_priority"],
                sanitize_plain_vietnamese(
                    f"Còn đủ bán {_format_days_plain(days_of_cover)} · ưu tiên bổ sung trong ngân sách."
                ),
            )
        if unmet_need > 0:
            return (
                ["forecast_demand_gap"],
                sanitize_plain_vietnamese(
                    f"Dự kiến bán {demand} {unit} trong {horizon_days} ngày, cần nhập bù {buy_qty} {unit}."
                ),
            )
        return ["recommended_restock"], sanitize_plain_vietnamese(fallback_reason)

    # buy_qty == 0 (not selected for purchase)
    if is_manual_override and recommended_qty > 0:
        return (
            ["manual_zero"],
            sanitize_plain_vietnamese(
                f"Đã chỉnh tay về 0 (gợi ý ban đầu: {recommended_qty} {unit})."
            ),
        )

    if is_negative_margin:
        return (
            ["negative_margin"],
            sanitize_plain_vietnamese(
                f"Không đề xuất nhập do giá nhập ({format_vnd_compact(purchase_unit_cost)}) "
                f"cao hơn hoặc bằng giá bán ({format_vnd_compact(ref_price)})."
            ),
        )

    if delivery_violation or not delivery_in_period:
        return (
            ["late_delivery"],
            sanitize_plain_vietnamese(
                f"Hàng đặt mới dự kiến giao sau khung kế hoạch {horizon_days} ngày."
            ),
        )

    if unmet_need <= 0:
        if incoming_stock > 0 and opening_stock < demand:
            return (
                ["incoming_stock_covers"],
                sanitize_plain_vietnamese(
                    f"Đã có {incoming_stock} {unit} hàng đang về đủ bù nhu cầu {horizon_days} ngày."
                ),
            )
        if inv_status == "overstock":
            return (
                ["overstock"],
                sanitize_plain_vietnamese(
                    f"Tồn kho cao (đủ bán {_format_days_plain(days_of_cover)}) · tạm thời không nên nhập thêm."
                ),
            )
        return (
            ["sufficient_stock"],
            sanitize_plain_vietnamese(
                f"Tồn kho hiện tại đủ đáp ứng nhu cầu dự kiến {horizon_days} ngày."
            ),
        )

    # unmet_need > 0 and positive margin, yet optimizer chose 0
    valid_pack_qty = (max(0, unmet_need) // max(1, pack_size)) * max(1, pack_size)
    if valid_pack_qty < max(1, minimum_order_qty):
        return (
            ["moq_or_pack_not_met"],
            sanitize_plain_vietnamese(
                f"Nhu cầu cần bù ({unmet_need} {unit}) chưa đạt mức đặt tối thiểu "
                f"({minimum_order_qty} {unit}, quy cách {pack_size} {unit}/kiện)."
            ),
        )

    if ref_buy_qty > 0:
        return (
            ["budget_constrained"],
            sanitize_plain_vietnamese(
                "Chưa được phân bổ trong ngân sách hiện tại — hệ thống ưu tiên mặt hàng có hiệu quả vốn và mức độ cấp thiết cao hơn."
            ),
        )

    return (
        ["budget_constrained"],
        sanitize_plain_vietnamese(
            "Chưa được chọn nhập trong phương án hiện tại theo ngân sách đang chọn."
        ),
    )


def _build_plain_order_warnings(
    final_res: OptimizationResult,
    meta: dict[str, dict[str, Any]],
    effective_budget: float,
    horizon_days: int,
) -> list[str]:
    warnings: list[str] = []
    if not final_res.valid:
        for err in final_res.errors:
            clean = sanitize_plain_vietnamese(err)
            if clean:
                warnings.append(clean)
        return list(dict.fromkeys(warnings))

    purchase_cost = float(final_res.kpis.get("purchase_cost") or 0.0)
    if not final_res.kpis.get("budget_compliant", True) and purchase_cost > effective_budget + 1e-6:
        over_vnd = purchase_cost - effective_budget
        warnings.append(
            f"Tổng tiền nhập đang vượt mức vốn dự kiến khoảng {format_vnd_compact(over_vnd)}."
        )

    if not final_res.plan_df.empty:
        for row in final_res.plan_df.to_dict(orient="records"):
            sku = str(row["sku"])
            m = meta.get(sku, {})
            product_name = str(m.get("product_name") or row.get("product_name") or sku)
            unit = str(m.get("unit") or row.get("unit") or "Cái")
            buy_qty = int(row.get("buy_qty") or 0)
            over_qty = int(row.get("over_order_qty") or 0)
            unmet_need = int(row.get("unmet_need") or 0)
            is_neg = bool(row.get("is_negative_margin", False))
            pack_violation = bool(row.get("pack_violation", False))
            delivery_violation = bool(row.get("delivery_violation", False))

            if is_neg and buy_qty > 0:
                warnings.append(f"Cảnh báo giá nhập cao hơn giá bán ở {product_name}.")
            elif is_neg and unmet_need > 0:
                warnings.append(
                    f"Cảnh báo giá nhập cao hơn giá bán ở {product_name} — hệ thống tạm không đề xuất nhập."
                )

            if over_qty > 0:
                is_slow = (
                    _classify_inventory_status(m) == "overstock"
                    or float(m.get("monthly_demand") or 0.0) <= 0
                )
                if is_slow:
                    warnings.append(
                        f"Mặt hàng {product_name} gần đây bán rất ít — bạn nhớ kiểm tra lại số lượng."
                    )
                else:
                    warnings.append(
                        f"Mặt hàng {product_name} đang đặt vượt nhu cầu dự kiến {over_qty} {unit} — bạn nhớ kiểm tra lại số lượng."
                    )

            if pack_violation and buy_qty > 0:
                pack_sz = int(row.get("pack_size") or m.get("pack_size") or 1)
                moq = int(row.get("minimum_order_qty") or m.get("minimum_order_qty") or 1)
                warnings.append(
                    f"Số lượng đặt của {product_name} chưa khớp quy cách kiện ({pack_sz} {unit}/kiện) "
                    f"hoặc dưới mức tối thiểu ({moq} {unit})."
                )

            if delivery_violation and buy_qty > 0:
                warnings.append(
                    f"Mặt hàng {product_name} có thời gian giao dự kiến chậm hơn khung {horizon_days} ngày."
                )

    sanitized = [sanitize_plain_vietnamese(w) for w in warnings if w.strip()]
    return list(dict.fromkeys(sanitized))


def _compute_order_plan(
    db: Session,
    store: Store,
    payload: OrderOptimizeRequest,
    *,
    now: datetime | None = None,
) -> _ComputedOrderPlan:
    snap, upload, sku_overrides = _load_active_snapshot_context(db, store)
    snapshot_dict = _build_snapshot_dict(snap, upload)
    items, meta = scale_horizon_items(
        snapshot_dict,
        horizon_days=payload.horizon_days,
        risk_level=payload.risk_level,
        sku_overrides=sku_overrides,
    )

    if payload.include_skus is not None:
        include_set = set(payload.include_skus)
        items = [it for it in items if it.sku in include_set]
        meta = {it.sku: meta[it.sku] for it in items if it.sku in meta}

    # Apply transient request-level supplier overrides on top of saved StoreSkuOverride & upload terms.
    req_supplier_overrides = payload.supplier_overrides or {}
    for sku, m in meta.items():
        override_sup = req_supplier_overrides.get(sku)
        if override_sup and override_sup.strip():
            m["supplier"] = override_sup.strip()
        elif not str(m.get("supplier") or "").strip():
            m["supplier"] = DEFAULT_SUPPLIER_LABEL

    order_ts = now or utcnow()
    inv_confirmed = bool(upload.inventory_confirmed) if upload else False
    terms_confirmed = bool(upload.purchase_terms_confirmed) if upload else False

    missing_cost_count = 0
    if not store.is_demo_mode:
        pos_conn = db.scalar(select(PosConnection).where(PosConnection.store_id == store.id))
        if pos_conn is not None and isinstance(pos_conn.last_sync_diagnostics_json, dict):
            missing_cost_count = int(
                pos_conn.last_sync_diagnostics_json.get("skipped_missing_cost_count") or 0
            )

    if not items:
        fallback_spend = float(store.default_budget_vnd or 6_000_000)
        presets = _build_presets(fallback_spend)
        effective_budget = (
            float(payload.budget_vnd)
            if payload.preset_mode == "custom" and payload.budget_vnd
            else presets[payload.preset_mode].budget_vnd
        )
        empty_resp = OrderOptimizeResponse(
            horizon_days=payload.horizon_days,
            preset_mode=payload.preset_mode,
            effective_budget_vnd=effective_budget,
            recommended_full_spend_vnd=0.0,
            presets=presets,
            total_cost_vnd=0.0,
            remaining_budget_vnd=effective_budget,
            item_count=0,
            total_units=0,
            projected_revenue_vnd=0.0,
            projected_gross_profit_vnd=0.0,
            new_purchase_gross_profit_vnd=0.0,
            opening_stock_gross_profit_vnd=0.0,
            missing_cost_count=missing_cost_count,
            items=[],
            supplier_groups=[],
            warnings=["Chưa có mặt hàng nào hợp lệ trong phạm vi lập đơn."],
        )
        return _ComputedOrderPlan(
            response=empty_resp,
            opt_result=None,
            upload=upload,
            inventory_confirmed=inv_confirmed,
            purchase_terms_confirmed=terms_confirmed,
        )

    # Step 1: Unconstrained reference solve for recommended spend
    ref_res = solve_ortools_mip(
        items,
        ScenarioParams(
            name="ref",
            budget=1e12,
            demand_delta=0.0,
            risk_level=payload.risk_level,
        ),
        time_limit_ms=1500,
    )
    recommended_spend = float(ref_res.kpis.get("purchase_cost") or 0.0)
    if recommended_spend <= 0:
        recommended_spend = float(store.default_budget_vnd or 6_000_000)

    ref_buy_map: dict[str, int] = {}
    if ref_res.valid and not ref_res.plan_df.empty:
        ref_buy_map = {
            str(r["sku"]): int(r.get("buy_qty") or 0)
            for r in ref_res.plan_df.to_dict(orient="records")
        }

    # Step 2: 3 presets per Spec §6.2
    presets = _build_presets(recommended_spend)
    if payload.preset_mode == "custom":
        effective_budget = float(payload.budget_vnd or 0.0)
        demand_delta = 0.0
        scenario_label = f"Tùy chỉnh ({payload.horizon_days} ngày)"
    elif payload.preset_mode == "strong":
        effective_budget = presets["strong"].budget_vnd
        demand_delta = 0.25
        scenario_label = f"Mở rộng ({payload.horizon_days} ngày)"
    elif payload.preset_mode == "saving":
        effective_budget = presets["saving"].budget_vnd
        demand_delta = 0.0
        scenario_label = f"Tiết kiệm ({payload.horizon_days} ngày)"
    else:
        effective_budget = presets["balanced"].budget_vnd
        demand_delta = 0.0
        scenario_label = f"Cân bằng ({payload.horizon_days} ngày)"

    active_params = ScenarioParams(
        name=scenario_label,
        budget=effective_budget,
        demand_delta=demand_delta,
        risk_level=payload.risk_level,
    )

    # Step 3: Active preset solve
    base_res = solve_ortools_mip(items, active_params, time_limit_ms=1500)
    recommended_buy_map: dict[str, int] = {}
    if base_res.valid and not base_res.plan_df.empty:
        recommended_buy_map = {
            str(r["sku"]): int(r.get("buy_qty") or 0)
            for r in base_res.plan_df.to_dict(orient="records")
        }

    # Step 4: Optional manual overrides
    manual_overrides_map = payload.manual_overrides or {}
    if manual_overrides_map:
        valid_skus = {it.sku for it in items}
        manual_buy_map = dict(recommended_buy_map)
        for sku, qty in manual_overrides_map.items():
            if sku in valid_skus:
                manual_buy_map[sku] = int(qty)
        final_res = evaluate_manual_plan(items, active_params, manual_buy_map)
    else:
        final_res = base_res

    delivery_in_period_map = {it.sku: bool(it.delivery_in_period) for it in items}

    plan_items: list[OrderPlanItemOut] = []
    total_new_purchase_gp = 0.0
    total_opening_stock_gp = 0.0
    if final_res.valid and not final_res.plan_df.empty:
        for row in final_res.plan_df.to_dict(orient="records"):
            sku = str(row["sku"])
            m = meta[sku]
            buy_qty = int(row.get("buy_qty") or 0)
            rec_qty = int(recommended_buy_map.get(sku, 0))
            inv_status = _classify_inventory_status(m)
            sold_from_stock = int(row.get("sold_from_stock") or 0)
            sold_from_buy = int(row.get("sold_from_buy") or 0)
            adj_cost = round(float(row.get("adj_cost") or m["purchase_unit_cost"]), 2)
            adj_price = round(float(row.get("adj_price") or m["ref_price"]), 2)
            stock_cost = float(row.get("stock_cost") if row.get("stock_cost") is not None else adj_cost)
            new_buy_gp = round(sold_from_buy * (adj_price - adj_cost), 2)
            stock_gp = round(sold_from_stock * (adj_price - stock_cost), 2)
            total_new_purchase_gp += new_buy_gp
            total_opening_stock_gp += stock_gp

            pack_sz = int(row.get("pack_size") or m["pack_size"])
            moq = int(row.get("minimum_order_qty") or m["minimum_order_qty"])
            unmet_need = int(row.get("unmet_need") or 0)
            demand_qty = int(row.get("demand") or 0)
            over_qty = int(row.get("over_order_qty") or 0)
            is_neg = bool(row.get("is_negative_margin", False))
            deliv_viol = bool(row.get("delivery_violation", False))

            reason_codes, decision_reason = _explain_order_item_decision(
                buy_qty=buy_qty,
                recommended_qty=rec_qty,
                ref_buy_qty=int(ref_buy_map.get(sku, 0)),
                inv_status=inv_status,
                unmet_need=unmet_need,
                demand=demand_qty,
                opening_stock=float(m["opening_stock"]),
                incoming_stock=int(m["incoming_stock"]),
                days_of_cover=float(m["days_of_cover"]),
                pack_size=pack_sz,
                minimum_order_qty=moq,
                is_negative_margin=is_neg,
                delivery_violation=deliv_viol,
                delivery_in_period=delivery_in_period_map.get(sku, True),
                over_order_qty=over_qty,
                unit=str(m["unit"]),
                purchase_unit_cost=adj_cost,
                ref_price=adj_price,
                horizon_days=payload.horizon_days,
                is_manual_override=sku in manual_overrides_map,
                fallback_reason=str(m["reason"]),
            )

            plan_items.append(
                OrderPlanItemOut(
                    sku=sku,
                    product_name=str(m["product_name"]),
                    unit=str(m["unit"]),
                    supplier=str(m["supplier"]),
                    reason=sanitize_plain_vietnamese(str(m["reason"])),
                    inventory_status=inv_status,
                    reason_codes=reason_codes,
                    decision_reason=decision_reason,
                    opening_stock=float(m["opening_stock"]),
                    incoming_stock=int(m["incoming_stock"]),
                    days_of_cover=float(m["days_of_cover"]),
                    demand=demand_qty,
                    unmet_need=unmet_need,
                    recommended_qty=rec_qty,
                    order_qty=buy_qty,
                    over_order_qty=over_qty,
                    purchase_unit_cost=adj_cost,
                    ref_price=adj_price,
                    subtotal_vnd=round(float(row.get("purchase_cost") or 0.0), 2),
                    projected_gross_profit_vnd=round(float(row.get("gross_profit") or 0.0), 2),
                    new_purchase_gross_profit_vnd=new_buy_gp,
                    sold_from_stock=sold_from_stock,
                    sold_from_buy=sold_from_buy,
                    pack_size=pack_sz,
                    minimum_order_qty=moq,
                    is_negative_margin=is_neg,
                    pack_violation=bool(row.get("pack_violation", False)),
                    delivery_violation=deliv_viol,
                )
            )

    plan_items.sort(
        key=lambda it: (
            it.order_qty <= 0,
            it.days_of_cover,
            -it.subtotal_vnd,
            it.sku,
        )
    )

    # Step 5: Group ordered items (> 0) by effective supplier and pre-format Zalo text
    grouped_map: dict[str, list[OrderPlanItemOut]] = defaultdict(list)
    for item in plan_items:
        if item.order_qty > 0:
            grouped_map[item.supplier].append(item)

    supplier_groups: list[SupplierGroupOut] = []
    for supplier, grp_items in grouped_map.items():
        grp_items_sorted = sorted(grp_items, key=lambda it: (-it.subtotal_vnd, it.sku))
        grp_total = round(sum(it.subtotal_vnd for it in grp_items_sorted), 2)
        grp_units = sum(it.order_qty for it in grp_items_sorted)
        zalo_text = format_zalo_group_text(
            store_name=store.name,
            order_date=order_ts,
            horizon_days=payload.horizon_days,
            supplier=supplier,
            items=[it.model_dump() for it in grp_items_sorted],
            group_total_vnd=grp_total,
        )
        supplier_groups.append(
            SupplierGroupOut(
                supplier=supplier,
                item_count=len(grp_items_sorted),
                total_units=grp_units,
                total_vnd=grp_total,
                items=grp_items_sorted,
                zalo_text=zalo_text,
            )
        )
    supplier_groups.sort(key=lambda g: (-g.total_vnd, g.supplier))

    total_cost = round(float(final_res.kpis.get("purchase_cost") or 0.0), 2)
    remaining_budget = round(effective_budget - total_cost, 2)
    ordered_count = sum(1 for it in plan_items if it.order_qty > 0)
    total_units = sum(it.order_qty for it in plan_items)
    warnings = _build_plain_order_warnings(final_res, meta, effective_budget, payload.horizon_days)
    seasonal_adv = build_seasonal_advisory(meta)
    seasonal_sku_set = set(seasonal_adv.get("matched_skus") or [])
    seasonal_badge = str(seasonal_adv.get("badge_label") or "")
    if seasonal_sku_set and seasonal_badge:
        for it in plan_items:
            if it.sku in seasonal_sku_set and seasonal_badge not in (it.reason or ""):
                it.reason = f"{seasonal_badge} · {it.reason}" if it.reason else seasonal_badge

    opt_resp = OrderOptimizeResponse(
        horizon_days=payload.horizon_days,
        preset_mode=payload.preset_mode,
        effective_budget_vnd=effective_budget,
        recommended_full_spend_vnd=round(recommended_spend, 2),
        presets=presets,
        total_cost_vnd=total_cost,
        remaining_budget_vnd=remaining_budget,
        item_count=ordered_count,
        total_units=total_units,
        projected_revenue_vnd=round(float(final_res.kpis.get("revenue") or 0.0), 2),
        projected_gross_profit_vnd=round(float(final_res.kpis.get("gross_profit") or 0.0), 2),
        new_purchase_gross_profit_vnd=round(total_new_purchase_gp, 2),
        opening_stock_gross_profit_vnd=round(total_opening_stock_gp, 2),
        missing_cost_count=missing_cost_count,
        items=plan_items,
        supplier_groups=supplier_groups,
        warnings=warnings,
        seasonal_advisory=seasonal_adv,
    )
    return _ComputedOrderPlan(
        response=opt_resp,
        opt_result=final_res,
        upload=upload,
        inventory_confirmed=inv_confirmed,
        purchase_terms_confirmed=terms_confirmed,
    )


def _get_store_order(db: Session, store_id: int, order_id: int) -> PurchaseOrder:
    order = db.scalar(
        select(PurchaseOrder).where(
            PurchaseOrder.id == order_id,
            PurchaseOrder.store_id == store_id,
        )
    )
    if order is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy đơn nhập hàng này.",
        )
    return order


def _humanize_approval_stamp(raw_stamp: str | None) -> str:
    stamp = str(raw_stamp or "").strip()
    if not stamp:
        return ""
    upper = stamp.upper()
    if "ĐÃ CHỈNH TAY" in upper:
        return "Đã chốt đơn (có điều chỉnh số lượng)"
    if upper.startswith("ĐÃ PHÊ DUYỆT"):
        return "Đã chốt đơn (theo đề xuất hệ thống)"
    return sanitize_plain_vietnamese(stamp)


def _serialize_order(order: PurchaseOrder) -> PurchaseOrderOut:
    audit_cfg = (order.audit_payload_json or {}).get("config") or {}
    raw_warnings = audit_cfg.get("warnings") or []
    warnings = [sanitize_plain_vietnamese(str(w)) for w in raw_warnings if str(w).strip()]
    raw_sync = getattr(order, "kiotviet_po_sync_json", None) or {}
    kiotviet_po_sync: dict[str, KiotVietPoSyncEntryOut] = {}
    if isinstance(raw_sync, dict):
        for sup_key, entry in raw_sync.items():
            if not isinstance(entry, dict):
                continue
            try:
                kiotviet_po_sync[str(sup_key)] = KiotVietPoSyncEntryOut.model_validate(entry)
            except Exception:
                continue
    return PurchaseOrderOut(
        id=order.id,
        store_id=order.store_id,
        upload_id=order.upload_id,
        status=order.status,
        horizon_days=order.horizon_days,
        budget_vnd=int(order.budget_vnd),
        total_cost_vnd=int(order.total_cost_vnd),
        item_count=int(order.item_count),
        approval_stamp=_humanize_approval_stamp(order.approval_stamp),
        supplier_groups=[SupplierGroupOut.model_validate(g) for g in (order.supplier_groups_json or [])],
        items=[OrderPlanItemOut.model_validate(it) for it in (order.items_json or [])],
        warnings=warnings,
        received_at=getattr(order, "received_at", None),
        received_items=list(getattr(order, "received_items_json", None) or []),
        receipt_note=getattr(order, "receipt_note", None),
        kiotviet_po_sync=kiotviet_po_sync,
        created_at=order.created_at,
    )


def _positive_item_qty(item: dict[str, Any]) -> int:
    raw = item.get("order_qty")
    if raw is None or raw == "":
        return 0
    try:
        return int(raw)
    except (TypeError, ValueError):
        try:
            return int(float(raw))
        except (TypeError, ValueError):
            return 0


def _active_supplier_groups(order: PurchaseOrder) -> list[dict[str, Any]]:
    active: list[dict[str, Any]] = []
    for grp in order.supplier_groups_json or []:
        if not isinstance(grp, dict):
            continue
        positive_items = [
            it
            for it in (grp.get("items") or [])
            if isinstance(it, dict) and _positive_item_qty(it) > 0
        ]
        if not positive_items:
            continue
        sup_name = str(grp.get("supplier") or DEFAULT_SUPPLIER_LABEL).strip() or DEFAULT_SUPPLIER_LABEL
        active.append({**grp, "supplier": sup_name, "items": positive_items})
    return active


def _find_supplier_group(
    groups: list[dict[str, Any]],
    supplier_query: str,
) -> dict[str, Any] | None:
    target = supplier_query.strip()
    if not target:
        return None
    for grp in groups:
        if str(grp.get("supplier") or "").strip() == target:
            return grp
    target_folded = target.casefold()
    for grp in groups:
        if str(grp.get("supplier") or "").strip().casefold() == target_folded:
            return grp
    return None


def _validation_error_response(exc: KiotVietPoValidationError) -> JSONResponse:
    content: dict[str, Any] = {"detail": str(exc)}
    if exc.available_suppliers is not None:
        content["available_suppliers"] = _json_safe(exc.available_suppliers)
    if exc.missing_skus is not None:
        content["missing_skus"] = list(exc.missing_skus)
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content=content,
    )


def _bump_snapshot_incoming_stock(
    db: Session,
    store: Store,
    pushed_items: list[dict[str, Any]],
    now_utc: datetime,
) -> bool:
    """Immediately increment incoming stock on active AnalysisSnapshot for pushed SKUs."""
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
    if upload is None:
        return False

    snap = db.scalar(
        select(AnalysisSnapshot)
        .where(
            AnalysisSnapshot.store_id == store.id,
            AnalysisSnapshot.upload_id == upload.id,
        )
        .order_by(AnalysisSnapshot.id.desc())
    )
    if snap is None:
        return False

    arrival_date = now_utc.astimezone(_VN_TZ).date() + timedelta(days=2)
    if upload.stock_date:
        try:
            sd = date.fromisoformat(str(upload.stock_date)[:10])
            if arrival_date < sd or arrival_date > sd + timedelta(days=7):
                arrival_date = sd + timedelta(days=2)
        except ValueError:
            pass
    arrival_iso = arrival_date.isoformat()

    stock_and_terms = dict(snap.stock_and_terms_json or {})
    stock_values = dict(stock_and_terms.get("stock_values") or {})
    matched_stock = {
        str(k): dict(v) if isinstance(v, dict) else v
        for k, v in (stock_and_terms.get("matched_stock") or {}).items()
    }

    updated_any = False
    for item in pushed_items:
        sku_key = str(item.get("sku") or "").strip()
        qty = _positive_item_qty(item)
        if not sku_key or qty <= 0:
            continue
        if sku_key in matched_stock and isinstance(matched_stock[sku_key], dict):
            prev_inc = float(matched_stock[sku_key].get("incoming") or 0.0)
            matched_stock[sku_key]["incoming"] = int(round(prev_inc + qty))
            matched_stock[sku_key]["arrival"] = arrival_iso
            updated_any = True
        elif sku_key in stock_values:
            matched_stock[sku_key] = {
                "stock": float(stock_values[sku_key]),
                "incoming": int(qty),
                "arrival": arrival_iso,
            }
            updated_any = True

    if updated_any:
        stock_and_terms["matched_stock"] = matched_stock
        snap.stock_and_terms_json = _json_safe(stock_and_terms)
        flag_modified(snap, "stock_and_terms_json")
        db.add(snap)
    return updated_any


def _reconstruct_opt_result_from_order(order: PurchaseOrder) -> tuple[OptimizationResult, bool, bool]:
    """Reconstruct OptimizationResult from persisted audit_payload_json for immutable Excel export."""
    audit = order.audit_payload_json or {}
    cfg = audit.get("config") or {}
    inv_confirmed = bool(cfg.get("inventory_confirmed", False))
    terms_confirmed = bool(cfg.get("purchase_terms_confirmed", False))

    scenarios_blob = audit.get("scenarios") or {}
    kpis_blob = audit.get("kpis") or {}
    plans_blob = audit.get("per_sku_plan") or {}
    solver_meta_blob = audit.get("solver_meta") or {}

    key = "order" if "order" in scenarios_blob else (next(iter(scenarios_blob.keys()), "order"))
    scen = scenarios_blob.get(key) or {}
    kpis = dict(kpis_blob.get(key) or {})
    plan_records = plans_blob.get(key) or []
    smeta = solver_meta_blob.get(key) or {}

    scenario_params = ScenarioParams(
        name=str(scen.get("name") or f"Đơn nhập dự kiến {order.horizon_days} ngày"),
        budget=float(scen.get("budget") if scen.get("budget") is not None else order.budget_vnd),
        cost_delta=float(scen.get("cost_delta") or 0.0),
        price_delta=float(scen.get("price_delta") or 0.0),
        demand_delta=float(scen.get("demand_delta") or 0.0),
        risk_level=str(scen.get("risk_level") or "expected"),
    )

    if plan_records:
        plan_df = pd.DataFrame(plan_records)
        for col in _PLAN_DF_COLUMNS:
            if col not in plan_df.columns:
                plan_df[col] = 0
    else:
        plan_df = pd.DataFrame(columns=_PLAN_DF_COLUMNS)

    kpis.setdefault("budget", float(order.budget_vnd))
    kpis.setdefault("purchase_cost", float(order.total_cost_vnd))
    kpis.setdefault("budget_remaining", float(order.budget_vnd - order.total_cost_vnd))
    kpis.setdefault("budget_compliant", bool(audit.get("budget_compliant", True)))
    kpis.setdefault("revenue", 0.0)
    kpis.setdefault("gross_profit", 0.0)
    kpis.setdefault("fill_rate_pct", 0.0)
    kpis.setdefault("total_unmet", 0)

    opt_res = OptimizationResult(
        valid=True,
        status_label=str(smeta.get("status_label") or "HỢP LỆ"),
        errors=[],
        solver_name=str(smeta.get("solver_name") or "RetailPilot Optimizer"),
        scenario=scenario_params,
        plan_df=plan_df,
        kpis=kpis,
        negative_margin_alerts=list(smeta.get("negative_margin_alerts") or []),
        override_warnings=list(smeta.get("override_warnings") or []),
        manual_override=bool(audit.get("manual_override", False)),
        solver_status=str(smeta.get("solver_status") or "OPTIMAL"),
        constraints_satisfied=bool(smeta.get("constraints_satisfied", True)),
        stage1_status=str(smeta.get("stage1_status") or ""),
        stage2_status=str(smeta.get("stage2_status") or ""),
        repaired_post_solve=bool(smeta.get("repaired_post_solve", False)),
        costing_method=str(smeta.get("costing_method") or "FIFO_REF_STOCK"),
    )
    return opt_res, inv_confirmed, terms_confirmed


@router.post("/optimize", response_model=OrderOptimizeResponse)
def optimize_order(
    payload: OrderOptimizeRequest,
    request: Request,
    user: User = Depends(get_current_user),
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> OrderOptimizeResponse:
    """Compute preset budgets, optimal/manual SKU quantities, supplier groups, and Zalo previews."""
    from api.services.public_sandbox import is_public_sandbox_user
    from api.services.rate_limit import extract_client_ip

    rl_subject = (
        f"sbx:{extract_client_ip(request)}" if is_public_sandbox_user(user) else f"store:{store.id}"
    )
    enforce_rate_limit(
        request,
        bucket="orders_optimize",
        subject=rl_subject,
        limit=20,
        window_seconds=60,
        detail="Bạn đang tối ưu đơn nhập quá nhanh. Vui lòng đợi ít giây rồi thử lại.",
    )
    computed = _compute_order_plan(db, store, payload)
    return computed.response


def _format_budget_tier_label(amount_vnd: float) -> str:
    """Format a compact Vietnamese label for budget comparison pills (e.g. '6 triệu', '6,5 triệu')."""
    if amount_vnd >= 1_000_000:
        millions = amount_vnd / 1_000_000.0
        if abs(millions - round(millions)) < 0.05:
            return f"{int(round(millions))} triệu"
        return f"{millions:.1f}".replace(".", ",") + " triệu"
    if amount_vnd >= 1_000:
        return f"{int(round(amount_vnd / 1_000.0))}k"
    return f"{int(round(amount_vnd))}đ"


def _derive_comparison_budgets(recommended_spend: float, default_budget: float) -> list[float]:
    """Derive 4 clean, unique ascending budget tiers around the store's unconstrained need."""
    anchor = recommended_spend if recommended_spend > 0 else max(1_000_000.0, default_budget)
    if anchor >= 4_000_000:
        step = 500_000.0
    elif anchor >= 800_000:
        step = 100_000.0
    else:
        step = 50_000.0

    tiers: list[float] = []
    for mult in (0.55, 0.80, 1.00, 1.25):
        raw = max(step, round((anchor * mult) / step) * step)
        tiers.append(float(raw))

    unique = sorted(set(tiers))
    while len(unique) < 4:
        unique.append(float(unique[-1] + step))
    return unique[:4]


@router.post("/compare-budgets", response_model=OrderCompareBudgetsResponse)
def compare_order_budgets(
    payload: OrderCompareBudgetsRequest,
    request: Request,
    user: User = Depends(get_current_user),
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> OrderCompareBudgetsResponse:
    """Run real OR-Tools MIP across multiple budget tiers and return stockout trade-offs."""
    from api.services.public_sandbox import is_public_sandbox_user
    from api.services.rate_limit import extract_client_ip

    rl_subject = (
        f"sbx:{extract_client_ip(request)}" if is_public_sandbox_user(user) else f"store:{store.id}"
    )
    enforce_rate_limit(
        request,
        bucket="orders_compare_budgets",
        subject=rl_subject,
        limit=15,
        window_seconds=60,
        detail="Bạn đang so sánh kịch bản ngân sách quá nhanh. Vui lòng đợi ít giây rồi thử lại.",
    )
    snap, upload, sku_overrides = _load_active_snapshot_context(db, store)
    snapshot_dict = _build_snapshot_dict(snap, upload)
    items, _meta = scale_horizon_items(
        snapshot_dict,
        horizon_days=payload.horizon_days,
        risk_level=payload.risk_level,
        sku_overrides=sku_overrides,
    )
    if payload.include_skus is not None:
        include_set = set(payload.include_skus)
        items = [it for it in items if it.sku in include_set]

    if not items:
        fallback_budgets = payload.budgets_vnd or _derive_comparison_budgets(
            0.0, float(store.default_budget_vnd or 6_000_000)
        )
        return OrderCompareBudgetsResponse(
            horizon_days=payload.horizon_days,
            risk_level=payload.risk_level,
            recommended_full_spend_vnd=0.0,
            total_at_risk_before_order=0,
            tiers=[
                OrderBudgetComparisonTierOut(
                    budget_vnd=b,
                    label=_format_budget_tier_label(b),
                    spent_vnd=0.0,
                    remaining_vnd=b,
                    restocked_item_count=0,
                    still_at_risk_count=0,
                    total_units=0,
                    projected_gross_profit_vnd=0.0,
                    summary_text=f"Với ngân sách {_format_budget_tier_label(b)}, chưa có mặt hàng cần nhập trong kỳ này.",
                )
                for b in fallback_budgets
            ],
        )

    ref_res = solve_ortools_mip(
        items,
        ScenarioParams(
            name="compare-ref",
            budget=1e12,
            demand_delta=0.0,
            risk_level=payload.risk_level,
        ),
        time_limit_ms=1200,
    )
    recommended_spend = round(float(ref_res.kpis.get("purchase_cost") or 0.0), 2)

    total_at_risk_before = 0
    if ref_res.valid and not ref_res.plan_df.empty:
        for row in ref_res.plan_df.to_dict(orient="records"):
            unmet_need = int(row.get("unmet_need") or 0)
            is_neg = bool(row.get("is_negative_margin", False))
            deliv_viol = bool(row.get("delivery_violation", False))
            if unmet_need > 0 and not is_neg and not deliv_viol:
                total_at_risk_before += 1

    candidate_budgets = payload.budgets_vnd or _derive_comparison_budgets(
        recommended_spend, float(store.default_budget_vnd or 6_000_000)
    )

    tiers_out: list[OrderBudgetComparisonTierOut] = []
    for b in candidate_budgets:
        label = _format_budget_tier_label(b)
        res = solve_ortools_mip(
            items,
            ScenarioParams(
                name=f"So sánh {label}",
                budget=float(b),
                demand_delta=0.0,
                risk_level=payload.risk_level,
            ),
            time_limit_ms=800,
        )
        spent = round(float(res.kpis.get("purchase_cost") or 0.0), 2) if res.valid else 0.0
        remaining = round(max(0.0, float(b) - spent), 2)
        gross_profit = round(float(res.kpis.get("gross_profit") or 0.0), 2) if res.valid else 0.0

        restocked_count = 0
        still_at_risk = 0
        total_units = 0
        if res.valid and not res.plan_df.empty:
            for row in res.plan_df.to_dict(orient="records"):
                buy_qty = int(row.get("buy_qty") or 0)
                unmet_qty = int(row.get("unmet_qty") or 0)
                is_neg = bool(row.get("is_negative_margin", False))
                deliv_viol = bool(row.get("delivery_violation", False))
                if buy_qty > 0:
                    restocked_count += 1
                    total_units += buy_qty
                if unmet_qty > 0 and not is_neg and not deliv_viol:
                    still_at_risk += 1

        if still_at_risk > 0:
            summary_text = (
                f"Với ngân sách {label}, phương án bổ sung {restocked_count} mặt hàng "
                f"nhưng vẫn còn {still_at_risk} mặt hàng có nguy cơ thiếu."
            )
        elif restocked_count > 0:
            summary_text = (
                f"Với ngân sách {label}, phương án bổ sung {restocked_count} mặt hàng "
                f"và đáp ứng đủ các mặt hàng có nguy cơ thiếu."
            )
        else:
            summary_text = f"Với ngân sách {label}, hiện chưa có mặt hàng nào được chọn nhập thêm."

        tiers_out.append(
            OrderBudgetComparisonTierOut(
                budget_vnd=float(b),
                label=label,
                spent_vnd=spent,
                remaining_vnd=remaining,
                restocked_item_count=restocked_count,
                still_at_risk_count=still_at_risk,
                total_units=total_units,
                projected_gross_profit_vnd=gross_profit,
                summary_text=sanitize_plain_vietnamese(summary_text),
            )
        )

    return OrderCompareBudgetsResponse(
        horizon_days=payload.horizon_days,
        risk_level=payload.risk_level,
        recommended_full_spend_vnd=recommended_spend,
        total_at_risk_before_order=total_at_risk_before,
        tiers=tiers_out,
    )


@router.post("/preview-export/kiotviet-excel")
def export_draft_kiotviet_excel(
    payload: OrderPreviewExportRequest,
    request: Request,
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> Response:
    """Export a KiotViet-compatible draft Excel/ZIP preview WITHOUT confirming or saving a PurchaseOrder."""
    enforce_rate_limit(
        request,
        bucket="orders_preview_export",
        subject=f"store:{store.id}",
        limit=15,
        window_seconds=60,
        detail="Bạn đang xuất tệp nháp quá nhiều lần trong 1 phút. Vui lòng đợi ít giây.",
    )
    computed = _compute_order_plan(db, store, payload)
    groups = [
        {
            "supplier": g.supplier,
            "items": [it.model_dump() for it in g.items if it.order_qty > 0],
        }
        for g in computed.response.supplier_groups
        if any(it.order_qty > 0 for it in g.items)
    ]
    if not groups:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Chưa có mặt hàng nào có số lượng đặt lớn hơn 0 để tải bản nháp Excel.",
        )

    supplier_clean = (payload.supplier or "").strip() or None
    if supplier_clean is not None:
        grp = _find_supplier_group(groups, supplier_clean)
        if grp is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Không tìm thấy nhóm nhà cung cấp này trong phương án hiện tại.",
            )
        try:
            xlsx_bytes = build_kiotviet_import_excel_bytes(grp["items"])
        except KiotVietPoValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc
        slug = slugify_ascii_filename(str(grp["supplier"]))
        return Response(
            content=xlsx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f'attachment; filename="ban_nhap_kiotviet_{slug}.xlsx"',
            },
        )

    if len(groups) == 1:
        grp = groups[0]
        try:
            xlsx_bytes = build_kiotviet_import_excel_bytes(grp["items"])
        except KiotVietPoValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc
        slug = slugify_ascii_filename(str(grp["supplier"]))
        return Response(
            content=xlsx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f'attachment; filename="ban_nhap_kiotviet_{slug}.xlsx"',
            },
        )

    try:
        zip_bytes = build_kiotviet_import_zip_bytes(0, groups)
    except KiotVietPoValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": 'attachment; filename="ban_nhap_kiotviet_theo_NCC.zip"',
        },
    )


@router.post("/preview-export/pdf")
def export_draft_order_pdf(
    payload: OrderPreviewExportRequest,
    request: Request,
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> Response:
    """Export a clearly labeled draft PDF preview WITHOUT confirming or saving a PurchaseOrder."""
    enforce_rate_limit(
        request,
        bucket="orders_preview_export",
        subject=f"store:{store.id}",
        limit=15,
        window_seconds=60,
        detail="Bạn đang xuất tệp nháp quá nhiều lần trong 1 phút. Vui lòng đợi ít giây.",
    )
    now = utcnow()
    computed = _compute_order_plan(db, store, payload, now=now)
    if computed.response.item_count <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Chưa có mặt hàng nào có số lượng đặt lớn hơn 0 để tải bản nháp PDF.",
        )
    pdf_bytes = build_purchase_order_pdf_bytes(
        order_id=0,
        store_name=store.name,
        horizon_days=computed.response.horizon_days,
        budget_vnd=int(round(computed.response.effective_budget_vnd)),
        total_cost_vnd=int(round(computed.response.total_cost_vnd)),
        item_count=int(computed.response.item_count),
        approval_stamp="Bản nháp tham khảo — chưa chốt đơn nhập chính thức",
        supplier_groups=[g.model_dump() for g in computed.response.supplier_groups],
        created_at=now,
        warnings=list(computed.response.warnings),
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'attachment; filename="ban_nhap_don_nhap_hang.pdf"',
        },
    )


def persist_confirmed_order(
    db: Session,
    store: Store,
    payload: OrderCreateRequest,
    *,
    now: datetime | None = None,
    commit: bool = True,
) -> PurchaseOrder:
    """Deterministically evaluate, stamp, audit, and persist a confirmed purchase order."""
    order_ts = now or utcnow()
    computed = _compute_order_plan(db, store, payload, now=order_ts)
    if computed.opt_result is None or not computed.opt_result.valid:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Chưa có dữ liệu mặt hàng hợp lệ để xác nhận đơn nhập.",
        )

    approval_stamp = compute_approval_stamp(
        computed.opt_result,
        inventory_confirmed=computed.inventory_confirmed,
        purchase_terms_confirmed=computed.purchase_terms_confirmed,
        approved_by_user=True,
    )
    audit_payload = _json_safe(
        build_audit_payload(
            data_sha256=computed.upload.data_sha256 if computed.upload else "",
            config_meta={
                "store_id": store.id,
                "store_name": store.name,
                "horizon_days": payload.horizon_days,
                "preset_mode": payload.preset_mode,
                "risk_level": payload.risk_level,
                "inventory_confirmed": computed.inventory_confirmed,
                "purchase_terms_confirmed": computed.purchase_terms_confirmed,
                "warnings": computed.response.warnings,
            },
            results={"order": computed.opt_result},
        )
    )

    order = PurchaseOrder(
        store_id=store.id,
        upload_id=computed.upload.id if computed.upload else None,
        status="confirmed",
        horizon_days=payload.horizon_days,
        budget_vnd=int(round(computed.response.effective_budget_vnd)),
        total_cost_vnd=int(round(computed.response.total_cost_vnd)),
        item_count=int(computed.response.item_count),
        approval_stamp=approval_stamp,
        supplier_groups_json=[g.model_dump() for g in computed.response.supplier_groups],
        items_json=[it.model_dump() for it in computed.response.items],
        audit_payload_json=audit_payload,
        created_at=order_ts,
    )
    db.add(order)
    if commit:
        db.commit()
        db.refresh(order)
    else:
        db.flush()
    return order


@router.post("", response_model=PurchaseOrderOut, status_code=status.HTTP_201_CREATED)
def create_order(
    payload: OrderCreateRequest,
    request: Request,
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> PurchaseOrderOut:
    """Deterministically evaluate, stamp, audit, and persist a confirmed purchase order."""
    enforce_rate_limit(
        request,
        bucket="orders_create",
        subject=f"store:{store.id}",
        limit=15,
        window_seconds=60,
        detail="Bạn đang xác nhận đơn nhập quá nhanh. Vui lòng đợi ít giây rồi thử lại.",
    )
    order = persist_confirmed_order(db, store, payload)
    return _serialize_order(order)


@router.get("", response_model=list[PurchaseOrderOut])
def list_orders(
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> list[PurchaseOrderOut]:
    """List all confirmed purchase orders for the authenticated store, newest first."""
    orders = db.scalars(
        select(PurchaseOrder)
        .where(PurchaseOrder.store_id == store.id)
        .order_by(PurchaseOrder.created_at.desc(), PurchaseOrder.id.desc())
    ).all()
    return [_serialize_order(order) for order in orders]


@router.get("/{order_id}", response_model=PurchaseOrderOut)
def get_order(
    order_id: int,
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> PurchaseOrderOut:
    """Return a single confirmed purchase order scoped strictly to the authenticated store."""
    order = _get_store_order(db, store.id, order_id)
    return _serialize_order(order)


@router.delete("/{order_id}")
def delete_unpushed_order(
    order_id: int,
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Delete a saved purchase order ONLY when it has not been received or pushed to KiotViet."""
    order = _get_store_order(db, store.id, order_id)
    if str(order.status or "").lower() == "received":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Đơn nhập này đã xác nhận nhận hàng vào kho nên không thể xóa.",
        )

    sync_map = order.kiotviet_po_sync_json if isinstance(order.kiotviet_po_sync_json, dict) else {}
    has_active_kv_po = any(
        isinstance(entry, dict) and str(entry.get("status") or "").lower() in {"draft", "completed"}
        for entry in sync_map.values()
    )
    if has_active_kv_po:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Đơn nhập này đã tạo phiếu tạm trên KiotViet nên không thể xóa để tránh sai lệch đối soát.",
        )

    order_code = f"PO-{order.id:05d}"
    db.delete(order)
    db.commit()
    return {
        "ok": True,
        "deleted_id": order_id,
        "order_code": order_code,
        "message": f"Đã xóa đơn {order_code}.",
    }


@router.get("/{order_id}/zalo-text", response_model=OrderZaloTextOut)
def get_order_zalo_text(
    order_id: int,
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> OrderZaloTextOut:
    """Return clean Vietnamese Zalo message blocks grouped by supplier for a confirmed order."""
    order = _get_store_order(db, store.id, order_id)
    groups: list[ZaloSupplierGroupOut] = []
    for grp in order.supplier_groups_json or []:
        supplier = str(grp.get("supplier") or DEFAULT_SUPPLIER_LABEL)
        grp_items = grp.get("items") or []
        grp_total = float(grp.get("total_vnd") or 0.0)
        text = format_zalo_group_text(
            store_name=store.name,
            order_date=order.created_at,
            horizon_days=order.horizon_days,
            supplier=supplier,
            items=grp_items,
            group_total_vnd=grp_total,
        )
        groups.append(
            ZaloSupplierGroupOut(
                supplier=supplier,
                item_count=int(grp.get("item_count") or len(grp_items)),
                total_vnd=round(grp_total, 2),
                text=text,
            )
        )
    return OrderZaloTextOut(
        order_id=order.id,
        store_name=store.name,
        horizon_days=order.horizon_days,
        groups=groups,
    )


@router.get("/{order_id}/export/excel")
def export_order_excel(
    order_id: int,
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> Response:
    """Export a confirmed purchase order as an Excel workbook using the core simulator exporter."""
    order = _get_store_order(db, store.id, order_id)
    opt_res, inv_confirmed, terms_confirmed = _reconstruct_opt_result_from_order(order)
    inv_label = "Đã xác nhận tồn kho" if inv_confirmed else "Chưa xác nhận tồn kho"
    xlsx_bytes = export_order_excel_bytes(
        opt_res,
        inventory_confirmed=inv_confirmed,
        purchase_terms_confirmed=terms_confirmed,
        approved_by_user=True,
        inventory_mode_label=inv_label,
        planning_mode_label=f"Đơn nhập dự kiến {order.horizon_days} ngày",
        plan_revision=f"PO-{order.id:05d}",
    )
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="don_nhap_PO-{order.id:05d}.xlsx"',
        },
    )


@router.get("/{order_id}/export/kiotviet-excel")
def export_order_kiotviet_excel(
    order_id: int,
    supplier: str | None = Query(default=None),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> Response:
    """Export KiotViet-formatted 6-column purchase import .xlsx (single supplier) or .zip (multi-supplier)."""
    order = _get_store_order(db, store.id, order_id)
    active_groups = _active_supplier_groups(order)
    supplier_clean = (supplier or "").strip() or None

    if supplier_clean is not None:
        grp = _find_supplier_group(active_groups, supplier_clean)
        if grp is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Không tìm thấy nhóm nhà cung cấp trong đơn hàng này.",
            )
        try:
            xlsx_bytes = build_kiotviet_import_excel_bytes(grp["items"])
        except KiotVietPoValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc
        slug = slugify_ascii_filename(str(grp["supplier"]))
        return Response(
            content=xlsx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": (
                    f'attachment; filename="nhap_hang_kiotviet_PO-{order.id:05d}_{slug}.xlsx"'
                ),
            },
        )

    if not active_groups:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Đơn hàng không có mặt hàng nào có số lượng đặt lớn hơn 0 để xuất file nhập hàng KiotViet.",
        )

    if len(active_groups) == 1:
        grp = active_groups[0]
        try:
            xlsx_bytes = build_kiotviet_import_excel_bytes(grp["items"])
        except KiotVietPoValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc
        slug = slugify_ascii_filename(str(grp["supplier"]))
        return Response(
            content=xlsx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": (
                    f'attachment; filename="nhap_hang_kiotviet_PO-{order.id:05d}_{slug}.xlsx"'
                ),
            },
        )

    try:
        zip_bytes = build_kiotviet_import_zip_bytes(order.id, active_groups)
    except KiotVietPoValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": (
                f'attachment; filename="nhap_hang_kiotviet_PO-{order.id:05d}_theo_NCC.zip"'
            ),
        },
    )


@router.get("/{order_id}/export/pdf")
def export_order_pdf(
    order_id: int,
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> Response:
    """Export a confirmed purchase order as a Vietnamese Unicode PDF with embedded TTF fonts."""
    order = _get_store_order(db, store.id, order_id)
    audit_cfg = (order.audit_payload_json or {}).get("config") or {}
    warnings = [
        sanitize_plain_vietnamese(str(w))
        for w in (audit_cfg.get("warnings") or [])
        if str(w).strip()
    ]
    pdf_bytes = build_purchase_order_pdf_bytes(
        order_id=order.id,
        store_name=store.name,
        horizon_days=order.horizon_days,
        budget_vnd=order.budget_vnd,
        total_cost_vnd=order.total_cost_vnd,
        item_count=order.item_count,
        approval_stamp=_humanize_approval_stamp(order.approval_stamp),
        supplier_groups=list(order.supplier_groups_json or []),
        created_at=order.created_at,
        warnings=warnings,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="don_nhap_PO-{order.id:05d}.pdf"',
        },
    )


@router.post("/{order_id}/receive", response_model=OrderReceiveResponse)
def receive_order_goods(
    order_id: int,
    payload: OrderReceiveRequest = Body(default_factory=OrderReceiveRequest),
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> OrderReceiveResponse:
    """Confirm physical receipt of a purchase order and automatically add received quantities to stock."""
    order = _get_store_order(db, store.id, order_id)
    if order.status == "received" or getattr(order, "received_at", None) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Đơn PO-{order.id:05d} đã được xác nhận nhận hàng và cộng tồn kho trước đó.",
        )

    order_items_by_sku: dict[str, dict[str, Any]] = {
        str(it.get("sku")): it
        for it in (order.items_json or [])
        if it.get("sku") and float(it.get("order_qty") or 0) > 0
    }

    received_map: dict[str, float] = {}
    if payload.items is not None:
        for req_item in payload.items:
            sku_key = req_item.sku.strip()
            if sku_key and float(req_item.received_qty) >= 0:
                received_map[sku_key] = float(req_item.received_qty)
    else:
        for sku_key, it in order_items_by_sku.items():
            received_map[sku_key] = float(it.get("order_qty") or 0)

    received_records: list[dict[str, Any]] = []
    total_units_added = 0.0
    updated_skus_count = 0

    snap: AnalysisSnapshot | None = None
    if store.active_upload_id is not None:
        snap = db.scalar(
            select(AnalysisSnapshot)
            .where(
                AnalysisSnapshot.store_id == store.id,
                AnalysisSnapshot.upload_id == store.active_upload_id,
            )
            .order_by(AnalysisSnapshot.id.desc())
        )

    stock_and_terms = dict(snap.stock_and_terms_json or {}) if snap is not None else {}
    stock_values = dict(stock_and_terms.get("stock_values") or {})
    matched_stock = {
        str(k): dict(v) if isinstance(v, dict) else v
        for k, v in (stock_and_terms.get("matched_stock") or {}).items()
    }

    for sku_key, qty_added in received_map.items():
        base_item = order_items_by_sku.get(sku_key, {})
        received_records.append(
            {
                "sku": sku_key,
                "product_name": str(base_item.get("product_name") or sku_key),
                "unit": str(base_item.get("unit") or ""),
                "ordered_qty": float(base_item.get("order_qty") or 0),
                "received_qty": qty_added,
            }
        )
        if qty_added <= 0:
            continue
        total_units_added += qty_added
        if snap is not None:
            prev_stock = float(stock_values.get(sku_key) or 0.0)
            new_stock = round(prev_stock + qty_added, 2)
            stock_values[sku_key] = new_stock
            if sku_key in matched_stock and isinstance(matched_stock[sku_key], dict):
                matched_stock[sku_key]["stock"] = new_stock
                prev_inc = float(matched_stock[sku_key].get("incoming") or 0.0)
                if prev_inc > 0:
                    matched_stock[sku_key]["incoming"] = max(0.0, round(prev_inc - qty_added, 2))
            updated_skus_count += 1

    if snap is not None and updated_skus_count > 0:
        stock_and_terms["stock_values"] = stock_values
        stock_and_terms["matched_stock"] = matched_stock
        snap.stock_and_terms_json = _json_safe(stock_and_terms)
        flag_modified(snap, "stock_and_terms_json")
        db.add(snap)

    now = utcnow()
    order.status = "received"
    order.received_at = now
    order.received_items_json = _json_safe(received_records)
    order.receipt_note = (payload.note or "").strip() or None
    db.add(order)
    db.commit()
    db.refresh(order)

    return OrderReceiveResponse(
        order=_serialize_order(order),
        updated_skus_count=updated_skus_count,
        total_units_added=round(total_units_added, 2),
        message=(
            f"Đã xác nhận nhận hàng đơn PO-{order.id:05d} và tự động cộng tồn kho cho "
            f"{updated_skus_count} mặt hàng."
        ),
    )


@router.post("/{order_id}/push-kiotviet", response_model=OrderPushKiotVietResponse)
def push_order_to_kiotviet(
    order_id: int,
    payload: OrderPushKiotVietRequest,
    request: Request,
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_paid_plan_for_kiotviet),
    db: Session = Depends(get_db),
) -> Any:
    """Create a Draft Purchase Order (PNxxxxxx) on live KiotViet for one supplier group."""
    if not is_feature_enabled(
        db,
        "kiotviet_po_push",
        store_id=store.id,
        plan_code=resolve_effective_plan_code(_sub),
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tính năng đẩy phiếu nhập tạm lên KiotViet hiện đang tạm tắt bởi quản trị viên.",
        )

    enforce_rate_limit(
        request,
        bucket="orders_push_kiotviet",
        subject=f"store:{store.id}",
        limit=10,
        window_seconds=60,
        detail="Bạn đang gửi phiếu nhập lên KiotViet quá nhanh. Vui lòng đợi ít giây rồi thử lại.",
    )

    order = _get_store_order(db, store.id, order_id)
    conn = db.scalar(select(PosConnection).where(PosConnection.store_id == store.id))

    if (
        store.is_demo_mode
        or conn is None
        or conn.provider != "kiotviet"
        or conn.use_test_mode
        or not (conn.encrypted_credentials or "").strip()
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cửa hàng chưa kết nối gian hàng KiotViet. Vui lòng kết nối KiotViet trước khi tạo phiếu tạm.",
        )

    settings = get_app_settings(request)
    creds = decrypt_credentials(conn.encrypted_credentials, settings)
    client_id = (creds.get("client_id") or "").strip()
    client_secret = (creds.get("client_secret") or "").strip()
    if not client_id or not client_secret:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cửa hàng chưa kết nối gian hàng KiotViet. Vui lòng kết nối KiotViet trước khi tạo phiếu tạm.",
        )

    active_groups = _active_supplier_groups(order)
    grp = _find_supplier_group(active_groups, payload.supplier)
    if grp is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy nhóm nhà cung cấp trong đơn hàng này.",
        )
    group_supplier = str(grp["supplier"])

    existing_map: dict[str, Any] = (
        dict(order.kiotviet_po_sync_json)
        if isinstance(order.kiotviet_po_sync_json, dict)
        else {}
    )
    existing_entry = existing_map.get(group_supplier)
    prev_codes: list[str] = []
    if isinstance(existing_entry, dict):
        existing_status = str(existing_entry.get("status") or "").strip().lower()
        if existing_status in {"draft", "completed"}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Phiếu {existing_entry.get('po_code')} cho nhà cung cấp "
                    f"'{group_supplier}' đã tồn tại trên KiotViet."
                ),
            )
        if existing_status == "creating":
            started_raw = existing_entry.get("pushed_at")
            is_stale = False
            if isinstance(started_raw, str) and started_raw:
                try:
                    started_dt = datetime.fromisoformat(started_raw)
                    if started_dt.tzinfo is None:
                        started_dt = started_dt.replace(tzinfo=timezone.utc)
                    is_stale = (utcnow() - started_dt).total_seconds() > _KIOTVIET_CREATING_STALE_SECONDS
                except ValueError:
                    is_stale = True
            else:
                is_stale = True
            if not is_stale:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Phiếu nhập cho nhà cung cấp '{group_supplier}' đang được gửi sang KiotViet. "
                        "Vui lòng đợi hoàn tất để tránh tạo trùng."
                    ),
                )
        if existing_status == "cancelled":
            for code in existing_entry.get("previous_po_codes") or []:
                code_s = str(code or "").strip()
                if code_s and code_s not in prev_codes:
                    prev_codes.append(code_s)
            old_code = str(existing_entry.get("po_code") or "").strip()
            if old_code and old_code not in prev_codes:
                prev_codes.append(old_code)

    flight_key = (int(order.id), group_supplier)
    with _KIOTVIET_PUSH_LOCK:
        if flight_key in _KIOTVIET_PUSH_IN_FLIGHT:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Phiếu nhập cho nhà cung cấp '{group_supplier}' đang được gửi sang KiotViet. "
                    "Vui lòng đợi hoàn tất để tránh tạo trùng."
                ),
            )
        _KIOTVIET_PUSH_IN_FLIGHT.add(flight_key)

    def _release_flight_lock() -> None:
        with _KIOTVIET_PUSH_LOCK:
            _KIOTVIET_PUSH_IN_FLIGHT.discard(flight_key)

    def _clear_creating_marker() -> None:
        try:
            cur_map = (
                dict(order.kiotviet_po_sync_json)
                if isinstance(order.kiotviet_po_sync_json, dict)
                else {}
            )
            cur_ent = cur_map.get(group_supplier)
            if isinstance(cur_ent, dict) and str(cur_ent.get("status") or "").lower() == "creating":
                if isinstance(existing_entry, dict) and str(existing_entry.get("status") or "").lower() == "cancelled":
                    cur_map[group_supplier] = existing_entry
                else:
                    cur_map.pop(group_supplier, None)
                order.kiotviet_po_sync_json = _json_safe(cur_map)
                flag_modified(order, "kiotviet_po_sync_json")
                db.add(order)
                db.commit()
        except Exception:
            db.rollback()

    try:
        try:
            token = _kiotviet_get_token(client_id, client_secret)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Chưa xác thực được kết nối KiotViet. Vui lòng kiểm tra lại Tên gian hàng, Client ID (không phải email) và Mã bảo mật trong mục Cài đặt.",
            ) from exc

        retailer = (conn.retailer_name or "").strip() or store.name

        # Resolve branch_id & branch_name
        branch_id: int | None = payload.branch_id or conn.branch_id
        branch_name = ""
        cached_branches = list(conn.branches_cache_json or [])
        conn_cache_dirty = False

        if branch_id is None:
            try:
                raw_branches = _kiotviet_fetch_all_pages("/branches", {}, token, retailer)
            except Exception as exc:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Không thể tải danh sách chi nhánh từ KiotViet. Vui lòng thử lại sau.",
                ) from exc
            normalized_branches: list[dict[str, Any]] = []
            for br in raw_branches:
                if not isinstance(br, dict) or br.get("id") is None:
                    continue
                try:
                    br_id = int(br["id"])
                except (TypeError, ValueError):
                    continue
                br_name = str(br.get("branchName") or br.get("name") or f"Chi nhánh {br_id}").strip()
                normalized_branches.append(
                    {
                        "id": br_id,
                        "name": br_name,
                        "is_active": bool(br.get("isActive", True)),
                    }
                )
            if normalized_branches:
                conn.branches_cache_json = _json_safe(normalized_branches)
                flag_modified(conn, "branches_cache_json")
                cached_branches = normalized_branches
                conn_cache_dirty = True
            active_branch = next((b for b in normalized_branches if b.get("is_active")), None)
            if active_branch is None:
                if conn_cache_dirty:
                    db.add(conn)
                    db.commit()
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Không tìm thấy chi nhánh đang hoạt động trên KiotViet để tạo phiếu nhập tạm.",
                )
            branch_id = int(active_branch["id"])
            branch_name = str(active_branch.get("name") or "")
        else:
            if (
                conn.branch_id is not None
                and int(branch_id) == int(conn.branch_id)
                and (conn.branch_name or "").strip()
            ):
                branch_name = str(conn.branch_name).strip()
            if not branch_name:
                for br in cached_branches:
                    if not isinstance(br, dict) or br.get("id") is None:
                        continue
                    try:
                        if int(br["id"]) == int(branch_id):
                            branch_name = str(br.get("name") or br.get("branchName") or "").strip()
                            break
                    except (TypeError, ValueError):
                        continue
            if not branch_name and payload.branch_id is None and (conn.branch_name or "").strip():
                branch_name = str(conn.branch_name).strip()

        # Resolve available KiotViet suppliers (fetch & cache when empty)
        available_suppliers: list[dict[str, Any]] = [
            s for s in (conn.suppliers_cache_json or []) if isinstance(s, dict) and s.get("id") is not None
        ]
        if not available_suppliers:
            try:
                raw_suppliers = _kiotviet_fetch_all_pages("/suppliers", {}, token, retailer)
            except Exception as exc:
                if conn_cache_dirty:
                    db.add(conn)
                    db.commit()
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Không thể tải danh sách nhà cung cấp từ KiotViet. Vui lòng thử lại sau.",
                ) from exc
            normalized_suppliers: list[dict[str, Any]] = []
            for sup in raw_suppliers:
                if not isinstance(sup, dict) or sup.get("id") is None:
                    continue
                try:
                    sup_id = int(sup["id"])
                except (TypeError, ValueError):
                    continue
                normalized_suppliers.append(
                    {
                        "id": sup_id,
                        "code": str(sup.get("code") or "").strip(),
                        "name": str(sup.get("name") or "").strip(),
                    }
                )
            available_suppliers = normalized_suppliers
            if normalized_suppliers:
                conn.suppliers_cache_json = _json_safe(normalized_suppliers)
                flag_modified(conn, "suppliers_cache_json")
                conn_cache_dirty = True

        if conn_cache_dirty:
            db.add(conn)
            db.commit()

        try:
            resolved_supplier = resolve_kiotviet_supplier(
                group_supplier,
                available_suppliers,
                explicit_supplier_id=payload.kiotviet_supplier_id,
            )
        except KiotVietPoValidationError as exc:
            return _validation_error_response(exc)

        # Persist cross-worker DB "creating" lock BEFORE remote lookup/POST
        resolved_sup_id = int(resolved_supplier["id"])
        creating_now = utcnow()
        existing_map[group_supplier] = {
            "po_id": 0,
            "po_code": "",
            "supplier_id": resolved_sup_id,
            "supplier_name": str(resolved_supplier.get("name") or group_supplier),
            "branch_id": int(branch_id),
            "branch_name": branch_name,
            "item_count": len(grp["items"]),
            "total_vnd": float(grp.get("total_vnd") or 0.0),
            "status": "creating",
            "pushed_at": creating_now.isoformat(),
            "completed_at": None,
            "previous_po_codes": prev_codes,
        }
        order.kiotviet_po_sync_json = _json_safe(existing_map)
        flag_modified(order, "kiotviet_po_sync_json")
        db.add(order)
        db.commit()

        # Pre-push anti-duplicate reconciliation: fail closed on network/KiotViet errors so retries never duplicate
        try:
            existing_remote_pos = find_existing_kiotviet_pos_for_order(
                token=token,
                retailer=retailer,
                branch_id=branch_id,
                order_id=order.id,
            )
        except (urllib.error.URLError, TimeoutError, OSError, KiotVietPoUpstreamError) as exc:
            _clear_creating_marker()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "Không thể đối soát phiếu nhập hiện có trên KiotViet lúc này nên hệ thống tạm dừng tạo mới "
                    "để tránh tạo trùng phiếu. Vui lòng thử lại sau ít giây."
                ),
            ) from exc
        except Exception:
            existing_remote_pos = []

        matched_remote_active = next(
            (
                po
                for po in existing_remote_pos
                if po.get("supplier_id") == resolved_sup_id
                and po.get("status") in {"draft", "completed"}
            ),
            None,
        )
        if matched_remote_active is not None:
            now = utcnow()
            reconciled_entry: dict[str, Any] = {
                "po_id": int(matched_remote_active["po_id"]),
                "po_code": str(matched_remote_active["po_code"]),
                "supplier_id": resolved_sup_id,
                "supplier_name": str(
                    matched_remote_active.get("supplier_name")
                    or resolved_supplier.get("name")
                    or group_supplier
                ),
                "branch_id": int(matched_remote_active.get("branch_id") or branch_id),
                "branch_name": str(matched_remote_active.get("branch_name") or branch_name),
                "item_count": len(grp["items"]),
                "total_vnd": float(matched_remote_active.get("total_vnd") or grp.get("total_vnd") or 0.0),
                "status": str(matched_remote_active["status"]),
                "pushed_at": now.isoformat(),
                "completed_at": now.isoformat() if matched_remote_active["status"] == "completed" else None,
                "previous_po_codes": prev_codes,
            }
            existing_map[group_supplier] = reconciled_entry
            order.kiotviet_po_sync_json = _json_safe(existing_map)
            flag_modified(order, "kiotviet_po_sync_json")
            db.add(order)
            db.commit()
            db.refresh(order)
            return OrderPushKiotVietResponse(
                ok=True,
                order=_serialize_order(order),
                pushed=KiotVietPoSyncEntryOut.model_validate(reconciled_entry),
                synced_incoming=False,
                reconciled_existing=True,
                message=(
                    f"Đã đối soát và khôi phục phiếu nhập {reconciled_entry['po_code']} đã tồn tại trên KiotViet "
                    f"({reconciled_entry['supplier_name']}) — không tạo trùng phiếu."
                ),
            )

        try:
            pushed_raw = push_supplier_draft_po_to_kiotviet(
                token=token,
                retailer=retailer,
                branch_id=branch_id,
                supplier=resolved_supplier,
                order_id=order.id,
                horizon_days=order.horizon_days,
                items=grp["items"],
                note=payload.note,
            )
        except KiotVietPoValidationError as exc:
            _clear_creating_marker()
            return _validation_error_response(exc)
        except KiotVietPoUpstreamError as exc:
            _clear_creating_marker()
            http_code = (
                status.HTTP_504_GATEWAY_TIMEOUT
                if exc.is_timeout
                else status.HTTP_502_BAD_GATEWAY
            )
            raise HTTPException(
                status_code=http_code,
                detail=str(exc),
            ) from exc
        except Exception:
            _clear_creating_marker()
            raise

        now = utcnow()
        entry: dict[str, Any] = {
            "po_id": int(pushed_raw["po_id"]),
            "po_code": str(pushed_raw["po_code"]),
            "supplier_id": int(pushed_raw["supplier_id"]),
            "supplier_name": str(
                pushed_raw.get("supplier_name") or resolved_supplier.get("name") or group_supplier
            ),
            "branch_id": int(pushed_raw["branch_id"]),
            "branch_name": branch_name,
            "item_count": int(pushed_raw["item_count"]),
            "total_vnd": float(pushed_raw["total_vnd"]),
            "status": "draft",
            "pushed_at": now.isoformat(),
            "completed_at": None,
            "previous_po_codes": prev_codes,
        }
        existing_map[group_supplier] = entry
        order.kiotviet_po_sync_json = _json_safe(existing_map)
        flag_modified(order, "kiotviet_po_sync_json")
        db.add(order)
        db.commit()

        synced_incoming = False
        if payload.trigger_sync_after:
            try:
                updated = _bump_snapshot_incoming_stock(db, store, grp["items"], now)
                if updated:
                    db.commit()
                    synced_incoming = True
            except Exception:
                db.rollback()
                synced_incoming = False

        db.refresh(order)
        pushed_out = KiotVietPoSyncEntryOut.model_validate(entry)
    finally:
        _release_flight_lock()
    return OrderPushKiotVietResponse(
        ok=True,
        order=_serialize_order(order),
        pushed=pushed_out,
        synced_incoming=synced_incoming,
        reconciled_existing=False,
        message=f"Đã tạo phiếu nhập tạm {entry['po_code']} trên KiotViet ({entry['supplier_name']}).",
    )


def _fetch_single_kiotviet_po_status(
    po_id: int,
    token: str,
    retailer: str,
) -> dict[str, Any] | None:
    """Query a single KiotViet purchase order by ID; HTTP 404 means cancelled/deleted on KiotViet."""
    try:
        raw_po = _kiotviet_get_json(
            f"{KIOTVIET_API_BASE}/purchaseorders/{int(po_id)}",
            token,
            retailer,
        )
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {"po_id": int(po_id), "status": "cancelled", "deleted_on_kiotviet": True}
        logger.warning("Direct KiotViet PO lookup failed for po_id=%s (%s): HTTP %s", po_id, retailer, exc.code)
        return None
    except Exception as exc:
        logger.warning("Direct KiotViet PO lookup failed for po_id=%s (%s): %s", po_id, retailer, exc)
        return None

    if not isinstance(raw_po, dict):
        return None
    raw_status = raw_po.get("status") if raw_po.get("status") is not None else raw_po.get("statusValue")
    mapped_status = _map_kiotviet_po_status(raw_status)
    return {
        "po_id": int(po_id),
        "po_code": str(raw_po.get("code") or f"PN-{int(po_id)}").strip(),
        "supplier_id": raw_po.get("supplierId"),
        "supplier_name": str(raw_po.get("supplierName") or "").strip(),
        "branch_id": raw_po.get("branchId"),
        "branch_name": str(raw_po.get("branchName") or "").strip(),
        "total_vnd": round(_safe_float(raw_po.get("total"), 0.0), 2),
        "status": mapped_status,
    }


def _apply_direct_po_reconcile(
    prev_entry: dict[str, Any],
    direct_po: dict[str, Any],
    *,
    sup_key: str,
    item_count: int,
    fallback_total: float,
    conn_branch_id: int | None,
    conn_branch_name: str,
    now: datetime,
) -> dict[str, Any]:
    new_status = str(direct_po["status"])
    if direct_po.get("deleted_on_kiotviet"):
        return {
            **prev_entry,
            "status": "cancelled",
            "completed_at": None,
        }
    prev_codes = list(prev_entry.get("previous_po_codes") or [])
    new_code = str(direct_po.get("po_code") or prev_entry.get("po_code") or "").strip()
    old_code = str(prev_entry.get("po_code") or "").strip()
    if old_code and new_code and old_code != new_code and old_code not in prev_codes:
        prev_codes.append(old_code)
    return {
        "po_id": int(direct_po["po_id"]),
        "po_code": new_code,
        "supplier_id": int(direct_po.get("supplier_id") or prev_entry.get("supplier_id") or 0),
        "supplier_name": str(direct_po.get("supplier_name") or prev_entry.get("supplier_name") or sup_key),
        "branch_id": direct_po.get("branch_id") or prev_entry.get("branch_id") or conn_branch_id,
        "branch_name": str(direct_po.get("branch_name") or prev_entry.get("branch_name") or conn_branch_name or ""),
        "item_count": int(prev_entry.get("item_count") or item_count),
        "total_vnd": float(direct_po.get("total_vnd") or prev_entry.get("total_vnd") or fallback_total or 0.0),
        "status": new_status,
        "pushed_at": prev_entry.get("pushed_at") or now.isoformat(),
        "completed_at": (
            (prev_entry.get("completed_at") or now.isoformat())
            if new_status == "completed"
            else None
        ),
        "previous_po_codes": prev_codes,
    }


@router.post("/{order_id}/reconcile-kiotviet", response_model=OrderReconcileKiotVietResponse)
def reconcile_order_kiotviet_status(
    order_id: int,
    request: Request,
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> OrderReconcileKiotVietResponse:
    """Reconcile KiotViet PO statuses (draft/completed/cancelled) and recover timed-out creations."""
    enforce_rate_limit(
        request,
        bucket="orders_reconcile_kiotviet",
        subject=f"store:{store.id}",
        limit=10,
        window_seconds=60,
        detail="Bạn đang đối soát phiếu KiotViet quá liên tục. Vui lòng đợi ít giây rồi thử lại.",
    )
    order = _get_store_order(db, store.id, order_id)
    conn = db.scalar(select(PosConnection).where(PosConnection.store_id == store.id))
    if (
        store.is_demo_mode
        or conn is None
        or conn.provider != "kiotviet"
        or conn.use_test_mode
        or not (conn.encrypted_credentials or "").strip()
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cửa hàng chưa kết nối gian hàng KiotViet để đối soát phiếu nhập.",
        )

    settings = get_app_settings(request)
    creds = decrypt_credentials(conn.encrypted_credentials, settings)
    client_id = (creds.get("client_id") or "").strip()
    client_secret = (creds.get("client_secret") or "").strip()
    if not client_id or not client_secret:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Thiếu thông tin xác thực KiotViet để đối soát phiếu nhập.",
        )

    try:
        token = _kiotviet_get_token(client_id, client_secret)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Chưa xác thực được kết nối KiotViet khi đối soát phiếu nhập. Vui lòng kiểm tra lại thông tin kết nối trong mục Cài đặt.",
        ) from exc

    retailer = (conn.retailer_name or "").strip() or store.name
    try:
        remote_pos = find_existing_kiotviet_pos_for_order(
            token=token,
            retailer=retailer,
            branch_id=conn.branch_id,
            order_id=order.id,
        )
    except KiotVietPoUpstreamError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    active_groups = _active_supplier_groups(order)
    existing_map: dict[str, Any] = (
        dict(order.kiotviet_po_sync_json)
        if isinstance(order.kiotviet_po_sync_json, dict)
        else {}
    )
    available_suppliers: list[dict[str, Any]] = [
        s for s in (conn.suppliers_cache_json or []) if isinstance(s, dict) and s.get("id") is not None
    ]

    reconciled_suppliers: list[str] = []
    matched_sup_keys: set[str] = set()
    now = utcnow()
    for grp in active_groups:
        sup_key = str(grp["supplier"])
        prev_entry = existing_map.get(sup_key) if isinstance(existing_map.get(sup_key), dict) else None
        target_sup_id: int | None = None
        if prev_entry and prev_entry.get("supplier_id"):
            try:
                target_sup_id = int(prev_entry["supplier_id"])
            except (TypeError, ValueError):
                target_sup_id = None
        if target_sup_id is None and available_suppliers:
            try:
                resolved = resolve_kiotviet_supplier(sup_key, available_suppliers)
                target_sup_id = int(resolved["id"])
            except Exception:
                target_sup_id = None

        candidates = [
            po
            for po in remote_pos
            if (prev_entry and po.get("po_id") == prev_entry.get("po_id"))
            or (target_sup_id is not None and po.get("supplier_id") == target_sup_id)
            or (
                po.get("supplier_name")
                and str(po["supplier_name"]).strip().casefold() == sup_key.strip().casefold()
            )
        ]
        if not candidates:
            if (
                prev_entry is not None
                and str(prev_entry.get("status") or "").strip().lower() == "draft"
            ):
                try:
                    prev_po_id = int(prev_entry.get("po_id") or 0)
                except (TypeError, ValueError):
                    prev_po_id = 0
                if prev_po_id > 0:
                    direct_po = _fetch_single_kiotviet_po_status(prev_po_id, token, retailer)
                    if direct_po is not None and str(direct_po.get("status") or "") != "draft":
                        existing_map[sup_key] = _apply_direct_po_reconcile(
                            prev_entry,
                            direct_po,
                            sup_key=sup_key,
                            item_count=len(grp["items"]),
                            fallback_total=float(grp.get("total_vnd") or 0.0),
                            conn_branch_id=conn.branch_id,
                            conn_branch_name=conn.branch_name or "",
                            now=now,
                        )
                        reconciled_suppliers.append(sup_key)
                        matched_sup_keys.add(sup_key)
            continue

        matched_sup_keys.add(sup_key)
        # Prefer active (completed > draft) over cancelled; pick latest po_id within same priority
        priority = {"completed": 3, "draft": 2, "cancelled": 1}
        chosen = sorted(
            candidates,
            key=lambda p: (priority.get(str(p.get("status")), 0), int(p.get("po_id") or 0)),
            reverse=True,
        )[0]

        prev_codes = list(prev_entry.get("previous_po_codes") or []) if prev_entry else []
        if prev_entry and prev_entry.get("po_code") and prev_entry["po_code"] != chosen["po_code"]:
            old_c = str(prev_entry["po_code"])
            if old_c not in prev_codes:
                prev_codes.append(old_c)

        existing_map[sup_key] = {
            "po_id": int(chosen["po_id"]),
            "po_code": str(chosen["po_code"]),
            "supplier_id": int(chosen.get("supplier_id") or target_sup_id or 0),
            "supplier_name": str(chosen.get("supplier_name") or sup_key),
            "branch_id": chosen.get("branch_id") or conn.branch_id,
            "branch_name": str(chosen.get("branch_name") or conn.branch_name or ""),
            "item_count": len(grp["items"]),
            "total_vnd": float(chosen.get("total_vnd") or grp.get("total_vnd") or 0.0),
            "status": str(chosen["status"]),
            "pushed_at": (prev_entry.get("pushed_at") if prev_entry else None) or now.isoformat(),
            "completed_at": (
                (prev_entry.get("completed_at") if prev_entry else None) or now.isoformat()
                if chosen["status"] == "completed"
                else None
            ),
            "previous_po_codes": prev_codes,
        }
        reconciled_suppliers.append(sup_key)

    # Also check any remaining previously-tracked draft po_id in existing_map not matched above
    for sup_key, entry in list(existing_map.items()):
        if sup_key in matched_sup_keys or not isinstance(entry, dict):
            continue
        if str(entry.get("status") or "").strip().lower() != "draft":
            continue
        try:
            prev_po_id = int(entry.get("po_id") or 0)
        except (TypeError, ValueError):
            prev_po_id = 0
        if prev_po_id <= 0:
            continue
        matched_remote = next((po for po in remote_pos if po.get("po_id") == prev_po_id), None)
        if matched_remote is not None:
            direct_po = matched_remote
        else:
            direct_po = _fetch_single_kiotviet_po_status(prev_po_id, token, retailer)
        if direct_po is not None and str(direct_po.get("status") or "") != "draft":
            existing_map[sup_key] = _apply_direct_po_reconcile(
                entry,
                direct_po,
                sup_key=sup_key,
                item_count=int(entry.get("item_count") or 0),
                fallback_total=float(entry.get("total_vnd") or 0.0),
                conn_branch_id=conn.branch_id,
                conn_branch_name=conn.branch_name or "",
                now=now,
            )
            reconciled_suppliers.append(sup_key)

    all_active_completed = bool(active_groups) and all(
        isinstance(existing_map.get(str(grp["supplier"])), dict)
        and str(existing_map[str(grp["supplier"])].get("status") or "").strip().lower() == "completed"
        for grp in active_groups
    )

    order_dirty = bool(reconciled_suppliers)
    if reconciled_suppliers:
        order.kiotviet_po_sync_json = _json_safe(existing_map)
        flag_modified(order, "kiotviet_po_sync_json")
    if all_active_completed and order.status != "received":
        order.status = "received"
        if getattr(order, "received_at", None) is None:
            order.received_at = now
        order_dirty = True

    if order_dirty:
        db.add(order)
        db.commit()
        db.refresh(order)

    if reconciled_suppliers:
        if all_active_completed:
            msg = (
                f"Đã đối soát và cập nhật trạng thái phiếu KiotViet cho {len(reconciled_suppliers)} nhà cung cấp. "
                "Toàn bộ phiếu đã hoàn tất."
            )
        else:
            msg = f"Đã đối soát và cập nhật trạng thái phiếu KiotViet cho {len(reconciled_suppliers)} nhà cung cấp."
    elif all_active_completed and order_dirty:
        msg = "Toàn bộ phiếu KiotViet đã hoàn tất, đơn hàng đã chuyển sang trạng thái đã nhận hàng."
    elif existing_map:
        msg = "Các phiếu tạm trên KiotViet chưa có thay đổi trạng thái mới."
    else:
        msg = "Chưa tìm thấy phiếu nhập nào trên KiotViet khớp với đơn này."

    return OrderReconcileKiotVietResponse(
        ok=True,
        order=_serialize_order(order),
        checked_count=len(active_groups),
        reconciled_suppliers=reconciled_suppliers,
        message=msg,
    )
