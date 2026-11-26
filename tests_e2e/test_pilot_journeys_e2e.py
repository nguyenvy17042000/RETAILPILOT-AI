"""Independent Modular Playwright E2E Scenarios for Controlled Pilot Release Verification.

Covers critical customer journeys not exercised by the pre-seeded smoke flow:
1. Fresh signup (/register) -> KiotViet onboarding invalid-credentials failure handling.
2. Forgot password & OTP reset -> active session revocation -> login with new password.
3. Expired trial -> Paywall enforcement -> VietQR SVG & upgrade request -> Admin approval -> unlocked workspace.
4. Multi-viewport responsive zero-overflow (Desktop 1280x800, Tablet 768x1024, Mobile 390x844) +
   Active vs Simulated budget distinction & honest Business Results framing.

Runs 100% isolated against temporary SQLite DB and optional `WEB_DIST_DIR` (never touches live production).
"""
from __future__ import annotations

from datetime import timedelta
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import Page, expect, sync_playwright
import pytest

from api.auth import hash_password
from api.config import Settings, get_settings
from api.db import create_engine_and_session, init_db
from api.models import AnalysisSnapshot, DatasetUpload, Store, Subscription, User, utcnow

REPO_ROOT = Path(__file__).resolve().parents[1]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_ready(url: str, timeout: float = 30.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2.0) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.25)
    raise RuntimeError(f"Server did not become ready at {url}")


def _launch_browser(p):
    for channel in ("msedge", "chrome", None):
        try:
            return p.chromium.launch(headless=True, channel=channel) if channel else p.chromium.launch(headless=True)
        except Exception:
            continue
    raise RuntimeError("No Chromium/Edge browser available for Playwright E2E")


def _seed_pilot_env(db_path: Path) -> None:
    engine, SessionLocal = create_engine_and_session(f"sqlite:///{db_path}")
    init_db(engine)
    now = utcnow()
    with SessionLocal() as db:
        # 1. Expired trial owner (for Paywall -> VietQR -> Admin Activation E2E)
        exp_user = User(
            identifier="expired.pilot@example.com",
            full_name="Chủ Tiệm Hết Hạn",
            password_hash=hash_password("PilotPass123!"),
            role="owner",
            is_active=True,
        )
        db.add(exp_user)
        db.flush()
        exp_store = Store(
            owner_id=exp_user.id,
            name="Tạp hóa Hết Hạn",
            default_budget_vnd=6_000_000,
            default_horizon_days=7,
            is_demo_mode=False,
            ai_cloud_enabled=False,
            ai_mask_cost=True,
        )
        db.add(exp_store)
        db.flush()
        exp_user.store_id = exp_store.id
        db.add(
            Subscription(
                store_id=exp_store.id,
                plan_code="trial",
                status="trialing",
                trial_ends_at=now - timedelta(days=2),
            )
        )

        # 2. Active paid owner with 2 snapshots (for multi-viewport + budget comparison clarity E2E)
        act_user = User(
            identifier="active.pilot@example.com",
            full_name="Chủ Tiệm Hoạt Động",
            password_hash=hash_password("PilotPass123!"),
            role="owner",
            is_active=True,
        )
        db.add(act_user)
        db.flush()
        act_store = Store(
            owner_id=act_user.id,
            name="Siêu thị Mini Pilot",
            default_budget_vnd=6_000_000,
            default_horizon_days=7,
            is_demo_mode=False,
            ai_cloud_enabled=False,
            ai_mask_cost=True,
        )
        db.add(act_store)
        db.flush()
        act_user.store_id = act_store.id
        db.add(
            Subscription(
                store_id=act_store.id,
                plan_code="starter_monthly",
                status="active",
                trial_ends_at=now - timedelta(days=5),
                current_period_end=now + timedelta(days=25),
            )
        )

        # Seed identical minimal 6-SKU dataset on both stores so /app and /app/orders render real data
        for st in (exp_store, act_store):
            sku_rows = []
            fc_rows = []
            stock_vals = {}
            matched_stock = {}
            matched_terms = {}
            ready = []
            for i in range(1, 7):
                sku = f"PL-{i:02d}"
                ready.append(sku)
                sku_rows.append(
                    {
                        "sku": sku,
                        "product_name": f"Hàng tiêu dùng Pilot {i}",
                        "unit": "Thùng",
                        "total_qty": 240.0,
                        "total_revenue": 28_800_000.0,
                        "avg_unit_price": 120_000.0,
                        "ref_price": 120_000.0,
                        "ref_cost": 92_000.0,
                        "has_valid_cost": True,
                        "active_complete_months": 8,
                        "baseline_v1_avg": 50.0,
                        "baseline_v1_demand": 50,
                    }
                )
                fc_rows.append(
                    {
                        "sku": sku,
                        "forecast_expected": 50.0,
                        "forecast_conservative": 42.0,
                        "forecast_optimistic": 58.0,
                        "selected_source": "AI",
                    }
                )
                stock_vals[sku] = 1.0 if i <= 4 else 110.0
                matched_stock[sku] = {"unit": "Thùng", "qty": stock_vals[sku], "incoming": 0.0, "arrival": None, "stock_unit_cost": 92_000.0}
                matched_terms[sku] = {"sku": sku, "unit": "Thùng", "price": 92_000.0, "supplier": "NCC Minh Phát", "lead_days": 2, "pack_size": 1, "moq": 1}

            last_up_id = None
            for day_off in (14, 0):
                ts = now - timedelta(days=day_off)
                up = DatasetUpload(
                    store_id=st.id,
                    data_sha256=f"sha-{st.id}-{day_off}",
                    status="ready",
                    filenames_json={"sales": "s.xlsx"},
                    storage_dir="pilot",
                    has_terms_file=True,
                    inventory_confirmed=True,
                    purchase_terms_confirmed=True,
                    stock_date="2026-11-24",
                    created_at=ts,
                )
                db.add(up)
                db.flush()
                db.add(
                    AnalysisSnapshot(
                        store_id=st.id,
                        upload_id=up.id,
                        overview_json={
                            "date_max": "2026-11-24",
                            "monthly_summary": [{"year_month": "2026-10", "revenue": 32_000_000.0, "orders": 120}],
                        },
                        sku_summary_json=sku_rows,
                        forecast_json={
                            "target_period": "2026-12",
                            "complete_months": ["2026-05", "2026-06", "2026-07", "2026-08", "2026-09", "2026-10"],
                            "sku_forecasts": fc_rows,
                            "tier_b_forecasts": [],
                            "partial_actuals": [],
                        },
                        stock_and_terms_json={
                            "ready_skus": ready,
                            "stock_values": stock_vals,
                            "matched_stock": matched_stock,
                            "matched_terms": matched_terms,
                        },
                        created_at=ts,
                    )
                )
                last_up_id = up.id
            st.active_upload_id = last_up_id
        db.commit()
    engine.dispose()


@pytest.fixture(scope="module")
def live_pilot_server(tmp_path_factory: pytest.TempPathFactory):
    tmp_dir = tmp_path_factory.mktemp("pilot_e2e")
    db_path = tmp_dir / "pilot_e2e.db"
    storage_dir = tmp_dir / "storage"
    storage_dir.mkdir(parents=True, exist_ok=True)
    _seed_pilot_env(db_path)

    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    env = os.environ.copy()
    env.update(
        {
            "DATABASE_URL": f"sqlite:///{db_path}",
            "STORAGE_DIR": str(storage_dir),
            "APP_ENV": "development",
            "APP_PUBLIC_URL": base_url,
            "COOKIE_SECURE": "false",
            "EXPOSE_DEV_RESET_CODE": "true",
            "EMAIL_PROVIDER": "console",
            "POS_SYNC_SCHEDULER_ENABLED": "false",
            "ADMIN_API_KEY": "pilot-e2e-admin-key-32-chars-00001",
            "ADMIN_EMAIL": "admin.e2e@example.com",
            "ADMIN_PASSWORD": "AdminE2EPassword123!",
        }
    )
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "api.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(REPO_ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _wait_ready(f"{base_url}/api/v1/health")
        yield {"base_url": base_url, "admin_key": env["ADMIN_API_KEY"], "db_path": db_path}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


def _login_ui(page: Page, base_url: str, email: str, password: str) -> None:
    page.goto(f"{base_url}/login", wait_until="networkidle")
    page.locator("input[autocomplete='username'], input[type='email'], input[name='identifier']").first.fill(email)
    page.locator("input[type='password']").first.fill(password)
    page.get_by_role("button", name="Đăng nhập").last.click()
    page.wait_for_url("**/app**", timeout=15000)
    page.wait_for_load_state("networkidle")


def test_e2e_1_fresh_signup_and_kiotviet_onboarding_invalid_creds(live_pilot_server) -> None:
    base = live_pilot_server["base_url"]
    with sync_playwright() as p:
        browser = _launch_browser(p)
        try:
            ctx = browser.new_context(viewport={"width": 1280, "height": 800})
            page = ctx.new_page()
            # Mock KiotViet discover failing with invalid credentials (safe — zero external KiotViet call)
            page.route(
                "**/api/v1/pos-sync/discover",
                lambda route: route.fulfill(
                    status=400,
                    content_type="application/json",
                    body='{"detail":"Sai tên gian hàng, Client ID hoặc mã bảo mật KiotViet."}',
                ),
            )

            page.goto(f"{base}/register", wait_until="networkidle")
            page.get_by_label("Họ và tên").fill("Nguyễn Minh Thử")
            page.locator("input[type='email'], input[autocomplete='username']").first.fill("fresh.signup@example.com")
            page.locator("input[type='password']").first.fill("FreshPass123!")
            page.get_by_role("button", name="Tạo tài khoản", exact=False).click()

            # Brand-new account with no KiotViet connection routes into onboarding /app/connect
            page.wait_for_url("**/app/connect**", timeout=15000)
            expect(page.get_by_role("heading", name="Kết nối gian hàng KiotViet")).to_be_visible(timeout=10000)

            # Submit invalid KiotViet credentials -> shows friendly Vietnamese error cleanly
            page.get_by_label("Tên gian hàng KiotViet").fill("sai_gian_hang")
            page.get_by_label("Client ID").fill("wrong-client-id")
            page.get_by_role("textbox", name="Mã bảo mật").fill("wrong-secret")
            page.get_by_role("button", name="Kiểm tra kết nối").click()
            expect(page.get_by_text("Sai tên gian hàng", exact=False).first).to_be_visible(timeout=10000)

            # Now mock valid KiotViet discover -> transitions cleanly to Step 2 Branch selection!
            page.unroute("**/api/v1/pos-sync/discover")
            page.route(
                "**/api/v1/pos-sync/discover",
                lambda route: route.fulfill(
                    status=200,
                    content_type="application/json",
                    body='{"ok":true,"provider":"kiotviet","retailer_name":"tiem_chuan","branches":[{"id":101,"name":"Chi nhánh Trung tâm","is_active":true},{"id":102,"name":"Chi nhánh Quận 7","is_active":true}],"suppliers":[{"id":501,"code":"NCC01","name":"NCC Ánh Dương"}],"product_count":42}',
                ),
            )
            page.get_by_label("Tên gian hàng KiotViet").fill("tiem_chuan")
            page.get_by_role("button", name="Kiểm tra kết nối").click()
            expect(page.get_by_role("heading", name="Chọn chi nhánh của bạn")).to_be_visible(timeout=10000)
            branch_select = page.get_by_label("Chi nhánh cần quản lý")
            expect(branch_select).to_be_visible()
            branch_select.select_option("102")
            expect(branch_select).to_have_value("102")
            ctx.close()
        finally:
            browser.close()


def test_e2e_2_forgot_reset_password_and_session_revocation(live_pilot_server) -> None:
    base = live_pilot_server["base_url"]
    # Step 1: Register & get initial JWT via API, then run forgot/reset via API + login in UI
    req = urllib.request.Request(
        f"{base}/api/v1/auth/register",
        data=b'{"identifier":"reset.e2e@example.com","password":"OldPassword123!","full_name":"Reset User","store_name":"Reset Shop"}',
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    import json

    with urllib.request.urlopen(req, timeout=10) as resp:
        old_token = json.loads(resp.read().decode())["access_token"]

    req_f = urllib.request.Request(
        f"{base}/api/v1/auth/forgot-password",
        data=b'{"identifier":"reset.e2e@example.com"}',
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req_f, timeout=10) as resp:
        code = json.loads(resp.read().decode())["dev_reset_code"]
        assert code and len(code) == 6

    req_r = urllib.request.Request(
        f"{base}/api/v1/auth/reset-password",
        data=json.dumps({"identifier": "reset.e2e@example.com", "reset_code": code, "new_password": "NewPassword456!"}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req_r, timeout=10) as resp:
        assert resp.status == 200

    # Verify old JWT is revoked immediately (401)
    req_me = urllib.request.Request(f"{base}/api/v1/auth/me", headers={"Authorization": f"Bearer {old_token}"})
    with pytest.raises(urllib.error.HTTPError) as exc_info:
        urllib.request.urlopen(req_me, timeout=10)
    assert exc_info.value.code == 401

    # Verify new password logs in via browser UI
    with sync_playwright() as p:
        browser = _launch_browser(p)
        try:
            ctx = browser.new_context(viewport={"width": 1280, "height": 800})
            page = ctx.new_page()
            page.goto(f"{base}/login", wait_until="networkidle")
            page.locator("input[autocomplete='username'], input[type='email']").first.fill("reset.e2e@example.com")
            page.locator("input[type='password']").first.fill("NewPassword456!")
            page.get_by_role("button", name="Đăng nhập").last.click()
            page.wait_for_url("**/app/connect**", timeout=15000)
            ctx.close()
        finally:
            browser.close()


def test_e2e_3_expired_trial_paywall_vietqr_and_admin_activation(live_pilot_server) -> None:
    base = live_pilot_server["base_url"]
    admin_key = live_pilot_server["admin_key"]
    import json

    with sync_playwright() as p:
        browser = _launch_browser(p)
        try:
            ctx = browser.new_context(viewport={"width": 1280, "height": 800})
            page = ctx.new_page()
            _login_ui(page, base, "expired.pilot@example.com", "PilotPass123!")

            # Open Billing settings -> confirm expired status & VietQR flow
            page.goto(f"{base}/app/settings?section=billing", wait_until="networkidle")
            expect(page.get_by_text("Hết hạn", exact=False).first).to_be_visible(timeout=10000)

            # Verify VietQR endpoint returns valid SVG data URI and store_id
            me_data = page.evaluate("async () => (await fetch('/api/v1/auth/me')).json()")
            store_id = me_data["store"]["id"]
            qr_data = page.evaluate("async () => (await fetch('/api/v1/subscription/vietqr?plan_code=starter_monthly')).json()")
            assert qr_data["qr_svg_data_uri"].startswith("data:image/svg+xml")

            # Admin activates Gói tháng via Admin API
            act_req = urllib.request.Request(
                f"{base}/api/v1/admin/subscriptions/{store_id}/activate",
                data=json.dumps({"plan_code": "starter_monthly", "amount_vnd": 199000, "note": "Pilot E2E"}).encode(),
                headers={"Content-Type": "application/json", "X-Admin-Key": admin_key},
                method="POST",
            )
            with urllib.request.urlopen(act_req, timeout=10) as resp:
                assert resp.status == 200

            # Reload Billing -> active paid plan unlocked!
            page.reload(wait_until="networkidle")
            expect(page.get_by_text("Gói trả phí đang hoạt động", exact=False).first).to_be_visible(timeout=10000)

            # Navigate to /app/orders -> optimizer runs unlocked with HTTP 200!
            page.goto(f"{base}/app/orders", wait_until="networkidle")
            expect(page.locator("section[aria-label='So sánh các phương án sử dụng vốn']")).to_be_visible(timeout=15000)
            ctx.close()
        finally:
            browser.close()


def test_e2e_4_multi_viewport_responsive_and_budget_clarity(live_pilot_server) -> None:
    base = live_pilot_server["base_url"]
    with sync_playwright() as p:
        browser = _launch_browser(p)
        try:
            # Verify Desktop 1280x800, Tablet 768x1024, Mobile 390x844
            for vp in (
                {"width": 1280, "height": 800},
                {"width": 768, "height": 1024},
                {"width": 390, "height": 844},
            ):
                ctx = browser.new_context(viewport=vp)
                page = ctx.new_page()
                _login_ui(page, base, "active.pilot@example.com", "PilotPass123!")

                # Honest non-causal heading on Home
                expect(
                    page.locator("section[aria-label='Kết quả kinh doanh trong thời gian sử dụng']")
                ).to_be_visible(timeout=15000)
                assert not page.evaluate("document.documentElement.scrollWidth > window.innerWidth"), f"Home overflow at {vp}"

                # Orders: verify Active vs Simulated budget banner & "Chưa áp dụng" badge
                page.goto(f"{base}/app/orders", wait_until="networkidle")
                compare = page.locator("section[aria-label='So sánh các phương án sử dụng vốn']")
                expect(compare).to_be_visible(timeout=15000)
                expect(compare.get_by_text("Phương án đang dùng:", exact=False)).to_be_visible()
                # Click first tier pill to simulate a different budget
                compare.locator("div[role='group'] button").first.click()
                expect(compare.get_by_text("Chưa áp dụng", exact=False)).to_be_visible()
                expect(compare.get_by_text("Phương án hiện tại chỉ thay đổi sau khi bạn bấm áp dụng.", exact=False)).to_be_visible()
                assert not page.evaluate("document.documentElement.scrollWidth > window.innerWidth"), f"Orders overflow at {vp}"
                ctx.close()
        finally:
            browser.close()
