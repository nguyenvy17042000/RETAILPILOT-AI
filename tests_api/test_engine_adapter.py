from __future__ import annotations

import io
import json
import math
from pathlib import Path

import openpyxl
import pytest


BANNED_JARGON = (
    "OR-Tools",
    "MIP",
    "Safe Greedy",
    "walk-forward",
    "WAPE",
    "MAPE",
    "P90",
    "FIFO",
    "PurchaseContext",
    "ở sidebar",
)


def _xlsx_bytes(headers: list[str], rows: list[list], sheet_name: str = "Sheet1") -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet_name
    ws.append(headers)
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def _assert_no_banned_jargon(texts: list[str]) -> None:
    for text in texts:
        low = text.lower()
        for banned in BANNED_JARGON:
            assert banned.lower() not in low, f"Banned term {banned!r} leaked in: {text!r}"


def _load_standalone_grocery_files() -> dict[str, tuple[str, bytes]]:
    workspace_root = Path(__file__).resolve().parents[2]
    demo_dir = workspace_root / "outputs" / "retailpilot-tap-hoa-kiotviet-demo"
    p1 = demo_dir / "01_hoa_don_chi_tiet.xlsx"
    p2 = demo_dir / "02_danh_sach_hang_hoa_ton_kho.xlsx"
    p3 = demo_dir / "03_dieu_kien_nhap_hang.xlsx"
    return {
        "sales": (p1.name, p1.read_bytes()),
        "stock": (p2.name, p2.read_bytes()),
        "terms": (p3.name, p3.read_bytes()),
    }


def test_standalone_grocery_kiotviet_files_run_through_real_src_pipeline():
    from api.services.engine_adapter import run_upload_analysis, scale_horizon_items

    files = _load_standalone_grocery_files()

    assert set(files.keys()) == {"sales", "stock", "terms"}
    assert files["sales"][0] == "01_hoa_don_chi_tiet.xlsx"
    assert files["stock"][0] == "02_danh_sach_hang_hoa_ton_kho.xlsx"
    assert files["terms"][0] == "03_dieu_kien_nhap_hang.xlsx"

    bundle = run_upload_analysis(files["sales"], files["stock"], files["terms"])
    assert bundle.status == "ready"
    assert len(bundle.ready_skus) == 39
    assert bundle.has_terms_file is True
    assert bundle.inventory_confirmed is True
    assert bundle.purchase_terms_confirmed is True
    assert bundle.short_history_fallback is False
    assert bundle.branch == "Tạp hóa Minh Tâm - Cơ sở chính"

    # Snapshot must be strictly JSON-serializable without NaN/Inf
    expected_keys = {
        "overview",
        "monthly_summary",
        "sku_summary",
        "forecast",
        "stock_and_terms",
        "short_history_fallback",
        "sales_through",
        "stock_date",
        "branch",
        "inventory_confirmed",
        "purchase_terms_confirmed",
        "warnings",
    }
    assert expected_keys.issubset(bundle.snapshot_dict.keys())
    serialized = json.dumps(bundle.snapshot_dict, allow_nan=False, ensure_ascii=False)
    assert len(serialized) > 100

    # Tier A ML + Tier B/C should both exercise cleanly through src/forecasting.py
    fc = bundle.snapshot_dict["forecast"]
    assert fc["ml_available"] is True
    assert len(fc["complete_months"]) == 8
    assert len(fc["sku_forecasts"]) >= 30

    items_7d, meta = scale_horizon_items(bundle.snapshot_dict, horizon_days=7)
    assert len(items_7d) == len(bundle.ready_skus)
    suppliers = {m["supplier"] for m in meta.values()}
    assert {
        "NPP Ánh Dương",
        "NPP Sữa Minh",
        "Đại lý Nước 24h",
        "NPP Hóa Mỹ Phẩm Gia Đình",
        "NPP Thực Phẩm Tươi An Khang",
    }.issubset(suppliers)

    low_items = [m for m in meta.values() if m["days_of_cover"] < 5]
    over_items = [m for m in meta.values() if m["days_of_cover"] > 45]
    assert len(low_items) >= 10
    assert len(over_items) >= 5
    assert any("Omo" in m["product_name"] or "Tiger" in m["product_name"] for m in over_items)
    assert all(m["capital_vnd"] > 0 for m in over_items)
    assert meta["TH-SU04"]["reason"]

    _assert_no_banned_jargon([serialized])
    _assert_no_banned_jargon(bundle.warnings)
    _assert_no_banned_jargon([m["reason"] for m in meta.values()])


def test_two_file_upload_without_terms_synthesizes_defaults():
    from api.services.engine_adapter import run_upload_analysis, scale_horizon_items

    files = _load_standalone_grocery_files()
    bundle = run_upload_analysis(files["sales"], files["stock"], terms_file=None)
    assert bundle.status == "ready"
    assert bundle.has_terms_file is False
    assert bundle.purchase_terms_confirmed is False
    assert bundle.inventory_confirmed is True
    assert len(bundle.ready_skus) == 39

    items, meta = scale_horizon_items(bundle.snapshot_dict, horizon_days=7)
    assert len(items) == len(bundle.ready_skus)
    assert all(m["supplier"] == "Nhà cung cấp chung" for m in meta.values())
    assert all(it.pack_size == 1 and it.minimum_order_qty == 1 for it in items)
    assert all(it.purchase_unit_cost is not None and it.purchase_unit_cost > 0 for it in items)

    # Also verify 2-file upload when sales lacks unit_cost column (synthesizes 0.75 * avg_unit_price)
    no_cost_sales = (
        "sales_nocost.xlsx",
        _xlsx_bytes(
            ["Ngày giao dịch", "Số hóa đơn", "Mã hàng", "Tên hàng", "ĐVT", "Số lượng", "Đơn giá", "Thành tiền"],
            [
                ["2026-10-05", "HD1", "SP01", "Mì gói", "Thùng", 10, 100000, 1000000],
                ["2026-10-20", "HD2", "SP01", "Mì gói", "Thùng", 20, 100000, 2000000],
            ],
        ),
    )
    no_cost_stock = (
        "stock_nocost.xlsx",
        _xlsx_bytes(
            ["Mã hàng", "ĐVT", "Tồn kho", "Ngày chốt tồn"],
            [["SP01", "Thùng", 2, "2026-10-21"]],
        ),
    )
    nc_bundle = run_upload_analysis(no_cost_sales, no_cost_stock, terms_file=None)
    assert nc_bundle.status == "ready"
    nc_items, nc_meta = scale_horizon_items(nc_bundle.snapshot_dict, horizon_days=7)
    assert len(nc_items) == 1
    assert nc_items[0].ref_cost == pytest.approx(75000.0)
    assert nc_items[0].purchase_unit_cost == pytest.approx(75000.0)
    assert nc_meta["SP01"]["supplier"] == "Nhà cung cấp chung"


def test_short_history_under_one_month_uses_daily_rate_fallback():
    from api.services.engine_adapter import run_upload_analysis, scale_horizon_items

    short_sales = (
        "short_sales.xlsx",
        _xlsx_bytes(
            ["Ngày giao dịch", "Số hóa đơn", "Mã hàng", "Tên hàng", "ĐVT", "Số lượng", "Đơn giá", "Thành tiền", "Giá vốn"],
            [
                ["2026-11-01", "HD01", "SP01", "Nước suối", "Thùng", 14, 100000, 1400000, 80000],
                ["2026-11-14", "HD02", "SP01", "Nước suối", "Thùng", 14, 100000, 1400000, 80000],
                ["2026-11-10", "HD03", "SP02", "Bánh quy", "Hộp", 7, 50000, 350000, 38000],
            ],
        ),
    )
    short_stock = (
        "short_stock.xlsx",
        _xlsx_bytes(
            ["Mã hàng", "ĐVT", "Tồn kho", "Ngày chốt tồn"],
            [
                ["SP01", "Thùng", 4, "2026-11-15"],
                ["SP02", "Hộp", 2, "2026-11-15"],
            ],
        ),
    )

    bundle = run_upload_analysis(short_sales, short_stock, terms_file=None)
    assert bundle.status == "ready"
    assert bundle.short_history_fallback is True
    assert "Ước tính nhanh từ dữ liệu ngắn ngày (chưa đủ 1 tháng hóa đơn)." in bundle.warnings

    items_7d, meta_7d = scale_horizon_items(bundle.snapshot_dict, horizon_days=7)
    by_sku = {it.sku: it for it in items_7d}
    # SP01: 28 units over 14 days = 2/day -> monthly = 60 -> 7 days = 14
    assert meta_7d["SP01"]["monthly_demand"] == pytest.approx(60.0)
    assert by_sku["SP01"].base_demand == 14
    assert meta_7d["SP01"]["days_of_cover"] == 2.0
    # SP02: 7 units over store window 14 days = 0.5/day -> monthly = 15 -> 7 days = 3.5 -> ceil 4
    assert meta_7d["SP02"]["monthly_demand"] == pytest.approx(15.0)
    assert by_sku["SP02"].base_demand == 4
    _assert_no_banned_jargon(bundle.warnings)
    _assert_no_banned_jargon([m["reason"] for m in meta_7d.values()])


def test_partial_bad_rows_and_stock_date_drift_keep_valid_skus_ready():
    from api.services.engine_adapter import run_upload_analysis, scale_horizon_items

    files = _load_standalone_grocery_files()
    wb = openpyxl.load_workbook(io.BytesIO(files["stock"][1]), data_only=True)
    ws = wb.active
    headers = [cell.value for cell in ws[1]]
    sku_idx = headers.index("Mã hàng")
    unit_idx = headers.index("ĐVT")
    stock_idx = headers.index("Tồn kho")
    date_idx = headers.index("Ngày chốt tồn")

    new_rows = []
    for r_i, row in enumerate(ws.iter_rows(min_row=2, values_only=True)):
        vals = list(row)
        # Shift stock_date to 4 days after sales_through (2026-10-31 -> 2026-11-04)
        vals[date_idx] = "2026-11-04"
        if r_i == 0:
            vals[unit_idx] = "SaiĐVT"  # Mismatched unit
        elif r_i == 1:
            vals[stock_idx] = -5  # Invalid negative stock
        new_rows.append(vals)
    wb.close()

    drifted_partial_stock = ("drifted_stock.xlsx", _xlsx_bytes(headers, new_rows))
    bundle = run_upload_analysis(files["sales"], drifted_partial_stock, terms_file=None)

    assert bundle.status == "ready"
    assert bundle.inventory_confirmed is False
    assert len(bundle.ready_skus) >= 6
    assert len(bundle.reconciliation_issues) >= 2
    assert any(
        "Ngày chốt tồn lệch 4 ngày so với ngày bán gần nhất — bạn nhớ kiểm tra lại số tồn thực tế." in w
        for w in bundle.warnings
    )

    items, meta = scale_horizon_items(bundle.snapshot_dict, horizon_days=7)
    assert len(items) == len(bundle.ready_skus)
    assert any(m["opening_stock"] > 0 for m in meta.values())
    _assert_no_banned_jargon(bundle.warnings)

    # If 0 SKUs remain valid (e.g. branch mismatch), status must be needs_fix
    bad_branch_stock = (
        "bad_branch.xlsx",
        _xlsx_bytes(
            ["Mã hàng", "ĐVT", "Tồn kho", "Ngày chốt tồn", "Chi nhánh"],
            [["HH001", "Thùng", 5, "2026-11-01", "Chi nhánh Khác"]],
        ),
    )
    bad_bundle = run_upload_analysis(files["sales"], bad_branch_stock, terms_file=None)
    assert bad_bundle.status == "needs_fix"
    assert bad_bundle.ready_skus == []


def test_sku_overrides_and_horizon_7_14_30_scaling():
    from api.services.engine_adapter import run_upload_analysis, scale_horizon_items
    from src.optimizer import ScenarioParams, solve_ortools_mip

    files = _load_standalone_grocery_files()
    bundle = run_upload_analysis(files["sales"], files["stock"], terms_file=None)

    with pytest.raises(ValueError):
        scale_horizon_items(bundle.snapshot_dict, horizon_days=10)
    with pytest.raises(ValueError):
        scale_horizon_items(bundle.snapshot_dict, horizon_days=7, risk_level="invalid")

    items_exp, meta_exp = scale_horizon_items(bundle.snapshot_dict, horizon_days=7, risk_level="expected")
    items_bal, meta_bal = scale_horizon_items(bundle.snapshot_dict, horizon_days=7, risk_level="balanced")
    assert [it.base_demand for it in items_exp] == [it.base_demand for it in items_bal]
    assert meta_exp == meta_bal

    items_14, meta_14 = scale_horizon_items(bundle.snapshot_dict, horizon_days=14)
    items_30, meta_30 = scale_horizon_items(bundle.snapshot_dict, horizon_days=30)

    map_7 = {it.sku: it for it in items_exp}
    map_14 = {it.sku: it for it in items_14}
    map_30 = {it.sku: it for it in items_30}
    for sku in bundle.ready_skus:
        m_dem = meta_exp[sku]["monthly_demand"]
        assert map_7[sku].base_demand == (int(math.ceil(round(m_dem * 7 / 30.0, 6))) if m_dem > 0 else 0)
        assert map_14[sku].base_demand == (int(math.ceil(round(m_dem * 14 / 30.0, 6))) if m_dem > 0 else 0)
        assert map_30[sku].base_demand == (int(math.ceil(round(m_dem * 30 / 30.0, 6))) if m_dem > 0 else 0)
        assert map_7[sku].base_demand <= map_14[sku].base_demand <= map_30[sku].base_demand

    target_sku = bundle.ready_skus[0]
    overrides = {
        target_sku: {
            "supplier_name": "NPP Mới Riêng",
            "purchase_unit_cost": 88000.0,
            "pack_size": 2,
            "minimum_order_qty": 4,
        }
    }
    ov_items, ov_meta = scale_horizon_items(bundle.snapshot_dict, horizon_days=7, sku_overrides=overrides)
    ov_item = next(it for it in ov_items if it.sku == target_sku)
    assert ov_item.purchase_unit_cost == 88000.0
    assert ov_item.pack_size == 2
    assert ov_item.minimum_order_qty == 4
    assert ov_meta[target_sku]["supplier"] == "NPP Mới Riêng"
    assert ov_meta[target_sku]["purchase_unit_cost"] == 88000.0
    assert ov_meta[target_sku]["pack_size"] == 2
    assert ov_meta[target_sku]["minimum_order_qty"] == 4

    opt_res = solve_ortools_mip(ov_items, ScenarioParams(name="Test", budget=10_000_000), time_limit_ms=1500)
    assert opt_res.valid is True


def test_real_kiotviet_demo_three_files_succeeds():
    from api.services.engine_adapter import run_upload_analysis, scale_horizon_items

    workspace_root = Path(__file__).resolve().parents[2]
    demo_dir = workspace_root / "outputs" / "retailpilot-kiotviet-demo-chuan"
    p1 = next(demo_dir.glob("01_*.xlsx"))
    p2 = next(demo_dir.glob("02_*.xlsx"))
    p3 = next(demo_dir.glob("03_*.xlsx"))

    bundle = run_upload_analysis(
        (p1.name, p1.read_bytes()),
        (p2.name, p2.read_bytes()),
        (p3.name, p3.read_bytes()),
    )
    assert bundle.status == "ready"
    assert len(bundle.ready_skus) > 500
    assert bundle.has_terms_file is True
    assert bundle.inventory_confirmed is True
    assert bundle.purchase_terms_confirmed is True
    assert bundle.short_history_fallback is False

    items_7d, meta_7d = scale_horizon_items(bundle.snapshot_dict, horizon_days=7)
    assert len(items_7d) > 500
    assert len(meta_7d) == len(items_7d)
    json.dumps(bundle.snapshot_dict, allow_nan=False, ensure_ascii=False)
    _assert_no_banned_jargon(bundle.warnings)
    _assert_no_banned_jargon([m["reason"] for m in meta_7d.values()])
