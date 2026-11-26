"""What-if Scenario Simulator (A vs B), Purchase Order export, and JSON Audit snapshots."""
from __future__ import annotations

import datetime
from dataclasses import dataclass, field
import io
import json
from pathlib import Path
import re
import pandas as pd

from src.analytics import forecast_unit_key
from src.config import AUDIT_DIR
from src.forecasting import remaining_demand
from src.optimizer import (
    OptimizationResult,
    ScenarioParams,
    SkuInputItem,
    solve_greedy_safe,
    solve_greedy_v1,
    solve_ortools_mip,
)
from src.planning_inputs import InputReconciliation, stock_matches_sales_cutoff
from src.spreadsheet_security import sanitize_dataframe_for_export


@dataclass
class PurchaseContext:
    summary: pd.DataFrame
    skus: list[str]
    stock_map: dict[str, float]
    known_stock: set[str]
    buying_terms: dict[str, dict]
    inbound: dict[str, int]
    stock_date: str | None
    default_horizon: str
    date_matches: bool
    order_arrivals: dict[str, str] = field(default_factory=dict)
    target_end: str | None = None

    @property
    def late_order_skus(self) -> list[str]:
        return [sku for sku, arrival in self.order_arrivals.items() if self.target_end and arrival > self.target_end]

    def snapshot_matches(self, horizon: str) -> bool:
        return self.date_matches and (self.default_horizon != "mid_month" or horizon == "mid_month")

    def build_items(self, demand_map: dict[str, int], horizon: str) -> list[SkuInputItem]:
        if horizon == "mid_month":
            sold = self.summary.set_index("sku")["partial_month_actual"].fillna(0)
            demand_map = {
                sku: remaining_demand(qty, float(sold.get(sku, 0))) for sku, qty in demand_map.items()
            }
        return build_sku_items(
            self.summary, self.skus, demand_map, self.stock_map,
            purchase_terms=self.buying_terms,
            incoming_stock=self.inbound if self.snapshot_matches(horizon) else {},
            order_arrivals=self.order_arrivals, target_end=self.target_end,
        )


def resolve_purchase_context(
    summary: pd.DataFrame, skus: list[str], *, review: InputReconciliation | None,
    stock_map: dict[str, float], known_stock: set[str], stock_date: str | None,
    uses_review_stock: bool, target_period: str, sales_through: str, has_partial: bool,
) -> PurchaseContext:
    """Resolve the available supply and verified purchase terms for both planning screens."""
    scope = set(skus)
    known = known_stock & scope
    units = summary.set_index("sku")["unit"]
    target_end = pd.Period(target_period, freq="M").end_time.date().isoformat()
    next_day = (datetime.date.fromisoformat(sales_through) + datetime.timedelta(days=1)).isoformat()
    date_matches = stock_date is None or (
        stock_date <= target_end and stock_matches_sales_cutoff(stock_date, sales_through)
    )
    mid_month = has_partial and bool(stock_date and stock_date.startswith(target_period))
    order_date = datetime.date.fromisoformat(stock_date or next_day)
    terms = {
        sku: term for sku, term in (review.matched_terms.items() if review else ())
        if sku in scope and forecast_unit_key(term["unit"]) == forecast_unit_key(units[sku])
        and (not term["quote_date"] or term["quote_date"] <= order_date.isoformat())
    }
    inbound = {}
    order_arrivals = {
        sku: (order_date + datetime.timedelta(
            days=min(int(term["lead_days"]), (datetime.date.max - order_date).days)
        )).isoformat()
        for sku, term in terms.items() if term.get("lead_days") is not None
    }
    if uses_review_stock and review and stock_date and date_matches:
        for sku in known:
            row = review.matched_stock.get(sku)
            if row and row["arrival"] and stock_date <= row["arrival"] <= target_end:
                qty = row["incoming"]
                if qty is not None and float(qty).is_integer():
                    inbound[sku] = int(qty)
    return PurchaseContext(
        summary, skus, dict(stock_map), known, terms, inbound, stock_date,
        "mid_month" if mid_month else "full_month", date_matches, order_arrivals, target_end,
    )


def build_sku_items(
    sku_summary: pd.DataFrame,
    skus: list[str],
    demand_map: dict[str, int],
    stock_map: dict[str, float] | None = None,
    stock_cost_map: dict[str, float] | None = None,
    purchase_terms: dict[str, dict] | None = None,
    incoming_stock: dict[str, int] | None = None,
    order_arrivals: dict[str, str] | None = None,
    target_end: str | None = None,
) -> list[SkuInputItem]:
    """Assemble SkuInputItem list cleanly from sku_summary + demand, opening stock & optional FIFO stock cost dicts."""
    stock_map = stock_map or {}
    stock_cost_map = stock_cost_map or {}
    purchase_terms = purchase_terms or {}
    incoming_stock = incoming_stock or {}
    order_arrivals = order_arrivals or {}
    meta = sku_summary.set_index("sku")
    items: list[SkuInputItem] = []
    for sku in skus:
        if sku not in meta.index:
            continue
        r = meta.loc[sku]
        if not bool(r["has_valid_cost"]):
            continue
        terms = purchase_terms.get(sku, {})
        items.append(
            SkuInputItem(
                sku=str(sku),
                product_name=str(r["product_name"]),
                base_demand=int(demand_map.get(sku, int(r["baseline_v1_demand"]))),
                opening_stock=float(stock_map.get(sku, 0)),
                ref_price=float(r["ref_price"]),
                ref_cost=float(r["ref_cost"]),
                unit=str(r.get("unit", "Cái")),
                opening_stock_cost=float(stock_cost_map[sku]) if sku in stock_cost_map and stock_cost_map[sku] is not None else None,
                purchase_unit_cost=terms.get("price"),
                pack_size=int(terms.get("pack", 1)),
                minimum_order_qty=int(terms.get("minimum", 1)),
                incoming_stock=incoming_stock.get(sku, 0),
                order_arrival=order_arrivals.get(sku),
                delivery_in_period=not target_end or sku not in order_arrivals or order_arrivals[sku] <= target_end,
            )
        )
    return items


def run_single_scenario(
    items: list[SkuInputItem],
    params: ScenarioParams,
    solver_mode: str = "mip",
) -> OptimizationResult:
    if solver_mode == "greedy":
        return solve_greedy_v1(items, params)
    if solver_mode == "greedy_safe":
        return solve_greedy_safe(items, params)
    return solve_ortools_mip(items, params)


def compare_scenarios(
    items_a: list[SkuInputItem],
    params_a: ScenarioParams,
    items_b: list[SkuInputItem],
    params_b: ScenarioParams,
    solver_mode: str = "mip",
) -> dict:
    """Run two scenarios side by side and produce synchronized KPI + SKU comparison tables."""
    res_a = run_single_scenario(items_a, params_a, solver_mode=solver_mode)
    res_b = run_single_scenario(items_b, params_b, solver_mode=solver_mode)

    ka, kb = res_a.kpis, res_b.kpis
    kpi_rows = [
        ("Ngân sách khai báo (VND)", ka["budget"], kb["budget"], kb["budget"] - ka["budget"], "money"),
        ("Vốn mua bổ sung (VND)", ka["purchase_cost"], kb["purchase_cost"], kb["purchase_cost"] - ka["purchase_cost"], "money"),
        ("Ngân sách còn lại (VND)", ka["budget_remaining"], kb["budget_remaining"], kb["budget_remaining"] - ka["budget_remaining"], "money"),
        ("Giá trị bán mô phỏng (VND)", ka["revenue"], kb["revenue"], kb["revenue"] - ka["revenue"], "money"),
        ("Lãi gộp mô phỏng (VND)", ka["gross_profit"], kb["gross_profit"], kb["gross_profit"] - ka["gross_profit"], "money"),
        ("Biên lãi gộp (%)", ka["gross_margin_pct"], kb["gross_margin_pct"], kb["gross_margin_pct"] - ka["gross_margin_pct"], "pct"),
        ("Nhu cầu giả định (đv)", ka["total_demand"], kb["total_demand"], kb["total_demand"] - ka["total_demand"], "int"),
        ("Số lượng mua bổ sung (đv)", ka["total_buy"], kb["total_buy"], kb["total_buy"] - ka["total_buy"], "int"),
        ("Tỷ lệ đáp ứng nhu cầu (%)", ka["fill_rate_pct"], kb["fill_rate_pct"], kb["fill_rate_pct"] - ka["fill_rate_pct"], "pct"),
        ("Số đơn vị còn thiếu (đv)", ka["total_unmet"], kb["total_unmet"], kb["total_unmet"] - ka["total_unmet"], "int"),
    ]
    kpi_df = pd.DataFrame(kpi_rows, columns=["Chỉ tiêu", "Kịch bản A", "Kịch bản B", "Chênh lệch (B - A)", "fmt"])

    sku_comp = pd.DataFrame()
    if res_a.valid and res_b.valid:
        a_sub = res_a.plan_df[["sku", "product_name", "demand", "buy_qty", "purchase_cost", "gross_profit", "unmet_qty"]].rename(
            columns={
                "demand": "Nhu cầu A",
                "buy_qty": "Nhập A",
                "purchase_cost": "Vốn nhập A",
                "gross_profit": "Lãi gộp A",
                "unmet_qty": "Thiếu A",
            }
        )
        b_sub = res_b.plan_df[["sku", "demand", "buy_qty", "purchase_cost", "gross_profit", "unmet_qty"]].rename(
            columns={
                "demand": "Nhu cầu B",
                "buy_qty": "Nhập B",
                "purchase_cost": "Vốn nhập B",
                "gross_profit": "Lãi gộp B",
                "unmet_qty": "Thiếu B",
            }
        )
        sku_comp = a_sub.merge(b_sub, on="sku", how="outer")
        sku_comp["Chênh SL nhập (B-A)"] = sku_comp["Nhập B"] - sku_comp["Nhập A"]
        sku_comp["Chênh Lãi gộp (B-A)"] = sku_comp["Lãi gộp B"] - sku_comp["Lãi gộp A"]

    return {
        "result_a": res_a,
        "result_b": res_b,
        "kpi_comparison_df": kpi_df,
        "sku_comparison_df": sku_comp,
    }


def compute_approval_stamp(
    result: OptimizationResult,
    inventory_confirmed: bool = False,
    purchase_terms_confirmed: bool = False,
    approved_by_user: bool = False,
) -> str:
    """
    3-tier governance stamp separating mathematical validity, simulation drafts,
    purchase proposals, and human-approved POs. All human confirmations default to False.
    """
    if not result.valid:
        return "KHÔNG HỢP LỆ — LỖI DỮ LIỆU"
    if not result.kpis.get("budget_compliant", False):
        return "BẢN NHÁP — VƯỢT NGÂN SÁCH"
    if any(a.get("bought_qty", 0) > 0 for a in result.negative_margin_alerts):
        return "BẢN NHÁP — CÓ HÀNG DỰ KIẾN BÁN LỖ"
    if "pack_violation" in result.plan_df and result.plan_df["pack_violation"].any():
        return "BẢN NHÁP — SAI QUY CÁCH KIỆN HOẶC MOQ"
    if "delivery_violation" in result.plan_df and result.plan_df["delivery_violation"].any():
        return "BẢN NHÁP — GIAO SAU KỲ"
    if len(result.plan_df) > 0 and "over_order_qty" in result.plan_df.columns and result.plan_df["over_order_qty"].gt(0).any():
        return "BẢN NHÁP — NHẬP VƯỢT NHU CẦU"
    if result.solver_status in ("INVALID", "FALLBACK"):
        return "BẢN NHÁP — CHƯA CÓ NGHIỆM TIN CẬY"
    if not inventory_confirmed:
        return "BẢN MÔ PHỎNG — CHƯA XÁC NHẬN TỒN KHO"
    if not purchase_terms_confirmed:
        return "BẢN ĐỀ XUẤT — CHƯA XÁC NHẬN ĐIỀU KIỆN MUA"
    if not approved_by_user:
        return "BẢN ĐỀ XUẤT — CHỜ PHÊ DUYỆT"
    if result.manual_override:
        return "Đã chốt đơn (có điều chỉnh số lượng)"
    return "Đã chốt đơn (theo đề xuất hệ thống)"


def export_order_excel_bytes(
    result: OptimizationResult,
    inventory_confirmed: bool = False,
    purchase_terms_confirmed: bool = False,
    approved_by_user: bool = False,
    inventory_mode_label: str = "Chưa xác nhận tồn kho",
    planning_mode_label: str = "Lập kế hoạch đầu kỳ (trọn tháng)",
    plan_revision: str | None = None,
) -> bytes:
    """Export purchase plan to Excel with customer-friendly Vietnamese labels."""
    df = result.plan_df.copy()
    approval_stamp = compute_approval_stamp(
        result,
        inventory_confirmed=inventory_confirmed,
        purchase_terms_confirmed=purchase_terms_confirmed,
        approved_by_user=approved_by_user,
    )
    order_df = pd.DataFrame({
        "Mã hàng": df["sku"],
        "Tên sản phẩm": df["product_name"],
        "Đơn vị": df["unit"],
        "Lượng bán dự kiến": df["demand"],
        "Tồn kho đầu kỳ": df["opening_stock"],
        "Hàng về kịp kỳ": df["incoming_stock"],
        "Ngày dự kiến nhận đơn mới": df["order_arrival"],
        "Số lượng mỗi kiện": df["pack_size"],
        "Số lượng đặt tối thiểu": df["minimum_order_qty"],
        "Số lượng nhập": df["buy_qty"],
        "Đơn giá nhập (VND)": df["adj_cost"].round(2),
        "Nguồn giá nhập": df["cost_source"],
        "Vốn mua bổ sung (VND)": df["purchase_cost"].round(2),
        "Đơn giá bán (VND)": df["adj_price"].round(0),
        "Doanh thu mô phỏng (VND)": df["revenue"].round(0),
        "Lãi gộp mô phỏng (VND)": df["gross_profit"].round(0),
        "Số lượng còn thiếu": df["unmet_qty"],
    })
    kpi_df = pd.DataFrame([
        ("Trạng thái phê duyệt", approval_stamp),
        ("Phiên bản kế hoạch", plan_revision or "—"),
        ("Tên kịch bản", result.scenario.name),
        ("Chế độ lập kế hoạch", planning_mode_label),
        ("Trạng thái tồn kho", inventory_mode_label),
        ("Phương pháp tính giá vốn mô phỏng", "Ưu tiên bán tồn cũ trước, hàng nhập mới theo giá hiện tại"),
        ("Thỏa mãn mọi ràng buộc", "ĐẠT" if result.constraints_satisfied else "CÓ CẢNH BÁO"),
        ("Điều chỉnh số lượng thủ công", "CÓ" if result.manual_override else "KHÔNG"),
        ("Tuân thủ ngân sách", "ĐẠT" if result.kpis["budget_compliant"] else "VƯỢT NGÂN SÁCH"),
        ("Ngân sách khai báo (VND)", round(result.kpis["budget"], 0)),
        ("Tổng vốn mua bổ sung (VND)", round(result.kpis["purchase_cost"], 0)),
        ("Ngân sách còn lại (VND)", round(result.kpis["budget_remaining"], 0)),
        ("Tổng giá trị bán mô phỏng (VND)", round(result.kpis["revenue"], 0)),
        ("Tổng lãi gộp mô phỏng (VND)", round(result.kpis["gross_profit"], 0)),
        ("Tỷ lệ đáp ứng lượng bán dự kiến (%)", round(result.kpis["fill_rate_pct"], 2)),
        ("Tổng đơn vị thiếu", result.kpis["total_unmet"]),
    ], columns=["Chỉ tiêu", "Giá trị"])

    safe_kpi_df = sanitize_dataframe_for_export(kpi_df, text_columns={"Chỉ tiêu"})
    safe_order_df = sanitize_dataframe_for_export(
        order_df,
        text_columns={"Mã hàng", "Tên sản phẩm", "Đơn vị", "Nguồn giá nhập"},
    )

    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        safe_kpi_df.to_excel(writer, sheet_name="Tong_hop_don_nhap", index=False)
        safe_order_df.to_excel(writer, sheet_name="Chi_tiet_SKU", index=False)
    return buf.getvalue()


def export_order_csv_bytes(
    result: OptimizationResult,
    inventory_confirmed: bool = False,
    purchase_terms_confirmed: bool = False,
    approved_by_user: bool = False,
    plan_revision: str | None = None,
) -> bytes:
    df = result.plan_df[[
        "sku", "product_name", "unit", "demand", "opening_stock", "incoming_stock", "order_arrival",
        "pack_size", "minimum_order_qty", "buy_qty", "adj_cost", "cost_source",
        "purchase_cost", "adj_price", "revenue", "gross_profit", "unmet_qty",
    ]].copy()
    df["budget_vnd"] = result.kpis["budget"]
    if plan_revision is not None:
        df["plan_revision"] = plan_revision
    df["approval_status"] = compute_approval_stamp(
        result,
        inventory_confirmed=inventory_confirmed,
        purchase_terms_confirmed=purchase_terms_confirmed,
        approved_by_user=approved_by_user,
    )
    df["solver_status"] = result.solver_status
    safe_df = sanitize_dataframe_for_export(
        df,
        text_columns={"sku", "product_name", "unit", "cost_source", "approval_status", "solver_status"},
    )
    return safe_df.to_csv(index=False).encode("utf-8-sig")


def build_audit_payload(
    data_sha256: str,
    config_meta: dict,
    results: dict[str, OptimizationResult],
) -> dict:
    """Build deterministic versioned Audit JSON payload for full traceability & reproducibility."""
    scenarios_blob = {}
    plans_blob = {}
    kpis_blob = {}
    any_override = False
    all_compliant = True
    all_constraints_ok = True
    solver_meta = {}

    for key, res in results.items():
        any_override = any_override or bool(res.manual_override)
        all_compliant = all_compliant and bool(res.kpis.get("budget_compliant", False))
        all_constraints_ok = all_constraints_ok and bool(res.constraints_satisfied)
        scenarios_blob[key] = {
            "name": res.scenario.name,
            "budget": float(res.scenario.budget),
            "cost_delta": float(res.scenario.cost_delta),
            "price_delta": float(res.scenario.price_delta),
            "demand_delta": float(res.scenario.demand_delta),
            "risk_level": res.scenario.risk_level,
        }
        kpis_blob[key] = res.kpis
        solver_meta[key] = {
            "solver_name": res.solver_name,
            "solver_status": res.solver_status,
            "stage1_status": res.stage1_status,
            "stage2_status": res.stage2_status,
            "repaired_post_solve": res.repaired_post_solve,
            "constraints_satisfied": res.constraints_satisfied,
            "costing_method": res.costing_method,
            "status_label": res.status_label,
            "negative_margin_alerts": res.negative_margin_alerts,
            "override_warnings": res.override_warnings,
        }
        plans_blob[key] = res.plan_df.to_dict(orient="records") if len(res.plan_df) > 0 else []

    return {
        "schema_version": "1.0",
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "data_sha256": data_sha256,
        "config": config_meta,
        "scenarios": scenarios_blob,
        "kpis": kpis_blob,
        "per_sku_plan": plans_blob,
        "manual_override": any_override,
        "budget_compliant": all_compliant,
        "constraints_satisfied": all_constraints_ok,
        "solver_meta": solver_meta,
    }


def save_audit_snapshot(payload: dict, slug: str = "plan", audit_dir: Path = AUDIT_DIR) -> Path:
    """Persist audit snapshot locally under audit_logs/<timestamp>_<slug>.json."""
    audit_dir.mkdir(parents=True, exist_ok=True)
    safe_slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", slug).strip("_") or "snapshot"
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = audit_dir / f"{ts}_{safe_slug}.json"
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path
