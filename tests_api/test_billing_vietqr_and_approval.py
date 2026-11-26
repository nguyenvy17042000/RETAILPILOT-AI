from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from api.config import Settings
from api.main import create_app


def _make_client(tmp_path: Path, db_name: str = "billing_flow.db") -> tuple[TestClient, Any]:
    storage_dir = tmp_path / "storage"
    storage_dir.mkdir(parents=True, exist_ok=True)
    settings = Settings(
        database_url=f"sqlite:///{(tmp_path / db_name).as_posix()}",
        jwt_secret="test-jwt-secret-key-at-least-32-bytes-long",
        admin_api_key="test-admin-secret-key",
        admin_email="admin@retailpilot.vn",
        admin_password="AdminPassword123!",
        vietqr_bank_name="MB Bank",
        vietqr_account_no="0987654321",
        vietqr_account_name="RETAILPILOT AI",
        price_monthly_vnd=199_000,
        price_yearly_vnd=1_990_000,
        storage_dir=storage_dir,
    )
    app = create_app(settings)
    return TestClient(app), app


def _login_admin(client: TestClient) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"identifier": "admin@retailpilot.vn", "password": "AdminPassword123!"},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _register_owner(client: TestClient, identifier: str = "buyer@example.com") -> tuple[dict[str, str], dict[str, Any]]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "identifier": identifier,
            "password": "Password123!",
            "full_name": "Chị Lan",
            "store_name": "Tạp hóa Cô Lan",
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body


def test_emvco_vietqr_crc_and_payload_generation_offline() -> None:
    from api.services.vietqr_service import (
        build_vietqr_emv_payload,
        crc16_ccitt_false,
        render_qr_svg_data_uri,
        resolve_bank_bin,
    )

    # Standard ISO/IEC 13239 CRC-16/CCITT-FALSE check vector
    assert crc16_ccitt_false(b"123456789") == 0x29B1
    assert resolve_bank_bin("MB Bank") == "970422"
    assert resolve_bank_bin("Vietcombank") == "970436"
    assert resolve_bank_bin("Custom Bank", explicit_bin="970407") == "970407"

    payload = build_vietqr_emv_payload(
        bank_bin="970422",
        account_no="0987654321",
        amount_vnd=199_000,
        description="RETAILPILOT buyer@example.com",
    )
    assert payload.startswith("000201010212")
    assert "A000000727" in payload
    assert "970422" in payload
    assert "0987654321" in payload
    assert "QRIBFTTA" in payload
    assert "5303704" in payload
    assert "5406199000" in payload
    assert "5802VN" in payload
    assert "6304" in payload
    # Validate CRC matches last 4 hex chars
    body_for_crc = payload[:-4].encode("utf-8")
    assert payload[-4:] == f"{crc16_ccitt_false(body_for_crc):04X}"

    svg_uri = render_qr_svg_data_uri(payload)
    assert svg_uri.startswith("data:image/svg+xml;base64,")


def test_subscription_vietqr_endpoint_returns_offline_svg_and_emv_payload(tmp_path: Path) -> None:
    client, app = _make_client(tmp_path, "vietqr_endpoint.db")
    try:
        owner_headers, _ = _register_owner(client, identifier="qrshop@example.com")

        r_month = client.get("/api/v1/subscription/vietqr?plan_code=starter_monthly", headers=owner_headers)
        assert r_month.status_code == 200, r_month.text
        m_body = r_month.json()
        assert m_body["plan_code"] == "starter_monthly"
        assert m_body["amount_vnd"] == 199_000
        assert m_body["bank_bin"] == "970422"
        assert m_body["account_no"] == "0987654321"
        assert m_body["transfer_content"] == "RETAILPILOT qrshop@example.com"
        assert "5406199000" in m_body["emv_payload"]
        assert m_body["qr_svg_data_uri"].startswith("data:image/svg+xml;base64,")

        r_year = client.get("/api/v1/subscription/vietqr?plan_code=starter_yearly", headers=owner_headers)
        assert r_year.status_code == 200, r_year.text
        assert r_year.json()["amount_vnd"] == 1_990_000
        assert "54071990000" in r_year.json()["emv_payload"]
    finally:
        client.close()
        app.state.engine.dispose()


def test_manual_admin_approval_records_revenue_customer_receipt_and_supports_free_toggle_and_reject(
    tmp_path: Path,
) -> None:
    client, app = _make_client(tmp_path, "manual_approve_reject.db")
    try:
        admin_headers = _login_admin(client)
        owner_headers, owner_data = _register_owner(client, identifier="manualbuyer@example.com")
        store_id = owner_data["store"]["id"]

        # 1. Customer submits upgrade request
        req_resp = client.post(
            "/api/v1/subscription/upgrade-request",
            headers=owner_headers,
            json={"plan_code": "starter_monthly", "note": "Chuyển MB Bank 199k lúc 09:00"},
        )
        assert req_resp.status_code == 200, req_resp.text
        assert req_resp.json()["upgrade_request_note"]

        # 2. Admin rejects the upgrade request with reason -> pending cleared, rejection surfaced to customer
        rej_resp = client.post(
            f"/api/v1/admin/subscriptions/{store_id}/reject-upgrade",
            headers=admin_headers,
            json={"reason": "Chưa thấy tiền vào tài khoản MB Bank"},
        )
        assert rej_resp.status_code == 200, rej_resp.text
        rej_body = rej_resp.json()
        assert rej_body["upgrade_request_note"] is None
        assert rej_body["upgrade_rejected_reason"] == "Chưa thấy tiền vào tài khoản MB Bank"
        assert rej_body["upgrade_rejected_at"] is not None

        # Customer sees rejection reason on /subscription
        sub_after_rej = client.get("/api/v1/subscription", headers=owner_headers).json()
        assert sub_after_rej["upgrade_rejected_reason"] == "Chưa thấy tiền vào tài khoản MB Bank"

        # 3. Customer re-submits upgrade request -> clears previous rejection reason
        resubmit = client.post(
            "/api/v1/subscription/upgrade-request",
            headers=owner_headers,
            json={"plan_code": "starter_monthly", "note": "Đã chuyển lại 199k mã GD 888999"},
        )
        assert resubmit.status_code == 200, resubmit.text
        assert resubmit.json()["upgrade_rejected_reason"] is None

        # 4. Admin manually approves Monthly plan -> auto-records 199,000 VND PaymentTransaction
        approve = client.post(
            f"/api/v1/admin/subscriptions/{store_id}/activate",
            headers=admin_headers,
            json={"plan_code": "starter_monthly"},
        )
        assert approve.status_code == 200, approve.text
        assert approve.json()["status"] == "active"

        # Admin revenue & transactions ledger updated
        txs = client.get("/api/v1/admin/transactions", headers=admin_headers).json()
        assert txs["total_revenue_vnd"] == 199_000
        assert txs["revenue_this_month_vnd"] == 199_000
        assert len(txs["transactions"]) == 1
        assert txs["transactions"][0]["provider"] == "manual_admin"
        assert txs["transactions"][0]["amount_vnd"] == 199_000

        # Customer payment history shows the receipt
        cust_payments = client.get("/api/v1/subscription/payments", headers=owner_headers).json()
        assert len(cust_payments) == 1
        assert cust_payments[0]["amount_vnd"] == 199_000
        assert cust_payments[0]["plan_code"] == "starter_monthly"

        # 5. Admin grants VIP -> does NOT add revenue by default
        vip_resp = client.post(
            f"/api/v1/admin/subscriptions/{store_id}/activate",
            headers=admin_headers,
            json={"plan_code": "vip", "is_lifetime": True},
        )
        assert vip_resp.status_code == 200, vip_resp.text
        txs_after_vip = client.get("/api/v1/admin/transactions", headers=admin_headers).json()
        assert txs_after_vip["total_revenue_vnd"] == 199_000
        assert len(txs_after_vip["transactions"]) == 1

        # 6. Admin grants complimentary Yearly plan with record_payment=False -> does NOT add revenue
        free_year = client.post(
            f"/api/v1/admin/subscriptions/{store_id}/activate",
            headers=admin_headers,
            json={"plan_code": "starter_yearly", "record_payment": False},
        )
        assert free_year.status_code == 200, free_year.text
        txs_after_free = client.get("/api/v1/admin/transactions", headers=admin_headers).json()
        assert txs_after_free["total_revenue_vnd"] == 199_000
        assert len(txs_after_free["transactions"]) == 1

        # Audit log recorded the rejection too
        audit = client.get("/api/v1/admin/audit-logs", headers=admin_headers).json()
        assert any(row["action"] == "subscription.upgrade_rejected" for row in audit["logs"])
    finally:
        client.close()
        app.state.engine.dispose()
