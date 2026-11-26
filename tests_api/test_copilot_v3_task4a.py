"""TDD tests for Agentic Copilot v3 — Task 4A: HITL Action Proposals Service & Order Persistence Helper."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi import HTTPException
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.auth import hash_password
from api.models import (
    CopilotActionProposal,
    PosConnection,
    PurchaseOrder,
    Store,
    StoreMemory,
    StoreSkuOverride,
    User,
    utcnow,
)
from api.routers.dashboard import _build_snapshot_dict, _load_active_snapshot_context
from api.routers.orders import persist_confirmed_order
from api.schemas import OrderCreateRequest, PosSyncRunResponse
from api.services.copilot_actions import (
    CONFIRM_PO_SAFETY_NOTE,
    cancel_action_proposal,
    confirm_action_proposal,
    create_confirm_po_proposal,
    create_order_draft_proposal,
    create_pos_sync_proposal,
    create_sku_override_proposal,
    create_store_memory_proposal,
    hydrate_action_proposal_cards,
    serialize_action_proposal,
)
from api.services.engine_adapter import scale_horizon_items


def _load_owner_and_context(
    client,
    db_session: Session,
    headers: dict[str, str],
    horizon_days: int = 7,
) -> tuple[User, Store, list[Any], dict[str, dict[str, Any]]]:
    me = client.get("/api/v1/auth/me", headers=headers).json()
    user = db_session.scalar(select(User).where(User.id == me["user"]["id"]))
    store = db_session.scalar(select(Store).where(Store.id == me["store"]["id"]))
    assert user is not None and store is not None
    snap, upload, sku_overrides = _load_active_snapshot_context(db_session, store)
    snapshot_dict = _build_snapshot_dict(snap, upload)
    items, meta = scale_horizon_items(
        snapshot_dict,
        horizon_days=horizon_days,
        risk_level="expected",
        sku_overrides=sku_overrides,
    )
    return user, store, items, meta


def _create_same_store_user(
    db_session: Session,
    store_id: int,
    identifier: str,
    role: str = "staff",
) -> User:
    u = User(
        identifier=identifier,
        password_hash=hash_password("Password123!"),
        full_name="Nhân viên Kho" if role == "staff" else "Đồng sở hữu",
        role=role,
        store_id=store_id,
        is_active=True,
        created_at=utcnow(),
    )
    db_session.add(u)
    db_session.commit()
    db_session.refresh(u)
    return u


def test_persist_confirmed_order_helper_and_post_orders_backward_compat(
    client, db_session, uploaded_store_headers_factory
):
    headers = uploaded_store_headers_factory("t4a_orders@example.com", "Tiệm Chốt Đơn 4A")
    _user, store, _items, meta = _load_owner_and_context(client, db_session, headers, horizon_days=7)

    # Direct helper call creates confirmed PO with identical schema/stamp/audit
    first_sku = next(iter(meta.keys()))
    m = meta[first_sku]
    qty = max(int(m["minimum_order_qty"]), int(m["pack_size"]))
    manual = {sku: (qty if sku == first_sku else 0) for sku in meta}
    po = persist_confirmed_order(
        db_session,
        store,
        OrderCreateRequest(
            horizon_days=7,
            preset_mode="custom",
            budget_vnd=5_000_000,
            manual_overrides=manual,
        ),
    )
    assert po.id > 0
    assert po.status == "confirmed"
    assert po.item_count == 1
    assert po.approval_stamp
    assert po.kiotviet_po_sync_json == {}

    # Existing POST /api/v1/orders endpoint remains 100% identical
    resp = client.post(
        "/api/v1/orders",
        headers=headers,
        json={"horizon_days": 7, "preset_mode": "balanced"},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] == "confirmed"
    assert body["item_count"] >= 1
    assert body["approval_stamp"]


def test_confirm_po_proposal_blocks_negative_margin_and_unknown_sku(
    client, db_session, uploaded_store_headers_factory
):
    headers = uploaded_store_headers_factory("t4a_neg@example.com", "Tiệm Chặn Lỗ")
    owner, store, _items, meta = _load_owner_and_context(client, db_session, headers, horizon_days=7)

    # Unknown SKU rejected without persisting any proposal
    ok_u, payload_u, card_u = create_confirm_po_proposal(
        db_session,
        store,
        owner,
        None,
        meta=meta,
        horizon_days=7,
        budget_vnd=5_000_000,
        items_input=[{"sku": "SKU-KHONG-TON-TAI", "qty": 5}],
    )
    assert ok_u is False
    assert card_u is None
    assert "SKU-KHONG-TON-TAI" in (payload_u.get("unknown_skus") or [])

    # Force one SKU into negative margin (purchase_unit_cost >= ref_price) via override
    neg_sku = next(iter(meta.keys()))
    ref_price = float(meta[neg_sku]["ref_price"])
    assert ref_price > 0
    bad_meta = {k: dict(v) for k, v in meta.items()}
    bad_meta[neg_sku]["purchase_unit_cost"] = ref_price + 5_000.0

    ok_neg, payload_neg, card_neg = create_confirm_po_proposal(
        db_session,
        store,
        owner,
        None,
        meta=bad_meta,
        horizon_days=7,
        budget_vnd=5_000_000,
        items_input=[{"sku": neg_sku, "qty": 4}],
    )
    assert ok_neg is False
    assert card_neg is None
    assert "giá nhập" in payload_neg["error"].lower()
    blocked = payload_neg.get("blocked_skus") or []
    assert any(b["sku"] == neg_sku for b in blocked)

    # Zero proposals persisted in DB
    count = db_session.scalars(
        select(CopilotActionProposal).where(CopilotActionProposal.store_id == store.id)
    ).all()
    assert len(count) == 0


def test_confirm_po_snaps_pack_moq_warns_over_budget_recomputes_cost_and_is_idempotent(
    client, db_session, uploaded_store_headers_factory
):
    headers = uploaded_store_headers_factory("t4a_snap@example.com", "Tiệm Làm Tròn MOQ")
    owner, store, _items, meta = _load_owner_and_context(client, db_session, headers, horizon_days=7)

    # Pick a positive-margin SKU and configure pack_size=6, minimum_order_qty=12 via StoreSkuOverride
    target_sku = next(
        sku
        for sku, m in meta.items()
        if float(m["ref_price"]) > float(m["purchase_unit_cost"]) > 0
    )
    patch_resp = client.patch(
        "/api/v1/store/sku-overrides",
        headers=headers,
        json={
            "overrides": [
                {
                    "sku": target_sku,
                    "pack_size": 6,
                    "minimum_order_qty": 12,
                }
            ]
        },
    )
    assert patch_resp.status_code == 200, patch_resp.text

    # Reload live meta with pack_size=6, moq=12
    owner, store, _items, meta = _load_owner_and_context(client, db_session, headers, horizon_days=7)
    unit_cost = float(meta[target_sku]["purchase_unit_cost"])
    assert meta[target_sku]["pack_size"] == 6
    assert meta[target_sku]["minimum_order_qty"] == 12

    # Request qty=7 (should snap to 12) + fake LLM unit_cost=1 (must be ignored!) + tight budget (triggers amber warning)
    tight_budget = max(1_000, int(round(unit_cost * 6)))  # 6 units worth < 12 units actual cost
    ok, llm_payload, card = create_confirm_po_proposal(
        db_session,
        store,
        owner,
        None,
        meta=meta,
        horizon_days=7,
        budget_vnd=tight_budget,
        items_input=[{"sku": target_sku, "qty": 7, "unit_cost": 1, "subtotal_vnd": 7}],
        note="Chốt nhanh đầu tuần",
    )
    assert ok is True, llm_payload
    assert card is not None and card["card_type"] == "action_proposal"
    data = card["data"]
    assert data["action_type"] == "confirm_purchase_order"
    assert data["status"] == "pending"
    assert data["safety_note"] == CONFIRM_PO_SAFETY_NOTE

    preview = data["preview"]
    expected_total = int(round(unit_cost * 12))
    assert preview["total_cost_vnd"] == expected_total
    assert preview["item_count"] == 1
    assert preview["items"][0]["sku"] == target_sku
    assert preview["items"][0]["qty"] == 12
    assert len(preview["snapped_notes"]) == 1
    assert "7" in preview["snapped_notes"][0] and "12" in preview["snapped_notes"][0]
    assert preview["over_budget"] is True
    assert len(preview["warnings"]) >= 1
    assert any("vượt" in w.lower() for w in preview["warnings"])

    uid = data["proposal_uid"]
    row = db_session.scalar(
        select(CopilotActionProposal).where(CopilotActionProposal.proposal_uid == uid)
    )
    assert row is not None
    fp = row.payload_json["fingerprint"]
    assert fp["active_upload_id"] == store.active_upload_id
    assert fp["sku_pricing"][target_sku]["cost"] == pytest.approx(round(unit_cost, 4))
    assert fp["sku_pricing"][target_sku]["supplier"] == str(meta[target_sku]["supplier"])
    # TTL ~ 30 minutes
    ttl_seconds = (row.expires_at - row.created_at).total_seconds()
    assert 1700 <= ttl_seconds <= 1900

    # First confirm succeeds -> creates exactly 1 PO, zero KiotViet push
    res = confirm_action_proposal(db_session, store, owner, uid)
    assert res.ok is True
    assert res.proposal.status == "confirmed"
    assert res.result["order_code"] == f"PO-{res.result['order_id']:05d}"
    assert res.result["item_count"] == 1
    assert res.result["total_cost_vnd"] == expected_total

    pos = db_session.scalars(
        select(PurchaseOrder).where(PurchaseOrder.store_id == store.id)
    ).all()
    assert len(pos) == 1
    po = pos[0]
    assert po.status == "confirmed"
    assert po.kiotviet_po_sync_json == {}
    ordered_lines = [it for it in po.items_json if int(it.get("order_qty") or 0) > 0]
    assert len(ordered_lines) == 1
    assert ordered_lines[0]["sku"] == target_sku
    assert ordered_lines[0]["order_qty"] == 12

    # Second confirm MUST raise 409 Conflict and NOT create a second PO
    with pytest.raises(HTTPException) as exc_info:
        confirm_action_proposal(db_session, store, owner, uid)
    assert exc_info.value.status_code == 409

    pos_after = db_session.scalars(
        select(PurchaseOrder).where(PurchaseOrder.store_id == store.id)
    ).all()
    assert len(pos_after) == 1


def test_confirm_po_rejects_409_and_expires_on_price_drift_and_upload_drift(
    client, db_session, uploaded_store_headers_factory
):
    headers = uploaded_store_headers_factory("t4a_drift@example.com", "Tiệm Sai Lệch Giá")
    owner, store, _items, meta = _load_owner_and_context(client, db_session, headers, horizon_days=7)

    target_sku = next(
        sku
        for sku, m in meta.items()
        if float(m["ref_price"]) > float(m["purchase_unit_cost"]) > 0
    )
    orig_cost = float(meta[target_sku]["purchase_unit_cost"])
    qty = max(int(meta[target_sku]["minimum_order_qty"]), int(meta[target_sku]["pack_size"]))

    # Scenario A: Price drift via StoreSkuOverride
    ok1, _p1, card1 = create_confirm_po_proposal(
        db_session,
        store,
        owner,
        None,
        meta=meta,
        horizon_days=7,
        budget_vnd=10_000_000,
        items_input=[{"sku": target_sku, "qty": qty}],
    )
    assert ok1 is True and card1 is not None
    uid_price = card1["data"]["proposal_uid"]

    # Mutate unit cost via StoreSkuOverride
    upd = client.patch(
        "/api/v1/store/sku-overrides",
        headers=headers,
        json={"overrides": [{"sku": target_sku, "purchase_unit_cost": orig_cost + 2_000.0}]},
    )
    assert upd.status_code == 200, upd.text

    with pytest.raises(HTTPException) as exc_price:
        confirm_action_proposal(db_session, store, owner, uid_price)
    assert exc_price.value.status_code == 409
    assert "thay đổi" in str(exc_price.value.detail).lower()

    row_price = db_session.scalar(
        select(CopilotActionProposal).where(CopilotActionProposal.proposal_uid == uid_price)
    )
    assert row_price is not None and row_price.status == "expired"

    # Scenario B: Supplier drift via StoreSkuOverride
    owner, store, _items, meta_sup = _load_owner_and_context(client, db_session, headers, horizon_days=7)
    ok_sup, _p_sup, card_sup = create_confirm_po_proposal(
        db_session,
        store,
        owner,
        None,
        meta=meta_sup,
        horizon_days=7,
        budget_vnd=10_000_000,
        items_input=[{"sku": target_sku, "qty": qty}],
    )
    assert ok_sup is True and card_sup is not None
    uid_sup = card_sup["data"]["proposal_uid"]

    upd_sup = client.patch(
        "/api/v1/store/sku-overrides",
        headers=headers,
        json={"overrides": [{"sku": target_sku, "supplier_name": "NPP Đã Đổi Mới"}]},
    )
    assert upd_sup.status_code == 200, upd_sup.text

    with pytest.raises(HTTPException) as exc_sup:
        confirm_action_proposal(db_session, store, owner, uid_sup)
    assert exc_sup.value.status_code == 409
    row_sup = db_session.scalar(
        select(CopilotActionProposal).where(CopilotActionProposal.proposal_uid == uid_sup)
    )
    assert row_sup is not None and row_sup.status == "expired"

    # Scenario C: active_upload_id drift
    owner, store, _items, meta2 = _load_owner_and_context(client, db_session, headers, horizon_days=7)
    ok2, _p2, card2 = create_confirm_po_proposal(
        db_session,
        store,
        owner,
        None,
        meta=meta2,
        horizon_days=7,
        budget_vnd=10_000_000,
        items_input=[{"sku": target_sku, "qty": qty}],
    )
    assert ok2 is True and card2 is not None
    uid_upload = card2["data"]["proposal_uid"]

    # Simulate a new sync bumping store.active_upload_id
    store.active_upload_id = (store.active_upload_id or 0) + 999
    db_session.add(store)
    db_session.commit()

    with pytest.raises(HTTPException) as exc_upload:
        confirm_action_proposal(db_session, store, owner, uid_upload)
    assert exc_upload.value.status_code == 409

    row_upload = db_session.scalar(
        select(CopilotActionProposal).where(CopilotActionProposal.proposal_uid == uid_upload)
    )
    assert row_upload is not None and row_upload.status == "expired"

    # Neither drifted proposal created any PurchaseOrder
    assert db_session.scalars(select(PurchaseOrder).where(PurchaseOrder.store_id == store.id)).all() == []


def test_expired_ttl_and_hydrate_action_proposal_cards(
    client, db_session, uploaded_store_headers_factory
):
    headers = uploaded_store_headers_factory("t4a_ttl@example.com", "Tiệm Hết Hạn")
    owner, store, _items, meta = _load_owner_and_context(client, db_session, headers, horizon_days=7)

    # Create 3 proposals: one expired, one confirmed, one cancelled
    ok_e, _, card_e = create_store_memory_proposal(
        db_session,
        store,
        owner,
        None,
        operation="save",
        category="purchasing_rule",
        content="Quy tắc hết hạn",
    )
    ok_c, _, card_c = create_store_memory_proposal(
        db_session,
        store,
        owner,
        None,
        operation="save",
        category="supplier_pref",
        content="Quy tắc xác nhận",
    )
    ok_x, _, card_x = create_store_memory_proposal(
        db_session,
        store,
        owner,
        None,
        operation="save",
        category="store_note",
        content="Quy tắc hủy",
    )
    assert ok_e and ok_c and ok_x
    assert card_e and card_c and card_x

    uid_e = card_e["data"]["proposal_uid"]
    uid_c = card_c["data"]["proposal_uid"]
    uid_x = card_x["data"]["proposal_uid"]

    # Backdate uid_e's expires_at into the past
    row_e = db_session.scalar(
        select(CopilotActionProposal).where(CopilotActionProposal.proposal_uid == uid_e)
    )
    assert row_e is not None
    row_e.expires_at = utcnow() - timedelta(minutes=5)
    db_session.add(row_e)
    db_session.commit()

    # serialize_action_proposal reflects effective status="expired" even before confirm is attempted
    ser_e = serialize_action_proposal(row_e)
    assert ser_e["status"] == "expired"

    # Confirming expired proposal returns 409 and persists status="expired"
    with pytest.raises(HTTPException) as exc_ttl:
        confirm_action_proposal(db_session, store, owner, uid_e)
    assert exc_ttl.value.status_code == 409
    db_session.refresh(row_e)
    assert row_e.status == "expired"

    # Confirm uid_c, cancel uid_x
    confirm_action_proposal(db_session, store, owner, uid_c)
    cancel_action_proposal(db_session, store, owner, uid_x)

    # Simulate stale cards stored in ChatMessage.cards_json (all still showing status="pending")
    stale_cards = [
        {"card_type": "comparison_table", "data": {"rows": [{"sku": "A"}]}},
        card_e,
        card_c,
        card_x,
    ]
    hydrated = hydrate_action_proposal_cards(db_session, store.id, stale_cards)
    assert hydrated[0]["card_type"] == "comparison_table"
    assert hydrated[1]["data"]["status"] == "expired"
    assert hydrated[2]["data"]["status"] == "confirmed"
    assert hydrated[2]["data"]["result"]["memory_id"] > 0
    assert hydrated[3]["data"]["status"] == "cancelled"
    # Input cards were NOT mutated in place
    assert card_c["data"]["status"] == "pending"


def test_order_draft_sku_override_memory_and_pos_sync_proposals(
    client, db_session, uploaded_store_headers_factory, monkeypatch
):
    headers = uploaded_store_headers_factory("t4a_all@example.com", "Tiệm Đủ 5 Hành Động")
    owner, store, items, meta = _load_owner_and_context(client, db_session, headers, horizon_days=7)

    # 1. apply_order_draft with supplier_filter + merge override
    all_skus = list(meta.keys())
    first_sku = all_skus[0]
    chosen_supplier = str(meta[first_sku]["supplier"])
    same_sup_skus = {s for s, m in meta.items() if str(m["supplier"]) == chosen_supplier}
    other_sup_skus = set(meta.keys()) - same_sup_skus

    ok_d1, _p_d1, card_d1 = create_order_draft_proposal(
        db_session,
        store,
        owner,
        None,
        items=items,
        meta=meta,
        horizon_days=7,
        budget_vnd=5_000_000,
        supplier_filter=chosen_supplier,
        item_overrides=[{"sku": first_sku, "qty": 9}],
        override_mode="merge",
    )
    assert ok_d1 is True and card_d1 is not None
    conf_d1 = confirm_action_proposal(db_session, store, owner, card_d1["data"]["proposal_uid"])
    assert conf_d1.ok is True
    assert conf_d1.draft_plan_handoff is not None
    assert conf_d1.draft_plan_handoff["budget_vnd"] == 5_000_000
    assert conf_d1.draft_plan_handoff["horizon_days"] == 7
    assert conf_d1.draft_plan_handoff["item_overrides"][first_sku] == 9
    for other_sku in other_sup_skus:
        assert conf_d1.draft_plan_handoff["item_overrides"][other_sku] == 0

    # 1b. apply_order_draft with override_mode="only_listed"
    ok_d2, _p_d2, card_d2 = create_order_draft_proposal(
        db_session,
        store,
        owner,
        None,
        items=items,
        meta=meta,
        horizon_days=14,
        budget_vnd=4_000_000,
        item_overrides=[{"sku": first_sku, "qty": 4}],
        override_mode="only_listed",
    )
    assert ok_d2 is True and card_d2 is not None
    conf_d2 = confirm_action_proposal(db_session, store, owner, card_d2["data"]["proposal_uid"])
    assert conf_d2.draft_plan_handoff is not None
    assert conf_d2.draft_plan_handoff["item_overrides"][first_sku] == 4
    assert all(
        qty == 0
        for sku, qty in conf_d2.draft_plan_handoff["item_overrides"].items()
        if sku != first_sku
    )

    # 2. update_sku_overrides
    ok_ov, _p_ov, card_ov = create_sku_override_proposal(
        db_session,
        store,
        owner,
        None,
        meta=meta,
        changes=[
            {
                "sku": first_sku,
                "supplier_name": "NPP Mới 4A",
                "purchase_unit_cost": 123_000,
                "pack_size": 4,
                "minimum_order_qty": 8,
            }
        ],
    )
    assert ok_ov is True and card_ov is not None
    diff_rows = card_ov["data"]["preview"]["changes"]
    assert len(diff_rows) == 1
    assert diff_rows[0]["after"]["supplier_name"] == "NPP Mới 4A"
    assert diff_rows[0]["after"]["purchase_unit_cost"] == 123_000

    conf_ov = confirm_action_proposal(db_session, store, owner, card_ov["data"]["proposal_uid"])
    assert conf_ov.ok is True
    assert conf_ov.result["updated_count"] == 1
    ov_row = db_session.scalar(
        select(StoreSkuOverride).where(
            StoreSkuOverride.store_id == store.id,
            StoreSkuOverride.sku == first_sku,
        )
    )
    assert ov_row is not None
    assert ov_row.supplier_name == "NPP Mới 4A"
    assert ov_row.purchase_unit_cost == pytest.approx(123_000.0)
    assert ov_row.pack_size == 4
    assert ov_row.minimum_order_qty == 8

    # 3. save_store_memory & delete_store_memory
    ok_too_long, err_long, card_long = create_store_memory_proposal(
        db_session,
        store,
        owner,
        None,
        operation="save",
        content="x" * 501,
    )
    assert ok_too_long is False and card_long is None and "500" in err_long["error"]

    ok_ms, _p_ms, card_ms = create_store_memory_proposal(
        db_session,
        store,
        owner,
        None,
        operation="save",
        category="purchasing_rule",
        content="Không nhập quá 3 thùng mì mỗi tuần",
    )
    assert ok_ms is True and card_ms is not None
    conf_ms = confirm_action_proposal(db_session, store, owner, card_ms["data"]["proposal_uid"])
    mem_id = conf_ms.result["memory_id"]
    mem_row = db_session.scalar(select(StoreMemory).where(StoreMemory.id == mem_id))
    assert mem_row is not None and mem_row.source == "copilot"

    ok_md, _p_md, card_md = create_store_memory_proposal(
        db_session,
        store,
        owner,
        None,
        operation="delete",
        memory_id=mem_id,
    )
    assert ok_md is True and card_md is not None
    conf_md = confirm_action_proposal(db_session, store, owner, card_md["data"]["proposal_uid"])
    assert conf_md.result["deleted_memory_id"] == mem_id
    assert db_session.scalar(select(StoreMemory).where(StoreMemory.id == mem_id)) is None

    # 4. trigger_pos_sync — first fails cleanly when store has no PosConnection
    ok_no_pos, err_no_pos, card_no_pos = create_pos_sync_proposal(
        db_session, store, owner, None, full_resync=False
    )
    assert ok_no_pos is False and card_no_pos is None and err_no_pos["error"]

    # Add a live PosConnection with encrypted credentials
    from api.services.pos_sync_service import encrypt_credentials

    conn = PosConnection(
        store_id=store.id,
        provider="kiotviet",
        retailer_name="taphoa4a",
        use_test_mode=False,
        encrypted_credentials=encrypt_credentials(
            {"client_id": "kv-cid-4a", "client_secret": "kv-csec-4a"}, client.app.state.settings
        ),
        auto_sync_enabled=False,
        sync_hour_vn=22,
        updated_at=utcnow(),
    )
    db_session.add(conn)
    db_session.commit()

    captured_sync_calls: list[dict[str, Any]] = []

    def _fake_pos_sync(*, db, settings, store, conn, now_utc=None, force_full_backfill=False, trigger_source="manual"):
        captured_sync_calls.append(
            {
                "store_id": store.id,
                "force_full_backfill": force_full_backfill,
                "trigger_source": trigger_source,
            }
        )
        return PosSyncRunResponse(
            ok=True,
            provider=conn.provider,
            mode="test",
            upload_id=store.active_upload_id or 1,
            ready_skus_count=12,
            synced_at=utcnow(),
            message="Đã đồng bộ 12 mặt hàng từ KIOTVIET.",
        )

    monkeypatch.setattr("api.services.copilot_actions.execute_store_pos_sync", _fake_pos_sync)

    ok_ps, _p_ps, card_ps = create_pos_sync_proposal(
        db_session, store, owner, None, full_resync=True
    )
    assert ok_ps is True and card_ps is not None
    conf_ps = confirm_action_proposal(db_session, store, owner, card_ps["data"]["proposal_uid"])
    assert conf_ps.ok is True
    assert conf_ps.result["ready_skus_count"] == 12
    assert len(captured_sync_calls) == 1
    assert captured_sync_calls[0]["force_full_backfill"] is True

    # 5. Cancel then confirm -> 409; second cancel -> 409
    ok_cancel, _, card_cancel = create_store_memory_proposal(
        db_session,
        store,
        owner,
        None,
        operation="save",
        content="Sẽ hủy",
    )
    assert ok_cancel and card_cancel
    cancel_uid = card_cancel["data"]["proposal_uid"]
    cancelled_out = cancel_action_proposal(db_session, store, owner, cancel_uid)
    assert cancelled_out.status == "cancelled"

    with pytest.raises(HTTPException) as exc_cc:
        cancel_action_proposal(db_session, store, owner, cancel_uid)
    assert exc_cc.value.status_code == 409

    with pytest.raises(HTTPException) as exc_conf_c:
        confirm_action_proposal(db_session, store, owner, cancel_uid)
    assert exc_conf_c.value.status_code == 409


def test_unexpected_execution_failure_marks_proposal_failed_and_raises_clean_http(
    client, db_session, uploaded_store_headers_factory, monkeypatch
):
    headers = uploaded_store_headers_factory("t4a_fail@example.com", "Tiệm Lỗi Thực Thi")
    owner, store, _items, _meta = _load_owner_and_context(client, db_session, headers, horizon_days=7)

    from api.services.pos_sync_service import encrypt_credentials

    conn = PosConnection(
        store_id=store.id,
        provider="kiotviet",
        retailer_name="taphoafail",
        use_test_mode=False,
        encrypted_credentials=encrypt_credentials(
            {"client_id": "kv-cid-fail", "client_secret": "kv-csec-fail"}, client.app.state.settings
        ),
        updated_at=utcnow(),
    )
    db_session.add(conn)
    db_session.commit()

    def _boom_sync(**kwargs):
        raise RuntimeError("KiotViet gateway timeout")

    monkeypatch.setattr("api.services.copilot_actions.execute_store_pos_sync", _boom_sync)

    ok_ps, _, card_ps = create_pos_sync_proposal(db_session, store, owner, None)
    assert ok_ps and card_ps
    uid = card_ps["data"]["proposal_uid"]

    with pytest.raises(HTTPException) as exc_boom:
        confirm_action_proposal(db_session, store, owner, uid)
    assert exc_boom.value.status_code in {422, 500}

    row = db_session.scalar(
        select(CopilotActionProposal).where(CopilotActionProposal.proposal_uid == uid)
    )
    assert row is not None
    assert row.status == "failed"
    assert "timeout" in str(row.result_json.get("error") or "").lower()


def test_staff_rbac_403_denied_and_cross_store_or_user_404_isolation(
    client, db_session, uploaded_store_headers_factory
):
    headers_a = uploaded_store_headers_factory("t4a_own_a@example.com", "Tiệm A")
    headers_b = uploaded_store_headers_factory("t4a_own_b@example.com", "Tiệm B")
    owner_a, store_a, items_a, meta_a = _load_owner_and_context(client, db_session, headers_a, horizon_days=7)
    owner_b, store_b, _items_b, _meta_b = _load_owner_and_context(client, db_session, headers_b, horizon_days=7)

    staff_a = _create_same_store_user(db_session, store_a.id, "t4a_staff_a@example.com", role="staff")
    co_owner_a = _create_same_store_user(db_session, store_a.id, "t4a_co_owner@example.com", role="owner")

    first_sku = next(iter(meta_a.keys()))

    # Staff is denied on ALL 5 creators with denied=True and card=None
    for ok, payload, card in (
        create_order_draft_proposal(
            db_session, store_a, staff_a, None, items=items_a, meta=meta_a, horizon_days=7, budget_vnd=4_000_000
        ),
        create_confirm_po_proposal(
            db_session, store_a, staff_a, None, meta=meta_a, horizon_days=7, budget_vnd=4_000_000, items_input=[{"sku": first_sku, "qty": 2}]
        ),
        create_sku_override_proposal(
            db_session, store_a, staff_a, None, meta=meta_a, changes=[{"sku": first_sku, "pack_size": 2}]
        ),
        create_pos_sync_proposal(db_session, store_a, staff_a, None),
        create_store_memory_proposal(
            db_session, store_a, staff_a, None, operation="save", content="Không được phép"
        ),
    ):
        assert ok is False
        assert payload.get("denied") is True
        assert card is None

    # Owner A creates a valid proposal
    ok, _, card = create_store_memory_proposal(
        db_session, store_a, owner_a, None, operation="save", content="Quy tắc riêng chủ A"
    )
    assert ok and card
    uid = card["data"]["proposal_uid"]

    # Same-store Staff gets 403 on BOTH confirm and cancel
    with pytest.raises(HTTPException) as exc_s_conf:
        confirm_action_proposal(db_session, store_a, staff_a, uid)
    assert exc_s_conf.value.status_code == 403

    with pytest.raises(HTTPException) as exc_s_canc:
        cancel_action_proposal(db_session, store_a, staff_a, uid)
    assert exc_s_canc.value.status_code == 403

    # Other store's Owner gets 404 on BOTH confirm and cancel
    with pytest.raises(HTTPException) as exc_b_conf:
        confirm_action_proposal(db_session, store_b, owner_b, uid)
    assert exc_b_conf.value.status_code == 404

    with pytest.raises(HTTPException) as exc_b_canc:
        cancel_action_proposal(db_session, store_b, owner_b, uid)
    assert exc_b_canc.value.status_code == 404

    # Different user_id in same store gets 404 on BOTH confirm and cancel
    with pytest.raises(HTTPException) as exc_u_conf:
        confirm_action_proposal(db_session, store_a, co_owner_a, uid)
    assert exc_u_conf.value.status_code == 404

    with pytest.raises(HTTPException) as exc_u_canc:
        cancel_action_proposal(db_session, store_a, co_owner_a, uid)
    assert exc_u_canc.value.status_code == 404

    # Proposal still intact and pending for Owner A
    row = db_session.scalar(
        select(CopilotActionProposal).where(CopilotActionProposal.proposal_uid == uid)
    )
    assert row is not None and row.status == "pending"

    # Cross-store hydration isolation: hydrating Owner A's card under store_b must NOT leak live status
    confirm_action_proposal(db_session, store_a, owner_a, uid)
    cross_hydrated = hydrate_action_proposal_cards(db_session, store_b.id, [card])
    assert cross_hydrated[0]["data"]["status"] == "pending"
    assert cross_hydrated[0]["data"]["result"] == {}


def test_store_memory_cap_cross_store_delete_and_pos_sync_live_creds_guard(
    client, db_session, auth_headers_factory
):
    h1 = auth_headers_factory("t4a_cap1@example.com", "Tiệm Cap 1")
    h2 = auth_headers_factory("t4a_cap2@example.com", "Tiệm Cap 2")
    me1 = client.get("/api/v1/auth/me", headers=h1).json()
    me2 = client.get("/api/v1/auth/me", headers=h2).json()
    owner1 = db_session.scalar(select(User).where(User.id == me1["user"]["id"]))
    store1 = db_session.scalar(select(Store).where(Store.id == me1["store"]["id"]))
    owner2 = db_session.scalar(select(User).where(User.id == me2["user"]["id"]))
    store2 = db_session.scalar(select(Store).where(Store.id == me2["store"]["id"]))
    assert owner1 and store1 and owner2 and store2

    now = utcnow()
    # Fill store1 to 30 active memories
    for idx in range(30):
        db_session.add(
            StoreMemory(
                store_id=store1.id,
                user_id=owner1.id,
                category="purchasing_rule",
                content=f"Quy tắc số {idx + 1}",
                source="user",
                is_active=True,
                created_at=now,
                updated_at=now,
            )
        )
    db_session.commit()

    # 31st memory proposal blocked cleanly
    ok_cap, err_cap, card_cap = create_store_memory_proposal(
        db_session,
        store1,
        owner1,
        None,
        operation="save",
        content="Quy tắc thứ 31 vượt giới hạn",
    )
    assert ok_cap is False and card_cap is None and "30" in err_cap["error"]

    # Cross-store delete memory rejected cleanly
    mem1 = db_session.scalar(select(StoreMemory).where(StoreMemory.store_id == store1.id))
    assert mem1 is not None
    ok_xdel, err_xdel, card_xdel = create_store_memory_proposal(
        db_session,
        store2,
        owner2,
        None,
        operation="delete",
        memory_id=mem1.id,
    )
    assert ok_xdel is False and card_xdel is None and err_xdel["error"]

    # POS sync with live mode (use_test_mode=False) and empty credentials rejected cleanly
    conn_live_empty = PosConnection(
        store_id=store2.id,
        provider="kiotviet",
        retailer_name="taphoa_live_empty",
        encrypted_credentials="",
        use_test_mode=False,
        updated_at=now,
    )
    db_session.add(conn_live_empty)
    db_session.commit()

    ok_live, err_live, card_live = create_pos_sync_proposal(db_session, store2, owner2, None)
    assert ok_live is False and card_live is None and err_live["error"]

    # Live mode with non-empty encrypted credentials allowed
    conn_live_empty.encrypted_credentials = "v1:encrypted_payload_placeholder"
    db_session.add(conn_live_empty)
    db_session.commit()
    ok_live_ok, _p_live, card_live_ok = create_pos_sync_proposal(db_session, store2, owner2, None)
    assert ok_live_ok is True and card_live_ok is not None


def test_negative_margin_blocks_equal_price_and_zero_ref_price_and_confirm_recheck(
    client, db_session, uploaded_store_headers_factory
):
    headers = uploaded_store_headers_factory("t4a_neg_edge@example.com", "Tiệm Chặn Lỗ Biên")
    owner, store, _items, meta = _load_owner_and_context(client, db_session, headers, horizon_days=7)

    target_sku = next(iter(meta.keys()))
    ref_price = float(meta[target_sku]["ref_price"])
    assert ref_price > 0

    # 1. purchase_unit_cost == ref_price (zero margin) MUST be hard-blocked
    eq_meta = {k: dict(v) for k, v in meta.items()}
    eq_meta[target_sku]["purchase_unit_cost"] = ref_price
    ok_eq, payload_eq, card_eq = create_confirm_po_proposal(
        db_session,
        store,
        owner,
        None,
        meta=eq_meta,
        horizon_days=7,
        budget_vnd=5_000_000,
        items_input=[{"sku": target_sku, "qty": 3}],
    )
    assert ok_eq is False and card_eq is None
    assert any(b["sku"] == target_sku for b in (payload_eq.get("blocked_skus") or []))

    # 2. ref_price == 0 MUST ALSO be hard-blocked (no ref_price > 0 bypass!)
    zero_meta = {k: dict(v) for k, v in meta.items()}
    zero_meta[target_sku]["ref_price"] = 0.0
    ok_zero, payload_zero, card_zero = create_confirm_po_proposal(
        db_session,
        store,
        owner,
        None,
        meta=zero_meta,
        horizon_days=7,
        budget_vnd=5_000_000,
        items_input=[{"sku": target_sku, "qty": 3}],
    )
    assert ok_zero is False and card_zero is None
    assert any(b["sku"] == target_sku for b in (payload_zero.get("blocked_skus") or []))

    # 3. Confirm-time recheck blocks when live ref_price drops to 0 (even if cost/supplier unchanged)
    from api.models import AnalysisSnapshot

    ok_ok, _p_ok, card_ok = create_confirm_po_proposal(
        db_session,
        store,
        owner,
        None,
        meta=meta,
        horizon_days=7,
        budget_vnd=5_000_000,
        items_input=[{"sku": target_sku, "qty": max(int(meta[target_sku]["minimum_order_qty"]), int(meta[target_sku]["pack_size"]))}],
    )
    assert ok_ok is True and card_ok is not None
    uid = card_ok["data"]["proposal_uid"]

    snap = db_session.scalar(
        select(AnalysisSnapshot)
        .where(AnalysisSnapshot.store_id == store.id)
        .order_by(AnalysisSnapshot.id.desc())
    )
    assert snap is not None
    new_summary = [
        ({**r, "ref_price": 0.0} if str(r.get("sku")) == target_sku else r)
        for r in (snap.sku_summary_json or [])
    ]
    snap.sku_summary_json = new_summary
    from sqlalchemy.orm.attributes import flag_modified

    flag_modified(snap, "sku_summary_json")
    db_session.add(snap)
    db_session.commit()

    with pytest.raises(HTTPException) as exc_z:
        confirm_action_proposal(db_session, store, owner, uid)
    assert exc_z.value.status_code == 409
    row = db_session.scalar(
        select(CopilotActionProposal).where(CopilotActionProposal.proposal_uid == uid)
    )
    assert row is not None and row.status == "expired"


def test_confirm_po_atomic_transaction_rolls_back_po_if_final_commit_fails(
    client, db_session, uploaded_store_headers_factory, monkeypatch
):
    headers = uploaded_store_headers_factory("t4a_atomic@example.com", "Tiệm Giao Dịch Nguyên Tử")
    owner, store, _items, meta = _load_owner_and_context(client, db_session, headers, horizon_days=7)

    target_sku = next(
        sku
        for sku, m in meta.items()
        if float(m["ref_price"]) > float(m["purchase_unit_cost"]) > 0
    )
    qty = max(int(meta[target_sku]["minimum_order_qty"]), int(meta[target_sku]["pack_size"]))

    # Also verify persist_confirmed_order(commit=False) flushes without committing
    po_flushed = persist_confirmed_order(
        db_session,
        store,
        OrderCreateRequest(
            horizon_days=7,
            preset_mode="custom",
            budget_vnd=5_000_000,
            manual_overrides={sku: (qty if sku == target_sku else 0) for sku in meta},
        ),
        commit=False,
    )
    assert po_flushed.id is not None and po_flushed.id > 0
    db_session.rollback()
    assert db_session.scalars(select(PurchaseOrder).where(PurchaseOrder.store_id == store.id)).all() == []

    # Create confirm PO proposal, then fail the FINAL commit (after atomic claim commit succeeds)
    ok, _p, card = create_confirm_po_proposal(
        db_session,
        store,
        owner,
        None,
        meta=meta,
        horizon_days=7,
        budget_vnd=5_000_000,
        items_input=[{"sku": target_sku, "qty": qty}],
    )
    assert ok and card
    uid = card["data"]["proposal_uid"]

    orig_commit = db_session.commit
    commit_calls = {"n": 0}

    def _flaky_commit():
        commit_calls["n"] += 1
        # Call #1 = atomic claim (pending -> processing); Call #2 = atomic PO + confirmed commit (fail!)
        if commit_calls["n"] == 2:
            raise RuntimeError("Simulated DB commit failure")
        return orig_commit()

    monkeypatch.setattr(db_session, "commit", _flaky_commit)

    with pytest.raises(HTTPException) as exc_fail:
        confirm_action_proposal(db_session, store, owner, uid)
    assert exc_fail.value.status_code == 500

    # Because persist_confirmed_order ran with commit=False inside the same transaction,
    # ZERO orphan PurchaseOrder rows remain and proposal is cleanly marked "failed"!
    assert db_session.scalars(select(PurchaseOrder).where(PurchaseOrder.store_id == store.id)).all() == []
    row = db_session.scalar(
        select(CopilotActionProposal).where(CopilotActionProposal.proposal_uid == uid)
    )
    assert row is not None and row.status == "failed"
    assert "commit failure" in str(row.result_json.get("error") or "").lower()


def test_mask_cost_for_llm_hides_all_vnd_from_llm_payload_while_keeping_full_card(
    client, db_session, uploaded_store_headers_factory
):
    import json
    import re

    headers = uploaded_store_headers_factory("t4a_mask@example.com", "Tiệm Che Giá Vốn")
    owner, store, items, meta = _load_owner_and_context(client, db_session, headers, horizon_days=7)

    target_sku = next(
        sku
        for sku, m in meta.items()
        if float(m["ref_price"]) > float(m["purchase_unit_cost"]) > 0
    )
    unit_cost = float(meta[target_sku]["purchase_unit_cost"])
    qty = max(int(meta[target_sku]["minimum_order_qty"]), int(meta[target_sku]["pack_size"]))

    def _assert_no_vnd_leak(payload: dict[str, Any], forbidden_snippets: list[str]) -> None:
        blob = json.dumps(payload, ensure_ascii=False)
        assert not re.search(
            r"\d[\d.,]*\s*(?:đ(?![a-zA-ZÀ-ỹ])|₫|vnd\b|k\b|tr\b|triệu\b)",
            blob,
            re.IGNORECASE,
        ), blob
        for snippet in forbidden_snippets:
            if snippet:
                assert snippet not in blob, f"Leaked {snippet!r} in {blob}"

    # 1. create_order_draft_proposal with tight budget (triggers over-budget warning)
    tight_budget = max(1_000, int(round(unit_cost * max(1, qty - 1))))
    ok_d, llm_d, card_d = create_order_draft_proposal(
        db_session,
        store,
        owner,
        None,
        items=items,
        meta=meta,
        horizon_days=7,
        budget_vnd=tight_budget,
        item_overrides=[{"sku": target_sku, "qty": qty + 5}],
        override_mode="only_listed",
        mask_cost_for_llm=True,
    )
    assert ok_d and card_d
    assert card_d["data"]["preview"]["total_cost_vnd"] > 0
    assert "đ" in card_d["data"]["summary"]
    _assert_no_vnd_leak(
        llm_d,
        [str(int(round(unit_cost))), str(card_d["data"]["preview"]["total_cost_vnd"]), str(tight_budget)],
    )

    # 2. create_confirm_po_proposal (success + over-budget)
    ok_p, llm_p, card_p = create_confirm_po_proposal(
        db_session,
        store,
        owner,
        None,
        meta=meta,
        horizon_days=7,
        budget_vnd=tight_budget,
        items_input=[{"sku": target_sku, "qty": qty}],
        mask_cost_for_llm=True,
    )
    assert ok_p and card_p
    assert card_p["data"]["preview"]["total_cost_vnd"] == int(round(unit_cost * qty))
    assert "đ" in card_p["data"]["summary"]
    _assert_no_vnd_leak(
        llm_p,
        [str(int(round(unit_cost))), str(card_p["data"]["preview"]["total_cost_vnd"]), str(tight_budget)],
    )

    # 2b. create_confirm_po_proposal (blocked negative margin) must also omit VND fields
    bad_meta = {k: dict(v) for k, v in meta.items()}
    bad_meta[target_sku]["purchase_unit_cost"] = float(meta[target_sku]["ref_price"]) + 7_777.0
    ok_b, llm_b, card_b = create_confirm_po_proposal(
        db_session,
        store,
        owner,
        None,
        meta=bad_meta,
        horizon_days=7,
        budget_vnd=5_000_000,
        items_input=[{"sku": target_sku, "qty": qty}],
        mask_cost_for_llm=True,
    )
    assert ok_b is False and card_b is None
    _assert_no_vnd_leak(
        llm_b,
        [str(int(round(bad_meta[target_sku]["purchase_unit_cost"]))), str(int(round(meta[target_sku]["ref_price"])))],
    )
    assert "purchase_unit_cost_vnd" not in llm_b["blocked_skus"][0]
    assert "ref_price_vnd" not in llm_b["blocked_skus"][0]

    # 3. create_sku_override_proposal
    ok_ov, llm_ov, card_ov = create_sku_override_proposal(
        db_session,
        store,
        owner,
        None,
        meta=meta,
        changes=[{"sku": target_sku, "purchase_unit_cost": 145_678, "pack_size": 4}],
        mask_cost_for_llm=True,
    )
    assert ok_ov and card_ov
    assert card_ov["data"]["preview"]["changes"][0]["after"]["purchase_unit_cost"] == 145_678
    _assert_no_vnd_leak(llm_ov, ["145678", "145.678"])

    # 4. create_store_memory_proposal (memory text contains VND figures)
    ok_m, llm_m, card_m = create_store_memory_proposal(
        db_session,
        store,
        owner,
        None,
        operation="save",
        category="budget_pref",
        content="Ngân sách tuần tối đa 4.500.000đ và không nhập mã trên 120k",
        mask_cost_for_llm=True,
    )
    assert ok_m and card_m
    assert "4.500.000đ" in card_m["data"]["preview"]["content"]
    _assert_no_vnd_leak(llm_m, ["4.500.000", "4500000", "120k"])


def test_cancel_expired_proposal_marks_expired_409_and_hydrate_direct_pending_expired(
    client, db_session, auth_headers_factory
):
    headers = auth_headers_factory("t4a_exp_canc@example.com", "Tiệm Hủy Hết Hạn")
    me = client.get("/api/v1/auth/me", headers=headers).json()
    owner = db_session.scalar(select(User).where(User.id == me["user"]["id"]))
    store = db_session.scalar(select(Store).where(Store.id == me["store"]["id"]))
    assert owner and store

    # Proposal 1: test hydrate_action_proposal_cards DIRECTLY on DB status == "pending" with expires_at < now
    ok1, _, card1 = create_store_memory_proposal(
        db_session, store, owner, None, operation="save", content="Chưa xác nhận nhưng đã quá hạn"
    )
    assert ok1 and card1
    uid1 = card1["data"]["proposal_uid"]
    row1 = db_session.scalar(
        select(CopilotActionProposal).where(CopilotActionProposal.proposal_uid == uid1)
    )
    assert row1 is not None
    row1.expires_at = utcnow() - timedelta(minutes=10)
    db_session.add(row1)
    db_session.commit()
    assert row1.status == "pending"  # Still pending in DB!

    hydrated = hydrate_action_proposal_cards(db_session, store.id, [card1])
    assert hydrated[0]["data"]["status"] == "expired"
    db_session.refresh(row1)
    assert row1.status == "pending"  # Hydration is read-only

    # Calling cancel_action_proposal on that expired pending proposal MUST mark "expired" & raise 409!
    with pytest.raises(HTTPException) as exc_exp_cancel:
        cancel_action_proposal(db_session, store, owner, uid1)
    assert exc_exp_cancel.value.status_code == 409
    db_session.refresh(row1)
    assert row1.status == "expired"
    assert row1.result_json.get("reason") == "ttl_expired"


def test_minor_fixes_horizon_parsing_supplier_normalization_and_only_listed_supplier_filter(
    client, db_session, uploaded_store_headers_factory
):
    headers = uploaded_store_headers_factory("t4a_minor@example.com", "Tiệm Minor Fixes")
    owner, store, items, meta = _load_owner_and_context(client, db_session, headers, horizon_days=7)

    first_sku = next(iter(meta.keys()))

    # 1. _parse_horizon rejects floats like 7.5 and inf cleanly (no silent truncation / OverflowError)
    for bad_h in (7.5, float("inf"), float("nan"), True, 10):
        ok_h, err_h, card_h = create_order_draft_proposal(
            db_session,
            store,
            owner,
            None,
            items=items,
            meta=meta,
            horizon_days=bad_h,  # type: ignore[arg-type]
            budget_vnd=5_000_000,
        )
        assert ok_h is False and card_h is None and err_h["error"]

    # 2. supplier_filter + override_mode="only_listed" rejects SKUs outside matched supplier cleanly
    chosen_supplier = str(meta[first_sku]["supplier"])
    other_sku = next((s for s, m in meta.items() if str(m["supplier"]) != chosen_supplier), None)
    assert other_sku is not None
    ok_mis, err_mis, card_mis = create_order_draft_proposal(
        db_session,
        store,
        owner,
        None,
        items=items,
        meta=meta,
        horizon_days=7,
        budget_vnd=5_000_000,
        supplier_filter=chosen_supplier,
        item_overrides=[{"sku": other_sku, "qty": 3}],
        override_mode="only_listed",
    )
    assert ok_mis is False and card_mis is None
    assert other_sku in (err_mis.get("mismatched_skus") or [])

    # Matching SKU in only_listed + supplier_filter succeeds cleanly
    ok_match, _p_match, card_match = create_order_draft_proposal(
        db_session,
        store,
        owner,
        None,
        items=items,
        meta=meta,
        horizon_days=7,
        budget_vnd=5_000_000,
        supplier_filter=chosen_supplier,
        item_overrides=[{"sku": first_sku, "qty": 3}],
        override_mode="only_listed",
    )
    assert ok_match is True and card_match is not None

    # 3. Fingerprint supplier normalization handles empty / whitespace supplier identically to DEFAULT_SUPPLIER_LABEL
    from api.services.engine_adapter import DEFAULT_SUPPLIER_LABEL

    blank_sup_meta = {k: dict(v) for k, v in meta.items()}
    blank_sup_meta[first_sku]["supplier"] = "   "
    ok_fp, _p_fp, card_fp = create_confirm_po_proposal(
        db_session,
        store,
        owner,
        None,
        meta=blank_sup_meta,
        horizon_days=7,
        budget_vnd=5_000_000,
        items_input=[{"sku": first_sku, "qty": 2}],
    )
    assert ok_fp is True and card_fp is not None
    row_fp = db_session.scalar(
        select(CopilotActionProposal).where(
            CopilotActionProposal.proposal_uid == card_fp["data"]["proposal_uid"]
        )
    )
    assert row_fp is not None
    assert row_fp.payload_json["fingerprint"]["sku_pricing"][first_sku]["supplier"] == DEFAULT_SUPPLIER_LABEL


