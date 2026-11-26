"""Leakage, invoice-aggregation, and edge-case tests for src/forecasting.py (Bài 3.1)."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.analytics import build_sku_summary
from src.cleaner import ingest_files
from src.config import DEFAULT_CUSTOMER_INPUT_XLSX, TIER_A_MIN_MONTHS
from src.forecasting import (
    _aggregate_monthly_invoice_stats,
    _build_causal_monthly_panel,
    _compute_risk_interval,
    _eligible_skus_before_period,
    run_forecasting_pipeline,
)


def test_sku_eligibility_does_not_use_target_month():
    """Chặng 1: SKU_B reaching 6 active months only via T10 must NOT be eligible at T10."""
    months = pd.period_range("2026-01", periods=10, freq="M").astype(str).tolist()
    rows = []
    for i, month in enumerate(months):
        qty_a = 10 if i < 6 else 0            # 6 active months BEFORE T10
        qty_b = 10 if i < 5 or i == 9 else 0  # 5 active months BEFORE T10 + sells in T10
        for sku, qty in [("SKU_A", qty_a), ("SKU_B", qty_b)]:
            if qty > 0:
                rows.append({
                    "eff_sku": sku,
                    "year_month": month,
                    "quantity": qty,
                    "unit_price": 100_000.0,
                })
    df_sku = pd.DataFrame(rows)
    panel = _build_causal_monthly_panel(df_sku, ["SKU_A", "SKU_B"], months)

    eligible_t10 = _eligible_skus_before_period(
        panel=panel,
        period_idx=10,
        min_active_months=TIER_A_MIN_MONTHS,
    )
    assert eligible_t10 == ["SKU_A"]


def test_causal_holdout_excludes_survivorship_skus_on_real_dataset():
    """The last holdout scores the previously eligible and comparable SKU rows."""
    ds = ingest_files(DEFAULT_CUSTOMER_INPUT_XLSX)
    sku_df = build_sku_summary(ds)
    res = run_forecasting_pipeline(ds, sku_df)

    assert res.ml_available is True
    eligible_production = set(sku_df.loc[sku_df["tier_code"] == "A", "sku"]) - set(res.unit_conflicts)
    assert set(res.sku_forecasts_df["sku"]) == eligible_production
    hs = res.holdout_eval_summary
    assert hs["test_month"] == "2026-10"
    causal = res.backtest_detail_df[res.backtest_detail_df["is_causal_tier_a"]]
    evaluated = set(causal.loc[causal["year_month"] == hs["test_month"], "sku"])
    sold = ds.clean_df[(ds.clean_df["year_month"] < hs["test_month"]) & ds.clean_df["use_for_sku"]]
    prior_counts = sold.groupby("sku")["year_month"].nunique()
    assert evaluated and all(prior_counts[sku] >= TIER_A_MIN_MONTHS for sku in evaluated)
    assert hs["causal_sku_count"] == len(evaluated)
    assert hs["walkforward_obs_count"] == len(causal)


def test_invoice_counting_merges_same_invoice_lines_and_keeps_missing_separate():
    """Chặng 2: multi-line same invoice_id counts as 1 invoice with summed invoice qty; missing IDs stay separate."""
    df = pd.DataFrame([
        # Invoice HD01 has 3 lines for SKU1 -> total 10 units in 1 invoice
        {"eff_sku": "SKU1", "year_month": "2026-01", "invoice_id": "HD01", "quantity": 2.0, "unit_price": 100_000.0},
        {"eff_sku": "SKU1", "year_month": "2026-01", "invoice_id": "HD01", "quantity": 3.0, "unit_price": 100_000.0},
        {"eff_sku": "SKU1", "year_month": "2026-01", "invoice_id": "HD01", "quantity": 5.0, "unit_price": 100_000.0},
        # Invoice HD02 has 1 line of 4 units
        {"eff_sku": "SKU1", "year_month": "2026-01", "invoice_id": "HD02", "quantity": 4.0, "unit_price": 100_000.0},
        # 2 rows with missing invoice_id -> stay 2 distinct unlinked events (never merged into 1 invoice)
        {"eff_sku": "SKU1", "year_month": "2026-01", "invoice_id": None, "quantity": 6.0, "unit_price": 100_000.0},
        {"eff_sku": "SKU1", "year_month": "2026-01", "invoice_id": None, "quantity": 7.0, "unit_price": 100_000.0},
    ])
    agg = _aggregate_monthly_invoice_stats(df)
    assert len(agg) == 1
    row = agg.iloc[0]
    assert float(row["quantity"]) == pytest.approx(27.0)
    assert float(row["n_line_items"]) == pytest.approx(6.0)
    # 2 distinct known invoices (HD01, HD02) + 2 unlinked rows = 4
    assert float(row["n_tx"]) == pytest.approx(4.0)
    # Max single invoice qty is HD01 = 2+3+5 = 10 (not single line max 7!)
    assert float(row["max_tx_qty"]) == pytest.approx(10.0)


def test_zero_forecast_preserves_upside_risk_and_monotonicity():
    """Chặng 3: zero point forecast must not collapse to (0, 0, 0) when past upside surprises exist."""
    low, mid, high = _compute_risk_interval(0.0, np.array([0.0, 0.0, 0.0, 6.0]), None, None)
    assert low == 0.0
    assert mid == 0.0
    assert high > 0.0

    # With RF tree upside dispersion
    low2, mid2, high2 = _compute_risk_interval(0.0, np.array([0.0, 0.0]), 0.0, 4.0)
    assert low2 == 0.0 and mid2 == 0.0 and high2 == pytest.approx(4.0)

    # Purely zero history + zero tree dispersion -> stays (0, 0, 0)
    low3, mid3, high3 = _compute_risk_interval(0.0, np.array([0.0, 0.0]), None, None)
    assert (low3, mid3, high3) == (0.0, 0.0, 0.0)

    # Extreme spike & negative point input guard
    lo_neg, mid_neg, hi_neg = _compute_risk_interval(-5.0, np.array([-2.0, 12.0, 0.0]), None, None)
    assert 0.0 <= lo_neg <= mid_neg <= hi_neg
    assert hi_neg > 0.0


def test_rolling_holdout_uses_tree_dispersion_in_the_displayed_bounds():
    from src.forecasting import BASE_MODEL_NAMES, ML_MODEL_NAMES, _evaluate_holdouts

    rows = []
    for month, actual in [("2026-07", 10), ("2026-08", 20), ("2026-09", 20)]:
        row = {
            "sku": "SKU1", "year_month": month, "actual": actual, "is_causal_tier_a": True,
            BASE_MODEL_NAMES[0]: 1, BASE_MODEL_NAMES[1]: 2,
        }
        for model in ML_MODEL_NAMES:
            row[model] = 10
            row[(model, "q20")] = 5
            row[(model, "q80")] = 30
        rows.append(row)
    result = _evaluate_holdouts(pd.DataFrame(rows), ["2026-07", "2026-08", "2026-09"], 3)
    assert result["coverage_months"] == ["2026-08", "2026-09"]
    assert result["coverage_observations"] == 2
    assert result["interval_coverage_pct"] == 100.0
