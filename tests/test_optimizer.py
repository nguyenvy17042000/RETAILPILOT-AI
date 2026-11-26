"""Unit tests for src/optimizer.py: Sheet 06 parity, 100% budget compliance, OR-Tools >= Greedy, boundary cases & Soft Override."""
from __future__ import annotations

from itertools import product
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.analytics import build_sku_summary, get_scope_skus
from src.cleaner import ingest_files
from src.config import DEFAULT_CLEAN_XLSX
from src.optimizer import (
    OptimizationResult,
    ScenarioParams,
    SkuInputItem,
    _prepare_adjusted_items,
    _verify_and_repair_budget,
    evaluate_manual_plan,
    solve_greedy_safe,
    solve_greedy_v1,
    solve_ortools_mip,
)
from src.simulator import build_sku_items, compute_approval_stamp


def _load_top8_v1_items():
    ds = ingest_files(DEFAULT_CLEAN_XLSX)
    sku_df = build_sku_summary(ds)
    top8 = get_scope_skus(sku_df, "top8", require_valid_cost=True)
    dem_map = dict(zip(sku_df["sku"], sku_df["baseline_v1_demand"]))
    return build_sku_items(sku_df, top8, dem_map)


def test_exact_sheet06_scenario1_and_scenario2_reconciliation():
    items = _load_top8_v1_items()

    # Scenario 1: Budget 90M, Base
    p1 = ScenarioParams(name="Base V1", budget=90_000_000)
    g1 = solve_greedy_v1(items, p1)
    m1 = solve_ortools_mip(items, p1)
    assert g1.valid and m1.valid
    assert g1.kpis["total_demand"] == 552
    assert g1.kpis["total_buy"] == 552
    assert g1.kpis["purchase_cost"] == pytest.approx(88_049_183.72, abs=1.0)
    assert g1.kpis["revenue"] == pytest.approx(111_142_755.0, abs=1.0)
    assert g1.kpis["gross_profit"] == pytest.approx(23_093_571.28, abs=1.0)
    assert g1.kpis["fill_rate_pct"] == pytest.approx(100.0, abs=0.01)
    assert m1.kpis["gross_profit"] == pytest.approx(g1.kpis["gross_profit"], abs=1.0)

    # Scenario 2: Budget 45M, cost +5%, price -5%, demand +20%
    p2 = ScenarioParams(name="Shock V1", budget=45_000_000, cost_delta=0.05, price_delta=-0.05, demand_delta=0.20)
    g2 = solve_greedy_v1(items, p2)
    m2 = solve_ortools_mip(items, p2)
    assert g2.valid and m2.valid
    assert g2.kpis["total_demand"] == 666
    assert g2.kpis["total_sold"] == 608
    assert g2.kpis["total_unmet"] == 58
    assert g2.kpis["purchase_cost"] == pytest.approx(44_960_854.53, abs=1.0)
    assert g2.kpis["revenue"] == pytest.approx(61_004_250.0, abs=1.0)
    assert g2.kpis["gross_profit"] == pytest.approx(16_043_395.47, abs=1.0)
    assert g2.kpis["fill_rate_pct"] == pytest.approx(91.29, abs=0.05)
    assert m2.kpis["gross_profit"] >= g2.kpis["gross_profit"] - 1e-6


def test_ortools_100pct_budget_compliant_and_dominates_greedy():
    items = _load_top8_v1_items()
    for budget in (0, 10_000, 15_000_000, 35_000_000, 40_000_000, 50_000_000, 75_000_000, 90_000_000):
        p = ScenarioParams(name=f"B_{budget}", budget=budget)
        rg = solve_greedy_v1(items, p)
        rm = solve_ortools_mip(items, p)
        assert rm.valid is True
        assert rm.kpis["budget_compliant"] is True
        assert rm.kpis["purchase_cost"] <= budget + 1e-6
        assert rm.kpis["gross_profit"] >= rg.kpis["gross_profit"] - 1e-6

    # Concrete demo win at 75M: MIP beats Greedy by ~129,521 VND & slashes idle cash
    p75 = ScenarioParams(name="75M", budget=75_000_000)
    rg75 = solve_greedy_v1(items, p75)
    rm75 = solve_ortools_mip(items, p75)
    assert rm75.kpis["gross_profit"] - rg75.kpis["gross_profit"] == pytest.approx(129_520.5, abs=5.0)
    assert rm75.kpis["budget_remaining"] < 50_000


def test_negative_margin_guard_blocks_loss_making_sku_at_90m_shock():
    items = _load_top8_v1_items()
    p90 = ScenarioParams(name="Shock 90M", budget=90_000_000, cost_delta=0.05, price_delta=-0.05, demand_delta=0.20)
    rg = solve_greedy_v1(items, p90)
    rm = solve_ortools_mip(items, p90)

    assert len(rm.negative_margin_alerts) == 1
    assert rm.negative_margin_alerts[0]["sku"] == "AC989VNBW1"
    mip_ac = int(rm.plan_df.loc[rm.plan_df["sku"] == "AC989VNBW1", "buy_qty"].iloc[0])
    grd_ac = int(rg.plan_df.loc[rg.plan_df["sku"] == "AC989VNBW1", "buy_qty"].iloc[0])
    assert mip_ac == 0
    assert grd_ac > 0
    assert rm.kpis["gross_profit"] - rg.kpis["gross_profit"] > 1_000_000


def test_opening_stock_on_negative_margin_sku_matches_sheet06_parity():
    item = SkuInputItem(sku="LOSS1", product_name="Hàng lỗ", base_demand=10, opening_stock=4, ref_price=100_000, ref_cost=120_000)
    res = solve_ortools_mip([item], ScenarioParams(name="NegWithStock", budget=5_000_000))
    assert res.valid is True
    row = res.plan_df.iloc[0]
    assert int(row["buy_qty"]) == 0
    assert int(row["sold_qty"]) == 4
    assert float(row["purchase_cost"]) == 0.0
    assert float(row["gross_profit"]) == pytest.approx(-80_000.0)


def test_boundary_and_invalid_inputs_return_kiem_tra_lai():
    base_item = SkuInputItem(sku="A", product_name="A", base_demand=10, opening_stock=0, ref_price=100_000, ref_cost=60_000)

    # Budget = 0 -> valid, 0 buy
    r0 = solve_ortools_mip([base_item], ScenarioParams(name="Zero", budget=0))
    assert r0.valid and r0.kpis["total_buy"] == 0 and r0.kpis["purchase_cost"] == 0

    # Budget < unit cost -> valid, 0 buy
    r_tiny = solve_ortools_mip([base_item], ScenarioParams(name="Tiny", budget=50_000))
    assert r_tiny.valid and r_tiny.kpis["total_buy"] == 0 and r_tiny.kpis["purchase_cost"] == 0

    # Fractional opening stock -> KIỂM TRA LẠI
    bad_stock = SkuInputItem(sku="A", product_name="A", base_demand=10, opening_stock=1.5, ref_price=100_000, ref_cost=60_000)
    r_frac = solve_ortools_mip([bad_stock], ScenarioParams(name="Frac", budget=1_000_000))
    assert not r_frac.valid and r_frac.status_label == "KIỂM TRA LẠI"

    # Demand drop > 100% -> KIỂM TRA LẠI
    r_dem = solve_ortools_mip([base_item], ScenarioParams(name="BadDem", budget=1_000_000, demand_delta=-1.2))
    assert not r_dem.valid and r_dem.status_label == "KIỂM TRA LẠI"

    # Cost drop >= 100% -> KIỂM TRA LẠI
    r_cost = solve_ortools_mip([base_item], ScenarioParams(name="BadCost", budget=1_000_000, cost_delta=-1.0))
    assert not r_cost.valid and r_cost.status_label == "KIỂM TRA LẠI"


def test_soft_override_warns_truthfully_without_inflating_sales():
    item = SkuInputItem(sku="A", product_name="A", base_demand=10, opening_stock=2, ref_price=100_000, ref_cost=60_000)
    params = ScenarioParams(name="Override", budget=300_000)  # Affords 5 units max
    # User manually forces 12 units (over budget AND over demand of 10!)
    res = evaluate_manual_plan([item], params, {"A": 12})
    assert res.valid is True
    assert res.constraints_satisfied is False
    assert res.status_label == "CÓ CẢNH BÁO RÀNG BUỘC"
    assert res.manual_override is True
    assert res.kpis["budget_compliant"] is False
    assert res.kpis["total_buy"] == 12
    assert res.kpis["total_sold"] == 10  # Truthfully capped at demand=10, NOT 14!
    assert any("Vượt ngân sách" in w for w in res.override_warnings)
    assert any("Vượt nhu cầu" in w for w in res.override_warnings)
    assert "VƯỢT NGÂN SÁCH" in compute_approval_stamp(res, inventory_confirmed=True, purchase_terms_confirmed=True, approved_by_user=True)


def test_fair_safe_greedy_benchmark_solver_status_and_unconfirmed_inventory_stamp():
    items = _load_top8_v1_items()

    # 1. On 90M price shock: Safe Greedy ALSO blocks AC989VNBW1 (fair benchmark vs MIP)
    p90 = ScenarioParams(name="Shock 90M", budget=90_000_000, cost_delta=0.05, price_delta=-0.05, demand_delta=0.20)
    rsg = solve_greedy_safe(items, p90)
    rm90 = solve_ortools_mip(items, p90)
    assert rm90.solver_status == "OPTIMAL"
    assert rm90.stage1_status == "OPTIMAL"
    assert rm90.stage2_status == "OPTIMAL"
    assert rm90.repaired_post_solve is False
    assert int(rsg.plan_df.loc[rsg.plan_df["sku"] == "AC989VNBW1", "buy_qty"].iloc[0]) == 0
    assert rm90.kpis["gross_profit"] >= rsg.kpis["gross_profit"] - 1e-6

    # 2. On 75M idle-cash trap: OR-Tools MIP STILL beats Safe Greedy by +129,521 VND purely from integer optimization
    p75 = ScenarioParams(name="75M", budget=75_000_000)
    rsg75 = solve_greedy_safe(items, p75)
    rm75 = solve_ortools_mip(items, p75)
    assert rm75.solver_status == "OPTIMAL"
    assert rm75.kpis["gross_profit"] - rsg75.kpis["gross_profit"] == pytest.approx(129_520.5, abs=5.0)

    # 3. 3-tier governance stamp never auto-approves without explicit human confirmations
    assert compute_approval_stamp(rm75) == "BẢN MÔ PHỎNG — CHƯA XÁC NHẬN TỒN KHO"
    assert compute_approval_stamp(rm75, inventory_confirmed=True) == "BẢN ĐỀ XUẤT — CHƯA XÁC NHẬN ĐIỀU KIỆN MUA"
    assert compute_approval_stamp(rm75, inventory_confirmed=True, purchase_terms_confirmed=True) == "BẢN ĐỀ XUẤT — CHỜ PHÊ DUYỆT"
    assert compute_approval_stamp(rm75, inventory_confirmed=True, purchase_terms_confirmed=True, approved_by_user=True) == "ĐÃ PHÊ DUYỆT"


def test_brute_force_exact_optimality_verification_small_instances():
    """Independently verify OR-Tools OPTIMAL certificate against exhaustive integer enumeration on 4-SKU instances."""
    items = [
        SkuInputItem(sku="S1", product_name="Item 1", base_demand=6, opening_stock=1, ref_price=360_000, ref_cost=260_000),
        SkuInputItem(sku="S2", product_name="Item 2", base_demand=5, opening_stock=0, ref_price=520_000, ref_cost=380_000),
        SkuInputItem(sku="S3", product_name="Item 3", base_demand=4, opening_stock=1, ref_price=1_150_000, ref_cost=850_000),
        SkuInputItem(sku="S4", product_name="Item 4", base_demand=3, opening_stock=0, ref_price=210_000, ref_cost=230_000),  # Negative margin
    ]
    for budget in (500_000, 1_100_000, 2_000_000, 3_500_000):
        params = ScenarioParams(name=f"BF_{budget}", budget=budget)
        res = solve_ortools_mip(items, params)
        assert res.valid is True
        assert res.solver_status == "OPTIMAL"

        # Exhaustive brute-force search over all feasible integer vectors (x1, x2, x3, x4)
        bounds = [range(0, max(0, it.base_demand - int(it.opening_stock)) + 1) for it in items]
        best_inc_profit = -1e18
        best_units = -1
        for combo in product(*bounds):
            cost = sum(q * it.ref_cost for q, it in zip(combo, items))
            if cost > budget + 1e-6:
                continue
            inc_profit = sum(q * (it.ref_price - it.ref_cost) for q, it in zip(combo, items))
            units = sum(combo)
            if inc_profit > best_inc_profit + 1e-6 or (abs(inc_profit - best_inc_profit) <= 1e-6 and units > best_units):
                best_inc_profit = inc_profit
                best_units = units

        # Compute incremental profit from newly purchased units in MIP result
        mip_inc_profit = float((res.plan_df["buy_qty"] * res.plan_df["unit_profit"]).sum())
        assert mip_inc_profit == pytest.approx(best_inc_profit, abs=1e-4)
        assert int(res.kpis["total_buy"]) == best_units


def test_duplicate_sku_rejected_by_validator():
    dup_items = [
        SkuInputItem(sku="SKU_DUP", product_name="SP 1", base_demand=5, opening_stock=0, ref_price=120_000, ref_cost=80_000),
        SkuInputItem(sku="SKU_DUP", product_name="SP 2", base_demand=3, opening_stock=0, ref_price=150_000, ref_cost=90_000),
    ]
    res = solve_ortools_mip(dup_items, ScenarioParams(name="Dup", budget=1_000_000))
    assert res.valid is False
    assert res.solver_status == "INVALID"
    assert any("trùng" in e.lower() for e in res.errors)


def test_all_negative_margin_and_zero_demand_skus_buy_zero():
    neg_items = [
        SkuInputItem(sku="N1", product_name="Lỗ 1", base_demand=10, opening_stock=0, ref_price=90_000, ref_cost=100_000),
        SkuInputItem(sku="N2", product_name="Lỗ 2", base_demand=5, opening_stock=0, ref_price=100_000, ref_cost=100_000),
    ]
    rm = solve_ortools_mip(neg_items, ScenarioParams(name="AllNeg", budget=5_000_000))
    rs = solve_greedy_safe(neg_items, ScenarioParams(name="AllNeg", budget=5_000_000))
    assert rm.valid and rm.kpis["total_buy"] == 0
    assert rs.valid and rs.kpis["total_buy"] == 0

    zero_dem = [
        SkuInputItem(sku="Z1", product_name="Cầu 0", base_demand=0, opening_stock=0, ref_price=200_000, ref_cost=100_000),
    ]
    rz = solve_ortools_mip(zero_dem, ScenarioParams(name="ZeroDem", budget=5_000_000))
    assert rz.valid and rz.kpis["total_buy"] == 0


def test_fifo_opening_stock_uses_historical_cost_not_shocked_new_cost():
    """Exact Reviewer example: 10 old stock @ 100k, new shocked cost @ 120k (+20%), selling price 150k, buy=0 -> GP=500k."""
    item = SkuInputItem(
        sku="OLD_STOCK",
        product_name="Hàng tồn đầu kỳ",
        base_demand=10,
        opening_stock=10,
        ref_price=150_000,
        ref_cost=100_000,
        opening_stock_cost=100_000,
    )
    params = ScenarioParams(name="CostShock20", budget=5_000_000, cost_delta=0.20)
    res = solve_ortools_mip([item], params)
    assert res.valid is True
    row = res.plan_df.iloc[0]
    assert int(row["buy_qty"]) == 0
    assert int(row["sold_from_stock"]) == 10
    assert int(row["sold_from_buy"]) == 0
    assert float(row["adj_cost"]) == pytest.approx(120_000.0)
    assert float(row["gross_profit"]) == pytest.approx(500_000.0)

    # Also test mixed sale: 4 from old stock (@ 100k) + 6 newly purchased (@ 120k), selling @ 150k -> GP = 4*50k + 6*30k = 380k
    item_mix = SkuInputItem(sku="MIX", product_name="Tồn + Mua mới", base_demand=10, opening_stock=4, ref_price=150_000, ref_cost=100_000)
    res_mix = solve_ortools_mip([item_mix], params)
    row_mix = res_mix.plan_df.iloc[0]
    assert int(row_mix["buy_qty"]) == 6
    assert int(row_mix["sold_from_stock"]) == 4
    assert int(row_mix["sold_from_buy"]) == 6
    assert float(row_mix["gross_profit"]) == pytest.approx(380_000.0)


def test_post_solve_budget_repair_triggers_repaired_flag_and_approval_governance():
    item = SkuInputItem(sku="A", product_name="A", base_demand=10, opening_stock=0, ref_price=150_000, ref_cost=100_000)
    params = ScenarioParams(name="RepairTest", budget=250_000)
    prepared = _prepare_adjusted_items([item], params)

    # Simulate slight numeric overshoot (3 units = 300k > 250k) -> must repair to 2 units and report repaired=True
    fixed, repaired = _verify_and_repair_budget(prepared, {"A": 3}, budget=250_000)
    assert repaired is True
    assert fixed["A"] == 2

    # Approval stamp MUST reject FALLBACK, INVALID, and over-ordering even when all user flags are True
    fallback_res = OptimizationResult(
        valid=True,
        status_label="HỢP LỆ",
        errors=[],
        solver_name="Google OR-Tools (MIP - Fallback)",
        scenario=params,
        plan_df=solve_ortools_mip([item], params).plan_df,
        kpis={"budget_compliant": True},
        solver_status="FALLBACK",
    )
    assert "CHƯA CÓ NGHIỆM TIN CẬY" in compute_approval_stamp(
        fallback_res, inventory_confirmed=True, purchase_terms_confirmed=True, approved_by_user=True
    )

    # Over-order within budget -> must be stamped BẢN NHÁP — NHẬP VƯỢT NHU CẦU
    over_res = evaluate_manual_plan([item], ScenarioParams(name="Over", budget=5_000_000), {"A": 12})
    assert "NHẬP VƯỢT NHU CẦU" in compute_approval_stamp(
        over_res, inventory_confirmed=True, purchase_terms_confirmed=True, approved_by_user=True
    )

def test_purchase_terms_apply_pack_minimum_and_separate_stock_cost():
    from src.simulator import compute_approval_stamp

    item = SkuInputItem(
        "A", "A", 23, 2, 200, 80,
        purchase_unit_cost=100, pack_size=6, minimum_order_qty=7,
    )
    scenario = ScenarioParams("Demo", budget=1850)
    best = solve_ortools_mip([item], scenario)
    line = best.plan_df.iloc[0]
    assert line["buy_qty"] == 18
    assert line["purchase_cost"] == 1800
    assert line["stock_cost"] == 80 and line["adj_cost"] == 100
    under_minimum = solve_ortools_mip([item], ScenarioParams("Demo", budget=1100))
    assert under_minimum.plan_df.iloc[0]["buy_qty"] == 0
    invalid = evaluate_manual_plan([item], scenario, {"A": 13})
    assert not invalid.constraints_satisfied
    assert "QUY CÁCH" in compute_approval_stamp(invalid, True, True, True)


def test_incoming_supply_reduces_new_orders_and_is_listed_separately():
    item = SkuInputItem("A", "A", 20, 3, 150, 80, purchase_unit_cost=100, incoming_stock=9)
    result = solve_ortools_mip([item], ScenarioParams("Demo", budget=1000))
    line = result.plan_df.iloc[0]
    assert line["opening_stock"] == 3 and line["incoming_stock"] == 9
    assert line["buy_qty"] == 8 and line["purchase_cost"] == 800
