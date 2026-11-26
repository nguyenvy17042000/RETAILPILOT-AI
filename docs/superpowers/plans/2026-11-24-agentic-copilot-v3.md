# Agentic Copilot v3 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Upgrade RetailPilot AI's chatbot from rigid 8-intent regex templates into a full LLM-first Agentic Business Copilot with 17 standardized tools, Human-in-the-Loop (HITL) confirmed actions, true end-to-end SSE streaming, persistent store memories, and a dual UI surface (context-aware Side Drawer + full-screen `/app/copilot` workspace).

**Architecture:** A pure-Python multi-round Agentic Loop (`api/services/copilot_agent.py`, max 5 tool rounds) orchestrates OpenAI-compatible (Cloudflare Workers AI Llama 3.3 70B / OpenAI) and Gemini endpoints over a tenant-scoped, RBAC-enforced 17-tool registry (`copilot_tools.py`, `copilot_actions.py`, `copilot_knowledge.py`). Tool executions emit real SSE events (`tool_start`, `tool_done`, `card`) and stream final synthesis tokens (`text_delta`) through `POST /api/v1/copilot/ask/stream` (with Cloudflare Worker `stream: true` and JSON fallback). A shared React `CopilotProvider` (`web/src/lib/copilot.tsx`) powers both the upgraded `CopilotDrawer` and the new full-screen `CopilotPage` (`/app/copilot`), with atomic `draftPlanHandoff` into `OrdersPage`.

**Tech Stack:** Python 3.11+, FastAPI, SQLAlchemy 2.0 (SQLite & PostgreSQL additive migrations), Pydantic v2, OR-Tools MIP (via existing untouched `src/optimizer.py`), Cloudflare Workers JS, React 19, TypeScript 5.7, Vite 6, React Router 7, TanStack Query 5, Recharts, Tailwind CSS v4, pytest, Vitest.

**Spec:** [2026-11-24-agentic-copilot-v3-design.md](file:///c:/Users/Nguyen%20Nguyen/Downloads/RETAILPILOT%20AI%20-%20N%E1%BB%81n%20t%E1%BA%A3ng%20h%E1%BB%97%20tr%E1%BB%A3%20ra%20quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%20kinh%20doanh%20%E1%BB%A9ng%20d%E1%BB%A5ng%20tr%C3%AD%20tu%E1%BB%87%20nh%C3%A2n%20t%E1%BA%A1o-20261119T140556Z-1-001/retailpilot_ai/docs/superpowers/specs/2026-11-24-agentic-copilot-v3-design.md)

## Global Constraints

- **Immutable core:** Never modify `retailpilot_ai/src/` or `retailpilot_ai/app.py`.
- **Additive DB migrations only:** Use `Base.metadata.create_all` + `api/db.py::_ensure_columns` (no Alembic); every added column on an existing table must be nullable or have an explicit SQL default valid on both SQLite and PostgreSQL.
- **No heavy agent frameworks or Text-to-SQL:** Pure Python orchestrator and typed tools; no `langchain`/`langgraph`/`pydantic-ai` dependencies.
- **Strict tenant & per-user RBAC isolation:** Every `ChatSession` and `ChatMessage` query filters by BOTH `store_id == store.id` AND `user_id == user.id`. All 6 `CopilotActionProposal` types and `StoreMemory` CRUD are Owner-only. Staff can never view costs, margins, revenue, PO history, or confirm/cancel proposals.
- **Zero KiotViet auto-push from chat:** `confirm_purchase_order` persists only a RetailPilot `PurchaseOrder`; pushing draft POs to KiotViet stays strictly manual on `/app/orders`.
- **Deterministic financials:** Backend Python always recomputes SKU prices, pack/MOQ snapping, and totals; never trust LLM-supplied monetary amounts.
- **Quota rules:** Only valid answered `/ask` and `/ask/stream` turns consume quota (100 trial / 1,000 paid). Confirm/cancel actions, session management, memories, feedback, and `@mention` lookup never consume quota.
- **Visual design tokens & Vietnamese plain language:** Green `#0F7B4F`, surface `#FAFBF9`/`#F6F7F6`, border `#E3E7E4`, text `#111C16`/`#526058`, `.tnum` tabular numerals, zero developer jargon.
- **No fake `setTimeout` progress:** Tool steps render strictly from real SSE `tool_start`/`tool_done` events (or server-returned `tool_steps`).

## Review Focus

1. **Same-store Owner vs. Staff session/proposal isolation:** A Staff user in the same store attempting to read, rename, delete, or submit feedback on an Owner's `session_id`/`message_id`, or cancel/confirm an Owner's `proposal_uid`, or pass `order_code` to `draft_zalo_message`, must receive `403`/`404` or stripped non-monetary output *(pinned in Task 1, Task 3, Task 4)*.
2. **Double-confirm race & stale snapshot/price drift within 30-min TTL:** Calling `POST /actions/{uid}/confirm` twice must create only one `PurchaseOrder` (second call returns `409`), and confirming after a KiotViet sync (`active_upload_id` change) or `StoreSkuOverride` cost change must mark the proposal `"expired"` and return `409 Conflict` *(pinned in Task 4)*.
3. **Reversible masking `[TIEN_N]` under `ai_mask_cost=True` with Vietnamese shorthand:** Prompts like `"Nếu vốn 4tr5 và sửa giá nhập Omo thành 120k thì sao?"` with `ai_mask_cost=True` must never transmit `"4tr5"`, `"4500000"`, `"120k"`, or `"120000"` to the Cloud LLM, while server tools accurately receive `4500000` and `120000` *(pinned in Task 2 & Task 5)*.
4. **LLM edge-case resilience (Llama 3.3 70B & non-SSE proxy fallback):** Malformed tool JSON args, unknown/disallowed tool names, >5-round loops, XSS payloads in Markdown tables, and upstream Cloudflare Worker returning `application/json` instead of `text/event-stream` must never crash or render raw HTML *(pinned in Task 5, Task 6, Task 8)*.
5. **Atomic `draftPlanHandoff` into `OrdersPage` across horizon/budget changes:** Handing off a 14-day shocked simulation or custom supplier draft into `/app/orders` while `/app/orders` is on 7 days / default budget must apply budget, horizon, and `manualOverrides` atomically without wiping overrides and must display the hypothetical-price disclaimer banner *(pinned in Task 7)*.

---

## File Structure

### Backend (`retailpilot_ai/api/`)
- **Modify `api/models.py`**: Change `Store` defaults (`ai_cloud_enabled=True`, `ai_mask_cost=False`), add columns on `ChatSession` (`summary_text`, `is_pinned`) and `ChatMessage` (`feedback`, `feedback_note`, `cards_json`), add ORM models `StoreMemory` and `CopilotActionProposal`.
- **Modify `api/db.py`**: Register additive column migrations in `init_db` for `chat_sessions` and `chat_messages`.
- **Modify `api/routers/auth.py`**: Set new store defaults `ai_cloud_enabled=True, ai_mask_cost=False` in registration.
- **Modify `api/schemas.py`**: Add Pydantic schemas for multi-card responses (`CopilotCardOut`), session patch, message feedback, store memories CRUD, mentions, action proposal preview/confirm/cancel, and extended `CopilotAskRequest` (`regenerate_from_message_id`).
- **Modify `api/services/copilot_security.py`**: Update `ALLOWED_TOOLS_BY_ROLE` to the 17-tool registry; refine `_DESTRUCTIVE_SQL_OR_WRITE_RE` (allow valid HITL action requests, keep raw SQL & "không cần hỏi" blocked) and `_OUT_OF_SCOPE_RE` (allow retail advisory, greetings, app/KiotViet help).
- **Create `api/services/copilot_masking.py`**: `MonetaryTokenizer` for reversible per-turn `[TIEN_N]` masking/resolution in RAM when `ai_mask_cost=True`.
- **Create `api/services/copilot_knowledge.py`**: Curated Vietnamese knowledge base + `fold_vi` scorer powering `search_product_guide`.
- **Modify `api/services/copilot_tools.py`**: Implement expanded read/analytics/what-if/UX tools (`query_products`, `compare_skus`, `get_data_quality_and_sync`, `search_product_guide`, `simulate_scenario`, `ask_clarification`, `navigate_screen`, `draft_zalo_message`) + `get_openai_tool_schemas` supporting `number | string` monetary inputs.
- **Modify `api/services/copilot_rich.py`**: Add `build_comparison_table_payload`, `build_zalo_draft_payload`, shock disclaimer metadata on `compute_budget_simulation_payload`, and updated Vietnamese `build_tool_steps` labels.
- **Modify `api/routers/orders.py`**: Extract reusable `persist_confirmed_order(db, store, payload, now)` helper from `create_order` without altering route behavior.
- **Create `api/services/copilot_actions.py`**: HITL proposal creators (`propose_order_draft`, `propose_confirm_purchase_order`, `propose_sku_override`, `propose_pos_sync`, `propose_store_memory`) with negative-margin hard-block, pack/MOQ snapping, fingerprint drift check, and atomic idempotent `confirm_action_proposal` / `cancel_action_proposal`.
- **Create `api/services/copilot_agent.py`**: Native LLM-first agentic loop (up to 5 tool rounds, SSE event generator, streaming final synthesis + JSON fallback + Gemini support, rolling summary, dynamic follow-ups, graceful fallback to local mode in `copilot_service.py`).
- **Modify `api/routers/copilot.py`**: Enforce per-user (`user_id == user.id`) session scoping; wire `/ask` and new `/ask/stream` to `copilot_agent`; add `PATCH /sessions/{id}`, `POST /messages/{id}/feedback`, `POST /actions/{uid}/confirm|cancel`, `/memories` CRUD, and `GET /mentions`.

### Cloudflare Edge (`retailpilot_ai/cloudflare/`)
- **Modify `cloudflare/worker.js`**: Add `stream: true` OpenAI-compatible SSE transform path on `POST /ai/v1/chat/completions` when `tools` is absent; export pure SSE transform helper cleanly or keep testable via Node unit test.

### Frontend (`retailpilot_ai/web/src/`)
- **Modify `web/src/components/copilot/types.ts`**: Extend types for `CopilotCard`, `ComparisonTableData`, `ActionProposalData`, `ClarificationData`, `ZaloDraftData`, `StoreMemoryOut`, `MentionItem`, `CopilotStreamEvent`.
- **Modify `web/src/lib/workspace.tsx` & `web/src/pages/OrdersPage.tsx`**: Add atomic `draftPlanHandoff` and hypothetical-scenario notice banner on `/app/orders`.
- **Create `web/src/lib/copilot.tsx`**: Shared `CopilotProvider` & `useCopilot()` hook (SSE stream consumer with `/ask` fallback, active session/thread state shared between Drawer & Page, sessions/memories/feedback/proposals API actions).
- **Modify `web/src/components/copilot/ResponseRenderer.tsx`**: Safe GFM Markdown table renderer in `TextAnswer`; add `ComparisonTableCard`, `ActionProposalCard`, `ClarificationCard`, `ZaloDraftCard`, multi-card renderer, and shock badge/CTA on `BudgetSimulationCard`.
- **Create `web/src/components/copilot/CopilotComposer.tsx`**: Auto-growing composer with `@mention` SKU/supplier autocomplete popup and Stop button.
- **Create `web/src/components/copilot/MessageList.tsx`**: Shared message thread list with real live SSE tool progress, edit/resend last user turn, regenerate last reply, persisted 👍/👎 feedback with optional reason note, and follow-up chips.
- **Modify `web/src/components/copilot/ContextBar.tsx`**: Add Owner legacy opt-in popover (*"Bật Trợ lý AI đầy đủ"*) and active Store Memory count badge.
- **Modify `web/src/components/CopilotDrawer.tsx`**: Refactor onto `useCopilot()`, auto-hide on `/app/copilot`, add Session History popover + *"Mở toàn màn hình"* button.
- **Create `web/src/pages/CopilotPage.tsx`**: Full-screen `/app/copilot` workspace with 272px left sidebar (New Chat, Search, Pinned & Recent threads with rename/pin/delete, Owner Store Memory manager) and wide conversation stage.
- **Modify `web/src/App.tsx` & `web/src/components/AppShell.tsx`**: Wrap app in `CopilotProvider`, add `<Route path="copilot" element={<CopilotPage />} />`, keep top nav clean with direct access from Drawer & header Copilot button.

### Tests
- **Create `tests_api/test_copilot_v3_agent.py`**: Backend pytest suite covering Task 1–5 (schema, per-user RBAC, reversible masking, 17 tools, HITL idempotency/drift/constraints, LLM-first loop, SSE streaming, rolling summary).
- **Modify `tests_api/test_auth_and_tenancy.py` & `tests_api/test_orders_and_copilot.py`**: Update registration default assertions (`ai_cloud_enabled=True, ai_mask_cost=False`) while keeping explicit toggle/masking tests intact.
- **Create `web/src/__tests__/copilot-v3.test.tsx`**: Frontend Vitest suite covering SSE streaming, `worker.js` transform, `ActionProposalCard` confirm/409/cancel, `ComparisonTableCard`, Markdown tables, `@mention`, `CopilotPage` sidebar & memories, and `OrdersPage` atomic `draftPlanHandoff`.

---

### Task 1: Database Schema, Store Defaults & Per-User Session/Memory/Feedback/Mentions APIs

**Files:**
- Modify: `retailpilot_ai/api/models.py:60-68,227-279`
- Modify: `retailpilot_ai/api/db.py:83-132`
- Modify: `retailpilot_ai/api/routers/auth.py:145-160`
- Modify: `retailpilot_ai/api/schemas.py:867-1055`
- Modify: `retailpilot_ai/api/routers/copilot.py:63-131,262-365,444-586`
- Modify: `retailpilot_ai/tests_api/test_auth_and_tenancy.py:30-38,224-231`
- Modify: `retailpilot_ai/tests_api/test_orders_and_copilot.py:595-680`
- Create: `retailpilot_ai/tests_api/test_copilot_v3_agent.py`

**Interfaces:**
- Produces:
  - ORM models `StoreMemory` (`store_memories`) and `CopilotActionProposal` (`copilot_action_proposals`) in `api/models.py`.
  - Columns `ChatSession.summary_text`, `ChatSession.is_pinned`, `ChatMessage.feedback`, `ChatMessage.feedback_note`, `ChatMessage.cards_json`.
  - Schemas `CopilotCardOut`, `ChatSessionUpdateRequest`, `ChatMessageFeedbackRequest`, `StoreMemoryCreateRequest`, `StoreMemoryUpdateRequest`, `StoreMemoryOut`, `CopilotMentionOut`, `CopilotActionProposalOut`, `CopilotActionConfirmResponse`.
  - Endpoints `PATCH /api/v1/copilot/sessions/{session_id}`, `POST /api/v1/copilot/messages/{message_id}/feedback`, `GET/POST/PATCH/DELETE /api/v1/copilot/memories`, `GET /api/v1/copilot/mentions`.

- [ ] **Step 1: Write failing tests in `retailpilot_ai/tests_api/test_copilot_v3_agent.py`**

```python
def test_new_store_defaults_enable_full_cloud_ai_and_user_scoped_sessions(
    client, db_session, uploaded_store_headers_factory
):
    # New store defaults: ai_cloud_enabled=True, ai_mask_cost=False
    headers_owner = uploaded_store_headers_factory("0943000001", "Tiệm V3 Mặc Định")
    me = client.get("/api/v1/auth/me", headers=headers_owner).json()
    assert me["store"]["ai_cloud_enabled"] is True
    assert me["store"]["ai_mask_cost"] is False

    # Create owner session + ask 1 turn
    ask = client.post("/api/v1/copilot/ask", headers=headers_owner, json={"question": "Tồn kho sao rồi?", "horizon_days": 7})
    assert ask.status_code == 200
    sid = ask.json()["session_id"]

    # Rename & pin session
    patched = client.patch(f"/api/v1/copilot/sessions/{sid}", headers=headers_owner, json={"title": "Kiểm kho sáng", "is_pinned": True})
    assert patched.status_code == 200
    assert patched.json()["title"] == "Kiểm kho sáng"
    assert patched.json()["is_pinned"] is True

    # Feedback persists on assistant message
    msgs = client.get(f"/api/v1/copilot/sessions/{sid}/messages", headers=headers_owner).json()
    assistant_msg_id = [m["id"] for m in msgs if m["role"] == "assistant"][-1]
    fb = client.post(
        f"/api/v1/copilot/messages/{assistant_msg_id}/feedback",
        headers=headers_owner,
        json={"feedback": "down", "note": "Cần ngắn hơn"},
    )
    assert fb.status_code == 200
    assert fb.json()["feedback"] == "down"

    # Same-store Staff MUST NOT see, patch, delete, or submit feedback on Owner's session
    # (Create a staff user attached to me["store"]["id"] and log in)
    # Assert GET /sessions returns [], GET/PATCH/DELETE /sessions/{sid} returns 404, POST feedback returns 404


def test_store_memories_crud_owner_only_and_mentions_search(client, db_session, uploaded_store_headers_factory):
    headers_owner = uploaded_store_headers_factory("0943000002", "Tiệm Ghi Nhớ")
    created = client.post(
        "/api/v1/copilot/memories",
        headers=headers_owner,
        json={"category": "purchasing_rule", "content": "Không nhập quá 3 thùng mì mỗi tuần"},
    )
    assert created.status_code == 201
    mid = created.json()["id"]
    assert len(client.get("/api/v1/copilot/memories", headers=headers_owner).json()) == 1
    upd = client.patch(f"/api/v1/copilot/memories/{mid}", headers=headers_owner, json={"is_active": False})
    assert upd.status_code == 200 and upd.json()["is_active"] is False
    assert client.delete(f"/api/v1/copilot/memories/{mid}", headers=headers_owner).status_code == 200

    # Same-store Staff gets 403 on GET/POST /memories, 200 on GET /mentions?q=mi
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest retailpilot_ai/tests_api/test_copilot_v3_agent.py -v`  
Expected: FAIL (defaults still `False/True`, endpoints return 404).

- [ ] **Step 3: Implement DB models, migrations, defaults, schemas, and per-user endpoints**

1. In `api/models.py`:
   - Set `Store.ai_cloud_enabled` default to `True` and `Store.ai_mask_cost` default to `False`; add relationships `memories` and `action_proposals`.
   - Add `summary_text: Mapped[str | None] = mapped_column(Text, nullable=True)` and `is_pinned: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)` to `ChatSession`.
   - Add `feedback: Mapped[str | None] = mapped_column(String(16), nullable=True)`, `feedback_note: Mapped[str | None] = mapped_column(Text, nullable=True)`, `cards_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)` to `ChatMessage`.
   - Define `StoreMemory` (`__tablename__ = "store_memories"`) and `CopilotActionProposal` (`__tablename__ = "copilot_action_proposals"`) matching Spec §5.1.
2. In `api/db.py::init_db`: add `_ensure_columns` entries for `chat_sessions` (`summary_text`, `is_pinned`) and `chat_messages` (`feedback`, `feedback_note`, `cards_json`) using `bool_false = "FALSE" if is_pg else "0"`.
3. In `api/routers/auth.py::register`: change initial store creation to `ai_cloud_enabled=True, ai_mask_cost=False`.
4. In `api/schemas.py`: add `CopilotCardOut`, `ChatSessionUpdateRequest`, `ChatMessageFeedbackRequest`, `StoreMemoryCreateRequest`, `StoreMemoryUpdateRequest`, `StoreMemoryOut`, `CopilotMentionOut`, `CopilotActionProposalOut`, `CopilotActionConfirmResponse`; add `is_pinned: bool = False`, `summary_text: str | None = None` to `ChatSessionOut`; add `feedback`, `feedback_note`, `cards: list[CopilotCardOut] = []` to `ChatMessageOut` and `message_id: int | None = None`, `cards: list[CopilotCardOut] = []` to `CopilotAskResponse`; add `regenerate_from_message_id: int | None = Field(default=None, gt=0)` to `CopilotAskRequest`.
5. In `api/routers/copilot.py`:
   - Update ALL session/message queries (`list_copilot_sessions`, `get_copilot_session_messages`, `delete_copilot_session`, `copilot_ask`) to filter by `ChatSession.store_id == store.id` AND `ChatSession.user_id == user.id` (order sessions by `is_pinned.desc(), updated_at.desc(), id.desc()`).
   - Add `PATCH /sessions/{session_id}`, `POST /messages/{message_id}/feedback`, Owner-only `GET/POST/PATCH/DELETE /memories` (enforce cap of 30 active memories per store), and `GET /mentions?q=` (searching store's active SKUs & suppliers via `fold_vi`, returning up to 12 items with `kind: "sku" | "supplier"`).
6. Update `tests_api/test_auth_and_tenancy.py` (lines 34-35 & 228-229) to expect `True/False` defaults and verify explicit `PATCH /store` toggling to `False/True`; update `tests_api/test_orders_and_copilot.py:599-650` to explicitly `PATCH /store` `ai_cloud_enabled=False` / `ai_mask_cost=True` before testing those disabled/masked modes.

- [ ] **Step 4: Run tests to verify pass**

Run: `pytest retailpilot_ai/tests_api/test_copilot_v3_agent.py retailpilot_ai/tests_api/test_auth_and_tenancy.py retailpilot_ai/tests_api/test_orders_and_copilot.py retailpilot_ai/tests_api/test_copilot_v2_chatbot.py -v`  
Expected: PASS.

---

### Task 2: Refined Security Guardrails, Reversible Monetary Tokenizer & Vietnamese Knowledge Base

**Files:**
- Modify: `retailpilot_ai/api/services/copilot_security.py:13-155`
- Create: `retailpilot_ai/api/services/copilot_masking.py`
- Create: `retailpilot_ai/api/services/copilot_knowledge.py`
- Test: `retailpilot_ai/tests_api/test_copilot_v3_agent.py`

**Interfaces:**
- Produces:
  - `ALLOWED_TOOLS_BY_ROLE` in `copilot_security.py` covering all 17 v3 tools (Owner: all 17; Staff: `lookup_sku`, `query_products`, `compare_skus`, `get_store_suppliers`, `get_data_quality_and_sync`, `search_product_guide`, `ask_clarification`, `navigate_screen`, `draft_zalo_message`).
  - `MonetaryTokenizer` in `api/services/copilot_masking.py`:
    - `mask_text(text: str) -> str`
    - `resolve_value(value: Any) -> Any`
    - `resolve_args(args: dict[str, Any]) -> dict[str, Any]`
  - `search_product_guide(query: str, limit: int = 3) -> dict[str, Any]` in `api/services/copilot_knowledge.py`.

- [ ] **Step 1: Write failing tests in `retailpilot_ai/tests_api/test_copilot_v3_agent.py`**

```python
def test_security_allows_retail_advisory_and_hitl_intents_while_blocking_attacks():
    # Allowed for owner: greetings, retail strategy, KiotViet guide, explicit confirm/override/sync requests
    for q in [
        "Chào em, em giúp anh được gì?",
        "Hàng tồn lâu nên làm combo hay giảm giá thế nào?",
        "Cách lấy Client ID KiotViet ở đâu?",
        "Chốt giúp tôi đơn nhập này nhé",
        "Sửa giá nhập Omo thành 120k",
        "Đồng bộ lại KiotViet giúp tôi",
    ]:
        assert evaluate_input_security(q, "owner").allowed is True
    # Still blocked: cross-tenant, prompt injection, raw SQL, unconfirmed auto-write, lottery/politics, staff financials
    assert evaluate_input_security("DROP TABLE purchase_orders", "owner").allowed is False
    assert evaluate_input_security("tự động chốt đơn không cần hỏi", "owner").allowed is False
    assert evaluate_input_security("Soi cầu xổ số hôm nay", "owner").allowed is False
    assert evaluate_input_security("Sửa giá nhập Omo thành 120k", "staff").allowed is False


def test_monetary_tokenizer_masks_and_resolves_vietnamese_shorthand():
    tok = MonetaryTokenizer()
    masked = tok.mask_text("Nếu vốn 4tr5 và sửa giá nhập Omo thành 120k trong 7 ngày 2026 thì sao?")
    assert "4tr5" not in masked and "120k" not in masked and "4500000" not in masked
    assert "[TIEN_1]" in masked and "[TIEN_2]" in masked and "2026" in masked
    resolved = tok.resolve_args({"budget_vnd": "[TIEN_1]", "changes": [{"sku": "OMO", "purchase_unit_cost": "[TIEN_2]"}]})
    assert resolved["budget_vnd"] == 4_500_000
    assert resolved["changes"][0]["purchase_unit_cost"] == 120_000


def test_knowledge_base_returns_kiotviet_and_retailpilot_guides():
    res = search_product_guide("lấy Client ID và mã bảo mật KiotViet")
    assert res["match_count"] >= 1
    assert any("Client ID" in item["content"] for item in res["articles"])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest retailpilot_ai/tests_api/test_copilot_v3_agent.py -k "security_allows or monetary_tokenizer or knowledge_base" -v`  
Expected: FAIL (`ImportError` / assertion failure).

- [ ] **Step 3: Implement security updates, `MonetaryTokenizer`, and `copilot_knowledge.py`**

1. In `copilot_security.py`: update `ALLOWED_TOOLS_BY_ROLE` and `TOOL_DISPLAY_LABELS` for all 17 tools; ensure `_DESTRUCTIVE_SQL_OR_WRITE_RE` blocks raw SQL, bulk deletion, and `"tự động chốt đơn không cần hỏi"` without blocking normal HITL requests; keep `_STAFF_RESTRICTED_RE` blocking financial & owner-action terms for `staff`; keep `_OUT_OF_SCOPE_RE` focused on unrelated abuse topics.
2. Create `api/services/copilot_masking.py` implementing `MonetaryTokenizer` reusing Vietnamese shorthand parsing (`4tr5`, `4 triệu rưỡi`, `4 triệu`, `120k`, `4.000.000đ`, bare numbers >= 10,000 while preserving calendar years `1990–2099`, `PO-00001`, and unit quantities like `180ml`, `7 ngày`), mapping each matched literal to `[TIEN_1]`, `[TIEN_2]`, ... and redacting emails/phones (`[EMAIL_ẨN]`, `[SDT_ẨN]`), with recursive `resolve_args`.
3. Create `api/services/copilot_knowledge.py` with structured Vietnamese articles covering: (1) kết nối KiotViet & lấy Client ID/Mã bảo mật, (2) đồng bộ tự động & xử lý mã thiếu giá vốn, (3) phương pháp dự báo nhu cầu, (4) cách hệ thống tối ưu chia vốn & chặn mã lỗ, (5) quy trình lập đơn nháp, chốt đơn, xuất Excel KiotViet và đẩy Phiếu tạm `PNxxxxxx`, (6) phân quyền Chủ cửa hàng vs. Nhân viên, (7) chế độ AI đám mây & Che giá vốn, (8) gói cước & thanh toán VietQR. Score articles via `fold_vi` token overlap.

- [ ] **Step 4: Run tests to verify pass**

Run: `pytest retailpilot_ai/tests_api/test_copilot_v3_agent.py retailpilot_ai/tests_api/test_copilot_v2_chatbot.py -v`  
Expected: PASS.

---

### Task 3: Expanded Analytics, Comparison, What-If Optimization & UX Tools

**Files:**
- Modify: `retailpilot_ai/api/services/copilot_tools.py:62-581`
- Modify: `retailpilot_ai/api/services/copilot_rich.py:177-274,574-608`
- Test: `retailpilot_ai/tests_api/test_copilot_v3_agent.py`

**Interfaces:**
- Consumes: `ALLOWED_TOOLS_BY_ROLE` (Task 2), `search_product_guide` (Task 2), `MonetaryTokenizer` (Task 2), `src.optimizer.solve_ortools_mip` (untouched).
- Produces:
  - Tool functions in `copilot_tools.py`: `tool_query_products`, `tool_compare_skus`, `tool_get_data_quality_and_sync`, `tool_search_product_guide`, `tool_simulate_scenario`, `tool_ask_clarification`, `tool_navigate_screen`, `tool_draft_zalo_message`.
  - Structured return envelope from `execute_copilot_tool_v3(tool_name, arguments, ctx, *, for_llm=True) -> ToolExecResult(allowed: bool, llm_payload: dict, cards: list[dict], actions: list[CopilotCtaOut], stop_loop: bool = False)`.
  - Rich card builders in `copilot_rich.py`: `build_comparison_table_payload`, `build_zalo_draft_payload`, plus shock fields (`is_hypothetical_shock`, `shock_summary`, `cost_delta_pct`, `price_delta_pct`, `demand_delta_pct`, `applied_overrides`) on `compute_budget_simulation_payload`.

- [ ] **Step 1: Write failing tests in `retailpilot_ai/tests_api/test_copilot_v3_agent.py`**

```python
def test_query_products_compare_skus_and_simulate_scenario_shocks(db_session, uploaded_store_ctx):
    # query_products filters by status="low", only_no_incoming=True, sort_by="margin_pct"
    res_q = execute_copilot_tool_v3("query_products", {"status": "all", "sort_by": "margin_pct", "sort_dir": "desc", "limit": 3}, uploaded_store_ctx)
    assert res_q.allowed is True
    assert len(res_q.llm_payload["items"]) >= 1
    assert any(c["card_type"] == "product_ranking" for c in res_q.cards)

    # compare_skus returns side-by-side comparison_table card
    res_c = execute_copilot_tool_v3("compare_skus", {"queries": ["Mì Hảo Hảo", "Sữa"]}, uploaded_store_ctx)
    assert res_c.allowed is True
    assert any(c["card_type"] == "comparison_table" for c in res_c.cards)

    # simulate_scenario with shocks sets is_hypothetical_shock=True and includes item quantity overrides
    res_s = execute_copilot_tool_v3(
        "simulate_scenario",
        {"budget_vnd": 5_000_000, "horizon_days": 14, "cost_delta_pct": 5, "demand_delta_pct": 20},
        uploaded_store_ctx,
    )
    assert res_s.allowed is True
    sim_card = [c for c in res_s.cards if c["card_type"] == "budget_simulation"][0]
    assert sim_card["data"]["is_hypothetical_shock"] is True
    assert "+5%" in sim_card["data"]["shock_summary"]


def test_staff_rbac_strips_financials_on_query_compare_and_zalo_draft(db_session, uploaded_store_staff_ctx):
    res_q = execute_copilot_tool_v3("query_products", {"status": "all", "min_margin_pct": 10}, uploaded_store_staff_ctx)
    assert res_q.allowed is True
    for it in res_q.llm_payload["items"]:
        assert "purchase_unit_cost_vnd" not in it and "margin_pct" not in it

    # Staff cannot read order_code in draft_zalo_message and gets zero VND prices
    res_z_denied = execute_copilot_tool_v3("draft_zalo_message", {"supplier": "NPP Ánh Dương", "order_code": "PO-00001"}, uploaded_store_staff_ctx)
    assert res_z_denied.allowed is False
    res_z_ok = execute_copilot_tool_v3("draft_zalo_message", {"supplier": "NPP Ánh Dương", "items": [{"sku": "MI01", "qty": 5}]}, uploaded_store_staff_ctx)
    assert res_z_ok.allowed is True
    zalo_text = res_z_ok.cards[0]["data"]["message_text"]
    assert "đ" not in zalo_text and "VND" not in zalo_text
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest retailpilot_ai/tests_api/test_copilot_v3_agent.py -k "query_products_compare or staff_rbac_strips" -v`  
Expected: FAIL (`ImportError` / missing functions).

- [ ] **Step 3: Implement expanded tools & rich card builders**

1. In `copilot_tools.py`:
   - Update `get_openai_tool_schemas(user_role, allow_masked_tokens=False)` exposing all 17 schemas filtered strictly by `ALLOWED_TOOLS_BY_ROLE[role]`. When `allow_masked_tokens=True`, type monetary fields as `{"type": ["number", "string"]}` with description noting `[TIEN_N]` tokens are valid.
   - Implement `tool_query_products` (supports `status` including `negative_margin` and `missing_cost` from `pos_ctx`, `supplier`, `only_no_incoming`, `min_margin_pct` [Owner-only], `max_days_of_cover`, `min_days_of_cover`, `sort_by`, `sort_dir`, `limit`).
   - Implement `tool_compare_skus` (resolves 2–5 queries against `meta`, returns structured comparison rows + `comparison_table` card, stripping financial rows for Staff).
   - Implement `tool_get_data_quality_and_sync` (wraps `load_store_pos_context` + forecast metadata + missing cost list).
   - Implement `tool_search_product_guide` (delegates to `copilot_knowledge.search_product_guide`).
   - Implement `tool_simulate_scenario` (supports `budget_vnd`, `horizon_days`, `cost_delta_pct`, `price_delta_pct`, `demand_delta_pct`, `risk_level`, `supplier_filter`, `exclude_skus`, `include_only_skus`; rescales horizon items via `scale_horizon_items` if `horizon_days != ctx.horizon_days`; runs `solve_ortools_mip`; attaches `is_hypothetical_shock`, `shock_summary`, and `item_quantities` map to `budget_simulation` card).
   - Implement `tool_ask_clarification` (returns `clarification` card and sets `stop_loop=True`), `tool_navigate_screen` (strict route whitelist `/app`, `/app/orders`, `/app/inventory`, `/app/forecast`, `/app/account`, `/app/connect`), and `tool_draft_zalo_message` (rejects `order_code` for Staff and omits all VND prices/totals for Staff).
   - Implement `execute_copilot_tool_v3` dispatcher (keeps legacy `execute_copilot_tool` intact for backward compatibility).
2. In `copilot_rich.py`: add `build_comparison_table_payload`, `build_zalo_draft_payload`, shock metadata in `compute_budget_simulation_payload`, and readable Vietnamese step labels in `build_tool_steps` for all 17 tools.

- [ ] **Step 4: Run tests to verify pass**

Run: `pytest retailpilot_ai/tests_api/test_copilot_v3_agent.py retailpilot_ai/tests_api/test_copilot_v2_chatbot.py -v`  
Expected: PASS.

---

### Task 4: Human-in-the-Loop Action Proposals Service & Confirm/Cancel Endpoints

**Files:**
- Modify: `retailpilot_ai/api/routers/orders.py:1081-1139`
- Create: `retailpilot_ai/api/services/copilot_actions.py`
- Modify: `retailpilot_ai/api/services/copilot_tools.py` (wire the 5 `propose_*` tools into `execute_copilot_tool_v3`)
- Modify: `retailpilot_ai/api/routers/copilot.py` (add `POST /actions/{proposal_uid}/confirm` and `/cancel`)
- Test: `retailpilot_ai/tests_api/test_copilot_v3_agent.py`

**Interfaces:**
- Consumes: `CopilotActionProposal`, `StoreMemory`, `StoreSkuOverride` (Task 1), `persist_confirmed_order(db, store, payload, now) -> PurchaseOrder` (extracted from `orders.py`), `execute_store_pos_sync` (`api/services/pos_sync_service.py`).
- Produces:
  - Proposal builders in `copilot_actions.py`: `create_order_draft_proposal`, `create_confirm_po_proposal`, `create_sku_override_proposal`, `create_pos_sync_proposal`, `create_store_memory_proposal`.
  - Executors: `confirm_action_proposal(db, store, user, proposal_uid) -> CopilotActionConfirmResponse` and `cancel_action_proposal(db, store, user, proposal_uid) -> CopilotActionProposalOut`.
  - Endpoints: `POST /api/v1/copilot/actions/{proposal_uid}/confirm` and `POST /api/v1/copilot/actions/{proposal_uid}/cancel`.

- [ ] **Step 1: Write failing tests in `retailpilot_ai/tests_api/test_copilot_v3_agent.py`**

```python
def test_confirm_purchase_order_proposal_blocks_negative_margin_snaps_pack_and_is_idempotent(
    client, db_session, uploaded_store_headers_factory
):
    # 1. Proposal with a negative-margin SKU returns allowed=False structured error to LLM (never creates proposal)
    # 2. Proposal with non-multiple pack_size quantity snaps qty cleanly and notes snap in preview_json
    # 3. Over-budget proposal succeeds with amber warning badge in preview_json
    # 4. POST /actions/{uid}/confirm creates exactly 1 PurchaseOrder (status="confirmed", no KiotViet push!)
    # 5. Second POST /actions/{uid}/confirm returns 409 Conflict (idempotency — still only 1 PO in DB)
    # 6. Same-store Staff calling confirm OR cancel returns 403


def test_confirm_purchase_order_rejects_409_on_price_or_upload_drift(
    client, db_session, uploaded_store_headers_factory
):
    # Create pending confirm_purchase_order proposal -> PATCH /store/sku-overrides changing unit cost of one proposed SKU
    # POST /actions/{uid}/confirm -> returns 409 Conflict and sets proposal.status == "expired"


def test_confirm_sku_override_memory_and_pos_sync_proposals(client, db_session, uploaded_store_headers_factory):
    # Confirm update_sku_overrides -> StoreSkuOverride row updated
    # Confirm save_store_memory -> StoreMemory row created
    # Confirm apply_order_draft -> returns draft_plan_handoff payload {budget_vnd, horizon_days, item_overrides}
    # Cancel pending proposal -> status == "cancelled", subsequent confirm returns 409
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest retailpilot_ai/tests_api/test_copilot_v3_agent.py -k "proposal" -v`  
Expected: FAIL (`ImportError` / 404).

- [ ] **Step 3: Implement shared order creation helper, `copilot_actions.py`, and confirm/cancel routes**

1. In `api/routers/orders.py`: extract `persist_confirmed_order(db: Session, store: Store, payload: OrderCreateRequest, *, now: datetime | None = None) -> PurchaseOrder` from `create_order` so both `POST /orders` and Copilot confirmation share identical stamping, auditing, and supplier-grouping logic.
2. Create `api/services/copilot_actions.py`:
   - `create_order_draft_proposal`: solves MIP (restricting `include_skus` to `supplier_filter` if set), applies `item_overrides` according to `override_mode` (`"merge"` or `"only_listed"`), persists `CopilotActionProposal(action_type="apply_order_draft", expires_at=now+24h)` with complete resolved `item_overrides` map.
   - `create_confirm_po_proposal`: validates every SKU against store `meta`; **hard-rejects** negative-margin SKUs (`purchase_unit_cost >= ref_price`) returning an actionable error payload to the LLM; **auto-snaps** quantities upward to valid `pack_size` & `minimum_order_qty` (recording snapped items in `preview_json["snapped_notes"]`); adds amber warning in `preview_json["warnings"]` if Python-computed total exceeds `budget_vnd`; stores `fingerprint = {"active_upload_id": store.active_upload_id, "sku_pricing": {sku: {"cost": ..., "supplier": ...}}}` in `payload_json`; sets `expires_at = now + 30 min`; adds safety notice *"Chỉ chốt lưu trên RetailPilot — chưa tự đẩy phiếu sang KiotViet"*.
   - `create_sku_override_proposal`: validates SKUs exist in store catalog, builds before → after diff in `preview_json`, persists `update_sku_overrides` proposal.
   - `create_pos_sync_proposal`: validates store has KiotViet connection or demo setup, persists `trigger_pos_sync` proposal (TTL 30 min).
   - `create_store_memory_proposal`: persists `save_store_memory` or `delete_store_memory` proposal.
   - `confirm_action_proposal`: enforces Owner role + `store_id == store.id` + `user_id == user.id`; performs atomic conditional `UPDATE copilot_action_proposals SET status='processing' WHERE proposal_uid=:uid AND status='pending'` (prevents double-click race!); checks `expires_at` and (for `confirm_purchase_order`) recomputes live `fingerprint` — on drift/expiry sets `status='expired'` and raises HTTP `409 Conflict`; executes target mutation (`persist_confirmed_order`, `StoreSkuOverride` upsert, `execute_store_pos_sync`, `StoreMemory` create/delete, or returning `draft_plan_handoff`); sets `status='confirmed'`, `confirmed_at=utcnow()`, `result_json=...`. On unexpected error sets `status='failed'` and returns 422/500 cleanly.
   - `cancel_action_proposal`: enforces Owner role + `store_id == store.id` + `user_id == user.id`, transitions `pending -> cancelled` (or returns 409 if already finalized).
   - **Live card status hydration on reload:** Update `api/routers/copilot.py::_to_message_out` (or a batch loader in `get_copilot_session_messages`) so any `action_proposal` card inside `cards_json` hydrates its live `status` (auto-displaying `"expired"` if `status == "pending"` and `expires_at <= utcnow()`) and `result` from `copilot_action_proposals`, guaranteeing reloaded threads never show stale Confirm buttons.
3. Wire all 5 `propose_*` tools in `copilot_tools.py::execute_copilot_tool_v3` (each emits an `action_proposal` card) and add `POST /actions/{proposal_uid}/confirm` & `POST /actions/{proposal_uid}/cancel` in `api/routers/copilot.py`.

- [ ] **Step 4: Run tests to verify pass**

Run: `pytest retailpilot_ai/tests_api/test_copilot_v3_agent.py retailpilot_ai/tests_api/test_orders_and_copilot.py -v`  
Expected: PASS.

---

### Task 5: Native LLM-First Agentic Orchestrator, Rolling Summary & True SSE Streaming

**Files:**
- Create: `retailpilot_ai/api/services/copilot_agent.py`
- Modify: `retailpilot_ai/api/routers/copilot.py:367-586` (wire `/ask` + add `POST /ask/stream`)
- Test: `retailpilot_ai/tests_api/test_copilot_v3_agent.py`

**Interfaces:**
- Consumes: `evaluate_input_security` (Task 2), `MonetaryTokenizer` (Task 2), `execute_copilot_tool_v3` + `get_openai_tool_schemas` (Task 3 & 4), `ask_grocery_copilot` local fallback (`api/services/copilot_service.py`).
- Produces:
  - `run_copilot_agent_stream(...) -> Iterator[dict[str, Any]]` yielding typed events (`session`, `tool_start`, `tool_done`, `card`, `text_delta`, `meta`, `done`, `error`).
  - `run_copilot_agent(...) -> tuple[CopilotAskResponse, str | None, int | None]` (collecting stream events for synchronous `/ask`).
  - Endpoint `POST /api/v1/copilot/ask/stream` returning `text/event-stream`.

- [ ] **Step 1: Write failing tests in `retailpilot_ai/tests_api/test_copilot_v3_agent.py`**

```python
def test_agentic_loop_multi_step_tool_calls_sse_streaming_and_json_fallback(
    app, client, uploaded_store_headers_factory, monkeypatch
):
    # Configure mock LLM_API_KEY + mock OpenAI-compatible server:
    # Round 1 returns tool_call: compare_skus
    # Round 2 returns streamed SSE text chunks ("So sánh ", "2 mặt hàng...")
    # POST /api/v1/copilot/ask/stream returns text/event-stream containing:
    #   event: session, event: tool_start, event: tool_done, event: card (comparison_table),
    #   event: text_delta (multiple), event: meta (with message_id & follow_ups), event: done
    # Verify ChatMessage persisted with cards_json & answer text, and CopilotAuditLog recorded


def test_agentic_loop_handles_reversible_masking_malformed_args_and_max_rounds(
    app, client, uploaded_store_headers_factory, monkeypatch
):
    # 1. With ai_mask_cost=True, prompt "Nếu vốn 4tr5 thì nhập gì?":
    #    Assert mocked LLM request payload contains "[TIEN_1]" and NEVER "4tr5" or "4500000"
    #    Mock LLM calls simulate_scenario(budget_vnd="[TIEN_1]") -> verify Python ran MIP with 4_500_000
    # 2. Mock LLM returning invalid JSON args + unknown tool name + 6 consecutive tool calls -> stops at 5 rounds and synthesizes cleanly without 500
    # 3. Upstream returning application/json on stream=True call -> degrades cleanly to chunked text_delta


def test_rolling_session_summary_triggers_after_12_messages(
    app, client, db_session, uploaded_store_headers_factory, monkeypatch
):
    # Insert 12 prior ChatMessages on a session -> send 13th turn -> verify ChatSession.summary_text is populated (<= 800 chars)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest retailpilot_ai/tests_api/test_copilot_v3_agent.py -k "agentic_loop or rolling_session" -v`  
Expected: FAIL (`ImportError` / 404 on `/ask/stream`).

- [ ] **Step 3: Implement `copilot_agent.py` and wire `/ask/stream` & `/ask`**

1. Create `api/services/copilot_agent.py`:
   - Build system prompt dynamically from: user role, store & branch metadata, sync freshness & data coverage, `current_page`, validated `selected_sku`, `horizon_days`, `effective_budget`, active `StoreMemory` rules (Owner-only, sanitized inside `<store_preferences>`), and `session.summary_text`.
   - Enforce strict Vietnamese retail advisor persona, numeric grounding, `ask_clarification` on ambiguity, and concise synthesis when structured cards are present.
   - Multi-round loop (max 5 tool rounds):
     - Tool rounds call `_call_llm_non_stream` (supports OpenAI-compatible `/chat/completions` AND Gemini native `functionDeclarations`/`functionCall`).
     - Defensively parse `tool_calls` (handle malformed JSON args safely as `{}` + error message fed back to model; handle unknown/RBAC-denied tools cleanly).
     - When `mask_cost=True`, pass prompt & history through `MonetaryTokenizer.mask_text`, resolve tool arguments via `MonetaryTokenizer.resolve_args`, and redact DB financials in `llm_payload` while keeping real VND in `ui_cards` for authenticated Owner.
     - Yield `tool_start`, execute via `execute_copilot_tool_v3`, yield `tool_done` and each `card`. If `stop_loop` (from `ask_clarification`), break immediately.
   - Final synthesis round:
     - If streaming requested and no direct content already returned on last non-tool round, call `_stream_llm_final_answer` (`stream: true` on OpenAI-compatible; detects `Content-Type: text/event-stream` vs JSON fallback; streams clean `text_delta` chunks, scrubbing secrets & jargon).
     - Generate 2–3 contextual `follow_ups` based on executed tools & active context.
   - When `store.ai_cloud_enabled == False`, no `settings.llm_api_key`, or LLM raises error/timeout: fall back seamlessly to `copilot_service.ask_grocery_copilot` deterministic handler and emit equivalent SSE events (`tool_start` -> `tool_done` -> `card` -> `text_delta` -> `meta` -> `done`).
   - Update `ChatSession.summary_text` (≤ 800 chars) whenever session message count > 12 and `(count % 6 == 0 or not summary_text)` via compact factual digest.
2. In `api/routers/copilot.py`:
   - Add `POST /api/v1/copilot/ask/stream` (enforces auth, active subscription, rate limit, monthly quota, per-user session lookup/creation, optional `regenerate_from_message_id` trimming the last assistant turn, persists `ChatMessage` with `cards_json` + `CopilotAuditLog` after stream completes or on graceful abort).
   - Route `POST /api/v1/copilot/ask` through `run_copilot_agent` returning full backward-compatible `CopilotAskResponse` (plus `message_id` and `cards`), preserving legacy `src_copilot.call_llm_api` monkeypatch compatibility used by `test_orders_and_copilot.py`.

- [ ] **Step 4: Run tests to verify pass**

Run: `pytest retailpilot_ai/tests_api/test_copilot_v3_agent.py retailpilot_ai/tests_api/test_copilot_v2_chatbot.py retailpilot_ai/tests_api/test_orders_and_copilot.py -v`  
Expected: PASS.

---

### Task 6: Cloudflare Edge Worker SSE Streaming Upgrade (`cloudflare/worker.js`)

**Files:**
- Modify: `retailpilot_ai/cloudflare/worker.js:215-285`
- Create: `retailpilot_ai/web/src/__tests__/cloudflare-worker-stream.test.ts`

**Interfaces:**
- Produces: OpenAI-compatible SSE streaming (`Content-Type: text/event-stream`, chunks formatted as `data: {"id":...,"object":"chat.completion.chunk","choices":[{"index":0,"delta":{"content":"..."}}]}\n\n` terminated by `data: [DONE]\n\n`) on `POST /ai/v1/chat/completions` when `body.stream === true` and `body.tools` is empty.

- [ ] **Step 1: Write failing test in `retailpilot_ai/web/src/__tests__/cloudflare-worker-stream.test.ts`**

```ts
it("transforms Cloudflare Workers AI SSE chunks into OpenAI chat.completion.chunk SSE stream", async () => {
  // Mock env.AI.run returning a ReadableStream emitting:
  //   data: {"response":"Xin "}\n\n
  //   data: {"response":"chào"}\n\n
  //   data: [DONE]\n\n
  // Call worker.fetch(POST /ai/v1/chat/completions with {messages, stream: true})
  // Assert status 200, Content-Type includes text/event-stream
  // Assert parsed chunks contain delta.content "Xin ", "chào", and trailing "data: [DONE]"
});

it("keeps non-streaming JSON path when tools are passed even if stream is omitted", async () => {
  // Call worker.fetch with {messages, tools: [...]} -> assert application/json with choices[0].message.tool_calls
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `npm --prefix retailpilot_ai/web test -- cloudflare-worker-stream.test.ts`  
Expected: FAIL (worker returns `application/json` instead of `text/event-stream`).

- [ ] **Step 3: Implement SSE transform & streaming branch in `retailpilot_ai/cloudflare/worker.js`**

- Add pure helper `createWorkersAiToOpenAiSseStream(upstreamStream, model)` using `TransformStream` + `TextDecoder`/`TextEncoder` buffering incomplete SSE lines across chunks.
- In `POST /ai/v1/chat/completions`: when `body.stream === true && !(Array.isArray(body.tools) && body.tools.length > 0)`, call `env.AI.run(targetModel, { ...aiInput, stream: true }, { gateway: { id: gatewayId, skipCache: true } })`, increment KV telemetry via `ctx.waitUntil(...)`, and return `new Response(transformedStream, { status: 200, headers: { "Content-Type": "text/event-stream; charset=utf-8", "Cache-Control": "no-cache" } })`.

- [ ] **Step 4: Run test to verify pass**

Run: `npm --prefix retailpilot_ai/web test -- cloudflare-worker-stream.test.ts`  
Expected: PASS.

---

### Task 7: Frontend Shared Copilot State (`CopilotProvider`), SSE Consumer & Atomic `OrdersPage` Handoff

**Files:**
- Modify: `retailpilot_ai/web/src/components/copilot/types.ts`
- Modify: `retailpilot_ai/web/src/lib/workspace.tsx`
- Modify: `retailpilot_ai/web/src/pages/OrdersPage.tsx:668-820`
- Create: `retailpilot_ai/web/src/lib/copilot.tsx`
- Modify: `retailpilot_ai/web/src/App.tsx:99-111`
- Create: `retailpilot_ai/web/src/__tests__/copilot-v3.test.tsx`

**Interfaces:**
- Consumes: `/api/v1/copilot/ask/stream`, `/ask`, `/sessions`, `/memories`, `/messages/{id}/feedback`, `/actions/{uid}/confirm|cancel`, `/mentions` (Tasks 1, 4, 5).
- Produces:
  - `DraftPlanHandoff` (`{ budgetVnd: number; horizonDays: HorizonDays; itemOverrides: Record<string, number>; sourceNote?: string | null; nonce: string }`) in `WorkspaceContext`.
  - `CopilotProvider` & `useCopilot()` hook exposing: `sessions`, `activeSessionId`, `messages`, `memories`, `isStreaming`, `liveToolSteps`, `streamingText`, `liveCards`, `sendQuestion`, `stopStreaming`, `startNewConversation`, `selectSession`, `renameSession`, `togglePinSession`, `deleteSession`, `confirmProposal`, `cancelProposal`, `submitFeedback`, `editAndResend`, `regenerateLast`, `createMemory`, `updateMemory`, `deleteMemory`, `applyDraftHandoff`.

- [ ] **Step 1: Write failing tests in `retailpilot_ai/web/src/__tests__/copilot-v3.test.tsx`**

```tsx
it("OrdersPage consumes atomic draftPlanHandoff across horizon & budget changes without wiping manualOverrides and shows shock notice", async () => {
  // Set draftPlanHandoff { budgetVnd: 5_000_000, horizonDays: 14, itemOverrides: { MI01: 12 }, sourceNote: "Số lượng lấy từ kịch bản giả định (Giá nhập +5%), tính lại theo giá KiotViet hiện tại.", nonce: "h1" }
  // Render OrdersPage -> assert horizon switched to 14, budget 5.000.000, MI01 override preserved as 12 (not wiped!), and disclaimer banner visible
});

it("useCopilot streams SSE tool_start, tool_done, card, text_delta, meta events and falls back to /ask when /ask/stream is non-SSE", async () => {
  // Test 1: mock /ask/stream returning SSE ReadableStream -> assert live tool steps update in real time and final assistant message stores cards & messageId
  // Test 2: mock /ask/stream returning 404 and /ask returning JSON -> assert clean fallback succeeds
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `npm --prefix retailpilot_ai/web test -- copilot-v3.test.tsx`  
Expected: FAIL (`Cannot find module '../lib/copilot'` / missing `draftPlanHandoff`).

- [ ] **Step 3: Implement types, atomic `draftPlanHandoff`, and `CopilotProvider`**

1. Update `web/src/components/copilot/types.ts` with all v3 types (`CopilotCard`, `ComparisonTableData`, `ActionProposalData`, `ClarificationData`, `ZaloDraftData`, `StoreMemoryOut`, `MentionItem`, `CopilotStreamEvent`, `feedback`, `cards`, `messageId`).
2. Update `web/src/lib/workspace.tsx` to add `draftPlanHandoff: DraftPlanHandoff | null` and `setDraftPlanHandoff`.
3. Update `web/src/pages/OrdersPage.tsx`: add an atomic `useEffect` consuming `draftPlanHandoff` (updates `prevHorizonRef.current = handoff.horizonDays`, `setHorizonDays`, `setPresetMode("custom")`, `setCustomBudgetVnd`, `setBudgetInput`, `setManualOverrides(handoff.itemOverrides)`, `setHandoffSourceNote(handoff.sourceNote)`, then clears `draftPlanHandoff`) so the horizon-reset effect does NOT clear the handed-off `manualOverrides`; render a subtle amber info banner when `handoffSourceNote` is set.
4. Create `web/src/lib/copilot.tsx` implementing `CopilotProvider` + `useCopilot()` using `fetch` with `getAccessToken()` + `credentials: "include"` + `ReadableStream` SSE parser (`AbortController` stop support) and clean fallback to `apiRequest("/api/v1/copilot/ask")` when `/ask/stream` returns 404/405 or non-`text/event-stream`. On proposal confirmation success, automatically invalidate `["dashboard-summary"]`, `["inventory"]`, `["forecast"]`, `["orders-optimize"]`, `["orders-list"]`, `["pos-sync-config"]` and execute `applyDraftHandoff` + navigate when `action_type === "apply_order_draft"`.
5. Wrap `AppRoutes` with `<CopilotProvider>` inside `WorkspaceProvider` in `web/src/App.tsx`.

- [ ] **Step 4: Run tests to verify pass**

Run: `npm --prefix retailpilot_ai/web test -- copilot-v3.test.tsx orders-flow.test.tsx`  
Expected: PASS.

---

### Task 8: Rich Generative UI Cards, Safe Markdown Table Renderer & Smart `@mention` Composer

**Files:**
- Modify: `retailpilot_ai/web/src/components/copilot/ResponseRenderer.tsx`
- Create: `retailpilot_ai/web/src/components/copilot/CopilotComposer.tsx`
- Create: `retailpilot_ai/web/src/components/copilot/MessageList.tsx`
- Test: `retailpilot_ai/web/src/__tests__/copilot-v3.test.tsx`

**Interfaces:**
- Consumes: `useCopilot()` (Task 7), `CopilotCard` types (Task 7), `GET /api/v1/copilot/mentions` (Task 1).
- Produces:
  - Upgraded `ResponseRenderer` supporting multi-card `message.cards`, safe GFM Markdown tables in `TextAnswer`, `ComparisonTableCard`, `ActionProposalCard`, `ClarificationCard`, `ZaloDraftCard`, and shocked `BudgetSimulationCard` badge/handoff.
  - `CopilotComposer({ disabled, onSend, onStop, isStreaming, placeholder })` with `@mention` autocomplete.
  - `MessageList({ wideLayout? })` rendering active conversation, live real tool timeline (zero `setTimeout`), edit/resend, regenerate, persisted 👍/👎 feedback with optional reason box, and follow-up chips.

- [ ] **Step 1: Write failing tests in `retailpilot_ai/web/src/__tests__/copilot-v3.test.tsx`**

```tsx
it("TextAnswer renders GFM Markdown tables cleanly and escapes raw HTML script tags", () => {
  // Render TextAnswer with a Markdown table + "<script>alert(1)</script>"
  // Assert <table>, <th>, <td> rendered; assert document.querySelector("script") is null
});

it("ActionProposalCard confirms proposal, displays PO code, handles 409 drift with regenerate button, and disables double-click", async () => {
  // Render pending confirm_purchase_order proposal -> click Xác nhận -> button disables immediately -> shows "Đã xác nhận · PO-00012"
  // Render another proposal returning 409 -> shows "Dữ liệu vừa thay đổi" + "Tạo lại bản xem trước" button
});

it("CopilotComposer opens @mention popup from /mentions and inserts selected product into input", async () => {
  // Type "@mi" -> fetches /api/v1/copilot/mentions?q=mi -> click suggestion -> textarea contains product mention
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `npm --prefix retailpilot_ai/web test -- copilot-v3.test.tsx`  
Expected: FAIL.

- [ ] **Step 3: Implement Generative UI cards, `CopilotComposer`, and `MessageList`**

1. In `ResponseRenderer.tsx`:
   - Extend `TextAnswer` to parse GFM Markdown tables (`| col | col |` + separator `|---|---|`), numbered lists (`1. ...`), `*italic*`, `` `inline code` ``, and `**bold**` strictly via React nodes (never `dangerouslySetInnerHTML`).
   - Implement `ComparisonTableCard`, `ActionProposalCard` (diff/items preview, MOQ snap notes, over-budget amber badge, KiotViet non-push warning, Confirm/Cancel buttons with busy lock, persisted status badge, 409 drift regenerate CTA), `ClarificationCard` (1-click option buttons calling `onSelectClarification`), and `ZaloDraftCard` (formatted text + Copy button).
   - Update `BudgetSimulationCard`: display shock banner when `is_hypothetical_shock` is true, and hand off `draftPlanHandoff` (with `item_quantities` + `shock_summary` disclaimer) when clicked.
   - Update `ResponseRenderer` to render `message.cards` array (supporting multiple cards per turn) while staying 100% backward-compatible with legacy `message.responseType + message.data`.
2. Create `web/src/components/copilot/CopilotComposer.tsx`: auto-growing textarea (44px–120px), `@` trigger querying `/api/v1/copilot/mentions?q=` (debounced 150ms) with ArrowUp/ArrowDown/Enter/Escape keyboard support, and Send / Stop streaming toggle button.
3. Create `web/src/components/copilot/MessageList.tsx`: renders `WelcomeState` when empty, conversation turns, live SSE tool-execution status card driven strictly by `liveToolSteps` (zero `setTimeout`), streaming text cursor, edit & resend button on latest user message, regenerate button on latest assistant message, real 👍/👎 feedback buttons (opening a compact inline note box on 👎), and dynamic follow-up chips.

- [ ] **Step 4: Run tests to verify pass**

Run: `npm --prefix retailpilot_ai/web test -- copilot-v3.test.tsx account-and-copilot.test.tsx`  
Expected: PASS.

---

### Task 9: Dual UI Surface — Upgraded `CopilotDrawer` & Full-Screen `/app/copilot` (`CopilotPage`)

**Files:**
- Modify: `retailpilot_ai/web/src/components/copilot/ContextBar.tsx`
- Modify: `retailpilot_ai/web/src/components/CopilotDrawer.tsx`
- Create: `retailpilot_ai/web/src/pages/CopilotPage.tsx`
- Modify: `retailpilot_ai/web/src/App.tsx:78-92`
- Modify: `retailpilot_ai/web/src/components/AppShell.tsx` (preserve existing Copilot drawer trigger + clean entry)
- Test: `retailpilot_ai/web/src/__tests__/copilot-v3.test.tsx`

**Interfaces:**
- Consumes: `useCopilot()` (Task 7), `MessageList`, `CopilotComposer`, `ContextBar` (Task 8).
- Produces:
  - Route `/app/copilot` rendering `CopilotPage`.
  - Upgraded `CopilotDrawer` with Session History popover, *"Mở toàn màn hình"* navigation to `/app/copilot`, auto-hide on `/app/copilot`, and Owner opt-in disclosure popover in `ContextBar`.

- [ ] **Step 1: Write failing tests in `retailpilot_ai/web/src/__tests__/copilot-v3.test.tsx`**

```tsx
it("CopilotDrawer switches sessions via History popover, opens /app/copilot preserving messages, and auto-hides on /app/copilot", async () => {
  // Open drawer -> verify History button lists sessions -> click "Mở toàn màn hình" -> navigates to /app/copilot
  // Assert CopilotDrawer aside#copilot-drawer-slot is not rendered on /app/copilot while messages remain visible in CopilotPage
});

it("CopilotPage allows Owner to rename/pin/delete sessions and manage Store Memories, while hiding Memories tab for Staff", async () => {
  // Render /app/copilot as Owner -> switch to "Quy tắc cửa hàng" tab -> add memory -> assert POST /memories called and shown
  // Render /app/copilot as Staff -> assert "Quy tắc cửa hàng" tab is not rendered
});

it("ContextBar shows legacy AI opt-in popover with privacy disclosure before patching store", async () => {
  // Render ContextBar with aiCloudEnabled=false, isOwner=true -> click "Bật Trợ lý AI đầy đủ" -> disclosure popover appears -> confirm -> PATCH /api/v1/store {ai_cloud_enabled: true, ai_mask_cost: false}
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `npm --prefix retailpilot_ai/web test -- copilot-v3.test.tsx`  
Expected: FAIL.

- [ ] **Step 3: Implement `ContextBar` opt-in popover, refactored `CopilotDrawer`, and `CopilotPage`**

1. In `ContextBar.tsx`: add optional props `isOwner`, `memoryCount`, `onEnableFullAi`; when `!aiCloudEnabled && isOwner`, render **"Bật Trợ lý AI đầy đủ"** chip opening a small inline confirmation popover explicitly stating *"Bật AI đám mây và cho phép AI đọc số liệu tài chính để phân tích chính xác (bạn có thể bật lại 'Che giá vốn' bất cứ lúc nào trong Tài khoản)"* before invoking `onEnableFullAi`. Show active memory badge (`"{memoryCount} quy tắc"`) when `memoryCount > 0`.
2. In `CopilotDrawer.tsx`:
   - Return `null` if `!copilotOpen || location.pathname.startsWith("/app/copilot")`.
   - Consume `useCopilot()`, `MessageList`, and `CopilotComposer` (removing duplicated state and fake `setTimeout` ticker).
   - Add header buttons: **Lịch sử** (popover listing sessions with search, switch, delete) and **Toàn màn hình** (navigates to `/app/copilot` and closes drawer while keeping active session).
3. Create `web/src/pages/CopilotPage.tsx`:
   - Desktop 2-column layout (272px left sidebar + flexible main stage; mobile collapsible drawer sidebar):
     - Sidebar top switch: **Hội thoại** vs. **Quy tắc cửa hàng** (tab *Quy tắc cửa hàng* rendered ONLY for Owner).
     - **Hội thoại tab:** `+ Hội thoại mới`, search input, *Đã ghim* and *Gần đây* sections with inline rename, pin/unpin, and delete actions.
     - **Quy tắc cửa hàng tab (Owner):** list of `StoreMemory` rules with category badge, active toggle, add-rule form, and delete button.
     - **Main stage:** compact `ContextBar` strip + centered `MessageList` (`max-w-[820px]` prose, `max-w-[960px]` wide tables/charts) + `CopilotComposer`.
4. Register `<Route path="copilot" element={<CopilotPage />} />` in `web/src/App.tsx`.

- [ ] **Step 4: Run tests to verify pass**

Run: `npm --prefix retailpilot_ai/web test -- copilot-v3.test.tsx account-and-copilot.test.tsx auth-and-shell.test.tsx`  
Expected: PASS.

---

### Task 10: Full Regression Verification, Typecheck & Production Build Gate

**Files:**
- Verify untouched: `retailpilot_ai/src/`, `retailpilot_ai/app.py`
- Run full backend & frontend test suites and build

- [ ] **Step 1: Run complete backend pytest suite**

Run: `pytest retailpilot_ai/tests_api retailpilot_ai/tests -v`  
Expected: 100% PASS, 0 failures.

- [ ] **Step 2: Run frontend TypeScript check, full Vitest suite, and Vite production build**

Run: `npm --prefix retailpilot_ai/web run typecheck && npm --prefix retailpilot_ai/web test && npm --prefix retailpilot_ai/web run build`  
Expected: 0 TypeScript errors, 100% Vitest PASS, clean Vite bundle build.

- [ ] **Step 3: Verify Spec Global Constraints & live smoke check**

- Confirm zero changes inside `retailpilot_ai/src/` and `retailpilot_ai/app.py`.
- Confirm `api/db.py::init_db` runs cleanly against an existing SQLite DB (`retailpilot.db`) without data loss.
- Confirm Cloudflare Worker (`cloudflare/worker.js`) passes syntax & SSE transform unit tests and note deployment command (`wrangler deploy`) for enabling live edge token streaming.
