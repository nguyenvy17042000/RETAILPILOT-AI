"""Comprehensive API tests for RetailPilot AI Commercial SaaS features (Phases 1-3, single-branch)."""
from __future__ import annotations

import io
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest

from api.config import Settings
from api.main import create_app
from api.services.email_service import clear_local_outbox, get_local_outbox
from api.services.pos_sync_service import (
    _generate_local_test_pos_bundle,
    decrypt_credentials,
    encrypt_credentials,
)
from api.services.storage_service import persist_upload_bundle


def _build_client(tmp_path: Path, **overrides: Any) -> TestClient:
    cfg = Settings(
        database_url=f"sqlite:///{(tmp_path / 'saas_test.db').as_posix()}",
        storage_dir=tmp_path / "storage",
        admin_api_key="super-secret-admin-key",
        payment_webhook_secret="sepay-webhook-secret-123",
        email_provider="console",
        expose_dev_reset_code=True,
        **overrides,
    )
    app = create_app(cfg)
    return TestClient(app)


def _register_owner(client: TestClient, identifier: str = "chutiem@example.com", store_name: str = "Tạp hóa Hoa Mai") -> tuple[dict[str, str], dict[str, Any]]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "identifier": identifier,
            "password": "Password123!",
            "full_name": "Chị Hoa Mai",
            "store_name": store_name,
            "business_type": "grocery",
            "pos_source": "kiotviet",
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    return headers, data


def _upload_sample_data(client: TestClient, headers: dict[str, str]) -> None:
    (_, sales_b), (_, stock_b), (_, terms_b) = _generate_local_test_pos_bundle("kiotviet", "hoamai")
    resp = client.post(
        "/api/v1/datasets/upload",
        headers=headers,
        data={"pos_source": "kiotviet"},
        files={
            "sales_file": ("sales.xlsx", io.BytesIO(sales_b), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            "stock_file": ("stock.xlsx", io.BytesIO(stock_b), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            "terms_file": ("terms.xlsx", io.BytesIO(terms_b), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "ready"


def test_self_service_password_reset_and_local_email_outbox(tmp_path: Path) -> None:
    clear_local_outbox()
    client = _build_client(tmp_path)
    _register_owner(client, identifier="resetme@example.com")

    fp = client.post("/api/v1/auth/forgot-password", json={"identifier": "resetme@example.com"})
    assert fp.status_code == 200, fp.text
    body = fp.json()
    assert body["ok"] is True
    assert body["delivery_channel"] == "console"
    code = body["dev_reset_code"]
    assert code and len(code) == 6 and code.isdigit()

    outbox = get_local_outbox()
    assert any(m["recipient"] == "resetme@example.com" and code in m["body_text"] for m in outbox)

    # Wrong code fails
    bad = client.post(
        "/api/v1/auth/reset-password",
        json={"identifier": "resetme@example.com", "reset_code": "000000", "new_password": "NewPassword99!"},
    )
    assert bad.status_code == 400

    # Valid code resets password
    ok = client.post(
        "/api/v1/auth/reset-password",
        json={"identifier": "resetme@example.com", "reset_code": code, "new_password": "NewPassword99!"},
    )
    assert ok.status_code == 200, ok.text

    # Reusing the same code fails (single-use)
    replay = client.post(
        "/api/v1/auth/reset-password",
        json={"identifier": "resetme@example.com", "reset_code": code, "new_password": "AnotherPassword99!"},
    )
    assert replay.status_code == 400

    # Old password fails, new password succeeds
    old_login = client.post("/api/v1/auth/login", json={"identifier": "resetme@example.com", "password": "Password123!"})
    assert old_login.status_code == 401
    new_login = client.post("/api/v1/auth/login", json={"identifier": "resetme@example.com", "password": "NewPassword99!"})
    assert new_login.status_code == 200


def test_admin_role_login_and_customer_lock_unlock_management(tmp_path: Path) -> None:
    client = _build_client(
        tmp_path,
        admin_email="admin@retailpilot.vn",
        admin_password="AdminPassword123!",
        admin_full_name="Quản trị hệ thống",
    )
    owner_headers, owner_data = _register_owner(client, identifier="owner1@example.com")
    owner_id = owner_data["user"]["id"]

    # Staff endpoints are removed (2-role system: admin & customer owner only)
    assert client.get("/api/v1/store/staff", headers=owner_headers).status_code == 404
    assert (
        client.post(
            "/api/v1/store/staff",
            headers=owner_headers,
            json={"identifier": "x@example.com", "full_name": "X", "password": "Password123!"},
        ).status_code
        == 404
    )

    # Customer cannot access platform admin console
    assert client.get("/api/v1/admin/overview", headers=owner_headers).status_code == 403

    # Bootstrapped admin logs in via standard /auth/login (no X-Admin-Key required)
    admin_login = client.post(
        "/api/v1/auth/login",
        json={"identifier": "admin@retailpilot.vn", "password": "AdminPassword123!"},
    )
    assert admin_login.status_code == 200, admin_login.text
    admin_body = admin_login.json()
    assert admin_body["user"]["role"] == "admin"
    assert admin_body["store"] is None
    assert admin_body["subscription"] is None
    admin_id = admin_body["user"]["id"]
    admin_headers = {"Authorization": f"Bearer {admin_body['access_token']}"}

    me = client.get("/api/v1/auth/me", headers=admin_headers)
    assert me.status_code == 200
    assert me.json()["user"]["role"] == "admin"
    assert me.json()["store"] is None

    # Admin accesses /admin/overview directly with Bearer token
    ov = client.get("/api/v1/admin/overview", headers=admin_headers)
    assert ov.status_code == 200, ov.text
    ov_data = ov.json()
    assert ov_data["total_stores"] == 1
    assert ov_data["stores"][0]["owner_id"] == owner_id
    assert ov_data["stores"][0]["owner_is_active"] is True
    assert "staff_count" not in ov_data["stores"][0]

    # Admin cannot lock their own admin account
    self_lock = client.patch(
        f"/api/v1/admin/users/{admin_id}/status",
        headers=admin_headers,
        json={"is_active": False},
    )
    assert self_lock.status_code == 400

    # Admin locks customer account -> existing token rejected & login blocked
    locked = client.patch(
        f"/api/v1/admin/users/{owner_id}/status",
        headers=admin_headers,
        json={"is_active": False},
    )
    assert locked.status_code == 200, locked.text
    assert locked.json()["is_active"] is False
    assert client.get("/api/v1/auth/me", headers=owner_headers).status_code == 401
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"identifier": "owner1@example.com", "password": "Password123!"},
        ).status_code
        == 403
    )

    # Admin unlocks customer account -> customer can log in again
    unlocked = client.patch(
        f"/api/v1/admin/users/{owner_id}/status",
        headers=admin_headers,
        json={"is_active": True},
    )
    assert unlocked.status_code == 200, unlocked.text
    assert unlocked.json()["is_active"] is True
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"identifier": "owner1@example.com", "password": "Password123!"},
        ).status_code
        == 200
    )

    # Admin resets customer temporary password
    reset = client.post(
        f"/api/v1/admin/users/{owner_id}/reset-password",
        headers=admin_headers,
        json={"new_password": "TempPassword99!"},
    )
    assert reset.status_code == 200, reset.text
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"identifier": "owner1@example.com", "password": "TempPassword99!"},
        ).status_code
        == 200
    )


def test_closed_loop_goods_receipt_updates_inventory_and_blocks_double_receive(tmp_path: Path) -> None:
    client = _build_client(tmp_path)
    headers, _ = _register_owner(client, identifier="receipt@example.com")
    _upload_sample_data(client, headers)

    # Confirm a PO
    po_resp = client.post(
        "/api/v1/orders",
        headers=headers,
        json={"horizon_days": 7, "preset_mode": "balanced"},
    )
    assert po_resp.status_code == 201, po_resp.text
    po = po_resp.json()
    ordered_lines = [it for it in po["items"] if it["order_qty"] > 0]
    assert len(ordered_lines) > 0
    target_sku = ordered_lines[0]["sku"]
    target_qty = float(ordered_lines[0]["order_qty"])

    inv_before = {
        row["sku"]: float(row["opening_stock"])
        for row in client.get("/api/v1/inventory?horizon_days=7", headers=headers).json()["items"]
    }
    stock_before = inv_before[target_sku]

    # Confirm physical receipt -> adds received quantities into active snapshot stock
    rec = client.post(
        f"/api/v1/orders/{po['id']}/receive",
        headers=headers,
        json={"note": "Đã kiểm đủ hàng sáng thứ 3"},
    )
    assert rec.status_code == 200, rec.text
    rec_data = rec.json()
    assert rec_data["order"]["status"] == "received"
    assert rec_data["order"]["received_at"] is not None
    assert rec_data["updated_skus_count"] >= 1

    inv_after = {
        row["sku"]: float(row["opening_stock"])
        for row in client.get("/api/v1/inventory?horizon_days=7", headers=headers).json()["items"]
    }
    assert inv_after[target_sku] == pytest.approx(stock_before + target_qty, rel=1e-4)

    # Re-receiving the same PO is blocked with 409 Conflict
    dup = client.post(f"/api/v1/orders/{po['id']}/receive", headers=headers, json={})
    assert dup.status_code == 409


def test_vietqr_webhook_auto_activation_idempotency_and_admin_overview(tmp_path: Path) -> None:
    clear_local_outbox()
    client = _build_client(tmp_path)
    headers, owner_data = _register_owner(client, identifier="minhphat@example.com", store_name="Tạp hóa Minh Phát")
    store_id = owner_data["store"]["id"]

    # Wrong webhook secret blocked
    bad_wh = client.post(
        "/api/v1/webhooks/vietqr",
        headers={"Authorization": "Apikey wrong-secret"},
        json={"id": "TX-1", "transferAmount": 199000, "content": "RETAILPILOT minhphat@example.com"},
    )
    assert bad_wh.status_code == 403

    # Valid SePay transfer auto-activates starter_monthly
    ok_wh = client.post(
        "/api/v1/webhooks/vietqr",
        headers={"Authorization": "Apikey sepay-webhook-secret-123"},
        json={"id": "SEPAY-2026-001", "transferAmount": 199000, "content": "RETAILPILOT minhphat@example.com"},
    )
    assert ok_wh.status_code == 200, ok_wh.text
    assert ok_wh.json()["status"] == "applied"
    assert ok_wh.json()["plan_code"] == "starter_monthly"

    # Duplicate webhook is idempotently ignored
    dup_wh = client.post(
        "/api/v1/webhooks/vietqr",
        headers={"Authorization": "Apikey sepay-webhook-secret-123"},
        json={"id": "SEPAY-2026-001", "transferAmount": 199000, "content": "RETAILPILOT minhphat@example.com"},
    )
    assert dup_wh.status_code == 200
    assert dup_wh.json()["status"] == "duplicate_ignored"

    sub = client.get("/api/v1/subscription", headers=headers).json()
    assert sub["status"] == "active"
    assert sub["plan_code"] == "starter_monthly"

    # Admin overview + simulate yearly VietQR
    admin_headers = {"X-Admin-Key": "super-secret-admin-key"}
    ov = client.get("/api/v1/admin/overview", headers=admin_headers)
    assert ov.status_code == 200, ov.text
    ov_data = ov.json()
    assert ov_data["total_stores"] == 1
    assert ov_data["active_paid_stores"] == 1
    assert len(ov_data["recent_transactions"]) == 1

    sim = client.post(
        "/api/v1/admin/webhooks/simulate-vietqr",
        headers=admin_headers,
        json={"store_id": store_id, "plan_code": "starter_yearly"},
    )
    assert sim.status_code == 200, sim.text
    assert sim.json()["plan_code"] == "starter_yearly"


def test_copilot_monthly_quota_tracking_and_enforcement(tmp_path: Path) -> None:
    client = _build_client(tmp_path, copilot_monthly_quota_trial=2)
    headers, _ = _register_owner(client, identifier="quota@example.com")
    _upload_sample_data(client, headers)

    u0 = client.get("/api/v1/copilot/usage", headers=headers)
    assert u0.status_code == 200
    assert u0.json()["monthly_limit"] == 2
    assert u0.json()["used_this_month"] == 0

    for q in ["Tình hình kho hiện tại thế nào?", "Món nào đang ôm vốn nhiều nhất?"]:
        r = client.post("/api/v1/copilot/ask", headers=headers, json={"question": q, "horizon_days": 7})
        assert r.status_code == 200, r.text

    u2 = client.get("/api/v1/copilot/usage", headers=headers).json()
    assert u2["used_this_month"] == 2
    assert u2["remaining"] == 0

    # 3rd query exceeds monthly trial quota -> HTTP 429
    r3 = client.post("/api/v1/copilot/ask", headers=headers, json={"question": "Tóm tắt thêm", "horizon_days": 7})
    assert r3.status_code == 429


def test_pos_sync_encrypted_credentials_test_and_run_pipeline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _build_client(tmp_path)
    headers, _ = _register_owner(client, identifier="possync@example.com", store_name="Tạp hóa Bình An")

    # Encryption unit check (round-trip & tamper detection)
    cfg = Settings(credential_encryption_key="unit-test-enc-key")
    enc = encrypt_credentials({"client_id": "kv_client_99", "client_secret": "kv_secret_xyz"}, cfg)
    assert "kv_secret_xyz" not in enc
    assert decrypt_credentials(enc, cfg)["client_secret"] == "kv_secret_xyz"
    assert decrypt_credentials(enc[:-3] + "AAA", cfg) == {}

    # Mock upstream KiotViet handshake + live data bundle so test runs offline in live mode
    monkeypatch.setattr(
        "api.routers.pos_sync.test_pos_connection",
        lambda **kwargs: (True, "live", "Kết nối KiotViet hợp lệ."),
    )
    monkeypatch.setattr(
        "api.services.pos_scheduler.fetch_pos_bundle",
        lambda **kwargs: ("live", *_generate_local_test_pos_bundle("kiotviet", "taphoabinhan")),
    )

    # Save live KiotViet POS sync config
    saved = client.put(
        "/api/v1/pos-sync/config",
        headers=headers,
        json={
            "provider": "kiotviet",
            "retailer_name": "taphoabinhan",
            "client_id": "kv_live_client_1234",
            "client_secret": "super-secret-kv-token",
            "use_test_mode": False,
            "auto_sync_enabled": True,
            "sync_hour_vn": 22,
        },
    )
    assert saved.status_code == 200, saved.text
    saved_data = saved.json()
    assert saved_data["has_credentials"] is True
    assert "super-secret-kv-token" not in str(saved_data)
    assert saved_data["credential_hint"].endswith("1234")

    # Connection test succeeds in live mode
    tested = client.post("/api/v1/pos-sync/test", headers=headers)
    assert tested.status_code == 200
    assert tested.json()["ok"] is True
    assert tested.json()["mode"] == "live"

    # Run POS sync -> populates store dataset & dashboard immediately
    synced = client.post("/api/v1/pos-sync/run", headers=headers)
    assert synced.status_code == 200, synced.text
    sync_data = synced.json()
    assert sync_data["ok"] is True
    assert sync_data["ready_skus_count"] >= 6

    dash = client.get("/api/v1/dashboard/summary?horizon_days=7", headers=headers)
    assert dash.status_code == 200
    assert dash.json()["low_stock_count"] >= 1


def test_r2_storage_adapter_sigv4_upload_headers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    captured: list[dict[str, Any]] = []

    class _FakeResp:
        def __enter__(self) -> "_FakeResp":
            return self
        def __exit__(self, *args: object) -> None:
            return None
        def read(self) -> bytes:
            return b""

    def _fake_urlopen(req: Any, timeout: float = 0) -> _FakeResp:
        captured.append(
            {
                "url": req.full_url,
                "method": req.get_method(),
                "auth": req.get_header("Authorization"),
                "sha256": req.get_header("X-amz-content-sha256"),
            }
        )
        return _FakeResp()

    monkeypatch.setattr("api.services.storage_service.urllib.request.urlopen", _fake_urlopen)

    cfg = Settings(
        storage_dir=tmp_path / "storage",
        storage_backend="r2",
        s3_endpoint_url="https://demoaccount.r2.cloudflarestorage.com",
        s3_bucket="retailpilot-prod",
        s3_region="auto",
        s3_access_key_id="AKIA_DEMO_KEY",
        s3_secret_access_key="DEMO_SECRET_KEY",
        s3_key_prefix="rp",
    )
    loc = persist_upload_bundle(
        settings=cfg,
        store_id=7,
        upload_id=99,
        files={"sales": ("hoa_don.xlsx", b"PK-demo-bytes")},
    )
    assert loc == "s3://retailpilot-prod/rp/uploads/7/99"
    assert len(captured) == 1
    assert captured[0]["method"] == "PUT"
    assert "AWS4-HMAC-SHA256" in captured[0]["auth"]
    assert captured[0]["url"].endswith("/retailpilot-prod/rp/uploads/7/99/sales_hoa_don.xlsx")


def test_cloudflare_edge_r2_storage_and_admin_health_probe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from api.services.copilot_security import redact_output_secrets

    captured: list[dict[str, Any]] = []

    class _FakeEdgeResp:
        def __init__(self, body: bytes) -> None:
            self._body = body

        def __enter__(self) -> "_FakeEdgeResp":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self) -> bytes:
            return self._body

    def _fake_urlopen(req: Any, timeout: float = 0) -> _FakeEdgeResp:
        captured.append(
            {
                "url": req.full_url,
                "method": req.get_method(),
                "auth": req.get_header("Authorization"),
                "ua": req.get_header("User-agent"),
            }
        )
        if req.full_url.endswith("/health"):
            return _FakeEdgeResp(
                b'{"ok":true,"worker":"retailpilot-edge","services":{"r2_connected":true,"kv_connected":true,"ai_gateway_id":"retailpilot-ai"}}'
            )
        return _FakeEdgeResp(b'{"ok":true}')

    monkeypatch.setattr("api.services.storage_service.urllib.request.urlopen", _fake_urlopen)

    edge_secret = "rp_cf_unit_test_secret_1234567890"
    cfg = Settings(
        storage_dir=tmp_path / "storage",
        storage_backend="r2",
        cloudflare_edge_url="https://retailpilot-edge.example.workers.dev",
        cloudflare_edge_secret=edge_secret,
        cloudflare_r2_bucket="retailpilot-uploads",
        cloudflare_ai_gateway_id="retailpilot-ai",
        cloudflare_public_hostname="retailpilot.tutorhub.id.vn",
        s3_key_prefix="rp",
    )
    loc = persist_upload_bundle(
        settings=cfg,
        store_id=7,
        upload_id=99,
        files={"sales": ("hoa_don.xlsx", b"PK-edge-bytes")},
    )
    assert loc == "r2://retailpilot-uploads/rp/uploads/7/99"
    assert len(captured) == 1
    assert captured[0]["method"] == "PUT"
    assert captured[0]["url"] == "https://retailpilot-edge.example.workers.dev/r2/rp/uploads/7/99/sales_hoa_don.xlsx"
    assert captured[0]["auth"] == f"Bearer {edge_secret}"
    assert captured[0]["ua"] == "RetailPilot-API/1.0"

    # Output security guard scrubs Cloudflare edge secrets cleanly
    redacted = redact_output_secrets(f"token={edge_secret}", settings=cfg)
    assert edge_secret not in redacted
    assert "[ĐÃ_ẨN_BẢO_MẬT]" in redacted

    # Admin overview and live Cloudflare health endpoint reflect Edge services
    client = _build_client(
        tmp_path,
        storage_backend="r2",
        cloudflare_edge_url="https://retailpilot-edge.example.workers.dev",
        cloudflare_edge_secret=edge_secret,
        cloudflare_r2_bucket="retailpilot-uploads",
        cloudflare_ai_gateway_id="retailpilot-ai",
        cloudflare_public_hostname="retailpilot.tutorhub.id.vn",
        llm_base_url="https://retailpilot-edge.example.workers.dev/ai/v1",
        llm_model="@cf/meta/llama-3.3-70b-instruct-fp8-fast",
        llm_api_key=edge_secret,
    )
    admin_headers = {"X-Admin-Key": "super-secret-admin-key"}
    ov = client.get("/api/v1/admin/overview", headers=admin_headers)
    assert ov.status_code == 200, ov.text
    svcs = ov.json()["services"]
    assert "Cloudflare R2 (retailpilot-uploads · Edge Worker)" == svcs["storage"]
    assert "Cloudflare Workers AI" in svcs["llm"]
    assert "retailpilot-ai" in svcs["cloudflare_edge"]
    assert svcs["public_tunnel"] == "https://retailpilot.tutorhub.id.vn"

    health = client.get("/api/v1/admin/cloudflare/health", headers=admin_headers)
    assert health.status_code == 200, health.text
    h_data = health.json()
    assert h_data["configured"] is True
    assert h_data["ok"] is True
    assert h_data["services"]["r2_connected"] is True


def test_kiotviet_live_sync_pagination_cancelled_filter_units_reserved_and_cost(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import io
    import json
    import urllib.error
    import urllib.parse
    from datetime import date, timedelta

    import openpyxl

    from api.services.engine_adapter import run_upload_analysis
    from api.services.pos_adapters import normalize_pos_file
    from api.services import pos_sync_service

    # Use small page_size=2 to exercise multi-page currentItem pagination cleanly
    monkeypatch.setattr(pos_sync_service, "KIOTVIET_PAGE_SIZE", 2)

    today = date(2026, 11, 24)
    all_products = [
        {
            "id": 101,
            "code": "KV-MI01",
            "name": "Mì Hảo Hảo thùng 30 gói",
            "unit": "Thùng",
            "isActive": True,
            "inventories": [{"onHand": 15, "reserved": 4, "cost": 96000, "onOrder": 2}],
        },
        {
            "id": 102,
            "code": "KV-SU01",
            "name": "Sữa tươi Vinamilk lốc 4",
            "unit": "Lốc",
            "isActive": True,
            "inventories": [{"onHand": 8, "reserved": 1, "cost": 26500, "onOrder": 0}],
        },
        {
            "id": 103,
            "code": "KV-DA01",
            "name": "Dầu ăn Neptune 1L",
            "unit": "Chai",
            "isActive": True,
            "inventories": [{"onHand": 20, "reserved": 2, "cost": 48000, "onOrder": 0}],
        },
        {
            "id": 104,
            "code": "KV-UNSOLD",
            "name": "Hàng mẫu chưa bán",
            "unit": "Cái",
            "isActive": True,
            "inventories": [{"onHand": 0, "reserved": 0, "cost": 0, "onOrder": 0}],
        },
        {
            "id": 105,
            "code": "KV-NOCOST",
            "name": "Hàng thiếu giá vốn",
            "unit": "Hộp",
            "isActive": True,
            "inventories": [{"onHand": 5, "reserved": 0, "cost": 0, "onOrder": 0}],
        },
    ]

    # Build 3 completed invoices across 2 pages + 2 cancelled invoices that MUST be excluded
    all_invoices = [
        {
            "id": 1,
            "code": "HD0001",
            "status": 1,
            "statusValue": "Hoàn thành",
            "purchaseDate": (today - timedelta(days=10)).isoformat() + "T09:15:00",
            "invoiceDetails": [
                {"productId": 101, "productCode": "KV-MI01", "productName": "Mì Hảo Hảo", "quantity": 4, "price": 118000, "subTotal": 472000},
                {"productId": 102, "productCode": "KV-SU01", "productName": "Sữa tươi", "quantity": 6, "price": 33000, "subTotal": 198000},
                {"productId": 105, "productCode": "KV-NOCOST", "productName": "Hàng thiếu giá vốn", "quantity": 2, "price": 25000, "subTotal": 50000},
                {"productId": 103, "productCode": "KV-DA01", "productName": "Hàng thiếu giá bán", "quantity": 1, "price": 0, "subTotal": 0},
            ],
        },
        {
            "id": 2,
            "code": "HD0002-HUY",
            "status": 2,
            "statusValue": "Đã hủy",
            "purchaseDate": (today - timedelta(days=8)).isoformat() + "T10:00:00",
            "invoiceDetails": [
                {"productId": 101, "productCode": "KV-MI01", "productName": "Mì Hảo Hảo", "quantity": 99, "price": 118000, "subTotal": 11682000},
            ],
        },
        {
            "id": 3,
            "code": "HD0003",
            "status": 1,
            "statusValue": "Hoàn thành",
            "purchaseDate": (today - timedelta(days=3)).isoformat() + "T14:30:00",
            "invoiceDetails": [
                {"productId": 101, "productCode": "KV-MI01", "productName": "Mì Hảo Hảo", "quantity": 5, "price": 118000, "subTotal": 590000},
                {"productId": 103, "productCode": "KV-DA01", "productName": "Dầu ăn Neptune", "quantity": 3, "price": 59000, "subTotal": 177000},
            ],
        },
        {
            "id": 4,
            "code": "HD0004-VOID",
            "status": 5,
            "statusValue": "Không giao được",
            "purchaseDate": (today - timedelta(days=2)).isoformat() + "T16:00:00",
            "invoiceDetails": [
                {"productId": 102, "productCode": "KV-SU01", "productName": "Sữa tươi", "quantity": 50, "price": 33000, "subTotal": 1650000},
            ],
        },
    ]

    all_pos = [
        {
            "id": 501,
            "status": 1,  # Đang xử lý / chờ giao
            "supplierName": "Công ty Hoàng Gia",
            "purchaseDate": (today - timedelta(days=1)).isoformat() + "T08:00:00",
            "purchaseOrderDetails": [{"productCode": "KV-SU01", "quantity": 12}],
        },
        {
            "id": 502,
            "status": 3,  # Đã nhập hàng xong -> không tính là đang về nhưng lấy đúng tên NCC
            "supplierName": "Đại lý Hồng Phúc",
            "purchaseDate": (today - timedelta(days=5)).isoformat() + "T08:00:00",
            "purchaseOrderDetails": [{"productCode": "KV-DA01", "quantity": 40}],
        },
        {
            "id": 503,
            "status": 4,  # Phiếu nhập đã hủy -> bỏ qua cả tồn đang về lẫn tên NCC
            "supplierName": "NCC Đã Hủy",
            "purchaseDate": today.isoformat() + "T08:00:00",
            "purchaseOrderDetails": [{"productCode": "KV-DA01", "quantity": 99}],
        },
    ]

    seen_urls: list[str] = []
    rate_limit_once = {"triggered": False}

    class _FakeResp:
        def __init__(self, payload: dict[str, Any]) -> None:
            self._body = json.dumps(payload).encode("utf-8")

        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self) -> bytes:
            return self._body

    def _fake_urlopen(req: Any, timeout: float = 0) -> _FakeResp:
        url = req.full_url
        seen_urls.append(url)
        if url == pos_sync_service.KIOTVIET_TOKEN_URL:
            return _FakeResp({"access_token": "kv-live-token-xyz"})

        parsed = urllib.parse.urlparse(url)
        qs = urllib.parse.parse_qs(parsed.query)
        cur = int(qs.get("currentItem", ["0"])[0])
        psize = int(qs.get("pageSize", ["100"])[0])

        # Simulate one HTTP 429 on first invoices page to verify polite retry works
        if parsed.path == "/invoices" and cur == 0 and not rate_limit_once["triggered"]:
            rate_limit_once["triggered"] = True
            raise urllib.error.HTTPError(url, 429, "Too Many Requests", {"Retry-After": "0.1"}, None)

        if parsed.path == "/products":
            return _FakeResp({"total": len(all_products), "pageSize": psize, "data": all_products[cur : cur + psize]})
        if parsed.path == "/invoices":
            assert "fromPurchaseDate" in qs and "toPurchaseDate" in qs
            w_start = qs["fromPurchaseDate"][0]
            w_end = qs["toPurchaseDate"][0]
            window_invs = [
                inv for inv in all_invoices
                if w_start <= str(inv["purchaseDate"])[:10] <= w_end
            ]
            return _FakeResp({"total": len(window_invs), "pageSize": psize, "data": window_invs[cur : cur + psize]})
        if parsed.path == "/purchaseorders":
            return _FakeResp({"total": len(all_pos), "pageSize": psize, "data": all_pos[cur : cur + psize]})
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr("api.services.pos_sync_service.urllib.request.urlopen", _fake_urlopen)

    mode, sales_f, stock_f, terms_f = pos_sync_service.fetch_pos_bundle(
        provider="kiotviet",
        retailer_name="taphoathat",
        creds={"client_id": "cid_live", "client_secret": "csec_live"},
        use_test_mode=False,
        lookback_days=90,
        today_date=today,
        sleep_fn=lambda _s: None,
    )

    assert mode == "live"
    assert terms_f is not None
    # Confirmed multi-page requests and earliest 90-day slice occurred for products & invoices
    assert any("/products" in u and "currentItem=2" in u for u in seen_urls)
    assert any("/invoices" in u and f"fromPurchaseDate={(today - timedelta(days=90)).isoformat()}" in u for u in seen_urls)
    assert any("/invoices" in u and "currentItem=2" in u for u in seen_urls)

    # Verify stock rows: available = onHand - reserved, incoming = max(onOrder, open PO)
    wb_stock = openpyxl.load_workbook(io.BytesIO(stock_f[1]))
    stock_by_sku = {row[0]: row for row in list(wb_stock.active.iter_rows(values_only=True))[1:]}
    assert set(stock_by_sku.keys()) == {"KV-MI01", "KV-SU01", "KV-DA01"}
    assert stock_by_sku["KV-MI01"][2] == "Thùng"
    assert stock_by_sku["KV-MI01"][3] == 11  # 15 onHand - 4 reserved
    assert stock_by_sku["KV-MI01"][4] == 2   # onOrder=2
    assert stock_by_sku["KV-SU01"][3] == 7   # 8 - 1
    assert stock_by_sku["KV-SU01"][4] == 12  # open PO status=1
    assert stock_by_sku["KV-DA01"][4] == 0   # closed PO status=3 ignored

    # Verify terms rows map real KiotViet supplier names per SKU (ignoring cancelled status=4 PO)
    wb_terms = openpyxl.load_workbook(io.BytesIO(terms_f[1]))
    terms_by_sku = {row[0]: row for row in list(wb_terms.active.iter_rows(values_only=True))[1:]}
    assert terms_by_sku["KV-SU01"][5] == "Công ty Hoàng Gia"
    assert terms_by_sku["KV-DA01"][5] == "Đại lý Hồng Phúc"
    assert terms_by_sku["KV-MI01"][5] == pos_sync_service.DEFAULT_SUPPLIER_NAME

    # Verify sales rows: cancelled invoices excluded, canonical product units + per-unit cost populated
    wb_sales = openpyxl.load_workbook(io.BytesIO(sales_f[1]))
    sales_rows = list(wb_sales.active.iter_rows(values_only=True))
    assert "Giá vốn" in sales_rows[0]
    inv_codes = {row[0] for row in sales_rows[1:]}
    assert inv_codes == {"HD0001", "HD0003"}
    unit_by_sku_in_sales = {row[2]: row[4] for row in sales_rows[1:]}
    assert unit_by_sku_in_sales == {"KV-MI01": "Thùng", "KV-SU01": "Lốc", "KV-DA01": "Chai"}
    cost_by_sku_in_sales = {row[2]: row[7] for row in sales_rows[1:]}
    assert cost_by_sku_in_sales["KV-MI01"] == 96000

    # End-to-end compatibility with core RetailPilot engine
    norm_sales = normalize_pos_file(sales_f[0], sales_f[1], "sales", pos_source="kiotviet")
    norm_stock = normalize_pos_file(stock_f[0], stock_f[1], "stock", pos_source="kiotviet")
    norm_terms = normalize_pos_file(terms_f[0], terms_f[1], "terms", pos_source="kiotviet")
    bundle = run_upload_analysis(norm_sales, norm_stock, terms_file=norm_terms)
    assert bundle.status == "ready"
    assert bundle.purchase_terms_confirmed is True
    assert bundle.reconciliation_issues == []
    assert not any("cần kiểm tra" in w for w in bundle.warnings)
    assert set(bundle.ready_skus) == {"KV-MI01", "KV-SU01", "KV-DA01"}


def test_scheduled_nightly_pos_sync_hour_matching_idempotency_and_admin_cron(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import datetime, timedelta, timezone

    from api.models import Subscription
    from api.services.pos_scheduler import run_due_scheduled_pos_syncs

    monkeypatch.setattr(
        "api.services.pos_scheduler.fetch_pos_bundle",
        lambda **kwargs: (
            "live",
            *_generate_local_test_pos_bundle(
                kwargs.get("provider", "kiotviet"), kwargs.get("retailer_name", "shop")
            ),
        ),
    )

    settings = Settings(
        database_url=f"sqlite:///{(tmp_path / 'sched.db').as_posix()}",
        jwt_secret="test-secret-key-for-pos-scheduler-tests",
        admin_api_key="super-secret-admin-key",
        storage_dir=tmp_path / "storage",
        pos_sync_scheduler_enabled=False,
    )
    app = create_app(settings)
    client = TestClient(app)

    # Store A: auto_sync at 22:00 VN (active trial)
    headers_a, data_a = _register_owner(client, identifier="storea@example.com", store_name="Tạp hóa A")
    assert client.put(
        "/api/v1/pos-sync/config",
        headers=headers_a,
        json={
            "provider": "kiotviet",
            "retailer_name": "taphoaa",
            "client_id": "cid-a",
            "client_secret": "csec-a",
            "use_test_mode": False,
            "auto_sync_enabled": True,
            "sync_hour_vn": 22,
        },
    ).status_code == 200

    # Store B: auto_sync at 20:00 VN (different hour)
    headers_b, data_b = _register_owner(client, identifier="storeb@example.com", store_name="Tạp hóa B")
    assert client.put(
        "/api/v1/pos-sync/config",
        headers=headers_b,
        json={
            "provider": "sapo",
            "retailer_name": "taphoab",
            "client_id": "cid-b",
            "client_secret": "csec-b",
            "use_test_mode": False,
            "auto_sync_enabled": True,
            "sync_hour_vn": 20,
        },
    ).status_code == 200

    # Store C: auto_sync at 22:00 VN but expired trial
    headers_c, data_c = _register_owner(client, identifier="storec@example.com", store_name="Tạp hóa C")
    assert client.put(
        "/api/v1/pos-sync/config",
        headers=headers_c,
        json={
            "provider": "kiotviet",
            "retailer_name": "taphoac",
            "client_id": "cid-c",
            "client_secret": "csec-c",
            "use_test_mode": False,
            "auto_sync_enabled": True,
            "sync_hour_vn": 22,
        },
    ).status_code == 200

    db = app.state.session_factory()
    try:
        sub_c = db.query(Subscription).filter(Subscription.store_id == data_c["store"]["id"]).one()
        sub_c.trial_ends_at = datetime.now(timezone.utc) - timedelta(days=2)
        db.commit()

        # Tick at 22:10 VN (15:10 UTC) -> ONLY Store A should sync; Store B wrong hour, Store C expired
        run_1 = run_due_scheduled_pos_syncs(
            db=db,
            settings=settings,
            now_utc=datetime(2026, 11, 24, 15, 10, tzinfo=timezone.utc),
        )
        assert run_1["checked"] == 3
        assert run_1["synced"] == 1
        assert run_1["failed"] == 0
        assert any(r["store_id"] == data_a["store"]["id"] and r["status"] == "synced" for r in run_1["results"])
        assert any(r["store_id"] == data_c["store"]["id"] and r["status"] == "skipped_expired" for r in run_1["results"])

        # Tick again at 22:25 VN same day -> Store A is idempotently skipped (already synced today)
        run_2 = run_due_scheduled_pos_syncs(
            db=db,
            settings=settings,
            now_utc=datetime(2026, 11, 24, 15, 25, tzinfo=timezone.utc),
        )
        assert run_2["synced"] == 0
        assert any(
            r["store_id"] == data_a["store"]["id"] and r["status"] == "skipped_already_synced_today"
            for r in run_2["results"]
        )
    finally:
        db.close()

    # Admin Cron trigger endpoint with force_all_enabled=true syncs both active enabled stores (A & B)
    cron_resp = client.post(
        "/api/v1/admin/pos-sync/run-scheduled?force_all_enabled=true",
        headers={"X-Admin-Key": "super-secret-admin-key"},
    )
    assert cron_resp.status_code == 200, cron_resp.text
    cron_data = cron_resp.json()
    assert cron_data["synced"] == 2
    assert cron_data["failed"] == 0

    app.state.engine.dispose()


def test_kiotviet_365d_backfill_then_14d_incremental_merge_and_cancel_eviction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import io
    import json
    import urllib.parse
    from datetime import date, timedelta

    import openpyxl

    from api.models import DatasetUpload
    from api.services import pos_sync_service
    from api.services.storage_service import read_persisted_upload_file

    today = date.today()
    products = [
        {
            "id": 101,
            "code": "KV-MI01",
            "name": "Mì Hảo Hảo thùng 30 gói",
            "unit": "Thùng",
            "isActive": True,
            "inventories": [{"onHand": 12, "reserved": 2, "cost": 96000, "onOrder": 0}],
        },
        {
            "id": 102,
            "code": "KV-SU01",
            "name": "Sữa tươi Vinamilk lốc 4",
            "unit": "Lốc",
            "isActive": True,
            "inventories": [{"onHand": 18, "reserved": 0, "cost": 26500, "onOrder": 0}],
        },
    ]

    # Sync #1 state: spans > 7 months including 200d-old history + recent invoices
    state: dict[str, Any] = {
        "invoice_queries": [],
        "invoices": [
            {
                "id": 1,
                "code": "HD-OLD-200D",
                "status": 1,
                "purchaseDate": (today - timedelta(days=200)).isoformat() + "T09:00:00",
                "invoiceDetails": [
                    {"productId": 101, "productCode": "KV-MI01", "quantity": 5, "price": 118000, "subTotal": 590000},
                ],
            },
            {
                "id": 2,
                "code": "HD-OLD-120D",
                "status": 1,
                "purchaseDate": (today - timedelta(days=120)).isoformat() + "T10:00:00",
                "invoiceDetails": [
                    {"productId": 102, "productCode": "KV-SU01", "quantity": 8, "price": 33000, "subTotal": 264000},
                ],
            },
            {
                "id": 3,
                "code": "HD-RECENT-KEEP",
                "status": 1,
                "purchaseDate": (today - timedelta(days=5)).isoformat() + "T11:00:00",
                "invoiceDetails": [
                    {"productId": 101, "productCode": "KV-MI01", "quantity": 4, "price": 118000, "subTotal": 472000},
                ],
            },
            {
                "id": 4,
                "code": "HD-RECENT-WILL-CANCEL",
                "status": 1,
                "purchaseDate": (today - timedelta(days=3)).isoformat() + "T15:00:00",
                "invoiceDetails": [
                    {"productId": 102, "productCode": "KV-SU01", "quantity": 10, "price": 33000, "subTotal": 330000},
                ],
            },
        ],
    }

    class _FakeResp:
        def __init__(self, payload: dict[str, Any]) -> None:
            self._body = json.dumps(payload).encode("utf-8")

        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self) -> bytes:
            return self._body

    def _fake_urlopen(req: Any, timeout: float = 0) -> _FakeResp:
        url = req.full_url
        if url == pos_sync_service.KIOTVIET_TOKEN_URL:
            return _FakeResp({"access_token": "kv-live-token"})
        parsed = urllib.parse.urlparse(url)
        qs = urllib.parse.parse_qs(parsed.query)
        cur = int(qs.get("currentItem", ["0"])[0])
        psize = int(qs.get("pageSize", ["100"])[0])
        if parsed.path == "/products":
            return _FakeResp({"total": len(products), "pageSize": psize, "data": products[cur : cur + psize]})
        if parsed.path == "/purchaseorders":
            return _FakeResp({"total": 0, "pageSize": psize, "data": []})
        if parsed.path == "/invoices":
            w_start = qs["fromPurchaseDate"][0]
            w_end = qs["toPurchaseDate"][0]
            state["invoice_queries"].append((w_start, w_end))
            batch = [
                inv for inv in state["invoices"]
                if w_start <= str(inv["purchaseDate"])[:10] <= w_end
            ]
            return _FakeResp({"total": len(batch), "pageSize": psize, "data": batch[cur : cur + psize]})
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr("api.services.pos_sync_service.urllib.request.urlopen", _fake_urlopen)

    settings = Settings(
        database_url=f"sqlite:///{(tmp_path / 'inc.db').as_posix()}",
        jwt_secret="test-secret-key-for-incremental-merge",
        admin_api_key="super-secret-admin-key",
        storage_dir=tmp_path / "storage",
    )
    app = create_app(settings)
    client = TestClient(app)

    headers, owner_data = _register_owner(client, identifier="backfill@example.com", store_name="Tạp hóa Backfill")
    assert client.put(
        "/api/v1/pos-sync/config",
        headers=headers,
        json={
            "provider": "kiotviet",
            "retailer_name": "taphoabackfill",
            "client_id": "kv_cid",
            "client_secret": "kv_csec",
            "use_test_mode": False,
            "auto_sync_enabled": True,
            "sync_hour_vn": 22,
        },
    ).status_code == 200

    # --- RUN 1: Initial 365-day chunked backfill ---
    r1 = client.post("/api/v1/pos-sync/run", headers=headers)
    assert r1.status_code == 200, r1.text
    r1_data = r1.json()
    assert r1_data["ok"] is True
    assert r1_data["mode"] == "live"
    assert "lịch sử 12 tháng" in r1_data["message"]
    # 365 days split into 12 monthly slices (31d chunks)
    assert len(state["invoice_queries"]) >= 12
    assert state["invoice_queries"][0][0] == (today - timedelta(days=365)).isoformat()

    # --- RUN 2: 14-day incremental sync (evicts cancelled invoice + adds new invoice + keeps 200d history) ---
    state["invoice_queries"].clear()
    state["invoices"][3]["status"] = 2  # HD-RECENT-WILL-CANCEL is now cancelled on KiotViet
    state["invoices"].append(
        {
            "id": 5,
            "code": "HD-NEW-TODAY",
            "status": 1,
            "purchaseDate": today.isoformat() + "T08:15:00",
            "invoiceDetails": [
                {"productId": 101, "productCode": "KV-MI01", "quantity": 6, "price": 118000, "subTotal": 708000},
            ],
        }
    )

    r2 = client.post("/api/v1/pos-sync/run", headers=headers)
    assert r2.status_code == 200, r2.text
    r2_data = r2.json()
    assert r2_data["ok"] is True
    assert "cập nhật nhanh 14 ngày gần nhất" in r2_data["message"]
    # Only ONE fast 14-day window fetched on incremental sync!
    assert len(state["invoice_queries"]) == 1
    assert state["invoice_queries"][0] == ((today - timedelta(days=14)).isoformat(), today.isoformat())

    # Verify merged persisted sales.xlsx contains old 200d history + new invoice, without cancelled or duplicates
    db = app.state.session_factory()
    try:
        latest_upload = db.query(DatasetUpload).filter(DatasetUpload.id == r2_data["upload_id"]).one()
        sales_bytes = read_persisted_upload_file(
            settings=settings,
            storage_dir=latest_upload.storage_dir,
            orig_name=latest_upload.filenames_json["sales"],
            kind="sales",
        )
        assert sales_bytes is not None
        wb = openpyxl.load_workbook(io.BytesIO(sales_bytes))
        rows = list(wb.active.iter_rows(values_only=True))[1:]
        inv_codes = [str(r[0]) for r in rows]
        assert "HD-OLD-200D" in inv_codes
        assert "HD-OLD-120D" in inv_codes
        assert inv_codes.count("HD-RECENT-KEEP") == 1
        assert "HD-NEW-TODAY" in inv_codes
        assert "HD-RECENT-WILL-CANCEL" not in inv_codes
    finally:
        db.close()
        app.state.engine.dispose()
