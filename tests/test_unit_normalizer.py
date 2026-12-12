"""Unit tests for base retail unit normalization:
- Bia & Nước ngọt -> Lon (preserving thùng 24 / lốc 6 pack_size)
- Gạo đóng túi 5kg -> Túi
- Đường -> Kg
- Dầu ăn -> Chai
- Sữa -> Hộp (preserving lốc 4 / thùng 48 pack_size)
"""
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


def test_beer_and_soda_standardized_to_lon_preserving_pack_size():
    ds = _make_dataset(
        [
            {
                "date": "2026-11-01",
                "year_month": "2026-11",
                "sku": "COCA01",
                "product_name": "Nước ngọt Coca-Cola (lốc 6 lon)",
                "unit": "Lốc",
                "quantity": 2.0,
                "unit_price": 60000.0,
                "unit_cost": 48000.0,
            },
            {
                "date": "2026-11-02",
                "year_month": "2026-11",
                "sku": "COCA01",
                "product_name": "Nước ngọt Coca-Cola (lốc 6 lon)",
                "unit": "Lon",
                "quantity": 3.0,
                "unit_price": 10000.0,
                "unit_cost": 8000.0,
            },
            {
                "date": "2026-11-02",
                "year_month": "2026-11",
                "sku": "BIA01",
                "product_name": "Bia Tiger thùng 24 lon 330ml",
                "unit": "Thùng",
                "quantity": 1.0,
                "unit_price": 384000.0,
                "unit_cost": 336000.0,
            },
        ]
    )
    stock_pf = PlanningFile(
        name="stock.xlsx",
        records={
            "COCA01": {"sku": "COCA01", "unit": "Lốc", "stock": 4.0, "incoming": 0.0},
            "BIA01": {"sku": "BIA01", "unit": "Thùng", "stock": 2.0, "incoming": 0.0},
        },
        sku_count=2,
        branches={"CH1"},
        dates={"2026-11-02"},
        issues=[],
    )
    terms_pf = PlanningFile(
        name="terms.xlsx",
        records={
            "COCA01": {"sku": "COCA01", "unit": "Lốc", "price": 48000.0, "pack": 1, "minimum": 2},
            "BIA01": {"sku": "BIA01", "unit": "Thùng", "price": 336000.0, "pack": 1, "minimum": 1},
        },
        sku_count=2,
        branches={"CH1"},
        dates=set(),
        issues=[],
    )

    orig_rev = float((ds.clean_df["quantity"] * ds.clean_df["unit_price"]).sum())
    orig_cogs = float((ds.clean_df["quantity"] * ds.clean_df["unit_cost"]).sum())

    new_ds, new_stock, new_terms, _ = normalize_bundle_units(ds, stock_pf, terms_pf)

    # Coca: 2 Lốc (12 Lon) + 3 Lon = 15 Lon; Bia: 1 Thùng = 24 Lon
    assert set(new_ds.clean_df["unit"].unique()) == {"Lon"}
    assert float(new_ds.clean_df.loc[new_ds.clean_df["sku"] == "COCA01", "quantity"].sum()) == pytest.approx(15.0)
    assert float(new_ds.clean_df.loc[new_ds.clean_df["sku"] == "BIA01", "quantity"].sum()) == pytest.approx(24.0)
    assert float((new_ds.clean_df["quantity"] * new_ds.clean_df["unit_price"]).sum()) == pytest.approx(orig_rev)
    assert float((new_ds.clean_df["quantity"] * new_ds.clean_df["unit_cost"]).sum()) == pytest.approx(orig_cogs)

    # Stock & Terms synchronized with pack_size preserved (6 lon/lốc, 24 lon/thùng)
    assert new_stock.records["COCA01"]["stock"] == pytest.approx(24.0)
    assert new_terms.records["COCA01"]["price"] == pytest.approx(8000.0)
    assert new_terms.records["COCA01"]["pack"] == 6
    assert new_terms.records["COCA01"]["minimum"] == 12

    assert new_stock.records["BIA01"]["stock"] == pytest.approx(48.0)
    assert new_terms.records["BIA01"]["price"] == pytest.approx(14000.0)
    assert new_terms.records["BIA01"]["pack"] == 24
    assert new_terms.records["BIA01"]["minimum"] == 24


def test_rice_5kg_tui_sugar_kg_oil_chai_milk_hop():
    ds = _make_dataset(
        [
            {
                "date": "2026-11-01",
                "year_month": "2026-11",
                "sku": "GAO5",
                "product_name": "Gạo ST25 đóng túi 5kg",
                "unit": "Túi",
                "quantity": 3.0,
                "unit_price": 175000.0,
                "unit_cost": 148000.0,
            },
            {
                "date": "2026-11-01",
                "year_month": "2026-11",
                "sku": "DUONG1",
                "product_name": "Đường trắng Biên Hòa gói 500g",
                "unit": "Gói",
                "quantity": 4.0,
                "unit_price": 14000.0,
                "unit_cost": 11000.0,
            },
            {
                "date": "2026-11-01",
                "year_month": "2026-11",
                "sku": "DAU1",
                "product_name": "Dầu ăn Neptune 1L (thùng 12 chai)",
                "unit": "Thùng",
                "quantity": 1.0,
                "unit_price": 660000.0,
                "unit_cost": 540000.0,
            },
            {
                "date": "2026-11-01",
                "year_month": "2026-11",
                "sku": "SUA1",
                "product_name": "Sữa tươi Vinamilk 180ml (lốc 4 hộp)",
                "unit": "Lốc",
                "quantity": 5.0,
                "unit_price": 34000.0,
                "unit_cost": 26500.0,
            },
        ]
    )
    stock_pf = PlanningFile(
        name="stock.xlsx",
        records={
            "GAO5": {"sku": "GAO5", "unit": "Túi", "stock": 4.0, "incoming": 0.0},
            "DUONG1": {"sku": "DUONG1", "unit": "Gói", "stock": 10.0, "incoming": 0.0},
            "DAU1": {"sku": "DAU1", "unit": "Chai", "stock": 8.0, "incoming": 0.0},
            "SUA1": {"sku": "SUA1", "unit": "Lốc", "stock": 9.0, "incoming": 0.0},
        },
        sku_count=4,
        branches={"CH1"},
        dates={"2026-11-01"},
        issues=[],
    )
    terms_pf = PlanningFile(
        name="terms.xlsx",
        records={
            "GAO5": {"sku": "GAO5", "unit": "Túi", "price": 148000.0, "pack": 1, "minimum": 2},
            "DUONG1": {"sku": "DUONG1", "unit": "Gói", "price": 11000.0, "pack": 2, "minimum": 4},
            "DAU1": {"sku": "DAU1", "unit": "Thùng", "price": 540000.0, "pack": 1, "minimum": 1},
            "SUA1": {"sku": "SUA1", "unit": "Lốc", "price": 26500.0, "pack": 1, "minimum": 2},
        },
        sku_count=4,
        branches={"CH1"},
        dates=set(),
        issues=[],
    )

    orig_rev = float((ds.clean_df["quantity"] * ds.clean_df["unit_price"]).sum())
    orig_cogs = float((ds.clean_df["quantity"] * ds.clean_df["unit_cost"]).sum())

    new_ds, new_stock, new_terms, _ = normalize_bundle_units(ds, stock_pf, terms_pf)
    by_sku = new_ds.clean_df.set_index("sku")

    # Gạo đóng túi 5kg -> Túi
    assert by_sku.loc["GAO5", "unit"] == "Túi"
    assert float(by_sku.loc["GAO5", "quantity"]) == pytest.approx(3.0)
    assert new_stock.records["GAO5"]["unit"] == "Túi"

    # Đường -> Kg (4 gói 500g = 2 Kg; tồn 10 gói = 5 Kg)
    assert by_sku.loc["DUONG1", "unit"] == "Kg"
    assert float(by_sku.loc["DUONG1", "quantity"]) == pytest.approx(2.0)
    assert new_stock.records["DUONG1"]["stock"] == pytest.approx(5.0)
    assert new_terms.records["DUONG1"]["price"] == pytest.approx(22000.0)

    # Dầu ăn -> Chai (1 thùng 12 chai = 12 Chai; pack = 12)
    assert by_sku.loc["DAU1", "unit"] == "Chai"
    assert float(by_sku.loc["DAU1", "quantity"]) == pytest.approx(12.0)
    assert new_terms.records["DAU1"]["pack"] == 12
    assert new_terms.records["DAU1"]["price"] == pytest.approx(45000.0)

    # Sữa -> Hộp (5 lốc 4 hộp = 20 Hộp; tồn 9 lốc = 36 Hộp; pack = 4)
    assert by_sku.loc["SUA1", "unit"] == "Hộp"
    assert float(by_sku.loc["SUA1", "quantity"]) == pytest.approx(20.0)
    assert new_stock.records["SUA1"]["stock"] == pytest.approx(36.0)
    assert new_terms.records["SUA1"]["pack"] == 4
    assert new_terms.records["SUA1"]["minimum"] == 8

    # Total revenue & COGS 100% preserved
    assert float((new_ds.clean_df["quantity"] * new_ds.clean_df["unit_price"]).sum()) == pytest.approx(orig_rev)
    assert float((new_ds.clean_df["quantity"] * new_ds.clean_df["unit_cost"]).sum()) == pytest.approx(orig_cogs)
