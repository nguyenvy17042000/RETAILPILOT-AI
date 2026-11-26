"""Unit tests for src/simulator.py: A vs B comparison, Excel/CSV exports, and JSON Audit snapshots."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.analytics import build_sku_summary, get_scope_skus
from src.cleaner import ingest_files
from src.config import DEFAULT_CLEAN_XLSX
from src.optimizer import ScenarioParams
from src.simulator import (
    build_audit_payload,
    build_sku_items,
    compare_scenarios,
    export_order_csv_bytes,
    export_order_excel_bytes,
    save_audit_snapshot,
)


def test_scenario_comparison_and_audit_roundtrip(tmp_path):
    ds = ingest_files(DEFAULT_CLEAN_XLSX)
    sku_df = build_sku_summary(ds)
    top8 = get_scope_skus(sku_df, "top8", require_valid_cost=True)
    dem_map = dict(zip(sku_df["sku"], sku_df["baseline_v1_demand"]))
    items = build_sku_items(sku_df, top8, dem_map)

    pa = ScenarioParams(name="Cơ sở 90M", budget=90_000_000)
    pb = ScenarioParams(name="Sốc giá 45M", budget=45_000_000, cost_delta=0.05, price_delta=-0.05, demand_delta=0.20)

    comp = compare_scenarios(items, pa, items, pb, solver_mode="mip")
    assert comp["result_a"].valid and comp["result_b"].valid
    assert len(comp["kpi_comparison_df"]) == 10
    assert len(comp["sku_comparison_df"]) == 8

    # Export Excel & CSV order files
    xlsx_bytes = export_order_excel_bytes(comp["result_b"])
    csv_bytes = export_order_csv_bytes(comp["result_b"])
    assert len(xlsx_bytes) > 2000
    assert len(csv_bytes) > 100

    # Audit JSON round-trip
    payload = build_audit_payload(
        data_sha256=ds.data_sha256,
        config_meta={"scope": "top8", "solver": "mip"},
        results={"scenario_a": comp["result_a"], "scenario_b": comp["result_b"]},
    )
    saved = save_audit_snapshot(payload, slug="test_ab", audit_dir=tmp_path)
    assert saved.exists()
    reloaded = json.loads(saved.read_text(encoding="utf-8"))
    assert reloaded["schema_version"] == "1.0"
    assert reloaded["data_sha256"] == ds.data_sha256
    assert reloaded["budget_compliant"] is True
    assert reloaded["manual_override"] is False
    assert set(reloaded["scenarios"].keys()) == {"scenario_a", "scenario_b"}
    assert len(reloaded["per_sku_plan"]["scenario_b"]) == 8


def test_planner_and_whatif_share_quotes_packs_and_mid_month_supply():
    from src.planning_inputs import InputReconciliation
    from src.simulator import resolve_purchase_context, run_single_scenario

    sku_summary = pd.DataFrame([{
        "sku": "A", "product_name": "A", "unit": "Cái", "has_valid_cost": True,
        "ref_price": 200, "ref_cost": 75, "baseline_v1_demand": 41, "partial_month_actual": 5,
    }])
    review = InputReconciliation(
        {"A"}, {"A": 4}, 0, "Chi nhánh 1", "2026-11-11", [],
        matched_terms={"A": {"unit": "Chiếc", "price": 100, "pack": 6, "minimum": 12, "quote_date": "2026-11-11"}},
        matched_stock={"A": {"incoming": 8, "arrival": "2026-11-20"}},
    )
    context = resolve_purchase_context(
        sku_summary, ["A"], review=review, stock_map={"A": 4}, known_stock={"A"},
        stock_date=review.stock_date, uses_review_stock=True,
        target_period="2026-11", sales_through="2026-11-10", has_partial=True,
    )
    items = context.build_items({"A": 41}, "mid_month")
    identical = compare_scenarios(items, ScenarioParams("A", 2400), items, ScenarioParams("B", 2400))
    expected = run_single_scenario(items, ScenarioParams("Kế hoạch", 2400))
    assert all(identical[k].kpis == expected.kpis for k in ("result_a", "result_b"))
    assert identical["kpi_comparison_df"]["Chênh lệch (B - A)"].eq(0).all()
    line = expected.plan_df.iloc[0]
    assert (line["demand"], line["incoming_stock"], line["adj_cost"], line["buy_qty"]) == (36, 8, 100, 24)
    assert context.build_items({"A": 41}, "full_month")[0].incoming_stock == 0
    changed = compare_scenarios(items, ScenarioParams("A", 2400), items, ScenarioParams("B", 1200))
    delta = changed["kpi_comparison_df"].set_index("Chỉ tiêu")["Chênh lệch (B - A)"]
    assert delta["Vốn mua bổ sung (VND)"] == -1200


def test_lead_time_blocks_out_of_period_delivery_and_unaligned_stock_date():
    from src.optimizer import evaluate_manual_plan, solve_greedy_safe, solve_ortools_mip
    from src.planning_inputs import InputReconciliation
    from src.simulator import compute_approval_stamp, resolve_purchase_context

    summary = pd.DataFrame([{
        "sku": "A", "product_name": "A", "unit": "Cái", "has_valid_cost": True,
        "ref_price": 200, "ref_cost": 75, "baseline_v1_demand": 41, "partial_month_actual": 5,
    }])
    terms = {"unit": "Cái", "price": 100, "pack": 1, "minimum": 1, "quote_date": "2026-11-11", "lead_days": 30}
    review = InputReconciliation({"A"}, {"A": 4}, 0, "Kho A", "2026-11-11", [], matched_terms={"A": terms})

    def resolve(date):
        return resolve_purchase_context(
            summary, ["A"], review=review, stock_map={"A": 4}, known_stock={"A"}, stock_date=date,
            uses_review_stock=True, target_period="2026-11", sales_through="2026-11-10", has_partial=True,
        )

    items = resolve("2026-11-11").build_items({"A": 41}, "mid_month")
    params = ScenarioParams("Thử giao trễ", 50_000)
    for solve in (solve_ortools_mip, solve_greedy_safe):
        result = solve(items, params)
        assert (result.kpis["total_buy"], result.kpis["total_sold"]) == (0, 4)
    changed = evaluate_manual_plan(items, params, {"A": 1})
    assert not changed.constraints_satisfied
    assert "GIAO" in compute_approval_stamp(changed, True, True, True)
    assert not resolve("2026-11-29").snapshot_matches("mid_month")
    terms["lead_days"] = 19
    on_time = resolve("2026-11-11").build_items({"A": 41}, "mid_month")
    assert solve_ortools_mip(on_time, params).kpis["total_buy"] == 32
