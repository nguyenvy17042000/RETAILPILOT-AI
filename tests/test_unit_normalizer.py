"""Unit tests for deterministic pre-analytics unit normalization (6 lon = 1 loc, gao = Kg)."""
from __future__ import annotations

import pandas as pd
import pytest

from src.cleaner import CleanDataset
from src.planning_inputs import PlanningFile
from src.unit_normalizer import normalize_bundle_units


def _make_dataset(rows: list[dict]) -> CleanDataset:
    df = pd.DataFrame(rows)
    df["sku_norm"] = df["sku"].astype(str).str.upper()
    df["revenue"] = df["quantity"] * df["unit_price"]
    df["gross_profit"] = df["revenue"] - df["quantity"] * df["unit_cost"]
    df["is_complete_period"] = True
    df["use_for_sku"] = True
    df["use_for_revenue"] = True
    df["use_for_profit"] = True
    return CleanDataset(
        clean_df=df,
        exceptions_df=df.iloc[0:0].copy(),
        raw_candidate_count=len(df),
        source_files=["test_sales.xlsx"],
        has_unit_cost=True,
    )


def test_pack_conversion_6_lon_equals_1_loc_preserves_revenue_and_cogs():
    ds = _make_dataset(
        [
            {
                "date": "2026-11-01",
                "year_month": "2026-11",
                "sku": "COCA01",
                "product_name": "Nước ngọt Coca-Cola (lốc 6 lon)",
                "unit": "Lon",
                "quantity": 6.0,
                "unit_price": 10000.0,
                "unit_cost": 7500.0,
            },
            {
                "date": "2026-11-02",
                "year_month": "2026-11",
                "sku": "COCA01",
                "product_name": "Nước ngọt Coca-Cola (lốc 6 lon)",
                "unit": "Lốc",
                "quantity": 2.0,
                "unit_price": 58000.0,
                "unit_cost": 45000.0,
            },
        ]
    )
    stock_pf = PlanningFile(
        name="stock.xlsx",
        records={"COCA01": {"sku": "COCA01", "unit": "Lốc", "stock": 4.0, "incoming": 0.0}},
        sku_count=1,
        branches={"CH1"},
        dates={"2026-11-02"},
        issues=[],
    )
    terms_pf = PlanningFile(
        name="terms.xlsx",
        records={"COCA01": {"sku": "COCA01", "unit": "Lốc", "price": 45000.0, "pack": 4, "minimum": 4}},
        sku_count=1,
        branches={"CH1"},
        dates=set(),
        issues=[],
    )

    orig_rev = float((ds.clean_df["quantity"] * ds.clean_df["unit_price"]).sum())
    orig_cogs = float((ds.clean_df["quantity"] * ds.clean_df["unit_cost"]).sum())

    new_ds, new_stock, new_terms, logs = normalize_bundle_units(ds, stock_pf, terms_pf)

    # All sales rows unified to "Lốc": 6 Lon (= 1 Lốc) + 2 Lốc = 3.0 Lốc
    assert set(new_ds.clean_df["unit"].unique()) == {"Lốc"}
    assert float(new_ds.clean_df["quantity"].sum()) == pytest.approx(3.0, abs=1e-6)
    # Revenue & COGS strictly preserved
    new_rev = float((new_ds.clean_df["quantity"] * new_ds.clean_df["unit_price"]).sum())
    new_cogs = float((new_ds.clean_df["quantity"] * new_ds.clean_df["unit_cost"]).sum())
    assert new_rev == pytest.approx(orig_rev, abs=1e-6)
    assert new_cogs == pytest.approx(orig_cogs, abs=1e-6)
    assert new_stock.records["COCA01"]["unit"] == "Lốc"
    assert new_terms.records["COCA01"]["unit"] == "Lốc"
    assert any(l["sku"] == "COCA01" and l["to_unit"] == "Lốc" for l in logs)


def test_rice_standardized_to_kg_across_sales_stock_and_terms():
    ds = _make_dataset(
        [
            {
                "date": "2026-11-01",
                "year_month": "2026-11",
                "sku": "GAO01",
                "product_name": "Gạo ST25 thơm dẻo (túi 5kg)",
                "unit": "Túi",
                "quantity": 2.0,
                "unit_price": 175000.0,
                "unit_cost": 148000.0,
            },
            {
                "date": "2026-11-02",
                "year_month": "2026-11",
                "sku": "GAO01",
                "product_name": "Gạo ST25 thơm dẻo (túi 5kg)",
                "unit": "kg",
                "quantity": 3.0,
                "unit_price": 35000.0,
                "unit_cost": 29600.0,
            },
        ]
    )
    stock_pf = PlanningFile(
        name="stock.xlsx",
        records={"GAO01": {"sku": "GAO01", "unit": "Túi", "stock": 4.0, "incoming": 0.0}},
        sku_count=1,
        branches={"CH1"},
        dates={"2026-11-02"},
        issues=[],
    )
    terms_pf = PlanningFile(
        name="terms.xlsx",
        records={"GAO01": {"sku": "GAO01", "unit": "Túi", "price": 148000.0, "pack": 1, "minimum": 2}},
        sku_count=1,
        branches={"CH1"},
        dates=set(),
        issues=[],
    )

    orig_rev = float((ds.clean_df["quantity"] * ds.clean_df["unit_price"]).sum())
    orig_cogs = float((ds.clean_df["quantity"] * ds.clean_df["unit_cost"]).sum())

    new_ds, new_stock, new_terms, logs = normalize_bundle_units(ds, stock_pf, terms_pf)

    # 2 Túi (5kg) + 3 kg = 13.0 Kg
    assert set(new_ds.clean_df["unit"].unique()) == {"Kg"}
    assert float(new_ds.clean_df["quantity"].sum()) == pytest.approx(13.0, abs=1e-6)
    # Revenue & COGS strictly preserved
    assert float((new_ds.clean_df["quantity"] * new_ds.clean_df["unit_price"]).sum()) == pytest.approx(orig_rev, abs=1e-6)
    assert float((new_ds.clean_df["quantity"] * new_ds.clean_df["unit_cost"]).sum()) == pytest.approx(orig_cogs, abs=1e-6)
    # Stock 4 Túi -> 20 Kg
    assert new_stock.records["GAO01"]["unit"] == "Kg"
    assert new_stock.records["GAO01"]["stock"] == pytest.approx(20.0, abs=1e-6)
    # Terms 148.000đ/Túi -> 29.600đ/Kg, pack=5 Kg, moq=10 Kg
    assert new_terms.records["GAO01"]["unit"] == "Kg"
    assert new_terms.records["GAO01"]["price"] == pytest.approx(29600.0, abs=1e-4)
    assert new_terms.records["GAO01"]["pack"] == 5
    assert new_terms.records["GAO01"]["minimum"] == 10
    assert any(l["sku"] == "GAO01" and l["to_unit"] == "Kg" for l in logs)


def test_ambiguous_units_without_ratio_are_not_guessed():
    ds = _make_dataset(
        [
            {
                "date": "2026-11-01",
                "year_month": "2026-11",
                "sku": "BANH01",
                "product_name": "Bánh quy bơ nhập khẩu",
                "unit": "Hộp",
                "quantity": 3.0,
                "unit_price": 50000.0,
                "unit_cost": 38000.0,
            },
            {
                "date": "2026-11-02",
                "year_month": "2026-11",
                "sku": "BANH01",
                "product_name": "Bánh quy bơ nhập khẩu",
                "unit": "Thùng",
                "quantity": 1.0,
                "unit_price": 580000.0,
                "unit_cost": 450000.0,
            },
        ]
    )
    new_ds, _, _, logs = normalize_bundle_units(ds)
    # Must remain untouched for unit_conflicts rather than guessing pack count
    assert set(new_ds.clean_df["unit"].unique()) == {"Hộp", "Thùng"}
    assert logs == []
