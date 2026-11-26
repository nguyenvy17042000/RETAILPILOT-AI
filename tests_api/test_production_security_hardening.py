"""Regression tests for P0 production security hardening, rate limiting, and cache headers."""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from api.config import DEFAULT_JWT_SECRET, Settings
from api.main import create_app


STRONG_JWT = "a" * 48
STRONG_CRED_KEY = "b" * 48


def _make_settings(tmp_path: Path, **overrides) -> Settings:
    storage_dir = tmp_path / "storage"
    storage_dir.mkdir(parents=True, exist_ok=True)
    defaults = dict(
        app_env="development",
        database_url=f"sqlite:///{(tmp_path / 'sec_test.db').as_posix()}",
        storage_dir=storage_dir,
        jwt_secret=STRONG_JWT,
        credential_encryption_key=STRONG_CRED_KEY,
        admin_api_key="test-admin-key-1234567890",
        expose_dev_reset_code=False,
        email_provider="console",
        payment_webhook_secret="",
    )
    defaults.update(overrides)
    return Settings(**defaults)


def test_webhook_fails_closed_when_secret_not_configured(tmp_path: Path) -> None:
    app = create_app(_make_settings(tmp_path, payment_webhook_secret=""))
    try:
        with TestClient(app) as client:
            reg = client.post(
                "/api/v1/auth/register",
                json={
                    "identifier": "shop1@example.com",
                    "password": "Password123!",
                    "full_name": "Chủ tiệm",
                    "store_name": "Tiệm Một",
                },
            )
            assert reg.status_code == 201
            headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

            resp = client.post(
                "/api/v1/webhooks/vietqr",
                json={
                    "id": "FAKE-TX-1",
                    "transferAmount": 1_990_000,
                    "content": "RETAILPILOT shop1@example.com",
                },
            )
            assert resp.status_code == 503

            # Subscription remains trialing (not upgraded by spoofed webhook)
            sub = client.get("/api/v1/subscription", headers=headers).json()
            assert sub["status"] == "trialing"
            assert sub["plan_code"] == "trial"
    finally:
        app.state.engine.dispose()


def test_forgot_password_blocks_code_leak_when_email_console_and_dev_flag_false(tmp_path: Path) -> None:
    app = create_app(
        _make_settings(tmp_path, email_provider="console", expose_dev_reset_code=False)
    )
    try:
        with TestClient(app) as client:
            reg = client.post(
                "/api/v1/auth/register",
                json={
                    "identifier": "safe@example.com",
                    "password": "Password123!",
                    "full_name": "Chủ tiệm An Toàn",
                },
            )
            assert reg.status_code == 201

            fp = client.post("/api/v1/auth/forgot-password", json={"identifier": "safe@example.com"})
            assert fp.status_code == 503
            assert "dev_reset_code" not in fp.text
    finally:
        app.state.engine.dispose()


def test_production_mode_fails_fast_on_unsafe_config(tmp_path: Path) -> None:
    # Default JWT secret rejected
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        create_app(
            _make_settings(
                tmp_path,
                app_env="production",
                jwt_secret=DEFAULT_JWT_SECRET,
                app_public_url="https://retailpilot.example.com",
                cookie_secure=True,
            )
        )

    # Missing credential encryption key rejected
    with pytest.raises(RuntimeError, match="CREDENTIAL_ENCRYPTION_KEY"):
        create_app(
            _make_settings(
                tmp_path,
                app_env="production",
                credential_encryption_key="",
                app_public_url="https://retailpilot.example.com",
                cookie_secure=True,
            )
        )

    # expose_dev_reset_code=True rejected
    with pytest.raises(RuntimeError, match="EXPOSE_DEV_RESET_CODE"):
        create_app(
            _make_settings(
                tmp_path,
                app_env="production",
                expose_dev_reset_code=True,
                app_public_url="https://retailpilot.example.com",
                cookie_secure=True,
            )
        )

    # HTTPS URL with cookie_secure=False rejected
    with pytest.raises(RuntimeError, match="COOKIE_SECURE"):
        create_app(
            _make_settings(
                tmp_path,
                app_env="production",
                app_public_url="https://retailpilot.example.com",
                cookie_secure=False,
            )
        )


def test_production_mode_disables_docs_and_sets_security_and_nocache_headers(tmp_path: Path) -> None:
    app = create_app(
        _make_settings(
            tmp_path,
            app_env="production",
            app_public_url="https://retailpilot.example.com",
            cookie_secure=True,
        )
    )
    try:
        with TestClient(app) as client:
            # OpenAPI/Swagger endpoints hidden in production
            assert client.get("/docs").status_code == 404
            assert client.get("/redoc").status_code == 404
            assert client.get("/openapi.json").status_code == 404

            # Security headers present on API responses
            health = client.get("/api/v1/health")
            assert health.status_code == 200
            assert health.headers.get("x-content-type-options") == "nosniff"
            assert health.headers.get("x-frame-options") == "DENY"
            assert health.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
            assert "strict-transport-security" in health.headers

            # Landing HTML & Service Worker return no-cache headers when web/dist exists
            root = client.get("/")
            if root.status_code == 200:
                assert "no-store" in (root.headers.get("cache-control") or "")
            sw = client.get("/sw.js")
            if sw.status_code == 200:
                assert "no-store" in (sw.headers.get("cache-control") or "")
    finally:
        app.state.engine.dispose()


def test_auth_endpoints_enforce_rate_limits(tmp_path: Path) -> None:
    app = create_app(
        _make_settings(
            tmp_path,
            auth_login_rate_limit_per_min=3,
            auth_register_rate_limit_per_min=2,
            auth_reset_rate_limit_per_min=2,
            expose_dev_reset_code=True,
        )
    )
    try:
        with TestClient(app) as client:
            # Register rate limit (2 allowed, 3rd blocked with 429)
            for idx in range(2):
                r = client.post(
                    "/api/v1/auth/register",
                    json={
                        "identifier": f"user{idx}@example.com",
                        "password": "Password123!",
                        "full_name": f"User {idx}",
                    },
                )
                assert r.status_code == 201
            r_blocked = client.post(
                "/api/v1/auth/register",
                json={
                    "identifier": "user3@example.com",
                    "password": "Password123!",
                    "full_name": "User 3",
                },
            )
            assert r_blocked.status_code == 429
            assert "retry-after" in r_blocked.headers

            # Login brute-force rate limit (3 allowed, 4th blocked with 429)
            for _ in range(3):
                r_login = client.post(
                    "/api/v1/auth/login",
                    json={"identifier": "user0@example.com", "password": "WrongPassword!"},
                )
                assert r_login.status_code == 401
            r_login_blocked = client.post(
                "/api/v1/auth/login",
                json={"identifier": "user0@example.com", "password": "WrongPassword!"},
            )
            assert r_login_blocked.status_code == 429
            assert "retry-after" in r_login_blocked.headers

            # Reset password OTP brute-force rate limit (2 allowed, 3rd blocked with 429)
            for _ in range(2):
                r_reset = client.post(
                    "/api/v1/auth/reset-password",
                    json={
                        "identifier": "user0@example.com",
                        "reset_code": "123456",
                        "new_password": "NewPassword123!",
                    },
                )
                assert r_reset.status_code == 400
            r_reset_blocked = client.post(
                "/api/v1/auth/reset-password",
                json={
                    "identifier": "user0@example.com",
                    "reset_code": "123456",
                    "new_password": "NewPassword123!",
                },
            )
            assert r_reset_blocked.status_code == 429
    finally:
        app.state.engine.dispose()


def test_demo_and_mock_pos_sync_paths_are_disabled(tmp_path: Path) -> None:
    app = create_app(_make_settings(tmp_path))
    try:
        with TestClient(app) as client:
            reg = client.post(
                "/api/v1/auth/register",
                json={
                    "identifier": "nokiot@example.com",
                    "password": "Password123!",
                    "full_name": "Chủ tiệm KiotViet",
                },
            )
            assert reg.status_code == 201
            headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

            # Demo activation endpoint removed
            assert client.post("/api/v1/pos-sync/demo", headers=headers).status_code == 404

            # Saving mock/test mode config rejected
            bad_cfg = client.put(
                "/api/v1/pos-sync/config",
                headers=headers,
                json={
                    "provider": "kiotviet",
                    "retailer_name": "mockshop",
                    "use_test_mode": True,
                },
            )
            assert bad_cfg.status_code == 400

            # Running or testing sync without real KiotViet credentials fails cleanly with 400
            assert client.post("/api/v1/pos-sync/test", headers=headers).status_code == 400
            assert client.post("/api/v1/pos-sync/run", headers=headers).status_code == 400
    finally:
        app.state.engine.dispose()


def test_production_rejects_placeholder_postgres_password(tmp_path: Path) -> None:
    cfg = _make_settings(
        tmp_path,
        app_env="production",
        database_url="postgresql+psycopg://retailpilot:change_me_strong_password@db:5432/retailpilot",
        app_public_url="https://retailpilot.example.com",
        cookie_secure=True,
    )
    errors = cfg.production_security_errors()
    assert any("change_me_strong_password" in err for err in errors)


def test_kiotviet_truncation_and_po_failure_surface_warnings_and_revenue_share(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json
    import urllib.error
    import urllib.parse
    from datetime import date, timedelta

    from api.services import pos_sync_service

    today = date.today()
    products = [
        {
            "id": 1,
            "code": "SKU-OK",
            "name": "Mì gói",
            "unit": "Thùng",
            "isActive": True,
            "inventories": [{"onHand": 10, "reserved": 0, "cost": 100000, "onOrder": 0}],
        },
        {
            "id": 2,
            "code": "SKU-NOCOST",
            "name": "Nước suối thiếu giá vốn",
            "unit": "Thùng",
            "isActive": True,
            "inventories": [{"onHand": 5, "reserved": 0, "cost": 0, "onOrder": 0}],
        },
    ]
    invoices = [
        {
            "id": 10,
            "code": "HD001",
            "status": 1,
            "purchaseDate": (today - timedelta(days=2)).isoformat() + "T10:00:00",
            "invoiceDetails": [
                {"productId": 1, "productCode": "SKU-OK", "quantity": 2, "price": 150000, "subTotal": 300000},
                {"productId": 2, "productCode": "SKU-NOCOST", "quantity": 1, "price": 100000, "subTotal": 100000},
            ],
        }
    ]

    class _FakeResp:
        def __init__(self, payload: dict) -> None:
            self._body = json.dumps(payload).encode("utf-8")

        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self) -> bytes:
            return self._body

    def _fake_urlopen(req, timeout=0):
        url = req.full_url
        if url == pos_sync_service.KIOTVIET_TOKEN_URL:
            return _FakeResp({"access_token": "tok"})
        parsed = urllib.parse.urlparse(url)
        if parsed.path == "/products":
            # Simulate reported total > fetched due to pagination ceiling (max_pages=1, page_size=2)
            return _FakeResp({"total": 999, "pageSize": 2, "data": products})
        if parsed.path == "/purchaseorders":
            raise urllib.error.HTTPError(url, 403, "Forbidden", hdrs=None, fp=None)
        if parsed.path == "/invoices":
            return _FakeResp({"total": len(invoices), "pageSize": 100, "data": invoices})
        return _FakeResp({"total": 0, "pageSize": 100, "data": []})

    monkeypatch.setattr("api.services.pos_sync_service.urllib.request.urlopen", _fake_urlopen)
    monkeypatch.setattr(pos_sync_service, "KIOTVIET_PAGE_SIZE", 2)
    monkeypatch.setattr(pos_sync_service, "KIOTVIET_MAX_PAGES", 1)

    diag: dict = {}
    mode, _sales, _stock, _terms = pos_sync_service.fetch_pos_bundle(
        provider="kiotviet",
        retailer_name="shopwarn",
        creds={"client_id": "cid", "client_secret": "csec"},
        use_test_mode=False,
        lookback_days=7,
        diagnostics_out=diag,
        sleep_fn=lambda _s: None,
    )
    assert mode == "live"
    assert diag["data_truncated"] is True
    assert diag["incoming_po_sync_status"] == "failed"
    assert len(diag["sync_warnings"]) >= 2
    assert any("phân trang" in w for w in diag["sync_warnings"])
    assert any("purchaseorders" in w for w in diag["sync_warnings"])
    # 300k analyzed out of 400k gross -> 75.0% revenue share
    assert diag["analyzed_revenue_share_pct"] == 75.0
