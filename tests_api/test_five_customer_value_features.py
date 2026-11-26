from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from api.models import AnalysisSnapshot, Store
from api.services.email_service import clear_local_outbox, get_local_outbox
from api.services.morning_digest_service import run_due_morning_digests


def test_dashboard_summary_action_center_fields(client, uploaded_store_headers_factory):
    headers = uploaded_store_headers_factory(
        "actioncenter@example.com", "Tiệm Action Center", full_name="Chị Hoa"
    )
    resp = client.get("/api/v1/dashboard/summary?horizon_days=7", headers=headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()

    assert isinstance(data["urgent_low_stock_2d_count"], int)
    assert 0 <= data["urgent_low_stock_2d_count"] <= data["low_stock_count"]
    assert data["last_synced_at"] is not None


def test_morning_digest_preview_send_test_and_scheduler_idempotency(
    client, uploaded_store_headers_factory
):
    clear_local_outbox()
    headers = uploaded_store_headers_factory(
        "digest-owner@example.com", "Siêu Thị Sáng Sớm", full_name="Anh Hùng"
    )

    patch_resp = client.patch(
        "/api/v1/store",
        headers=headers,
        json={"morning_digest_enabled": True, "morning_digest_hour_vn": 7},
    )
    assert patch_resp.status_code == 200, patch_resp.text
    store_data = patch_resp.json()
    assert store_data["morning_digest_enabled"] is True
    assert store_data["morning_digest_hour_vn"] == 7

    preview_resp = client.get("/api/v1/store/morning-digest/preview", headers=headers)
    assert preview_resp.status_code == 200, preview_resp.text
    preview = preview_resp.json()
    assert preview["recipient_email"] == "digest-owner@example.com"
    assert preview["has_dataset"] is True
    assert preview["should_send"] is True
    assert preview["low_stock_count"] >= 1
    assert preview["overstock_capital_vnd"] > 0
    assert preview["recommended_budget_vnd"] > 0
    assert preview["cta_url"].endswith("/app/orders")

    send_resp = client.post("/api/v1/store/morning-digest/send-test", headers=headers)
    assert send_resp.status_code == 200, send_resp.text
    send_data = send_resp.json()
    assert send_data["sent"] is True
    assert send_data["recipient"] == "digest-owner@example.com"
    outbox = get_local_outbox()
    assert len(outbox) == 1
    assert "Siêu Thị Sáng Sớm" in outbox[0]["subject"]
    assert "/app/orders" in outbox[0]["body_text"]

    # Scheduled run at 07:00 VN (00:00 UTC) sends once and stays idempotent on repeat tick.
    clear_local_outbox()
    session_factory = client.app.state.session_factory
    settings = client.app.state.settings
    tick_7am_vn = datetime(2026, 11, 26, 0, 5, tzinfo=timezone.utc)  # 07:05 VN
    with session_factory() as db:
        first_run = run_due_morning_digests(db=db, settings=settings, now_utc=tick_7am_vn)
        assert first_run["sent"] == 1
        assert len(get_local_outbox()) == 1

        second_run = run_due_morning_digests(
            db=db, settings=settings, now_utc=tick_7am_vn + timedelta(minutes=15)
        )
        assert second_run["sent"] == 0
        assert second_run["skipped"] >= 1
        assert len(get_local_outbox()) == 1

        wrong_hour_run = run_due_morning_digests(
            db=db, settings=settings, now_utc=tick_7am_vn + timedelta(hours=1)
        )
        assert wrong_hour_run["sent"] == 0


def test_orders_compare_budgets_returns_real_ortools_tradeoffs(
    client, uploaded_store_headers_factory
):
    headers = uploaded_store_headers_factory(
        "compare@example.com", "Tiệm So Sánh Vốn", full_name="Chị Mai"
    )

    auto_resp = client.post(
        "/api/v1/orders/compare-budgets",
        headers=headers,
        json={"horizon_days": 7, "risk_level": "expected"},
    )
    assert auto_resp.status_code == 200, auto_resp.text
    auto_data = auto_resp.json()
    assert auto_data["horizon_days"] == 7
    assert auto_data["recommended_full_spend_vnd"] > 0
    assert auto_data["total_at_risk_before_order"] >= 1
    assert len(auto_data["tiers"]) == 4
    budgets = [t["budget_vnd"] for t in auto_data["tiers"]]
    assert budgets == sorted(set(budgets))

    custom_resp = client.post(
        "/api/v1/orders/compare-budgets",
        headers=headers,
        json={
            "horizon_days": 7,
            "risk_level": "expected",
            "budgets_vnd": [1_000_000, 3_000_000, 15_000_000],
        },
    )
    assert custom_resp.status_code == 200, custom_resp.text
    tiers = custom_resp.json()["tiers"]
    assert len(tiers) == 3
    for tier in tiers:
        assert tier["spent_vnd"] <= tier["budget_vnd"] + 1e-6
        assert tier["remaining_vnd"] == pytest.approx(
            max(0.0, tier["budget_vnd"] - tier["spent_vnd"]), abs=1.0
        )
        assert "or-tools" not in tier["summary_text"].lower()
        assert "mip" not in tier["summary_text"].lower()

    # Higher unconstrained tier (15M) should leave <= at-risk items than tight tier (1M)
    assert tiers[-1]["still_at_risk_count"] <= tiers[0]["still_at_risk_count"]


def test_dashboard_impact_honest_baseline_and_multi_snapshot_deltas(
    client, uploaded_store_headers_factory
):
    headers = uploaded_store_headers_factory(
        "impact@example.com", "Tiệm Hiệu Quả", full_name="Anh Minh"
    )

    # Initial single snapshot -> honest baseline state (no fake deltas)
    resp1 = client.get("/api/v1/dashboard/impact?days=30", headers=headers)
    assert resp1.status_code == 200, resp1.text
    d1 = resp1.json()
    assert d1["window_days"] == 30
    assert d1["orders_used_count"] == 0
    assert d1["estimated_hours_saved"] == 0.0
    assert d1["has_baseline_comparison"] is False
    assert d1["overstock_capital_delta_vnd"] is None
    assert d1["low_stock_rate_delta_pct"] is None
    assert len(d1["overstock_trend"]) == 1
    assert d1["overstock_trend"][0]["label"] == "Đầu kỳ"

    # Confirm 1 real purchase order
    order_resp = client.post(
        "/api/v1/orders",
        headers=headers,
        json={"horizon_days": 7, "preset_mode": "balanced"},
    )
    assert order_resp.status_code == 201, order_resp.text

    # Insert an earlier baseline snapshot (20 days ago) with higher overstock stock levels
    session_factory = client.app.state.session_factory
    with session_factory() as db:
        store = db.scalar(select(Store).where(Store.name == "Tiệm Hiệu Quả"))
        assert store is not None
        latest_snap = db.scalar(
            select(AnalysisSnapshot)
            .where(AnalysisSnapshot.store_id == store.id)
            .order_by(AnalysisSnapshot.id.desc())
        )
        assert latest_snap is not None
        inflated_st = copy.deepcopy(latest_snap.stock_and_terms_json)
        stock_vals = inflated_st.get("stock_values") or {}
        for sku_key, qty_val in list(stock_vals.items()):
            if float(qty_val or 0.0) > 0:
                stock_vals[sku_key] = float(qty_val) * 1.5
        inflated_st["stock_values"] = stock_vals
        older_snap = AnalysisSnapshot(
            store_id=store.id,
            upload_id=latest_snap.upload_id,
            overview_json=copy.deepcopy(latest_snap.overview_json),
            sku_summary_json=copy.deepcopy(latest_snap.sku_summary_json),
            forecast_json=copy.deepcopy(latest_snap.forecast_json),
            stock_and_terms_json=inflated_st,
            short_history_fallback=latest_snap.short_history_fallback,
            created_at=datetime.now(timezone.utc) - timedelta(days=20),
        )
        db.add(older_snap)
        db.commit()

    resp2 = client.get("/api/v1/dashboard/impact?days=30", headers=headers)
    assert resp2.status_code == 200, resp2.text
    d2 = resp2.json()
    assert d2["orders_used_count"] == 1
    assert d2["estimated_hours_saved"] == pytest.approx(0.4, abs=0.05)
    assert d2["has_baseline_comparison"] is True
    assert d2["baseline_overstock_capital_vnd"] > d2["current_overstock_capital_vnd"]
    assert d2["overstock_capital_delta_vnd"] < 0
    assert len(d2["overstock_trend"]) == 2
    assert d2["overstock_trend"][0]["label"] == "Đầu kỳ"
