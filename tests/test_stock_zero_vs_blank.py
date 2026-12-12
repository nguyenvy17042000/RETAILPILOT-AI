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
