"""TDD tests for Agentic Copilot v3 — Task 1: Schema, Store Defaults, Per-User Isolation, Memories, Feedback & Mentions."""
from __future__ import annotations

from datetime import timedelta
import json
import uuid

import pytest
from sqlalchemy import create_engine, inspect, text

from api.auth import hash_password
from api.models import Store, User, utcnow


def _create_same_store_staff_headers(
    client,
    db_session,
    store_id: int,
    identifier: str,
    password: str = "Password123!",
) -> dict[str, str]:
    staff = User(
        identifier=identifier,
        password_hash=hash_password(password),
        full_name="Nhân viên Kho",
        role="staff",
        store_id=store_id,
        is_active=True,
        created_at=utcnow(),
    )
    db_session.add(staff)
    db_session.commit()
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"identifier": identifier, "password": password},
    )
    assert login_resp.status_code == 200, login_resp.text
    return {"Authorization": f"Bearer {login_resp.json()['access_token']}"}


def test_new_store_defaults_and_orm_models_and_additive_migration(
    client, db_session, tmp_path, auth_headers_factory
):
    from api.db import init_db
    from api.models import ChatMessage, ChatSession, CopilotActionProposal, StoreMemory
    from api.schemas import CopilotActionConfirmResponse, CopilotActionProposalOut

    # 1. Newly registered store defaults to full Cloud AI enabled & unmasked cost
    headers = auth_headers_factory("v3defaults@example.com", "Tiệm V3 Mặc Định")
    me = client.get("/api/v1/auth/me", headers=headers).json()
    assert me["store"]["ai_cloud_enabled"] is True
    assert me["store"]["ai_mask_cost"] is False
    store_id = me["store"]["id"]
    user_id = me["user"]["id"]

    # 2. Store relationships & new ORM tables persist cleanly
    store_row = db_session.query(Store).filter(Store.id == store_id).one()
    now = utcnow()
    mem = StoreMemory(
        store_id=store_id,
        user_id=user_id,
        category="purchasing_rule",
        content="Ưu tiên nhập hàng hạn sử dụng còn trên 6 tháng",
        source="user",
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    session_row = ChatSession(
        store_id=store_id,
        user_id=user_id,
        title="Phiên test ORM",
        summary_text="Tóm tắt cũ",
        is_pinned=True,
        created_at=now,
        updated_at=now,
    )
    db_session.add_all([mem, session_row])
    db_session.flush()

    msg_row = ChatMessage(
        session_id=session_row.id,
        store_id=store_id,
        user_id=user_id,
        role="assistant",
        content="Đã kiểm tra kho",
        feedback="up",
        feedback_note="Rất rõ ràng",
        cards_json=[{"card_type": "comparison_table", "data": {"rows": []}}],
        created_at=now,
    )
    db_session.add(msg_row)
    db_session.flush()

    proposal_uid = uuid.uuid4().hex
    proposal = CopilotActionProposal(
        proposal_uid=proposal_uid,
        store_id=store_id,
        user_id=user_id,
        session_id=session_row.id,
        message_id=msg_row.id,
        action_type="confirm_purchase_order",
        title="Chốt đơn nhập hàng",
        summary="2 mặt hàng · 1.500.000đ",
        payload_json={"items": [{"sku": "TH-MI01", "qty": 5}]},
        preview_json={"total_cost_vnd": 1_500_000},
        status="pending",
        result_json={},
        expires_at=now + timedelta(minutes=30),
        confirmed_at=None,
        created_at=now,
    )
    db_session.add(proposal)
    db_session.commit()

    db_session.refresh(store_row)
    assert len(store_row.memories) == 1
    assert len(store_row.action_proposals) == 1
    assert store_row.action_proposals[0].proposal_uid == proposal_uid

    prop_out = CopilotActionProposalOut.model_validate(proposal)
    assert prop_out.proposal_uid == proposal_uid
    assert prop_out.preview == {"total_cost_vnd": 1_500_000}
    confirm_resp = CopilotActionConfirmResponse(
        ok=True,
        proposal=prop_out,
        message="Đã xác nhận",
        result={"order_id": 1},
    )
    assert confirm_resp.ok is True

    # 3. Additive migration on legacy SQLite DB adds missing columns without losing existing rows
    legacy_db = tmp_path / "legacy_copilot.db"
    engine = create_engine(f"sqlite:///{legacy_db.as_posix()}")
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    CREATE TABLE chat_sessions (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        store_id INTEGER NOT NULL,
                        user_id INTEGER NOT NULL,
                        title VARCHAR(255) NOT NULL DEFAULT 'Cuộc trò chuyện mới',
                        created_at DATETIME NOT NULL,
                        updated_at DATETIME NOT NULL
                    )
                    """
                )
            )
            conn.execute(
                text(
                    """
                    CREATE TABLE chat_messages (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        session_id INTEGER NOT NULL,
                        store_id INTEGER NOT NULL,
                        user_id INTEGER NOT NULL,
                        role VARCHAR(16) NOT NULL,
                        content TEXT NOT NULL,
                        intent VARCHAR(64),
                        tools_used_json JSON NOT NULL DEFAULT '[]',
                        highlights_json JSON NOT NULL DEFAULT '[]',
                        action_json JSON,
                        used_cloud_llm BOOLEAN NOT NULL DEFAULT 0,
                        security_blocked BOOLEAN NOT NULL DEFAULT 0,
                        created_at DATETIME NOT NULL
                    )
                    """
                )
            )
            conn.execute(
                text(
                    "INSERT INTO chat_sessions (store_id, user_id, title, created_at, updated_at) "
                    "VALUES (1, 1, 'Phiên cũ', '2026-11-01 00:00:00', '2026-11-01 00:00:00')"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO chat_messages (session_id, store_id, user_id, role, content, created_at) "
                    "VALUES (1, 1, 1, 'assistant', 'Tin nhắn cũ', '2026-11-01 00:00:00')"
                )
            )

        init_db(engine)

        insp = inspect(engine)
        cs_cols = {c["name"] for c in insp.get_columns("chat_sessions")}
        cm_cols = {c["name"] for c in insp.get_columns("chat_messages")}
        assert {"summary_text", "is_pinned"}.issubset(cs_cols)
        assert {"feedback", "feedback_note", "cards_json"}.issubset(cm_cols)
        assert "store_memories" in insp.get_table_names()
        assert "copilot_action_proposals" in insp.get_table_names()

        with engine.connect() as conn:
            cs_row = conn.execute(
                text("SELECT title, summary_text, is_pinned FROM chat_sessions WHERE id = 1")
            ).one()
            assert cs_row[0] == "Phiên cũ"
            assert cs_row[1] is None
            assert bool(cs_row[2]) is False

            cm_row = conn.execute(
                text("SELECT content, feedback, feedback_note, cards_json FROM chat_messages WHERE id = 1")
            ).one()
            assert cm_row[0] == "Tin nhắn cũ"
            assert cm_row[1] is None
            assert cm_row[2] is None
            assert json.loads(cm_row[3]) == [] if isinstance(cm_row[3], str) else cm_row[3] == []
    finally:
        engine.dispose()


def test_per_user_session_isolation_rename_pin_and_feedback(
    client, db_session, uploaded_store_headers_factory
):
    headers_owner = uploaded_store_headers_factory("0943000001", "Tiệm V3 Phiên Riêng")
    owner_me = client.get("/api/v1/auth/me", headers=headers_owner).json()
    store_id = owner_me["store"]["id"]

    headers_staff = _create_same_store_staff_headers(
        client, db_session, store_id, "staff.v3.1@example.com"
    )

    # Owner asks two separate sessions
    ask1 = client.post(
        "/api/v1/copilot/ask",
        headers=headers_owner,
        json={"question": "Tổng quan hôm nay cửa hàng thế nào?", "horizon_days": 7},
    )
    assert ask1.status_code == 200, ask1.text
    b1 = ask1.json()
    sid1 = b1["session_id"]
    assert isinstance(b1["message_id"], int) and b1["message_id"] > 0
    assert isinstance(b1["cards"], list)

    ask2 = client.post(
        "/api/v1/copilot/ask",
        headers=headers_owner,
        json={"question": "Mặt hàng nào đang ôm vốn nhiều nhất?", "horizon_days": 7},
    )
    assert ask2.status_code == 200, ask2.text
    sid2 = ask2.json()["session_id"]
    assert sid2 != sid1

    usage_before_aux = client.get("/api/v1/copilot/usage", headers=headers_owner).json()["used_this_month"]
    assert usage_before_aux == 2

    # Owner renames & pins the older session (sid1) -> must appear first in GET /sessions
    patched = client.patch(
        f"/api/v1/copilot/sessions/{sid1}",
        headers=headers_owner,
        json={"title": "Kiểm kho sáng", "is_pinned": True},
    )
    assert patched.status_code == 200, patched.text
    patched_body = patched.json()
    assert patched_body["title"] == "Kiểm kho sáng"
    assert patched_body["is_pinned"] is True
    assert patched_body["summary_text"] is None

    owner_sessions = client.get("/api/v1/copilot/sessions", headers=headers_owner).json()
    assert [s["id"] for s in owner_sessions[:2]] == [sid1, sid2]
    assert owner_sessions[0]["is_pinned"] is True
    assert owner_sessions[1]["is_pinned"] is False

    # Owner submits feedback on assistant message & verifies persistence
    msgs = client.get(f"/api/v1/copilot/sessions/{sid1}/messages", headers=headers_owner).json()
    user_msg_id = next(m["id"] for m in msgs if m["role"] == "user")
    assistant_msg_id = next(m["id"] for m in msgs if m["role"] == "assistant")
    assert assistant_msg_id == b1["message_id"]

    # Feedback on user message rejected with 400
    bad_fb = client.post(
        f"/api/v1/copilot/messages/{user_msg_id}/feedback",
        headers=headers_owner,
        json={"feedback": "up"},
    )
    assert bad_fb.status_code == 400

    fb_down = client.post(
        f"/api/v1/copilot/messages/{assistant_msg_id}/feedback",
        headers=headers_owner,
        json={"feedback": "down", "note": "Cần ngắn gọn hơn"},
    )
    assert fb_down.status_code == 200, fb_down.text
    assert fb_down.json()["feedback"] == "down"
    assert fb_down.json()["feedback_note"] == "Cần ngắn gọn hơn"
    assert isinstance(fb_down.json()["cards"], list)

    reloaded_msgs = client.get(f"/api/v1/copilot/sessions/{sid1}/messages", headers=headers_owner).json()
    reloaded_asst = next(m for m in reloaded_msgs if m["id"] == assistant_msg_id)
    assert reloaded_asst["feedback"] == "down"
    assert reloaded_asst["feedback_note"] == "Cần ngắn gọn hơn"

    # Toggle feedback back to null clears note
    fb_clear = client.post(
        f"/api/v1/copilot/messages/{assistant_msg_id}/feedback",
        headers=headers_owner,
        json={"feedback": None},
    )
    assert fb_clear.status_code == 200
    assert fb_clear.json()["feedback"] is None
    assert fb_clear.json()["feedback_note"] is None

    # STRICT SAME-STORE PER-USER ISOLATION: Staff MUST NOT access Owner's sessions or messages
    assert client.get("/api/v1/copilot/sessions", headers=headers_staff).json() == []
    assert client.get(f"/api/v1/copilot/sessions/{sid1}/messages", headers=headers_staff).status_code == 404
    assert (
        client.patch(
            f"/api/v1/copilot/sessions/{sid1}",
            headers=headers_staff,
            json={"title": "Bị sửa trộm"},
        ).status_code
        == 404
    )
    assert client.delete(f"/api/v1/copilot/sessions/{sid1}", headers=headers_staff).status_code == 404
    assert (
        client.post(
            "/api/v1/copilot/ask",
            headers=headers_staff,
            json={"question": "Mì Hảo Hảo còn tồn mấy thùng?", "horizon_days": 7, "session_id": sid1},
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/copilot/messages/{assistant_msg_id}/feedback",
            headers=headers_staff,
            json={"feedback": "up"},
        ).status_code
        == 404
    )

    # Staff can still create & manage their own session; Owner cannot access Staff's session
    staff_ask = client.post(
        "/api/v1/copilot/ask",
        headers=headers_staff,
        json={"question": "Mì Hảo Hảo còn tồn mấy thùng trong kho?", "horizon_days": 7},
    )
    assert staff_ask.status_code == 200, staff_ask.text
    staff_sid = staff_ask.json()["session_id"]
    staff_asst_id = staff_ask.json()["message_id"]

    assert [s["id"] for s in client.get("/api/v1/copilot/sessions", headers=headers_staff).json()] == [staff_sid]
    assert client.patch(
        f"/api/v1/copilot/sessions/{staff_sid}",
        headers=headers_staff,
        json={"title": "Ca chiều kiểm kho", "is_pinned": True},
    ).status_code == 200
    assert (
        client.post(
            f"/api/v1/copilot/messages/{staff_asst_id}/feedback",
            headers=headers_staff,
            json={"feedback": "up"},
        ).status_code
        == 200
    )

    # Owner cannot see or tamper with Staff's private session either
    assert staff_sid not in [s["id"] for s in client.get("/api/v1/copilot/sessions", headers=headers_owner).json()]
    assert client.get(f"/api/v1/copilot/sessions/{staff_sid}/messages", headers=headers_owner).status_code == 404
    assert client.patch(f"/api/v1/copilot/sessions/{staff_sid}", headers=headers_owner, json={"is_pinned": False}).status_code == 404
    assert client.delete(f"/api/v1/copilot/sessions/{staff_sid}", headers=headers_owner).status_code == 404
    assert (
        client.post(
            f"/api/v1/copilot/messages/{staff_asst_id}/feedback",
            headers=headers_owner,
            json={"feedback": "down"},
        ).status_code
        == 404
    )

    # Auxiliary calls (patch session, feedback) did NOT consume quota (only 3 /ask calls: 2 owner + 1 staff)
    usage_after = client.get("/api/v1/copilot/usage", headers=headers_owner).json()["used_this_month"]
    assert usage_after == 3


def test_store_memories_crud_owner_only_cap_30_and_cross_tenant(
    client, db_session, auth_headers_factory
):
    headers_a = auth_headers_factory("0943000002", "Tiệm Ghi Nhớ A")
    headers_b = auth_headers_factory("0943000003", "Tiệm Ghi Nhớ B")
    store_a_id = client.get("/api/v1/auth/me", headers=headers_a).json()["store"]["id"]
    headers_staff_a = _create_same_store_staff_headers(
        client, db_session, store_a_id, "staff.mem.a@example.com"
    )

    # Validation checks: empty or >500 chars rejected with 422
    assert (
        client.post(
            "/api/v1/copilot/memories",
            headers=headers_a,
            json={"category": "purchasing_rule", "content": "   "},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/copilot/memories",
            headers=headers_a,
            json={"category": "purchasing_rule", "content": "x" * 501},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/copilot/memories",
            headers=headers_a,
            json={"category": "unknown_cat", "content": "Hợp lệ"},
        ).status_code
        == 422
    )

    # Owner A creates, lists, updates, toggles active, deletes
    created = client.post(
        "/api/v1/copilot/memories",
        headers=headers_a,
        json={"category": "purchasing_rule", "content": "Không nhập quá 3 thùng mì mỗi tuần"},
    )
    assert created.status_code == 201, created.text
    mem_body = created.json()
    mid = mem_body["id"]
    assert mem_body["category"] == "purchasing_rule"
    assert mem_body["content"] == "Không nhập quá 3 thùng mì mỗi tuần"
    assert mem_body["source"] == "user"
    assert mem_body["is_active"] is True

    listed = client.get("/api/v1/copilot/memories", headers=headers_a)
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    # Same-store Staff MUST get 403 on all /memories endpoints
    assert client.get("/api/v1/copilot/memories", headers=headers_staff_a).status_code == 403
    assert (
        client.post(
            "/api/v1/copilot/memories",
            headers=headers_staff_a,
            json={"category": "store_note", "content": "Nhân viên tự thêm"},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/copilot/memories/{mid}",
            headers=headers_staff_a,
            json={"is_active": False},
        ).status_code
        == 403
    )
    assert client.delete(f"/api/v1/copilot/memories/{mid}", headers=headers_staff_a).status_code == 403

    # Cross-tenant isolation: Owner B sees empty list and 404 on Owner A's memory
    assert client.get("/api/v1/copilot/memories", headers=headers_b).json() == []
    assert (
        client.patch(
            f"/api/v1/copilot/memories/{mid}",
            headers=headers_b,
            json={"is_active": False},
        ).status_code
        == 404
    )
    assert client.delete(f"/api/v1/copilot/memories/{mid}", headers=headers_b).status_code == 404

    # Owner A updates content and deactivates
    upd = client.patch(
        f"/api/v1/copilot/memories/{mid}",
        headers=headers_a,
        json={"category": "budget_pref", "content": "Giới hạn mì 2 thùng/tuần", "is_active": False},
    )
    assert upd.status_code == 200, upd.text
    assert upd.json()["category"] == "budget_pref"
    assert upd.json()["content"] == "Giới hạn mì 2 thùng/tuần"
    assert upd.json()["is_active"] is False

    # Enforce cap of 30 active memories per store
    created_ids: list[int] = []
    for i in range(30):
        r = client.post(
            "/api/v1/copilot/memories",
            headers=headers_a,
            json={"category": "store_note", "content": f"Quy tắc số {i + 1}"},
        )
        assert r.status_code == 201, f"Failed at {i + 1}: {r.text}"
        created_ids.append(r.json()["id"])

    # 31st active memory must fail with HTTP 400
    over_cap = client.post(
        "/api/v1/copilot/memories",
        headers=headers_a,
        json={"category": "store_note", "content": "Quy tắc thứ 31 vượt giới hạn"},
    )
    assert over_cap.status_code == 400

    # Reactivating inactive memory `mid` while 30 are active must also fail with HTTP 400
    reactivate_over = client.patch(
        f"/api/v1/copilot/memories/{mid}",
        headers=headers_a,
        json={"is_active": True},
    )
    assert reactivate_over.status_code == 400

    # Delete one active memory -> now reactivation succeeds
    del_one = client.delete(f"/api/v1/copilot/memories/{created_ids[0]}", headers=headers_a)
    assert del_one.status_code == 200
    assert (
        client.patch(
            f"/api/v1/copilot/memories/{mid}",
            headers=headers_a,
            json={"is_active": True},
        ).status_code
        == 200
    )

    # Zero AI chat quota consumed by any /memories operations
    assert client.get("/api/v1/copilot/usage", headers=headers_a).json()["used_this_month"] == 0


def test_mentions_search_accent_folded_limit_12_and_no_financial_leak(
    client, db_session, uploaded_store_headers_factory, auth_headers_factory
):
    # Empty store returns empty list cleanly
    headers_empty = auth_headers_factory("0943000004", "Tiệm Chưa Có Dữ Liệu")
    empty_resp = client.get("/api/v1/copilot/mentions", headers=headers_empty)
    assert empty_resp.status_code == 200
    assert empty_resp.json() == []

    headers_owner = uploaded_store_headers_factory("0943000005", "Tiệm Gợi Ý Mention")
    store_id = client.get("/api/v1/auth/me", headers=headers_owner).json()["store"]["id"]
    headers_staff = _create_same_store_staff_headers(
        client, db_session, store_id, "staff.mentions@example.com"
    )

    # Search by accent-folded product keyword "mi" (matches Mì Hảo Hảo) for both Owner & Staff
    for hdrs in (headers_owner, headers_staff):
        resp_mi = client.get("/api/v1/copilot/mentions", params={"q": "mi"}, headers=hdrs)
        assert resp_mi.status_code == 200, resp_mi.text
        items = resp_mi.json()
        assert 1 <= len(items) <= 12
        assert any(it["kind"] == "sku" and "Hảo Hảo" in it["label"] for it in items)

        # No financial leakage anywhere in mentions payload
        serialized = json.dumps(items, ensure_ascii=False)
        for leaked in ("96.000", "96000", "26.500", "26500", "VND"):
            assert leaked not in serialized

    # Search by accent-folded supplier name "anh duong" -> matches supplier kind
    resp_sup = client.get("/api/v1/copilot/mentions", params={"q": "anh duong"}, headers=headers_staff)
    assert resp_sup.status_code == 200
    sup_items = resp_sup.json()
    assert any(it["kind"] == "supplier" and "Ánh Dương" in it["label"] for it in sup_items)

    # Empty query returns up to 12 items
    resp_all = client.get("/api/v1/copilot/mentions", headers=headers_owner)
    assert resp_all.status_code == 200
    all_items = resp_all.json()
    assert 1 <= len(all_items) <= 12
    assert all(set(it.keys()) == {"kind", "id", "label", "sublabel"} for it in all_items)

    # Zero AI chat quota consumed by /mentions
    assert client.get("/api/v1/copilot/usage", headers=headers_owner).json()["used_this_month"] == 0


def test_task1_pydantic_schemas_contract():
    from api.schemas import (
        ChatMessageFeedbackRequest,
        ChatMessageOut,
        ChatSessionOut,
        ChatSessionUpdateRequest,
        CopilotActionConfirmResponse,
        CopilotActionProposalOut,
        CopilotAskRequest,
        CopilotAskResponse,
        CopilotCardOut,
        CopilotMentionOut,
        StoreMemoryCategory,
        StoreMemoryCreateRequest,
        StoreMemoryOut,
        StoreMemoryUpdateRequest,
    )

    now = utcnow()
    req = CopilotAskRequest(question="Kiểm tra kho", regenerate_from_message_id=42)
    assert req.regenerate_from_message_id == 42

    card = CopilotCardOut(card_type="comparison_table", data={"columns": ["A", "B"]})
    ask_resp = CopilotAskResponse(
        intent="summary",
        answer_text="Ổn định",
        message_id=10,
        cards=[card],
    )
    assert ask_resp.message_id == 10
    assert ask_resp.cards[0].card_type == "comparison_table"

    sess_out = ChatSessionOut(
        id=1,
        store_id=2,
        title="Phiên 1",
        is_pinned=True,
        summary_text="Tóm tắt",
        created_at=now,
        updated_at=now,
    )
    assert sess_out.is_pinned is True
    assert sess_out.summary_text == "Tóm tắt"

    msg_out = ChatMessageOut(
        id=5,
        session_id=1,
        role="assistant",
        content="OK",
        feedback="up",
        feedback_note="Tốt",
        cards=[card],
        created_at=now,
    )
    assert msg_out.feedback == "up"
    assert len(msg_out.cards) == 1

    upd_sess = ChatSessionUpdateRequest(title="Tên mới", is_pinned=True)
    assert upd_sess.title == "Tên mới"

    fb = ChatMessageFeedbackRequest(feedback="down", note="Thiếu chi tiết")
    assert fb.feedback == "down"

    mem_in = StoreMemoryCreateRequest(category="supplier_pref", content="Ưu tiên NPP Ánh Dương")
    assert mem_in.category == "supplier_pref"
    mem_upd = StoreMemoryUpdateRequest(is_active=False)
    assert mem_upd.is_active is False
    mem_out = StoreMemoryOut(
        id=1,
        store_id=2,
        user_id=3,
        category="supplier_pref",
        content="Ưu tiên NPP Ánh Dương",
        source="user",
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    assert mem_out.id == 1

    mention = CopilotMentionOut(kind="sku", id="TH-MI01", label="Mì Hảo Hảo", sublabel="TH-MI01 · NPP Ánh Dương")
    assert mention.kind == "sku"

    assert StoreMemoryCategory is not None
    assert CopilotActionProposalOut is not None
    assert CopilotActionConfirmResponse is not None
