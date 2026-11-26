from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import inspect

from api.config import Settings
from api.main import create_app


def _make_client(tmp_path: Path, db_name: str = "admin_console.db") -> tuple[TestClient, Any]:
    storage_dir = tmp_path / "storage"
    storage_dir.mkdir(parents=True, exist_ok=True)
    settings = Settings(
        database_url=f"sqlite:///{(tmp_path / db_name).as_posix()}",
        jwt_secret="test-jwt-secret-key-at-least-32-bytes-long",
        admin_api_key="test-admin-secret-key",
        admin_email="admin@retailpilot.vn",
        admin_password="AdminPassword123!",
        admin_full_name="Quản trị hệ thống",
        storage_dir=storage_dir,
    )
    app = create_app(settings)
    return TestClient(app), app


def _login_admin(client: TestClient) -> tuple[dict[str, str], dict[str, Any]]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"identifier": "admin@retailpilot.vn", "password": "AdminPassword123!"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body


def _register_owner(
    client: TestClient,
    identifier: str = "owner@example.com",
    store_name: str = "Tạp hóa Cô Lan",
    full_name: str = "Chị Lan",
) -> tuple[dict[str, str], dict[str, Any]]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "identifier": identifier,
            "password": "Password123!",
            "full_name": full_name,
            "store_name": store_name,
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body


def test_additive_migrations_add_subscription_vip_columns_and_admin_audit_logs_table(tmp_path: Path) -> None:
    client, app = _make_client(tmp_path, "migrations_admin.db")
    try:
        insp = inspect(app.state.engine)
        sub_cols = {c["name"] for c in insp.get_columns("subscriptions")}
        assert "is_lifetime" in sub_cols
        assert "custom_ai_quota_monthly" in sub_cols
        assert "admin_note" in sub_cols
        assert "admin_audit_logs" in set(insp.get_table_names())
    finally:
        client.close()
        app.state.engine.dispose()


def test_vip_lifetime_plan_unlimited_ai_and_custom_quota_override(tmp_path: Path) -> None:
    client, app = _make_client(tmp_path, "vip_quota.db")
    try:
        admin_headers, _ = _login_admin(client)
        owner_headers, owner_data = _register_owner(client, identifier="vipshop@example.com")
        store_id = owner_data["store"]["id"]

        # Grant lifetime VIP with admin note
        vip_resp = client.post(
            f"/api/v1/admin/subscriptions/{store_id}/activate",
            headers=admin_headers,
            json={
                "plan_code": "vip",
                "is_lifetime": True,
                "admin_note": "Đối tác chiến lược VIP",
            },
        )
        assert vip_resp.status_code == 200, vip_resp.text
        vip_sub = vip_resp.json()
        assert vip_sub["plan_code"] == "vip"
        assert vip_sub["status"] == "active"
        assert vip_sub["is_lifetime"] is True
        assert vip_sub["current_period_end"] is None
        assert vip_sub["admin_note"] == "Đối tác chiến lược VIP"

        # Customer /subscription and /copilot/usage reflect VIP + unlimited AI
        sub_me = client.get("/api/v1/subscription", headers=owner_headers)
        assert sub_me.status_code == 200, sub_me.text
        assert sub_me.json()["plan_code"] == "vip"
        assert sub_me.json()["is_lifetime"] is True

        usage = client.get("/api/v1/copilot/usage", headers=owner_headers)
        assert usage.status_code == 200, usage.text
        usage_body = usage.json()
        assert usage_body["plan_code"] == "vip"
        assert usage_body["monthly_limit"] == 0
        assert usage_body["is_unlimited"] is True

        # Admin sets custom AI quota = 2500 on this store
        quota_resp = client.patch(
            f"/api/v1/admin/subscriptions/{store_id}/quota",
            headers=admin_headers,
            json={"custom_ai_quota_monthly": 2500, "admin_note": "Giới hạn đặc biệt 2500"},
        )
        assert quota_resp.status_code == 200, quota_resp.text
        assert quota_resp.json()["custom_ai_quota_monthly"] == 2500

        usage_custom = client.get("/api/v1/copilot/usage", headers=owner_headers)
        assert usage_custom.status_code == 200
        assert usage_custom.json()["monthly_limit"] == 2500
        assert usage_custom.json()["is_unlimited"] is False

        # Reset custom quota back to None -> VIP returns to unlimited
        reset_quota = client.patch(
            f"/api/v1/admin/subscriptions/{store_id}/quota",
            headers=admin_headers,
            json={"custom_ai_quota_monthly": None},
        )
        assert reset_quota.status_code == 200, reset_quota.text
        usage_back = client.get("/api/v1/copilot/usage", headers=owner_headers)
        assert usage_back.json()["monthly_limit"] == 0
        assert usage_back.json()["is_unlimited"] is True
    finally:
        client.close()
        app.state.engine.dispose()


def test_subscription_stacking_renewal_and_revoke_lifecycle(tmp_path: Path) -> None:
    client, app = _make_client(tmp_path, "sub_lifecycle.db")
    try:
        admin_headers, _ = _login_admin(client)
        owner_headers, owner_data = _register_owner(client, identifier="renew@example.com")
        store_id = owner_data["store"]["id"]

        # Activate 30-day monthly plan
        r1 = client.post(
            f"/api/v1/admin/subscriptions/{store_id}/activate",
            headers=admin_headers,
            json={"plan_code": "starter_monthly", "period_days": 30},
        )
        assert r1.status_code == 200, r1.text
        end1 = datetime.fromisoformat(r1.json()["current_period_end"])
        assert 29 <= r1.json()["days_remaining"] <= 31

        # Extending with another 30 days stacks onto existing end date (~60 days total)
        r2 = client.post(
            f"/api/v1/admin/subscriptions/{store_id}/activate",
            headers=admin_headers,
            json={"plan_code": "starter_monthly", "period_days": 30, "extend_existing": True},
        )
        assert r2.status_code == 200, r2.text
        end2 = datetime.fromisoformat(r2.json()["current_period_end"])
        assert timedelta(days=29, hours=23) <= (end2 - end1) <= timedelta(days=30, hours=1)
        assert 59 <= r2.json()["days_remaining"] <= 61

        # Revoke to expired -> blocks paywalled endpoints (402)
        rev_exp = client.post(
            f"/api/v1/admin/subscriptions/{store_id}/revoke",
            headers=admin_headers,
            json={"target": "expired", "reason": "Kích hoạt nhầm"},
        )
        assert rev_exp.status_code == 200, rev_exp.text
        assert rev_exp.json()["status"] == "expired"
        assert rev_exp.json()["is_lifetime"] is False
        assert client.post("/api/v1/pos-sync/run", headers=owner_headers).status_code == 402

        # Revoke/reset back to 14-day trial -> unblocks store
        rev_trial = client.post(
            f"/api/v1/admin/subscriptions/{store_id}/revoke",
            headers=admin_headers,
            json={"target": "trial", "trial_days": 14, "reason": "Cấp lại dùng thử"},
        )
        assert rev_trial.status_code == 200, rev_trial.text
        assert rev_trial.json()["plan_code"] == "trial"
        assert rev_trial.json()["status"] == "trialing"
        assert 13 <= rev_trial.json()["days_remaining"] <= 14
    finally:
        client.close()
        app.state.engine.dispose()


def test_locking_store_owner_also_blocks_store_staff_login_and_tokens(tmp_path: Path) -> None:
    client, app = _make_client(tmp_path, "owner_lock_staff.db")
    try:
        admin_headers, _ = _login_admin(client)
        _owner_headers, owner_data = _register_owner(client, identifier="shopowner@example.com")
        owner_id = owner_data["user"]["id"]
        store_id = owner_data["store"]["id"]

        # Create a staff user for that store via Admin Users API
        staff_create = client.post(
            "/api/v1/admin/users",
            headers=admin_headers,
            json={
                "identifier": "staff1@example.com",
                "password": "StaffPassword123!",
                "full_name": "Nhân viên Bán Hàng",
                "role": "staff",
                "store_id": store_id,
            },
        )
        assert staff_create.status_code == 201, staff_create.text

        # Staff logs in successfully while owner is active
        staff_login = client.post(
            "/api/v1/auth/login",
            json={"identifier": "staff1@example.com", "password": "StaffPassword123!"},
        )
        assert staff_login.status_code == 200, staff_login.text
        staff_headers = {"Authorization": f"Bearer {staff_login.json()['access_token']}"}
        assert client.get("/api/v1/auth/me", headers=staff_headers).status_code == 200

        # Admin locks the owner -> staff active token rejected (401) & staff login rejected (403)
        lock_resp = client.patch(
            f"/api/v1/admin/users/{owner_id}/status",
            headers=admin_headers,
            json={"is_active": False},
        )
        assert lock_resp.status_code == 200, lock_resp.text
        assert client.get("/api/v1/auth/me", headers=staff_headers).status_code == 401
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"identifier": "staff1@example.com", "password": "StaffPassword123!"},
            ).status_code
            == 403
        )

        # Unlocking owner restores staff login automatically
        unlock_resp = client.patch(
            f"/api/v1/admin/users/{owner_id}/status",
            headers=admin_headers,
            json={"is_active": True},
        )
        assert unlock_resp.status_code == 200
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"identifier": "staff1@example.com", "password": "StaffPassword123!"},
            ).status_code
            == 200
        )
    finally:
        client.close()
        app.state.engine.dispose()


def test_admin_users_crud_store_delete_transactions_and_audit_logs(tmp_path: Path) -> None:
    client, app = _make_client(tmp_path, "admin_crud_audit.db")
    try:
        admin_headers, admin_login = _login_admin(client)
        admin_id = admin_login["user"]["id"]

        # 1. Admin creates a new VIP owner directly
        created_owner = client.post(
            "/api/v1/admin/users",
            headers=admin_headers,
            json={
                "identifier": "vipclient@example.com",
                "password": "Password123!",
                "full_name": "Chị Hoa VIP",
                "role": "owner",
                "store_name": "Tạp hóa Hoa VIP",
                "initial_plan_code": "vip",
            },
        )
        assert created_owner.status_code == 201, created_owner.text
        owner_row = created_owner.json()
        assert owner_row["role"] == "owner"
        assert owner_row["store_name"] == "Tạp hóa Hoa VIP"
        assert owner_row["plan_code"] == "vip"
        vip_store_id = owner_row["store_id"]
        vip_owner_id = owner_row["id"]

        # 2. Admin creates a second admin account
        created_admin = client.post(
            "/api/v1/admin/users",
            headers=admin_headers,
            json={
                "identifier": "ops.admin@retailpilot.vn",
                "password": "OpsPassword123!",
                "full_name": "Admin Vận Hành",
                "role": "admin",
            },
        )
        assert created_admin.status_code == 201, created_admin.text
        ops_admin_id = created_admin.json()["id"]

        # 3. List all users with search & role filters
        all_users = client.get("/api/v1/admin/users", headers=admin_headers)
        assert all_users.status_code == 200, all_users.text
        assert len(all_users.json()["users"]) == 3

        only_admins = client.get("/api/v1/admin/users?role=admin", headers=admin_headers)
        assert only_admins.status_code == 200
        assert len(only_admins.json()["users"]) == 2

        search_hoa = client.get("/api/v1/admin/users?q=Hoa", headers=admin_headers)
        assert search_hoa.status_code == 200
        assert [u["identifier"] for u in search_hoa.json()["users"]] == ["vipclient@example.com"]

        # 4. Update user details (name & email)
        patch_user = client.patch(
            f"/api/v1/admin/users/{vip_owner_id}",
            headers=admin_headers,
            json={"full_name": "Chị Hoa VIP Updated", "identifier": "viphoa.new@example.com"},
        )
        assert patch_user.status_code == 200, patch_user.text
        assert patch_user.json()["full_name"] == "Chị Hoa VIP Updated"
        assert patch_user.json()["identifier"] == "viphoa.new@example.com"

        # 5. Self-delete & self-demotion protection
        assert client.delete(f"/api/v1/admin/users/{admin_id}", headers=admin_headers).status_code == 400
        assert (
            client.patch(
                f"/api/v1/admin/users/{admin_id}",
                headers=admin_headers,
                json={"role": "owner"},
            ).status_code
            == 400
        )

        # Deleting owner without cascade_store is rejected so no orphan store is left
        assert client.delete(f"/api/v1/admin/users/{vip_owner_id}", headers=admin_headers).status_code == 400

        # Delete second admin succeeds
        del_ops = client.delete(f"/api/v1/admin/users/{ops_admin_id}", headers=admin_headers)
        assert del_ops.status_code == 200, del_ops.text

        # Simulate VietQR payment & verify transactions + revenue stats
        sim = client.post(
            "/api/v1/admin/webhooks/simulate-vietqr",
            headers=admin_headers,
            json={"store_id": vip_store_id, "plan_code": "starter_yearly"},
        )
        assert sim.status_code == 200, sim.text

        txs = client.get("/api/v1/admin/transactions", headers=admin_headers)
        assert txs.status_code == 200, txs.text
        tx_body = txs.json()
        assert tx_body["total_revenue_vnd"] == 1_990_000
        assert tx_body["revenue_this_month_vnd"] == 1_990_000
        assert len(tx_body["transactions"]) == 1
        assert tx_body["transactions"][0]["store_name"] == "Tạp hóa Hoa VIP"

        # Overview includes VIP/revenue metrics AND preserves no staff_count on store rows
        ov = client.get("/api/v1/admin/overview", headers=admin_headers)
        assert ov.status_code == 200, ov.text
        ov_body = ov.json()
        assert ov_body["total_users"] == 2
        assert ov_body["total_revenue_vnd"] == 1_990_000
        assert "staff_count" not in ov_body["stores"][0]

        # Delete store cascades cleanly (including owner user)
        del_store = client.delete(
            f"/api/v1/admin/stores/{vip_store_id}?delete_users=true",
            headers=admin_headers,
        )
        assert del_store.status_code == 200, del_store.text
        assert client.get("/api/v1/admin/overview", headers=admin_headers).json()["total_stores"] == 0

        # Audit logs recorded every admin mutation with real actor_identifier
        logs_resp = client.get("/api/v1/admin/audit-logs?limit=50", headers=admin_headers)
        assert logs_resp.status_code == 200, logs_resp.text
        logs = logs_resp.json()["logs"]
        actions = [entry["action"] for entry in logs]
        assert "user.create" in actions
        assert "user.update" in actions
        assert "user.delete" in actions
        assert "vietqr.simulate" in actions
        assert "store.delete" in actions
        assert all(entry["actor_identifier"] == "admin@retailpilot.vn" for entry in logs)
    finally:
        client.close()
        app.state.engine.dispose()
