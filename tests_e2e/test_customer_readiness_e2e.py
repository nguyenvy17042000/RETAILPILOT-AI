"""Playwright E2E tests verifying Customer Readiness & Production Hardening against real FastAPI + SPA.

Runs strictly against an isolated temporary SQLite database and an isolated compiled SPA
directory (WEB_DIST_DIR), never touching the production retailpilot.db or live server.
"""
from __future__ import annotations

import copy
from datetime import timedelta
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.request

import pytest
from playwright.sync_api import Page, expect, sync_playwright

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from api.auth import hash_password
from api.config import Settings, get_settings
from api.db import create_engine_and_session, init_db
from api.models import (
    AnalysisSnapshot,
    DatasetUpload,
    PosConnection,
    PurchaseOrder,
    Store,
    Subscription,
    User,
    utcnow,
)
from api.routers.datasets import _build_snapshot_from_bundle
from api.schemas import SyncDiagnosticsOut
from api.services.engine_adapter import run_upload_analysis
from api.services.pos_adapters import normalize_pos_file
from api.services.pos_sync_service import _generate_local_test_pos_bundle, encrypt_credentials
from api.services.storage_service import persist_upload_bundle


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_ready(url: str, timeout: float = 25.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.35)
    raise RuntimeError(f"E2E server at {url} failed to start within {timeout}s")


def _seed_store(
    *,
    db,
    settings: Settings,
    email: str,
    password: str,
    full_name: str,
    store_name: str,
    retailer_name: str,
    plan_code: str,
    sub_status: str,
    now,
    with_overstock_drop: bool,
) -> int:
    sales_tuple, stock_tuple, terms_tuple = _generate_local_test_pos_bundle("kiotviet", store_name)
    norm_sales = normalize_pos_file(sales_tuple[0], sales_tuple[1], "sales", pos_source="kiotviet")
    norm_stock = normalize_pos_file(stock_tuple[0], stock_tuple[1], "stock", pos_source="kiotviet")
    norm_terms = normalize_pos_file(terms_tuple[0], terms_tuple[1], "terms", pos_source="kiotviet")
    bundle = run_upload_analysis(norm_sales, norm_stock, terms_file=norm_terms)

    user = User(
        identifier=email,
        password_hash=hash_password(password),
        full_name=full_name,
        role="owner",
        is_active=True,
        created_at=now - timedelta(days=25),
    )
    db.add(user)
    db.flush()

    store = Store(
        owner_id=user.id,
        name=store_name,
        business_type="mini_mart",
        pos_source="kiotviet",
        default_budget_vnd=6_000_000,
        default_horizon_days=7,
        ai_cloud_enabled=False,
        ai_mask_cost=True,
        morning_digest_enabled=False,
        morning_digest_hour_vn=7,
        is_demo_mode=False,
        created_at=now - timedelta(days=25),
    )
    db.add(store)
    db.flush()
    user.store_id = store.id

    db.add(
        Subscription(
            store_id=store.id,
            plan_code=plan_code,
            status=sub_status,
            trial_ends_at=(now + timedelta(days=12)) if sub_status == "trialing" else (now - timedelta(days=11)),
            current_period_end=(now + timedelta(days=19)) if sub_status == "active" else None,
            updated_at=now - timedelta(days=11),
        )
    )

    upload = DatasetUpload(
        store_id=store.id,
        pos_source="kiotviet",
        is_demo=False,
        status=bundle.status,
        data_sha256=bundle.data_sha256,
        filenames_json={"sales": sales_tuple[0], "stock": stock_tuple[0], "terms": terms_tuple[0]},
        storage_dir="",
        has_terms_file=bundle.has_terms_file,
        inventory_confirmed=True,
        purchase_terms_confirmed=True,
        reconciliation_issues_json=bundle.reconciliation_issues,
        warnings_json=bundle.warnings,
        branch="Chi nhánh Trung tâm",
        stock_date=bundle.stock_date,
        created_at=now - timedelta(hours=2),
    )
    db.add(upload)
    db.flush()
    upload.storage_dir = persist_upload_bundle(
        settings=settings,
        store_id=store.id,
        upload_id=upload.id,
        files={"sales": sales_tuple, "stock": stock_tuple, "terms": terms_tuple},
    )
    store.active_upload_id = upload.id

    base_snap = _build_snapshot_from_bundle(store.id, upload.id, bundle)
    snap_w0 = AnalysisSnapshot(
        store_id=store.id,
        upload_id=upload.id,
        overview_json=copy.deepcopy(base_snap.overview_json),
        sku_summary_json=copy.deepcopy(base_snap.sku_summary_json),
        forecast_json=copy.deepcopy(base_snap.forecast_json),
        stock_and_terms_json=copy.deepcopy(base_snap.stock_and_terms_json),
        short_history_fallback=base_snap.short_history_fallback,
        created_at=now - timedelta(days=21),
    )
    if with_overstock_drop:
        stock_vals = (snap_w0.stock_and_terms_json or {}).get("stock_values") or {}
        for sku_key, qty_val in list(stock_vals.items()):
            if float(qty_val or 0.0) > 0:
                stock_vals[sku_key] = round(float(qty_val) * 1.4, 1)
        snap_w0.stock_and_terms_json["stock_values"] = stock_vals

    base_snap.created_at = now - timedelta(hours=2)
    db.add_all([snap_w0, base_snap])

    synced_count = len(base_snap.sku_summary_json or [])
    diag = SyncDiagnosticsOut(
        sync_mode="incremental_14d",
        branch_name="Chi nhánh Trung tâm",
        total_catalog_skus=synced_count + 8,
        synced_skus=synced_count,
        skipped_missing_cost_count=4,
        skipped_unsold_count=4,
        skipped_incomplete_invoice_lines=0,
        cancelled_invoices_excluded=3,
        complete_months_count=8,
        ml_available=True,
        analyzed_revenue_share_pct=84.6,
        skipped_missing_cost_skus=[
            {"sku": "SP099", "product_name": "Nước mắm Nam Ngư 500ml", "reason": "Thiếu giá vốn trên KiotViet"}
        ],
        skipped_unsold_skus=[],
    )
    db.add(
        PosConnection(
            store_id=store.id,
            provider="kiotviet",
            retailer_name=retailer_name,
            branch_id=1001,
            branch_name="Chi nhánh Trung tâm",
            branches_cache_json=[{"id": 1001, "name": "Chi nhánh Trung tâm", "is_active": True}],
            suppliers_cache_json=[{"id": 501, "name": "NPP Ánh Dương", "code": "NCC01"}],
            encrypted_credentials=encrypt_credentials(
                {"client_id": f"{retailer_name}-id", "client_secret": f"{retailer_name}-sec"},
                settings,
            ),
            auto_sync_enabled=True,
            sync_hour_vn=2,
            use_test_mode=False,
            last_synced_at=now - timedelta(hours=2),
            last_sync_status="ready",
            last_sync_message=f"Đồng bộ thành công {synced_count} mặt hàng.",
            last_sync_diagnostics_json=diag.model_dump(),
            updated_at=now - timedelta(hours=2),
        )
    )

    db.add(
        PurchaseOrder(
            store_id=store.id,
            upload_id=upload.id,
            status="received",
            horizon_days=7,
            budget_vnd=6_000_000,
            total_cost_vnd=5_420_000,
            item_count=2,
            approval_stamp=f"ĐÃ XÁC NHẬN · PO-{store.id:02d}001",
            supplier_groups_json=[
                {
                    "supplier": "NPP Ánh Dương",
                    "item_count": 2,
                    "total_units": 20,
                    "total_vnd": 5_420_000.0,
                    "zalo_text": f"Đơn nhập — {store_name}",
                    "items": [],
                }
            ],
            items_json=[],
            audit_payload_json={},
            created_at=now - timedelta(days=10),
        )
    )
    return store.id


@pytest.fixture(scope="module")
def e2e_server(tmp_path_factory):
    tmp_dir = tmp_path_factory.mktemp("rp_e2e")
    db_path = tmp_dir / "e2e.db"
    storage_dir = tmp_dir / "storage"
    port = _free_port()

    base_cfg = get_settings()
    settings = Settings(
        app_env="development",
        database_url=f"sqlite:///{db_path.as_posix()}",
        storage_dir=str(storage_dir),
        email_provider="console",
        cookie_secure=False,
        pos_sync_scheduler_enabled=False,
        credential_encryption_key=base_cfg.credential_encryption_key,
        jwt_secret=base_cfg.jwt_secret,
    )
    engine, session_factory = create_engine_and_session(settings.database_url)
    init_db(engine)
    now = utcnow()
    with session_factory() as db:
        _seed_store(
            db=db,
            settings=settings,
            email="chutiem.e2e@example.com",
            password="CustomerE2E123!",
            full_name="Chị Mai",
            store_name="Siêu thị Mini Hoa Mai",
            retailer_name="hoamaimini",
            plan_code="starter_monthly",
            sub_status="active",
            now=now,
            with_overstock_drop=False,
        )
        _seed_store(
            db=db,
            settings=settings,
            email="tiemb.e2e@example.com",
            password="CustomerE2E123!",
            full_name="Anh Minh",
            store_name="Tạp hóa Minh Tâm",
            retailer_name="minhtammart",
            plan_code="trial",
            sub_status="trialing",
            now=now,
            with_overstock_drop=True,
        )
        db.commit()
    engine.dispose()

    env = os.environ.copy()
    env["APP_ENV"] = "development"
    env["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
    env["STORAGE_DIR"] = str(storage_dir)
    env["EMAIL_PROVIDER"] = "console"
    env["COOKIE_SECURE"] = "false"
    env["POS_SYNC_SCHEDULER_ENABLED"] = "false"
    env["APP_PUBLIC_URL"] = f"http://127.0.0.1:{port}"
    # Allow running against an isolated candidate build (WEB_DIST_DIR) without touching live dist/
    if os.environ.get("WEB_DIST_DIR"):
        env["WEB_DIST_DIR"] = os.environ["WEB_DIST_DIR"]

    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "api.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(PROJECT_ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    base_url = f"http://127.0.0.1:{port}"
    try:
        _wait_ready(f"{base_url}/api/v1/health")
        yield base_url
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


def _launch_browser(p):
    for ch in ("msedge", "chrome", None):
        try:
            return p.chromium.launch(headless=True, **({"channel": ch} if ch else {}))
        except Exception:
            continue
    raise RuntimeError("No Chromium/Edge browser available for Playwright E2E")


def _login(page: Page, base_url: str, email: str, password: str) -> None:
    page.goto(f"{base_url}/login", wait_until="networkidle")
    page.locator("input[name='identifier'], input[type='email'], input[type='text']").first.fill(email)
    page.locator("input[type='password']").first.fill(password)
    page.get_by_role("button", name="Đăng nhập").click()
    page.wait_for_url("**/app", timeout=15000)


def _maybe_save_shot(page: Page, filename: str) -> None:
    shot_dir = (os.environ.get("QA_SCREENSHOT_DIR") or "").strip()
    if shot_dir:
        out = Path(shot_dir)
        out.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(out / filename), full_page=False)


def test_desktop_and_mobile_customer_readiness_e2e(e2e_server: str) -> None:
    api_failures: list[str] = []

    with sync_playwright() as p:
        browser = _launch_browser(p)
        try:
            # --- 1. DESKTOP 1280x800: Store A (Paid Active, Flat Impact Baseline) ---
            ctx = browser.new_context(viewport={"width": 1280, "height": 800})
            page = ctx.new_page()

            def _track_response(resp):
                if "/api/v1/" in resp.url and resp.status >= 400:
                    # Ignore intentional 401 on initial unauthenticated /auth/me or our injected fault test
                    if resp.url.endswith("/api/v1/auth/me") and resp.status == 401:
                        return
                    api_failures.append(f"{resp.request.method} {resp.url} -> {resp.status}")

            page.on("response", _track_response)

            _login(page, e2e_server, "chutiem.e2e@example.com", "CustomerE2E123!")

            # Home: Daily Action Center + Honest Flat Impact Report (no green down arrow on 0đ!)
            impact = page.locator("section[aria-label='Kết quả kinh doanh trong thời gian sử dụng']")
            expect(impact).to_be_visible(timeout=15000)
            expect(impact.get_by_text("0đ").first).to_be_visible()
            expect(impact.get_by_text("Không đổi").first).to_be_visible()
            expect(impact.get_by_text("Ước tính").first).to_be_visible()
            impact.scroll_into_view_if_needed()
            page.wait_for_timeout(300)
            _maybe_save_shot(page, "after_desktop_home_impact.png")

            # Orders: BudgetComparisonCard loads 200 (NO 422!), tiers clickable, Apply works
            page.goto(f"{e2e_server}/app/orders", wait_until="networkidle")
            compare_section = page.locator("section[aria-label='So sánh các phương án sử dụng vốn']")
            expect(compare_section).to_be_visible(timeout=15000)
            tier_btns = compare_section.locator("div[role='group'] button")
            assert tier_btns.count() == 4
            tier_btns.nth(0).click()
            page.wait_for_timeout(200)
            compare_section.scroll_into_view_if_needed()
            _maybe_save_shot(page, "after_desktop_orders.png")

            # Verify mutually exclusive filter tab counts sum to Tất cả
            tabs = page.locator("div[role='tablist'][aria-label='Nhóm trạng thái mặt hàng'] button")
            tab_texts = [tabs.nth(i).inner_text() for i in range(tabs.count())]
            nums = [int(t.split("(")[-1].rstrip(")")) for t in tab_texts]
            assert nums[0] + nums[1] + nums[2] == nums[3], f"Overlapping tab counts: {tab_texts}"

            # Open OrderItemDetailDrawer, edit pack_size=4 & MOQ=4 inline, RELOAD & verify persistence!
            first_item_btn = page.locator("table tbody tr td button").first
            first_item_btn.click()
            drawer = page.locator("aside[role='dialog']")
            expect(drawer).to_be_visible(timeout=10000)
            drawer.get_by_role("button", name="Chỉnh sửa").click()
            drawer.get_by_label("Quy cách đóng kiện").fill("4")
            drawer.get_by_label("Số lượng đặt tối thiểu").fill("4")
            drawer.get_by_role("button", name="Lưu quy cách").click()
            expect(drawer.get_by_text("4", exact=False).first).to_be_visible(timeout=10000)
            drawer.get_by_role("button", name="Đóng", exact=True).click()

            # Reload /app/orders and verify pack_size=4 & MOQ=4 persisted in DB!
            page.reload(wait_until="networkidle")
            page.locator("table tbody tr td button").first.click()
            drawer = page.locator("aside[role='dialog']")
            expect(drawer).to_be_visible(timeout=10000)
            expect(drawer.get_by_text("tối thiểu 4", exact=False)).to_be_visible()
            expect(drawer.get_by_text("Đã tùy chỉnh")).to_be_visible()
            drawer.get_by_role("button", name="Đóng", exact=True).click()

            # Step 2 -> Confirm PO -> Verify Order History loads (HTTP 200, ZERO 500) & persists after reload
            page.get_by_role("button", name="Xem đơn theo nhà cung cấp").click()
            page.get_by_role("button", name="Chốt & lưu đơn nhập").click()
            expect(page.get_by_text("Đã chốt đơn", exact=False).first).to_be_visible(timeout=10000)
            page.goto(f"{e2e_server}/app/orders?tab=history", wait_until="networkidle")
            expect(page.get_by_text("PO-00003", exact=False).first).to_be_visible(timeout=10000)

            # Products: Overstock Release Panel + break-even vs gross loss check
            page.goto(f"{e2e_server}/app/products?status=overstock", wait_until="networkidle")
            page.get_by_role("button", name="Xem chi tiết").first.click()
            overstock_panel = page.locator("section[aria-label='Kế hoạch giải phóng vốn tồn kho']")
            expect(overstock_panel).to_be_visible(timeout=10000)
            custom_pct = overstock_panel.get_by_label("Phần trăm giảm giá mô phỏng")
            custom_pct.fill("45")
            expect(overstock_panel.get_by_text("Lỗ gộp:", exact=False)).to_be_visible()
            _maybe_save_shot(page, "after_desktop_overstock_simulator.png")

            # Settings (KiotViet tab): verify Đang kết nối + consistent 8/16 (50% · 84,6% revenue share)
            page.goto(f"{e2e_server}/app/settings", wait_until="networkidle")
            expect(page.get_by_text("Đang kết nối", exact=False).first).to_be_visible(timeout=10000)
            expect(page.get_by_text("8/16", exact=False).first).to_be_visible(timeout=10000)

            # Settings (Store Info tab): Morning Digest saves 200 + persists after reload + rolls back on HTTP 500!
            page.goto(f"{e2e_server}/app/settings?section=store", wait_until="networkidle")
            digest = page.locator("section[aria-label='Bản tin nhập hàng buổi sáng']")
            expect(digest).to_be_visible(timeout=15000)
            toggle = digest.get_by_role("switch")
            expect(toggle).to_have_attribute("aria-checked", "false")
            toggle.click()
            expect(toggle).to_have_attribute("aria-checked", "true", timeout=10000)
            digest.get_by_role("button", name="08:00").click()
            expect(digest.get_by_role("button", name="08:00")).to_have_attribute("aria-pressed", "true", timeout=10000)
            digest.scroll_into_view_if_needed()
            page.wait_for_timeout(300)
            _maybe_save_shot(page, "after_desktop_settings_digest.png")

            # Reload & verify persistence!
            page.reload(wait_until="networkidle")
            digest = page.locator("section[aria-label='Bản tin nhập hàng buổi sáng']")
            expect(digest.get_by_role("switch")).to_have_attribute("aria-checked", "true", timeout=10000)
            expect(digest.get_by_role("button", name="08:00")).to_have_attribute("aria-pressed", "true")

            # Check zero unexpected API failures before injecting synthetic 500 fault
            assert api_failures == [], f"Unexpected API errors during normal flow: {api_failures}"

            # Fault injection: intercept PATCH /api/v1/store with HTTP 500 -> switch MUST roll back to true!
            page.route(
                "**/api/v1/store",
                lambda route: route.fulfill(
                    status=500,
                    content_type="application/json",
                    body='{"detail":"Lỗi máy chủ mô phỏng"}',
                )
                if route.request.method == "PATCH"
                else route.continue_(),
            )
            digest.get_by_role("switch").click()
            expect(page.get_by_text("Lưu cài đặt thất bại")).to_be_visible(timeout=10000)
            expect(digest.get_by_role("switch")).to_have_attribute("aria-checked", "true")
            page.unroute("**/api/v1/store")

            # Billing copy for active paid plan (no trial auto-charge copy)
            page.goto(f"{e2e_server}/app/settings?section=billing", wait_until="networkidle")
            expect(page.get_by_text("Gói trả phí đang hoạt động", exact=False)).to_be_visible(timeout=10000)
            ctx.close()

            # --- 2. MOBILE 390x844: Store A Collapsible Summary & >= 44x44px Steppers ---
            mctx = browser.new_context(viewport={"width": 390, "height": 844})
            mpage = mctx.new_page()
            _login(mpage, e2e_server, "chutiem.e2e@example.com", "CustomerE2E123!")
            mpage.goto(f"{e2e_server}/app/orders", wait_until="networkidle")
            expect(mpage.locator("section[aria-label='Tổng kết phương án nhập hàng']")).to_be_visible(timeout=15000)

            # Zero horizontal overflow
            overflow = mpage.evaluate("document.documentElement.scrollWidth > window.innerWidth")
            assert not overflow, "Mobile /app/orders overflowed horizontally at 390px"

            # Sticky bar collapsed by default & expands on tap
            sticky = mpage.locator("section[aria-label='Tổng kết phương án nhập hàng']")
            collapsed_box = sticky.bounding_box()
            assert collapsed_box is not None and collapsed_box["height"] < 145, f"Mobile sticky too tall: {collapsed_box}"

            expand_btn = sticky.get_by_role("button", name="Mở rộng chi tiết tổng kết đơn nhập")
            expect(expand_btn).to_have_attribute("aria-expanded", "false")
            mpage.evaluate("window.scrollTo(0, 820)")
            mpage.wait_for_timeout(300)
            _maybe_save_shot(mpage, "after_mobile_orders_390.png")

            # Stepper buttons strictly >= 44x44px (select visible mobile card button, not hidden desktop table)
            inc_btn = mpage.locator("button[aria-label^='Tăng số lượng']:visible").first
            inc_btn.scroll_into_view_if_needed()
            btn_box = inc_btn.bounding_box()
            assert btn_box is not None and btn_box["width"] >= 43.5 and btn_box["height"] >= 43.5, (
                f"Mobile stepper below 44x44px: {btn_box}"
            )
            _maybe_save_shot(mpage, "after_mobile_orders_390.png")

            expand_btn.click()
            expect(sticky.get_by_text("Ngân sách còn lại", exact=False)).to_be_visible()
            mctx.close()

            # --- 3. SECOND STORE (Store B, Trial): Tenant Isolation & Overstock Reduction Trend ---
            ctx_b = browser.new_context(viewport={"width": 1280, "height": 800})
            page_b = ctx_b.new_page()
            _login(page_b, e2e_server, "tiemb.e2e@example.com", "CustomerE2E123!")
            expect(page_b.get_by_text("Tạp hóa Minh Tâm").first).to_be_visible(timeout=10000)
            impact_b = page_b.locator("section[aria-label='Kết quả kinh doanh trong thời gian sử dụng']")
            expect(impact_b).to_be_visible(timeout=15000)
            expect(impact_b.get_by_text("Giảm", exact=False).first).to_be_visible()

            # Store B order history does NOT contain Store A's PO-00003
            page_b.goto(f"{e2e_server}/app/orders?tab=history", wait_until="networkidle")
            expect(page_b.get_by_text("PO-00003")).to_have_count(0)

            # Store B (trial) shows trial copy in Billing
            page_b.goto(f"{e2e_server}/app/settings?section=billing", wait_until="networkidle")
            expect(page_b.get_by_text("Không tự động thu phí khi hết thời gian dùng thử.")).to_be_visible(timeout=10000)
            ctx_b.close()
        finally:
            browser.close()
