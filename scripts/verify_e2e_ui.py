"""Live full-stack Playwright E2E + dual-viewport visual verification for RetailPilot AI.

Boots `uvicorn api.main:app` against an isolated temporary SQLite database and storage dir,
drives the built `web/dist` React SPA on Desktop (1440x900) and Mobile (390x844) via Edge,
verifies zero console/page/5xx/overflow errors, tests the real production onboarding flow
(register -> clean empty state -> upload 3 standalone KiotViet grocery files -> 39 SKUs live
across Home, Orders + Zalo/Excel/PDF, Inventory, Forecast, Copilot, History), and saves
screenshots for visual inspection.
"""
from __future__ import annotations

import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

RETAILPILOT_ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = RETAILPILOT_ROOT.parent
GROCERY_3_DIR = WORKSPACE_ROOT / "outputs" / "retailpilot-tap-hoa-kiotviet-demo"
DEFAULT_SHOT_DIR = Path(
    r"C:\Users\Nguyen Nguyen\.gemini\antigravity\brain\cf2c9163-4b0d-40f9-9626-a1f3ddee2a3d\scratch\verify"
)

BANNED_JARGON = (
    "OR-Tools",
    "Safe Greedy",
    "walk-forward",
    "WAPE",
    "MAPE",
    "PurchaseContext",
    "ở sidebar",
)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_server(base_url: str, timeout_s: float = 25.0) -> None:
    deadline = time.time() + timeout_s
    last_err: Exception | None = None
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{base_url}/api/v1/pricing", timeout=2) as resp:
                if resp.status == 200:
                    return
        except Exception as exc:
            last_err = exc
            time.sleep(0.3)
    raise RuntimeError(f"Server did not become ready at {base_url}: {last_err}")


def _assert_no_overflow(page: Page, label: str) -> None:
    metrics = page.evaluate(
        "() => ({ scrollW: document.documentElement.scrollWidth, innerW: window.innerWidth })"
    )
    if metrics["scrollW"] > metrics["innerW"] + 2:
        raise AssertionError(
            f"Horizontal overflow on {label}: scrollWidth={metrics['scrollW']} > innerWidth={metrics['innerW']}"
        )


def _assert_no_banned_jargon(text: str, label: str) -> None:
    low = text.lower()
    for term in BANNED_JARGON:
        if term.lower() in low:
            raise AssertionError(f"Banned jargon {term!r} found on {label}")
    if re.search(r"\bMIP\b", text):
        raise AssertionError(f"Banned jargon 'MIP' found on {label}")


def _attach_error_collectors(page: Page) -> tuple[list[str], list[str], list[str]]:
    console_errors: list[str] = []
    page_errors: list[str] = []
    server_5xx: list[str] = []

    def on_console(msg):
        if msg.type == "error":
            text = msg.text
            if "status of 401" in text:
                return
            console_errors.append(text)

    def on_pageerror(err):
        page_errors.append(str(err))

    def on_response(resp):
        if "/api/v1/" in resp.url:
            if resp.status >= 500:
                server_5xx.append(f"{resp.status} {resp.url}")
            elif resp.status == 401 and "/api/v1/auth/me" not in resp.url:
                server_5xx.append(f"unexpected 401 {resp.url}")

    page.on("console", on_console)
    page.on("pageerror", on_pageerror)
    page.on("response", on_response)
    return console_errors, page_errors, server_5xx


def run_verification(shot_dir: Path) -> None:
    shot_dir.mkdir(parents=True, exist_ok=True)
    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"

    with tempfile.TemporaryDirectory(prefix="rp_e2e_") as tmp:
        tmp_path = Path(tmp)
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["DATABASE_URL"] = f"sqlite:///{(tmp_path / 'e2e.db').as_posix()}"
        env["STORAGE_DIR"] = str(tmp_path / "storage")
        env["ADMIN_API_KEY"] = "e2e-admin-secret-key"

        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "api.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--log-level",
                "warning",
            ],
            cwd=str(RETAILPILOT_ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            _wait_server(base_url)
            print(f"[OK] Server live at {base_url}")

            with sync_playwright() as p:
                browser = p.chromium.launch(channel="msedge")

                # ================== DESKTOP (1440x900) ==================
                d_ctx = browser.new_context(
                    viewport={"width": 1440, "height": 900},
                    permissions=["clipboard-read", "clipboard-write"],
                )
                d_page = d_ctx.new_page()
                d_cons, d_perr, d_5xx = _attach_error_collectors(d_page)

                # 1. Landing & Pricing (production copy — zero demo mentions)
                d_page.goto(base_url, wait_until="domcontentloaded")
                d_page.wait_for_selector("text=Dùng thử miễn phí 14 ngày", timeout=15000)
                d_page.evaluate("() => document.fonts.ready")
                d_page.wait_for_timeout(300)
                landing_text = d_page.inner_text("body")
                assert "dữ liệu mẫu" not in landing_text.lower(), "Demo copy leaked on LandingPage"
                _assert_no_overflow(d_page, "desktop-landing")
                _assert_no_banned_jargon(landing_text, "desktop-landing")
                d_page.screenshot(path=str(shot_dir / "desktop-landing.png"), full_page=True)
                print("[OK] desktop-landing.png")

                d_page.goto(f"{base_url}/pricing", wait_until="domcontentloaded")
                d_page.wait_for_selector("text=Gói Chủ tiệm", timeout=15000)
                pricing_text = d_page.inner_text("body")
                assert "dữ liệu mẫu" not in pricing_text.lower(), "Demo copy leaked on PricingPage"
                _assert_no_overflow(d_page, "desktop-pricing")
                print("[OK] desktop-pricing")

                # 2. Register -> lands cleanly on /app/account?section=data (zero pre-seeded demo)
                d_page.goto(f"{base_url}/register", wait_until="domcontentloaded")
                d_page.wait_for_selector("#auth-full-name", timeout=15000)
                d_page.fill("#auth-full-name", "Chị Tâm")
                d_page.fill("#auth-store-name", "Tạp hóa Minh Tâm")
                d_page.fill("#auth-identifier", "0908881111")
                d_page.fill("#auth-password", "MatKhau123!")
                d_page.locator('form button[type="submit"]').click()
                d_page.wait_for_url(re.compile(r".*/app/account\?section=data"), timeout=15000)
                d_page.wait_for_selector("text=Chưa có dữ liệu — tải file bên dưới", timeout=15000)
                assert d_page.locator("text=Đang xem dữ liệu mẫu").count() == 0, "DemoBanner leaked!"
                print("[OK] Register redirected brand-new store cleanly to /app/account?section=data")

                # 3. Verify clean empty-state on /app before uploading any files
                d_page.goto(f"{base_url}/app", wait_until="domcontentloaded")
                d_page.wait_for_selector("text=Tải dữ liệu bán hàng và tồn kho để bắt đầu", timeout=15000)
                d_page.wait_for_timeout(200)
                _assert_no_overflow(d_page, "desktop-empty")
                _assert_no_banned_jargon(d_page.inner_text("body"), "desktop-empty")
                d_page.screenshot(path=str(shot_dir / "desktop-empty.png"), full_page=True)
                print("[OK] desktop-empty.png")

                # 4. Click empty-state CTA -> Upload the 3 standalone KiotViet grocery files
                d_page.get_by_role("link", name=re.compile("Tải dữ liệu cửa hàng ngay")).click()
                d_page.wait_for_url(re.compile(r".*/app/account\?section=data"), timeout=10000)
                d_page.wait_for_selector("text=Hóa đơn bán hàng", timeout=10000)

                f_sales = GROCERY_3_DIR / "01_hoa_don_chi_tiet.xlsx"
                f_stock = GROCERY_3_DIR / "02_danh_sach_hang_hoa_ton_kho.xlsx"
                f_terms = GROCERY_3_DIR / "03_dieu_kien_nhap_hang.xlsx"
                file_inputs = d_page.locator('input[type="file"]')
                assert file_inputs.count() == 3, f"Expected 3 file inputs, got {file_inputs.count()}"
                file_inputs.nth(0).set_input_files(str(f_sales))
                d_page.wait_for_timeout(500)
                file_inputs.nth(1).set_input_files(str(f_stock))
                d_page.wait_for_timeout(500)
                file_inputs.nth(2).set_input_files(str(f_terms))
                d_page.wait_for_timeout(700)

                upload_btn = d_page.get_by_role("button", name=re.compile("Tải lên & phân tích dữ liệu", re.I))
                upload_btn.click()
                d_page.wait_for_selector("text=Dữ liệu đã sẵn sàng (39 mặt hàng hợp lệ)", timeout=60000)
                assert d_page.locator("text=dữ liệu mẫu").count() == 0, "Demo text leaked after upload!"
                print("[OK] Real 3-file KiotViet grocery upload succeeded (39 SKUs ready)")

                # 5. Navigate to Home via success CTA -> verify live recommendations
                d_page.get_by_role("link", name=re.compile("Xem gợi ý nhập hàng")).click()
                d_page.wait_for_url(re.compile(r".*/app/?$"), timeout=10000)
                d_page.wait_for_selector("text=Tuần này nên nhập gì?", timeout=15000)
                d_page.wait_for_selector("text=Đề xuất nhập", timeout=15000)
                d_page.wait_for_timeout(300)
                _assert_no_overflow(d_page, "desktop-home")
                _assert_no_banned_jargon(d_page.inner_text("body"), "desktop-home")
                d_page.screenshot(path=str(shot_dir / "desktop-home.png"), full_page=True)
                print("[OK] desktop-home.png")

                # 6. Horizon switch 7 -> 14 -> 7
                d_page.get_by_role("button", name="14 ngày", exact=True).click()
                d_page.wait_for_selector("text=2 tuần tới nên nhập gì?", timeout=10000)
                d_page.get_by_role("button", name="7 ngày", exact=True).click()
                d_page.wait_for_selector("text=Tuần này nên nhập gì?", timeout=10000)
                print("[OK] Horizon switch 7 -> 14 -> 7")

                # 7. Orders Step 1 -> Bán mạnh -> Step 2 -> Zalo -> Confirm -> Excel/PDF
                d_page.get_by_role("button", name=re.compile("Tạo đơn nhập")).first.click()
                d_page.wait_for_url(re.compile(r".*/app/orders"), timeout=10000)
                d_page.wait_for_selector("text=Bán mạnh", timeout=15000)
                d_page.get_by_role("button", name=re.compile("Bán mạnh")).click()
                d_page.wait_for_timeout(800)
                d_page.evaluate("() => window.scrollTo(0, 0)")
                d_page.wait_for_timeout(150)
                _assert_no_overflow(d_page, "desktop-orders-step1")
                d_page.screenshot(path=str(shot_dir / "desktop-orders-step1.png"), full_page=False)
                print("[OK] desktop-orders-step1.png")

                d_page.get_by_role("button", name=re.compile("Xem phiếu theo nhà cung cấp")).click()
                d_page.wait_for_selector("text=NPP Ánh Dương", timeout=10000)
                d_page.get_by_role("button", name=re.compile("Copy gửi Zalo")).first.click()
                d_page.wait_for_selector("text=Đã chép", timeout=5000)

                d_page.get_by_role("button", name=re.compile("Chốt & lưu đơn")).click()
                d_page.wait_for_selector("text=Tải Excel đơn nhập", timeout=15000)
                d_page.evaluate("() => window.scrollTo(0, 0)")
                d_page.wait_for_timeout(300)
                _assert_no_overflow(d_page, "desktop-orders-step2")
                d_page.screenshot(path=str(shot_dir / "desktop-orders-step2.png"), full_page=True)
                print("[OK] desktop-orders-step2.png")

                # Verify real Excel and PDF bytes directly via authenticated API request context
                orders_resp = d_ctx.request.get(f"{base_url}/api/v1/orders")
                assert orders_resp.status == 200
                orders_list = orders_resp.json()
                assert len(orders_list) >= 1
                order_id = orders_list[0]["id"]
                excel_resp = d_ctx.request.get(f"{base_url}/api/v1/orders/{order_id}/export/excel")
                assert excel_resp.status == 200 and excel_resp.body()[:2] == b"PK", "Invalid Excel export"
                pdf_resp = d_ctx.request.get(f"{base_url}/api/v1/orders/{order_id}/export/pdf")
                assert pdf_resp.status == 200 and pdf_resp.body()[:4] == b"%PDF", "Invalid PDF export"
                print(f"[OK] Confirmed order #{order_id} Excel ({len(excel_resp.body())}B) & PDF ({len(pdf_resp.body())}B)")

                # 8. Inventory Tab
                d_page.goto(f"{base_url}/app/inventory", wait_until="domcontentloaded")
                d_page.wait_for_selector("text=Tồn kho & hàng ôm vốn", timeout=10000)
                d_page.get_by_role("button", name=re.compile("Đang ôm vốn")).first.click()
                d_page.wait_for_selector("text=Bột giặt Omo 800g", timeout=10000)
                _assert_no_overflow(d_page, "desktop-inventory")
                print("[OK] desktop-inventory")

                # 9. Forecast Tab
                d_page.goto(f"{base_url}/app/forecast", wait_until="domcontentloaded")
                d_page.wait_for_selector("text=Dự báo bán hàng", timeout=10000)
                d_page.wait_for_selector("text=Xem chi tiết độ tin cậy dữ liệu", timeout=10000)
                _assert_no_overflow(d_page, "desktop-forecast")
                _assert_no_banned_jargon(d_page.inner_text("body"), "desktop-forecast")
                print("[OK] desktop-forecast")

                # 10. Global AI Copilot Drawer
                d_page.get_by_role("button", name=re.compile("Hỏi trợ lý AI")).click()
                d_page.wait_for_selector("text=Nếu tuần này chỉ có 4 triệu thì nhập gì?", timeout=10000)
                d_page.get_by_role("button", name="Nếu tuần này chỉ có 4 triệu thì nhập gì?").click()
                d_page.wait_for_selector("text=Áp dụng mức vốn", timeout=15000)
                d_page.wait_for_timeout(300)
                drawer_text = d_page.locator("#copilot-drawer-slot").inner_text()
                _assert_no_banned_jargon(drawer_text, "desktop-copilot")
                d_page.screenshot(path=str(shot_dir / "desktop-copilot.png"), full_page=False)
                print("[OK] desktop-copilot.png")

                d_page.get_by_role("button", name=re.compile("Áp dụng mức vốn")).click()
                d_page.wait_for_url(re.compile(r".*/app/orders"), timeout=10000)
                print("[OK] Copilot apply_budget action navigated to /app/orders")

                # 11. Account Order History
                d_page.goto(f"{base_url}/app/account?section=history", wait_until="domcontentloaded")
                d_page.wait_for_selector("text=PO-00001", timeout=10000)
                d_page.get_by_role("button", name=re.compile("PO-00001|Xem phiếu|Chi tiết", re.I)).first.click()
                d_page.wait_for_selector("text=NPP Ánh Dương", timeout=10000)
                print("[OK] Account order history shows confirmed order PO-00001")

                # ================== MOBILE (390x844) ==================
                m_ctx = browser.new_context(
                    viewport={"width": 390, "height": 844},
                    permissions=["clipboard-read", "clipboard-write"],
                )
                m_page = m_ctx.new_page()
                m_cons, m_perr, m_5xx = _attach_error_collectors(m_page)

                # Log into the already-uploaded 39-SKU store on mobile
                m_page.goto(f"{base_url}/login", wait_until="domcontentloaded")
                m_page.wait_for_selector("#auth-identifier", timeout=15000)
                m_page.fill("#auth-identifier", "0908881111")
                m_page.fill("#auth-password", "MatKhau123!")
                m_page.locator('form button[type="submit"]').click()
                m_page.wait_for_url(re.compile(r".*/app/?$"), timeout=15000)
                m_page.wait_for_selector("text=Tuần này nên nhập gì?", timeout=15000)
                m_page.evaluate("() => document.fonts.ready")
                m_page.wait_for_timeout(300)
                _assert_no_overflow(m_page, "mobile-home")
                m_page.screenshot(path=str(shot_dir / "mobile-home.png"), full_page=False)
                print("[OK] mobile-home.png")

                # Mobile Orders Step 1 & Step 2
                m_page.goto(f"{base_url}/app/orders", wait_until="domcontentloaded")
                m_page.wait_for_selector("text=Bán mạnh", timeout=15000)
                m_page.wait_for_timeout(400)
                _assert_no_overflow(m_page, "mobile-orders-step1")
                m_page.screenshot(path=str(shot_dir / "mobile-orders-step1.png"), full_page=False)
                print("[OK] mobile-orders-step1.png")

                m_page.get_by_role("button", name=re.compile("Xem phiếu theo nhà cung cấp")).click()
                m_page.wait_for_selector("text=NPP Ánh Dương", timeout=10000)
                m_page.wait_for_timeout(300)
                _assert_no_overflow(m_page, "mobile-orders-step2")
                m_page.screenshot(path=str(shot_dir / "mobile-orders-step2.png"), full_page=False)
                print("[OK] mobile-orders-step2.png")

                # Mobile Account
                m_page.goto(f"{base_url}/app/account", wait_until="domcontentloaded")
                m_page.wait_for_selector("text=Đã nạp dữ liệu cửa hàng", timeout=10000)
                m_page.wait_for_timeout(300)
                _assert_no_overflow(m_page, "mobile-account")
                m_page.screenshot(path=str(shot_dir / "mobile-account.png"), full_page=False)
                print("[OK] mobile-account.png")

                browser.close()

            all_errors = (
                [f"desktop console: {e}" for e in d_cons]
                + [f"desktop pageerror: {e}" for e in d_perr]
                + [f"desktop 5xx: {e}" for e in d_5xx]
                + [f"mobile console: {e}" for e in m_cons]
                + [f"mobile pageerror: {e}" for e in m_perr]
                + [f"mobile 5xx: {e}" for e in m_5xx]
            )
            if all_errors:
                raise AssertionError("Runtime errors detected:\n" + "\n".join(all_errors))
            print("[PASS] All E2E checks + 10 screenshots verified with 0 errors and 0 overflow!")
        except Exception:
            try:
                print("--- DIAGNOSTIC ---")
                print("d_page url:", d_page.url)
                print("d_page body[:400]:", d_page.inner_text("body")[:400])
                print("d_cons:", d_cons, "d_perr:", d_perr, "d_5xx:", d_5xx)
            except Exception:
                pass
            raise
        finally:
            proc.terminate()
            try:
                out_s, err_s = proc.communicate(timeout=5)
                if err_s.strip():
                    print("uvicorn stderr:", err_s[:1000])
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    run_verification(DEFAULT_SHOT_DIR)
