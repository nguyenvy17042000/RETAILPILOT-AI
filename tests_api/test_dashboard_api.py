from __future__ import annotations

import io
import json
import re
from datetime import datetime, timedelta, timezone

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
    "LightGBM",
)


def _assert_no_banned_jargon(payload: object, *, check_standalone_ml: bool = False) -> None:
    text = json.dumps(payload, ensure_ascii=False)
    low = text.lower()
    for term in BANNED_JARGON:
        assert term.lower() not in low, f"Banned term {term!r} leaked in response: {text!r}"
    if check_standalone_ml:
        assert not re.search(r"\bML\b", text), f"Standalone 'ML' leaked in response: {text!r}"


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


def test_empty_store_without_upload_returns_clean_200_states(client, auth_headers_factory):
    headers = auth_headers_factory("0922000000", "Tiệm Mới Tinh", full_name="Anh Nam")

    dash = client.get("/api/v1/dashboard/summary?horizon_days=7", headers=headers)
    inv = client.get("/api/v1/inventory?horizon_days=7&status=all", headers=headers)
    fc = client.get("/api/v1/forecast?horizon_days=7", headers=headers)
    assert dash.status_code == 200, dash.text
    assert inv.status_code == 200, inv.text
    assert fc.status_code == 200, fc.text

    d_json, i_json, f_json = dash.json(), inv.json(), fc.json()
    assert d_json["is_demo_mode"] is False
    assert d_json["top_reorder_items"] == []
    assert d_json["overstock_items"] == []
    assert d_json["spend_needed_vnd"] == 0
    assert i_json["items"] == []
    assert i_json["counts"] == {"all": 0, "low": 0, "overstock": 0, "healthy": 0, "incoming": 0}
    assert f_json["projected_revenue_vnd"] == 0
    assert f_json["chart_points"] == []
    for payload in (d_json, i_json, f_json):
        _assert_no_banned_jargon(payload, check_standalone_ml=True)


def test_dashboard_and_forecast_scale_across_7_14_30_days(client, uploaded_store_headers_factory):
    headers = uploaded_store_headers_factory("0922000001", "Tiệm Horizon", full_name="Cô Ba")

    d7_resp = client.get("/api/v1/dashboard/summary?horizon_days=7", headers=headers)
    d14_resp = client.get("/api/v1/dashboard/summary?horizon_days=14", headers=headers)
    d30_resp = client.get("/api/v1/dashboard/summary?horizon_days=30", headers=headers)
    assert d7_resp.status_code == 200, d7_resp.text
    assert d14_resp.status_code == 200, d14_resp.text
    assert d30_resp.status_code == 200, d30_resp.text

    d7 = d7_resp.json()
    d14 = d14_resp.json()
    d30 = d30_resp.json()

    assert d7["store_name"] == "Tiệm Horizon"
    assert d7["owner_name"] == "Cô Ba"
    assert d7["is_demo_mode"] is False
    assert d7["horizon_days"] == 7
    assert d14["horizon_days"] == 14
    assert d30["horizon_days"] == 30
    assert d7["short_history_fallback"] is False

    assert d7["budget_vnd"] == pytest.approx(6_000_000.0)
    assert d14["budget_vnd"] == pytest.approx(12_000_000.0)
    assert d30["budget_vnd"] == pytest.approx(25_714_000.0)

    assert d7["spend_needed_vnd"] > 0
    assert d7["spend_needed_vnd"] <= d7["budget_vnd"]
    assert d7["recommended_full_spend_vnd"] >= d7["spend_needed_vnd"]
    assert d30["recommended_full_spend_vnd"] > d14["recommended_full_spend_vnd"] > d7["recommended_full_spend_vnd"]

    assert d7["low_stock_count"] >= 1
    assert d7["overstock_count"] >= 1
    assert d7["overstock_capital_vnd"] > 0

    assert d7["projected_revenue_vnd"] > 0
    assert d14["projected_revenue_vnd"] == pytest.approx(d7["projected_revenue_vnd"] * 2.0, rel=1e-3)
    assert d30["projected_revenue_vnd"] > d7["projected_revenue_vnd"] * 3.0
    assert d30["projected_revenue_vnd"] == pytest.approx(d7["projected_revenue_vnd"] * (30.0 / 7.0), rel=1e-3)

    assert 1 <= len(d7["top_reorder_items"]) <= 8
    for item in d7["top_reorder_items"]:
        assert {
            "sku",
            "product_name",
            "unit",
            "supplier",
            "reason",
            "order_qty",
            "subtotal_vnd",
            "urgent",
            "days_of_cover",
            "pack_size",
        }.issubset(item.keys())
        assert item["order_qty"] > 0
        assert item["subtotal_vnd"] > 0
        assert item["pack_size"] >= 1

    assert 1 <= len(d7["overstock_items"]) <= 6
    for ov in d7["overstock_items"]:
        assert {
            "sku",
            "product_name",
            "unit",
            "opening_stock",
            "days_of_cover",
            "capital_vnd",
            "note",
        }.issubset(ov.keys())
        assert ov["days_of_cover"] > 45
        assert ov["capital_vnd"] > 0
        assert ov["note"]

    # Forecast scaling and structure across 7, 14, 30 days
    f7_resp = client.get("/api/v1/forecast?horizon_days=7", headers=headers)
    f14_resp = client.get("/api/v1/forecast?horizon_days=14", headers=headers)
    f30_resp = client.get("/api/v1/forecast?horizon_days=30", headers=headers)
    assert f7_resp.status_code == 200, f7_resp.text
    assert f14_resp.status_code == 200, f14_resp.text
    assert f30_resp.status_code == 200, f30_resp.text

    f7, f14, f30 = f7_resp.json(), f14_resp.json(), f30_resp.json()
    assert f7["horizon_days"] == 7 and f14["horizon_days"] == 14 and f30["horizon_days"] == 30
    assert f7["projected_revenue_vnd"] == pytest.approx(d7["projected_revenue_vnd"])
    assert f14["projected_revenue_vnd"] == pytest.approx(d14["projected_revenue_vnd"])
    assert f30["projected_revenue_vnd"] == pytest.approx(d30["projected_revenue_vnd"])
    assert f30["projected_units"] > f14["projected_units"] > f7["projected_units"] > 0

    kinds = [pt["kind"] for pt in f7["chart_points"]]
    assert "actual" in kinds and "forecast" in kinds
    assert all(pt["revenue_vnd"] >= 0 and pt["label"] for pt in f7["chart_points"])
    assert len(f7["fast_movers"]) >= 1
    assert len(f7["slowing_items"]) >= 1
    assert any("Omo" in s["product_name"] or "Tiger" in s["product_name"] for s in f7["slowing_items"])

    rel = f7["reliability"]
    assert rel["complete_months"] == 8
    assert rel["short_history_fallback"] is False
    assert rel["method_label"] and rel["note"]

    # Omitting horizon_days falls back to store.default_horizon_days
    patch_resp = client.patch("/api/v1/store", headers=headers, json={"default_horizon_days": 14})
    assert patch_resp.status_code == 200
    default_dash = client.get("/api/v1/dashboard/summary", headers=headers)
    default_inv = client.get("/api/v1/inventory", headers=headers)
    default_fc = client.get("/api/v1/forecast", headers=headers)
    assert default_dash.status_code == 200
    assert default_inv.status_code == 200
    assert default_fc.status_code == 200
    assert default_dash.json()["horizon_days"] == 14
    assert default_inv.json()["horizon_days"] == 14
    assert default_fc.json()["horizon_days"] == 14

    for payload in (d7, d14, d30, f7, f14, f30):
        _assert_no_banned_jargon(payload, check_standalone_ml=True)


def test_inventory_status_filters_search_and_supplier_filter(client, uploaded_store_headers_factory):
    headers = uploaded_store_headers_factory("0922000002", "Tiệm Kho")

    all_resp = client.get("/api/v1/inventory?horizon_days=7&status=all", headers=headers)
    assert all_resp.status_code == 200, all_resp.text
    inv_all = all_resp.json()

    counts = inv_all["counts"]
    assert counts["all"] == counts["low"] + counts["overstock"] + counts["healthy"]
    assert len(inv_all["items"]) == counts["all"]
    assert counts["low"] >= 1
    assert counts["overstock"] >= 2
    assert {"NPP Ánh Dương", "NPP Sữa Minh", "Đại lý Nước 24h"}.issubset(set(inv_all["suppliers"]))

    required_fields = {
        "sku",
        "product_name",
        "unit",
        "supplier",
        "status",
        "opening_stock",
        "incoming_stock",
        "days_of_cover",
        "capital_vnd",
        "purchase_unit_cost",
        "ref_price",
        "pack_size",
        "minimum_order_qty",
        "scaled_demand",
        "reason",
    }
    for item in inv_all["items"]:
        assert required_fields.issubset(item.keys())

    # Status filters
    low_resp = client.get("/api/v1/inventory?horizon_days=7&status=low", headers=headers)
    assert low_resp.status_code == 200
    inv_low = low_resp.json()
    assert len(inv_low["items"]) == counts["low"]
    assert all(it["status"] == "low" and it["days_of_cover"] < 5 for it in inv_low["items"])

    over_resp = client.get("/api/v1/inventory?horizon_days=7&status=overstock", headers=headers)
    assert over_resp.status_code == 200
    inv_over = over_resp.json()
    assert len(inv_over["items"]) == counts["overstock"]
    assert all(it["status"] == "overstock" and it["days_of_cover"] > 45 and it["opening_stock"] > 0 for it in inv_over["items"])
    over_names = {it["product_name"] for it in inv_over["items"]}
    assert "Bột giặt Omo 800g" in over_names
    assert "Bia Tiger thùng 24 lon 330ml" in over_names

    healthy_resp = client.get("/api/v1/inventory?horizon_days=7&status=healthy", headers=headers)
    assert healthy_resp.status_code == 200
    inv_healthy = healthy_resp.json()
    assert len(inv_healthy["items"]) == counts["healthy"]
    assert all(it["status"] == "healthy" for it in inv_healthy["items"])

    # Search filter q=
    q_resp = client.get("/api/v1/inventory?horizon_days=7&status=all&q=gi%E1%BA%B7t+omo", headers=headers)
    assert q_resp.status_code == 200
    q_items = q_resp.json()["items"]
    assert len(q_items) == 1
    assert q_items[0]["sku"] == "TH-HM03"
    assert q_resp.json()["counts"] == counts

    # Supplier filter supplier=
    sup_resp = client.get("/api/v1/inventory?horizon_days=7&status=all&supplier=NPP+S%E1%BB%AFa+Minh", headers=headers)
    assert sup_resp.status_code == 200
    sup_body = sup_resp.json()
    assert len(sup_body["items"]) >= 2
    assert all(it["supplier"] == "NPP Sữa Minh" for it in sup_body["items"])
    assert sup_body["counts"] == counts

    _assert_no_banned_jargon(inv_all, check_standalone_ml=True)


def test_expired_store_can_still_read_dashboard_inventory_and_forecast(
    client, db_session, uploaded_store_headers_factory
):
    from api.models import Subscription

    headers = uploaded_store_headers_factory("0922000003", "Tiệm Hết Hạn Đọc")
    store_id = client.get("/api/v1/store", headers=headers).json()["id"]

    sub = db_session.query(Subscription).filter(Subscription.store_id == store_id).one()
    sub.trial_ends_at = datetime.now(timezone.utc) - timedelta(days=2)
    db_session.commit()

    sub_resp = client.get("/api/v1/subscription", headers=headers)
    assert sub_resp.status_code == 200
    assert sub_resp.json()["status"] == "expired"

    # Expired store MUST still get 200 on read-only dashboard, inventory, and forecast endpoints
    dash_resp = client.get("/api/v1/dashboard/summary?horizon_days=7", headers=headers)
    inv_resp = client.get("/api/v1/inventory?horizon_days=7&status=all", headers=headers)
    fc_resp = client.get("/api/v1/forecast?horizon_days=7", headers=headers)

    assert dash_resp.status_code == 200, dash_resp.text
    assert inv_resp.status_code == 200, inv_resp.text
    assert fc_resp.status_code == 200, fc_resp.text
    assert dash_resp.json()["low_stock_count"] >= 1
    assert inv_resp.json()["counts"]["all"] >= 10
    assert fc_resp.json()["projected_revenue_vnd"] > 0

    # Unauthenticated requests must still return 401
    client.cookies.clear()
    assert client.get("/api/v1/dashboard/summary?horizon_days=7").status_code == 401
    assert client.get("/api/v1/inventory?horizon_days=7").status_code == 401
    assert client.get("/api/v1/forecast?horizon_days=7").status_code == 401


def test_invalid_horizon_days_returns_422(client, auth_headers_factory):
    headers = auth_headers_factory("0922000004", "Tiệm Validation")

    for bad_horizon in ("10", "0", "99", "abc"):
        assert client.get(f"/api/v1/dashboard/summary?horizon_days={bad_horizon}", headers=headers).status_code == 422
        assert client.get(f"/api/v1/inventory?horizon_days={bad_horizon}", headers=headers).status_code == 422
        assert client.get(f"/api/v1/forecast?horizon_days={bad_horizon}", headers=headers).status_code == 422

    assert client.get("/api/v1/inventory?horizon_days=7&status=unknown", headers=headers).status_code == 422


def test_short_history_upload_and_sku_overrides_reflect_cleanly(client, db_session, auth_headers_factory):
    from api.models import StoreSkuOverride

    headers = auth_headers_factory("0922000005", "Tiệm Ngắn Ngày")
    store_id = client.get("/api/v1/store", headers=headers).json()["id"]

    short_sales = _xlsx_bytes(
        ["Ngày giao dịch", "Số hóa đơn", "Mã hàng", "Tên hàng", "ĐVT", "Số lượng", "Đơn giá", "Thành tiền", "Giá vốn"],
        [
            ["2026-11-01", "HD01", "SP01", "Nước suối", "Thùng", 14, 100000, 1400000, 80000],
            ["2026-11-14", "HD02", "SP01", "Nước suối", "Thùng", 14, 100000, 1400000, 80000],
            ["2026-11-10", "HD03", "SP02", "Bánh quy", "Hộp", 7, 50000, 350000, 38000],
        ],
    )
    short_stock = _xlsx_bytes(
        ["Mã hàng", "ĐVT", "Tồn kho", "Ngày chốt tồn"],
        [
            ["SP01", "Thùng", 4, "2026-11-15"],
            ["SP02", "Hộp", 200, "2026-11-15"],
        ],
    )
    up = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        data={"pos_source": "excel"},
        files={
            "sales_file": ("short_sales.xlsx", short_sales, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            "stock_file": ("short_stock.xlsx", short_stock, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        },
    )
    assert up.status_code == 200, up.text
    assert up.json()["short_history_fallback"] is True

    # Apply a tenant SKU override on SP01
    db_session.add(
        StoreSkuOverride(
            store_id=store_id,
            sku="SP01",
            supplier_name="NPP Riêng Miền Nam",
            purchase_unit_cost=78000.0,
            pack_size=2,
            minimum_order_qty=4,
        )
    )
    db_session.commit()

    dash_resp = client.get("/api/v1/dashboard/summary?horizon_days=7", headers=headers)
    inv_resp = client.get("/api/v1/inventory?horizon_days=7&status=all", headers=headers)
    fc_resp = client.get("/api/v1/forecast?horizon_days=7", headers=headers)
    assert dash_resp.status_code == 200, dash_resp.text
    assert inv_resp.status_code == 200, inv_resp.text
    assert fc_resp.status_code == 200, fc_resp.text
    dash = dash_resp.json()
    inv = inv_resp.json()
    fc = fc_resp.json()

    assert dash["is_demo_mode"] is False
    assert dash["short_history_fallback"] is True
    assert fc["reliability"]["complete_months"] == 0
    assert fc["reliability"]["short_history_fallback"] is True

    sp01 = next(it for it in inv["items"] if it["sku"] == "SP01")
    assert sp01["supplier"] == "NPP Riêng Miền Nam"
    assert sp01["purchase_unit_cost"] == pytest.approx(78000.0)
    assert sp01["pack_size"] == 2
    assert sp01["minimum_order_qty"] == 4

    # Cross-tenant isolation: another brand-new store starts cleanly empty without SP01 override
    other_headers = auth_headers_factory("0922000006", "Tiệm Khác")
    other_dash = client.get("/api/v1/dashboard/summary?horizon_days=7", headers=other_headers).json()
    other_inv = client.get("/api/v1/inventory?horizon_days=7&status=all", headers=other_headers).json()
    assert other_dash["is_demo_mode"] is False
    assert other_dash["store_name"] == "Tiệm Khác"
    assert other_inv["items"] == []

    for payload in (dash, inv, fc):
        _assert_no_banned_jargon(payload, check_standalone_ml=True)
