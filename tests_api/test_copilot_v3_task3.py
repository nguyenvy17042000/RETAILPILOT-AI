"""TDD tests for Agentic Copilot v3 — Task 3: 17-Tool Registry, Analytics/What-If/UX Tools & Rich Card Builders."""
from __future__ import annotations

import re
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.auth import hash_password
from api.models import PosConnection, PurchaseOrder, Store, StoreMemory, User, utcnow
from api.routers.dashboard import _build_snapshot_dict, _load_active_snapshot_context
from api.routers.orders import persist_confirmed_order
from api.schemas import OrderCreateRequest
from api.services.copilot_rich import (
    build_comparison_table_payload,
    build_purchase_order_cards,
    build_tool_steps,
    build_zalo_draft_payload,
    compute_budget_simulation_payload,
)
from api.services.copilot_security import ALLOWED_TOOLS_BY_ROLE
from api.services.copilot_tools import (
    CopilotToolContext,
    ToolExecResult,
    execute_copilot_tool,
    execute_copilot_tool_v3,
    get_openai_tool_schemas,
)
from api.services.engine_adapter import scale_horizon_items


_V3_OWNER_17_TOOLS = {
    "lookup_sku",
    "query_products",
    "compare_skus",
    "get_monthly_sales",
    "get_purchase_orders",
    "get_store_suppliers",
    "get_data_quality_and_sync",
    "search_product_guide",
    "simulate_scenario",
    "ask_clarification",
    "navigate_screen",
    "draft_zalo_message",
    "propose_order_draft",
    "propose_confirm_purchase_order",
    "propose_sku_override",
    "propose_pos_sync",
    "propose_store_memory",
}


def _build_ctx(
    client,
    db_session: Session,
    headers: dict[str, str],
    *,
    role: str = "owner",
    horizon_days: int = 7,
    mask_cost_for_llm: bool = False,
    pos_ctx: dict[str, Any] | None = None,
) -> CopilotToolContext:
    me = client.get("/api/v1/auth/me", headers=headers).json()
    user = db_session.scalar(select(User).where(User.id == me["user"]["id"]))
    store = db_session.scalar(select(Store).where(Store.id == me["store"]["id"]))
    assert user is not None and store is not None

    if role == "staff":
        staff = User(
            identifier=f"staff_{store.id}_{horizon_days}@example.com",
            password_hash=hash_password("Password123!"),
            full_name="Nhân viên Kho",
            role="staff",
            store_id=store.id,
            is_active=True,
            created_at=utcnow(),
        )
        db_session.add(staff)
        db_session.commit()
        db_session.refresh(staff)
        actor = staff
    else:
        actor = user

    snap, upload, sku_overrides = _load_active_snapshot_context(db_session, store)
    snapshot_dict = _build_snapshot_dict(snap, upload)
    items, meta = scale_horizon_items(
        snapshot_dict,
        horizon_days=horizon_days,
        risk_level="expected",
        sku_overrides=sku_overrides,
    )
    return CopilotToolContext(
        db=db_session,
        store=store,
        user_role=role,
        items=items,
        meta=meta,
        snapshot_dict=snapshot_dict,
        horizon_days=horizon_days,
        mask_cost_for_llm=mask_cost_for_llm,
        user=actor,
        session_id=None,
        sku_overrides=sku_overrides,
        pos_ctx=pos_ctx,
    )


def _walk_schema_property_names(schema_obj: Any) -> set[str]:
    names: set[str] = set()
    if isinstance(schema_obj, dict):
        props = schema_obj.get("properties")
        if isinstance(props, dict):
            for k, v in props.items():
                names.add(str(k))
                names.update(_walk_schema_property_names(v))
        if "items" in schema_obj:
            names.update(_walk_schema_property_names(schema_obj["items"]))
    elif isinstance(schema_obj, list):
        for elem in schema_obj:
            names.update(_walk_schema_property_names(elem))
    return names


# ---------------------------------------------------------------------------
# 1. OpenAI Tool Schemas (17 tools, RBAC role filtering, masked tokens)
# ---------------------------------------------------------------------------


def test_get_openai_tool_schemas_role_filtering_and_masked_tokens():
    owner_schemas = get_openai_tool_schemas("owner")
    owner_names = {s["function"]["name"] for s in owner_schemas}
    assert owner_names == _V3_OWNER_17_TOOLS
    assert owner_names.issubset(ALLOWED_TOOLS_BY_ROLE["owner"])

    staff_schemas = get_openai_tool_schemas("staff")
    staff_names = {s["function"]["name"] for s in staff_schemas}
    assert staff_names == set(ALLOWED_TOOLS_BY_ROLE["staff"])
    assert len(staff_names) == 9

    # No tool schema may ever expose store_id, user_id, or raw sql parameters
    for s in owner_schemas + staff_schemas:
        prop_names = _walk_schema_property_names(s["function"]["parameters"])
        assert "store_id" not in prop_names
        assert "user_id" not in prop_names
        assert "sql" not in prop_names

    # Staff schemas hide financial/PO-only fields too
    staff_by_name = {s["function"]["name"]: s["function"]["parameters"] for s in staff_schemas}
    assert "order_code" not in staff_by_name["draft_zalo_message"]["properties"]
    assert "min_margin_pct" not in staff_by_name["query_products"]["properties"]
    assert "margin_pct" not in staff_by_name["query_products"]["properties"]["sort_by"]["enum"]

    # allow_masked_tokens=False -> strict number type on monetary fields
    owner_by_name = {s["function"]["name"]: s["function"]["parameters"] for s in owner_schemas}
    assert owner_by_name["simulate_scenario"]["properties"]["budget_vnd"]["type"] == "number"
    assert owner_by_name["propose_order_draft"]["properties"]["budget_vnd"]["type"] == "number"
    assert owner_by_name["propose_confirm_purchase_order"]["properties"]["budget_vnd"]["type"] == "number"
    override_item_props = owner_by_name["propose_sku_override"]["properties"]["changes"]["items"]["properties"]
    assert override_item_props["purchase_unit_cost"]["type"] == "number"

    # allow_masked_tokens=True -> union ["number", "string"] mentioning [TIEN_N]
    masked_schemas = get_openai_tool_schemas("owner", allow_masked_tokens=True)
    masked_by_name = {s["function"]["name"]: s["function"]["parameters"] for s in masked_schemas}
    for tool_name in ("simulate_scenario", "propose_order_draft", "propose_confirm_purchase_order"):
        prop = masked_by_name[tool_name]["properties"]["budget_vnd"]
        assert prop["type"] == ["number", "string"]
        assert "[TIEN_" in prop["description"]
    masked_cost_prop = (
        masked_by_name["propose_sku_override"]["properties"]["changes"]["items"]["properties"]["purchase_unit_cost"]
    )
    assert masked_cost_prop["type"] == ["number", "string"]
    assert "[TIEN_" in masked_cost_prop["description"]


# ---------------------------------------------------------------------------
# 2. query_products: multi-filters, missing_cost, zero days_of_cover, Staff RBAC
# ---------------------------------------------------------------------------


def test_query_products_multi_filters_margin_sort_missing_cost_and_zero_days_of_cover(
    client, db_session, uploaded_store_headers_factory
):
    headers = uploaded_store_headers_factory("t3_query@example.com", "Tiệm Lọc Hàng")
    pos_ctx = {
        "store_name": "Tiệm Lọc Hàng",
        "branch_name": "Chi nhánh Quận 1",
        "last_synced_at": "2026-11-24T08:30:00+00:00",
        "auto_sync_enabled": True,
        "sync_hour_vn": 22,
        "analyzed_skus": 5,
        "total_catalog_skus": 8,
        "missing_cost_count": 2,
        "missing_cost_skus": [
            {"sku": "MC01", "product_name": "Kẹo dẻo Chupa", "reason": "Thiếu giá vốn trên KiotViet"},
            {"sku": "MC02", "product_name": "Bánh quy bơ", "reason": "Thiếu giá vốn trên KiotViet"},
        ],
        "unsold_count": 1,
        "complete_months_count": 4,
    }
    ctx_owner = _build_ctx(client, db_session, headers, role="owner", pos_ctx=pos_ctx)

    # Inject synthetic edge cases into meta copy:
    # (a) days_of_cover == 0.0 (must sort FIRST, never treated as falsy 999.0!)
    # (b) negative-margin SKU (purchase_unit_cost >= ref_price)
    # (c) overstock SKU (> 45 days_of_cover & opening_stock > 0)
    skus = list(ctx_owner.meta.keys())
    assert len(skus) >= 3
    zero_sku, neg_sku, over_sku = skus[0], skus[1], skus[2]
    ctx_owner.meta[zero_sku]["days_of_cover"] = 0.0
    ctx_owner.meta[zero_sku]["opening_stock"] = 0.0
    ctx_owner.meta[zero_sku]["incoming_stock"] = 0
    ctx_owner.meta[zero_sku]["monthly_demand"] = 60.0
    ctx_owner.meta[neg_sku]["purchase_unit_cost"] = float(ctx_owner.meta[neg_sku]["ref_price"]) + 5_000.0
    ctx_owner.meta[over_sku]["days_of_cover"] = 65.0
    ctx_owner.meta[over_sku]["opening_stock"] = 50.0

    # 1. days_of_cover == 0.0 sorts FIRST in ascending order
    res_low = execute_copilot_tool_v3(
        "query_products",
        {"status": "low", "only_no_incoming": True, "sort_by": "days_of_cover", "sort_dir": "asc", "limit": 5},
        ctx_owner,
    )
    assert isinstance(res_low, ToolExecResult)
    assert res_low.allowed is True
    assert res_low.llm_payload["items"][0]["sku"] == zero_sku
    assert res_low.llm_payload["items"][0]["days_of_cover"] == 0.0
    assert any(c["card_type"] == "product_ranking" for c in res_low.cards)

    # 2. negative_margin filter for Owner
    res_neg = execute_copilot_tool_v3("query_products", {"status": "negative_margin"}, ctx_owner)
    assert res_neg.allowed is True
    assert any(it["sku"] == neg_sku for it in res_neg.llm_payload["items"])

    # 3. overstock filter
    res_over = execute_copilot_tool_v3("query_products", {"status": "overstock"}, ctx_owner)
    assert res_over.allowed is True
    assert any(it["sku"] == over_sku for it in res_over.llm_payload["items"])
    over_card = next(c for c in res_over.cards if c["card_type"] == "product_ranking")
    assert over_card["data"]["ranking_kind"] == "overstock"

    # 4. margin_pct sort desc + min_margin_pct filter
    res_margin = execute_copilot_tool_v3(
        "query_products",
        {"status": "all", "min_margin_pct": 5, "sort_by": "margin_pct", "sort_dir": "desc", "limit": 5},
        ctx_owner,
    )
    assert res_margin.allowed is True
    margins = [it["margin_pct"] for it in res_margin.llm_payload["items"]]
    assert margins == sorted(margins, reverse=True)
    assert all(m >= 5.0 for m in margins)
    assert neg_sku not in [it["sku"] for it in res_margin.llm_payload["items"]]

    # 5. missing_cost filter reads pos_ctx["missing_cost_skus"] & emits missing_cost ranking card
    res_mc = execute_copilot_tool_v3("query_products", {"status": "missing_cost"}, ctx_owner)
    assert res_mc.allowed is True
    assert res_mc.llm_payload["matched_count"] == 2
    assert [it["sku"] for it in res_mc.llm_payload["items"]] == ["MC01", "MC02"]
    mc_card = next(c for c in res_mc.cards if c["card_type"] == "product_ranking")
    assert mc_card["data"]["ranking_kind"] == "missing_cost"

    # 6. Staff RBAC: strips financial keys, ignores min_margin_pct, falls back financial sort to days_of_cover
    ctx_staff = _build_ctx(client, db_session, headers, role="staff", pos_ctx=pos_ctx)
    ctx_staff.meta[zero_sku]["days_of_cover"] = 0.0
    ctx_staff.meta[zero_sku]["monthly_demand"] = 60.0
    res_staff = execute_copilot_tool_v3(
        "query_products",
        {"status": "all", "min_margin_pct": 95, "sort_by": "margin_pct", "sort_dir": "desc", "limit": 10},
        ctx_staff,
    )
    assert res_staff.allowed is True
    assert res_staff.llm_payload["sort_by"] == "days_of_cover"
    assert len(res_staff.llm_payload["items"]) >= 1  # min_margin_pct=95 was silently ignored!
    for it in res_staff.llm_payload["items"]:
        for banned_k in ("purchase_unit_cost_vnd", "ref_price_vnd", "capital_vnd", "margin_pct", "projected_revenue_vnd"):
            assert banned_k not in it
    staff_card = next(c for c in res_staff.cards if c["card_type"] == "product_ranking")
    assert staff_card["data"]["can_view_financials"] is False
    assert all(r.get("value_vnd") is None for r in staff_card["data"]["rows"])

    # Staff requesting negative_margin gets 0 items (no financial leak)
    res_staff_neg = execute_copilot_tool_v3("query_products", {"status": "negative_margin"}, ctx_staff)
    assert res_staff_neg.allowed is True
    assert res_staff_neg.llm_payload["matched_count"] == 0
    assert res_staff_neg.llm_payload["items"] == []


# ---------------------------------------------------------------------------
# 3. compare_skus: side-by-side comparison_table card (Owner vs Staff)
# ---------------------------------------------------------------------------


def test_compare_skus_side_by_side_owner_vs_staff_and_horizon_rescale(
    client, db_session, uploaded_store_headers_factory
):
    headers = uploaded_store_headers_factory("t3_compare@example.com", "Tiệm So Sánh")
    ctx_owner = _build_ctx(client, db_session, headers, role="owner", horizon_days=7)
    skus = list(ctx_owner.meta.keys())
    assert len(skus) >= 2
    name_1 = ctx_owner.meta[skus[0]]["product_name"]
    name_2 = ctx_owner.meta[skus[1]]["product_name"]

    # Owner comparing 2 SKUs on rescaled 14-day horizon (also test deduplication of duplicate query)
    res_owner = execute_copilot_tool_v3(
        "compare_skus",
        {"queries": [name_1, name_2, name_1], "horizon_days": 14},
        ctx_owner,
    )
    assert res_owner.allowed is True
    assert res_owner.llm_payload["horizon_days"] == 14
    assert res_owner.llm_payload["matched_count"] == 2
    comp_cards = [c for c in res_owner.cards if c["card_type"] == "comparison_table"]
    assert len(comp_cards) == 1
    card_data = comp_cards[0]["data"]
    assert card_data["horizon_days"] == 14
    assert card_data["can_view_financials"] is True
    assert len(card_data["products"]) == 2
    row_labels = [r["metric_label"].lower() for r in card_data["rows"]]
    assert any("giá nhập" in lbl for lbl in row_labels)
    assert any("giá bán" in lbl for lbl in row_labels)
    assert any("biên" in lbl for lbl in row_labels)
    assert any("lãi gộp" in lbl for lbl in row_labels)

    # Staff comparing same 2 SKUs: ALL financial rows & keys MUST be stripped!
    ctx_staff = _build_ctx(client, db_session, headers, role="staff", horizon_days=7)
    res_staff = execute_copilot_tool_v3(
        "compare_skus",
        {"queries": [name_1, name_2], "horizon_days": 7},
        ctx_staff,
    )
    assert res_staff.allowed is True
    staff_card = next(c for c in res_staff.cards if c["card_type"] == "comparison_table")["data"]
    assert staff_card["can_view_financials"] is False
    for row in staff_card["rows"]:
        assert row.get("format") not in ("vnd", "pct")
        lbl = row["metric_label"].lower()
        for banned in ("giá nhập", "giá bán", "lãi", "biên", "doanh thu", "vốn"):
            assert banned not in lbl, f"Staff comparison leaked financial row: {row}"
    for prod in res_staff.llm_payload["products"]:
        for banned_k in (
            "purchase_unit_cost_vnd",
            "ref_price_vnd",
            "margin_pct",
            "unit_profit_vnd",
            "projected_gross_profit_vnd",
        ):
            assert banned_k not in prod

    # Direct rich builder unit check
    direct_staff = build_comparison_table_payload(
        skus=skus[:2], meta=ctx_staff.meta, horizon_days=7, can_view_financials=False
    )
    assert direct_staff["can_view_financials"] is False
    assert all(r.get("format") not in ("vnd", "pct") for r in direct_staff["rows"])


# ---------------------------------------------------------------------------
# 4. get_data_quality_and_sync & search_product_guide
# ---------------------------------------------------------------------------


def test_get_data_quality_and_sync_and_search_product_guide(
    client, db_session, uploaded_store_headers_factory
):
    headers = uploaded_store_headers_factory("t3_dq@example.com", "Tiệm Chất Lượng")
    pos_ctx = {
        "store_name": "Tiệm Chất Lượng",
        "branch_name": "Chi nhánh Bình Thạnh",
        "last_synced_at": "2026-11-24T09:00:00+00:00",
        "auto_sync_enabled": True,
        "sync_hour_vn": 23,
        "analyzed_skus": 10,
        "total_catalog_skus": 13,
        "missing_cost_count": 2,
        "missing_cost_skus": [
            {"sku": "M1", "product_name": "Nước suối Aquafina", "reason": "Thiếu giá vốn trên KiotViet"},
            {"sku": "M2", "product_name": "Bánh Snack Oishi", "reason": "Thiếu giá vốn trên KiotViet"},
        ],
        "unsold_count": 1,
        "complete_months_count": 6,
    }
    ctx = _build_ctx(client, db_session, headers, role="staff", pos_ctx=pos_ctx)

    res_dq = execute_copilot_tool_v3("get_data_quality_and_sync", {}, ctx)
    assert res_dq.allowed is True
    p = res_dq.llm_payload
    assert p["branch_name"] == "Chi nhánh Bình Thạnh"
    assert p["auto_sync_enabled"] is True
    assert p["sync_hour_vn"] == 23
    assert p["missing_cost_count"] == 2
    assert len(p["missing_cost_skus"]) == 2
    assert p["unsold_count"] == 1
    assert p["complete_months_count"] >= 1
    # Forecast method must use plain Vietnamese with zero developer jargon
    method_str = str(p["forecast_method"])
    assert len(method_str) > 10
    for banned in ("lightgbm", "wape", "mape", "walk-forward", "or-tools", "mip"):
        assert banned not in method_str.lower()
    assert re.search(r"\bML\b", method_str) is None
    # Emits product_ranking (missing_cost) card when missing_cost_count > 0
    mc_cards = [c for c in res_dq.cards if c["card_type"] == "product_ranking"]
    assert len(mc_cards) == 1
    assert mc_cards[0]["data"]["ranking_kind"] == "missing_cost"

    # search_product_guide works for both Staff and Owner
    res_guide = execute_copilot_tool_v3(
        "search_product_guide", {"query": "cách lấy Client ID và Mã bảo mật KiotViet"}, ctx
    )
    assert res_guide.allowed is True
    assert res_guide.llm_payload["match_count"] >= 1
    assert any("Client ID" in a["content"] for a in res_guide.llm_payload["articles"])


# ---------------------------------------------------------------------------
# 5. simulate_scenario: shocks, supplier_filter, exclude_skus, item_quantities
# ---------------------------------------------------------------------------


def test_simulate_scenario_shocks_filters_item_quantities_and_rbac(
    client, db_session, uploaded_store_headers_factory
):
    headers = uploaded_store_headers_factory("t3_sim@example.com", "Tiệm Mô Phỏng")
    ctx_owner = _build_ctx(client, db_session, headers, role="owner", horizon_days=7)
    all_skus = list(ctx_owner.meta.keys())
    assert len(all_skus) >= 3
    excluded_sku = all_skus[0]
    chosen_supplier = str(ctx_owner.meta[all_skus[1]]["supplier"])

    # 1. Non-zero shocks + 14-day rescale + supplier_filter + exclude_skus
    res_shock = execute_copilot_tool_v3(
        "simulate_scenario",
        {
            "budget_vnd": 5_000_000,
            "horizon_days": 14,
            "cost_delta_pct": 5,
            "price_delta_pct": -2,
            "demand_delta_pct": 20,
            "risk_level": "optimistic",
            "supplier_filter": chosen_supplier,
            "exclude_skus": [excluded_sku],
        },
        ctx_owner,
    )
    assert res_shock.allowed is True
    assert res_shock.llm_payload["valid"] is True
    assert res_shock.llm_payload["horizon_days"] == 14
    assert res_shock.llm_payload["is_hypothetical_shock"] is True

    sim_card = next(c for c in res_shock.cards if c["card_type"] == "budget_simulation")["data"]
    assert sim_card["is_hypothetical_shock"] is True
    assert sim_card["cost_delta_pct"] == 5
    assert sim_card["price_delta_pct"] == -2
    assert sim_card["demand_delta_pct"] == 20
    assert "Giả định" in str(sim_card["shock_summary"])
    assert "+5%" in str(sim_card["shock_summary"])
    assert "+20%" in str(sim_card["shock_summary"])

    # item_quantities covers EVERY SKU in store catalog; excluded & other-supplier SKUs are 0
    qty_map = sim_card["item_quantities"]
    assert isinstance(qty_map, dict)
    assert set(qty_map.keys()) == set(all_skus)
    assert qty_map[excluded_sku] == 0
    for sku, m in ctx_owner.meta.items():
        if str(m.get("supplier")) != chosen_supplier:
            assert qty_map[sku] == 0
    for it in sim_card["items"]:
        assert it["sku"] != excluded_sku
        assert it["supplier"] == chosen_supplier
        assert qty_map[it["sku"]] == it["buy_qty"]

    # 2. Baseline (zero shocks) sets is_hypothetical_shock=False and shock_summary=None
    res_base = execute_copilot_tool_v3(
        "simulate_scenario",
        {"budget_vnd": 4_000_000, "horizon_days": 7},
        ctx_owner,
    )
    assert res_base.allowed is True
    base_card = next(c for c in res_base.cards if c["card_type"] == "budget_simulation")["data"]
    assert base_card["is_hypothetical_shock"] is False
    assert base_card["shock_summary"] is None

    # 3. Masking mode: Owner UI card keeps real VND while llm_payload omits raw VND prices
    ctx_masked = _build_ctx(client, db_session, headers, role="owner", mask_cost_for_llm=True)
    res_masked = execute_copilot_tool_v3(
        "simulate_scenario",
        {"budget_vnd": 4_000_000, "horizon_days": 7},
        ctx_masked,
        for_llm=True,
    )
    assert res_masked.allowed is True
    assert "budget_vnd" not in res_masked.llm_payload
    assert "total_cost_vnd" not in res_masked.llm_payload
    masked_card = next(c for c in res_masked.cards if c["card_type"] == "budget_simulation")["data"]
    assert masked_card["budget_vnd"] == 4_000_000
    assert masked_card["total_cost_vnd"] is not None

    # 4. Staff denied on simulate_scenario
    ctx_staff = _build_ctx(client, db_session, headers, role="staff")
    res_staff = execute_copilot_tool_v3("simulate_scenario", {"budget_vnd": 4_000_000}, ctx_staff)
    assert res_staff.allowed is False
    assert res_staff.llm_payload.get("denied") is True


# ---------------------------------------------------------------------------
# 6. ask_clarification & navigate_screen
# ---------------------------------------------------------------------------


def test_ask_clarification_and_navigate_screen_strict_whitelist(
    client, db_session, uploaded_store_headers_factory
):
    headers = uploaded_store_headers_factory("t3_ux@example.com", "Tiệm Điều Hướng")
    ctx_staff = _build_ctx(client, db_session, headers, role="staff")

    # ask_clarification emits clarification card and sets stop_loop=True
    res_clar = execute_copilot_tool_v3(
        "ask_clarification",
        {
            "question": "Bạn muốn kiểm tra loại sữa nào?",
            "options": [
                {"label": "Sữa tươi Vinamilk 180ml", "value": "Kiểm tra tồn kho Sữa tươi Vinamilk 180ml"},
                {"label": "Sữa đặc Ông Thọ", "value": "Kiểm tra tồn kho Sữa đặc Ông Thọ"},
            ],
        },
        ctx_staff,
    )
    assert res_clar.allowed is True
    assert res_clar.stop_loop is True
    assert len(res_clar.cards) == 1
    assert res_clar.cards[0]["card_type"] == "clarification"
    assert len(res_clar.cards[0]["data"]["options"]) == 2

    # Invalid clarification (< 2 options) does not stop loop with broken card
    res_bad_clar = execute_copilot_tool_v3(
        "ask_clarification",
        {"question": "Chọn gì?", "options": [{"label": "Chỉ 1", "value": "1"}]},
        ctx_staff,
    )
    assert res_bad_clar.stop_loop is False
    assert res_bad_clar.cards == []

    # navigate_screen valid whitelisted routes + safe query params
    res_nav = execute_copilot_tool_v3(
        "navigate_screen",
        {
            "screen": "inventory",
            "filters": {"status": "low", "q": "Vinamilk", "evil_key": "ignored"},
            "label": "Xem hàng sắp hết",
        },
        ctx_staff,
    )
    assert res_nav.allowed is True
    assert len(res_nav.actions) == 1
    cta = res_nav.actions[0]
    assert cta.type == "navigate"
    assert cta.path.startswith("/app/inventory?")
    assert "status=low" in cta.path
    assert "q=Vinamilk" in cta.path
    assert "evil_key" not in cta.path

    # Reject invalid / external paths
    for bad_screen in ("https://evil.com", "//evil.com/phish", "/admin", "../etc/passwd", "settings"):
        res_bad = execute_copilot_tool_v3("navigate_screen", {"screen": bad_screen}, ctx_staff)
        assert res_bad.allowed is False
        assert res_bad.actions == []


# ---------------------------------------------------------------------------
# 7. draft_zalo_message: Owner (items + order_code) vs strict Staff RBAC
# ---------------------------------------------------------------------------


def test_draft_zalo_message_owner_and_strict_staff_rbac(
    client, db_session, uploaded_store_headers_factory
):
    headers_a = uploaded_store_headers_factory("t3_zalo_a@example.com", "Tiệm Zalo A")
    headers_b = uploaded_store_headers_factory("t3_zalo_b@example.com", "Tiệm Zalo B")

    ctx_owner_a = _build_ctx(client, db_session, headers_a, role="owner")
    ctx_staff_a = _build_ctx(client, db_session, headers_a, role="staff")
    ctx_owner_b = _build_ctx(client, db_session, headers_b, role="owner")

    first_sku = next(iter(ctx_owner_a.meta.keys()))
    first_meta = ctx_owner_a.meta[first_sku]
    supplier_a = str(first_meta["supplier"])
    qty = max(int(first_meta["minimum_order_qty"]), int(first_meta["pack_size"]))

    # Create a real PurchaseOrder on Store A
    po_a = persist_confirmed_order(
        db_session,
        ctx_owner_a.store,
        OrderCreateRequest(
            horizon_days=7,
            preset_mode="custom",
            budget_vnd=5_000_000,
            manual_overrides={s: (qty if s == first_sku else 0) for s in ctx_owner_a.meta},
        ),
    )
    order_code_a = f"PO-{po_a.id:05d}"

    # 1. Staff MUST be denied when passing order_code
    res_staff_po = execute_copilot_tool_v3(
        "draft_zalo_message",
        {"supplier": supplier_a, "order_code": order_code_a},
        ctx_staff_a,
    )
    assert res_staff_po.allowed is False
    assert res_staff_po.llm_payload.get("denied") is True
    assert res_staff_po.cards == []

    # 2. Staff passing explicit items succeeds with ZERO VND prices or currency symbols
    res_staff_ok = execute_copilot_tool_v3(
        "draft_zalo_message",
        {"supplier": supplier_a, "items": [{"sku": first_sku, "qty": 5}]},
        ctx_staff_a,
    )
    assert res_staff_ok.allowed is True
    assert len(res_staff_ok.cards) == 1
    assert res_staff_ok.cards[0]["card_type"] == "zalo_draft"
    zalo_staff_text = res_staff_ok.cards[0]["data"]["message_text"]
    assert str(first_meta["product_name"]) in zalo_staff_text
    assert "5" in zalo_staff_text
    assert "đ" not in zalo_staff_text
    assert "VNĐ" not in zalo_staff_text
    assert "VND" not in zalo_staff_text
    assert "₫" not in zalo_staff_text
    unit_cost_int = str(int(round(float(first_meta["purchase_unit_cost"]))))
    assert unit_cost_int not in zalo_staff_text

    # 3. Owner passing explicit items includes VND subtotal/total
    res_owner_items = execute_copilot_tool_v3(
        "draft_zalo_message",
        {"supplier": supplier_a, "items": [{"sku": first_sku, "qty": 3}]},
        ctx_owner_a,
    )
    assert res_owner_items.allowed is True
    owner_text = res_owner_items.cards[0]["data"]["message_text"]
    assert "đ" in owner_text
    assert str(first_meta["product_name"]) in owner_text

    # 4. Owner passing real order_code drafts directly from Store A's PO
    res_owner_po = execute_copilot_tool_v3(
        "draft_zalo_message",
        {"supplier": supplier_a, "order_code": order_code_a},
        ctx_owner_a,
    )
    assert res_owner_po.allowed is True
    assert res_owner_po.cards[0]["data"]["order_code"] == order_code_a
    assert order_code_a in res_owner_po.cards[0]["data"]["message_text"]

    # 5. Cross-tenant isolation: Store B Owner cannot draft from Store A's PO
    res_cross = execute_copilot_tool_v3(
        "draft_zalo_message",
        {"supplier": supplier_a, "order_code": order_code_a},
        ctx_owner_b,
    )
    assert res_cross.cards == []
    assert "không tìm thấy" in str(res_cross.llm_payload.get("error", "")).lower()


# ---------------------------------------------------------------------------
# 8. HITL propose_* delegation, read-tool rich cards, build_tool_steps & v2 compat
# ---------------------------------------------------------------------------


def test_propose_delegation_read_cards_step_labels_and_v2_backward_compat(
    client, db_session, uploaded_store_headers_factory
):
    headers = uploaded_store_headers_factory("t3_hitl@example.com", "Tiệm Hành Động")
    ctx_owner = _build_ctx(client, db_session, headers, role="owner")
    ctx_staff = _build_ctx(client, db_session, headers, role="staff")

    # Configure a live PosConnection with encrypted credentials so propose_pos_sync can succeed
    from api.config import get_settings
    from api.services.pos_sync_service import encrypt_credentials

    conn = PosConnection(
        store_id=ctx_owner.store.id,
        provider="kiotviet",
        retailer_name="taphoahd",
        branch_name="Chi nhánh 1",
        use_test_mode=False,
        encrypted_credentials=encrypt_credentials(
            {"client_id": "kv-cid", "client_secret": "kv-csec"}, get_settings()
        ),
        auto_sync_enabled=True,
        sync_hour_vn=22,
        updated_at=utcnow(),
    )
    db_session.add(conn)
    db_session.commit()

    first_sku = next(
        sku
        for sku, m in ctx_owner.meta.items()
        if float(m["ref_price"]) > float(m["purchase_unit_cost"]) > 0
    )
    first_name = ctx_owner.meta[first_sku]["product_name"]

    # 1. All 5 propose_* tools produce action_proposal card for Owner and are denied for Staff
    propose_calls = [
        ("propose_order_draft", {"budget_vnd": 4_000_000, "horizon_days": 7}),
        ("propose_confirm_purchase_order", {"budget_vnd": 4_000_000, "horizon_days": 7, "items": [{"sku": first_sku, "qty": 2}]}),
        ("propose_sku_override", {"changes": [{"sku": first_sku, "pack_size": 2}]}),
        ("propose_pos_sync", {"full_resync": False}),
        ("propose_store_memory", {"operation": "save", "category": "purchasing_rule", "content": "Ưu tiên giao trong ngày"}),
    ]
    for tool_name, args in propose_calls:
        r_owner = execute_copilot_tool_v3(tool_name, args, ctx_owner)
        assert r_owner.allowed is True, f"{tool_name} failed for owner: {r_owner.llm_payload}"
        assert len(r_owner.cards) == 1
        assert r_owner.cards[0]["card_type"] == "action_proposal"
        assert r_owner.cards[0]["data"]["status"] == "pending"

        r_staff = execute_copilot_tool_v3(tool_name, args, ctx_staff)
        assert r_staff.allowed is False
        assert r_staff.llm_payload.get("denied") is True
        assert r_staff.cards == []

    # 2. Read tools emit rich cards in execute_copilot_tool_v3
    r_sku = execute_copilot_tool_v3("lookup_sku", {"query": first_sku, "limit": 5}, ctx_owner)
    assert r_sku.allowed is True
    assert any(c["card_type"] == "product_insight" for c in r_sku.cards)

    r_sales = execute_copilot_tool_v3("get_monthly_sales", {"include_forecast_bar": True}, ctx_owner)
    assert r_sales.allowed is True
    assert any(c["card_type"] == "revenue_chart" for c in r_sales.cards)

    # Persist 1 PO so get_purchase_orders emits purchase_order card
    persist_confirmed_order(
        db_session,
        ctx_owner.store,
        OrderCreateRequest(
            horizon_days=7,
            preset_mode="custom",
            budget_vnd=5_000_000,
            manual_overrides={s: (2 if s == first_sku else 0) for s in ctx_owner.meta},
        ),
    )
    r_po = execute_copilot_tool_v3("get_purchase_orders", {"limit": 3}, ctx_owner)
    assert r_po.allowed is True
    assert any(c["card_type"] == "purchase_order" for c in r_po.cards)

    r_sup = execute_copilot_tool_v3("get_store_suppliers", {}, ctx_owner)
    assert r_sup.allowed is True
    sup_cards = [c for c in r_sup.cards if c["card_type"] == "product_ranking"]
    assert len(sup_cards) == 1
    assert sup_cards[0]["data"]["ranking_kind"] == "suppliers"

    # 3. build_tool_steps covers all 17 v3 tools in plain Vietnamese without jargon
    steps = build_tool_steps(sorted(_V3_OWNER_17_TOOLS), "text")
    assert len(steps) == 17
    for step in steps:
        assert step.label and len(step.label) >= 6
        for banned in ("or-tools", "mip", "sql", "llm", "lightgbm", "wape"):
            assert banned not in step.label.lower(), f"Jargon in step label: {step.label}"

    # 4. Legacy v2 execute_copilot_tool remains 100% backward-compatible
    ok_v2, res_v2 = execute_copilot_tool("lookup_sku", {"query": first_name, "limit": 3}, ctx_owner)
    assert ok_v2 is True
    assert res_v2["match_count"] >= 1
    ok_bad_v2, res_bad_v2 = execute_copilot_tool("run_raw_sql", {"sql": "SELECT 1"}, ctx_owner)
    assert ok_bad_v2 is False
    assert res_bad_v2.get("denied") is True


# ---------------------------------------------------------------------------
# 9. Edge-case hardening: null LLM args, include_only_skus, zero filters, Staff Zalo fallback
# ---------------------------------------------------------------------------


def test_edge_cases_null_args_zero_filters_include_only_and_masked_neg_margin(
    client, db_session, uploaded_store_headers_factory
):
    headers = uploaded_store_headers_factory("t3_edge@example.com", "Tiệm Biên")
    ctx_owner = _build_ctx(client, db_session, headers, role="owner", mask_cost_for_llm=True)
    ctx_staff = _build_ctx(client, db_session, headers, role="staff")

    skus = list(ctx_owner.meta.keys())
    assert len(skus) >= 3
    s0, s1 = skus[0], skus[1]

    # 1. LLM passing explicit None for optional shock fields must NOT crash or fail validation
    res_null = execute_copilot_tool_v3(
        "simulate_scenario",
        {
            "budget_vnd": 4_000_000,
            "cost_delta_pct": None,
            "price_delta_pct": None,
            "demand_delta_pct": None,
            "include_only_skus": [s0],
        },
        ctx_owner,
    )
    assert res_null.allowed is True
    assert res_null.llm_payload["valid"] is True
    sim_card = res_null.cards[0]["data"]
    assert sim_card["is_hypothetical_shock"] is False
    # All non-included SKUs have item_quantities == 0
    for other_sku in skus[1:]:
        assert sim_card["item_quantities"][other_sku] == 0

    # 2. Out-of-range shock returns structured validation error without crashing
    res_oob = execute_copilot_tool_v3(
        "simulate_scenario",
        {"budget_vnd": 4_000_000, "cost_delta_pct": -95},
        ctx_owner,
    )
    assert res_oob.llm_payload["valid"] is False
    assert res_oob.cards == []

    # 3. max_days_of_cover=0 (falsy zero!) strictly filters to days_of_cover == 0.0
    ctx_owner.meta[s0]["days_of_cover"] = 0.0
    ctx_owner.meta[s0]["monthly_demand"] = 30.0
    res_zero_filter = execute_copilot_tool_v3(
        "query_products",
        {"status": "all", "max_days_of_cover": 0},
        ctx_owner,
    )
    assert res_zero_filter.allowed is True
    assert [it["sku"] for it in res_zero_filter.llm_payload["items"]] == [s0]

    # 4. Staff Zalo fallback (no explicit items, no order_code) drafts from supplier low-stock with zero VND
    sup_s0 = str(ctx_staff.meta[s0]["supplier"])
    ctx_staff.meta[s0]["days_of_cover"] = 1.0
    ctx_staff.meta[s0]["monthly_demand"] = 60.0
    res_staff_fb = execute_copilot_tool_v3(
        "draft_zalo_message",
        {"supplier": sup_s0, "note": "Giao trước 10h, tối đa 500.000đ"},
        ctx_staff,
    )
    assert res_staff_fb.allowed is True
    fb_text = res_staff_fb.cards[0]["data"]["message_text"]
    assert "500.000" not in fb_text
    assert "VND" not in fb_text and "VNĐ" not in fb_text

    # 5. Masked Owner negative-margin rejection strips raw VND costs from blocked_skus in llm_payload
    ctx_owner.meta[s1]["purchase_unit_cost"] = float(ctx_owner.meta[s1]["ref_price"]) + 10_000.0
    res_neg_po = execute_copilot_tool_v3(
        "propose_confirm_purchase_order",
        {"horizon_days": 7, "budget_vnd": 4_000_000, "items": [{"sku": s1, "qty": 2}]},
        ctx_owner,
        for_llm=True,
    )
    assert res_neg_po.allowed is False
    assert res_neg_po.cards == []
    blocked = res_neg_po.llm_payload.get("blocked_skus") or []
    assert len(blocked) == 1
    assert blocked[0]["sku"] == s1
    assert "purchase_unit_cost_vnd" not in blocked[0]
    assert "ref_price_vnd" not in blocked[0]


# ---------------------------------------------------------------------------
# 10. Review-finding regression tests (F1-F4)
# ---------------------------------------------------------------------------


def test_review_f1_mask_cost_for_llm_hides_shorthand_across_all_propose_tools(
    client, db_session, uploaded_store_headers_factory
):
    import json

    headers = uploaded_store_headers_factory("t3_rev_f1@example.com", "Tiệm Che Giá HITL")
    ctx_masked = _build_ctx(client, db_session, headers, role="owner", mask_cost_for_llm=True)

    target_sku = next(
        sku
        for sku, m in ctx_masked.meta.items()
        if float(m["ref_price"]) > float(m["purchase_unit_cost"]) > 0
    )
    unit_cost = float(ctx_masked.meta[target_sku]["purchase_unit_cost"])
    qty = max(int(ctx_masked.meta[target_sku]["minimum_order_qty"]), int(ctx_masked.meta[target_sku]["pack_size"]))

    def _assert_no_money_leak(payload: dict[str, Any], forbidden: tuple[str, ...]) -> None:
        blob = json.dumps(payload, ensure_ascii=False)
        assert not re.search(
            r"\d[\d.,]*\s*(?:đ(?![a-zA-ZÀ-ỹ])|₫|vnđ|vnd|k\b|tr\d*\b|triệu)",
            blob,
            re.IGNORECASE,
        ), f"Monetary pattern leaked into llm_payload: {blob}"
        for lit in forbidden:
            assert lit.lower() not in blob.lower(), f"Literal {lit!r} leaked into llm_payload: {blob}"

    # 1. propose_store_memory (save) with VND, 120k, 4tr5 shorthands
    sensitive_rule = "Ngân sách tối đa 4.500.000đ, không nhập giá trên 120k và trần tuần là 4tr5"
    res_mem_save = execute_copilot_tool_v3(
        "propose_store_memory",
        {"operation": "save", "category": "budget_pref", "content": sensitive_rule},
        ctx_masked,
        for_llm=True,
    )
    assert res_mem_save.allowed is True
    _assert_no_money_leak(res_mem_save.llm_payload, ("4.500.000", "120k", "4tr5"))
    # UI card keeps exact full text for authenticated Owner
    assert res_mem_save.cards[0]["data"]["preview"]["content"] == sensitive_rule

    # 2. propose_store_memory (delete) on a persisted memory containing monetary shorthands
    mem = StoreMemory(
        store_id=ctx_masked.store.id,
        user_id=ctx_masked.user.id,
        category="budget_pref",
        content=sensitive_rule,
        source="user",
        is_active=True,
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db_session.add(mem)
    db_session.commit()
    db_session.refresh(mem)

    res_mem_del = execute_copilot_tool_v3(
        "propose_store_memory",
        {"operation": "delete", "memory_id": mem.id},
        ctx_masked,
        for_llm=True,
    )
    assert res_mem_del.allowed is True
    _assert_no_money_leak(res_mem_del.llm_payload, ("4.500.000", "120k", "4tr5"))
    assert res_mem_del.cards[0]["data"]["preview"]["content"] == sensitive_rule

    # 3. propose_order_draft (over-budget tight cap triggers warning)
    tight_budget = max(1_000, int(round(unit_cost * max(1, qty - 1))))
    res_draft = execute_copilot_tool_v3(
        "propose_order_draft",
        {
            "budget_vnd": tight_budget,
            "horizon_days": 7,
            "item_overrides": [{"sku": target_sku, "qty": qty + 2}],
            "override_mode": "only_listed",
        },
        ctx_masked,
        for_llm=True,
    )
    assert res_draft.allowed is True
    _assert_no_money_leak(res_draft.llm_payload, (str(int(round(unit_cost))),))
    assert res_draft.cards[0]["data"]["preview"]["total_cost_vnd"] > 0

    # 4. propose_confirm_purchase_order (over-budget)
    res_po = execute_copilot_tool_v3(
        "propose_confirm_purchase_order",
        {
            "budget_vnd": tight_budget,
            "horizon_days": 7,
            "items": [{"sku": target_sku, "qty": qty + 2}],
        },
        ctx_masked,
        for_llm=True,
    )
    assert res_po.allowed is True
    _assert_no_money_leak(res_po.llm_payload, (str(int(round(unit_cost))),))
    assert res_po.cards[0]["data"]["preview"]["total_cost_vnd"] > 0

    # 5. propose_sku_override with purchase_unit_cost
    res_ov = execute_copilot_tool_v3(
        "propose_sku_override",
        {"changes": [{"sku": target_sku, "purchase_unit_cost": 120_000}]},
        ctx_masked,
        for_llm=True,
    )
    assert res_ov.allowed is True
    _assert_no_money_leak(res_ov.llm_payload, ("120000", "120.000"))
    assert res_ov.cards[0]["data"]["preview"]["changes"][0]["after"]["purchase_unit_cost"] == 120_000


def test_review_f2_staff_lookup_sku_product_insight_hides_all_margin_and_cost_info(
    client, db_session, uploaded_store_headers_factory
):
    headers = uploaded_store_headers_factory("t3_rev_f2@example.com", "Tiệm Ẩn Biên Lãi")
    ctx_owner = _build_ctx(client, db_session, headers, role="owner")
    ctx_staff = _build_ctx(client, db_session, headers, role="staff")

    skus = [
        sku
        for sku, m in ctx_staff.meta.items()
        if float(m["ref_price"]) > float(m["purchase_unit_cost"]) > 0
    ]
    assert len(skus) >= 2
    pos_sku, neg_sku = skus[0], skus[1]

    # Force neg_sku into negative margin on both contexts
    for ctx_ref in (ctx_owner, ctx_staff):
        ctx_ref.meta[neg_sku]["purchase_unit_cost"] = float(ctx_ref.meta[neg_sku]["ref_price"]) + 5_000.0
        for it in ctx_ref.items:
            if it.sku == neg_sku:
                it.purchase_unit_cost = float(ctx_ref.meta[neg_sku]["purchase_unit_cost"])

    banned_terms = ("giá nhập", "giá bán", "biên", "lãi", "vốn", "ngân sách")

    for probe_sku in (pos_sku, neg_sku):
        res = execute_copilot_tool_v3("lookup_sku", {"query": probe_sku, "limit": 5}, ctx_staff)
        assert res.allowed is True
        pi_cards = [c for c in res.cards if c["card_type"] == "product_insight"]
        assert len(pi_cards) == 1
        d = pi_cards[0]["data"]
        assert d["can_view_financials"] is False
        assert d["margin_pct"] is None
        assert d["estimated_cost_vnd"] is None
        assert d["unit_cost_vnd"] is None
        assert d["ref_price_vnd"] is None
        assert d["unit_profit_vnd"] is None
        assert d["total_gross_profit_vnd"] is None
        assert d["new_purchase_gross_profit_vnd"] is None
        assert d["profit_scope_note"] is None
        assert d["status"] != "warning"
        text_blob = (
            str(d["status_label"])
            + " "
            + " ".join(f"{r.get('title', '')} {r.get('detail', '')}" for r in (d.get("reasons") or []))
        ).lower()
        for term in banned_terms:
            assert term not in text_blob, f"Staff product_insight leaked '{term}' for {probe_sku}: {d}"

    # Owner still sees negative-margin warning and numeric margin_pct
    res_owner_neg = execute_copilot_tool_v3("lookup_sku", {"query": neg_sku, "limit": 5}, ctx_owner)
    owner_pi = next(c for c in res_owner_neg.cards if c["card_type"] == "product_insight")["data"]
    assert owner_pi["can_view_financials"] is True
    assert owner_pi["status"] == "warning"
    assert isinstance(owner_pi["margin_pct"], float)
    assert owner_pi["margin_pct"] < 0


def test_review_f3_staff_po_sales_denials_and_po_lookup_over_10_and_invalid_code(
    client, db_session, uploaded_store_headers_factory
):
    headers = uploaded_store_headers_factory("t3_rev_f3@example.com", "Tiệm Nhiều Đơn PO")
    ctx_owner = _build_ctx(client, db_session, headers, role="owner")
    ctx_staff = _build_ctx(client, db_session, headers, role="staff")

    # 1. Explicit Staff denials on get_monthly_sales and get_purchase_orders
    for denied_tool in ("get_monthly_sales", "get_purchase_orders"):
        r = execute_copilot_tool_v3(denied_tool, {}, ctx_staff)
        assert r.allowed is False
        assert r.llm_payload.get("denied") is True
        assert r.cards == []

    # 2. Persist 12 POs (> 10 limit) so PO-00001 falls outside top-10 if unfiltered in SQL
    first_sku = next(
        sku
        for sku, m in ctx_owner.meta.items()
        if float(m["ref_price"]) > float(m["purchase_unit_cost"]) > 0
    )
    qty = max(int(ctx_owner.meta[first_sku]["minimum_order_qty"]), int(ctx_owner.meta[first_sku]["pack_size"]))
    manual = {s: (qty if s == first_sku else 0) for s in ctx_owner.meta}

    created_ids: list[int] = []
    for _ in range(12):
        po = persist_confirmed_order(
            db_session,
            ctx_owner.store,
            OrderCreateRequest(
                horizon_days=7,
                preset_mode="custom",
                budget_vnd=5_000_000,
                manual_overrides=manual,
            ),
        )
        created_ids.append(po.id)

    oldest_code = f"PO-{created_ids[0]:05d}"

    # Querying oldest PO (beyond top 10 newest) succeeds in BOTH llm_payload and purchase_order card
    r_oldest = execute_copilot_tool_v3("get_purchase_orders", {"order_code": oldest_code}, ctx_owner)
    assert r_oldest.allowed is True
    assert r_oldest.llm_payload["order_count"] == 1
    assert r_oldest.llm_payload["orders"][0]["order_code"] == oldest_code
    po_cards = [c for c in r_oldest.cards if c["card_type"] == "purchase_order"]
    assert len(po_cards) == 1
    assert len(po_cards[0]["data"]["orders"]) == 1
    assert po_cards[0]["data"]["orders"][0]["order_code"] == oldest_code

    # Querying non-empty invalid order_code without digits ("PO-INVALID") returns 0 matches
    r_invalid = execute_copilot_tool_v3("get_purchase_orders", {"order_code": "PO-INVALID"}, ctx_owner)
    assert r_invalid.allowed is True
    assert r_invalid.llm_payload["order_count"] == 0
    assert r_invalid.llm_payload["orders"] == []
    assert r_invalid.cards == []

    po_data_invalid, _, _ = build_purchase_order_cards(
        db_session, ctx_owner.store.id, "PO-INVALID", can_view_financials=True
    )
    assert po_data_invalid["orders"] == []


def test_review_f4_resolve_horizon_context_fallback_returns_ctx_horizon(
    client, db_session, uploaded_store_headers_factory
):
    headers = uploaded_store_headers_factory("t3_rev_f4@example.com", "Tiệm Fallback Horizon")
    ctx_owner = _build_ctx(client, db_session, headers, role="owner", horizon_days=7)
    # Remove snapshot_dict so rescaling to 14/30 days cannot run and must fall back cleanly
    ctx_no_snap = CopilotToolContext(
        db=ctx_owner.db,
        store=ctx_owner.store,
        user_role="owner",
        items=ctx_owner.items,
        meta=ctx_owner.meta,
        snapshot_dict={},
        horizon_days=7,
        mask_cost_for_llm=False,
        user=ctx_owner.user,
    )
    skus = list(ctx_no_snap.meta.keys())[:2]
    res_cmp = execute_copilot_tool_v3("compare_skus", {"queries": skus, "horizon_days": 14}, ctx_no_snap)
    assert res_cmp.allowed is True
    assert res_cmp.llm_payload["horizon_days"] == 7
    assert res_cmp.cards[0]["data"]["horizon_days"] == 7

    res_sim = execute_copilot_tool_v3(
        "simulate_scenario", {"budget_vnd": 4_000_000, "horizon_days": 30}, ctx_no_snap
    )
    assert res_sim.allowed is True
    assert res_sim.llm_payload["horizon_days"] == 7
    assert res_sim.cards[0]["data"]["horizon_days"] == 7


