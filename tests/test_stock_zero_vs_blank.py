"""Unit tests verifying explicit separation between stock=0 (out of stock) and blank stock cells in Excel/CSV uploads."""
from __future__ import annotations

import io
import pandas as pd

from src.planning_inputs import read_planning_file


def _to_xlsx_bytes(rows: list[dict]) -> bytes:
    buf = io.BytesIO()
    pd.DataFrame(rows).to_excel(buf, index=False)
    return buf.getvalue()


def test_stock_zero_vs_blank_cells_in_excel():
    content = _to_xlsx_bytes(
        [
            {"Mã hàng": "SKU_ZERO", "ĐVT": "Lốc", "Tồn kho hiện tại": 0, "Ngày chốt tồn": "2026-11-27", "Chi nhánh": "CH1"},
            {"Mã hàng": "SKU_ZERO_STR", "ĐVT": "Lốc", "Tồn kho hiện tại": "0", "Ngày chốt tồn": "2026-11-27", "Chi nhánh": "CH1"},
            {"Mã hàng": "SKU_POS", "ĐVT": "Lốc", "Tồn kho hiện tại": 12, "Ngày chốt tồn": "2026-11-27", "Chi nhánh": "CH1"},
            {"Mã hàng": "SKU_BLANK_NONE", "ĐVT": "Lốc", "Tồn kho hiện tại": None, "Ngày chốt tồn": "2026-11-27", "Chi nhánh": "CH1"},
            {"Mã hàng": "SKU_BLANK_EMPTY", "ĐVT": "Lốc", "Tồn kho hiện tại": "", "Ngày chốt tồn": "2026-11-27", "Chi nhánh": "CH1"},
            {"Mã hàng": "SKU_BLANK_DASH", "ĐVT": "Lốc", "Tồn kho hiện tại": "-", "Ngày chốt tồn": "2026-11-27", "Chi nhánh": "CH1"},
            {"Mã hàng": "SKU_BLANK_NA", "ĐVT": "Lốc", "Tồn kho hiện tại": "N/A", "Ngày chốt tồn": "2026-11-27", "Chi nhánh": "CH1"},
            {"Mã hàng": "SKU_INVALID", "ĐVT": "Lốc", "Tồn kho hiện tại": -5, "Ngày chốt tồn": "2026-11-27", "Chi nhánh": "CH1"},
        ]
    )

    pf = read_planning_file(("Ton_kho.xlsx", content), kind="stock")

    # 1. Explicit 0 (int or string) is accepted as confirmed out-of-stock (0.0)
    assert "SKU_ZERO" in pf.records
    assert pf.records["SKU_ZERO"]["stock"] == 0.0
    assert pf.records["SKU_ZERO"]["stock_status"] == "confirmed_out_of_stock"

    assert "SKU_ZERO_STR" in pf.records
    assert pf.records["SKU_ZERO_STR"]["stock"] == 0.0
    assert pf.records["SKU_ZERO_STR"]["stock_status"] == "confirmed_out_of_stock"

    assert "SKU_POS" in pf.records
    assert pf.records["SKU_POS"]["stock"] == 12.0
    assert pf.records["SKU_POS"]["stock_status"] == "in_stock"

    assert set(pf.confirmed_zero_stock_skus) == {"SKU_ZERO", "SKU_ZERO_STR"}

    # 2. Blank / placeholder cells are NEVER coerced to 0 and are tagged BLANK_STOCK_CELL
    for blank_sku in ("SKU_BLANK_NONE", "SKU_BLANK_EMPTY", "SKU_BLANK_DASH", "SKU_BLANK_NA"):
        assert blank_sku not in pf.records
        assert blank_sku in pf.blank_stock_skus

    blank_issues = [iss for iss in pf.issues if iss.get("Mã lỗi") == "BLANK_STOCK_CELL"]
    assert {iss["Mã hàng"] for iss in blank_issues} == {
        "SKU_BLANK_NONE",
        "SKU_BLANK_EMPTY",
        "SKU_BLANK_DASH",
        "SKU_BLANK_NA",
    }

    # 3. Negative stock is separated as INVALID_STOCK_VALUE, not BLANK_STOCK_CELL
    assert "SKU_INVALID" not in pf.records
    invalid_issues = [iss for iss in pf.issues if iss.get("Mã lỗi") == "INVALID_STOCK_VALUE"]
    assert [iss["Mã hàng"] for iss in invalid_issues] == ["SKU_INVALID"]


def test_e2e_upload_to_mip_order_orders_zero_stock_and_excludes_blank_stock():
    """End-to-end proof: Excel upload -> run_upload_analysis -> scale_horizon_items -> solve_ortools_mip."""
    from api.services.engine_adapter import run_upload_analysis, scale_horizon_items
    from src.optimizer import ScenarioParams, solve_ortools_mip

    sales_bytes = _to_xlsx_bytes(
        [
            {"Ngày giao dịch": "2026-11-24", "Số hóa đơn": "HD1", "Mã hàng": "SKU_ZERO", "Tên hàng": "Bánh quy bơ", "ĐVT": "Hộp", "Số lượng": 10, "Đơn giá": 50000, "Thành tiền": 500000, "Giá vốn": 35000, "Chi nhánh": "CH1"},
            {"Ngày giao dịch": "2026-11-25", "Số hóa đơn": "HD2", "Mã hàng": "SKU_ZERO", "Tên hàng": "Bánh quy bơ", "ĐVT": "Hộp", "Số lượng": 12, "Đơn giá": 50000, "Thành tiền": 600000, "Giá vốn": 35000, "Chi nhánh": "CH1"},
            {"Ngày giao dịch": "2026-11-24", "Số hóa đơn": "HD3", "Mã hàng": "SKU_BLANK", "Tên hàng": "Kẹo dẻo", "ĐVT": "Gói", "Số lượng": 10, "Đơn giá": 30000, "Thành tiền": 300000, "Giá vốn": 20000, "Chi nhánh": "CH1"},
            {"Ngày giao dịch": "2026-11-25", "Số hóa đơn": "HD4", "Mã hàng": "SKU_BLANK", "Tên hàng": "Kẹo dẻo", "ĐVT": "Gói", "Số lượng": 12, "Đơn giá": 30000, "Thành tiền": 360000, "Giá vốn": 20000, "Chi nhánh": "CH1"},
        ]
    )
    stock_bytes = _to_xlsx_bytes(
        [
            {"Mã hàng": "SKU_ZERO", "ĐVT": "Hộp", "Tồn kho hiện tại": 0, "Ngày chốt tồn": "2026-11-26", "Chi nhánh": "CH1"},
            {"Mã hàng": "SKU_BLANK", "ĐVT": "Gói", "Tồn kho hiện tại": "", "Ngày chốt tồn": "2026-11-26", "Chi nhánh": "CH1"},
        ]
    )

    bundle = run_upload_analysis(("sales.xlsx", sales_bytes), ("stock.xlsx", stock_bytes))
    assert bundle.status == "ready"
    assert "SKU_ZERO" in bundle.ready_skus
    assert "SKU_BLANK" not in bundle.ready_skus

    items, _ = scale_horizon_items(bundle.snapshot_dict, horizon_days=7)
    res = solve_ortools_mip(items, ScenarioParams(name="e2e_zero_vs_blank", budget=5_000_000))
    assert res.valid
    plan_skus = set(res.plan_df["sku"].astype(str).tolist())
    assert "SKU_ZERO" in plan_skus
    assert "SKU_BLANK" not in plan_skus
    zero_buy = int(res.plan_df.loc[res.plan_df["sku"] == "SKU_ZERO", "buy_qty"].iloc[0])
    assert zero_buy > 0

