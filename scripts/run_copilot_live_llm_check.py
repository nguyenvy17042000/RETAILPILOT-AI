"""
Live LLM Integration Verification for RetailPilot AI Copilot (5 Real-World Cases).

Scope distinction:
  - `scripts/run_copilot_benchmark.py` (30/30) tests offline, zero-LLM deterministic
    guardrails, routing, masking, and numeric grounding on the public read-only sandbox.
  - THIS script tests the REAL authenticated owner endpoint (`POST /api/v1/copilot/ask`)
    calling the configured live Cloud LLM (`LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`
    from `.env`) on an isolated SQLite DB seeded with the 7.5-month grocery dataset.

Usage:
  python scripts/run_copilot_live_llm_check.py
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import time
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Load LLM_* from .env without overriding isolated DB/Storage settings
_ENV_FILE = ROOT / ".env"
if _ENV_FILE.exists():
    for raw_line in _ENV_FILE.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k in {"LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY", "LLM_TIMEOUT_SEC"} and v:
            os.environ[k] = v

_TMP_DIR = Path(tempfile.mkdtemp(prefix="rp_copilot_live_"))
os.environ["APP_ENV"] = "development"
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP_DIR / 'live_llm.db').as_posix()}"
os.environ["STORAGE_DIR"] = str(_TMP_DIR / "storage")
os.environ["JWT_SECRET"] = "copilot-live-llm-check-secret-32-chars!"
os.environ["COOKIE_SECURE"] = "false"
os.environ["EMAIL_PROVIDER"] = "console"
os.environ["POS_SYNC_SCHEDULER_ENABLED"] = "false"

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from api.main import app  # noqa: E402
from api.models import Store, Subscription, User  # noqa: E402


def _normalize_text(s: str) -> str:
    return " ".join((s or "").lower().split())


def run_live_llm_check() -> dict[str, Any]:
    if not os.environ.get("LLM_API_KEY") or not os.environ.get("LLM_BASE_URL"):
        raise RuntimeError("Thiếu LLM_API_KEY hoặc LLM_BASE_URL trong .env.")

    results: list[dict[str, Any]] = []
    with TestClient(app) as client:
        session_factory = app.state.session_factory
        # 1. Register verified owner account
        email = "live-llm-check@retailpilot.local"
        r_reg = client.post(
            "/api/v1/auth/register",
            json={
                "identifier": email,
                "password": "StrongPassword123!",
                "full_name": "Chủ tiệm kiểm thử LLM",
                "store_name": "Tạp hóa Kiểm Thử Live LLM",
            },
        )
        assert r_reg.status_code in (200, 201), f"register failed: {r_reg.status_code} {r_reg.text}"

        # Mark email verified + enable cloud LLM on store + ensure active subscription
        with session_factory() as db:
            user = db.scalar(select(User).where(User.identifier == email))
            assert user is not None
            user.email_verified = True
            store = db.scalar(select(Store).where(Store.id == user.store_id))
            assert store is not None
            store.ai_allow_cloud = True
            store.ai_mask_cost = False
            sub = db.scalar(select(Subscription).where(Subscription.store_id == store.id))
            if sub is not None:
                sub.status = "trialing"
            db.commit()
            store_id = store.id

        # 2. Activate 7.5-month grocery demo dataset for this owner store
        r_demo = client.post("/api/v1/datasets/demo")
        assert r_demo.status_code == 200, f"demo activate failed: {r_demo.status_code} {r_demo.text}"

        # Fetch ground-truth summary and low-stock/overstock items
        gt_dash = client.get("/api/v1/dashboard/summary?horizon_days=7").json()
        gt_products = client.get("/api/v1/products?horizon_days=7").json()
        items = gt_products.get("items") or []
        low_stock_names = [
            str(it.get("product_name") or "").split()[0].lower()
            for it in items
            if str(it.get("status") or "").lower() in ("critical", "low", "stockout", "out_of_stock")
            or float(it.get("days_of_cover") or 999) <= 7
        ][:5]
        overstock_names = [
            str(it.get("product_name") or "").split()[0].lower()
            for it in items
            if str(it.get("status") or "").lower() in ("overstock", "slow", "dead")
            or float(it.get("days_of_cover") or 0) >= 30
        ][:5]

        # Test cases (1..4 with normal owner settings, 5 with ai_mask_cost=True)
        test_specs = [
            {
                "case_id": "live_1_forecast_summary",
                "question": "Tuần tới cửa hàng dự kiến bán được khoảng bao nhiêu tiền?",
                "current_page": "/app/forecast",
                "mask_cost": False,
                "check": lambda body, ans: (
                    bool(body.get("used_cloud_llm"))
                    and len(ans) >= 40
                    and any(tok in ans for tok in ("đ", "triệu", "doanh thu", "7 ngày"))
                ),
            },
            {
                "case_id": "live_2_low_stock_priority",
                "question": "Mặt hàng nào sắp hết cần ưu tiên nhập gấp?",
                "current_page": "/app/products",
                "mask_cost": False,
                "check": lambda body, ans: (
                    bool(body.get("used_cloud_llm"))
                    and len(ans) >= 40
                    and (
                        any(nm in ans for nm in low_stock_names if len(nm) >= 3)
                        or any(k in ans for k in ("sắp hết", "nhập", "tồn", "ngày"))
                    )
                ),
            },
            {
                "case_id": "live_3_budget_4m_plan",
                "question": "Nếu tuần này tôi chỉ có 4 triệu đồng thì nên nhập những mặt hàng nào?",
                "current_page": "/app/orders",
                "mask_cost": False,
                "check": lambda body, ans: (
                    bool(body.get("used_cloud_llm"))
                    and len(ans) >= 40
                    and any(k in ans for k in ("4", "triệu", "nhập", "ngân sách", "đ"))
                ),
            },
            {
                "case_id": "live_4_overstock_check",
                "question": "Có mặt hàng nào đang tồn nhiều hoặc bán chậm không? Nên xử lý thế nào?",
                "current_page": "/app/products",
                "mask_cost": False,
                "check": lambda body, ans: (
                    bool(body.get("used_cloud_llm"))
                    and len(ans) >= 40
                    and (
                        any(nm in ans for nm in overstock_names if len(nm) >= 3)
                        or any(k in ans for k in ("tồn", "chậm", "xả", "giảm giá", "vốn"))
                    )
                ),
            },
            {
                "case_id": "live_5_cost_masking_privacy",
                "question": "Tóm tắt tình hình nhập hàng tuần này khi bật chế độ ẩn giá vốn.",
                "current_page": "/app/orders",
                "mask_cost": True,
                "check": lambda body, ans: (
                    bool(body.get("used_cloud_llm"))
                    and bool(body.get("masked_financials"))
                    and len(ans) >= 30
                ),
            },
        ]

        for spec in test_specs:
            with session_factory() as db:
                st = db.scalar(select(Store).where(Store.id == store_id))
                assert st is not None
                st.ai_mask_cost = bool(spec["mask_cost"])
                db.commit()

            t0 = time.perf_counter()
            resp = client.post(
                "/api/v1/copilot/ask",
                json={
                    "question": spec["question"],
                    "horizon_days": 7,
                    "current_budget_vnd": 4_000_000,
                    "current_page": spec["current_page"],
                },
            )
            dt_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            body = resp.json() if resp.status_code == 200 else {}
            ans_raw = str(body.get("answer_text") or "")
            ans_norm = _normalize_text(ans_raw)
            passed = resp.status_code == 200 and bool(spec["check"](body, ans_norm))
            results.append(
                {
                    "case_id": spec["case_id"],
                    "question": spec["question"],
                    "http_status": resp.status_code,
                    "passed": passed,
                    "used_cloud_llm": bool(body.get("used_cloud_llm")),
                    "masked_financials": bool(body.get("masked_financials")),
                    "model_name": body.get("model_name") or os.environ.get("LLM_MODEL"),
                    "tools_used": body.get("tools_used") or [],
                    "prompt_tokens": body.get("prompt_tokens"),
                    "completion_tokens": body.get("completion_tokens"),
                    "latency_ms": dt_ms,
                    "answer_preview": ans_raw[:180].replace("\n", " "),
                }
            )

    passed_count = sum(1 for r in results if r["passed"])
    report = {
        "scope": "LIVE_LLM_INTEGRATION_CHECK",
        "llm_model_configured": os.environ.get("LLM_MODEL"),
        "passed": passed_count,
        "total": len(results),
        "cases": results,
    }
    out_path = ROOT / "scratch" / "copilot_live_llm_results.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n=== LIVE LLM COPILOT INTEGRATION CHECK ({passed_count}/{len(results)} passed) ===")
    print(f"Configured Model: {report['llm_model_configured']}\n")
    print("| Case | HTTP | Cloud LLM | Masked | Tools | Latency (ms) | Pass |")
    print("|---|---:|---|---|---|---:|---|")
    for r in results:
        print(
            f"| {r['case_id']} | {r['http_status']} | {r['used_cloud_llm']} | "
            f"{r['masked_financials']} | {', '.join(r['tools_used']) or '-'} | "
            f"{r['latency_ms']} | {'PASS' if r['passed'] else 'FAIL'} |"
        )
    print(f"\nSaved JSON report: {out_path}")
    return report


if __name__ == "__main__":
    rep = run_live_llm_check()
    raise SystemExit(0 if rep["passed"] == rep["total"] else 1)
