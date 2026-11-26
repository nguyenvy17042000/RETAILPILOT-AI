from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import Depends


def test_register_creates_clean_empty_trial_store(client):
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "identifier": "  LanAnh@Example.COM ",
            "password": "Password123!",
            "full_name": "Chị Lan",
            "store_name": "Tiệm tạp hóa Lan Anh",
            "business_type": "grocery",
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()

    assert body["access_token"]
    assert body["user"]["identifier"] == "lananh@example.com"
    assert body["user"]["full_name"] == "Chị Lan"
    assert "password_hash" not in body["user"]

    store = body["store"]
    assert store["name"] == "Tiệm tạp hóa Lan Anh"
    assert store["business_type"] == "grocery"
    assert store["is_demo_mode"] is False
    assert store["active_upload_id"] is None
    assert store["default_horizon_days"] == 7
    assert store["default_budget_vnd"] == 6_000_000
    assert store["ai_cloud_enabled"] is True
    assert store["ai_mask_cost"] is False

    sub = body["subscription"]
    assert sub["plan_code"] == "trial"
    assert sub["status"] == "trialing"
    trial_ends = datetime.fromisoformat(sub["trial_ends_at"])
    remaining = trial_ends - datetime.now(timezone.utc)
    assert timedelta(days=13) < remaining <= timedelta(days=14, minutes=1)

    assert "rp_session" in resp.cookies

    headers = {"Authorization": f"Bearer {body['access_token']}"}
    assert client.get("/api/v1/datasets", headers=headers).json() == []


def test_login_logout_me_and_cookie_auth(client, db_session):
    from api.auth import hash_password
    from api.models import Store, Subscription, User, utcnow

    # New registration enforces valid email and >= 8-char password
    assert (
        client.post(
            "/api/v1/auth/register",
            json={
                "identifier": "0901234567",
                "password": "Password123!",
                "full_name": "Anh Minh",
                "store_name": "Tạp hóa Minh",
            },
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/auth/register",
            json={
                "identifier": "anhminh@example.com",
                "password": "short7!",
                "full_name": "Anh Minh",
                "store_name": "Tạp hóa Minh",
            },
        ).status_code
        == 422
    )

    reg = client.post(
        "/api/v1/auth/register",
        json={
            "identifier": "anhminh@example.com",
            "password": "Password123!",
            "full_name": "Anh Minh",
            "store_name": "Tạp hóa Minh",
        },
    )
    assert reg.status_code == 201

    # Cookie from register should authenticate /auth/me without Bearer header
    me_cookie = client.get("/api/v1/auth/me")
    assert me_cookie.status_code == 200
    assert me_cookie.json()["user"]["identifier"] == "anhminh@example.com"

    # Logout clears rp_session cookie
    logout_resp = client.post("/api/v1/auth/logout")
    assert logout_resp.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401

    # Wrong password rejected without leaking existence
    bad_login = client.post(
        "/api/v1/auth/login",
        json={"identifier": "anhminh@example.com", "password": "WrongPassword!"},
    )
    assert bad_login.status_code == 401
    ghost_login = client.post(
        "/api/v1/auth/login",
        json={"identifier": "khongtontai@example.com", "password": "WrongPassword!"},
    )
    assert ghost_login.status_code == 401
    assert bad_login.json()["detail"] == ghost_login.json()["detail"]

    # Valid login sets cookie again and returns bearer token
    good_login = client.post(
        "/api/v1/auth/login",
        json={"identifier": " anhminh@example.com ", "password": "Password123!"},
    )
    assert good_login.status_code == 200
    login_body = good_login.json()
    assert login_body["access_token"]
    assert login_body["store"]["name"] == "Tạp hóa Minh"
    assert client.get("/api/v1/auth/me").status_code == 200

    # Legacy phone-identifier accounts can still log in seamlessly
    now = utcnow()
    legacy_user = User(
        identifier="0901234567",
        password_hash=hash_password("Password123!"),
        full_name="Cô Ba",
        role="owner",
        is_active=True,
        created_at=now,
    )
    db_session.add(legacy_user)
    db_session.flush()
    legacy_store = Store(
        owner_id=legacy_user.id,
        name="Tạp hóa Cô Ba",
        business_type="grocery",
        pos_source="standard",
        created_at=now,
    )
    db_session.add(legacy_store)
    db_session.flush()
    legacy_user.store_id = legacy_store.id
    db_session.add(
        Subscription(
            store_id=legacy_store.id,
            plan_code="trial",
            status="trialing",
            trial_ends_at=now + timedelta(days=14),
            updated_at=now,
        )
    )
    db_session.commit()

    legacy_login = client.post(
        "/api/v1/auth/login",
        json={"identifier": "0901234567", "password": "Password123!"},
    )
    assert legacy_login.status_code == 200
    assert legacy_login.json()["store"]["name"] == "Tạp hóa Cô Ba"


def test_duplicate_identifier_rejected_409(client):
    payload = {
        "identifier": "ChuTiem@Test.vn",
        "password": "Password123!",
        "full_name": "Chủ tiệm A",
        "store_name": "Tiệm A",
    }
    first = client.post("/api/v1/auth/register", json=payload)
    assert first.status_code == 201

    dup = client.post(
        "/api/v1/auth/register",
        json={**payload, "identifier": " chutiem@test.vn ", "store_name": "Tiệm B"},
    )
    assert dup.status_code == 409


def test_cross_tenant_isolation_and_store_update(client, auth_headers_factory):
    h1 = auth_headers_factory("0901111111", "Tiệm A")
    h2 = auth_headers_factory("0902222222", "Tiệm B")

    patch_resp = client.patch(
        "/api/v1/store",
        headers=h1,
        json={
            "name": "Tiệm A Mới",
            "default_budget_vnd": 9_000_000,
            "default_horizon_days": 14,
            "ai_cloud_enabled": False,
            "ai_mask_cost": True,
        },
    )
    assert patch_resp.status_code == 200
    s1 = patch_resp.json()
    assert s1["name"] == "Tiệm A Mới"
    assert s1["default_budget_vnd"] == 9_000_000
    assert s1["default_horizon_days"] == 14
    assert s1["ai_cloud_enabled"] is False
    assert s1["ai_mask_cost"] is True

    # Toggle back to full cloud AI
    toggle_resp = client.patch(
        "/api/v1/store",
        headers=h1,
        json={"ai_cloud_enabled": True, "ai_mask_cost": False},
    )
    assert toggle_resp.status_code == 200
    assert toggle_resp.json()["ai_cloud_enabled"] is True
    assert toggle_resp.json()["ai_mask_cost"] is False

    # Invalid horizon rejected
    bad_horizon = client.patch(
        "/api/v1/store",
        headers=h1,
        json={"default_horizon_days": 10},
    )
    assert bad_horizon.status_code == 422

    # Explicit JSON null values must return 422 instead of crashing with IntegrityError
    for null_payload in (
        {"name": None},
        {"default_horizon_days": None},
        {"ai_cloud_enabled": None},
    ):
        null_resp = client.patch("/api/v1/store", headers=h1, json=null_payload)
        assert null_resp.status_code == 422

    # Store B remains strictly isolated with defaults
    s2 = client.get("/api/v1/store", headers=h2).json()
    assert s2["name"] == "Tiệm B"
    assert s2["default_budget_vnd"] == 6_000_000
    assert s2["default_horizon_days"] == 7
    assert s2["ai_cloud_enabled"] is True
    assert s2["ai_mask_cost"] is False


def test_pricing_and_upgrade_request(client, auth_headers_factory):
    # Public pricing endpoint without auth
    pricing_resp = client.get("/api/v1/pricing")
    assert pricing_resp.status_code == 200
    pricing = pricing_resp.json()
    plan_map = {p["plan_code"]: p for p in pricing["plans"]}
    assert plan_map["starter_monthly"]["price_vnd"] == 199_000
    assert plan_map["starter_yearly"]["price_vnd"] == 1_990_000
    assert pricing["vietqr"]["bank_name"] == "Vietcombank"
    assert pricing["vietqr"]["account_no"] == "1029384756"
    assert pricing["vietqr"]["account_name"] == "CONG TY RETAILPILOT"

    # Clear cookies/auth for clean auth header usage
    headers = auth_headers_factory("0904444444", "Tiệm Nâng Cấp")
    req_resp = client.post(
        "/api/v1/subscription/upgrade-request",
        headers=headers,
        json={"plan_code": "starter_yearly", "note": "Đã chuyển khoản VietQR sáng nay"},
    )
    assert req_resp.status_code == 200
    sub = req_resp.json()
    assert sub["status"] == "trialing"
    assert "starter_yearly" in sub["upgrade_request_note"]
    assert "Đã chuyển khoản VietQR sáng nay" in sub["upgrade_request_note"]
    assert sub["upgrade_requested_at"] is not None


def test_expired_trial_returns_402_on_gated_route(
    app, client, db_session, auth_headers_factory, test_settings
):
    from api.auth import effective_subscription_status, require_active_subscription
    from api.models import Subscription

    @app.get("/api/v1/_test_gated")
    def _test_gated_route(sub: Subscription = Depends(require_active_subscription)):
        return {"ok": True, "status": sub.status}

    headers = auth_headers_factory("0903333333", "Tiệm Hết Hạn")
    assert client.get("/api/v1/_test_gated", headers=headers).status_code == 200

    store_id = client.get("/api/v1/auth/me", headers=headers).json()["store"]["id"]
    sub = db_session.query(Subscription).filter(Subscription.store_id == store_id).one()
    sub.trial_ends_at = datetime.now(timezone.utc) - timedelta(days=1)
    db_session.commit()

    sub_resp = client.get("/api/v1/subscription", headers=headers)
    assert sub_resp.status_code == 200
    assert sub_resp.json()["status"] == "expired"

    me_resp = client.get("/api/v1/auth/me", headers=headers)
    assert me_resp.status_code == 200
    assert me_resp.json()["subscription"]["status"] == "expired"

    gated_resp = client.get("/api/v1/_test_gated", headers=headers)
    assert gated_resp.status_code == 402

    # Admin activation restores gated access
    act = client.post(
        f"/api/v1/admin/subscriptions/{store_id}/activate",
        headers={"X-Admin-Key": test_settings.admin_api_key},
        json={"plan_code": "starter_yearly"},
    )
    assert act.status_code == 200
    assert act.json()["status"] == "active"
    assert client.get("/api/v1/_test_gated", headers=headers).status_code == 200

    # Direct helper check with naive past datetime
    naive_expired = Subscription(
        store_id=store_id,
        plan_code="trial",
        status="trialing",
        trial_ends_at=datetime(2020, 1, 1, 0, 0, 0),
    )
    assert effective_subscription_status(naive_expired) == "expired"


def test_admin_activate_subscription_and_reset_password_and_reject_bad_key(
    client, db_session, auth_headers_factory, test_settings
):
    from api.models import Subscription

    headers = auth_headers_factory("admintest@example.com", "Tiệm Admin Test", password="OldPassword123!")
    me = client.get("/api/v1/auth/me", headers=headers).json()
    store_id = me["store"]["id"]
    user_id = me["user"]["id"]

    # Expire trial first
    sub = db_session.query(Subscription).filter(Subscription.store_id == store_id).one()
    sub.trial_ends_at = datetime.now(timezone.utc) - timedelta(hours=2)
    db_session.commit()

    # Reject missing, empty, or wrong X-Admin-Key
    for bad_headers in [
        {},
        {"X-Admin-Key": ""},
        {"X-Admin-Key": "wrong-admin-key"},
    ]:
        r_act = client.post(
            f"/api/v1/admin/subscriptions/{store_id}/activate",
            headers=bad_headers,
            json={"plan_code": "starter_monthly"},
        )
        assert r_act.status_code == 403

        r_pwd = client.post(
            f"/api/v1/admin/users/{user_id}/reset-password",
            headers=bad_headers,
            json={"new_password": "TempPassword999!"},
        )
        assert r_pwd.status_code == 403

    admin_headers = {"X-Admin-Key": test_settings.admin_api_key}

    # Activate subscription
    act_resp = client.post(
        f"/api/v1/admin/subscriptions/{store_id}/activate",
        headers=admin_headers,
        json={"plan_code": "starter_monthly"},
    )
    assert act_resp.status_code == 200
    act_body = act_resp.json()
    assert act_body["status"] == "active"
    assert act_body["plan_code"] == "starter_monthly"
    assert act_body["current_period_end"] is not None

    # Subscription endpoint now reports active
    assert client.get("/api/v1/subscription", headers=headers).json()["status"] == "active"

    # Reset user password
    reset_resp = client.post(
        f"/api/v1/admin/users/{user_id}/reset-password",
        headers=admin_headers,
        json={"new_password": "TempPassword999!"},
    )
    assert reset_resp.status_code == 200

    # Old password fails, new password succeeds
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"identifier": "admintest@example.com", "password": "OldPassword123!"},
        ).status_code
        == 401
    )
    new_login = client.post(
        "/api/v1/auth/login",
        json={"identifier": "admintest@example.com", "password": "TempPassword999!"},
    )
    assert new_login.status_code == 200
    assert new_login.json()["user"]["id"] == user_id


def test_missing_static_asset_returns_404_not_spa_html(client):
    from api.config import PROJECT_ROOT

    index_html = (PROJECT_ROOT / "web" / "dist" / "index.html").resolve()
    if not index_html.is_file():
        return

    missing_js = client.get("/assets/nonexistent.js")
    assert missing_js.status_code == 404
    assert "text/html" not in missing_js.headers.get("content-type", "").lower()

    missing_icon = client.get("/icons/nonexistent.svg")
    assert missing_icon.status_code == 404
    assert "text/html" not in missing_icon.headers.get("content-type", "").lower()

    spa_route = client.get("/login")
    assert spa_route.status_code == 200
    assert "text/html" in spa_route.headers.get("content-type", "").lower()


def test_register_without_store_name_uses_default_store_name(client):
    omitted_resp = client.post(
        "/api/v1/auth/register",
        json={
            "identifier": "khongtencuahang@example.com",
            "password": "Password123!",
            "full_name": "Chị Mai",
            "business_type": "grocery",
            "pos_source": "kiotviet",
        },
    )
    assert omitted_resp.status_code == 201, omitted_resp.text
    assert omitted_resp.json()["store"]["name"] == "Cửa hàng của bạn"

    blank_resp = client.post(
        "/api/v1/auth/register",
        json={
            "identifier": "khoangtrang@example.com",
            "password": "Password123!",
            "full_name": "Anh Hùng",
            "store_name": "   ",
        },
    )
    assert blank_resp.status_code == 201, blank_resp.text
    assert blank_resp.json()["store"]["name"] == "Cửa hàng của bạn"
