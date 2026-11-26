"""Regression tests ensuring Copilot differentiates horizons across ALL tools, persists monthly_summary,
handles natural Vietnamese time phrases, updates conversation horizon context, and aligns knowledge guides."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from api.models import Store, User
from api.routers.dashboard import _build_snapshot_dict, _load_active_snapshot_context
from api.services.copilot_agent import run_copilot_agent
from api.services.copilot_knowledge import KNOWLEDGE_ARTICLES
from api.services.copilot_service import ask_grocery_copilot
from api.services.copilot_tools import (
    CopilotToolContext,
    execute_copilot_tool_v3,
    parse_requested_horizon_days,
)
from api.services.engine_adapter import scale_horizon_items


def test_parse_requested_horizon_days_vietnamese_phrases() -> None:
    # Future / current-period forecast cues
    assert parse_requested_horizon_days("Tuần tới dự kiến bán bao nhiêu?") == 7
    assert parse_requested_horizon_days("Tuần này dự kiến doanh thu thế nào?") == 7
    assert parse_requested_horizon_days("2 tuần tới doanh thu khoảng bao nhiêu?") == 14
    assert parse_requested_horizon_days("Tháng tới dự kiến bán bao nhiêu?") == 30
    assert parse_requested_horizon_days("Tháng này bán được bao nhiêu?") == 30
    assert parse_requested_horizon_days("Dự báo doanh thu 1 tháng") == 30
    assert parse_requested_horizon_days("Quý tới dự kiến doanh thu thế nào?") == 90
    assert parse_requested_horizon_days("Quý này bán được khoảng bao nhiêu?") == 90
    assert parse_requested_horizon_days("Dự báo 3 tháng") == 90
    assert parse_requested_horizon_days("6 tháng tới bán được bao nhiêu?") == 180
    assert parse_requested_horizon_days("Dự báo doanh thu trong 6 tháng") == 180
    assert parse_requested_horizon_days("năm tới dự kiến bán bao nhiêu") == 365
    assert parse_requested_horizon_days("năm nay dự kiến bán bao nhiêu") == 365
    assert parse_requested_horizon_days("cả năm bán được bao nhiêu") == 365
    assert parse_requested_horizon_days("dự báo doanh thu 1 năm") == 365

    # Historical / inventory-threshold / calendar queries must NOT be misclassified as forecast horizon
    assert parse_requested_horizon_days("Doanh thu các tháng gần đây thế nào?") is None
    assert parse_requested_horizon_days("Doanh thu 3 tháng gần đây ra sao?") is None
    assert parse_requested_horizon_days("Doanh thu 2 tuần gần đây như thế nào?") is None
    assert parse_requested_horizon_days("Tháng trước cửa hàng bán bao nhiêu?") is None
    assert parse_requested_horizon_days("Năm ngoái doanh thu bao nhiêu?") is None
    assert parse_requested_horizon_days("Doanh thu 12 tháng vừa qua?") is None
    assert parse_requested_horizon_days("Doanh thu năm 2025 là bao nhiêu?") is None
    assert parse_requested_horizon_days("Hàng nào còn dưới 5 ngày bán?") is None
    assert parse_requested_horizon_days("Mặt hàng tồn trên 45 ngày là những món nào?") is None
    assert parse_requested_horizon_days("Nhà cung cấp giao trong 3 ngày gồm ai?") is None
    assert parse_requested_horizon_days("Dự báo dựa trên 6 tháng hóa đơn phải không?") is None


def test_monthly_summary_persisted_in_snapshot_and_apples_to_apples_chart_scaling(
    client,
    db_session: Session,
    uploaded_store_headers_factory,
) -> None:
    headers = uploaded_store_headers_factory("monthly-persist@example.com", "Tạp hóa Monthly")
    me = client.get("/api/v1/auth/me", headers=headers).json()
    store = db_session.scalar(select(Store).where(Store.id == me["store"]["id"]))
    assert store is not None

    snap, upload, sku_overrides = _load_active_snapshot_context(db_session, store)
    snapshot_dict = _build_snapshot_dict(snap, upload)

    # Fix 5: monthly_summary MUST be preserved in DB snapshot (not silently dropped!)
    monthly = snapshot_dict.get("monthly_summary") or []
    assert len(monthly) >= 3, f"Expected persisted monthly_summary rows, got: {monthly}"

    items_7d, meta_7d = scale_horizon_items(
        snapshot_dict, horizon_days=7, risk_level="expected", sku_overrides=sku_overrides
    )

    # Historical monthly query returns real monthly bars (NOT empty!)
    ctx_hist = CopilotToolContext(
        db=db_session,
        store=store,
        user_role="owner",
        items=items_7d,
        meta=meta_7d,
        snapshot_dict=snapshot_dict,
        horizon_days=7,
        mask_cost_for_llm=False,
        latest_question="Doanh thu các tháng gần đây thế nào?",
    )
    res_hist = execute_copilot_tool_v3("get_monthly_sales", {}, ctx_hist)
    assert len(res_hist.llm_payload["months"]) >= 3
    chart_hist = next(c["data"] for c in res_hist.cards if c["card_type"] == "revenue_chart")
    assert any("/202" in pt["label"] for pt in chart_hist["points"])

    # 7-day forecast query must use apples-to-apples 7-day normalized baseline bars (NEVER mix 30-day monthly bars with 7-day bar!)
    ctx_7d = CopilotToolContext(
        db=db_session,
        store=store,
        user_role="owner",
        items=items_7d,
        meta=meta_7d,
        snapshot_dict=snapshot_dict,
        horizon_days=7,
        mask_cost_for_llm=False,
        latest_question="Tuần tới dự kiến bán bao nhiêu?",
    )
    res_7d = execute_copilot_tool_v3("get_monthly_sales", {"horizon_days": 7}, ctx_7d)
    chart_7d = next(c["data"] for c in res_7d.cards if c["card_type"] == "revenue_chart")
    assert chart_7d["horizon_days"] == 7
    labels_7d = [pt["label"] for pt in chart_7d["points"]]
    assert "Dự báo 7N" in labels_7d
    assert len(labels_7d) >= 2
    # All bars in a 7-day comparison must be within comparable 7-day magnitude (not 4x monthly bars!)
    rev_7d = res_7d.llm_payload["projected_revenue_vnd"]
    for pt in chart_7d["points"]:
        assert pt["revenue_vnd"] < rev_7d * 2.5, f"Unscaled monthly bar leaked into 7d chart: {chart_7d['points']}"


def test_get_monthly_sales_scales_horizons_handles_yearly_extrapolation_and_builds_comparison_bars(
    client,
    db_session: Session,
    test_settings,
    uploaded_store_headers_factory,
) -> None:
    headers = uploaded_store_headers_factory("horizon-owner@example.com", "Tạp hóa Horizon")
    me = client.get("/api/v1/auth/me", headers=headers).json()
    owner_user = db_session.scalar(select(User).where(User.id == me["user"]["id"]))
    store = db_session.scalar(select(Store).where(Store.id == me["store"]["id"]))
    assert owner_user is not None and store is not None

    snap, upload, sku_overrides = _load_active_snapshot_context(db_session, store)
    snapshot_dict = _build_snapshot_dict(snap, upload)
    items_7d, meta_7d = scale_horizon_items(
        snapshot_dict,
        horizon_days=7,
        risk_level="expected",
        sku_overrides=sku_overrides,
    )

    # 1. Explicit 7d vs 30d produce genuinely different revenues
    ctx_7d = CopilotToolContext(
        db=db_session,
        store=store,
        user_role="owner",
        items=items_7d,
        meta=meta_7d,
        snapshot_dict=snapshot_dict,
        horizon_days=7,
        mask_cost_for_llm=False,
        latest_question="Tuần tới dự kiến bán bao nhiêu?",
    )
    res_7d = execute_copilot_tool_v3("get_monthly_sales", {"horizon_days": 7}, ctx_7d)
    assert res_7d.allowed is True
    assert res_7d.llm_payload["forecast_horizon_days"] == 7
    assert res_7d.llm_payload["is_long_term_extrapolation"] is False
    rev_7d = res_7d.llm_payload["projected_revenue_vnd"]
    assert rev_7d > 0

    chart_7d = next(c["data"] for c in res_7d.cards if c["card_type"] == "revenue_chart")
    assert chart_7d["horizon_days"] == 7
    assert len(chart_7d["points"]) >= 2
    assert any(pt["label"] == "Dự báo 7N" for pt in chart_7d["points"])
    assert res_7d.actions[0].path == "/app"

    # 2. Month query (even if LLM omits horizon_days OR copies default 7!) resolves to 30d
    ctx_30d = CopilotToolContext(
        db=db_session,
        store=store,
        user_role="owner",
        items=items_7d,
        meta=meta_7d,
        snapshot_dict=snapshot_dict,
        horizon_days=7,
        mask_cost_for_llm=False,
        latest_question="Tháng tới dự kiến bán bao nhiêu?",
    )
    res_30d = execute_copilot_tool_v3("get_monthly_sales", {}, ctx_30d)
    assert res_30d.llm_payload["forecast_horizon_days"] == 30
    assert res_30d.llm_payload["is_long_term_extrapolation"] is False
    rev_30d = res_30d.llm_payload["projected_revenue_vnd"]
    assert rev_30d > rev_7d * 3.5

    res_30d_default_arg = execute_copilot_tool_v3("get_monthly_sales", {"horizon_days": 7}, ctx_30d)
    assert res_30d_default_arg.llm_payload["forecast_horizon_days"] == 30
    assert res_30d_default_arg.llm_payload["projected_revenue_vnd"] == rev_30d

    # 3. Yearly query ("năm tới" & "năm nay") flags long-term extrapolation even if LLM sends horizon_days=7 or 30!
    for yearly_q in ("năm tới dự kiến bán bao nhiêu", "năm nay dự kiến bán bao nhiêu", "cả năm bán bao nhiêu"):
        ctx_year = CopilotToolContext(
            db=db_session,
            store=store,
            user_role="owner",
            items=items_7d,
            meta=meta_7d,
            snapshot_dict=snapshot_dict,
            horizon_days=7,
            mask_cost_for_llm=False,
            latest_question=yearly_q,
        )
        for llm_args in ({}, {"horizon_days": 7}, {"horizon_days": 30}, {"horizon_days": 365}):
            res_year = execute_copilot_tool_v3("get_monthly_sales", llm_args, ctx_year)
            assert res_year.llm_payload["is_long_term_extrapolation"] is True
            assert res_year.llm_payload["requested_horizon_days"] == 365
            assert res_year.llm_payload["forecast_horizon_days"] == 30
            assert "projected_revenue_vnd" not in res_year.llm_payload
            assert res_year.llm_payload["exact_30d_projected_revenue_vnd"] == rev_30d
            assert res_year.llm_payload["rough_extrapolated_revenue_vnd"] > rev_30d * 10
            assert "7, 14" in res_year.llm_payload["model_limitation_note"]
            chart_year = next(c["data"] for c in res_year.cards if c["card_type"] == "revenue_chart")
            assert chart_year["horizon_days"] == 30
            assert len(chart_year["points"]) >= 2

    # 4. Deterministic Basic Mode gives distinct honest answers for week vs month vs year
    resp_week, _ = ask_grocery_copilot(
        question="Tuần tới dự kiến bán bao nhiêu?",
        store=store,
        items=items_7d,
        meta=meta_7d,
        horizon_days=7,
        settings=test_settings,
        db=db_session,
        user=owner_user,
        snapshot_dict=snapshot_dict,
    )
    resp_month, _ = ask_grocery_copilot(
        question="Tháng tới doanh thu dự kiến bao nhiêu?",
        store=store,
        items=items_7d,
        meta=meta_7d,
        horizon_days=7,
        settings=test_settings,
        db=db_session,
        user=owner_user,
        snapshot_dict=snapshot_dict,
    )
    resp_year, _ = ask_grocery_copilot(
        question="năm tới dự kiến bán bao nhiêu",
        store=store,
        items=items_7d,
        meta=meta_7d,
        horizon_days=7,
        settings=test_settings,
        db=db_session,
        user=owner_user,
        snapshot_dict=snapshot_dict,
    )
    assert resp_week.answer_text != resp_month.answer_text
    assert resp_week.answer_text != resp_year.answer_text
    assert "7 ngày" in resp_week.answer_text
    assert "30 ngày" in resp_month.answer_text
    assert "30 ngày" in resp_year.answer_text
    assert "tham khảo" in resp_year.answer_text.lower()
    assert resp_year.actions[0].path == "/app"


def test_all_other_copilot_tools_honor_horizon_and_long_term_limits(
    client,
    db_session: Session,
    test_settings,
    uploaded_store_headers_factory,
) -> None:
    headers = uploaded_store_headers_factory("all-tools-horizon@example.com", "Tạp hóa Full Horizon")
    me = client.get("/api/v1/auth/me", headers=headers).json()
    owner_user = db_session.scalar(select(User).where(User.id == me["user"]["id"]))
    store = db_session.scalar(select(Store).where(Store.id == me["store"]["id"]))
    assert owner_user is not None and store is not None

    snap, upload, sku_overrides = _load_active_snapshot_context(db_session, store)
    snapshot_dict = _build_snapshot_dict(snap, upload)
    items_7d, meta_7d = scale_horizon_items(
        snapshot_dict, horizon_days=7, risk_level="expected", sku_overrides=sku_overrides
    )
    skus = [s for s, m in meta_7d.items() if float(m.get("scaled_demand") or 0) > 0]
    assert len(skus) >= 2
    sku1, sku2 = skus[0], skus[1]
    name1 = str(meta_7d[sku1]["product_name"])

    def _ctx(q: str) -> CopilotToolContext:
        return CopilotToolContext(
            db=db_session,
            store=store,
            user_role="owner",
            items=items_7d,
            meta=meta_7d,
            snapshot_dict=snapshot_dict,
            horizon_days=7,
            mask_cost_for_llm=False,
            user=owner_user,
            sku_overrides=sku_overrides,
            latest_question=q,
        )

    # 1. lookup_sku: 7d vs 30d vs yearly extrapolation
    lk_7 = execute_copilot_tool_v3("lookup_sku", {"query": sku1}, _ctx(f"{name1} tuần tới bán bao nhiêu?"))
    lk_30 = execute_copilot_tool_v3("lookup_sku", {"query": sku1}, _ctx(f"{name1} tháng tới bán bao nhiêu?"))
    lk_yr = execute_copilot_tool_v3("lookup_sku", {"query": sku1}, _ctx(f"{name1} năm tới bán bao nhiêu?"))

    assert lk_7.llm_payload["horizon_days"] == 7
    assert lk_30.llm_payload["horizon_days"] == 30
    d7 = lk_7.llm_payload["items"][0]["scaled_demand"]
    d30 = lk_30.llm_payload["items"][0]["scaled_demand"]
    assert d30 > d7 * 3.5
    assert lk_30.cards[0]["data"]["horizon_days"] == 30

    assert lk_yr.llm_payload["is_long_term_extrapolation"] is True
    assert lk_yr.llm_payload["requested_horizon_days"] == 365
    assert lk_yr.llm_payload["horizon_days"] == 30
    yr_item = lk_yr.llm_payload["items"][0]
    assert "scaled_demand" not in yr_item
    assert yr_item["exact_30d_scaled_demand"] == d30
    assert yr_item["rough_extrapolated_demand"] > d30 * 10
    assert "7, 14" in lk_yr.llm_payload["model_limitation_note"]

    # 2. query_products: 7d vs 30d vs yearly extrapolation
    qp_7 = execute_copilot_tool_v3(
        "query_products",
        {"sort_by": "revenue", "limit": 5},
        _ctx("Tuần tới mặt hàng nào doanh thu cao nhất?"),
    )
    qp_30 = execute_copilot_tool_v3(
        "query_products",
        {"sort_by": "revenue", "limit": 5},
        _ctx("Tháng tới mặt hàng nào doanh thu cao nhất?"),
    )
    qp_yr = execute_copilot_tool_v3(
        "query_products",
        {"sort_by": "revenue", "limit": 5},
        _ctx("Năm tới mặt hàng nào doanh thu cao nhất?"),
    )
    assert qp_7.llm_payload["horizon_days"] == 7
    assert qp_30.llm_payload["horizon_days"] == 30
    assert qp_30.llm_payload["items"][0]["projected_revenue_vnd"] > qp_7.llm_payload["items"][0]["projected_revenue_vnd"] * 3.5
    assert "30 ngày" in qp_30.cards[0]["data"]["subtitle"]
    assert qp_yr.llm_payload["is_long_term_extrapolation"] is True
    assert qp_yr.llm_payload["horizon_days"] == 30
    assert qp_yr.llm_payload["items"][0]["rough_extrapolated_revenue_vnd"] > qp_30.llm_payload["items"][0]["projected_revenue_vnd"] * 10

    # 3. compare_skus: infers 30d from question even when LLM omits horizon_days or sends default 7
    cmp_30 = execute_copilot_tool_v3(
        "compare_skus",
        {"queries": [sku1, sku2], "horizon_days": 7},
        _ctx(f"So sánh {sku1} và {sku2} trong tháng tới"),
    )
    assert cmp_30.llm_payload["horizon_days"] == 30
    assert cmp_30.cards[0]["data"]["horizon_days"] == 30

    cmp_yr = execute_copilot_tool_v3(
        "compare_skus",
        {"queries": [sku1, sku2]},
        _ctx(f"So sánh {sku1} và {sku2} trong năm tới"),
    )
    assert cmp_yr.llm_payload["horizon_days"] == 30
    assert cmp_yr.llm_payload["is_long_term_extrapolation"] is True
    assert cmp_yr.llm_payload["requested_horizon_days"] == 365

    # 4. simulate_scenario & propose_order_draft: infer 30d + scale omitted default budget + clamp >30d cleanly
    sim_30 = execute_copilot_tool_v3(
        "simulate_scenario",
        {},
        _ctx("Tháng tới nên nhập hàng gì?"),
    )
    assert sim_30.llm_payload["horizon_days"] == 30
    # Default budget for 30d must be scaled (~4.28x of 7d default_budget_vnd), NOT raw 7d default!
    assert sim_30.llm_payload["budget_vnd"] > (store.default_budget_vnd or 6_000_000) * 3.5

    sim_q = execute_copilot_tool_v3(
        "simulate_scenario",
        {"budget_vnd": 30_000_000},
        _ctx("Mô phỏng nhập hàng cho quý tới với 30 triệu"),
    )
    assert sim_q.llm_payload["horizon_days"] == 30
    assert sim_q.llm_payload["is_long_term_extrapolation"] is True
    assert sim_q.llm_payload["requested_horizon_days"] == 90
    assert "horizon_clamped_note" in sim_q.llm_payload

    draft_30 = execute_copilot_tool_v3(
        "propose_order_draft",
        {},
        _ctx("Tạo bản nháp nhập hàng cho tháng tới"),
    )
    assert draft_30.allowed is True
    assert draft_30.cards[0]["data"]["preview"]["horizon_days"] == 30
    assert draft_30.cards[0]["data"]["preview"]["budget_vnd"] > (store.default_budget_vnd or 6_000_000) * 3.5

    # 5. Basic Mode honors 30d in budget_simulation, sku_lookup, high_demand ranking, and summary
    bm_budget, _ = ask_grocery_copilot(
        question="Tháng tới có 15 triệu nên nhập gì?",
        store=store,
        items=items_7d,
        meta=meta_7d,
        horizon_days=7,
        settings=test_settings,
        db=db_session,
        user=owner_user,
        snapshot_dict=snapshot_dict,
    )
    assert bm_budget.response_type == "budget_simulation"
    assert bm_budget.data["horizon_days"] == 30
    assert "30 ngày" in bm_budget.answer_text

    bm_sku_30, _ = ask_grocery_copilot(
        question=f"{name1} tháng tới dự kiến bán bao nhiêu?",
        store=store,
        items=items_7d,
        meta=meta_7d,
        horizon_days=7,
        settings=test_settings,
        db=db_session,
        user=owner_user,
        snapshot_dict=snapshot_dict,
    )
    assert "30 ngày" in bm_sku_30.answer_text

    bm_rank_30, _ = ask_grocery_copilot(
        question="Tháng tới mặt hàng nào bán chạy nhất?",
        store=store,
        items=items_7d,
        meta=meta_7d,
        horizon_days=7,
        settings=test_settings,
        db=db_session,
        user=owner_user,
        snapshot_dict=snapshot_dict,
    )
    assert bm_rank_30.response_type == "product_ranking"
    assert "30 ngày" in bm_rank_30.answer_text

    bm_sum_30, _ = ask_grocery_copilot(
        question="Tổng quan tháng tới cần nhập gì?",
        store=store,
        items=items_7d,
        meta=meta_7d,
        horizon_days=7,
        settings=test_settings,
        db=db_session,
        user=owner_user,
        snapshot_dict=snapshot_dict,
    )
    assert "30 ngày" in bm_sum_30.answer_text


def test_agent_updates_conversation_horizon_for_non_budget_cards_and_knowledge_uses_new_ia(
    client,
    db_session: Session,
    test_settings,
    uploaded_store_headers_factory,
    monkeypatch,
) -> None:
    # 1. Knowledge base articles use new simplified IA routes (/app, /app/products, /app/assistant, /app/settings)
    for art in KNOWLEDGE_ARTICLES:
        assert art["related_path"] not in {"/app/forecast", "/app/account", "/app/copilot"}, (
            f"Stale IA route in knowledge article {art['id']}: {art['related_path']}"
        )
        assert "/app/forecast" not in art["content"]
        assert "/app/account" not in art["content"]
        assert "/app/copilot" not in art["content"]

    # 2. Agent updates conversation_horizon_days when revenue_chart card is rendered for 30d
    headers = uploaded_store_headers_factory("ctx-horizon-agent@example.com", "Tạp hóa Context")
    me = client.get("/api/v1/auth/me", headers=headers).json()
    owner_user = db_session.scalar(select(User).where(User.id == me["user"]["id"]))
    store = db_session.scalar(select(Store).where(Store.id == me["store"]["id"]))
    assert owner_user is not None and store is not None
    store.ai_cloud_enabled = True
    store.ai_mask_cost = False
    db_session.commit()

    snap, upload, sku_overrides = _load_active_snapshot_context(db_session, store)
    snapshot_dict = _build_snapshot_dict(snap, upload)
    items_7d, meta_7d = scale_horizon_items(
        snapshot_dict, horizon_days=7, risk_level="expected", sku_overrides=sku_overrides
    )

    from api.services import copilot_service

    calls = {"n": 0}

    def fake_tool_chat(*, config, messages, tools):
        calls["n"] += 1
        if calls["n"] == 1:
            return {
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": "get_monthly_sales", "arguments": "{}"},
                    }
                ],
            }
        return {"content": "Dự kiến 30 ngày tới đạt khoảng 165 triệu.", "tool_calls": []}

    monkeypatch.setattr(copilot_service, "_call_openai_tool_chat", fake_tool_chat)
    test_settings.llm_api_key = "test-key"
    test_settings.llm_base_url = "https://mock.local/v1"
    test_settings.llm_model = "mock-model"

    resp, _ = run_copilot_agent(
        db=db_session,
        store=store,
        user=owner_user,
        settings=test_settings,
        session_id=1,
        session_title="Dự báo tháng tới",
        session_summary=None,
        items=items_7d,
        meta=meta_7d,
        snapshot_dict=snapshot_dict,
        sku_overrides=sku_overrides,
        question="Tháng tới dự kiến bán bao nhiêu?",
        horizon_days=7,
    )
    assert resp.context.get("conversation_horizon_days") == 30
