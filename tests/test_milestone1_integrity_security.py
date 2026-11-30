"""Milestone 1 unit tests: merge integrity, partial invoices, returns, cancellations, security & PII."""
from __future__ import annotations

import io
from pathlib import Path
import zipfile

from fastapi import HTTPException
import openpyxl
import pandas as pd
import pytest

from api.config import Settings
from api.services.dataset_merge_service import (
    merge_sales_datasets,
    xlsx_bytes_to_sanitized_csv_bytes,
)
from api.services.kiotviet_po_service import build_kiotviet_import_excel_bytes
from api.services.pii_audit_service import scan_persisted_files_for_pii, scrub_persisted_file_pii
from api.services.pos_adapters import (
    normalize_pos_file_with_metadata,
    validate_upload_file,
    _read_csv_rows,
)
from api.services.template_builder import _sanitize_row
from src.cleaner import build_forecast_demand_target, ingest_files
from src.optimizer import OptimizationResult, ScenarioParams
from src.simulator import export_order_csv_bytes, export_order_excel_bytes
from src.spreadsheet_security import sanitize_spreadsheet_cell


def _xlsx_bytes(headers: list[str], rows: list[list], sheet_name: str = "Lich_su_ban_hang") -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet_name
    ws.append(headers)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


_BASE_HEADERS = ["Ngày bán", "Mã hóa đơn", "Mã hàng", "Tên hàng", "ĐVT", "Số lượng", "Đơn giá", "Thành tiền", "Giá vốn"]


def test_merge_exact_duplicate_idempotency_and_shuffled_rows() -> None:
    rows = [
        ["2026-11-01", "HD001", "COCA", "Coca-Cola", "Lon", 5, 10000, 50000, 7000],
        ["2026-11-02", "HD002", "VNM", "Vinamilk", "Hộp", 3, 8000, 24000, 6000],
        ["2026-11-05", "HD003", "HAOHAO", "Hảo Hảo", "Gói", 10, 4000, 40000, 3000],
    ]
    b1 = _xlsx_bytes(_BASE_HEADERS, rows)
    b2_shuffled = _xlsx_bytes(_BASE_HEADERS, list(reversed(rows)))

    res = merge_sales_datasets(
        prev_sales_bytes=b1,
        new_sales_bytes=b2_shuffled,
        store_id=1,
        new_pos_source="sapo",
        prev_pos_source="sapo",
    )
    assert res.blocking_conflicts == []
    assert res.exact_file_duplicate is True
    assert res.new_invoice_count == 0
    assert res.new_row_count == 0
    assert res.duplicate_unchanged_rows == 3
    assert res.accounting["totals"]["gross_revenue"] == pytest.approx(114_000.0)
    assert res.accounting["totals"]["gross_sales_qty"] == pytest.approx(18.0)


def test_merge_overlapping_windows_preserves_history_without_double_counting() -> None:
    f1 = _xlsx_bytes(
        _BASE_HEADERS,
        [
            ["2026-11-01", "HD01", "SKU1", "Mì gói", "Thùng", 2, 100000, 200000, 80000],
            ["2026-11-10", "HD02", "SKU1", "Mì gói", "Thùng", 3, 100000, 300000, 80000],
            ["2026-11-20", "HD03", "SKU2", "Nước suối", "Thùng", 4, 50000, 200000, 38000],
        ],
    )
    f2 = _xlsx_bytes(
        _BASE_HEADERS,
        [
            ["2026-11-10", "HD02", "SKU1", "Mì gói", "Thùng", 3, 100000, 300000, 80000],
            ["2026-11-20", "HD03", "SKU2", "Nước suối", "Thùng", 4, 50000, 200000, 38000],
            ["2026-11-26", "HD04", "SKU1", "Mì gói", "Thùng", 5, 100000, 500000, 80000],
        ],
    )
    res = merge_sales_datasets(
        prev_sales_bytes=f1,
        new_sales_bytes=f2,
        store_id=10,
        new_pos_source="excel",
        prev_pos_source="excel",
    )
    assert res.exact_file_duplicate is False
    assert res.overlap_date_min == "2026-11-10"
    assert res.overlap_date_max == "2026-11-20"
    assert res.new_invoice_count == 1
    assert res.duplicate_unchanged_rows == 2
    assert res.merged_date_min == "2026-11-01"
    assert res.merged_date_max == "2026-11-26"
    # HD01 (200k) + HD02 (300k) + HD03 (200k) + HD04 (500k) = 1,200,000
    assert res.accounting["totals"]["gross_revenue"] == pytest.approx(1_200_000.0)


def test_merge_partial_invoice_category_export_preserves_other_skus() -> None:
    """Section 2.1 rule: partial export of HD001 (Coca-Cola only) MUST NOT delete Vinamilk or Hảo Hảo."""
    full_hd = _xlsx_bytes(
        _BASE_HEADERS,
        [
            ["2026-11-05", "HD001", "COCA", "Coca-Cola", "Lon", 5, 10000, 50000, 7500],
            ["2026-11-05", "HD001", "VNM", "Vinamilk", "Hộp", 3, 8000, 24000, 6000],
            ["2026-11-05", "HD001", "HAOHAO", "Hảo Hảo", "Gói", 10, 4000, 40000, 3000],
        ],
    )
    beverage_only_hd = _xlsx_bytes(
        _BASE_HEADERS,
        [
            ["2026-11-05", "HD001", "COCA", "Coca-Cola", "Lon", 5, 10000, 50000, 7500],
            ["2026-11-08", "HD002", "COCA", "Coca-Cola", "Lon", 2, 10000, 20000, 7500],
        ],
    )
    res = merge_sales_datasets(
        prev_sales_bytes=full_hd,
        new_sales_bytes=beverage_only_hd,
        store_id=2,
        new_pos_source="sapo",
        prev_pos_source="sapo",
    )
    assert res.partial_invoice_export_detected is True
    assert res.preserved_partial_invoice_lines == 2
    assert any(c.code == "PARTIAL_INVOICE_PRESERVED" for c in res.conflicts)
    # HD001 = 50k + 24k + 40k = 114k; HD002 = 20k -> total = 134k, Coca-Cola qty = 5 + 2 = 7
    assert res.accounting["totals"]["gross_revenue"] == pytest.approx(134_000.0)
    assert res.accounting["by_sku"]["vnm"]["gross_sales_qty"] == pytest.approx(3.0)
    assert res.accounting["by_sku"]["haohao"]["gross_sales_qty"] == pytest.approx(10.0)
    assert res.accounting["by_sku"]["coca"]["gross_sales_qty"] == pytest.approx(7.0)


def test_identical_valid_transactions_preserved_inside_invoice_and_without_invoice_id() -> None:
    # 1. Two identical valid scan lines inside HD01 (without transaction_id) + re-upload shuffled
    two_identical_in_inv = _xlsx_bytes(
        _BASE_HEADERS,
        [
            ["2026-11-10", "HD01", "COCA", "Coca-Cola", "Lon", 1, 10000, 10000, 7000],
            ["2026-11-10", "HD01", "COCA", "Coca-Cola", "Lon", 1, 10000, 10000, 7000],
        ],
    )
    ds_single = ingest_files(("id_in_inv.xlsx", two_identical_in_inv), keep_suspected_duplicates=True)
    assert ds_single.clean_df["quantity"].sum() == pytest.approx(2.0)

    next_day = _xlsx_bytes(
        _BASE_HEADERS,
        [
            ["2026-11-10", "HD01", "COCA", "Coca-Cola", "Lon", 1, 10000, 10000, 7000],
            ["2026-11-12", "HD02", "COCA", "Coca-Cola", "Lon", 1, 10000, 10000, 7000],
            ["2026-11-10", "HD01", "COCA", "Coca-Cola", "Lon", 1, 10000, 10000, 7000],
        ],
    )
    res = merge_sales_datasets(
        prev_sales_bytes=two_identical_in_inv,
        new_sales_bytes=next_day,
        store_id=3,
        new_pos_source="excel",
        prev_pos_source="excel",
    )
    # 2 identical lines from HD01 preserved + 1 from HD02 = 3 total!
    assert res.accounting["totals"]["gross_sales_qty"] == pytest.approx(3.0)
    assert res.duplicate_unchanged_rows == 2
    assert res.new_row_count == 1

    # 2. Without invoice_id or transaction_id: identical walk-in rows MUST NOT be deleted silently
    no_inv_1 = _xlsx_bytes(
        _BASE_HEADERS,
        [
            ["2026-11-10", "", "COCA", "Coca-Cola", "Lon", 1, 10000, 10000, 7000],
            ["2026-11-10", "", "COCA", "Coca-Cola", "Lon", 1, 10000, 10000, 7000],
        ],
    )
    no_inv_overlap = _xlsx_bytes(
        _BASE_HEADERS,
        [["2026-11-10", "", "VNM", "Vinamilk", "Hộp", 2, 8000, 16000, 6000]],
    )
    res_no_inv = merge_sales_datasets(
        prev_sales_bytes=no_inv_1,
        new_sales_bytes=no_inv_overlap,
        store_id=3,
        new_pos_source="excel",
        prev_pos_source="excel",
    )
    assert res_no_inv.unidentifiable_rows_count == 1
    assert any(c.code == "UNIDENTIFIABLE_OVERLAP_CONFLICT" for c in res_no_inv.conflicts)
    assert res_no_inv.accounting["by_sku"]["coca"]["gross_sales_qty"] == pytest.approx(2.0)


def test_unverified_transaction_id_triggers_warning_and_safe_fallback() -> None:
    hdrs = [*_BASE_HEADERS, "Mã giao dịch"]
    f1 = _xlsx_bytes(
        hdrs,
        [
            ["2026-11-01", "HD01", "COCA", "Coca-Cola", "Lon", 2, 10000, 20000, 7000, "DUP_TX"],
            ["2026-11-01", "HD01", "VNM", "Vinamilk", "Hộp", 3, 8000, 24000, 6000, "DUP_TX"],
        ],
    )
    f2 = _xlsx_bytes(
        hdrs,
        [["2026-11-02", "HD02", "COCA", "Coca-Cola", "Lon", 1, 10000, 10000, 7000, "TX_OK"]],
    )
    res = merge_sales_datasets(
        prev_sales_bytes=f1,
        new_sales_bytes=f2,
        store_id=4,
        new_pos_source="sapo",
        prev_pos_source="sapo",
    )
    assert any(c.code == "UNVERIFIED_TRANSACTION_ID" for c in res.conflicts)
    # Neither Coca nor Vinamilk was overwritten despite identical DUP_TX!
    assert res.accounting["by_sku"]["coca"]["gross_sales_qty"] == pytest.approx(3.0)
    assert res.accounting["by_sku"]["vnm"]["gross_sales_qty"] == pytest.approx(3.0)


def test_cross_branch_and_cross_source_blocked_unless_confirmed() -> None:
    hdrs = [*_BASE_HEADERS, "Chi nhánh"]
    b_branch1 = _xlsx_bytes(hdrs, [["2026-11-01", "HD01", "COCA", "Coca", "Lon", 2, 10000, 20000, 7000, "Kho A"]])
    b_branch2 = _xlsx_bytes(hdrs, [["2026-11-02", "HD01", "COCA", "Coca", "Lon", 5, 10000, 50000, 7000, "Kho B"]])

    # Same invoice_id across two branches -> blocked unless confirm_branch_switch=True in replace_all
    res_branch = merge_sales_datasets(
        prev_sales_bytes=b_branch1,
        new_sales_bytes=b_branch2,
        store_id=5,
        new_pos_source="sapo",
        prev_pos_source="sapo",
        import_mode="replace_all",
        confirm_branch_switch=False,
    )
    assert any(c.code == "BRANCH_MISMATCH_CONFIRMATION_REQUIRED" for c in res_branch.blocking_conflicts)

    # Cross POS source Sapo -> MISA blocked cleanly
    res_source = merge_sales_datasets(
        prev_sales_bytes=b_branch1,
        new_sales_bytes=b_branch2,
        store_id=5,
        new_pos_source="misa",
        prev_pos_source="sapo",
        import_mode="merge_history",
    )
    assert any(c.code == "CROSS_SOURCE_MERGE_BLOCKED" for c in res_source.blocking_conflicts)


def test_edited_line_and_cancelled_invoice_idempotency() -> None:
    hdrs = [*_BASE_HEADERS, "Trạng thái"]
    f1 = _xlsx_bytes(
        hdrs,
        [
            ["2026-11-01", "HD01", "COCA", "Coca-Cola", "Lon", 5, 10000, 50000, 7000, "Hoàn thành"],
            ["2026-11-02", "HD02", "VNM", "Vinamilk", "Hộp", 4, 8000, 32000, 6000, "Hoàn thành"],
        ],
    )
    f2_edit_and_cancel = _xlsx_bytes(
        hdrs,
        [
            ["2026-11-01", "HD01", "COCA", "Coca-Cola", "Lon", 3, 10000, 30000, 7000, "Hoàn thành"],
            ["2026-11-02", "HD02", "VNM", "Vinamilk", "Hộp", 4, 8000, 32000, 6000, "Đã hủy"],
        ],
    )
    res1 = merge_sales_datasets(
        prev_sales_bytes=f1,
        new_sales_bytes=f2_edit_and_cancel,
        store_id=6,
        new_pos_source="kiotviet",
        prev_pos_source="kiotviet",
    )
    assert res1.updated_row_count == 1
    assert res1.updated_invoice_count == 1
    assert res1.cancelled_existing_invoices == 1
    assert res1.accounting["totals"]["gross_revenue"] == pytest.approx(30_000.0)
    assert res1.accounting["totals"]["cancelled_row_count"] == 1

    # Re-upload the cancellation again -> idempotent (never double-cancelled!)
    f3_re_cancel = _xlsx_bytes(
        hdrs,
        [["2026-11-02", "HD02", "VNM", "Vinamilk", "Hộp", 4, 8000, 32000, 6000, "Đã hủy"]],
    )
    res2 = merge_sales_datasets(
        prev_sales_bytes=res1.merged_xlsx_bytes,
        new_sales_bytes=f3_re_cancel,
        store_id=6,
        new_pos_source="kiotviet",
        prev_pos_source="kiotviet",
    )
    assert res2.cancelled_existing_invoices == 0
    assert res2.duplicate_cancelled_ignored == 1
    assert res2.accounting["totals"]["gross_revenue"] == pytest.approx(30_000.0)


def test_customer_returns_unclamped_accounting_and_separate_forecast_target() -> None:
    hdrs = [*_BASE_HEADERS, "Trạng thái"]
    # Day 2026-11-05: sold 4 Coca-Cola (40k); Day 2026-11-10: sold 3 Coca-Cola (30k) + returned 5 Coca-Cola (-50k)!
    csv_bytes = _xlsx_bytes(
        hdrs,
        [
            ["2026-11-05", "HD01", "COCA", "Coca-Cola", "Lon", 4, 10000, 40000, 7000, "Hoàn thành"],
            ["2026-11-10", "HD10", "COCA", "Coca-Cola", "Lon", 3, 10000, 30000, 7000, "Hoàn thành"],
            ["2026-11-10", "RT01", "COCA", "Coca-Cola", "Lon", -5, 10000, -50000, 7000, "Trả hàng"],
            ["2026-11-10", "HD11", "VNM", "Vinamilk", "Hộp", 2, 8000, 16000, 6000, "Hoàn thành"],
            ["2026-11-10", "RT02", "VNM", "Vinamilk", "Hộp", 2, 8000, 16000, 6000, "Phiếu trả hàng"],
        ],
    )
    ds = ingest_files(("returns_test.xlsx", csv_bytes), keep_suspected_duplicates=True)
    acct = ds.sales_accounting

    # Check unclamped accounting on 2026-11-10 for COCA: gross=3, returned=5 -> net=-2 (NOT clamped to 0!)
    coca_day10 = next(
        row for row in acct["by_sku_date"] if row["date"] == "2026-11-10" and row["sku_norm"] == "coca"
    )
    assert coca_day10["gross_sales_qty"] == pytest.approx(3.0)
    assert coca_day10["returned_qty"] == pytest.approx(5.0)
    assert coca_day10["net_sales_qty"] == pytest.approx(-2.0)
    assert coca_day10["net_revenue"] == pytest.approx(-20_000.0)

    # Full return on VNM same day -> net=0 while gross=2, returned=2
    vnm_total = acct["by_sku"]["vnm"]
    assert (vnm_total["gross_sales_qty"], vnm_total["returned_qty"], vnm_total["net_sales_qty"]) == (2.0, 2.0, 0.0)

    # Store total across period: gross=7 Coca + 2 VNM, returned=5 Coca + 2 VNM -> net=2 Coca
    assert acct["totals"]["gross_revenue"] == pytest.approx(86_000.0)
    assert acct["totals"]["return_amount"] == pytest.approx(66_000.0)
    assert acct["totals"]["net_revenue"] == pytest.approx(20_000.0)

    # Separate forecast target helper never modifies net_sales_qty and enforces non-negative forecast input
    assert build_forecast_demand_target(3.0, 5.0, policy="net_non_negative") == 0.0
    assert build_forecast_demand_target(3.0, 5.0, policy="gross") == 3.0

    # Re-merging exact same return file MUST NOT subtract the return twice!
    merged = merge_sales_datasets(
        prev_sales_bytes=csv_bytes,
        new_sales_bytes=_xlsx_bytes(
            hdrs,
            [["2026-11-10", "RT01", "COCA", "Coca-Cola", "Lon", -5, 10000, -50000, 7000, "Trả hàng"]],
        ),
        store_id=7,
        new_pos_source="excel",
        prev_pos_source="excel",
    )
    assert merged.duplicate_return_rows_skipped == 1
    assert merged.return_rows_added == 0
    assert merged.accounting["totals"]["return_amount"] == pytest.approx(66_000.0)


def test_upload_security_magic_bytes_zip_bomb_xxe_binary_csv_and_row_cap() -> None:
    # 1. Spoofed .xlsx magic bytes
    with pytest.raises(HTTPException) as exc1:
        validate_upload_file("fake.xlsx", b"not-a-zip-payload")
    assert exc1.value.status_code == 422

    # 2. Valid ZIP but missing OOXML structure
    buf_non_ooxml = io.BytesIO()
    with zipfile.ZipFile(buf_non_ooxml, "w") as zf:
        zf.writestr("hello.txt", b"hello")
    with pytest.raises(HTTPException) as exc2:
        validate_upload_file("fake_ooxml.xlsx", buf_non_ooxml.getvalue())
    assert exc2.value.status_code == 422

    # 3. ZIP bomb (compressed zeros inside xl/sheet1.xml exceeding max_uncompressed_bytes)
    buf_bomb = io.BytesIO()
    with zipfile.ZipFile(buf_bomb, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", b"<Types></Types>")
        zf.writestr("xl/workbook.xml", b"<workbook/>")
        zf.writestr("xl/worksheets/sheet1.xml", b"0" * 200_000)
    with pytest.raises(HTTPException) as exc3:
        validate_upload_file("bomb.xlsx", buf_bomb.getvalue(), max_uncompressed_bytes=50_000)
    assert exc3.value.status_code == 422

    # 4. Path traversal archive member
    buf_trav = io.BytesIO()
    with zipfile.ZipFile(buf_trav, "w") as zf:
        zf.writestr("[Content_Types].xml", b"<Types/>")
        zf.writestr("xl/workbook.xml", b"<workbook/>")
        zf.writestr("../escape.txt", b"x")
    with pytest.raises(HTTPException) as exc4:
        validate_upload_file("trav.xlsx", buf_trav.getvalue())
    assert exc4.value.status_code == 422

    # 5. XXE <!ENTITY payload
    buf_xxe = io.BytesIO()
    with zipfile.ZipFile(buf_xxe, "w") as zf:
        zf.writestr("[Content_Types].xml", b"<Types/>")
        zf.writestr("xl/workbook.xml", b'<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><workbook/>')
    with pytest.raises(HTTPException) as exc5:
        validate_upload_file("xxe.xlsx", buf_xxe.getvalue())
    assert exc5.value.status_code == 422

    # 6. Binary payload disguised as .csv
    with pytest.raises(HTTPException) as exc6:
        validate_upload_file("fake.csv", b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
    assert exc6.value.status_code == 422

    # 7. Max tabular row cap
    csv_many = ("Ngày bán,Mã hóa đơn,Mã hàng,Tên hàng,ĐVT,Số lượng,Thành tiền\n" + ("2026-11-01,HD1,A,B,Cái,1,1000\n" * 10)).encode("utf-8")
    with pytest.raises(HTTPException) as exc7:
        _read_csv_rows("many.csv", csv_many, "sales", "excel", max_tabular_rows=5)
    assert exc7.value.status_code == 422


def test_formula_injection_sanitized_across_all_exporters() -> None:
    payloads = [
        "=CMD|'/C calc'!A0",
        "  =1+1",
        "+HYPERLINK(\"http://evil.com\",\"Click\")",
        "-1+1",
        "@SUM(1,2)",
        "\t=2+2",
        "\r=3+3",
    ]
    for p in payloads:
        escaped = sanitize_spreadsheet_cell(p, preserve_numbers=True)
        assert isinstance(escaped, str) and escaped.startswith("'")

    # Negative number string allowed when numeric-preserving, escaped when strict text
    assert sanitize_spreadsheet_cell("-2", preserve_numbers=True) == "-2"
    assert sanitize_spreadsheet_cell("-2", preserve_numbers=False) == "'-2"
    assert _sanitize_row(["=1+1", -5])[0] == "'=1+1"

    # KiotViet PO Excel export
    kv_bytes = build_kiotviet_import_excel_bytes([
        {"sku": "=1+1", "product_name": "+HYPERLINK(\"x\",\"y\")", "unit": "@UNIT", "order_qty": 2, "purchase_unit_cost": 10000}
    ])
    wb_kv = openpyxl.load_workbook(io.BytesIO(kv_bytes), data_only=True)
    row_vals = [c.value for c in wb_kv.active[2]]
    wb_kv.close()
    assert str(row_vals[0]).startswith("'")
    assert str(row_vals[1]).startswith("'")
    assert str(row_vals[2]).startswith("'")

    # Simulator Excel & CSV exports
    plan_df = pd.DataFrame([{
        "sku": "=BAD_SKU",
        "product_name": "-1+1_NAME",
        "unit": "\t@U",
        "demand": 10,
        "opening_stock": 2,
        "incoming_stock": 0,
        "order_arrival": "2026-11-28",
        "pack_size": 1,
        "minimum_order_qty": 1,
        "buy_qty": 8,
        "adj_cost": 10000.0,
        "cost_source": "+COST",
        "purchase_cost": 80000.0,
        "adj_price": 15000.0,
        "revenue": 120000.0,
        "gross_profit": 40000.0,
        "unmet_qty": 0,
    }])
    opt_res = OptimizationResult(
        valid=True,
        status_label="HỢP LỆ",
        errors=[],
        solver_name="MILP",
        scenario=ScenarioParams(name="=SCEN", budget=100000.0),
        plan_df=plan_df,
        kpis={"budget": 100000.0, "purchase_cost": 80000.0, "budget_remaining": 20000.0, "revenue": 120000.0, "gross_profit": 40000.0, "fill_rate_pct": 100.0, "total_unmet": 0, "budget_compliant": True},
        constraints_satisfied=True,
        solver_status="OPTIMAL",
    )
    sim_xlsx = export_order_excel_bytes(opt_res)
    wb_sim = openpyxl.load_workbook(io.BytesIO(sim_xlsx), data_only=True)
    sku_sheet = wb_sim["Chi_tiet_SKU"]
    sim_row = [c.value for c in sku_sheet[2]]
    wb_sim.close()
    assert str(sim_row[0]).startswith("'")
    assert str(sim_row[1]).startswith("'")

    sim_csv = export_order_csv_bytes(opt_res).decode("utf-8-sig")
    assert "'=BAD_SKU" in sim_csv
    assert "'-1+1_NAME" in sim_csv

    # Normalized POS xlsx & csv helper
    inj_csv = (
        "Ngày bán,Mã hóa đơn,Mã hàng,Tên hàng,ĐVT,Số lượng,Đơn giá,Thành tiền,Giá vốn\n"
        "2026-11-10,HD1,=SKU1,+Name,Cái,1,10000,10000,7000\n"
    ).encode("utf-8-sig")
    norm_res = normalize_pos_file_with_metadata("inj.csv", inj_csv, "sales", "excel")
    csv_out = xlsx_bytes_to_sanitized_csv_bytes(norm_res.content).decode("utf-8-sig")
    assert "'=SKU1" in csv_out
    assert "'+Name" in csv_out


def test_strict_pii_allowlist_stripping_and_legacy_scanner(tmp_path: Path) -> None:
    pii_csv = (
        "Báo cáo bán hàng ngày\n"
        "Ngày bán,Mã hóa đơn,Mã hàng,Tên hàng,ĐVT,Số lượng,Thành tiền,Tên khách hàng,Số điện thoại,Địa chỉ,Email,Mã số thuế,Ghi chú\n"
        "2026-11-10,HD1,0007,Nước mắm,Chai,2,96000,Nguyễn Văn Khách,0909123456,12 Nguyễn Huệ,khach@example.com,0312345678,VIP\n"
    ).encode("utf-8-sig")

    norm = normalize_pos_file_with_metadata("pii.csv", pii_csv, "sales", "sapo")
    for pii_col in ("Tên khách hàng", "Số điện thoại", "Địa chỉ", "Email", "Mã số thuế", "Ghi chú"):
        assert pii_col in norm.dropped_columns
        assert pii_col not in norm.mapped_columns

    # Write a legacy unstripped bannered file into local storage -> scanner must catch it cleanly
    store_dir = tmp_path / "storage" / "9" / "15"
    store_dir.mkdir(parents=True, exist_ok=True)
    legacy_path = store_dir / "sales_legacy.csv"
    legacy_path.write_bytes(pii_csv)

    settings = Settings(storage_dir=tmp_path / "storage")
    findings = scan_persisted_files_for_pii(settings=settings)
    assert len(findings) == 1
    assert findings[0]["store_id"] == 9
    assert findings[0]["upload_id"] == 15
    assert "Số điện thoại" in findings[0]["pii_columns"]

    # Scrub removes all PII columns cleanly and produces zero subsequent scanner findings
    _, scrubbed_xlsx, dropped = scrub_persisted_file_pii("sales_legacy.csv", pii_csv, "sales", "sapo")
    assert "Số điện thoại" in dropped
    scrubbed_csv = xlsx_bytes_to_sanitized_csv_bytes(scrubbed_xlsx)
    legacy_path.write_bytes(scrubbed_csv)
    assert b"0909123456" not in scrubbed_csv
    assert b"khach@example.com" not in scrubbed_csv
    assert scan_persisted_files_for_pii(settings=settings) == []
