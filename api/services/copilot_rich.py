"""Structured rich response builders and real-time OR-Tools What-if Simulator for Business Copilot."""
from __future__ import annotations

from datetime import datetime
import math
import re
from typing import Any, Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from api.models import PosConnection, PurchaseOrder, Store
from api.schemas import CopilotActionOut, CopilotCtaOut, CopilotResponseType, CopilotToolStepOut
from src.optimizer import OptimizationResult, ScenarioParams, SkuInputItem, solve_ortools_mip


def _fmt_vnd(amount: float | int) -> str:
    n = int(round(float(amount or 0)))
    sign = "-" if n < 0 else ""
    return f"{sign}{abs(n):,}".replace(",", ".") + "đ"


def _fmt_num(value: float | int) -> str:
    v = float(value or 0.0)
    if abs(v - round(v)) < 1e-6:
        return f"{int(round(v)):,}".replace(",", ".")
    return f"{v:.1f}".replace(".", ",")


def _fmt_pct_delta(pct: float) -> str:
    v = float(pct or 0.0)
    sign = "+" if v > 0 else ""
    if abs(v - round(v)) < 1e-6:
        return f"{sign}{int(round(v))}%"
    return f"{sign}{v:.1f}%".replace(".", ",")


def _safe_days_of_cover(meta_row: dict[str, Any], default: float = 999.0) -> float:
    raw = meta_row.get("days_of_cover")
    if raw is None:
        return default
    try:
        val = float(raw)
        return val if math.isfinite(val) else default
    except (TypeError, ValueError):
        return default


def _is_low_stock(meta_row: dict[str, Any]) -> bool:
    monthly = meta_row.get("monthly_demand")
    if monthly is not None and float(monthly) <= 0.0:
        return False
    return _safe_days_of_cover(meta_row, 999.0) < 5.0


def _is_overstock(meta_row: dict[str, Any]) -> bool:
    return float(meta_row.get("opening_stock") or 0.0) > 0 and _safe_days_of_cover(meta_row, 0.0) > 45.0


def load_store_pos_context(db: Session | None, store: Store) -> dict[str, Any]:
    """Load real KiotViet connection freshness and data-coverage diagnostics for Copilot context."""
    info: dict[str, Any] = {
        "store_name": store.name,
        "branch_name": "",
        "last_synced_at": None,
        "auto_sync_enabled": False,
        "sync_hour_vn": 22,
        "analyzed_skus": 0,
        "total_catalog_skus": 0,
        "missing_cost_count": 0,
        "missing_cost_skus": [],
        "unsold_count": 0,
        "complete_months_count": 0,
    }
    if db is None:
        return info
    conn = db.scalar(select(PosConnection).where(PosConnection.store_id == store.id))
    if conn is None:
        return info

    info["branch_name"] = (conn.branch_name or "").strip()
    info["last_synced_at"] = conn.last_synced_at.isoformat() if isinstance(conn.last_synced_at, datetime) else None
    info["auto_sync_enabled"] = bool(conn.auto_sync_enabled)
    info["sync_hour_vn"] = int(conn.sync_hour_vn or 22)

    raw_diag = conn.last_sync_diagnostics_json
    if isinstance(raw_diag, dict) and raw_diag:
        info["analyzed_skus"] = int(raw_diag.get("synced_skus") or 0)
        info["total_catalog_skus"] = int(raw_diag.get("total_catalog_skus") or 0)
        info["missing_cost_count"] = int(raw_diag.get("skipped_missing_cost_count") or 0)
        info["unsold_count"] = int(raw_diag.get("skipped_unsold_count") or 0)
        info["complete_months_count"] = int(raw_diag.get("complete_months_count") or 0)
        if not info["branch_name"]:
            info["branch_name"] = str(raw_diag.get("branch_name") or "").strip()
        raw_missing = raw_diag.get("skipped_missing_cost_skus")
        if isinstance(raw_missing, list):
            info["missing_cost_skus"] = [
                {
                    "sku": str(r.get("sku") or ""),
                    "product_name": str(r.get("product_name") or ""),
                    "reason": str(r.get("reason") or "Thiếu giá vốn trên KiotViet"),
                }
                for r in raw_missing
                if isinstance(r, dict)
            ]
    return info


def build_data_scope_note(pos_ctx: dict[str, Any], meta_count: int) -> str | None:
    missing = int(pos_ctx.get("missing_cost_count") or 0)
    total = int(pos_ctx.get("total_catalog_skus") or 0)
    analyzed = int(pos_ctx.get("analyzed_skus") or meta_count)
    if missing > 0 and total > analyzed:
        return (
            f"Phạm vi dữ liệu: hiện đang phân tích {analyzed}/{total} mặt hàng KiotViet "
            f"({missing} mặt hàng thiếu giá vốn tạm chưa nằm trong tính toán)."
        )
    return None


def _round_preset_vnd(amount: float) -> int:
    if amount <= 0:
        return 1_000_000
    if amount >= 2_000_000:
        return max(500_000, int(round(amount / 500_000.0) * 500_000))
    return max(200_000, int(round(amount / 100_000.0) * 100_000))


def _build_simulation_presets(
    requested_budget: int,
    store_default_budget: float,
    full_need_vnd: float,
) -> list[int]:
    candidates: list[int] = [int(requested_budget)]
    default_r = _round_preset_vnd(store_default_budget)
    full_r = _round_preset_vnd(full_need_vnd) if full_need_vnd > 0 else _round_preset_vnd(requested_budget * 2.0)

    if abs(default_r - requested_budget) >= 400_000:
        candidates.append(default_r)
    if abs(full_r - requested_budget) >= 400_000 and all(abs(full_r - c) >= 400_000 for c in candidates):
        candidates.append(full_r)

    # Ensure 3 distinct, meaningful comparison points around requested budget
    for mult in (0.7, 1.5, 2.0, 2.5):
        if len(candidates) >= 3:
            break
        cand = _round_preset_vnd(requested_budget * mult)
        if cand >= 500_000 and all(abs(cand - c) >= 400_000 for c in candidates):
            candidates.append(cand)

    return sorted(set(candidates))[:3]


def _extract_fifo_profit_breakdown(
    res: OptimizationResult,
    meta: dict[str, dict[str, Any]],
) -> tuple[float, float, dict[str, dict[str, Any]]]:
    """Compute exact FIFO gross profit split (opening stock vs new purchase) per SKU and total."""
    total_gp = float(res.kpis.get("gross_profit") or 0.0)
    new_buy_gp_total = 0.0
    by_sku: dict[str, dict[str, Any]] = {}

    if res.valid and not res.plan_df.empty:
        for raw in res.plan_df.to_dict(orient="records"):
            sku = str(raw.get("sku") or "")
            m = meta.get(sku, {})
            opening = max(0.0, float(m.get("opening_stock") or raw.get("opening_stock") or 0.0))
            incoming = max(0.0, float(m.get("incoming_stock") or raw.get("incoming_stock") or 0.0))
            demand = max(0.0, float(raw.get("demand") or m.get("scaled_demand") or 0.0))
            buy_qty = max(0, int(raw.get("buy_qty") or 0))
            unit_profit = float(raw.get("unit_profit") or 0.0)
            row_gp = float(raw.get("gross_profit") or 0.0)
            purchase_cost = float(raw.get("purchase_cost") or 0.0)
            adj_cost = float(raw.get("adj_cost") or m.get("purchase_unit_cost") or 0.0)
            adj_price = float(raw.get("adj_price") or m.get("ref_price") or 0.0)

            available_before_buy = opening + incoming
            sold_from_stock = min(available_before_buy, demand)
            remaining_demand = max(0.0, demand - sold_from_stock)
            sold_from_buy = min(float(buy_qty), remaining_demand)
            new_buy_gp = max(0.0, sold_from_buy * unit_profit)
            new_buy_gp_total += new_buy_gp

            by_sku[sku] = {
                "sku": sku,
                "buy_qty": buy_qty,
                "purchase_cost": purchase_cost,
                "gross_profit": row_gp,
                "new_purchase_gross_profit": new_buy_gp,
                "sold_from_stock": round(sold_from_stock, 1),
                "sold_from_buy": round(sold_from_buy, 1),
                "unit_profit": unit_profit,
                "adj_cost": adj_cost,
                "adj_price": adj_price,
                "demand": demand,
                "is_negative_margin": adj_price > 0 and adj_cost >= adj_price,
            }

    return total_gp, new_buy_gp_total, by_sku


def compute_budget_simulation_payload(
    *,
    items: list[SkuInputItem],
    meta: dict[str, dict[str, Any]],
    horizon_days: int,
    budget_vnd: int,
    store_default_budget: float,
    can_view_financials: bool = True,
    cost_delta_pct: float = 0.0,
    price_delta_pct: float = 0.0,
    demand_delta_pct: float = 0.0,
    risk_level: str = "expected",
    full_catalog_skus: Iterable[str] | None = None,
    filter_note: str | None = None,
) -> tuple[dict[str, Any], CopilotActionOut, list[CopilotCtaOut], OptimizationResult]:
    """Run real OR-Tools MIP optimization for the given budget/shocks and return structured BudgetSimulationCard data."""
    cost_pct = float(cost_delta_pct or 0.0)
    price_pct = float(price_delta_pct or 0.0)
    demand_pct = float(demand_delta_pct or 0.0)
    norm_risk = risk_level if risk_level in {"conservative", "expected", "optimistic"} else "expected"
    cost_delta = cost_pct / 100.0
    price_delta = price_pct / 100.0
    demand_delta = demand_pct / 100.0

    is_hypothetical_shock = any(abs(x) > 1e-6 for x in (cost_pct, price_pct, demand_pct))
    shock_parts: list[str] = []
    if abs(cost_pct) > 1e-6:
        shock_parts.append(f"Giá nhập {_fmt_pct_delta(cost_pct)}")
    if abs(price_pct) > 1e-6:
        shock_parts.append(f"Giá bán {_fmt_pct_delta(price_pct)}")
    if abs(demand_pct) > 1e-6:
        shock_parts.append(f"Sức mua {_fmt_pct_delta(demand_pct)}")
    shock_summary = ("Giả định: " + " · ".join(shock_parts)) if shock_parts else None

    sim_res = solve_ortools_mip(
        items,
        ScenarioParams(
            name=f"Mô phỏng {horizon_days} ngày",
            budget=float(budget_vnd),
            cost_delta=cost_delta,
            price_delta=price_delta,
            demand_delta=demand_delta,
            risk_level=norm_risk,
        ),
        time_limit_ms=1500,
    )
    full_res = solve_ortools_mip(
        items,
        ScenarioParams(
            name=f"Đủ nhu cầu {horizon_days} ngày",
            budget=1e12,
            cost_delta=cost_delta,
            price_delta=price_delta,
            demand_delta=demand_delta,
            risk_level=norm_risk,
        ),
        time_limit_ms=1500,
    )
    full_need_vnd = float(full_res.kpis.get("purchase_cost") or 0.0)
    total_cost = float(sim_res.kpis.get("purchase_cost") or 0.0)
    remaining = max(0.0, float(budget_vnd) - total_cost)
    util_pct = min(100.0, (total_cost / float(budget_vnd) * 100.0)) if budget_vnd > 0 else 0.0
    fill_rate = float(sim_res.kpis.get("fill_rate_pct") or 0.0)
    total_gp, new_buy_gp, by_sku = _extract_fifo_profit_breakdown(sim_res, meta)

    item_quantities: dict[str, int] = {}
    if full_catalog_skus is not None:
        for s in full_catalog_skus:
            item_quantities[str(s)] = 0
    for sku in meta.keys():
        item_quantities.setdefault(str(sku), 0)

    selected_items: list[dict[str, Any]] = []
    unselected_low_count = 0
    for sku, m in meta.items():
        row = by_sku.get(sku)
        qty = max(0, int(row["buy_qty"])) if row else 0
        item_quantities[str(sku)] = qty
        if qty > 0 and row is not None:
            selected_items.append(
                {
                    "sku": sku,
                    "product_name": str(m.get("product_name") or sku),
                    "unit": str(m.get("unit") or "Cái"),
                    "supplier": str(m.get("supplier") or "Nhà cung cấp chung"),
                    "buy_qty": qty,
                    "purchase_cost_vnd": round(row["purchase_cost"]) if can_view_financials else None,
                    "days_of_cover": round(_safe_days_of_cover(m, 0.0), 1),
                    "urgent": _is_low_stock(m),
                }
            )
        elif _is_low_stock(m):
            unselected_low_count += 1

    selected_items.sort(
        key=lambda r: (not r["urgent"], r["days_of_cover"], -(r["purchase_cost_vnd"] or 0), r["sku"])
    )

    presets = _build_simulation_presets(int(budget_vnd), store_default_budget, full_need_vnd)

    if can_view_financials:
        profit_scope_note = (
            f"Tính trên toàn bộ hàng dự kiến bán trong {horizon_days} ngày tới "
            f"(gồm tồn kho hiện có và hàng nhập mới); riêng phần hàng nhập mới ước lãi {_fmt_vnd(new_buy_gp)}."
        )
        if is_hypothetical_shock:
            profit_scope_note += (
                " Khi áp dụng sang bản nháp đơn nhập, hệ thống giữ đúng số lượng mô phỏng "
                "và tính thành tiền theo giá KiotViet hiện tại."
            )
    else:
        profit_scope_note = "Số liệu tiền tệ chi tiết chỉ hiển thị với tài khoản Chủ cửa hàng."

    data: dict[str, Any] = {
        "horizon_days": horizon_days,
        "budget_vnd": int(budget_vnd),
        "total_cost_vnd": round(total_cost) if can_view_financials else None,
        "remaining_budget_vnd": round(remaining) if can_view_financials else None,
        "budget_utilization_pct": round(util_pct, 1),
        "item_count": len(selected_items),
        "fill_rate_pct": round(fill_rate, 1),
        "projected_gross_profit_vnd": round(total_gp) if can_view_financials else None,
        "new_purchase_gross_profit_vnd": round(new_buy_gp) if can_view_financials else None,
        "profit_scope_note": profit_scope_note,
        "full_need_vnd": round(full_need_vnd) if can_view_financials else None,
        "unselected_low_count": unselected_low_count,
        "presets_vnd": presets,
        "items": selected_items[:12],
        "can_view_financials": can_view_financials,
        "is_hypothetical_shock": is_hypothetical_shock,
        "shock_summary": shock_summary,
        "cost_delta_pct": round(cost_pct, 2),
        "price_delta_pct": round(price_pct, 2),
        "demand_delta_pct": round(demand_pct, 2),
        "risk_level": norm_risk,
        "filter_note": filter_note,
        "item_quantities": item_quantities,
    }

    cta_label = (
        "Áp dụng số lượng sang bản nháp"
        if is_hypothetical_shock
        else "Áp dụng vào phương án nhập hàng"
    )
    action = CopilotActionOut(
        type="apply_budget",
        budget_vnd=int(budget_vnd),
        horizon_days=horizon_days,
        label=f"Áp dụng mức vốn {_fmt_vnd(budget_vnd)} vào phương án nhập hàng",
    )
    actions = [
        CopilotCtaOut(
            type="apply_budget",
            label=cta_label,
            path="/app/orders",
            budget_vnd=int(budget_vnd),
            horizon_days=horizon_days,
            variant="primary",
        )
    ]
    return data, action, actions, sim_res


def build_product_insight_payload(
    *,
    sku: str,
    meta: dict[str, dict[str, Any]],
    plan_res: OptimizationResult | None,
    horizon_days: int,
    effective_budget: float,
    can_view_financials: bool = True,
) -> tuple[dict[str, Any], list[CopilotCtaOut]]:
    """Build verified ProductInsightCard payload with transparent FIFO profit scope breakdown."""
    m = meta[sku]
    product_name = str(m.get("product_name") or sku)
    unit = str(m.get("unit") or "Cái")
    supplier = str(m.get("supplier") or "Nhà cung cấp chung")
    opening_stock = float(m.get("opening_stock") or 0.0)
    incoming_stock = int(m.get("incoming_stock") or 0)
    days_of_cover = float(m.get("days_of_cover") or 0.0)
    forecast_demand = float(m.get("scaled_demand") or 0.0)

    row_info: dict[str, Any] | None = None
    if plan_res is not None:
        _, _, by_sku = _extract_fifo_profit_breakdown(plan_res, meta)
        row_info = by_sku.get(sku)

    buy_qty = int(row_info["buy_qty"]) if row_info else 0
    purchase_cost = float(row_info["purchase_cost"]) if row_info else 0.0
    adj_cost = float(row_info["adj_cost"]) if row_info else float(m.get("purchase_unit_cost") or 0.0)
    adj_price = float(row_info["adj_price"]) if row_info else float(m.get("ref_price") or 0.0)
    unit_profit = float(row_info["unit_profit"]) if row_info else (adj_price - adj_cost)
    margin_pct = (unit_profit / adj_price * 100.0) if adj_price > 0 else 0.0
    total_gp = float(row_info["gross_profit"]) if row_info else 0.0
    new_buy_gp = float(row_info["new_purchase_gross_profit"]) if row_info else 0.0
    sold_from_stock = float(row_info["sold_from_stock"]) if row_info else min(opening_stock, forecast_demand)
    sold_from_buy = float(row_info["sold_from_buy"]) if row_info else min(float(buy_qty), max(0.0, forecast_demand - sold_from_stock))
    is_negative_margin = adj_price > 0 and adj_cost >= adj_price

    if can_view_financials and is_negative_margin:
        status = "warning"
        status_label = "Giá nhập cao hơn hoặc bằng giá bán"
    elif _is_low_stock(m):
        status = "low"
        status_label = "Có nguy cơ sắp hết hàng"
    elif _is_overstock(m):
        status = "overstock"
        status_label = "Đang tồn nhiều, nên giảm nhập"
    else:
        status = "healthy"
        status_label = "Tồn kho ổn định"

    reasons: list[dict[str, str]] = []
    if can_view_financials and is_negative_margin:
        reasons.append(
            {
                "title": "Bị khóa đề xuất do biên lợi nhuận âm",
                "detail": (
                    f"Giá nhập ({_fmt_vnd(adj_cost)}) đang cao hơn hoặc bằng giá bán ({_fmt_vnd(adj_price)}), "
                    "nên hệ thống tạm khóa không tự động đề xuất nhập."
                ),
                "tone": "warning",
            }
        )
    elif _is_low_stock(m):
        reasons.append(
            {
                "title": "Nguy cơ hết hàng",
                "detail": f"Tồn kho hiện tại chỉ còn đủ bán khoảng {_fmt_num(days_of_cover)} ngày"
                + (f" (đang về thêm {incoming_stock} {unit})." if incoming_stock > 0 else "."),
                "tone": "danger",
            }
        )
    elif _is_overstock(m):
        reasons.append(
            {
                "title": "Lượng tồn kho cao hơn mức cần thiết",
                "detail": f"Lượng tồn {_fmt_num(opening_stock)} {unit} hiện đủ bán khoảng {_fmt_num(days_of_cover)} ngày, chưa nên nhập thêm.",
                "tone": "warning",
            }
        )

    if forecast_demand > opening_stock:
        reasons.append(
            {
                "title": "Nhu cầu cao hơn tồn kho",
                "detail": f"Dự kiến bán khoảng {_fmt_num(forecast_demand)} {unit} trong {horizon_days} ngày tới, trong khi kho còn {_fmt_num(opening_stock)} {unit}.",
                "tone": "primary",
            }
        )
    else:
        reasons.append(
            {
                "title": "Tồn kho đáp ứng nhu cầu ngắn hạn",
                "detail": f"Dự kiến bán {_fmt_num(forecast_demand)} {unit} trong {horizon_days} ngày, tồn hiện tại {_fmt_num(opening_stock)} {unit}.",
                "tone": "neutral",
            }
        )

    if can_view_financials and buy_qty == 0 and _is_low_stock(m) and not is_negative_margin:
        reasons.append(
            {
                "title": "Chưa nằm trong hạn mức ngân sách hiện tại",
                "detail": (
                    f"Với ngân sách {_fmt_vnd(effective_budget)}, hệ thống ưu tiên vốn cho các mặt hàng cấp bách hoặc hiệu quả vốn cao hơn trước."
                ),
                "tone": "warning",
            }
        )
    elif can_view_financials and not is_negative_margin and unit_profit > 0:
        reasons.append(
            {
                "title": "Có biên lợi nhuận dương",
                "detail": (
                    f"Ước tính lãi gộp {_fmt_vnd(unit_profit)} trên mỗi {unit} bán ra (biên lãi khoảng {margin_pct:.1f}%)."
                ),
                "tone": "primary",
            }
        )

    profit_scope_note: str | None = None
    if can_view_financials and total_gp > 0 and not is_negative_margin:
        total_sold = round(sold_from_stock + sold_from_buy, 1)
        if buy_qty > 0:
            profit_scope_note = (
                f"Tổng lãi gộp dự kiến {_fmt_vnd(total_gp)} được tính trên toàn bộ {_fmt_num(total_sold)} {unit} "
                f"dự kiến bán trong {horizon_days} ngày ({_fmt_num(sold_from_stock)} {unit} tồn kho + {_fmt_num(sold_from_buy)} {unit} nhập mới). "
                f"Riêng phần hàng nhập mới ước lãi {_fmt_vnd(new_buy_gp)}."
            )
        else:
            profit_scope_note = (
                f"Lãi gộp dự kiến {_fmt_vnd(total_gp)} tính trên {_fmt_num(sold_from_stock)} {unit} bán từ tồn kho hiện có trong {horizon_days} ngày."
            )

    data: dict[str, Any] = {
        "sku": sku,
        "product_name": product_name,
        "unit": unit,
        "supplier": supplier,
        "status": status,
        "status_label": status_label,
        "horizon_days": horizon_days,
        "current_stock": round(opening_stock, 1),
        "incoming_stock": incoming_stock,
        "days_of_cover": round(days_of_cover, 1),
        "forecast_demand": round(forecast_demand, 1),
        "recommended_qty": buy_qty,
        "estimated_cost_vnd": round(purchase_cost) if can_view_financials else None,
        "unit_cost_vnd": round(adj_cost) if can_view_financials else None,
        "ref_price_vnd": round(adj_price) if can_view_financials else None,
        "unit_profit_vnd": round(unit_profit) if can_view_financials else None,
        "margin_pct": round(margin_pct, 1) if can_view_financials else None,
        "total_gross_profit_vnd": round(total_gp) if can_view_financials else None,
        "new_purchase_gross_profit_vnd": round(new_buy_gp) if can_view_financials else None,
        "sold_from_stock": sold_from_stock,
        "sold_from_buy": sold_from_buy,
        "profit_scope_note": profit_scope_note,
        "reasons": reasons[:3],
        "can_view_financials": can_view_financials,
    }

    actions: list[CopilotCtaOut] = [
        CopilotCtaOut(
            type="navigate",
            label="Xem phương án nhập hàng",
            path="/app/orders",
            horizon_days=horizon_days,
            sku=sku,
            variant="primary",
        ),
        CopilotCtaOut(
            type="navigate",
            label="Xem chi tiết Hàng hóa",
            path=f"/app/products?q={sku}",
            sku=sku,
            variant="secondary",
        ),
    ]
    return data, actions


def build_comparison_table_payload(
    *,
    skus: list[str],
    meta: dict[str, dict[str, Any]],
    horizon_days: int,
    can_view_financials: bool = True,
    title: str | None = None,
) -> dict[str, Any]:
    """Build structured side-by-side ComparisonTableCard payload (strips ALL financial rows for Staff)."""
    valid_skus = [s for s in skus if s in meta]
    products: list[dict[str, Any]] = []
    meta_rows: list[dict[str, Any]] = []
    for sku in valid_skus:
        m = meta[sku]
        meta_rows.append(m)
        products.append(
            {
                "sku": sku,
                "product_name": str(m.get("product_name") or sku),
                "unit": str(m.get("unit") or "Cái"),
                "supplier": str(m.get("supplier") or "Nhà cung cấp chung"),
            }
        )

    def _status_text(m: dict[str, Any]) -> str:
        ref_price = float(m.get("ref_price") or 0.0)
        unit_cost = float(m.get("purchase_unit_cost") or 0.0)
        if can_view_financials and ref_price > 0.0 and unit_cost >= ref_price:
            return "Biên lãi âm"
        if _is_low_stock(m):
            return "Sắp hết"
        if _is_overstock(m):
            return "Đang ôm vốn"
        return "Ổn định"

    rows: list[dict[str, Any]] = [
        {
            "metric_label": "Tồn kho hiện tại",
            "values": [round(float(m.get("opening_stock") or 0.0), 1) for m in meta_rows],
            "format": "qty",
        },
        {
            "metric_label": "Hàng đang về",
            "values": [int(m.get("incoming_stock") or 0) for m in meta_rows],
            "format": "qty",
        },
        {
            "metric_label": "Số ngày đủ bán",
            "values": [round(_safe_days_of_cover(m, 0.0), 1) for m in meta_rows],
            "format": "days",
        },
        {
            "metric_label": f"Nhu cầu dự kiến ({horizon_days} ngày)",
            "values": [round(float(m.get("scaled_demand") or 0.0), 1) for m in meta_rows],
            "format": "qty",
        },
        {
            "metric_label": "Trạng thái tồn kho",
            "values": [_status_text(m) for m in meta_rows],
            "format": "text",
        },
        {
            "metric_label": "Nhà cung cấp",
            "values": [str(m.get("supplier") or "Nhà cung cấp chung") for m in meta_rows],
            "format": "text",
        },
        {
            "metric_label": "Quy cách / Đặt tối thiểu",
            "values": [
                f"{max(1, int(m.get('pack_size') or 1))} / {max(1, int(m.get('minimum_order_qty') or 1))} {str(m.get('unit') or 'Cái')}"
                for m in meta_rows
            ],
            "format": "text",
        },
    ]

    if can_view_financials:
        unit_costs = [float(m.get("purchase_unit_cost") or 0.0) for m in meta_rows]
        ref_prices = [float(m.get("ref_price") or 0.0) for m in meta_rows]
        unit_profits = [p - c for p, c in zip(ref_prices, unit_costs)]
        margin_pcts = [
            round(((p - c) / p) * 100.0, 1) if p > 0.0 else 0.0
            for p, c in zip(ref_prices, unit_costs)
        ]
        projected_gps = [
            round(float(m.get("scaled_demand") or 0.0) * up)
            for m, up in zip(meta_rows, unit_profits)
        ]
        rows.extend(
            [
                {
                    "metric_label": "Giá nhập",
                    "values": [round(c) for c in unit_costs],
                    "format": "vnd",
                },
                {
                    "metric_label": "Giá bán tham chiếu",
                    "values": [round(p) for p in ref_prices],
                    "format": "vnd",
                },
                {
                    "metric_label": "Lãi gộp / đơn vị",
                    "values": [round(up) for up in unit_profits],
                    "format": "vnd",
                },
                {
                    "metric_label": "Biên lợi nhuận",
                    "values": margin_pcts,
                    "format": "pct",
                },
                {
                    "metric_label": f"Lãi gộp dự kiến ({horizon_days} ngày)",
                    "values": projected_gps,
                    "format": "vnd",
                },
            ]
        )

    return {
        "title": title or f"So sánh {len(products)} mặt hàng ({horizon_days} ngày)",
        "horizon_days": horizon_days,
        "products": products,
        "rows": rows,
        "can_view_financials": can_view_financials,
    }


def build_zalo_draft_payload(
    *,
    supplier: str,
    store_name: str,
    items: list[dict[str, Any]],
    order_code: str | None = None,
    can_view_financials: bool = True,
    note: str | None = None,
) -> dict[str, Any]:
    """Build copy-ready Vietnamese Zalo order draft card (zero prices or VND symbols for Staff)."""
    sup_label = str(supplier or "Nhà cung cấp").strip() or "Nhà cung cấp"
    store_label = str(store_name or "Cửa hàng").strip() or "Cửa hàng"
    safe_order_code = str(order_code).strip() if (can_view_financials and order_code) else None
    clean_note = str(note or "").strip()[:300]

    lines: list[str] = []
    if can_view_financials:
        header = f"Chào {sup_label}, bên {store_label} xin đặt nhập các mặt hàng sau"
        if safe_order_code:
            header += f" (mã {safe_order_code})"
        lines.append(header + ":")
        total_vnd = 0.0
        for it in items:
            name = str(it.get("product_name") or it.get("sku") or "Mặt hàng").strip()
            qty = max(0, int(it.get("qty") or it.get("order_qty") or 0))
            unit = str(it.get("unit") or "Cái").strip() or "Cái"
            subtotal = float(it.get("subtotal_vnd") or 0.0)
            if subtotal <= 0.0 and float(it.get("unit_cost_vnd") or 0.0) > 0.0 and qty > 0:
                subtotal = float(it["unit_cost_vnd"]) * qty
            if subtotal > 0.0:
                total_vnd += subtotal
                lines.append(f"- {name}: {qty} {unit} (tạm tính {_fmt_vnd(subtotal)})")
            else:
                lines.append(f"- {name}: {qty} {unit}")
        if total_vnd > 0.0:
            lines.append(f"Tổng tạm tính: {_fmt_vnd(total_vnd)}.")
        if clean_note:
            lines.append(f"Ghi chú: {clean_note}")
        lines.append("Nhờ bên mình xác nhận lịch giao hàng sớm giúp nhé. Cảm ơn!")
    else:
        # Strict Staff RBAC: ONLY product names, units, and quantities; ZERO unit prices, subtotals, or VND symbols.
        lines.append(f"Chào {sup_label}, bên {store_label} xin nhập các mặt hàng sau:")
        for it in items:
            name = str(it.get("product_name") or it.get("sku") or "Sản phẩm").strip()
            qty = max(0, int(it.get("qty") or it.get("order_qty") or 0))
            unit = str(it.get("unit") or "Cái").strip() or "Cái"
            lines.append(f"- {name}: {qty} {unit}")
        if clean_note:
            scrubbed_note = re.sub(
                r"(?i)(?<!\w)\d[\d.,]*\s*(?:vnđ|vnd|đồng|dong|₫|đ)(?!\w)",
                "",
                clean_note,
            ).strip()
            if scrubbed_note:
                lines.append(f"Ghi chú: {scrubbed_note}")
        lines.append("Nhờ bên mình xác nhận lịch giao sớm giúp nhé. Cảm ơn!")

    return {
        "supplier": sup_label,
        "order_code": safe_order_code,
        "message_text": "\n".join(lines),
        "item_count": len(items),
    }


def build_purchase_order_cards(
    db: Session | None,
    store_id: int,
    order_code: str | None,
    can_view_financials: bool,
    *,
    status_filter: str | None = None,
    limit: int = 3,
) -> tuple[dict[str, Any], list[CopilotCtaOut], str]:
    """Build structured PurchaseOrderCard payload from real tenant PurchaseOrders."""
    if db is None:
        return {"orders": []}, [], "Hiện chưa truy xuất được danh sách đơn nhập hàng."

    order_code_clean = str(order_code or "").strip() or None
    target_id: int | None = None
    invalid_order_code = False
    if order_code_clean is not None:
        m = re.search(r"(\d+)", order_code_clean)
        if m:
            target_id = int(m.group(1))
        else:
            invalid_order_code = True

    cap = max(1, min(int(limit or 3), 10))
    if invalid_order_code:
        rows: list[PurchaseOrder] = []
    else:
        stmt = (
            select(PurchaseOrder)
            .where(PurchaseOrder.store_id == store_id)
            .order_by(PurchaseOrder.id.desc())
        )
        if status_filter and status_filter.strip():
            stmt = stmt.where(PurchaseOrder.status == status_filter.strip().lower())
        if target_id is not None:
            stmt = stmt.where(PurchaseOrder.id == target_id)
        rows = list(db.scalars(stmt.limit(cap)).all())

    cards: list[dict[str, Any]] = []
    for po in rows:
        sync_map = po.kiotviet_po_sync_json if isinstance(po.kiotviet_po_sync_json, dict) else {}
        groups = po.supplier_groups_json if isinstance(po.supplier_groups_json, list) else []
        sup_entries: list[dict[str, Any]] = []
        completed_n = 0
        draft_n = 0
        cancelled_n = 0
        for grp in groups:
            if not isinstance(grp, dict):
                continue
            sup_name = str(grp.get("supplier") or "Nhà cung cấp chung")
            kv = sync_map.get(sup_name) if isinstance(sync_map.get(sup_name), dict) else None
            st = str(kv.get("status") or "") if kv else ""
            if st == "completed":
                completed_n += 1
            elif st == "draft":
                draft_n += 1
            elif st == "cancelled":
                cancelled_n += 1
            sup_entries.append(
                {
                    "supplier": sup_name,
                    "item_count": int(grp.get("item_count") or 0),
                    "total_vnd": round(float(grp.get("total_vnd") or 0)) if can_view_financials else None,
                    "po_code": str(kv.get("po_code") or "") if kv else None,
                    "po_status": st or "not_pushed",
                }
            )

        total_sups = len(sup_entries)
        if po.status == "received" or (total_sups > 0 and completed_n == total_sups):
            st_label, st_tone = "Đã nhập kho", "success"
        elif total_sups > 0 and cancelled_n == total_sups:
            st_label, st_tone = "Phiếu đã hủy", "danger"
        elif (completed_n + draft_n) > 0 and total_sups > 1 and (completed_n + draft_n) < total_sups:
            st_label, st_tone = f"Tạo phiếu một phần ({completed_n + draft_n}/{total_sups} nhà cung cấp)", "warning"
        elif draft_n > 0:
            st_label, st_tone = "Đã tạo phiếu tạm", "warning"
        else:
            st_label, st_tone = "Chưa tạo phiếu KiotViet", "neutral"

        created_str = po.created_at.strftime("%d/%m/%Y %H:%M") if isinstance(po.created_at, datetime) else ""
        cards.append(
            {
                "order_id": po.id,
                "order_code": f"PO-{po.id:05d}",
                "created_at": created_str,
                "horizon_days": int(po.horizon_days or 7),
                "item_count": int(po.item_count or 0),
                "total_cost_vnd": int(po.total_cost_vnd or 0) if can_view_financials else None,
                "budget_vnd": int(po.budget_vnd or 0) if can_view_financials else None,
                "status_label": st_label,
                "status_tone": st_tone,
                "suppliers": sup_entries,
            }
        )

    actions = [
        CopilotCtaOut(
            type="navigate",
            label="Mở lịch sử đơn nhập",
            path="/app/orders?tab=history",
            variant="primary",
        )
    ]
    if not cards:
        lead = (
            f"Cửa hàng chưa có đơn nhập nào khớp mã {order_code}."
            if order_code
            else "Cửa hàng hiện chưa có đơn nhập hàng nào được lưu."
        )
        actions = [
            CopilotCtaOut(
                type="navigate",
                label="Lập đơn nhập hàng mới",
                path="/app/orders",
                variant="primary",
            )
        ]
    else:
        latest = cards[0]
        latest_code_display = str(latest["order_code"]).replace("PO-", "#")
        lead = (
            f"Đơn nhập gần nhất là đơn {latest_code_display} ({latest['created_at']}) gồm "
            f"{latest['item_count']} mặt hàng"
            + (f", tổng {_fmt_vnd(latest['total_cost_vnd'])}" if latest["total_cost_vnd"] is not None else "")
            + f" · trạng thái: {latest['status_label']}."
        )
    return {"orders": cards, "can_view_financials": can_view_financials}, actions, lead


V3_TOOL_STEP_LABELS: dict[str, str] = {
    # Group 1: Read & Analytics (8)
    "lookup_sku": "Tra cứu chi tiết tồn kho và dự báo mặt hàng",
    "query_products": "Lọc và xếp hạng danh mục mặt hàng",
    "compare_skus": "So sánh đối chiếu các mặt hàng",
    "get_monthly_sales": "Tổng hợp doanh thu bán hàng theo tháng",
    "get_purchase_orders": "Kiểm tra lịch sử đơn nhập và phiếu KiotViet",
    "get_store_suppliers": "Tổng hợp danh sách nhà cung cấp",
    "get_data_quality_and_sync": "Kiểm tra tình trạng đồng bộ và chất lượng dữ liệu",
    "search_product_guide": "Tra cứu hướng dẫn sử dụng RetailPilot và KiotViet",
    # Group 2: What-If Optimization (1 + legacy alias)
    "simulate_scenario": "Chạy mô phỏng kịch bản nhập hàng tối ưu",
    "simulate_budget_plan": "Chạy mô phỏng phương án tối ưu nhập hàng",
    # Group 3: Smart UX & HITL Proposals (8)
    "ask_clarification": "Đặt câu hỏi làm rõ nhu cầu cửa hàng",
    "navigate_screen": "Chuẩn bị liên kết mở màn hình liên quan",
    "draft_zalo_message": "Soạn tin nhắn đặt hàng gửi nhà cung cấp qua Zalo",
    "propose_order_draft": "Chuẩn bị thẻ xem trước bản nháp đơn nhập",
    "propose_confirm_purchase_order": "Kiểm tra số liệu và lập thẻ xem trước chốt đơn",
    "propose_sku_override": "Chuẩn bị bảng đối chiếu cập nhật thông số mặt hàng",
    "propose_pos_sync": "Kiểm tra kết nối và chuẩn bị thẻ đồng bộ KiotViet",
    "propose_store_memory": "Chuẩn bị thẻ cập nhật quy tắc cửa hàng",
    # Legacy v2 tool keys kept for backward compatibility
    "get_inventory_summary": "Kiểm tra tình trạng tồn kho cửa hàng",
    "check_data_quality": "Kiểm tra báo cáo chất lượng dữ liệu KiotViet",
    "check_forecast": "Kiểm tra dữ liệu dự báo nhu cầu bán hàng",
}


def get_tool_step_label(tool_name: str) -> str:
    """Return a plain-Vietnamese step label for any v3 or legacy v2 Copilot tool."""
    return V3_TOOL_STEP_LABELS.get(str(tool_name or ""), "Phân tích dữ liệu cửa hàng KiotViet")


def build_tool_steps(
    tools_used: list[str],
    response_type: CopilotResponseType,
) -> list[CopilotToolStepOut]:
    """Translate executed backend tools into clean shop-owner readable steps."""
    steps: list[CopilotToolStepOut] = []
    seen: set[str] = set()

    def add(label: str) -> None:
        if label not in seen:
            seen.add(label)
            steps.append(CopilotToolStepOut(label=label, status="done"))

    if response_type == "budget_simulation":
        add("Xác định ngân sách và khung kế hoạch")
        add("Kiểm tra tồn kho và hàng đang về")
        add("Tính toán phương án tối ưu nhập hàng")
        return steps

    for t in tools_used:
        if t in V3_TOOL_STEP_LABELS:
            add(V3_TOOL_STEP_LABELS[t])
    if not steps:
        add("Phân tích dữ liệu cửa hàng KiotViet")
    return steps
