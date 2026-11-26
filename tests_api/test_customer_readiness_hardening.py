"""Real FastAPI HTTP integration tests for Customer Readiness & Production Hardening.

Tests real FastAPI serialization, contract validation, SKU override persistence,
cross-screen business-rule consistency, two-store tenant isolation, RBAC, and
AI-outage resilience without frontend mocks.
"""
from __future__ import annotations

import re

from sqlalchemy import select

from api.auth import hash_password
from api.models import Store, User


def test_orders_compare_budgets_contract_and_text_plain_rejection(
    client, uploaded_store_headers_factory
):
    headers = uploaded_store_headers_factory(
        "cr-compare@example.com", "Tiệm So Sánh Thật", full_name="Chị Mai"
    )

    # Real valid JSON object succeeds
    ok_resp = client.post(
        "/api/v1/orders/compare-budgets",
        headers=headers,
        json={"horizon_days": 7, "risk_level": "expected"},
    )
    assert ok_resp.status_code == 200, ok_resp.text
    data = ok_resp.json()
    assert len(data["tiers"]) == 4
    for tier in data["tiers"]:
        assert tier["spent_vnd"] <= tier["budget_vnd"] + 1e-3
        assert abs((tier["budget_vnd"] - tier["spent_vnd"]) - tier["remaining_vnd"]) < 1.0

    # Regression check: sending raw text/plain JSON string triggers 422 (the exact P0 bug!)
    bad_resp = client.post(
        "/api/v1/orders/compare-budgets",
        headers={**headers, "Content-Type": "text/plain"},
        content='{"horizon_days": 7, "risk_level": "expected"}',
    )
    assert bad_resp.status_code == 422


def test_morning_digest_patch_persistence_validation_and_staff_rbac(
    client, uploaded_store_headers_factory
):
    owner_headers = uploaded_store_headers_factory(
        "cr-digest@example.com", "Tiệm Bản Tin Sáng", full_name="Chị Lan"
    )

    # Update digest preference via PATCH /api/v1/store
    patch_resp = client.patch(
        "/api/v1/store",
        headers=owner_headers,
        json={"morning_digest_enabled": True, "morning_digest_hour_vn": 8},
    )
    assert patch_resp.status_code == 200, patch_resp.text
    assert patch_resp.json()["morning_digest_enabled"] is True
    assert patch_resp.json()["morning_digest_hour_vn"] == 8

    # Verify persistence on fresh GET /api/v1/store (reload simulation)
    get_resp = client.get("/api/v1/store", headers=owner_headers)
    assert get_resp.status_code == 200
    assert get_resp.json()["morning_digest_enabled"] is True
    assert get_resp.json()["morning_digest_hour_vn"] == 8

    # Reject out-of-range hour (must be 5..10)
    bad_hour = client.patch(
        "/api/v1/store",
        headers=owner_headers,
        json={"morning_digest_hour_vn": 23},
    )
    assert bad_hour.status_code == 422

    # Create a staff user in the same store and verify RBAC blocks store settings + send-test
    store_id = get_resp.json()["id"]
    with client.app.state.session_factory() as db:
        staff = User(
            identifier="cr-staff@example.com",
            password_hash=hash_password("StaffPass123!"),
            full_name="Nhân viên Kho",
            role="staff",
            store_id=store_id,
            is_active=True,
        )
        db.add(staff)
        db.commit()

    staff_login = client.post(
        "/api/v1/auth/login",
        json={"identifier": "cr-staff@example.com", "password": "StaffPass123!"},
    )
    assert staff_login.status_code == 200
    staff_headers = {"Authorization": f"Bearer {staff_login.json()['access_token']}"}

    assert (
        client.patch(
            "/api/v1/store",
            headers=staff_headers,
            json={"morning_digest_enabled": False},
        ).status_code
        == 403
    )
    assert (
        client.post("/api/v1/store/morning-digest/send-test", headers=staff_headers).status_code
        == 403
    )
    assert (
        client.patch(
            "/api/v1/store/sku-overrides",
            headers=staff_headers,
            json={"overrides": [{"sku": "SKU01", "pack_size": 6}]},
        ).status_code
        == 403
    )


def test_sku_override_pack_and_moq_affect_optimizer_and_persist_after_reload(
    client, uploaded_store_headers_factory
):
    headers = uploaded_store_headers_factory(
        "cr-pack@example.com", "Tiệm Quy Cách", full_name="Anh Tuấn"
    )

    opt_before = client.post(
        "/api/v1/orders/optimize",
        headers=headers,
        json={"horizon_days": 7, "preset_mode": "balanced"},
    )
    assert opt_before.status_code == 200, opt_before.text
    items_before = opt_before.json()["items"]
    target_item = next(it for it in items_before if not it["is_negative_margin"])
    target_sku = target_item["sku"]

    # Save custom pack_size=6, MOQ=12 via real endpoint
    override_resp = client.patch(
        "/api/v1/store/sku-overrides",
        headers=headers,
        json={
            "overrides": [
                {
                    "sku": target_sku,
                    "pack_size": 6,
                    "minimum_order_qty": 12,
                }
            ]
        },
    )
    assert override_resp.status_code == 200, override_resp.text

    # Re-optimize & check Inventory -> new pack_size & MOQ take effect immediately and persist
    opt_after = client.post(
        "/api/v1/orders/optimize",
        headers=headers,
        json={"horizon_days": 7, "preset_mode": "strong"},
    )
    assert opt_after.status_code == 200, opt_after.text
    updated = next(it for it in opt_after.json()["items"] if it["sku"] == target_sku)
    assert updated["pack_size"] == 6
    assert updated["minimum_order_qty"] == 12
    if updated["order_qty"] > 0:
        assert updated["order_qty"] % 6 == 0
        assert updated["order_qty"] >= 12

    inv_resp = client.get("/api/v1/inventory?horizon_days=7", headers=headers)
    assert inv_resp.status_code == 200
    inv_row = next(it for it in inv_resp.json()["items"] if it["sku"] == target_sku)
    assert inv_row["pack_size"] == 6
    assert inv_row["minimum_order_qty"] == 12


def test_cross_screen_business_consistency_vi_vn_decimals_and_order_history(
    client, uploaded_store_headers_factory
):
    headers = uploaded_store_headers_factory(
        "cr-consist@example.com", "Tiệm Đối Chiếu", full_name="Chị Hoa"
    )

    summary = client.get("/api/v1/dashboard/summary?horizon_days=7", headers=headers)
    inventory = client.get("/api/v1/inventory?horizon_days=7", headers=headers)
    optimize = client.post(
        "/api/v1/orders/optimize",
        headers=headers,
        json={"horizon_days": 7, "preset_mode": "balanced"},
    )
    assert summary.status_code == 200
    assert inventory.status_code == 200
    assert optimize.status_code == 200

    s_data = summary.json()
    i_data = inventory.json()
    o_data = optimize.json()

    # Cross-screen metric parity
    assert s_data["low_stock_count"] == i_data["counts"]["low"]
    assert s_data["overstock_count"] == i_data["counts"]["overstock"]
    assert abs(s_data["overstock_capital_vnd"] - i_data["overstock_capital_vnd"]) < 1.0

    # Verify vi-VN decimal comma formatting (no English dot decimals before 'ngày')
    for row in i_data["items"]:
        assert not re.search(r"\d+\.\d+\s*ngày", row["reason"]), f"Dot decimal in reason: {row['reason']}"
    for ov in s_data["overstock_items"]:
        assert not re.search(r"\d+\.\d+\s*ngày", ov["note"]), f"Dot decimal in note: {ov['note']}"

    # Confirm a real purchase order and verify GET /api/v1/orders returns 200 cleanly
    create_po = client.post(
        "/api/v1/orders",
        headers=headers,
        json={
            "horizon_days": 7,
            "preset_mode": "balanced",
            "budget_vnd": o_data["effective_budget_vnd"],
        },
    )
    assert create_po.status_code == 201, create_po.text
    po_id = create_po.json()["id"]

    list_po = client.get("/api/v1/orders", headers=headers)
    assert list_po.status_code == 200, list_po.text
    orders = list_po.json()
    assert any(po["id"] == po_id for po in orders)
    for grp in orders[0]["supplier_groups"]:
        assert "total_vnd" in grp


def test_two_store_tenant_isolation_and_cloud_ai_outage_resilience(
    client, uploaded_store_headers_factory
):
    headers_a = uploaded_store_headers_factory(
        "cr-store-a@example.com", "Siêu thị Mini A", full_name="Chủ A"
    )
    headers_b = uploaded_store_headers_factory(
        "cr-store-b@example.com", "Tạp hóa Mini B", full_name="Chủ B"
    )

    # Store A creates an order and turns on morning digest
    po_a = client.post(
        "/api/v1/orders",
        headers=headers_a,
        json={"horizon_days": 7, "preset_mode": "balanced"},
    )
    assert po_a.status_code == 201
    po_a_id = po_a.json()["id"]

    # Store B cannot view, delete, or export Store A's order
    assert client.get(f"/api/v1/orders/{po_a_id}", headers=headers_b).status_code == 404
    assert client.delete(f"/api/v1/orders/{po_a_id}", headers=headers_b).status_code == 404
    assert all(po["id"] != po_a_id for po in client.get("/api/v1/orders", headers=headers_b).json())

    # Store B's impact & digest preview stay strictly isolated
    impact_b = client.get("/api/v1/dashboard/impact?days=30", headers=headers_b)
    assert impact_b.status_code == 200
    assert impact_b.json()["orders_used_count"] == 0

    digest_b = client.get("/api/v1/store/morning-digest/preview", headers=headers_b)
    assert digest_b.status_code == 200
    assert digest_b.json()["store_name"] == "Tạp hóa Mini B"
    assert digest_b.json()["recipient_email"] == "cr-store-b@example.com"

    # Disable Cloud AI completely on Store A -> all core business endpoints + Copilot basic mode still work (200)
    disable_ai = client.patch(
        "/api/v1/store",
        headers=headers_a,
        json={"ai_cloud_enabled": False},
    )
    assert disable_ai.status_code == 200
    assert client.get("/api/v1/dashboard/summary?horizon_days=7", headers=headers_a).status_code == 200
    assert client.get("/api/v1/inventory?horizon_days=7", headers=headers_a).status_code == 200
    assert (
        client.post(
            "/api/v1/orders/optimize",
            headers=headers_a,
            json={"horizon_days": 7, "preset_mode": "balanced"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/orders/compare-budgets",
            headers=headers_a,
            json={"horizon_days": 7, "risk_level": "expected"},
        ).status_code
        == 200
    )
    ask_resp = client.post(
        "/api/v1/copilot/ask",
        headers=headers_a,
        json={"question": "Hàng nào sắp hết cần nhập gấp?", "horizon_days": 7},
    )
    assert ask_resp.status_code == 200
    assert ask_resp.json()["used_cloud_llm"] is False
    assert len(ask_resp.json()["answer_text"]) > 10
