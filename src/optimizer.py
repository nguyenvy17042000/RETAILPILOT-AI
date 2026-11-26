"""
Inventory Purchase Optimizer:
- Sheet 06 compliant input validation (including duplicate-SKU rejection) & double-ceiling rounding
- FIFO opening-stock valuation (historical opening_stock_cost / ref_cost vs shocked new-purchase adj_cost)
- Greedy V1 reference allocator (deterministic tie-breaking, exact Sheet 06 parity)
- Fair Safe Greedy benchmark (ROI-descending with Negative-Margin Guard)
- Google OR-Tools MIP solver (2-stage lexicographic optimization within total time budget,
  honest solver certificates: OPTIMAL / FEASIBLE / REPAIRED_FEASIBLE / FALLBACK)
- Soft Override evaluator distinguishing calculation validity from constraint satisfaction
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math
import time
import numpy as np
import pandas as pd
from ortools.linear_solver import pywraplp


@dataclass
class SkuInputItem:
    sku: str
    product_name: str
    base_demand: int           # Already rounded up integer (D_base)
    opening_stock: float       # Validated to be non-negative integer
    ref_price: float           # Reference selling price (VND)
    ref_cost: float            # Reference unit cost (VND)
    unit: str = "Cái"
    opening_stock_cost: float | None = None  # Historical unit cost for opening stock (FIFO); defaults to ref_cost
    purchase_unit_cost: float | None = None
    pack_size: int = 1
    minimum_order_qty: int = 1
    incoming_stock: int = 0
    order_arrival: str | None = None
    delivery_in_period: bool = True


@dataclass
class ScenarioParams:
    name: str
    budget: float
    cost_delta: float = 0.0     # e.g. +0.05 = +5%
    price_delta: float = 0.0    # e.g. -0.05 = -5%
    demand_delta: float = 0.0   # e.g. +0.20 = +20%
    risk_level: str = "expected"


@dataclass
class OptimizationResult:
    valid: bool
    status_label: str           # "HỢP LỆ", "CÓ CẢNH BÁO RÀNG BUỘC", or "KIỂM TRA LẠI"
    errors: list[str]
    solver_name: str
    scenario: ScenarioParams
    plan_df: pd.DataFrame
    kpis: dict
    negative_margin_alerts: list[dict] = field(default_factory=list)
    override_warnings: list[str] = field(default_factory=list)
    manual_override: bool = False
    solver_status: str = "HEURISTIC"  # "OPTIMAL", "FEASIBLE", "REPAIRED_FEASIBLE", "FALLBACK", "HEURISTIC", "MANUAL", "INVALID"
    constraints_satisfied: bool = True
    stage1_status: str = ""
    stage2_status: str = ""
    repaired_post_solve: bool = False
    costing_method: str = "FIFO_REF_STOCK"


def validate_inputs(items: list[SkuInputItem], params: ScenarioParams) -> list[str]:
    """Validate scenario parameters & per-SKU inputs strictly (matching Sheet 06 Row 9 + duplicate-SKU guard)."""
    errors: list[str] = []
    if not items:
        errors.append("Chưa có mặt hàng nào trong phạm vi lập kế hoạch.")
    if params.budget is None or not np.isfinite(params.budget) or params.budget < 0:
        errors.append("Ngân sách phải là số không âm (>= 0 VND).")
    if params.cost_delta is None or not np.isfinite(params.cost_delta) or params.cost_delta <= -1.0:
        errors.append("Mức thay đổi giá vốn phải lớn hơn -100% (giá vốn sau chỉnh phải dương).")
    if params.price_delta is None or not np.isfinite(params.price_delta) or params.price_delta < -1.0:
        errors.append("Mức giảm giá bán tối đa là -100%.")
    if params.demand_delta is None or not np.isfinite(params.demand_delta) or params.demand_delta < -1.0:
        errors.append("Mức giảm nhu cầu tối đa là -100%.")

    seen_skus: set[str] = set()
    dup_skus: list[str] = []
    for it in items:
        sku_key = str(it.sku).strip()
        if not sku_key:
            errors.append("Mã SKU không được để trống.")
        elif sku_key in seen_skus:
            if sku_key not in dup_skus:
                dup_skus.append(sku_key)
        else:
            seen_skus.add(sku_key)

        if not np.isfinite(it.opening_stock) or it.opening_stock < 0:
            errors.append(f"Tồn kho đầu kỳ của mã {it.sku} không được âm ({it.opening_stock}).")
        elif abs(float(it.opening_stock) - round(float(it.opening_stock))) > 1e-9:
            errors.append(f"Tồn kho đầu kỳ của mã {it.sku} phải là số nguyên (nhập {it.opening_stock}).")
        if not np.isfinite(it.ref_cost) or it.ref_cost <= 0:
            errors.append(f"Giá vốn tham chiếu của mã {it.sku} phải dương (> 0).")
        if it.purchase_unit_cost is not None and (not np.isfinite(it.purchase_unit_cost) or it.purchase_unit_cost <= 0):
            errors.append(f"Giá nhập của mã {it.sku} phải dương (> 0).")
        for label, value, minimum in (
            ("Quy cách kiện", it.pack_size, 1),
            ("Số lượng đặt tối thiểu", it.minimum_order_qty, 1),
            ("Hàng đang về", it.incoming_stock, 0),
        ):
            if not np.isfinite(value) or value < minimum or not float(value).is_integer():
                errors.append(f"{label} của mã {it.sku} phải là số nguyên từ {minimum}.")
        if it.opening_stock_cost is not None and (not np.isfinite(it.opening_stock_cost) or float(it.opening_stock_cost) < 0):
            errors.append(f"Giá vốn tồn kho đầu kỳ của mã {it.sku} phải không âm (>= 0).")
        if not np.isfinite(it.ref_price) or it.ref_price < 0:
            errors.append(f"Giá bán tham chiếu của mã {it.sku} phải không âm (>= 0).")
        if it.base_demand < 0:
            errors.append(f"Nhu cầu gốc của mã {it.sku} không được âm.")

    if dup_skus:
        errors.append(f"Danh sách đầu vào có mã SKU bị trùng: {', '.join(dup_skus)}.")
    return errors


def _prepare_adjusted_items(items: list[SkuInputItem], params: ScenarioParams) -> list[dict]:
    """Apply double-ceiling demand rounding, price/cost shocks, and separate FIFO opening-stock cost."""
    prepared = []
    for it in items:
        stock_int = int(round(float(it.opening_stock)))
        available = stock_int + int(it.incoming_stock)
        d_base = int(it.base_demand)
        d_scen = int(math.ceil(round(d_base * (1.0 + float(params.demand_delta)), 9)))
        purchase_cost = it.purchase_unit_cost if it.purchase_unit_cost is not None else it.ref_cost
        adj_cost = float(purchase_cost) * (1.0 + float(params.cost_delta))
        stock_cost = float(it.opening_stock_cost) if it.opening_stock_cost is not None else float(it.ref_cost)
        adj_price = float(it.ref_price) * (1.0 + float(params.price_delta))
        unit_profit = adj_price - adj_cost
        roi = (unit_profit / adj_cost) if adj_cost > 0 else 0.0
        prepared.append({
            "sku": it.sku,
            "product_name": it.product_name,
            "unit": it.unit,
            "base_demand": d_base,
            "demand": d_scen,
            "stock": available,
            "opening_stock": stock_int,
            "incoming_stock": int(it.incoming_stock),
            "order_arrival": it.order_arrival,
            "delivery_in_period": it.delivery_in_period,
            "stock_cost": stock_cost,
            "unmet_need": max(0, d_scen - available),
            "pack_size": int(it.pack_size),
            "minimum_order_qty": int(it.minimum_order_qty),
            "cost_source": "Báo giá" if it.purchase_unit_cost is not None else "Giá vốn tham chiếu",
            "ref_price": float(it.ref_price),
            "ref_cost": float(it.ref_cost),
            "adj_price": adj_price,
            "adj_cost": adj_cost,
            "unit_profit": unit_profit,
            "roi": roi,
            "is_negative_margin": unit_profit <= 0.0,
        })
    return prepared


def _build_result_from_quantities(
    prepared: list[dict],
    buy_map: dict[str, int],
    params: ScenarioParams,
    solver_name: str,
    manual_override: bool = False,
    solver_status: str = "HEURISTIC",
    stage1_status: str = "",
    stage2_status: str = "",
    repaired_post_solve: bool = False,
) -> OptimizationResult:
    rows = []
    neg_alerts: list[dict] = []
    override_warnings: list[str] = []

    over_ordered_skus: list[str] = []
    total_over_units = 0
    neg_bought_skus: list[str] = []
    invalid_pack_skus: list[str] = []
    late_delivery_skus: list[str] = []

    for it in prepared:
        sku = it["sku"]
        buy = max(0, int(round(buy_map.get(sku, 0))))
        stock = it["stock"]
        dem = it["demand"]
        delivery_violation = buy > 0 and not it["delivery_in_period"]
        if delivery_violation:
            late_delivery_skus.append(sku)
        sold = min(dem, stock + (0 if delivery_violation else buy))
        # FIFO gross profit: opening stock sells first at historical stock_cost; newly bought units use adj_cost
        sold_from_stock = min(sold, stock)
        sold_from_buy = max(0, sold - sold_from_stock)
        unmet = max(0, dem - sold)
        over = max(0, buy - it["unmet_need"])
        invalid_pack = buy > 0 and (buy % it["pack_size"] != 0 or buy < it["minimum_order_qty"])
        if invalid_pack:
            invalid_pack_skus.append(sku)
        cap = buy * it["adj_cost"]
        rev = sold * it["adj_price"]
        cogs_total = sold_from_stock * it["stock_cost"] + sold_from_buy * it["adj_cost"]
        gp = rev - cogs_total

        if it["is_negative_margin"]:
            neg_alerts.append({
                "sku": sku,
                "product_name": it["product_name"],
                "adj_price": round(it["adj_price"], 2),
                "adj_cost": round(it["adj_cost"], 2),
                "unit_profit": round(it["unit_profit"], 2),
                "bought_qty": buy,
            })
            if buy > 0:
                neg_bought_skus.append(sku)

        if over > 0:
            over_ordered_skus.append(sku)
            total_over_units += over

        rows.append({
            "sku": sku,
            "product_name": it["product_name"],
            "unit": it["unit"],
            "base_demand": it["base_demand"],
            "demand": dem,
            "opening_stock": it["opening_stock"],
            "incoming_stock": it["incoming_stock"],
            "order_arrival": it["order_arrival"],
            "delivery_violation": delivery_violation,
            "pack_size": it["pack_size"],
            "minimum_order_qty": it["minimum_order_qty"],
            "cost_source": it["cost_source"],
            "pack_violation": invalid_pack,
            "stock_cost": it["stock_cost"],
            "unmet_need": it["unmet_need"],
            "adj_cost": it["adj_cost"],
            "adj_price": it["adj_price"],
            "unit_profit": it["unit_profit"],
            "roi_pct": it["roi"] * 100.0,
            "is_negative_margin": it["is_negative_margin"],
            "buy_qty": buy,
            "purchase_cost": cap,
            "sold_qty": sold,
            "sold_from_stock": sold_from_stock,
            "sold_from_buy": sold_from_buy,
            "unmet_qty": unmet,
            "over_order_qty": over,
            "revenue": rev,
            "gross_profit": gp,
        })

    plan_df = pd.DataFrame(rows)
    total_demand = int(plan_df["demand"].sum())
    total_buy = int(plan_df["buy_qty"].sum())
    total_sold = int(plan_df["sold_qty"].sum())
    total_unmet = int(plan_df["unmet_qty"].sum())
    purchase_cost = float(plan_df["purchase_cost"].sum())
    revenue = float(plan_df["revenue"].sum())
    gross_profit = float(plan_df["gross_profit"].sum())
    budget = float(params.budget)
    budget_remaining = budget - purchase_cost
    budget_compliant = purchase_cost <= budget + 1e-6
    fill_rate_pct = (total_sold / total_demand * 100.0) if total_demand > 0 else 0.0
    gross_margin_pct = (gross_profit / revenue * 100.0) if revenue > 0 else 0.0

    if not budget_compliant:
        override_warnings.append(
            f"Vượt ngân sách +{purchase_cost - budget:,.0f} VND (Vốn chốt: {purchase_cost:,.0f} / Ngân sách: {budget:,.0f} VND)."
        )
    if neg_bought_skus:
        override_warnings.append(
            f"Đang chốt nhập {len(neg_bought_skus)} mã hàng có biên lãi âm (bán lỗ): {', '.join(neg_bought_skus)}."
        )
    if over_ordered_skus:
        override_warnings.append(
            f"Vượt nhu cầu dự kiến ở {len(over_ordered_skus)} mã (dư {total_over_units} đv — không cộng thêm vào doanh thu/lãi mô phỏng)."
        )

    if invalid_pack_skus:
        override_warnings.append(
            f"Số lượng chốt nhập sai quy cách kiện hoặc dưới MOQ: {', '.join(invalid_pack_skus)}."
        )
    if late_delivery_skus:
        override_warnings.append(f"Hàng đặt mới về sau kỳ dự báo: {', '.join(late_delivery_skus)}.")
    constraints_satisfied = bool(
        budget_compliant and not neg_bought_skus and not over_ordered_skus
        and not invalid_pack_skus and not late_delivery_skus
    )
    status_lbl = "HỢP LỆ" if constraints_satisfied else "CÓ CẢNH BÁO RÀNG BUỘC"

    kpis = {
        "budget": budget,
        "purchase_cost": purchase_cost,
        "budget_remaining": budget_remaining,
        "budget_compliant": budget_compliant,
        "constraints_satisfied": constraints_satisfied,
        "total_demand": total_demand,
        "total_buy": total_buy,
        "total_sold": total_sold,
        "total_unmet": total_unmet,
        "fill_rate_pct": fill_rate_pct,
        "revenue": revenue,
        "gross_profit": gross_profit,
        "gross_margin_pct": gross_margin_pct,
        "negative_margin_sku_count": len(neg_alerts),
        "manual_override": manual_override,
        "costing_method": "FIFO_REF_STOCK",
    }

    return OptimizationResult(
        valid=True,
        status_label=status_lbl,
        errors=[],
        solver_name=solver_name,
        scenario=params,
        plan_df=plan_df,
        kpis=kpis,
        negative_margin_alerts=neg_alerts,
        override_warnings=override_warnings,
        manual_override=manual_override,
        solver_status=solver_status,
        constraints_satisfied=constraints_satisfied,
        stage1_status=stage1_status,
        stage2_status=stage2_status,
        repaired_post_solve=repaired_post_solve,
        costing_method="FIFO_REF_STOCK",
    )


def _invalid_result(errors: list[str], params: ScenarioParams, solver_name: str) -> OptimizationResult:
    return OptimizationResult(
        valid=False,
        status_label="KIỂM TRA LẠI",
        errors=errors,
        solver_name=solver_name,
        scenario=params,
        plan_df=pd.DataFrame(),
        solver_status="INVALID",
        constraints_satisfied=False,
        stage1_status="INVALID",
        stage2_status="SKIPPED",
        kpis={
            "budget": float(params.budget) if params.budget is not None else 0.0,
            "purchase_cost": 0.0,
            "budget_remaining": 0.0,
            "budget_compliant": False,
            "constraints_satisfied": False,
            "total_demand": 0,
            "total_buy": 0,
            "total_sold": 0,
            "total_unmet": 0,
            "fill_rate_pct": 0.0,
            "revenue": 0.0,
            "gross_profit": 0.0,
            "gross_margin_pct": 0.0,
            "negative_margin_sku_count": 0,
            "manual_override": False,
            "costing_method": "FIFO_REF_STOCK",
        },
    )


def _floor_valid_purchase(item: dict, limit: int) -> int:
    if not item["delivery_in_period"]:
        return 0
    size = item["pack_size"]
    qty = max(0, limit) // size * size
    return qty if qty >= item["minimum_order_qty"] else 0


def _verify_and_repair_budget(
    prepared: list[dict],
    buy_map: dict[str, int],
    budget: float,
) -> tuple[dict[str, int], bool]:
    """
    Verify post-solve feasibility strictly against budget and bounds.
    If numerical tolerance causes any overshoot or bound violation, repair deterministically
    and return repaired=True so the caller NEVER retains an unverified OPTIMAL certificate.
    """
    fixed = {it["sku"]: max(0, int(round(buy_map.get(it["sku"], 0)))) for it in prepared}
    repaired = False

    for it in prepared:
        ub = 0 if it["is_negative_margin"] else it["unmet_need"]
        qty = _floor_valid_purchase(it, min(fixed[it["sku"]], ub))
        if fixed[it["sku"]] != qty:
            fixed[it["sku"]] = qty
            repaired = True

    total_spent = sum(fixed[it["sku"]] * it["adj_cost"] for it in prepared)
    if total_spent > budget + 1e-6:
        repaired = True
        for it in sorted(prepared, key=lambda d: (d["roi"], d["unit_profit"], -d["adj_cost"], d["sku"])):
            while total_spent > budget + 1e-6 and fixed[it["sku"]] > 0:
                old = fixed[it["sku"]]
                fixed[it["sku"]] = _floor_valid_purchase(it, old - it["pack_size"])
                total_spent -= (old - fixed[it["sku"]]) * it["adj_cost"]
    return fixed, repaired


def solve_greedy_v1(items: list[SkuInputItem], params: ScenarioParams) -> OptimizationResult:
    """
    Round 1 Greedy allocation (exact Sheet 06 parity):
    Sort deterministically by descending ROI (p-c)/c, unit_profit, cost asc, sku asc.
    Retains Sheet 06 behavior (does NOT block negative-margin SKUs) as a true V1 benchmark.
    """
    errors = validate_inputs(items, params)
    if errors:
        return _invalid_result(errors, params, "Greedy (Vòng 1)")

    prepared = _prepare_adjusted_items(items, params)
    ordered = sorted(
        prepared,
        key=lambda x: (-x["roi"], -x["unit_profit"], x["adj_cost"], x["sku"]),
    )
    rem = float(params.budget)
    buy_map: dict[str, int] = {}
    for it in ordered:
        need = it["unmet_need"]
        affordable = int(math.floor(max(0.0, rem) / it["adj_cost"])) if it["adj_cost"] > 0 else 0
        buy = _floor_valid_purchase(it, min(need, affordable))
        rem -= buy * it["adj_cost"]
        buy_map[it["sku"]] = buy

    return _build_result_from_quantities(prepared, buy_map, params, "Greedy (Vòng 1)", manual_override=False, solver_status="HEURISTIC")


def solve_greedy_safe(items: list[SkuInputItem], params: ScenarioParams) -> OptimizationResult:
    """
    Fair Greedy Benchmark (with Negative-Margin Guard):
    Same ROI-descending greedy rule as solve_greedy_v1, but skips any SKU with unit_profit <= 0.
    Used to compare OR-Tools MIP fairly against a safe greedy heuristic on identical business rules.
    """
    errors = validate_inputs(items, params)
    if errors:
        return _invalid_result(errors, params, "Safe Greedy (Có chặn lỗ)")

    prepared = _prepare_adjusted_items(items, params)
    ordered = sorted(
        prepared,
        key=lambda x: (-x["roi"], -x["unit_profit"], x["adj_cost"], x["sku"]),
    )
    rem = float(params.budget)
    buy_map: dict[str, int] = {}
    for it in ordered:
        if it["is_negative_margin"]:
            buy_map[it["sku"]] = 0
            continue
        need = it["unmet_need"]
        affordable = int(math.floor(max(0.0, rem) / it["adj_cost"])) if it["adj_cost"] > 0 else 0
        buy = _floor_valid_purchase(it, min(need, affordable))
        rem -= buy * it["adj_cost"]
        buy_map[it["sku"]] = buy

    return _build_result_from_quantities(prepared, buy_map, params, "Safe Greedy (Có chặn lỗ)", manual_override=False, solver_status="HEURISTIC")


def _purchase_variables(solver, prepared: list[dict], prefix: str) -> dict:
    quantities = {}
    for it in prepared:
        sku = it["sku"]
        bound = 0 if it["is_negative_margin"] else _floor_valid_purchase(it, it["unmet_need"])
        qty = solver.IntVar(0, bound, f"{prefix}_{sku}")
        quantities[sku] = qty
        if bound and it["pack_size"] > 1:
            packs = solver.IntVar(0, bound // it["pack_size"], f"{prefix}_pack_{sku}")
            solver.Add(qty == it["pack_size"] * packs)
        if bound and it["minimum_order_qty"] > it["pack_size"]:
            ordered = solver.BoolVar(f"{prefix}_order_{sku}")
            solver.Add(qty >= it["minimum_order_qty"] * ordered)
            solver.Add(qty <= bound * ordered)
    return quantities


def solve_ortools_mip(items: list[SkuInputItem], params: ScenarioParams, time_limit_ms: int = 5000) -> OptimizationResult:
    """
    Round 2 Google OR-Tools Integer Linear Programming (MIP):
    - Relative MIP gap = 0.0 within shared total time budget `time_limit_ms`
    - Automatically sets x_i = 0 for any SKU with adj_price <= adj_cost (Negative-Margin Guard)
    - 2-stage lexicographic optimization:
        Stage 1: maximize incremental gross profit Z* from newly purchased units
        Stage 2: maximize total purchased units s.t. profit >= Z* - 1e-4 and cost <= budget
    - Reports separate stage1_status / stage2_status and truthful overall solver_status:
      "OPTIMAL" (only if both stages proven optimal & post-solve check needs zero repair),
      "FEASIBLE", "REPAIRED_FEASIBLE" (if post-solve guard modified any qty), or "FALLBACK".
    """
    errors = validate_inputs(items, params)
    if errors:
        return _invalid_result(errors, params, "Google OR-Tools (MIP)")

    prepared = _prepare_adjusted_items(items, params)
    budget = float(params.budget)
    t_start = time.perf_counter()
    total_limit_ms = max(1, int(time_limit_ms))

    def _make_solver(limit_ms: int):
        s = pywraplp.Solver.CreateSolver("SCIP")
        if s is None:
            s = pywraplp.Solver.CreateSolver("CBC")
        if s is None:
            raise RuntimeError("Không thể khởi tạo bộ giải OR-Tools (SCIP/CBC).")
        s.SetTimeLimit(max(1, int(limit_ms)))
        return s

    solver_params = pywraplp.MPSolverParameters()
    solver_params.SetDoubleParam(pywraplp.MPSolverParameters.RELATIVE_MIP_GAP, 0.0)

    # Stage 1: Maximize incremental gross profit from newly purchased units
    s1 = _make_solver(total_limit_ms)
    x1 = _purchase_variables(s1, prepared, "x")

    s1.Add(sum(it["adj_cost"] * x1[it["sku"]] for it in prepared) <= budget)
    s1.Maximize(sum(it["unit_profit"] * x1[it["sku"]] for it in prepared))
    status1 = s1.Solve(solver_params)
    if status1 not in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
        buy_map = {it["sku"]: 0 for it in prepared}
        return _build_result_from_quantities(
            prepared,
            buy_map,
            params,
            "Google OR-Tools (MIP - Fallback)",
            solver_status="FALLBACK",
            stage1_status="FALLBACK",
            stage2_status="SKIPPED",
        )

    stage1_status = "OPTIMAL" if status1 == pywraplp.Solver.OPTIMAL else "FEASIBLE"
    z_star = float(s1.Objective().Value())
    buy_map = {it["sku"]: int(round(x1[it["sku"]].solution_value())) for it in prepared}

    # Stage 2: Lexicographic tie-breaker within REMAINING wall-clock time budget
    elapsed_ms = int((time.perf_counter() - t_start) * 1000.0)
    rem_ms = total_limit_ms - elapsed_ms
    stage2_status = "SKIPPED"
    if stage1_status == "OPTIMAL" and rem_ms >= 50:
        s2 = _make_solver(rem_ms)
        x2 = _purchase_variables(s2, prepared, "x2")

        s2.Add(sum(it["adj_cost"] * x2[it["sku"]] for it in prepared) <= budget)
        s2.Add(sum(it["unit_profit"] * x2[it["sku"]] for it in prepared) >= z_star - 1e-4)
        s2.Maximize(sum(x2[it["sku"]] for it in prepared))
        status2 = s2.Solve(solver_params)
        if status2 == pywraplp.Solver.OPTIMAL:
            buy_map = {it["sku"]: int(round(x2[it["sku"]].solution_value())) for it in prepared}
            stage2_status = "OPTIMAL"
        elif status2 == pywraplp.Solver.FEASIBLE:
            buy_map = {it["sku"]: int(round(x2[it["sku"]].solution_value())) for it in prepared}
            stage2_status = "FEASIBLE"
        else:
            stage2_status = "FALLBACK_STAGE1"

    # Strict post-solve verification: NEVER keep OPTIMAL if post-solve repair had to alter quantities
    buy_map, repaired = _verify_and_repair_budget(prepared, buy_map, budget)
    if repaired:
        mip_status = "REPAIRED_FEASIBLE"
    elif stage1_status == "OPTIMAL" and stage2_status == "OPTIMAL":
        mip_status = "OPTIMAL"
    else:
        mip_status = "FEASIBLE"

    return _build_result_from_quantities(
        prepared,
        buy_map,
        params,
        "Google OR-Tools (MIP)",
        manual_override=False,
        solver_status=mip_status,
        stage1_status=stage1_status,
        stage2_status=stage2_status,
        repaired_post_solve=repaired,
    )


def evaluate_manual_plan(
    items: list[SkuInputItem],
    params: ScenarioParams,
    manual_buy_map: dict[str, int],
    base_solver_name: str = "Chỉnh tay (Soft Override)",
) -> OptimizationResult:
    """
    Evaluate manager-edited 'Chốt nhập' quantities truthfully (Soft Override):
    - Never inflates sales/profit beyond min(demand, stock + buy)
    - Emits prominent red warnings if budget is exceeded, negative-margin SKUs are ordered, or demand exceeded
    - Stamps manual_override=True and truthful budget_compliant flag for Audit JSON
    """
    errors = validate_inputs(items, params)
    if errors:
        return _invalid_result(errors, params, base_solver_name)
    for sku, val in manual_buy_map.items():
        if val is None or not np.isfinite(val) or float(val) < 0 or abs(float(val) - round(float(val))) > 1e-9:
            errors.append(f"Số lượng 'Chốt nhập' của mã {sku} phải là số nguyên không âm.")
    if errors:
        return _invalid_result(errors, params, base_solver_name)

    prepared = _prepare_adjusted_items(items, params)
    return _build_result_from_quantities(
        prepared,
        {k: int(round(v)) for k, v in manual_buy_map.items()},
        params,
        base_solver_name,
        manual_override=True,
        solver_status="MANUAL",
    )
