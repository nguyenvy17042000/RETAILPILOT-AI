"""Bộ kiểm thử tự động cho src/optimization.py (T05 / T16 / T17 / T24)."""

import math
import pandas as pd
import pytest

import src.optimization as opt
from src.optimization import compare_ortools_vs_greedy, run_optimization


@pytest.fixture
def round1_eight_skus_base() -> pd.DataFrame:
    """Bộ 08 SKU chuẩn từ Sheet 05 & 06 Vòng 1 (Kịch bản cơ sở)."""
    return pd.DataFrame(
        [
            {
                "sku": "ptsi304120120ntp90",
                "product_name": "PHỄU THOÁT SÀN INOX 304 x 1.5MM KT 120x120 NẮP TRÒN PHI 90",
                "forecast_qty": 219.00,
                "current_stock": 0,
                "unit_cost": 53251.50,
                "unit_price": 85000.00,
            },
            {
                "sku": "PT1212CM90",
                "product_name": "Ga thoát sàn mã K-PT1212CM(90)",
                "forecast_qty": 37.67,
                "current_stock": 0,
                "unit_cost": 97326.89,
                "unit_price": 150000.00,
            },
            {
                "sku": "clcrin304X3p90",
                "product_name": "CẦU LƯỚI CHẮN RÁC INOX 304 x 3.0MM D90",
                "forecast_qty": 119.67,
                "current_stock": 0,
                "unit_cost": 57011.76,
                "unit_price": 85000.00,
            },
            {
                "sku": "clcrin304x3p60",
                "product_name": "CẦU LƯỚI CHẮN RÁC INOX 304 x 3.0MM D60",
                "forecast_qty": 48.00,
                "current_stock": 0,
                "unit_cost": 44214.06,
                "unit_price": 65000.00,
            },
            {
                "sku": "PT121260",
                "product_name": "Ga thoát sàn mã K-PT1212 (60)",
                "forecast_qty": 36.33,
                "current_stock": 0,
                "unit_cost": 132727.69,
                "unit_price": 190000.00,
            },
            {
                "sku": "PT121290",
                "product_name": "Ga thoát sàn mã K-PT1212(90)",
                "forecast_qty": 55.67,
                "current_stock": 0,
                "unit_cost": 145977.41,
                "unit_price": 200000.00,
            },
            {
                "sku": "CFV102A",
                "product_name": "Vòi xịt CFV 102A",
                "forecast_qty": 23.00,
                "current_stock": 0,
                "unit_cost": 220389.65,
                "unit_price": 277777.00,
            },
            {
                "sku": "AC989VNBW1",
                "product_name": "Bệt 1 khối S100 AC-989VN/BW1",
                "forecast_qty": 10.67,
                "current_stock": 0,
                "unit_cost": 4142761.45,
                "unit_price": 4444444.00,
            },
        ]
    )


def test_tc09_zero_budget(round1_eight_skus_base: pd.DataFrame) -> None:
    """TC09: Ngân sách bằng 0 -> số lượng đề xuất và vốn mua đều bằng 0."""
    res = run_optimization(round1_eight_skus_base, budget=0, method="ortools")
    plan_df, summary = res["plan_df"], res["summary"]

    assert (plan_df["order_qty"] == 0).all()
    assert summary["total_order_qty"] == 0
    assert summary["total_purchase_spend"] == pytest.approx(0.0)
    assert summary["remaining_budget"] == pytest.approx(0.0)
    assert len(summary["warnings"]) > 0


def test_tc10_budget_below_cheapest_unit_cost(round1_eight_skus_base: pd.DataFrame) -> None:
    """TC10: Ngân sách thấp hơn giá vốn đơn vị rẻ nhất -> không mua và có cảnh báo."""
    res = run_optimization(round1_eight_skus_base, budget=10_000, method="ortools")
    plan_df, summary = res["plan_df"], res["summary"]

    assert (plan_df["order_qty"] == 0).all()
    assert summary["total_purchase_spend"] == pytest.approx(0.0)
    assert summary["total_purchase_spend"] <= 10_000
    assert any("thấp hơn giá vốn" in w for w in summary["warnings"])


def test_tc11_stock_meets_or_exceeds_forecast(round1_eight_skus_base: pd.DataFrame) -> None:
    """TC11: Tồn kho bằng hoặc lớn hơn dự báo -> không đề xuất nhập thêm SKU đó."""
    df = round1_eight_skus_base.copy()
    # Đặt tồn kho bằng/vượt dự báo cho 3 SKU đầu
    df.loc[0, "current_stock"] = 219  # bằng dự báo
    df.loc[1, "current_stock"] = 50   # vượt dự báo (38)
    df.loc[2, "current_stock"] = 200  # vượt dự báo (120)

    res = run_optimization(df, budget=90_000_000, method="ortools")
    plan_df = res["plan_df"]

    assert plan_df.loc[0, "order_qty"] == 0
    assert plan_df.loc[1, "order_qty"] == 0
    assert plan_df.loc[2, "order_qty"] == 0
    # Vẫn ghi nhận đáp ứng được nhu cầu từ tồn kho đầu kỳ
    assert plan_df.loc[0, "met_demand"] == 219
    assert plan_df.loc[1, "met_demand"] == 38
    assert plan_df.loc[2, "met_demand"] == 120

    # Nếu toàn bộ danh mục đều đủ tồn kho -> không nhập bất kỳ đơn vị nào
    df_full = round1_eight_skus_base.copy()
    df_full["current_stock"] = 1_000
    res_full = run_optimization(df_full, budget=90_000_000, method="ortools")
    assert res_full["summary"]["total_order_qty"] == 0
    assert res_full["summary"]["solver_status"] == "NO_ACTION_NEEDED"


def test_tc12_simultaneous_parameter_changes_and_determinism(
    round1_eight_skus_base: pd.DataFrame,
) -> None:
    """TC12: Thay đổi đồng thời ngân sách, tồn kho, dự báo -> nhất quán & tái tạo 100%."""
    df_new = round1_eight_skus_base.copy()
    df_new["forecast_qty"] = df_new["forecast_qty"] * 1.15
    df_new["current_stock"] = [20, 5, 10, 0, 10, 5, 3, 2]

    res_a = run_optimization(df_new, budget=35_000_000, method="ortools")
    res_b = run_optimization(df_new, budget=35_000_000, method="ortools")

    pd.testing.assert_frame_equal(res_a["plan_df"], res_b["plan_df"])
    assert res_a["summary"]["total_purchase_spend"] <= 35_000_000 + 1e-6
    assert (res_a["plan_df"]["order_qty"] <= res_a["plan_df"]["shortage_qty"]).all()
    assert (res_a["plan_df"]["order_qty"] >= 0).all()


def test_tc_opt_01_zero_total_demand(round1_eight_skus_base: pd.DataFrame) -> None:
    """TC-OPT-01: Tổng nhu cầu dự báo bằng 0 -> không lỗi chia cho 0, fill_rate là None."""
    df = round1_eight_skus_base.copy()
    df["forecast_qty"] = 0.0

    res = run_optimization(df, budget=50_000_000, method="ortools")
    summary = res["summary"]

    assert summary["total_demand"] == 0
    assert summary["total_order_qty"] == 0
    assert summary["fill_rate"] is None
    assert summary["solver_status"] == "NO_ACTION_NEEDED"


def test_tc_opt_02_non_positive_margin_blocked() -> None:
    """TC-OPT-02: SKU có giá bán nhỏ hơn hoặc bằng giá vốn -> bắt buộc Q_i = 0."""
    df = pd.DataFrame(
        [
            {"sku": "LOSS_SKU", "forecast_qty": 10, "current_stock": 0, "unit_cost": 100_000, "unit_price": 90_000},
            {"sku": "EVEN_SKU", "forecast_qty": 10, "current_stock": 0, "unit_cost": 100_000, "unit_price": 100_000},
            {"sku": "GOOD_SKU", "forecast_qty": 5, "current_stock": 0, "unit_cost": 100_000, "unit_price": 140_000},
        ]
    )

    res = run_optimization(df, budget=10_000_000, method="ortools")
    plan_df = res["plan_df"].set_index("sku")

    assert plan_df.loc["LOSS_SKU", "order_qty"] == 0
    assert plan_df.loc["EVEN_SKU", "order_qty"] == 0
    assert plan_df.loc["GOOD_SKU", "order_qty"] == 5
    assert any("LOSS_SKU" in w and "EVEN_SKU" in w for w in res["summary"]["warnings"])


def test_tc_opt_03_ortools_strictly_beats_greedy_knapsack() -> None:
    """TC-OPT-03: Bài toán Knapsack kinh điển nơi OR-Tools đạt lãi gộp cao hơn hẳn Greedy."""
    # Ngân sách 100:
    # - SKU_A: vốn 60, lãi 60 (ROI = 1.00) -> Greedy chọn 1 cái (lãi 60, dư 40 không mua thêm được)
    # - SKU_B: vốn 50, lãi 45 (ROI = 0.90) -> OR-Tools chọn 2 cái (vốn 100, lãi 90 > 60)
    df = pd.DataFrame(
        [
            {"sku": "SKU_A", "forecast_qty": 1, "current_stock": 0, "unit_cost": 60, "unit_price": 120},
            {"sku": "SKU_B", "forecast_qty": 2, "current_stock": 0, "unit_cost": 50, "unit_price": 95},
        ]
    )

    comp = compare_ortools_vs_greedy(df, budget=100)
    opt_profit = comp["ortools"]["summary"]["total_expected_gross_profit"]
    greedy_profit = comp["greedy"]["summary"]["total_expected_gross_profit"]

    assert greedy_profit == pytest.approx(60.0)
    assert opt_profit == pytest.approx(90.0)
    assert opt_profit > greedy_profit
    assert comp["ortools"]["summary"]["total_purchase_spend"] == pytest.approx(100.0)


def test_tc_opt_04_rounding_rules_and_integer_outputs() -> None:
    """TC-OPT-04: Dự báo lẻ làm tròn lên đúng chuẩn, không bị nhảy sai số float."""
    df = pd.DataFrame(
        [
            {"sku": "S1", "forecast_qty": 36.33, "current_stock": 0, "unit_cost": 1000, "unit_price": 1500},
            {"sku": "S2", "forecast_qty": 44.40, "current_stock": 0, "unit_cost": 1000, "unit_price": 1500},
            {"sku": "S3", "forecast_qty": 10.01, "current_stock": 0, "unit_cost": 1000, "unit_price": 1500},
            # 100 * 1.1 trong Python tạo ra 110.00000000000001 -> phải giữ nguyên 110
            {"sku": "S4", "forecast_qty": 100 * 1.1, "current_stock": 0, "unit_cost": 1000, "unit_price": 1500},
        ]
    )

    res = run_optimization(df, budget=10_000_000, method="ortools")
    plan_df = res["plan_df"].set_index("sku")

    assert plan_df.loc["S1", "forecast_int"] == 37
    assert plan_df.loc["S2", "forecast_int"] == 45
    assert plan_df.loc["S3", "forecast_int"] == 11
    assert plan_df.loc["S4", "forecast_int"] == 110
    assert pd.api.types.is_integer_dtype(res["plan_df"]["order_qty"])


def test_tc_opt_05_invalid_inputs_raise_clear_errors(
    round1_eight_skus_base: pd.DataFrame,
) -> None:
    """TC-OPT-05: Dữ liệu lỗi (ngân sách âm, giá vốn 0, NaN, df rỗng, thiếu cột) báo lỗi rõ."""
    with pytest.raises(ValueError, match="Ngân sách"):
        run_optimization(round1_eight_skus_base, budget=-1)

    with pytest.raises(ValueError, match="rỗng"):
        run_optimization(pd.DataFrame(), budget=1_000_000)

    df_zero_cost = round1_eight_skus_base.copy()
    df_zero_cost.loc[0, "unit_cost"] = 0.0
    with pytest.raises(ValueError, match="Giá vốn"):
        run_optimization(df_zero_cost, budget=1_000_000)

    df_nan = round1_eight_skus_base.copy()
    df_nan.loc[0, "forecast_qty"] = float("nan")
    with pytest.raises(ValueError, match="forecast_qty"):
        run_optimization(df_nan, budget=1_000_000)

    df_float_stock = round1_eight_skus_base.copy()
    df_float_stock["current_stock"] = df_float_stock["current_stock"].astype(float)
    df_float_stock.loc[0, "current_stock"] = 2.5

    with pytest.raises(ValueError, match="số nguyên"):
        run_optimization(df_float_stock, budget=1_000_000)

    df_missing_col = round1_eight_skus_base.drop(columns=["unit_price"])
    with pytest.raises(ValueError, match="Thiếu cột"):
        run_optimization(df_missing_col, budget=1_000_000)


def test_tc_opt_06_fallback_to_greedy_when_ortools_fails(
    round1_eight_skus_base: pd.DataFrame,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """TC-OPT-06: Giả lập OR-Tools gặp lỗi -> tự chuyển Greedy + gắn cờ cảnh báo rõ."""

    def _boom(*args, **kwargs):
        raise RuntimeError("Giả lập lỗi solver SCIP")

    monkeypatch.setattr(opt, "_solve_with_ortools", _boom)

    # Khi allow_fallback=True -> chuyển sang Greedy và gắn cảnh báo
    res = run_optimization(
        round1_eight_skus_base,
        budget=45_000_000,
        method="ortools",
        allow_fallback=True,
    )
    assert res["summary"]["method_used"] == "greedy_fallback"
    assert res["summary"]["solver_status"] == "FALLBACK_GREEDY"
    assert any("không phải nghiệm tối ưu" in w for w in res["summary"]["warnings"])
    assert res["summary"]["total_purchase_spend"] <= 45_000_000 + 1e-6

    # Khi allow_fallback=False -> ném RuntimeError
    with pytest.raises(RuntimeError, match="OR-Tools thất bại"):
        run_optimization(
            round1_eight_skus_base,
            budget=45_000_000,
            method="ortools",
            allow_fallback=False,
        )


def test_tc_opt_07_round1_benchmark_base_and_changed_scenario(
    round1_eight_skus_base: pd.DataFrame,
) -> None:
    """TC-OPT-07: Đối chiếu trực tiếp 2 kịch bản 08 SKU từ Sheet 06 Vòng 1."""
    # --- Kịch bản 1: Kế hoạch cơ sở (ngân sách 90 triệu) ---
    comp_base = compare_ortools_vs_greedy(round1_eight_skus_base, budget=90_000_000)
    s_base_grd = comp_base["greedy"]["summary"]
    s_base_opt = comp_base["ortools"]["summary"]

    assert s_base_grd["total_demand"] == 552
    assert s_base_grd["total_order_qty"] == 552
    assert s_base_grd["total_purchase_spend"] == pytest.approx(88_049_183.72, abs=1.0)
    assert s_base_grd["total_expected_revenue"] == pytest.approx(111_142_755.00, abs=1.0)
    assert s_base_grd["total_expected_gross_profit"] == pytest.approx(23_093_571.28, abs=1.0)
    assert s_base_grd["fill_rate"] == pytest.approx(1.0)
    # Đủ ngân sách 100% -> OR-Tools và Greedy cho kết quả giống nhau
    assert s_base_opt["total_order_qty"] == 552
    assert s_base_opt["total_expected_gross_profit"] == pytest.approx(
        s_base_grd["total_expected_gross_profit"], abs=1e-6
    )

    # --- Kịch bản 2: Ngân sách 45 triệu, giá vốn +5%, giá bán -5%, nhu cầu +20% ---
    # Lưu ý khớp Sheet 06 Vòng 1: nhu cầu kịch bản = ceil(ceil(baseline) * 1.2)
    df_scen2 = round1_eight_skus_base.copy()
    df_scen2["forecast_qty"] = df_scen2["forecast_qty"].map(
        lambda x: math.ceil(x) * 1.20
    )
    df_scen2["unit_cost"] = df_scen2["unit_cost"] * 1.05
    df_scen2["unit_price"] = df_scen2["unit_price"] * 0.95

    comp_scen2 = compare_ortools_vs_greedy(df_scen2, budget=45_000_000)
    s2_grd = comp_scen2["greedy"]["summary"]
    s2_opt = comp_scen2["ortools"]["summary"]

    assert s2_grd["total_demand"] == 666
    assert s2_grd["total_order_qty"] == 608
    assert s2_grd["total_unmet_demand"] == 58
    assert s2_grd["total_purchase_spend"] == pytest.approx(44_960_854.53, abs=1.0)
    assert s2_grd["total_expected_revenue"] == pytest.approx(61_004_250.00, abs=1.0)
    assert s2_grd["total_expected_gross_profit"] == pytest.approx(16_043_395.47, abs=1.0)

    # OR-Tools phải tuân thủ ngân sách và đạt lãi gộp >= Greedy
    assert s2_opt["total_purchase_spend"] <= 45_000_000 + 1e-6
    assert s2_opt["total_expected_gross_profit"] >= s2_grd["total_expected_gross_profit"] - 1e-6
    # Mã AC989VNBW1 bị lỗ ở Kịch bản 2 -> cả 2 phương pháp đều không nhập
    assert comp_scen2["ortools"]["plan_df"].set_index("sku").loc["AC989VNBW1", "order_qty"] == 0