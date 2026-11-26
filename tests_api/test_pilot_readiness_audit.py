"""Final Pilot Readiness Audit — Direct API Security, Idempotency, Scheduler, Backup & Logic Tests.

Proves every P0/P1 release hardening guarantee directly at the API/service level without
touching production databases or external KiotViet APIs.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import urllib.error

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select

from api.auth import create_access_token, hash_password
from api.config import Settings
from api.main import create_app
from api.models import (
    AnalysisSnapshot,
    ChatSession,
    DatasetUpload,
    PosConnection,
    PurchaseOrder,
    Store,
    StoreMemory,
    Subscription,
    User,
    utcnow,
)
from api.services.copilot_agent import _build_agent_system_prompt
from api.services.copilot_tools import (
    CopilotToolContext,
    tool_compare_skus,
    tool_get_inventory_summary,
    tool_lookup_sku,
    tool_query_products,
    tool_simulate_budget_plan,
)
from api.services.engine_adapter import scale_horizon_items
from api.services.morning_digest_service import run_due_morning_digests
from api.services.pos_sync_service import _sapo_get_json, encrypt_credentials
from api.services.rate_limit import extract_client_ip
from scripts.sqlite_backup_restore import check_integrity, online_backup, restore_backup
from src.optimizer import ScenarioParams, solve_ortools_mip


def _make_test_app(tmp_path: Path, name: str = "audit.db", **extra_settings):
    db_file = tmp_path / name
    storage_dir = tmp_path / "storage"
    storage_dir.mkdir(parents=True, exist_ok=True)
    cfg = Settings(
        database_url=f"sqlite:///{db_file}",
        storage_dir=str(storage_dir),
        jwt_secret="test-jwt-secret-key-at-least-32-bytes-long-012345",
        credential_encryption_key="test-cred-enc-key-at-least-32-bytes-long-67890",
        admin_api_key="test-admin-secret-key-32-bytes-long-abcdef",
        payment_webhook_secret="test-webhook-secret-32-bytes-long-xyz123",
        expose_dev_reset_code=True,
        email_provider="console",
        pos_sync_scheduler_enabled=False,
        app_public_url="http://testserver",
        cors_origins=["http://testserver", "http://localhost:5173"],
        **extra_settings,
    )
    app = create_app(cfg)
    return app, db_file, cfg


def _seed_store_with_snapshot(
    SessionLocal,
    email: str,
    store_name: str,
    *,
    role: str = "owner",
    sub_status: str = "active",
    expired: bool = False,
    lead_days: int = 2,
    n_skus: int = 12,
):
    now = utcnow()
    with SessionLocal() as db:
        user = User(
            identifier=email,
            full_name=f"Chủ {store_name}",
            password_hash=hash_password("PilotPass123!"),
            role=role,
            is_active=True,
        )
        db.add(user)
        db.flush()
        store = Store(
            owner_id=user.id,
            name=store_name,
            default_budget_vnd=50_000_000,
            default_horizon_days=7,
            is_demo_mode=False,
            ai_cloud_enabled=False,
            ai_mask_cost=True,
            morning_digest_enabled=True,
            morning_digest_hour_vn=7,
        )
        db.add(store)
        db.flush()
        user.store_id = store.id

        end_dt = (now - timedelta(days=2)) if expired else (now + timedelta(days=20))
        sub = Subscription(
            store_id=store.id,
            plan_code="starter_monthly" if sub_status == "active" else "trial",
            status=sub_status,
            trial_ends_at=end_dt if sub_status == "trialing" else (now - timedelta(days=5)),
            current_period_end=end_dt if sub_status == "active" else None,
        )
        db.add(sub)

        sku_rows = []
        fc_rows = []
        stock_vals = {}
        matched_stock = {}
        matched_terms = {}
        ready_skus = []
        for i in range(1, n_skus + 1):
            sku = f"SKU-{i:03d}"
            ready_skus.append(sku)
            sku_rows.append(
                {
                    "sku": sku,
                    "product_name": f"Mặt hàng {i} giá 150.000đ",
                    "unit": "Thùng",
                    "total_qty": 300.0,
                    "total_revenue": 36_000_000.0,
                    "avg_unit_price": 120_000.0,
                    "ref_price": 120_000.0,
                    "ref_cost": 90_000.0,
                    "has_valid_cost": True,
                    "active_complete_months": 8,
                    "baseline_v1_avg": 60.0,
                    "baseline_v1_demand": 60,
                }
            )
            fc_rows.append(
                {
                    "sku": sku,
                    "forecast_expected": 60.0,
                    "forecast_conservative": 50.0,
                    "forecast_optimistic": 70.0,
                    "selected_source": "AI",
                }
            )
            stock_vals[sku] = 1.0  # low stock!
            matched_stock[sku] = {
                "unit": "Thùng",
                "qty": 1.0,
                "incoming": 0.0,
                "arrival": None,
                "stock_unit_cost": 90_000.0,
            }
            matched_terms[sku] = {
                "sku": sku,
                "unit": "Thùng",
                "price": 90_000.0,
                "supplier": "NCC Ánh Dương",
                "lead_days": lead_days,
                "pack_size": 1,
                "moq": 1,
            }

        up = DatasetUpload(
            store_id=store.id,
            data_sha256=f"sha-{store.id}",
            status="ready",
            filenames_json={"sales": "s.xlsx"},
            storage_dir="test",
            has_terms_file=True,
            inventory_confirmed=True,
            purchase_terms_confirmed=True,
            stock_date="2026-11-24",
            created_at=now,
        )
        db.add(up)
        db.flush()
        snap = AnalysisSnapshot(
            store_id=store.id,
            upload_id=up.id,
            overview_json={"date_max": "2026-11-24", "monthly_summary": []},
            sku_summary_json=sku_rows,
            forecast_json={
                "target_period": "2026-12",
                "complete_months": ["2026-04", "2026-05", "2026-06", "2026-07", "2026-08", "2026-09", "2026-10"],
                "sku_forecasts": fc_rows,
                "tier_b_forecasts": [],
                "partial_actuals": [],
            },
            stock_and_terms_json={
                "ready_skus": ready_skus,
                "stock_values": stock_vals,
                "matched_stock": matched_stock,
                "matched_terms": matched_terms,
            },
            created_at=now,
        )
        db.add(snap)
        db.flush()
        store.active_upload_id = up.id
        db.commit()
        return user.id, store.id


def test_jwt_revocation_on_logout_and_password_reset_and_otp_invalidation(tmp_path: Path) -> None:
    app, _, cfg = _make_test_app(tmp_path, "jwt_revoke.db")
    with TestClient(app) as client:
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "identifier": "revoke.owner@example.com",
                "password": "Password123!",
                "full_name": "Chủ Revoke",
                "store_name": "Tiệm Revoke",
            },
        )
        assert reg.status_code == 201
        tok1 = reg.json()["access_token"]
        h1 = {"Authorization": f"Bearer {tok1}"}
        assert client.get("/api/v1/auth/me", headers=h1).status_code == 200

        # Logout revokes active JWT server-side
        assert client.post("/api/v1/auth/logout", headers=h1).status_code == 200
        assert client.get("/api/v1/auth/me", headers=h1).status_code == 401

        # Re-login issues token with incremented tv
        login = client.post(
            "/api/v1/auth/login",
            json={"identifier": "revoke.owner@example.com", "password": "Password123!"},
        )
        assert login.status_code == 200
        tok2 = login.json()["access_token"]
        h2 = {"Authorization": f"Bearer {tok2}"}
        assert client.get("/api/v1/auth/me", headers=h2).status_code == 200

        # Request 2 OTPs -> OTP #1 MUST be invalidated immediately when OTP #2 is issued
        f1 = client.post("/api/v1/auth/forgot-password", json={"identifier": "revoke.owner@example.com"})
        code1 = f1.json()["dev_reset_code"]
        f2 = client.post("/api/v1/auth/forgot-password", json={"identifier": "revoke.owner@example.com"})
        code2 = f2.json()["dev_reset_code"]
        assert code1 and code2

        bad_reset = client.post(
            "/api/v1/auth/reset-password",
            json={"identifier": "revoke.owner@example.com", "reset_code": code1, "new_password": "NewPassword456!"},
        )
        assert bad_reset.status_code == 400

        ok_reset = client.post(
            "/api/v1/auth/reset-password",
            json={"identifier": "revoke.owner@example.com", "reset_code": code2, "new_password": "NewPassword456!"},
        )
        assert ok_reset.status_code == 200

        # Active JWT tok2 MUST be revoked after password reset
        assert client.get("/api/v1/auth/me", headers=h2).status_code == 401


def test_csrf_origin_guard_blocks_cross_site_cookie_mutations(tmp_path: Path) -> None:
    app, _, _ = _make_test_app(tmp_path, "csrf.db")
    with TestClient(app) as client:
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "identifier": "csrf.owner@example.com",
                "password": "Password123!",
                "full_name": "Chủ CSRF",
                "store_name": "Tiệm CSRF",
            },
        )
        assert reg.status_code == 201
        # Cookie rp_session is automatically set on client.cookies!
        evil_resp = client.patch(
            "/api/v1/store",
            json={"name": "Hacked Store"},
            headers={"Origin": "https://evil-attacker.example"},
        )
        assert evil_resp.status_code == 403

        evil_ref = client.post(
            "/api/v1/auth/logout",
            headers={"Referer": "https://evil-attacker.example/phish.html"},
        )
        assert evil_ref.status_code == 403

        # Same-origin succeeds
        ok_resp = client.patch(
            "/api/v1/store",
            json={"name": "Tiệm Hợp Lệ"},
            headers={"Origin": "http://testserver"},
        )
        assert ok_resp.status_code == 200
        assert ok_resp.json()["name"] == "Tiệm Hợp Lệ"


def test_rate_limit_blocks_header_spoofing_from_untrusted_public_peer() -> None:
    class _Client:
        def __init__(self, host: str) -> None:
            self.host = host

    class _Req:
        def __init__(self, host: str, headers: dict[str, str]) -> None:
            self.client = _Client(host)
            self.headers = headers

    # Untrusted public peer attempting to spoof CF-Connecting-IP / X-Forwarded-For
    spoof_req = _Req("203.0.113.55", {"CF-Connecting-IP": "1.2.3.4", "X-Forwarded-For": "5.6.7.8"})
    assert extract_client_ip(spoof_req) == "203.0.113.55"

    # Trusted local reverse proxy (Cloudflared / Caddy on 127.0.0.1) DOES honor CF-Connecting-IP
    proxy_req = _Req("127.0.0.1", {"CF-Connecting-IP": "198.51.100.9"})
    assert extract_client_ip(proxy_req) == "198.51.100.9"


def test_direct_api_tenant_isolation_all_sensitive_resources(tmp_path: Path) -> None:
    app, _, cfg = _make_test_app(tmp_path, "isolation.db")
    SessionLocal = app.state.session_factory
    uid_a, sid_a = _seed_store_with_snapshot(SessionLocal, "a@example.com", "Tiệm A")
    uid_b, sid_b = _seed_store_with_snapshot(SessionLocal, "b@example.com", "Tiệm B")
    hdr_a = {"Authorization": f"Bearer {create_access_token(uid_a, settings=cfg, store_id=sid_a)}"}
    hdr_b = {"Authorization": f"Bearer {create_access_token(uid_b, settings=cfg, store_id=sid_b)}"}

    with TestClient(app) as client:
        # Store A creates PO, chat session, and store memory
        po_resp = client.post("/api/v1/orders", headers=hdr_a, json={"horizon_days": 7, "preset_mode": "balanced"})
        assert po_resp.status_code == 201
        po_id = po_resp.json()["id"]

        sess_resp = client.post("/api/v1/copilot/sessions", headers=hdr_a, json={"title": "Bí mật A"})
        assert sess_resp.status_code == 201
        sess_id = sess_resp.json()["id"]

        mem_resp = client.post(
            "/api/v1/copilot/memories",
            headers=hdr_a,
            json={"category": "purchasing_rule", "content": "Luôn giữ quỹ 10 triệu"},
        )
        assert mem_resp.status_code == 201
        mem_id = mem_resp.json()["id"]

        # Store B probes EVERY Store A resource directly -> ALL must be 404/403!
        for method, url, payload in [
            ("GET", f"/api/v1/orders/{po_id}", None),
            ("DELETE", f"/api/v1/orders/{po_id}", None),
            ("GET", f"/api/v1/orders/{po_id}/zalo-text", None),
            ("GET", f"/api/v1/orders/{po_id}/export/excel", None),
            ("GET", f"/api/v1/orders/{po_id}/export/kiotviet-excel", None),
            ("GET", f"/api/v1/orders/{po_id}/export/pdf", None),
            ("POST", f"/api/v1/orders/{po_id}/push-kiotviet", {"supplier": "NCC Ánh Dương"}),
            ("POST", f"/api/v1/orders/{po_id}/reconcile-kiotviet", {}),
            ("GET", f"/api/v1/copilot/sessions/{sess_id}/messages", None),
            ("DELETE", f"/api/v1/copilot/sessions/{sess_id}", None),
            ("DELETE", f"/api/v1/copilot/memories/{mem_id}", None),
        ]:
            r = client.request(method, url, headers=hdr_b, json=payload)
            assert r.status_code in {403, 404}, f"B accessed A's {method} {url}: {r.status_code}"


def test_ai_mask_cost_blocks_margin_roi_and_system_prompt_prices(tmp_path: Path) -> None:
    app, _, _ = _make_test_app(tmp_path, "ai_mask.db")
    SessionLocal = app.state.session_factory
    uid, sid = _seed_store_with_snapshot(SessionLocal, "mask@example.com", "Tiệm 0912345678 500.000đ")
    with SessionLocal() as db:
        store = db.get(Store, sid)
        user = db.get(User, uid)
        snap = db.scalar(select(AnalysisSnapshot).where(AnalysisSnapshot.store_id == sid))
        assert store and user and snap
        snap_dict = {
            "overview": snap.overview_json,
            "monthly_summary": [],
            "sku_summary": snap.sku_summary_json,
            "forecast": snap.forecast_json,
            "stock_and_terms": snap.stock_and_terms_json,
            "stock_date": "2026-11-24",
            "inventory_confirmed": True,
        }
        items, meta = scale_horizon_items(snap_dict, horizon_days=7, risk_level="expected")
        ctx = CopilotToolContext(
            db=db,
            store=store,
            user_role="owner",
            items=items,
            meta=meta,
            snapshot_dict=snap_dict,
            horizon_days=7,
            mask_cost_for_llm=True,
            user=user,
        )

        # Check ALL 5 tools with for_llm=True when mask_cost_for_llm=True
        for payload in (
            tool_lookup_sku(ctx, "SKU-001", for_llm=True),
            tool_get_inventory_summary(ctx, for_llm=True),
            tool_query_products(ctx, for_llm=True).llm_payload,
            tool_compare_skus(ctx, ["SKU-001", "SKU-002"], for_llm=True).llm_payload,
            tool_simulate_budget_plan(ctx, budget_vnd=5_000_000, for_llm=True)[0],
        ):
            dumped = json.dumps(payload, ensure_ascii=False)
            assert "margin_pct" not in dumped
            assert "is_negative_margin" not in dumped
            assert "roi_pct" not in dumped
            assert "purchase_unit_cost_vnd" not in dumped
            assert "90000" not in dumped

        # Check system prompt masks price/phone inside store_name & product_name and uses untrusted tags
        sys_prompt = _build_agent_system_prompt(
            store=store,
            user=user,
            user_role="owner",
            can_fin=True,
            mask_cost=True,
            horizon_days=7,
            effective_budget=6_000_000,
            pos_ctx={"branch_name": "CN 0987654321"},
            meta=meta,
            current_page="copilot",
            validated_selected_sku="SKU-001",
            validated_mentioned_skus=["SKU-002"],
            memories_block="",
            session_summary=None,
        )
        assert "<untrusted_business_data>" in sys_prompt
        assert "500.000đ" not in sys_prompt
        assert "150.000đ" not in sys_prompt
        assert "0912345678" not in sys_prompt


def test_sapo_ssrf_blocked() -> None:
    for bad in ("169.254.169.254", "evil.attacker.com", "localhost:8000", "foo.mysapo.net@evil.com"):
        with pytest.raises(ValueError):
            _sapo_get_json(bad, "/admin/orders.json", "k", "s")


def test_kiotviet_po_push_concurrent_lock_and_fail_closed_reconciliation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, _, cfg = _make_test_app(tmp_path, "kv_idemp.db")
    SessionLocal = app.state.session_factory
    uid, sid = _seed_store_with_snapshot(SessionLocal, "kv@example.com", "Tiệm KV")
    hdr = {"Authorization": f"Bearer {create_access_token(uid, settings=cfg, store_id=sid)}"}

    with SessionLocal() as db:
        enc = encrypt_credentials({"client_id": "cid-test", "client_secret": "csec-test"}, cfg)
        db.add(
            PosConnection(
                store_id=sid,
                provider="kiotviet",
                retailer_name="tiemkv",
                encrypted_credentials=enc,
                use_test_mode=False,
                branch_id=101,
                branch_name="CN Chính",
                suppliers_cache_json=[{"id": 501, "code": "NCC01", "name": "NCC Ánh Dương"}],
            )
        )
        db.commit()

    with TestClient(app) as client:
        po_resp = client.post("/api/v1/orders", headers=hdr, json={"horizon_days": 7, "preset_mode": "balanced"})
        assert po_resp.status_code == 201
        po_id = po_resp.json()["id"]

        # 1. If DB already shows status='creating' (in-flight from another tab/worker) -> 409 Conflict!
        with SessionLocal() as db:
            po = db.get(PurchaseOrder, po_id)
            assert po is not None
            po.kiotviet_po_sync_json = {
                "NCC Ánh Dương": {"status": "creating", "pushed_at": utcnow().isoformat(), "po_id": 0, "po_code": ""}
            }
            db.add(po)
            db.commit()

        dup_resp = client.post(
            f"/api/v1/orders/{po_id}/push-kiotviet",
            headers=hdr,
            json={"supplier": "NCC Ánh Dương"},
        )
        assert dup_resp.status_code == 409

        # Clear creating marker -> test fail-closed 503 when remote lookup raises URLError
        with SessionLocal() as db:
            po = db.get(PurchaseOrder, po_id)
            assert po is not None
            po.kiotviet_po_sync_json = {}
            db.add(po)
            db.commit()

        import api.routers.orders as orders_mod

        post_called = {"n": 0}
        monkeypatch.setattr(orders_mod, "_kiotviet_get_token", lambda *a, **k: "tok")

        def _boom_lookup(**kwargs):
            raise urllib.error.URLError("KiotViet lookup timeout")

        def _should_not_post(**kwargs):
            post_called["n"] += 1
            return {}

        monkeypatch.setattr(orders_mod, "find_existing_kiotviet_pos_for_order", _boom_lookup)
        monkeypatch.setattr(orders_mod, "push_supplier_draft_po_to_kiotviet", _should_not_post)

        fail_closed = client.post(
            f"/api/v1/orders/{po_id}/push-kiotviet",
            headers=hdr,
            json={"supplier": "NCC Ánh Dương"},
        )
        assert fail_closed.status_code == 503
        assert post_called["n"] == 0


def test_paywall_rbac_webhook_exact_match_and_morning_digest_scheduler(tmp_path: Path) -> None:
    app, _, cfg = _make_test_app(tmp_path, "billing_sched.db")
    SessionLocal = app.state.session_factory
    # Substring collision test: short@example.com vs xshort@example.com
    uid_short, sid_short = _seed_store_with_snapshot(SessionLocal, "short@example.com", "Tiệm Short")
    uid_long, sid_long = _seed_store_with_snapshot(
        SessionLocal, "xshort@example.com", "Tiệm Long", sub_status="trialing", expired=True
    )
    hdr_exp = {"Authorization": f"Bearer {create_access_token(uid_long, settings=cfg, store_id=sid_long)}"}

    # Add a staff user under Store Short
    with SessionLocal() as db:
        staff = User(
            identifier="staff.short@example.com",
            full_name="NV",
            password_hash=hash_password("StaffPass123!"),
            role="staff",
            store_id=sid_short,
            is_active=True,
        )
        db.add(staff)
        db.commit()
        staff_hdr = {"Authorization": f"Bearer {create_access_token(staff.id, settings=cfg, store_id=sid_short)}"}

    with TestClient(app) as client:
        # Expired trial MUST get 402 on send-test morning digest
        assert client.post("/api/v1/store/morning-digest/send-test", headers=hdr_exp).status_code == 402
        # Staff MUST get 403 on morning-digest preview & vietqr
        assert client.get("/api/v1/store/morning-digest/preview", headers=staff_hdr).status_code == 403
        assert client.get("/api/v1/subscription/vietqr", headers=staff_hdr).status_code == 403

        # Webhook for xshort@example.com MUST match Store Long (NOT Store Short via substring!)
        wh = client.post(
            "/api/v1/webhooks/vietqr",
            headers={"X-Webhook-Secret": cfg.payment_webhook_secret},
            json={"id": "TX-EXACT-01", "transferAmount": 199000, "content": "RETAILPILOT xshort@example.com"},
        )
        assert wh.status_code == 200
        assert wh.json()["store_id"] == sid_long

    # Test real Morning Digest scheduler tick at 07:15 VN (00:15 UTC)
    vn_0715 = datetime(2026, 11, 25, 0, 15, tzinfo=timezone.utc)
    with SessionLocal() as db:
        s1 = run_due_morning_digests(db=db, settings=cfg, now_utc=vn_0715)
        assert s1["sent"] == 2  # both now active!
        # Same day 2nd tick MUST skip both (duplicate guard)
        s2 = run_due_morning_digests(db=db, settings=cfg, now_utc=vn_0715 + timedelta(minutes=15))
        assert s2["sent"] == 0
        assert s2["skipped"] >= 2


def test_lead_time_enforced_and_home_reorder_total_count_exceeds_8(tmp_path: Path) -> None:
    app, _, cfg = _make_test_app(tmp_path, "logic.db")
    SessionLocal = app.state.session_factory
    # Store 1: 12 low-stock SKUs with normal lead_days=2 -> reorder_total_count must be 12 (NOT capped at 8!)
    uid1, sid1 = _seed_store_with_snapshot(SessionLocal, "twelve@example.com", "Tiệm 12", lead_days=2, n_skus=12)
    # Store 2: lead_days=10 > horizon_days=7 -> delivery_in_period=False -> optimizer buys 0!
    uid2, sid2 = _seed_store_with_snapshot(SessionLocal, "late@example.com", "Tiệm Trễ", lead_days=10, n_skus=4)

    hdr1 = {"Authorization": f"Bearer {create_access_token(uid1, settings=cfg, store_id=sid1)}"}
    hdr2 = {"Authorization": f"Bearer {create_access_token(uid2, settings=cfg, store_id=sid2)}"}

    with TestClient(app) as client:
        r1 = client.get("/api/v1/dashboard/summary?horizon_days=7", headers=hdr1)
        assert r1.status_code == 200
        b1 = r1.json()
        assert len(b1["top_reorder_items"]) == 8
        assert b1["reorder_total_count"] == 12

        r2 = client.post(
            "/api/v1/orders/optimize",
            headers=hdr2,
            json={"budget_vnd": 10_000_000, "horizon_days": 7, "risk_level": "expected"},
        )
        assert r2.status_code == 200
        b2 = r2.json()
        assert b2["total_cost_vnd"] == 0.0
        assert all(item["order_qty"] == 0 for item in b2["items"])


def test_sqlite_online_backup_verify_and_restore_roundtrip(tmp_path: Path) -> None:
    app, db_file, _ = _make_test_app(tmp_path, "backup_live.db")
    SessionLocal = app.state.session_factory
    _seed_store_with_snapshot(SessionLocal, "bk@example.com", "Tiệm Backup")

    backup_dir = tmp_path / "backups"
    manifest = online_backup(db_file, backup_dir, keep=5)
    assert manifest["integrity_check"] == "ok"
    assert manifest["table_counts"]["stores"] == 1
    backup_file = Path(manifest["backup_file"])

    # Simulate accidental data deletion in live DB
    with sqlite3.connect(str(db_file)) as conn:
        conn.execute("DELETE FROM stores")
        conn.commit()
    ok_empty, _, counts_empty = check_integrity(db_file)
    assert ok_empty and counts_empty["stores"] == 0

    # Restore from verified backup -> store count must return to 1!
    res = restore_backup(backup_file, db_file)
    assert res["integrity_check"] == "ok"
    assert res["matches_backup_counts"] is True
    assert res["table_counts"]["stores"] == 1
    assert res["pre_restore_safety_backup"] is not None
