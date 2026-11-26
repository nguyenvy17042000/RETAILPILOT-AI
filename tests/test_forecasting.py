"""Unit tests for src/forecasting.py: zero-leakage, determinism, monotonicity, fallback, graceful degradation."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.analytics import build_sku_summary
from src.cleaner import ingest_files
from src.config import DEFAULT_CLEAN_XLSX
from src.forecasting import BASE_MODEL_NAMES, ML_MODEL_NAMES, run_forecasting_pipeline


def test_forecasting_pipeline_deterministic_monotonic_and_honest():
    ds = ingest_files(DEFAULT_CLEAN_XLSX)
    sku_df = build_sku_summary(ds)

    res1 = run_forecasting_pipeline(ds, sku_df)
    res2 = run_forecasting_pipeline(ds, sku_df)

    assert res1.ml_available is True
    assert res1.target_period == "2026-11"
    assert res1.partial_reference_period == "2026-11"
    assert res1.eval_months == ["2026-07", "2026-08", "2026-09", "2026-10"]
    assert len(res1.leaderboard_df) == len(ML_MODEL_NAMES) + len(BASE_MODEL_NAMES)
    expected_a = set(sku_df.loc[sku_df["tier_code"] == "A", "sku"]) - set(res1.unit_conflicts)
    expected_b = set(sku_df.loc[sku_df["tier_code"] == "B", "sku"]) - set(res1.unit_conflicts)
    assert "CFV102A" in res1.unit_conflicts
    assert set(res1.sku_forecasts_df["sku"]) == expected_a
    assert set(res1.tier_b_forecasts_df["sku"]) == expected_b

    # Strict determinism (seed=42)
    pd.testing.assert_frame_equal(res1.leaderboard_df, res2.leaderboard_df)
    pd.testing.assert_frame_equal(res1.sku_forecasts_df, res2.sku_forecasts_df)

    # Strict non-negativity & monotonicity on all 3 risk levels
    fc = res1.sku_forecasts_df
    assert (fc["forecast_conservative"] >= 0).all()
    assert (fc["forecast_conservative"] <= fc["forecast_expected"]).all()
    assert (fc["forecast_expected"] <= fc["forecast_optimistic"]).all()
    assert (fc["demand_conservative"] <= fc["demand_expected"]).all()
    assert (fc["demand_expected"] <= fc["demand_optimistic"]).all()

    # Auto-fallback produces both AI and Fallback badges & plain-Vietnamese explanations
    assert (fc["selected_source"] == "AI").sum() > 0
    assert (fc["selected_source"] == "Cơ sở (Fallback)").sum() > 0
    assert (fc["explanation_vi"].str.len() > 20).all()

    # Model ranking uses the same unit-safe fold for both compared methods.
    lb = res1.leaderboard_df.set_index("model")
    assert lb.loc[res1.best_ml_name, "WAPE (%)"] == lb[lb["is_ml"]]["WAPE (%)"].min()

    # Nested out-of-time holdout verification (selection T07-T09 -> unseen holdout T10)
    hs = res1.holdout_eval_summary
    assert hs["selection_months"] == ["2026-07", "2026-08", "2026-09"]
    assert hs["test_month"] == "2026-10"
    assert hs["causal_sku_count"] > 0
    assert 0.0 <= hs["interval_coverage_pct"] <= 100.0
    assert hs["hybrid_wape_pct"] >= 0.0


def test_short_history_degrades_gracefully_without_crashing():
    csv_rows = ["Ngày giao dịch,Mã sản phẩm (SKU),Tên sản phẩm,Số lượng,Đơn giá bán (VND),Thành tiền (VND),Giá vốn (VND)"]
    for m in (1, 2, 3):
        csv_rows.append(f"2026-0{m}-10,SKU_A,Mặt hàng A,{10 * m},100000,{1000000 * m},70000")
        csv_rows.append(f"2026-0{m}-26,SKU_A,Mặt hàng A,5,100000,500000,70000")
    ds = ingest_files(("short_3m.csv", "\n".join(csv_rows).encode("utf-8")))
    sku_df = build_sku_summary(ds)

    res = run_forecasting_pipeline(ds, sku_df)
    assert res.ml_available is False
    assert len(res.sku_forecasts_df) == 1
    assert res.sku_forecasts_df.iloc[0]["selected_source"] == "Cơ sở (Fallback)"
    assert res.sku_forecasts_df.iloc[0]["demand_expected"] > 0


def _sales_dataset(rows):
    header = "Ngày giao dịch,Mã sản phẩm (SKU),Tên sản phẩm,ĐVT,Số lượng,Đơn giá,Thành tiền,Giá vốn"
    return ingest_files(("forecast.csv", "\n".join([header, *rows]).encode("utf-8")))


def test_partial_only_keeps_actuals_without_forecast_or_planning_scope():
    ds = _sales_dataset(["2026-11-10,SKU_A,Vòi nước,Cái,12,100000,1200000,70000"])
    result = run_forecasting_pipeline(ds, build_sku_summary(ds))
    assert result.target_period == result.partial_reference_period == "2026-11"
    assert result.partial_cutoff_date == "2026-11-10"
    assert result.complete_months == []
    assert result.planning_sku_df.empty and result.sku_forecasts_df.empty
    assert result.partial_actuals_df.set_index("sku").loc["SKU_A", "quantity"] == 12


def test_gap_does_not_bridge_months_and_totals_only_matching_partial_period():
    ds = _sales_dataset([
        "2026-01-28,SKU_A,Vòi nước,Cái,40,100000,4000000,70000",
        "2026-03-28,SKU_A,Vòi nước,Chiếc,22,100000,2200000,70000",
        "2026-04-12,SKU_A,Vòi nước,Cái,9,100000,900000,70000",
    ])
    result = run_forecasting_pipeline(ds, build_sku_summary(ds))
    assert result.gap_months == ["2026-02"]
    assert result.complete_months == ["2026-03"]
    assert result.target_period == "2026-04"
    assert result.partial_cutoff_date == "2026-04-12"
    row = result.sku_forecasts_df.iloc[0]
    assert row["demand_expected"] == 22 and row["partial_month_actual"] == 9


def test_conflicting_units_are_blocked_but_synonyms_keep_a_baseline():
    ds = _sales_dataset([
        "2026-01-27,SKU_A,Vòi nước,Cái,2,100000,200000,70000",
        "2026-01-31,SKU_A,Vòi nước,Bộ,3,100000,300000,70000",
        "2026-01-27,SKU_B,Giá treo,Cái,5,100000,500000,70000",
        "2026-01-31,SKU_B,Giá treo,Chiếc,4,100000,400000,70000",
    ])
    result = run_forecasting_pipeline(ds, build_sku_summary(ds))
    assert set(result.unit_conflicts) == {"SKU_A"}
    assert result.planning_sku_df["sku"].tolist() == ["SKU_B"]
    assert result.sku_forecasts_df.set_index("sku").loc["SKU_B", "demand_expected"] == 9


def test_new_unit_in_partial_month_does_not_change_earlier_backtests():
    rows = [
        f"2026-{month:02d}-27,SKU{sku},Hàng {sku},Cái,{month},100000,{month * 100000},70000"
        for month in range(1, 9) for sku in range(3)
    ]
    first = _sales_dataset([*rows, "2026-09-10,SKU0,Hàng 0,Cái,3,100000,300000,70000"])
    second = _sales_dataset([*rows, "2026-09-10,SKU0,Hàng 0,Bộ,3,100000,300000,70000"])
    clean = run_forecasting_pipeline(first, build_sku_summary(first))
    changed = run_forecasting_pipeline(second, build_sku_summary(second))
    assert clean.ml_available and changed.ml_available
    assert "SKU0" not in set(changed.sku_forecasts_df["sku"])
    pd.testing.assert_frame_equal(clean.backtest_detail_df, changed.backtest_detail_df)
