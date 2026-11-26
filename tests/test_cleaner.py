"""Unit & reconciliation tests for src/cleaner.py and src/analytics.py."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.analytics import (
    build_monthly_summary,
    build_overview_stats,
    build_sku_summary,
    detect_anomalies,
    get_scope_skus,
)
from src.cleaner import export_customer_template_bytes, ingest_files, parse_inventory_upload, parse_number
from src.config import (
    DEFAULT_CLEAN_XLSX,
    DEFAULT_CUSTOMER_INPUT_XLSX,
    find_raw_zip,
)


def test_kiotviet_invoice_fields_import_without_customer_columns():
    csv = (
        "Mã hóa đơn,Thời gian,Mã hàng,Tên hàng,ĐVT,Số lượng,Đơn giá,Thành tiền hàng,Giá vốn,Số điện thoại\n"
        "HD001,2026-11-10T20:30:00,0007,Vòi nước,Cái,2,120000,240000,80000,0900000001\n"
    ).encode("utf-8")
    dataset = ingest_files([("hoa_don.csv", csv)])
    row = dataset.clean_df.iloc[0]
    assert (row["invoice_id"], row["date"], row["sku"], row["revenue"]) == (
        "HD001", "2026-11-10", "0007", 240_000,
    )
    assert "Số điện thoại" in dataset.dropped_columns


def test_kiotviet_inventory_prefers_sellable_quantity_and_checks_branch():
    header = "Mã vạch,Mã hàng,Ngày chốt tồn,Tồn nhỏ nhất,Tồn kho,Có thể bán,Chi nhánh\n"
    first = "189201,0007,10/11/2026,2,15,12,Chi nhánh 1\n"
    second = "189202,0008,10/11/2026,0,0,0,Chi nhánh 1\n"
    stock = parse_inventory_upload("hang_hoa.csv", (header + first + second).encode("utf-8"))
    assert stock == {"0007": 12, "0008": 0}
    with pytest.raises(ValueError, match="nhiều chi nhánh"):
        parse_inventory_upload(
            "hang_hoa.csv", (header + first + second.replace("Chi nhánh 1", "Chi nhánh 2")).encode("utf-8"),
        )


def test_inventory_upload_checks_the_planning_branch():
    inventory = "Mã hàng,Tồn kho,Chi nhánh\nA,5,Hà Nội\n".encode("utf-8-sig")
    with pytest.raises(ValueError, match="Hà Nội.*Hồ Chí Minh"):
        parse_inventory_upload("stock.csv", inventory, expected_branch="Hồ Chí Minh")
    assert parse_inventory_upload("stock.csv", inventory, expected_branch="  HÀ   NỘI ") == {"A": 5}
    template = "Mã hàng,Tồn kho\nA,5\n".encode("utf-8-sig")
    assert parse_inventory_upload("stock.csv", template, expected_branch="Hà Nội") == {"A": 5}


def test_raw_zip_reconciles_100pct_with_round1():
    raw_zip = find_raw_zip()
    assert raw_zip is not None and raw_zip.exists()

    ds = ingest_files(raw_zip)
    monthly = build_monthly_summary(ds)
    skus = build_sku_summary(ds)
    anomalies = detect_anomalies(ds)
    stats, _ = build_overview_stats(ds, monthly, skus, anomalies)

    assert stats["raw_candidates"] == 2470
    assert stats["valid_rows"] == 2411
    assert stats["sku_rows"] == 2352
    assert stats["profit_rows"] == 2350
    assert stats["total_revenue"] == pytest.approx(8_715_979_882.31, abs=0.01)
    assert stats["total_gross_profit"] == pytest.approx(906_865_241.99, abs=0.01)
    assert stats["exceptions_total"] == 122
    assert stats["exceptions_soft"] == 63
    assert stats["exceptions_excluded"] == 59
    assert stats["trading_days"] == 248
    assert stats["unique_skus_raw"] == 963
    assert stats["unique_skus_norm"] == 959
    assert stats["tier_a_count"] == 31
    assert stats["tier_b_count"] == 270
    assert stats["tier_c_count"] == 653
    assert stats["tier_partial_only_count"] == 9
    assert stats["below_cost_count"] == 18
    assert stats["high_margin_count"] == 1
    assert stats["case_collision_count"] == 4
    assert stats["partial_months"] == ["2026-11"]

    # Verify Top 8 dynamic scope matches exact Round 1 Sheet 05/06 8 SKUs
    top8 = set(get_scope_skus(skus, "top8", require_valid_cost=True))
    expected_v1_8 = {
        "ptsi304120120ntp90", "PT1212CM90", "clcrin304X3p90", "clcrin304x3p60",
        "PT121260", "PT121290", "CFV102A", "AC989VNBW1",
    }
    assert top8 == expected_v1_8


def test_single_customer_file_reconciles_100pct():
    assert DEFAULT_CUSTOMER_INPUT_XLSX.exists()
    ds = ingest_files(DEFAULT_CUSTOMER_INPUT_XLSX)
    assert len(ds.clean_df) == 2411
    assert float(ds.clean_df["revenue"].sum()) == pytest.approx(8_715_979_882.31, abs=0.01)
    assert float(ds.clean_df.loc[ds.clean_df["use_for_profit"], "gross_profit"].sum()) == pytest.approx(906_865_241.99, abs=0.01)
    assert len(ds.exceptions_df) == 122


def test_prebuilt_canonical_workbook_loads_cleanly():
    assert DEFAULT_CLEAN_XLSX.exists()
    ds = ingest_files(DEFAULT_CLEAN_XLSX)
    assert len(ds.clean_df) == 2411
    assert float(ds.clean_df["revenue"].sum()) == pytest.approx(8_715_979_882.31, abs=0.01)
    assert len(ds.exceptions_df) == 122


def test_pii_columns_are_strictly_dropped_and_reported():
    csv_text = (
        "Ngày giao dịch,Số hóa đơn,Mã sản phẩm (SKU),Tên sản phẩm,Số lượng,Đơn giá bán (VND),Thành tiền (VND),Giá vốn (VND),Tên khách hàng,Số điện thoại,Địa chỉ\n"
        "2026-01-10,HD1,SKU1,Sản phẩm A,2,100000,200000,70000,Nguyễn Văn A,0901234567,123 Đường ABC\n"
    ).encode("utf-8")
    ds = ingest_files(("pii_test.csv", csv_text))
    assert len(ds.clean_df) == 1
    assert "Tên khách hàng" in ds.dropped_columns
    assert "Số điện thoại" in ds.dropped_columns
    assert "Địa chỉ" in ds.dropped_columns
    for forbidden in ("Tên khách hàng", "Số điện thoại", "Địa chỉ"):
        assert forbidden not in ds.clean_df.columns
        assert forbidden not in ds.exceptions_df.columns


def test_missing_unit_cost_degrades_gracefully():
    csv_text = (
        "Ngày giao dịch,Mã sản phẩm (SKU),Tên sản phẩm,Số lượng,Đơn giá bán (VND)\n"
        "2026-01-10,SKU1,Sản phẩm A,3,50000\n"
    ).encode("utf-8")
    ds = ingest_files(("no_cost.csv", csv_text))
    assert len(ds.clean_df) == 1
    assert ds.has_unit_cost is False
    assert float(ds.clean_df["revenue"].iloc[0]) == 150000.0
    assert bool(ds.clean_df["use_for_sku"].iloc[0]) is True
    assert bool(ds.clean_df["use_for_profit"].iloc[0]) is False


def test_customer_templates_valid():
    xlsx_b = export_customer_template_bytes("xlsx")
    csv_b = export_customer_template_bytes("csv")
    assert len(xlsx_b) > 1000
    assert len(csv_b) > 50
    ds = ingest_files(("template.csv", csv_b))
    assert len(ds.clean_df) == 2


def test_vietnamese_and_us_number_currency_parser():
    # Unambiguous VN & US formats
    assert parse_number("1,5") == (pytest.approx(1.5), False)
    assert parse_number("1.000.000") == (pytest.approx(1_000_000.0), False)
    assert parse_number("1,000,000") == (pytest.approx(1_000_000.0), False)
    assert parse_number("1.250.000,50 đ") == (pytest.approx(1_250_000.5), False)
    assert parse_number("1,250,000.50 VND") == (pytest.approx(1_250_000.5), False)
    assert parse_number("150.000đ") == (pytest.approx(150_000.0), False)

    # Explicit locale resolves single-separator 3-digit strings without ambiguity
    assert parse_number("150.000", locale="vn") == (pytest.approx(150_000.0), False)
    assert parse_number("1,250", locale="vn") == (pytest.approx(1.25), False)
    assert parse_number("150,000", locale="us") == (pytest.approx(150_000.0), False)
    assert parse_number("1.250", locale="us") == (pytest.approx(1.25), False)

    # Auto mode flags ambiguous 3-digit single-separator strings instead of silently guessing
    val_auto_dot, amb_dot = parse_number("150.000", locale="auto")
    assert amb_dot is True
    assert val_auto_dot == pytest.approx(150.0)
    val_auto_comma, amb_comma = parse_number("150,000", locale="auto")
    assert amb_comma is True
    assert val_auto_comma == pytest.approx(150_000.0)

    # End-to-end VN CSV ingestion with decimal quantity "1,5" and VN currency "1.000.000"
    csv_vn = (
        "Ngày giao dịch;Số hóa đơn;Mã sản phẩm (SKU);Tên sản phẩm;Số lượng;Đơn giá bán (VND);Thành tiền (VND);Giá vốn (VND)\n"
    ).replace(";", ",") + (
        '2026-02-01,HD10,SKU_VN,Vật tư A,"1,5","1.000.000","1.500.000","700.000"\n'
    )
    ds_vn = ingest_files(("vn_sales.csv", csv_vn.encode("utf-8")), number_locale="vn")
    assert len(ds_vn.clean_df) == 1
    assert ds_vn.ambiguous_number_count == 0
    assert float(ds_vn.clean_df["quantity"].iloc[0]) == pytest.approx(1.5)
    assert float(ds_vn.clean_df["unit_price"].iloc[0]) == pytest.approx(1_000_000.0)
    assert float(ds_vn.clean_df["revenue"].iloc[0]) == pytest.approx(1_500_000.0)
    assert float(ds_vn.clean_df["unit_cost"].iloc[0]) == pytest.approx(700_000.0)


def test_explicit_use_for_revenue_flag_across_clean_and_analytics():
    ds = ingest_files(DEFAULT_CUSTOMER_INPUT_XLSX)
    assert "use_for_revenue" in ds.clean_df.columns
    assert "use_for_revenue" in ds.exceptions_df.columns
    assert bool(ds.clean_df["use_for_revenue"].all())
    monthly = build_monthly_summary(ds)
    skus = build_sku_summary(ds)
    anomalies = detect_anomalies(ds)
    stats, overview_df = build_overview_stats(ds, monthly, skus, anomalies)
    assert stats["revenue_rows"] == 2411
    assert stats["suspected_duplicate_count"] == 1
    assert stats["ambiguous_number_count"] == 0
    assert any("use_for_revenue" in str(v) for v in overview_df["Chỉ tiêu kiểm soát"])


def test_discount_and_tax_columns_validate_cleanly_and_drop_tax_id_pii():
    csv_text = (
        "Ngày giao dịch,Số hóa đơn,Mã sản phẩm (SKU),Tên sản phẩm,Số lượng,Đơn giá bán (VND),Chiết khấu,Thuế VAT,Thành tiền (VND),Giá vốn (VND),Mã số thuế\n"
        "2026-03-01,HD1,SKU1,Hàng giảm giá,2,100000,20000,0,180000,70000,0101234567\n"
        "2026-03-02,HD2,SKU2,Hàng có VAT,2,100000,20000,18000,198000,70000,0101234567\n"
        "2026-03-03,HD3,SKU3,Lệch chưa khai chiết khấu,2,100000,,,180000,70000,0101234567\n"
    ).encode("utf-8")
    ds = ingest_files(("discount_tax.csv", csv_text))
    # PII column 'Mã số thuế' must NEVER match 'tax' and must be dropped!
    assert "Mã số thuế" in ds.dropped_columns
    # First 2 rows pass multiplication check with discount/tax; 3rd is flagged for verification
    assert len(ds.clean_df) == 2
    assert float(ds.clean_df["revenue"].sum()) == pytest.approx(378_000.0)
    assert len(ds.exceptions_df) == 1
    assert "SAI_LECH_CAN_XAC_MINH_CHIET_KHAU" in ds.exceptions_df["error_reasons"].iloc[0]


def test_suspected_duplicate_quarantine_and_confirmation_vs_exact_tx_id():
    csv_no_txid = (
        "Ngày giao dịch,Số hóa đơn,Mã sản phẩm (SKU),Tên sản phẩm,Số lượng,Đơn giá bán (VND),Thành tiền (VND),Giá vốn (VND)\n"
        "2026-03-05,HD1,SKU1,Sản phẩm A,2,100000,200000,70000\n"
        "2026-03-05,HD1,SKU1,Sản phẩm A,2,100000,200000,70000\n"
    ).encode("utf-8")
    ds_quarantined = ingest_files(("dup.csv", csv_no_txid), keep_suspected_duplicates=False)
    assert len(ds_quarantined.clean_df) == 1
    assert ds_quarantined.suspected_duplicate_count == 1
    assert "tạm cách ly" in ds_quarantined.exceptions_df["error_reasons"].iloc[0]

    ds_confirmed = ingest_files(("dup.csv", csv_no_txid), keep_suspected_duplicates=True)
    assert len(ds_confirmed.clean_df) == 2
    assert ds_confirmed.suspected_duplicate_count == 1
    assert "NGHI_TRUNG_LAP_DA_DUYET" in ds_confirmed.clean_df["warning_flags"].iloc[1]
    assert bool(ds_confirmed.exceptions_df["included_in_clean"].iloc[0]) is True

    # With explicit transaction_id: exact same ID is ALWAYS rejected, distinct IDs are BOTH kept
    csv_with_txid = (
        "Mã giao dịch,Ngày giao dịch,Số hóa đơn,Mã sản phẩm (SKU),Tên sản phẩm,Số lượng,Đơn giá bán (VND),Thành tiền (VND),Giá vốn (VND)\n"
        "TX01,2026-03-05,HD1,SKU1,Sản phẩm A,2,100000,200000,70000\n"
        "TX02,2026-03-05,HD1,SKU1,Sản phẩm A,2,100000,200000,70000\n"
        "TX01,2026-03-05,HD1,SKU1,Sản phẩm A,2,100000,200000,70000\n"
    ).encode("utf-8")
    ds_tx = ingest_files(("txid.csv", csv_with_txid), keep_suspected_duplicates=True)
    assert len(ds_tx.clean_df) == 2
    assert "TRUNG_LAP_CHAC_CHAN" in ds_tx.exceptions_df["error_reasons"].iloc[0]


def test_incomplete_months_override_respects_user_confirmation():
    csv_text = (
        "Ngày giao dịch,Số hóa đơn,Mã sản phẩm (SKU),Tên sản phẩm,Số lượng,Đơn giá bán (VND),Thành tiền (VND),Giá vốn (VND)\n"
        "2026-01-28,HD1,SKU1,SP A,1,100000,100000,60000\n"
        "2026-02-20,HD2,SKU1,SP A,1,100000,100000,60000\n"
    ).encode("utf-8")
    ds_auto = ingest_files(("m.csv", csv_text))
    assert ds_auto.clean_df.loc[ds_auto.clean_df["year_month"] == "2026-02", "is_complete_period"].iloc[0] == False

    # User confirms Feb was actually a complete month (e.g., closed early for Tet)
    ds_confirm = ingest_files(("m.csv", csv_text), incomplete_months_override=set())
    assert bool(ds_confirm.clean_df["is_complete_period"].all()) is True


def test_end_of_sales_coverage_controls_month_closure():
    file = ("sales.csv", (
        "Mã hóa đơn,Thời gian,Mã hàng,Tên hàng,ĐVT,Số lượng,Đơn giá,Thành tiền,Giá vốn\n"
        "HD1,2026-10-31,A,Hàng A,Cái,1,100,100,60\n"
        "HD2,2026-11-25,A,Hàng A,Cái,1,100,100,60\n"
    ).encode("utf-8-sig"))
    from src.forecasting import run_forecasting_pipeline

    partial = ingest_files(file)
    forecast = run_forecasting_pipeline(partial, build_sku_summary(partial))
    assert (forecast.target_period, forecast.partial_cutoff_date) == ("2026-11", "2026-11-25")
    complete = ingest_files(file, sales_coverage_end="2026-11-30")
    forecast = run_forecasting_pipeline(complete, build_sku_summary(complete))
    assert (forecast.target_period, forecast.partial_cutoff_date) == ("2026-12", None)
    with pytest.raises(ValueError, match="ngày bán cuối"):
        ingest_files(file, sales_coverage_end="2026-11-24")


def test_confirmed_transaction_identity_spans_files_but_not_branches():
    header = "Mã hóa đơn,Mã giao dịch,Thời gian,Mã hàng,Tên hàng,ĐVT,Số lượng,Đơn giá,Thành tiền,Giá vốn,Chi nhánh\n"
    def file(name, branch, qty):
        line = f"HD1,TX001,2026-11-10,A,Hàng A,Cái,{qty},100,{qty * 100},60,{branch}\n"
        return name, (header + line).encode("utf-8-sig")

    result = ingest_files([
        file("01.csv", "Hồ Chí Minh", 1), file("02.csv", "Hồ Chí Minh", 1),
        file("03.csv", "Hồ Chí Minh", 2), file("04.csv", "Hà Nội", 1),
    ], keep_suspected_duplicates=True)
    assert result.clean_df["revenue"].sum() == 200
    assert result.exceptions_df["error_reasons"].str.contains("01.csv", regex=False).all()
    assert result.exceptions_df["error_reasons"].str.contains("XUNG_DOT_MA_GIAO_DICH", regex=False).any()
