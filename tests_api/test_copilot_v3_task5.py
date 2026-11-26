"""TDD tests for Agentic Copilot v3 — Task 5: Agentic Loop, SSE Streaming, Masking, Action Routes & Rolling Summary."""
from __future__ import annotations

import io
import json
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.auth import hash_password
from api.models import (
    AnalysisSnapshot,
    ChatMessage,
    ChatSession,
    CopilotActionProposal,
    CopilotAuditLog,
    DatasetUpload,
    PurchaseOrder,
    Store,
    StoreMemory,
    User,
    utcnow,
)
from api.services import copilot_agent, copilot_service
import src.copilot as src_copilot


def _parse_sse_events(raw_text: str) -> list[tuple[str, dict[str, Any]]]:
    """Parse standard SSE response body into (event_name, json_data) tuples."""
    events: list[tuple[str, dict[str, Any]]] = []
    normalized = raw_text.replace("\r\n", "\n")
    for block in normalized.split("\n\n"):
        block = block.strip()
        if not block:
            continue
        evt_name = "message"
        data_lines: list[str] = []
        for line in block.split("\n"):
            if line.startswith("event:"):
                evt_name = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].strip())
        if data_lines:
            events.append((evt_name, json.loads("\n".join(data_lines))))
    return events


def _seed_lightweight_store_snapshot(
    client,
    db_session: Session,
    headers: dict[str, str],
) -> tuple[User, Store]:
    """Seed a deterministic 3-SKU snapshot without running slow LightGBM file uploads."""
    me = client.get("/api/v1/auth/me", headers=headers).json()
    user = db_session.scalar(select(User).where(User.id == me["user"]["id"]))
    store = db_session.scalar(select(Store).where(Store.id == me["store"]["id"]))
    assert user is not None and store is not None

    now = utcnow()
    upload = DatasetUpload(
        store_id=store.id,
        pos_source="kiotviet",
        is_demo=False,
        status="ready",
        data_sha256="task5_seed_sha",
        filenames_json={"sales": "sales.xlsx", "stock": "stock.xlsx"},
        warnings_json=[],
        stock_date="2026-11-23",
        inventory_confirmed=True,
        purchase_terms_confirmed=True,
        created_at=now,
    )
    db_session.add(upload)
    db_session.flush()

    snapshot = AnalysisSnapshot(
        store_id=store.id,
        upload_id=upload.id,
        overview_json={
            "date_min": "2026-08-01",
            "date_max": "2026-11-23",
            "total_revenue": 120_000_000.0,
            "total_skus": 3,
        },
        sku_summary_json=[
            {
                "sku": "MI-HH",
                "product_name": "Mì Hảo Hảo Tôm Chua Cay",
                "category": "Mì gói",
                "unit": "Thùng",
                "ref_price": 120_000.0,
                "ref_cost": 96_000.0,
                "baseline_v1_avg": 60.0,
                "baseline_v1_demand": 60.0,
                "total_qty": 240.0,
                "active_complete_months": 3,
            },
            {
                "sku": "SUA-VNM",
                "product_name": "Sữa tươi Vinamilk 1L",
                "category": "Sữa",
                "unit": "Thùng",
                "ref_price": 380_000.0,
                "ref_cost": 310_000.0,
                "baseline_v1_avg": 30.0,
                "baseline_v1_demand": 30.0,
                "total_qty": 120.0,
                "active_complete_months": 3,
            },
            {
                "sku": "NUOC-LAV",
                "product_name": "Nước suối Lavie 500ml",
                "category": "Đồ uống",
                "unit": "Thùng",
                "ref_price": 95_000.0,
                "ref_cost": 72_000.0,
                "baseline_v1_avg": 10.0,
                "baseline_v1_demand": 10.0,
                "total_qty": 40.0,
                "active_complete_months": 3,
            },
        ],
        forecast_json={
            "active_days": 115,
            "complete_months": ["2026-08", "2026-09", "2026-10"],
            "monthly_sales": [
                {"month": "2026-09", "revenue_vnd": 38_000_000.0, "units_sold": 310.0, "invoice_count": 210},
                {"month": "2026-10", "revenue_vnd": 42_000_000.0, "units_sold": 345.0, "invoice_count": 240},
            ],
            "sku_forecasts": [
                {"sku": "MI-HH", "forecast_expected": 60.0, "demand_expected": 60.0},
                {"sku": "SUA-VNM", "forecast_expected": 30.0, "demand_expected": 30.0},
                {"sku": "NUOC-LAV", "forecast_expected": 10.0, "demand_expected": 10.0},
            ],
        },
        stock_and_terms_json={
            "ready_skus": ["MI-HH", "SUA-VNM", "NUOC-LAV"],
            "stock_values": {
                "MI-HH": 0.0,
                "SUA-VNM": 2.0,
                "NUOC-LAV": 30.0,
            },
            "matched_stock": {
                "MI-HH": {"sku": "MI-HH", "stock": 0.0, "unit": "Thùng"},
                "SUA-VNM": {"sku": "SUA-VNM", "stock": 2.0, "unit": "Thùng"},
                "NUOC-LAV": {"sku": "NUOC-LAV", "stock": 30.0, "unit": "Thùng"},
            },
            "matched_terms": {
                "MI-HH": {
                    "sku": "MI-HH",
                    "supplier": "NPP Minh Phát",
                    "price": 96_000.0,
                    "pack": 1,
                    "minimum": 2,
                    "lead_time_days": 1,
                },
                "SUA-VNM": {
                    "sku": "SUA-VNM",
                    "supplier": "NPP Vinamilk Miền Nam",
                    "price": 310_000.0,
                    "pack": 1,
                    "minimum": 1,
                    "lead_time_days": 2,
                },
                "NUOC-LAV": {
                    "sku": "NUOC-LAV",
                    "supplier": "NPP Minh Phát",
                    "price": 72_000.0,
                    "pack": 1,
                    "minimum": 1,
                    "lead_time_days": 1,
                },
            },
        },
        short_history_fallback=False,
        created_at=now,
    )
    db_session.add(snapshot)
    store.active_upload_id = upload.id
    store.ai_cloud_enabled = True
    store.ai_mask_cost = False
    db_session.commit()
    db_session.refresh(store)
    return user, store


def _create_staff_headers(
    client,
    db_session: Session,
    store_id: int,
    identifier: str,
) -> dict[str, str]:
    staff = User(
        identifier=identifier,
        password_hash=hash_password("Password123!"),
        full_name="Nhân viên Kho",
        role="staff",
        store_id=store_id,
        is_active=True,
        created_at=utcnow(),
    )
    db_session.add(staff)
    db_session.commit()
    resp = client.post(
        "/api/v1/auth/login",
        json={"identifier": identifier, "password": "Password123!"},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_stream_multi_step_tool_loop_cards_persistence_and_audit_log(
    app, client, db_session, auth_headers_factory, monkeypatch
):
    app.state.settings.llm_api_key = "sk-test-platform-key"
    app.state.settings.llm_base_url = "https://api.openai.com/v1"
    app.state.settings.llm_model = "gpt-4o-mini"

    headers = auth_headers_factory("t5_stream@example.com", "Tiệm Stream V3")
    _user, store = _seed_lightweight_store_snapshot(client, db_session, headers)

    call_count = 0

    def _fake_tool_chat(*, config, messages, tools):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return {
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_cmp_1",
                        "type": "function",
                        "function": {
                            "name": "compare_skus",
                            "arguments": json.dumps({"queries": ["MI-HH", "SUA-VNM"]}),
                        },
                    }
                ],
            }
        return {
            "content": "Mì Hảo Hảo đang cạn hàng (0 ngày bán) nên cần ưu tiên nhập trước Sữa tươi Vinamilk.",
            "tool_calls": [],
        }

    monkeypatch.setattr(copilot_service, "_call_openai_tool_chat", _fake_tool_chat)

    resp = client.post(
        "/api/v1/copilot/ask/stream",
        headers=headers,
        json={
            "question": "So sánh Mì Hảo Hảo và Sữa tươi Vinamilk giúp tôi",
            "horizon_days": 7,
            "current_page": "inventory",
        },
    )
    assert resp.status_code == 200, resp.text
    assert "text/event-stream" in resp.headers.get("content-type", "")
    assert resp.headers.get("x-accel-buffering") == "no"

    events = _parse_sse_events(resp.text)
    names = [e[0] for e in events]
    assert names[0] == "session"
    assert "tool_start" in names
    assert "tool_done" in names
    assert "card" in names
    assert names.count("text_delta") >= 2
    assert "meta" in names
    assert names[-1] == "done"

    card_events = [d for n, d in events if n == "card"]
    assert any(c.get("card_type") == "comparison_table" for c in card_events)

    meta_evt = next(d for n, d in events if n == "meta")
    assert meta_evt["used_cloud_llm"] is True
    assert "compare_skus" in meta_evt["tools_used"]
    assert isinstance(meta_evt["message_id"], int) and meta_evt["message_id"] > 0
    assert isinstance(meta_evt["follow_ups"], list) and len(meta_evt["follow_ups"]) >= 1
    assert any(c.get("card_type") == "comparison_table" for c in meta_evt["cards"])

    done_evt = next(d for n, d in events if n == "done")
    assert done_evt["ok"] is True

    # Verify DB persistence & GET /sessions/{id}/messages returns persisted cards
    session_id = meta_evt["session_id"]
    msg_row = db_session.scalar(select(ChatMessage).where(ChatMessage.id == meta_evt["message_id"]))
    assert msg_row is not None
    assert any(c.get("card_type") == "comparison_table" for c in (msg_row.cards_json or []))

    audit = db_session.scalar(
        select(CopilotAuditLog)
        .where(CopilotAuditLog.store_id == store.id)
        .order_by(CopilotAuditLog.id.desc())
    )
    assert audit is not None
    assert "compare_skus" in (audit.tools_called_json or [])
    assert audit.used_cloud_llm is True

    hist_resp = client.get(f"/api/v1/copilot/sessions/{session_id}/messages", headers=headers)
    assert hist_resp.status_code == 200
    assistant_msgs = [m for m in hist_resp.json() if m["role"] == "assistant"]
    assert len(assistant_msgs) == 1
    assert any(c["card_type"] == "comparison_table" for c in assistant_msgs[0]["cards"])


def test_stream_openai_chat_completion_live_sse_and_json_fallback(monkeypatch):
    cfg = src_copilot.LLMConfig(
        provider="openai_compatible",
        base_url="https://edge.example.workers.dev/v1",
        api_key="sk-edge-test",
        model="test-model",
    )

    class _FakeResp:
        def __init__(self, content_type: str, lines: list[bytes]):
            self.headers = {"Content-Type": content_type}
            self._lines = lines
            self._body = b"".join(lines)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def __iter__(self):
            return iter(self._lines)

        def read(self):
            return self._body

    # Case A: True text/event-stream (OpenAI delta + Workers AI response format)
    sse_lines = [
        b'data: {"choices":[{"delta":{"content":"Xin "}}]}\n',
        b"\n",
        b'data: {"choices":[{"delta":{"content":"ch\xc3\xa0o "}}]}\n',
        b'data: {"response":"b\xe1\xba\xa1n!"}\n',
        b"data: [DONE]\n",
    ]

    class _FakeOpenerSSE:
        def open(self, req, timeout=None):
            return _FakeResp("text/event-stream; charset=utf-8", sse_lines)

    monkeypatch.setattr(copilot_agent.urllib.request, "build_opener", lambda *a, **kw: _FakeOpenerSSE())
    chunks = list(
        copilot_agent._stream_openai_chat_completion(
            config=cfg,
            messages=[{"role": "user", "content": "Hi"}],
        )
    )
    assert chunks == ["Xin ", "chào ", "bạn!"]

    # Case B: Non-streaming JSON fallback
    json_payload = json.dumps({"choices": [{"message": {"content": "Trả lời JSON dự phòng"}}]}).encode("utf-8")

    class _FakeOpenerJSON:
        def open(self, req, timeout=None):
            return _FakeResp("application/json", [json_payload])

    monkeypatch.setattr(copilot_agent.urllib.request, "build_opener", lambda *a, **kw: _FakeOpenerJSON())
    fallback_chunks = list(
        copilot_agent._stream_openai_chat_completion(
            config=cfg,
            messages=[{"role": "user", "content": "Hi"}],
        )
    )
    assert "".join(fallback_chunks) == "Trả lời JSON dự phòng"


def test_masked_cost_reversible_tokenization_in_agent_stream(
    app, client, db_session, auth_headers_factory, monkeypatch
):
    app.state.settings.llm_api_key = "sk-test-mask-key"
    app.state.settings.llm_base_url = "https://api.openai.com/v1"

    headers = auth_headers_factory("t5_mask@example.com", "Tiệm Che Giá V3")
    _user, store = _seed_lightweight_store_snapshot(client, db_session, headers)
    store.ai_mask_cost = True
    db_session.commit()

    captured_llm_payloads: list[str] = []
    round_num = 0

    def _fake_tool_chat(*, config, messages, tools):
        nonlocal round_num
        round_num += 1
        dumped = json.dumps(messages, ensure_ascii=False)
        captured_llm_payloads.append(dumped)
        if round_num == 1:
            return {
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_sim_1",
                        "type": "function",
                        "function": {
                            "name": "simulate_scenario",
                            "arguments": json.dumps({"budget_vnd": "[TIEN_1]", "horizon_days": 7}),
                        },
                    }
                ],
            }
        return {
            "content": "Với ngân sách [TIEN_1], cửa hàng ưu tiên nhập các mặt hàng bán chạy trước.",
            "tool_calls": [],
        }

    monkeypatch.setattr(copilot_service, "_call_openai_tool_chat", _fake_tool_chat)

    resp = client.post(
        "/api/v1/copilot/ask/stream",
        headers=headers,
        json={"question": "Nếu vốn 4tr5 thì nhập gì?", "horizon_days": 7},
    )
    assert resp.status_code == 200, resp.text
    events = _parse_sse_events(resp.text)

    # Cloud LLM MUST see [TIEN_1] and NEVER raw "4tr5" or "4500000" or "4.500.000"
    assert len(captured_llm_payloads) == 2
    assert "[TIEN_1]" in captured_llm_payloads[0]
    for raw_payload in captured_llm_payloads:
        assert "4tr5" not in raw_payload.lower()
        assert "4500000" not in raw_payload
        assert "4.500.000" not in raw_payload

    # Rich UI card solved with real 4,500,000 VND
    sim_card = next(d for n, d in events if n == "card" and d.get("card_type") == "budget_simulation")
    assert sim_card["data"]["budget_vnd"] == 4_500_000

    # Owner receives readable restored VND in final text (no raw [TIEN_1] leaked to UI)
    meta_evt = next(d for n, d in events if n == "meta")
    assert meta_evt["masked_financials"] is True
    assert meta_evt["mode"] == "cloud_masked"
    assert "[TIEN_1]" not in meta_evt["answer_text"]
    assert "4.500.000đ" in meta_evt["answer_text"]


def test_agent_resilience_malformed_json_unknown_tool_round_cap_and_llm_fallback(
    app, client, db_session, auth_headers_factory, monkeypatch
):
    app.state.settings.llm_api_key = "sk-test-resilience"
    app.state.settings.llm_base_url = "https://api.openai.com/v1"

    headers = auth_headers_factory("t5_resil@example.com", "Tiệm Bền Bỉ V3")
    _seed_lightweight_store_snapshot(client, db_session, headers)

    # Case A: Malformed JSON args + unknown tool -> recovers on round 2
    step = 0

    def _malformed_then_recover(*, config, messages, tools):
        nonlocal step
        step += 1
        if step == 1:
            return {
                "content": "",
                "tool_calls": [
                    {
                        "id": "bad_1",
                        "type": "function",
                        "function": {"name": "lookup_sku", "arguments": "{not-valid-json"},
                    },
                    {
                        "id": "bad_2",
                        "type": "function",
                        "function": {"name": "nonexistent_tool", "arguments": "{}"},
                    },
                ],
            }
        return {"content": "Tôi đã kiểm tra lại và sẵn sàng hỗ trợ bạn tiếp.", "tool_calls": []}

    monkeypatch.setattr(copilot_service, "_call_openai_tool_chat", _malformed_then_recover)
    r_a = client.post(
        "/api/v1/copilot/ask/stream",
        headers=headers,
        json={"question": "Kiểm tra nhanh giúp tôi", "horizon_days": 7},
    )
    assert r_a.status_code == 200
    ev_a = _parse_sse_events(r_a.text)
    failed_done = [d for n, d in ev_a if n == "tool_done" and d.get("status") == "failed"]
    assert len(failed_done) == 2
    meta_a = next(d for n, d in ev_a if n == "meta")
    assert "sẵn sàng hỗ trợ" in meta_a["answer_text"]

    # Case B: Infinite tool-call loop hits MAX_AGENT_TOOL_ROUNDS=5 -> clean synthesis with tools=[]
    seen_tools_args: list[int] = []

    def _endless_tool_loop(*, config, messages, tools):
        seen_tools_args.append(len(tools))
        if len(tools) == 0:
            return {"content": "Tổng hợp cuối sau khi chạm giới hạn bước công cụ.", "tool_calls": []}
        return {
            "content": "",
            "tool_calls": [
                {
                    "id": f"loop_{len(seen_tools_args)}",
                    "type": "function",
                    "function": {"name": "get_store_suppliers", "arguments": "{}"},
                }
            ],
        }

    monkeypatch.setattr(copilot_service, "_call_openai_tool_chat", _endless_tool_loop)
    r_b = client.post(
        "/api/v1/copilot/ask/stream",
        headers=headers,
        json={"question": "Kiểm tra tất cả nhà cung cấp", "horizon_days": 7},
    )
    assert r_b.status_code == 200
    ev_b = _parse_sse_events(r_b.text)
    assert len(seen_tools_args) == copilot_agent.MAX_AGENT_TOOL_ROUNDS + 1
    assert seen_tools_args[-1] == 0
    meta_b = next(d for n, d in ev_b if n == "meta")
    assert "Tổng hợp cuối" in meta_b["answer_text"]

    # Case C: LLM throws exception -> graceful local fallback with NO duplicate session event
    def _raise_upstream(*, config, messages, tools):
        raise RuntimeError("Upstream 503 unavailable")

    monkeypatch.setattr(copilot_service, "_call_openai_tool_chat", _raise_upstream)
    r_c = client.post(
        "/api/v1/copilot/ask/stream",
        headers=headers,
        json={"question": "Hôm nay nên ưu tiên nhập gì?", "horizon_days": 7},
    )
    assert r_c.status_code == 200
    ev_c = _parse_sse_events(r_c.text)
    session_events = [d for n, d in ev_c if n == "session"]
    assert len(session_events) == 1
    meta_c = next(d for n, d in ev_c if n == "meta")
    assert meta_c["used_cloud_llm"] is False
    assert ev_c[-1][0] == "done" and ev_c[-1][1]["ok"] is True


def test_ask_clarification_early_stop_and_owner_only_memories_injection(
    app, client, db_session, auth_headers_factory, monkeypatch
):
    app.state.settings.llm_api_key = "sk-test-clarify"
    app.state.settings.llm_base_url = "https://api.openai.com/v1"

    owner_headers = auth_headers_factory("t5_clarify@example.com", "Tiệm Làm Rõ")
    _owner, store = _seed_lightweight_store_snapshot(client, db_session, owner_headers)
    staff_headers = _create_staff_headers(client, db_session, store.id, "t5_staff@example.com")

    # Save an active Owner StoreMemory
    mem_resp = client.post(
        "/api/v1/copilot/memories",
        headers=owner_headers,
        json={
            "category": "supplier_pref",
            "content": "Luôn ưu tiên NPP Minh Phát cho nhóm mì gói",
            "source": "user",
        },
    )
    assert mem_resp.status_code == 201

    owner_calls: list[dict[str, Any]] = []

    def _clarify_tool_chat(*, config, messages, tools):
        owner_calls.append({"messages": messages, "tools": tools})
        return {
            "content": "",
            "tool_calls": [
                {
                    "id": "call_clar_1",
                    "type": "function",
                    "function": {
                        "name": "ask_clarification",
                        "arguments": json.dumps(
                            {
                                "question": "Bạn muốn nhập thêm mặt hàng nào?",
                                "options": [
                                    {"label": "Mì Hảo Hảo (hết hàng)", "prompt": "Lập bản nháp nhập 5 thùng Mì Hảo Hảo"},
                                    {"label": "Sữa tươi Vinamilk", "prompt": "Lập bản nháp nhập 3 thùng Sữa tươi Vinamilk"},
                                ],
                            }
                        ),
                    },
                }
            ],
        }

    monkeypatch.setattr(copilot_service, "_call_openai_tool_chat", _clarify_tool_chat)
    r_owner = client.post(
        "/api/v1/copilot/ask/stream",
        headers=owner_headers,
        json={"question": "Nhập thêm hàng giúp tôi", "horizon_days": 7},
    )
    assert r_owner.status_code == 200
    ev_owner = _parse_sse_events(r_owner.text)

    # Early stop: LLM called exactly once (no second synthesis call)
    assert len(owner_calls) == 1
    owner_sys = owner_calls[0]["messages"][0]["content"]
    assert "<store_preferences>" in owner_sys
    assert "Luôn ưu tiên NPP Minh Phát" in owner_sys

    clar_card = next(d for n, d in ev_owner if n == "card" and d.get("card_type") == "clarification")
    assert len(clar_card["data"]["options"]) == 2
    meta_owner = next(d for n, d in ev_owner if n == "meta")
    assert meta_owner["follow_ups"] == []

    # Same-store Staff MUST NOT receive <store_preferences> or financial/write tools
    staff_calls: list[dict[str, Any]] = []

    def _staff_tool_chat(*, config, messages, tools):
        staff_calls.append({"messages": messages, "tools": tools})
        return {"content": "Hiện Mì Hảo Hảo đang hết hàng cần báo chủ tiệm nhập thêm.", "tool_calls": []}

    monkeypatch.setattr(copilot_service, "_call_openai_tool_chat", _staff_tool_chat)
    r_staff = client.post(
        "/api/v1/copilot/ask/stream",
        headers=staff_headers,
        json={"question": "Kiểm tra giúp tôi hàng nào đang sắp hết", "horizon_days": 7},
    )
    assert r_staff.status_code == 200
    assert len(staff_calls) == 1
    staff_sys = staff_calls[0]["messages"][0]["content"]
    assert "<store_preferences>" not in staff_sys
    assert "Luôn ưu tiên NPP Minh Phát" not in staff_sys
    staff_tool_names = {t["function"]["name"] for t in staff_calls[0]["tools"]}
    assert "simulate_scenario" not in staff_tool_names
    assert "propose_confirm_purchase_order" not in staff_tool_names
    assert "get_monthly_sales" not in staff_tool_names


def test_action_proposal_http_confirm_cancel_hydration_rbac_and_zero_quota(
    app, client, db_session, auth_headers_factory, monkeypatch
):
    app.state.settings.llm_api_key = "sk-test-actions"
    app.state.settings.llm_base_url = "https://api.openai.com/v1"

    owner_headers = auth_headers_factory("t5_action@example.com", "Tiệm Chốt Đơn V3")
    _owner, store = _seed_lightweight_store_snapshot(client, db_session, owner_headers)
    staff_headers = _create_staff_headers(client, db_session, store.id, "t5_act_staff@example.com")

    call_idx = 0

    def _propose_po_llm(*, config, messages, tools):
        nonlocal call_idx
        call_idx += 1
        if call_idx % 2 == 1:
            return {
                "content": "",
                "tool_calls": [
                    {
                        "id": f"call_po_{call_idx}",
                        "type": "function",
                        "function": {
                            "name": "propose_confirm_purchase_order",
                            "arguments": json.dumps(
                                {
                                    "items": [{"sku": "MI-HH", "qty": 3}],
                                    "horizon_days": 7,
                                    "note": "Đơn test HITL",
                                }
                            ),
                        },
                    }
                ],
            }
        return {
            "content": "Tôi đã tạo thẻ xem trước đơn nhập 3 thùng Mì Hảo Hảo. Bạn kiểm tra và bấm Xác nhận nhé.",
            "tool_calls": [],
        }

    monkeypatch.setattr(copilot_service, "_call_openai_tool_chat", _propose_po_llm)

    # Proposal 1 -> Confirm via HTTP
    r1 = client.post(
        "/api/v1/copilot/ask/stream",
        headers=owner_headers,
        json={"question": "Chốt giúp tôi 3 thùng Mì Hảo Hảo", "horizon_days": 7},
    )
    assert r1.status_code == 200
    ev1 = _parse_sse_events(r1.text)
    prop_card1 = next(d for n, d in ev1 if n == "card" and d.get("card_type") == "action_proposal")
    uid1 = prop_card1["data"]["proposal_uid"]
    meta1 = next(d for n, d in ev1 if n == "meta")
    session_id = meta1["session_id"]

    # Proposal row MUST be linked to persisted assistant ChatMessage.id
    prop_row1 = db_session.scalar(
        select(CopilotActionProposal).where(CopilotActionProposal.proposal_uid == uid1)
    )
    assert prop_row1 is not None
    assert prop_row1.message_id == meta1["message_id"]

    usage_before = client.get("/api/v1/copilot/usage", headers=owner_headers).json()["used_this_month"]

    # Staff gets 403 on confirm
    r_staff_confirm = client.post(f"/api/v1/copilot/actions/{uid1}/confirm", headers=staff_headers)
    assert r_staff_confirm.status_code == 403

    # Owner confirms -> 200 OK with PO code, PurchaseOrder persisted locally
    r_confirm = client.post(f"/api/v1/copilot/actions/{uid1}/confirm", headers=owner_headers)
    assert r_confirm.status_code == 200, r_confirm.text
    c_body = r_confirm.json()
    assert c_body["ok"] is True
    assert c_body["proposal"]["status"] == "confirmed"
    po_code = c_body["proposal"]["result"]["order_code"]
    po_id = c_body["proposal"]["result"]["order_id"]
    assert po_code == f"PO-{po_id:05d}"
    po_row = db_session.scalar(select(PurchaseOrder).where(PurchaseOrder.id == po_id, PurchaseOrder.store_id == store.id))
    assert po_row is not None
    assert po_row.kiotviet_po_sync_json == {}

    # Double confirm -> 409 Conflict
    r_double = client.post(f"/api/v1/copilot/actions/{uid1}/confirm", headers=owner_headers)
    assert r_double.status_code == 409

    # Reloading session messages MUST hydrate live status="confirmed"
    msgs_after = client.get(f"/api/v1/copilot/sessions/{session_id}/messages", headers=owner_headers).json()
    asst_after = next(m for m in msgs_after if m["id"] == meta1["message_id"])
    hydrated_card = next(c for c in asst_after["cards"] if c["card_type"] == "action_proposal")
    assert hydrated_card["data"]["status"] == "confirmed"
    assert hydrated_card["data"]["result"]["order_code"] == po_code

    # Feedback endpoint also returns hydrated card status
    fb_resp = client.post(
        f"/api/v1/copilot/messages/{meta1['message_id']}/feedback",
        headers=owner_headers,
        json={"feedback": "up", "note": "Tốt"},
    )
    assert fb_resp.status_code == 200
    fb_card = next(c for c in fb_resp.json()["cards"] if c["card_type"] == "action_proposal")
    assert fb_card["data"]["status"] == "confirmed"

    # Zero AI chat quota consumed by confirm/cancel/feedback/session endpoints
    usage_after_confirm = client.get("/api/v1/copilot/usage", headers=owner_headers).json()["used_this_month"]
    assert usage_after_confirm == usage_before

    # Proposal 2 -> Cancel via HTTP
    r2 = client.post(
        "/api/v1/copilot/ask/stream",
        headers=owner_headers,
        json={"question": "Tạo thêm đơn nháp 3 thùng Mì Hảo Hảo", "horizon_days": 7, "session_id": session_id},
    )
    assert r2.status_code == 200
    ev2 = _parse_sse_events(r2.text)
    prop_card2 = next(d for n, d in ev2 if n == "card" and d.get("card_type") == "action_proposal")
    uid2 = prop_card2["data"]["proposal_uid"]
    usage_before_cancel = client.get("/api/v1/copilot/usage", headers=owner_headers).json()["used_this_month"]

    r_cancel = client.post(f"/api/v1/copilot/actions/{uid2}/cancel", headers=owner_headers)
    assert r_cancel.status_code == 200, r_cancel.text
    assert r_cancel.json()["status"] == "cancelled"
    assert client.get("/api/v1/copilot/usage", headers=owner_headers).json()["used_this_month"] == usage_before_cancel


def test_rolling_summary_regenerate_trimming_gemini_and_zero_doc_mentions(
    app, client, db_session, auth_headers_factory, monkeypatch
):
    app.state.settings.llm_api_key = "sk-test-summary"
    app.state.settings.llm_base_url = "https://api.openai.com/v1"

    headers = auth_headers_factory("t5_sum@example.com", "Tiệm Tóm Tắt")
    user, store = _seed_lightweight_store_snapshot(client, db_session, headers)

    # 1. Mentions default sort MUST place MI-HH (days_of_cover == 0.0) first, not sorted as 999.0
    m_resp = client.get("/api/v1/copilot/mentions", headers=headers)
    assert m_resp.status_code == 200
    sku_mentions = [m for m in m_resp.json() if m["kind"] == "sku"]
    assert sku_mentions[0]["id"] == "MI-HH"

    # 2. Seed a session with 12 existing messages -> next turn makes 14 (> 12) -> rolling summary populated <= 800 chars
    now = utcnow()
    sess = ChatSession(
        store_id=store.id,
        user_id=user.id,
        title="Hội thoại dài",
        summary_text=None,
        is_pinned=False,
        created_at=now,
        updated_at=now,
    )
    db_session.add(sess)
    db_session.flush()
    for i in range(6):
        db_session.add(
            ChatMessage(
                session_id=sess.id,
                store_id=store.id,
                user_id=user.id,
                role="user",
                content=f"Câu hỏi số {i + 1} về tồn kho mì gói và doanh thu tháng này",
                created_at=now,
            )
        )
        db_session.add(
            ChatMessage(
                session_id=sess.id,
                store_id=store.id,
                user_id=user.id,
                role="assistant",
                content=f"Trả lời chi tiết số {i + 1} dựa trên tồn kho KiotViet hiện tại.",
                created_at=now,
            )
        )
    db_session.commit()

    monkeypatch.setattr(
        copilot_service,
        "_call_openai_tool_chat",
        lambda *, config, messages, tools: {"content": "Đây là câu trả lời lượt thứ bảy.", "tool_calls": []},
    )
    r_turn7 = client.post(
        "/api/v1/copilot/ask/stream",
        headers=headers,
        json={"question": "Tóm tắt tình hình hiện tại", "horizon_days": 7, "session_id": sess.id},
    )
    assert r_turn7.status_code == 200
    ev7 = _parse_sse_events(r_turn7.text)
    msg7_id = next(d for n, d in ev7 if n == "meta")["message_id"]

    db_session.expire_all()
    sess_after = db_session.scalar(select(ChatSession).where(ChatSession.id == sess.id))
    assert sess_after is not None
    assert sess_after.summary_text and len(sess_after.summary_text) <= 800

    # 3. Regenerate from msg7_id trims prior turn (count stays 14, not 16)
    monkeypatch.setattr(
        copilot_service,
        "_call_openai_tool_chat",
        lambda *, config, messages, tools: {"content": "Câu trả lời đã được tạo lại rõ ràng hơn.", "tool_calls": []},
    )
    r_regen = client.post(
        "/api/v1/copilot/ask/stream",
        headers=headers,
        json={
            "question": "Tóm tắt tình hình hiện tại",
            "horizon_days": 7,
            "session_id": sess.id,
            "regenerate_from_message_id": msg7_id,
        },
    )
    assert r_regen.status_code == 200
    msgs_final = client.get(f"/api/v1/copilot/sessions/{sess.id}/messages", headers=headers).json()
    assert len(msgs_final) == 14
    assert msgs_final[-1]["content"] == "Câu trả lời đã được tạo lại rõ ràng hơn."

    # 4. Gemini native loop emits tool events, text_delta, and meta cleanly
    app.state.settings.llm_base_url = "https://generativelanguage.googleapis.com/v1beta"
    app.state.settings.llm_model = "gemini-2.5-flash"
    g_step = 0

    def _fake_gemini(*, config, system_prompt, contents, openai_tools):
        nonlocal g_step
        g_step += 1
        if g_step == 1:
            return {
                "content": "",
                "tool_calls": [
                    {
                        "id": "gemini_call_0",
                        "type": "function",
                        "function": {"name": "get_store_suppliers", "arguments": "{}"},
                    }
                ],
                "raw_parts": [{"functionCall": {"name": "get_store_suppliers", "args": {}}}],
            }
        return {
            "content": "Cửa hàng đang nhập hàng từ NPP Minh Phát và NPP Vinamilk Miền Nam.",
            "tool_calls": [],
            "raw_parts": [{"text": "Cửa hàng đang nhập hàng từ NPP Minh Phát và NPP Vinamilk Miền Nam."}],
        }

    monkeypatch.setattr(copilot_agent, "_call_gemini_tool_chat", _fake_gemini)
    r_gem = client.post(
        "/api/v1/copilot/ask/stream",
        headers=headers,
        json={"question": "Cửa hàng có những nhà cung cấp nào?", "horizon_days": 7},
    )
    assert r_gem.status_code == 200
    ev_gem = _parse_sse_events(r_gem.text)
    assert any(n == "text_delta" for n, _ in ev_gem)
    meta_gem = next(d for n, d in ev_gem if n == "meta")
    assert "NPP Minh Phát" in meta_gem["answer_text"]
    assert "get_store_suppliers" in meta_gem["tools_used"]


def test_user_full_name_nfc_normalization_and_no_data_scope_note_on_casual_chat(
    app, client, db_session, auth_headers_factory, monkeypatch
):
    import unicodedata
    from api.models import PosConnection

    app.state.settings.llm_api_key = "sk-test-nfc"
    app.state.settings.llm_base_url = "https://api.openai.com/v1"

    nfd_name = unicodedata.normalize("NFD", "Nguyễn Nguyên")
    nfd_store = unicodedata.normalize("NFD", "Tạp Hóa cô Ba")
    headers = auth_headers_factory("t5_nfc@example.com", nfd_store, full_name=nfd_name)
    _u, store = _seed_lightweight_store_snapshot(client, db_session, headers)
    db_session.add(
        PosConnection(
            store_id=store.id,
            provider="kiotviet",
            retailer_name="taphoacoba",
            branch_name="Chi nhánh trung tâm",
            last_sync_diagnostics_json={
                "total_catalog_skus": 38,
                "synced_skus": 18,
                "skipped_missing_cost_count": 20,
            },
            updated_at=utcnow(),
        )
    )
    db_session.commit()

    seen_messages: list[dict[str, Any]] = []

    def _capture_chat(*, config, messages, tools):
        seen_messages.extend(messages)
        return {"content": "Bạn tên là Nguyễn Nguyên, chủ cửa hàng Tạp Hóa cô Ba.", "tool_calls": []}

    monkeypatch.setattr(copilot_service, "_call_openai_tool_chat", _capture_chat)

    nfd_question = unicodedata.normalize("NFD", "tôi tên là gì")
    resp = client.post(
        "/api/v1/copilot/ask/stream",
        headers=headers,
        json={"question": nfd_question, "horizon_days": 7},
    )
    assert resp.status_code == 200, resp.text
    events = _parse_sse_events(resp.text)

    sys_msg = seen_messages[0]["content"]
    user_msg = seen_messages[-1]["content"]
    assert "Nguyễn Nguyên" in sys_msg
    assert "Tạp Hóa cô Ba" in sys_msg
    assert unicodedata.is_normalized("NFC", sys_msg)
    assert unicodedata.is_normalized("NFC", user_msg)
    assert user_msg == "tôi tên là gì"

    meta = next(d for n, d in events if n == "meta")
    assert meta["tools_used"] == []
    assert meta["data_scope_note"] is None
    assert meta["intent"] == "user_profile"
    assert meta["context"].get("source_kind") == "user_profile"
    assert "Nguyễn Nguyên" in meta["answer_text"]


def test_basic_mode_intent_routing_mentioned_skus_and_concise_auto_title(
    app, client, db_session, auth_headers_factory, monkeypatch
):
    from api.models import PosConnection

    headers = auth_headers_factory("t5_basic_p0@example.com", "Tạp Hóa Cô Ba", full_name="Nguyễn Nguyên")
    _u, store = _seed_lightweight_store_snapshot(client, db_session, headers)
    store.ai_cloud_enabled = False
    store.default_budget_vnd = 6_000_000
    db_session.add(
        PosConnection(
            store_id=store.id,
            provider="kiotviet",
            retailer_name="taphoacoba",
            branch_name="Chi nhánh trung tâm",
            last_sync_diagnostics_json={
                "total_catalog_skus": 38,
                "synced_skus": 18,
                "skipped_missing_cost_count": 20,
            },
            updated_at=utcnow(),
        )
    )
    db_session.commit()

    # 1. Chế độ cơ bản: user_profile ("Tôi tên là gì?") answers cleanly without inventory fallback or data_scope_note
    r_name = client.post(
        "/api/v1/copilot/ask/stream",
        headers=headers,
        json={"question": "Tôi tên là gì?", "horizon_days": 7},
    )
    assert r_name.status_code == 200, r_name.text
    ev_name = _parse_sse_events(r_name.text)
    meta_name = next(d for n, d in ev_name if n == "meta")
    assert meta_name["intent"] == "user_profile"
    assert meta_name["context"].get("source_kind") == "user_profile"
    assert meta_name["tools_used"] == []
    assert meta_name["data_scope_note"] is None
    assert "Nguyễn Nguyên" in meta_name["answer_text"]
    assert "Tạp Hóa Cô Ba" in meta_name["answer_text"]
    assert not any(n == "tool_start" for n, _ in ev_name)

    # 2. Chế độ cơ bản: store_context, general_chat, knowledge_query
    r_store = client.post(
        "/api/v1/copilot/ask",
        headers=headers,
        json={"question": "Cửa hàng tôi tên gì?", "horizon_days": 7},
    )
    assert r_store.status_code == 200
    d_store = r_store.json()
    assert d_store["intent"] == "store_context"
    assert "Tạp Hóa Cô Ba" in d_store["answer_text"]
    assert d_store["data_scope_note"] is None

    r_hi = client.post(
        "/api/v1/copilot/ask",
        headers=headers,
        json={"question": "Xin chào", "horizon_days": 7},
    )
    assert r_hi.status_code == 200
    d_hi = r_hi.json()
    assert d_hi["intent"] == "general_chat"
    assert "Nguyễn Nguyên" in d_hi["answer_text"]
    assert d_hi["data_scope_note"] is None

    r_kb = client.post(
        "/api/v1/copilot/ask",
        headers=headers,
        json={"question": "Làm sao kết nối KiotViet?", "horizon_days": 7},
    )
    assert r_kb.status_code == 200
    d_kb = r_kb.json()
    assert d_kb["intent"] == "knowledge_query"
    assert "KiotViet" in d_kb["answer_text"]
    assert d_kb["data_scope_note"] is None

    # 3. Concise auto-title for budget question + verified mentioned_skus injection in Smart AI mode
    store.ai_cloud_enabled = True
    db_session.commit()
    app.state.settings.llm_api_key = "sk-test-mentions"
    app.state.settings.llm_base_url = "https://api.openai.com/v1"

    captured_sys: list[str] = []

    def _capture_mentions(*, config, messages, tools):
        captured_sys.append(messages[0]["content"])
        return {"content": "Đã kiểm tra mặt hàng bạn nhắc đến.", "tool_calls": []}

    monkeypatch.setattr(copilot_service, "_call_openai_tool_chat", _capture_mentions)

    r_m = client.post(
        "/api/v1/copilot/ask/stream",
        headers=headers,
        json={
            "question": "Nếu tuần này chỉ có 4 triệu thì nhập @Mì Hảo Hảo không?",
            "horizon_days": 7,
            "mentioned_skus": ["MI-HH", "CROSS_TENANT_FAKE_SKU"],
        },
    )
    assert r_m.status_code == 200, r_m.text
    ev_m = _parse_sse_events(r_m.text)
    sess_evt = next(d for n, d in ev_m if n == "session")
    assert sess_evt["title"] == "Phương án nhập hàng 4 triệu"
    assert len(captured_sys) == 1
    assert "sku=MI-HH" in captured_sys[0]
    assert "CROSS_TENANT_FAKE_SKU" not in captured_sys[0]


