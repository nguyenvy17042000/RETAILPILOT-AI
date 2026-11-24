"""Module tối ưu nhập hàng (Inventory Optimization) cho RETAILPILOT AI.

Hỗ trợ:
- Bộ giải chính: Google OR-Tools (MILP - SCIP / CBC) tối đa hóa lãi gộp dự kiến
  với ràng buộc số lượng nguyên không âm, không vượt ngân sách và nhu cầu còn thiếu.
- Phương án tham chiếu & dự phòng: Phân bổ tham lam (Greedy Allocation) theo tỷ suất
  lãi/vốn giống bảng tính Vòng 1.
- Hàm đối chiếu OR-Tools vs Greedy phục vụ nghiệm thu T17 và tích hợp simulation.py.
"""

from __future__ import annotations

import math
from typing import Any

import pandas as pd

try:
    from ortools.linear_solver import pywraplp
except ImportError:  # Cho phép hệ thống vẫn chạy fallback Greedy nếu thiếu ortools
    pywraplp = None

REQUIRED_COLUMNS = ("sku", "forecast_qty", "current_stock", "unit_cost", "unit_price")
VALID_METHODS = ("ortools", "greedy")
BUDGET_EPS = 1e-6


def _ceil_demand(value: float) -> int:
    """Làm tròn lên số nguyên không âm, tránh sai số dấu phẩy động kiểu 100 * 1.1."""
    if value <= 0.0:
        return 0
    nearest_int = round(value)
    if abs(value - nearest_int) <= 1e-9:
        return int(nearest_int)
    return int(math.ceil(value))


def _validate_and_prepare_inputs(
    items_df: pd.DataFrame,
    budget: float,
    method: str,
) -> tuple[pd.DataFrame, float]:
    """Kiểm tra tính hợp lệ của dữ liệu đầu vào và chuẩn hóa bảng tính."""
    if method not in VALID_METHODS:
        raise ValueError(
            f"Phương pháp tối ưu không hợp lệ: '{method}'. "
            f"Chỉ chấp nhận một trong {VALID_METHODS}."
        )

    if budget is None or isinstance(budget, bool):
        raise ValueError("Ngân sách (budget) phải là số thực không âm.")
    try:
        budget_val = float(budget)
    except (TypeError, ValueError) as exc:
        raise ValueError("Ngân sách (budget) không thể chuyển sang số thực.") from exc

    if not math.isfinite(budget_val) or budget_val < 0.0:
        raise ValueError("Ngân sách (budget) phải hữu hạn và lớn hơn hoặc bằng 0.")

    if not isinstance(items_df, pd.DataFrame) or items_df.empty:
        raise ValueError("Bảng dữ liệu đầu vào (items_df) không được rỗng.")

    missing_cols = [col for col in REQUIRED_COLUMNS if col not in items_df.columns]
    if missing_cols:
        raise ValueError(f"Thiếu cột bắt buộc trong items_df: {missing_cols}")

    df = items_df.copy().reset_index(drop=True)

    # Chuẩn hóa và kiểm tra SKU (giữ nguyên phân biệt hoa/thường theo dữ liệu nguồn)
    if df["sku"].isna().any():
        raise ValueError("Phát hiện dòng bị thiếu mã sản phẩm (sku).")
    df["sku"] = df["sku"].astype(str).str.strip()
    if (df["sku"] == "").any():
        raise ValueError("Phát hiện mã sản phẩm (sku) là chuỗi rỗng.")
    if df["sku"].duplicated().any():
        dup_skus = df.loc[df["sku"].duplicated(), "sku"].unique().tolist()
        raise ValueError(f"Phát hiện mã sản phẩm (sku) bị trùng lặp: {dup_skus}")

    if "product_name" not in df.columns:
        df["product_name"] = df["sku"]
    else:
        empty_name = df["product_name"].isna() | (
            df["product_name"].astype(str).str.strip() == ""
        )
        df["product_name"] = df["product_name"].astype(str).str.strip()
        df.loc[empty_name, "product_name"] = df.loc[empty_name, "sku"]

    # Kiểm tra các cột số học
    for col in ("forecast_qty", "current_stock", "unit_cost", "unit_price"):
        numeric_series = pd.to_numeric(df[col], errors="coerce")
        if numeric_series.isna().any():
            raise ValueError(f"Cột '{col}' chứa giá trị rỗng hoặc không phải số.")
        if not numeric_series.map(math.isfinite).all():
            raise ValueError(f"Cột '{col}' chứa giá trị vô cực (inf/-inf).")
        df[col] = numeric_series.astype(float)

    if (df["forecast_qty"] < 0.0).any():
        raise ValueError("Nhu cầu dự báo (forecast_qty) không được âm.")
    if (df["current_stock"] < 0.0).any():
        raise ValueError("Tồn kho đầu kỳ (current_stock) không được âm.")
    if not df["current_stock"].map(lambda x: abs(x - round(x)) <= 1e-9).all():
        raise ValueError("Tồn kho đầu kỳ (current_stock) phải là số nguyên không âm.")
    if (df["unit_cost"] <= 0.0).any():
        bad_skus = df.loc[df["unit_cost"] <= 0.0, "sku"].tolist()
        raise ValueError(
            f"Giá vốn đơn vị (unit_cost) phải lớn hơn 0. SKU không hợp lệ: {bad_skus}"
        )
    if (df["unit_price"] < 0.0).any():
        raise ValueError("Giá bán đơn vị (unit_price) không được âm.")

    df["current_stock"] = df["current_stock"].round().astype(int)
    df["forecast_int"] = df["forecast_qty"].map(_ceil_demand).astype(int)
    df["shortage_qty"] = (df["forecast_int"] - df["current_stock"]).clip(lower=0).astype(int)
    df["unit_margin"] = df["unit_price"] - df["unit_cost"]
    df["roi_on_cost"] = df["unit_margin"] / df["unit_cost"]

    return df, budget_val


def _solve_with_greedy(df: pd.DataFrame, budget: float) -> dict[int, int]:
    """Phân bổ tham lam theo tỷ suất lãi/vốn giảm dần (tham chiếu bảng tính Vòng 1)."""
    quantities = {idx: 0 for idx in df.index}
    eligible = df[(df["shortage_qty"] > 0) & (df["unit_margin"] > 0.0)].copy()
    if eligible.empty or budget <= 0.0:
        return quantities

    eligible = eligible.sort_values(
        by=["roi_on_cost", "unit_margin", "sku"],
        ascending=[False, False, True],
    )

    spent = 0.0
    for idx, row in eligible.iterrows():
        remaining = budget - spent
        cost = float(row["unit_cost"])
        if remaining + 1e-9 < cost:
            continue

        max_affordable = int(math.floor((remaining + 1e-9) / cost))
        qty = min(int(row["shortage_qty"]), max_affordable)

        # Bảo vệ cứng tránh vượt ngân sách do làm tròn dấu phẩy động
        while qty > 0 and (spent + qty * cost) > budget + 1e-9:
            qty -= 1

        if qty > 0:
            quantities[idx] = qty
            spent += qty * cost

    return quantities


def _solve_with_ortools(
    df: pd.DataFrame,
    budget: float,
    time_limit_ms: int = 10_000,
) -> tuple[dict[int, int], str]:
    """Giải bài toán Bounded Knapsack nguyên bằng Google OR-Tools (SCIP/CBC)."""
    if pywraplp is None:
        raise RuntimeError("Thư viện ortools chưa được cài đặt trong môi trường Python.")

    solver = pywraplp.Solver.CreateSolver("SCIP")
    if solver is None:
        solver = pywraplp.Solver.CreateSolver("CBC")
    if solver is None:
        raise RuntimeError("Không thể khởi tạo bộ giải MILP (SCIP/CBC) từ OR-Tools.")

    solver.SetTimeLimit(time_limit_ms)

    eligible = df[(df["shortage_qty"] > 0) & (df["unit_margin"] > 0.0)]
    quantities = {idx: 0 for idx in df.index}

    if eligible.empty:
        return quantities, "NO_ACTION_NEEDED"

    # Tạo biến nguyên không âm Q_i in [0, shortage_qty]
    variables: dict[int, Any] = {}
    for idx, row in eligible.iterrows():
        upper_bound = int(row["shortage_qty"])
        variables[idx] = solver.IntVar(0, upper_bound, f"Q_{idx}")

    # Ràng buộc ngân sách: sum(unit_cost_i * Q_i) <= budget
    budget_expr = solver.Sum(
        float(df.loc[idx, "unit_cost"]) * var for idx, var in variables.items()
    )
    solver.Add(budget_expr <= budget)

    # Hàm mục tiêu: tối đa hóa tổng lãi gộp từ lượng mua bổ sung
    objective_expr = solver.Sum(
        float(df.loc[idx, "unit_margin"]) * var for idx, var in variables.items()
    )
    solver.Maximize(objective_expr)

    status = solver.Solve()
    if status == pywraplp.Solver.OPTIMAL:
        solver_status = "OPTIMAL"
    elif status == pywraplp.Solver.FEASIBLE:
        solver_status = "FEASIBLE"
    else:
        raise RuntimeError(f"OR-Tools không tìm được nghiệm hợp lệ (mã trạng thái: {status}).")

    for idx, var in variables.items():
        val = int(round(var.solution_value()))
        val = max(0, min(val, int(df.loc[idx, "shortage_qty"])))
        quantities[idx] = val

    # Hậu kiểm ràng buộc ngân sách (tránh sai số dung sai solver ~1e-6 làm vượt budget)
    total_spend = sum(float(df.loc[idx, "unit_cost"]) * q for idx, q in quantities.items())
    if total_spend > budget + BUDGET_EPS:
        # Giảm từng đơn vị từ SKU có tỷ suất lãi/vốn thấp nhất cho đến khi hợp lệ
        ordered_indices = sorted(
            [i for i, q in quantities.items() if q > 0],
            key=lambda i: (float(df.loc[i, "roi_on_cost"]), float(df.loc[i, "unit_margin"])),
        )
        for idx in ordered_indices:
            cost = float(df.loc[idx, "unit_cost"])
            while quantities[idx] > 0 and total_spend > budget + BUDGET_EPS:
                quantities[idx] -= 1
                total_spend -= cost

    return quantities, solver_status


def _build_item_note(row: pd.Series, budget: float) -> str:
    """Tạo ghi chú giải thích ngắn gọn cho từng dòng SKU."""
    if int(row["forecast_int"]) == 0:
        return "Nhu cầu dự báo bằng 0"
    if int(row["shortage_qty"]) == 0:
        return "Đủ tồn kho - không cần nhập"
    if float(row["unit_margin"]) <= 0.0:
        return "Biên lợi nhuận không dương - không nhập"
    if budget <= 0.0:
        return "Ngân sách bằng 0 - không nhập"
    if int(row["order_qty"]) == 0:
        return "Ngân sách không đủ hoặc ưu tiên SKU có lợi nhuận cao hơn"
    if int(row["order_qty"]) < int(row["shortage_qty"]):
        return "Nhập một phần do giới hạn ngân sách"
    return "Đáp ứng đủ nhu cầu còn thiếu"


def run_optimization(
    items_df: pd.DataFrame,
    budget: float,
    method: str = "ortools",
    allow_fallback: bool = True,
) -> dict[str, Any]:
    """Chạy tối ưu nhập hàng và trả về bảng kế hoạch cùng chỉ tiêu tổng hợp.

    Args:
        items_df: DataFrame chứa các cột bắt buộc:
            `sku`, `forecast_qty`, `current_stock`, `unit_cost`, `unit_price`
            (và cột tùy chọn `product_name`).
        budget: Ngân sách mua bổ sung tối đa (VND, >= 0).
        method: `"ortools"` (mặc định) hoặc `"greedy"` (tham chiếu Vòng 1).
        allow_fallback: Nếu True và OR-Tools lỗi, tự chuyển sang Greedy kèm cảnh báo.

    Returns:
        Dictionary gồm 2 khóa chính:
        - `"plan_df"`: DataFrame kế hoạch nhập hàng chi tiết theo từng SKU.
        - `"summary"`: Dict chỉ tiêu tổng hợp, trạng thái bộ giải và danh sách cảnh báo.
    """
    df, budget_val = _validate_and_prepare_inputs(items_df, budget, method)
    warnings: list[str] = []

    eligible = df[(df["shortage_qty"] > 0) & (df["unit_margin"] > 0.0)]
    non_positive_margin_skus = df.loc[
        (df["shortage_qty"] > 0) & (df["unit_margin"] <= 0.0), "sku"
    ].tolist()
    if non_positive_margin_skus:
        warnings.append(
            "Không đề xuất nhập cho các SKU có giá bán nhỏ hơn hoặc bằng giá vốn: "
            + ", ".join(non_positive_margin_skus)
        )

    method_used = method
    solver_status = "OPTIMAL"

    if eligible.empty:
        quantities = {idx: 0 for idx in df.index}
        solver_status = "NO_ACTION_NEEDED"
        if int(df["shortage_qty"].sum()) == 0:
            warnings.append("Tồn kho hiện tại đã đáp ứng đủ toàn bộ nhu cầu dự báo.")
    elif budget_val == 0.0:
        quantities = {idx: 0 for idx in df.index}
        solver_status = "OPTIMAL"
        warnings.append("Ngân sách bằng 0: không thể mua bổ sung thêm hàng.")
    elif budget_val + 1e-9 < float(eligible["unit_cost"].min()):
        quantities = {idx: 0 for idx in df.index}
        solver_status = "OPTIMAL"
        min_cost = float(eligible["unit_cost"].min())
        warnings.append(
            f"Ngân sách ({budget_val:,.0f} VND) thấp hơn giá vốn của đơn vị rẻ nhất "
            f"({min_cost:,.0f} VND): không thể mua thêm."
        )
    elif method == "greedy":
        quantities = _solve_with_greedy(df, budget_val)
        solver_status = "GREEDY_REFERENCE"
        warnings.append(
            "Đang sử dụng phương án tham chiếu tham lam (Greedy); "
            "kết quả không bảo đảm là nghiệm tối ưu toàn cục."
        )
    else:
        try:
            quantities, solver_status = _solve_with_ortools(df, budget_val)
            method_used = "ortools"
        except Exception as exc:
            if not allow_fallback:
                raise RuntimeError(f"Bộ giải OR-Tools thất bại: {exc}") from exc
            quantities = _solve_with_greedy(df, budget_val)
            method_used = "greedy_fallback"
            solver_status = "FALLBACK_GREEDY"
            warnings.append(
                f"Cảnh báo dự phòng: OR-Tools gặp sự cố ({exc}). Hệ thống đã tự động "
                "chuyển sang phương án tham lam (Greedy) — đây không phải nghiệm tối ưu."
            )

    # Tổng hợp kết quả theo từng SKU
    df["order_qty"] = [int(quantities[idx]) for idx in df.index]
    df["purchase_spend"] = df["unit_cost"] * df["order_qty"]
    df["met_demand"] = (df["current_stock"] + df["order_qty"]).clip(upper=df["forecast_int"])
    df["unmet_demand"] = (df["forecast_int"] - df["met_demand"]).clip(lower=0)
    df["expected_revenue"] = df["unit_price"] * df["met_demand"]
    df["expected_gross_profit"] = df["unit_margin"] * df["met_demand"]
    df["item_note"] = df.apply(lambda row: _build_item_note(row, budget_val), axis=1)

    total_demand = int(df["forecast_int"].sum())
    total_shortage = int(df["shortage_qty"].sum())
    total_order_qty = int(df["order_qty"].sum())
    total_met_demand = int(df["met_demand"].sum())
    total_unmet_demand = int(df["unmet_demand"].sum())
    total_purchase_spend = float(df["purchase_spend"].sum())
    remaining_budget = max(0.0, budget_val - total_purchase_spend)
    total_expected_revenue = float(df["expected_revenue"].sum())
    total_expected_gross_profit = float(df["expected_gross_profit"].sum())
    fill_rate = (total_met_demand / total_demand) if total_demand > 0 else None

    # Khẳng định các bất biến nghiệp vụ (invariants)
    assert (df["order_qty"] >= 0).all(), "Số lượng nhập không được âm."
    assert (df["order_qty"] <= df["shortage_qty"]).all(), "Nhập vượt nhu cầu còn thiếu."
    assert (
        total_purchase_spend <= budget_val + BUDGET_EPS
    ), f"Vốn mua ({total_purchase_spend}) vượt ngân sách ({budget_val})."

    ordered_columns = [
        "sku",
        "product_name",
        "forecast_qty",
        "forecast_int",
        "current_stock",
        "shortage_qty",
        "unit_cost",
        "unit_price",
        "unit_margin",
        "roi_on_cost",
        "order_qty",
        "purchase_spend",
        "met_demand",
        "unmet_demand",
        "expected_revenue",
        "expected_gross_profit",
        "item_note",
    ]

    summary = {
        "total_demand": total_demand,
        "total_shortage": total_shortage,
        "total_order_qty": total_order_qty,
        "total_met_demand": total_met_demand,
        "total_unmet_demand": total_unmet_demand,
        "budget": budget_val,
        "total_purchase_spend": total_purchase_spend,
        "remaining_budget": remaining_budget,
        "total_expected_revenue": total_expected_revenue,
        "total_expected_gross_profit": total_expected_gross_profit,
        "fill_rate": fill_rate,
        "method_requested": method,
        "method_used": method_used,
        "solver_status": solver_status,
        "warnings": warnings,
    }

    return {
        "plan_df": df[ordered_columns].copy(),
        "summary": summary,
    }


def compare_ortools_vs_greedy(
    items_df: pd.DataFrame,
    budget: float,
) -> dict[str, Any]:
    """Đối chiếu trực tiếp kết quả OR-Tools và Greedy trên cùng bộ tham số (phục vụ T17)."""
    ortools_res = run_optimization(items_df, budget=budget, method="ortools", allow_fallback=False)
    greedy_res = run_optimization(items_df, budget=budget, method="greedy")

    s_opt = ortools_res["summary"]
    s_grd = greedy_res["summary"]

    comparison_df = pd.DataFrame(
        [
            {
                "metric": "Tổng lượng nhập (đơn vị)",
                "ortools": s_opt["total_order_qty"],
                "greedy": s_grd["total_order_qty"],
                "diff_opt_minus_greedy": s_opt["total_order_qty"] - s_grd["total_order_qty"],
            },
            {
                "metric": "Vốn mua bổ sung (VND)",
                "ortools": s_opt["total_purchase_spend"],
                "greedy": s_grd["total_purchase_spend"],
                "diff_opt_minus_greedy": s_opt["total_purchase_spend"]
                - s_grd["total_purchase_spend"],
            },
            {
                "metric": "Ngân sách còn lại (VND)",
                "ortools": s_opt["remaining_budget"],
                "greedy": s_grd["remaining_budget"],
                "diff_opt_minus_greedy": s_opt["remaining_budget"] - s_grd["remaining_budget"],
            },
            {
                "metric": "Giá trị bán mô phỏng (VND)",
                "ortools": s_opt["total_expected_revenue"],
                "greedy": s_grd["total_expected_revenue"],
                "diff_opt_minus_greedy": s_opt["total_expected_revenue"]
                - s_grd["total_expected_revenue"],
            },
            {
                "metric": "Lãi gộp mô phỏng (VND)",
                "ortools": s_opt["total_expected_gross_profit"],
                "greedy": s_grd["total_expected_gross_profit"],
                "diff_opt_minus_greedy": s_opt["total_expected_gross_profit"]
                - s_grd["total_expected_gross_profit"],
            },
            {
                "metric": "Tỷ lệ đáp ứng nhu cầu",
                "ortools": s_opt["fill_rate"],
                "greedy": s_grd["fill_rate"],
                "diff_opt_minus_greedy": (
                    s_opt["fill_rate"] - s_grd["fill_rate"]
                    if (s_opt["fill_rate"] is not None and s_grd["fill_rate"] is not None)
                    else None
                ),
            },
        ]
    )

    sku_diff_df = ortools_res["plan_df"][
        ["sku", "product_name", "shortage_qty", "order_qty", "purchase_spend", "expected_gross_profit"]
    ].merge(
        greedy_res["plan_df"][["sku", "order_qty", "purchase_spend", "expected_gross_profit"]],
        on="sku",
        suffixes=("_ortools", "_greedy"),
    )
    sku_diff_df["qty_diff"] = sku_diff_df["order_qty_ortools"] - sku_diff_df["order_qty_greedy"]
    sku_diff_df["profit_diff"] = (
        sku_diff_df["expected_gross_profit_ortools"] - sku_diff_df["expected_gross_profit_greedy"]
    )

    return {
        "ortools": ortools_res,
        "greedy": greedy_res,
        "comparison_df": comparison_df,
        "sku_diff_df": sku_diff_df,
    }