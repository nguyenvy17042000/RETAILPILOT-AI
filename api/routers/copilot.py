"""Grocery AI Copilot v3 endpoints: LLM-first agentic SSE streaming, HITL actions, sessions, memories, feedback, and owner audit logs."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import time
from typing import Any, Iterator

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.auth import (
    as_utc,
    get_app_settings,
    get_current_store,
    get_current_user,
    require_active_subscription,
)
from api.db import get_db
from api.models import (
    ChatMessage,
    ChatSession,
    CopilotActionProposal,
    CopilotAuditLog,
    Store,
    StoreMemory,
    Subscription,
    SubscriptionPlan,
    User,
    utcnow,
)
from api.routers.dashboard import _build_snapshot_dict, _load_active_snapshot_context
from api.schemas import (
    ChatMessageFeedbackRequest,
    ChatMessageOut,
    ChatSessionOut,
    ChatSessionUpdateRequest,
    CopilotActionConfirmResponse,
    CopilotActionOut,
    CopilotActionProposalOut,
    CopilotAskRequest,
    CopilotAskResponse,
    CopilotAuditLogOut,
    CopilotCardOut,
    CopilotCtaOut,
    CopilotMentionOut,
    CopilotSimulateBudgetRequest,
    CopilotSimulateBudgetResponse,
    CopilotToolStepOut,
    CopilotUsageOut,
    StoreMemoryCreateRequest,
    StoreMemoryOut,
    StoreMemoryUpdateRequest,
)
from api.services.copilot_actions import (
    cancel_action_proposal,
    confirm_action_proposal,
    hydrate_action_proposal_cards,
)
from api.services.copilot_agent import (
    run_copilot_agent,
    run_copilot_agent_stream,
    update_session_rolling_summary,
)
from api.services.copilot_rich import (
    build_data_scope_note,
    compute_budget_simulation_payload,
    load_store_pos_context,
)
from api.services.copilot_security import normalize_role, redact_output_secrets
from api.services.copilot_service import (
    _scale_default_budget,
    format_vnd_compact,
    parse_vietnamese_budget,
)
from api.services.copilot_tools import fold_vi
from api.services.engine_adapter import scale_horizon_items
from api.services.feature_flags import is_feature_enabled, resolve_effective_plan_code
from api.services.rate_limit import check_rate_limit, enforce_rate_limit

router = APIRouter(prefix="/copilot", tags=["copilot"])

MAX_ACTIVE_STORE_MEMORIES = 30


def _build_concise_session_title(question: str) -> str:
    """Create a clean, concise Vietnamese conversation title without awkward mid-word cutoffs."""
    cleaned = " ".join((question or "").strip().split())
    if not cleaned:
        return "Cuộc trò chuyện mới"
    folded = fold_vi(cleaned)
    parsed_budget = parse_vietnamese_budget(cleaned)
    if parsed_budget and parsed_budget >= 100_000 and any(
        kw in folded for kw in ("nhap", "von", "ngan sach", "chia von", "phuong an", "don")
    ):
        if parsed_budget >= 1_000_000:
            millions = parsed_budget / 1_000_000
            lbl = (
                f"{int(round(millions))} triệu"
                if abs(millions - round(millions)) < 0.01
                else f"{millions:.1f}".replace(".", ",") + " triệu"
            )
        else:
            lbl = format_vnd_compact(parsed_budget)
        return f"Phương án nhập hàng {lbl}"
    if len(cleaned) <= 56:
        return cleaned
    trimmed = cleaned[:56].rsplit(" ", 1)[0].rstrip(" ,.;:-")
    return f"{trimmed or cleaned[:54]}…"


def _to_message_out(
    row: ChatMessage,
    *,
    db: Session | None = None,
    store_id: int | None = None,
) -> ChatMessageOut:
    action_out: CopilotActionOut | None = None
    rich: dict[str, Any] = {}
    if isinstance(row.action_json, dict) and row.action_json:
        raw_rich = row.action_json.get("_rich")
        if isinstance(raw_rich, dict):
            rich = raw_rich
        if "budget_vnd" in row.action_json and "horizon_days" in row.action_json:
            try:
                action_out = CopilotActionOut.model_validate(
                    {k: v for k, v in row.action_json.items() if k != "_rich"}
                )
            except Exception:
                action_out = None

    actions_out: list[CopilotCtaOut] = []
    for raw_cta in rich.get("actions") or []:
        if isinstance(raw_cta, dict):
            try:
                actions_out.append(CopilotCtaOut.model_validate(raw_cta))
            except Exception:
                continue

    steps_out: list[CopilotToolStepOut] = []
    for raw_step in rich.get("tool_steps") or []:
        if isinstance(raw_step, dict):
            try:
                steps_out.append(CopilotToolStepOut.model_validate(raw_step))
            except Exception:
                continue

    resp_type = rich.get("response_type")
    if resp_type not in {
        "text",
        "product_insight",
        "budget_simulation",
        "revenue_chart",
        "product_ranking",
        "purchase_order",
    }:
        resp_type = "text"

    mode_val = rich.get("mode")
    if mode_val not in {"internal", "cloud_masked", "cloud_full"}:
        mode_val = "cloud_masked" if row.used_cloud_llm else "internal"

    raw_cards_list = [
        dict(c) for c in (getattr(row, "cards_json", None) or []) if isinstance(c, dict) and c.get("card_type")
    ]
    if db is not None and store_id is not None and raw_cards_list:
        raw_cards_list = hydrate_action_proposal_cards(db, store_id, raw_cards_list)

    cards_out: list[CopilotCardOut] = []
    for raw_card in raw_cards_list:
        if isinstance(raw_card, dict) and raw_card.get("card_type"):
            try:
                cards_out.append(CopilotCardOut.model_validate(raw_card))
            except Exception:
                continue

    feedback_raw = getattr(row, "feedback", None)
    feedback_val = feedback_raw if feedback_raw in {"up", "down"} else None

    return ChatMessageOut(
        id=row.id,
        session_id=row.session_id,
        role="user" if row.role == "user" else "assistant",
        content=row.content,
        intent=row.intent,
        tools_used=list(row.tools_used_json or []),
        highlights=list(row.highlights_json or []),
        action=action_out,
        used_cloud_llm=bool(row.used_cloud_llm),
        security_blocked=bool(row.security_blocked),
        feedback=feedback_val,
        feedback_note=getattr(row, "feedback_note", None),
        created_at=row.created_at,
        response_type=resp_type,
        mode=mode_val,
        masked_financials=bool(rich.get("masked_financials", True)),
        context=dict(rich.get("context") or {}),
        data=rich.get("data") if isinstance(rich.get("data"), dict) else None,
        cards=cards_out,
        actions=actions_out,
        follow_ups=[str(f) for f in (rich.get("follow_ups") or []) if str(f).strip()],
        tool_steps=steps_out,
        data_scope_note=rich.get("data_scope_note"),
    )


def _to_audit_out(row: CopilotAuditLog) -> CopilotAuditLogOut:
    safe_question = redact_output_secrets(row.question or "")
    return CopilotAuditLogOut(
        id=row.id,
        store_id=row.store_id,
        user_id=row.user_id,
        user_role=row.user_role,
        session_id=row.session_id,
        question=safe_question,
        intent=row.intent,
        tools_called=list(row.tools_called_json or []),
        decision=row.decision,
        denied_reason=row.denied_reason,
        used_cloud_llm=bool(row.used_cloud_llm),
        estimated_tokens=int(getattr(row, "estimated_tokens", 0) or 0),
        latency_ms=int(row.latency_ms or 0),
        created_at=row.created_at,
    )


def _compute_monthly_quota(
    db: Session,
    store_id: int,
    sub: Subscription | None,
    settings: Any,
) -> tuple[str, int, int, int, int, int, int, str, datetime | None, str]:
    now = utcnow()
    m_start = datetime(now.year, now.month, 1, tzinfo=timezone.utc)
    if now.month == 12:
        next_m_start = datetime(now.year + 1, 1, 1, tzinfo=timezone.utc)
    else:
        next_m_start = datetime(now.year, now.month + 1, 1, tzinfo=timezone.utc)
    month_label = f"{now.year:04d}-{now.month:02d}"
    plan_code = (sub.plan_code if sub is not None else "trial") or "trial"
    is_vip = plan_code == "vip"
    is_paid_plan = plan_code != "trial"
    plan_row = db.scalar(
        select(SubscriptionPlan).where(SubscriptionPlan.plan_code == plan_code)
    )
    custom_quota = getattr(sub, "custom_ai_quota_monthly", None) if sub is not None else None
    if custom_quota is not None:
        limit = max(0, int(custom_quota))
    elif plan_row is not None:
        limit = max(0, int(plan_row.ai_quota_monthly))
    elif is_vip:
        limit = 0
    elif plan_code in {"starter_monthly", "starter_yearly"}:
        limit = settings.copilot_monthly_quota_paid
    else:
        limit = settings.copilot_monthly_quota_trial
    is_unlimited = limit == 0
    # Paid & VIP plans reset every calendar month;
    # Trial quota (100 calls) applies across the entire 14-day trial period even across month-end.
    query = select(CopilotAuditLog).where(CopilotAuditLog.store_id == store_id)
    if is_paid_plan:
        query = query.where(CopilotAuditLog.created_at >= m_start)
    rows = db.scalars(query).all()
    # Count only valid answered turns ("allowed"); security-blocked, rate-limited, or error calls never consume quota.
    allowed_rows = [r for r in rows if r.decision == "allowed"]
    used = len(allowed_rows)
    cloud_calls = sum(1 for r in allowed_rows if r.used_cloud_llm)
    internal_calls = max(0, used - cloud_calls)
    blocked = sum(1 for r in rows if r.decision != "allowed")
    est_tokens = sum(int(getattr(r, "estimated_tokens", 0) or 0) for r in allowed_rows)
    if is_unlimited:
        period_end = next_m_start
        quota_rule_note = (
            "Cửa hàng đang sử dụng đặc quyền không giới hạn lượt hỏi Trợ lý AI. "
            "Số lượt thống kê theo từng tháng dương lịch."
        )
    elif is_paid_plan:
        period_end = next_m_start
        quota_rule_note = (
            "Áp dụng chung cho các lượt hỏi Trợ lý AI, làm mới vào ngày 1 hàng tháng. "
            "Các lượt bị chặn bảo mật hoặc lỗi hệ thống không bị trừ hạn mức."
        )
    else:
        period_end = as_utc(sub.trial_ends_at) if sub is not None else None
        quota_rule_note = (
            "Áp dụng chung cho các lượt hỏi Trợ lý AI trong suốt kỳ dùng thử 14 ngày. "
            "Các lượt bị chặn bảo mật hoặc lỗi hệ thống không bị trừ hạn mức."
        )
    return (
        month_label,
        used,
        int(limit),
        internal_calls,
        cloud_calls,
        blocked,
        est_tokens,
        plan_code,
        period_end,
        quota_rule_note,
    )


@router.get("/usage", response_model=CopilotUsageOut)
def get_copilot_usage(
    request: Request,
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> CopilotUsageOut:
    """Return this month's AI Copilot query usage and remaining quota for the store."""
    settings = get_app_settings(request)
    sub = db.scalar(select(Subscription).where(Subscription.store_id == store.id))
    (
        month_label,
        used,
        limit,
        internal_calls,
        cloud_calls,
        blocked,
        est_tokens,
        plan_code,
        period_end,
        quota_rule_note,
    ) = _compute_monthly_quota(db, store.id, sub, settings)
    llm_configured = bool((settings.llm_api_key or "").strip())
    model_label = "Trợ lý AI" if llm_configured else "Chế độ cơ bản"
    is_unlimited = limit == 0
    return CopilotUsageOut(
        month=month_label,
        used_this_month=used,
        monthly_limit=limit,
        remaining=0 if is_unlimited else max(0, limit - used),
        is_unlimited=is_unlimited,
        internal_calls=internal_calls,
        cloud_llm_calls=cloud_calls,
        blocked_count=blocked,
        estimated_tokens=est_tokens,
        plan_code=plan_code,
        period_end=period_end,
        quota_rule_note=quota_rule_note,
        llm_configured=llm_configured,
        llm_model_label=model_label,
    )


@router.get("/sessions", response_model=list[ChatSessionOut])
def list_copilot_sessions(
    user: User = Depends(get_current_user),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> list[ChatSessionOut]:
    """List persisted Copilot sessions strictly scoped to the authenticated user & store, pinned first."""
    rows = db.scalars(
        select(ChatSession)
        .where(ChatSession.store_id == store.id, ChatSession.user_id == user.id)
        .order_by(ChatSession.is_pinned.desc(), ChatSession.updated_at.desc(), ChatSession.id.desc())
        .limit(50)
    ).all()
    return [ChatSessionOut.model_validate(r) for r in rows]


@router.post("/sessions", response_model=ChatSessionOut, status_code=status.HTTP_201_CREATED)
def create_copilot_session(
    user: User = Depends(get_current_user),
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> ChatSessionOut:
    """Create a fresh empty multi-turn Copilot session for the authenticated user & store."""
    session = ChatSession(
        store_id=store.id,
        user_id=user.id,
        title="Cuộc trò chuyện mới",
        summary_text=None,
        is_pinned=False,
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return ChatSessionOut.model_validate(session)


@router.patch("/sessions/{session_id}", response_model=ChatSessionOut)
def update_copilot_session(
    session_id: int,
    payload: ChatSessionUpdateRequest,
    user: User = Depends(get_current_user),
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> ChatSessionOut:
    """Rename or pin/unpin a Copilot session belonging strictly to the authenticated user & store."""
    session = db.scalar(
        select(ChatSession).where(
            ChatSession.id == session_id,
            ChatSession.store_id == store.id,
            ChatSession.user_id == user.id,
        )
    )
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy cuộc trò chuyện này.",
        )
    if "title" in payload.model_fields_set and payload.title is not None:
        session.title = payload.title
    if "is_pinned" in payload.model_fields_set and payload.is_pinned is not None:
        session.is_pinned = payload.is_pinned
    session.updated_at = utcnow()
    db.add(session)
    db.commit()
    db.refresh(session)
    return ChatSessionOut.model_validate(session)


@router.get("/sessions/{session_id}/messages", response_model=list[ChatMessageOut])
def get_copilot_session_messages(
    session_id: int,
    user: User = Depends(get_current_user),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> list[ChatMessageOut]:
    """Return chronological messages for one user-owned Copilot session within the store."""
    session = db.scalar(
        select(ChatSession).where(
            ChatSession.id == session_id,
            ChatSession.store_id == store.id,
            ChatSession.user_id == user.id,
        )
    )
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy cuộc trò chuyện này.",
        )
    rows = db.scalars(
        select(ChatMessage)
        .where(
            ChatMessage.session_id == session.id,
            ChatMessage.store_id == store.id,
            ChatMessage.user_id == user.id,
        )
        .order_by(ChatMessage.id.asc())
    ).all()
    return [_to_message_out(r, db=db, store_id=store.id) for r in rows]


@router.delete("/sessions/{session_id}")
def delete_copilot_session(
    session_id: int,
    user: User = Depends(get_current_user),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Delete one user-owned Copilot session and its persisted messages."""
    session = db.scalar(
        select(ChatSession).where(
            ChatSession.id == session_id,
            ChatSession.store_id == store.id,
            ChatSession.user_id == user.id,
        )
    )
    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy cuộc trò chuyện này.",
        )
    db.delete(session)
    db.commit()
    return {"ok": True, "deleted_session_id": session_id}


@router.post("/messages/{message_id}/feedback", response_model=ChatMessageOut)
def submit_copilot_message_feedback(
    message_id: int,
    payload: ChatMessageFeedbackRequest,
    user: User = Depends(get_current_user),
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> ChatMessageOut:
    """Persist thumbs-up/down feedback on an assistant message inside the user's own session."""
    msg = db.scalar(
        select(ChatMessage)
        .join(ChatSession, ChatSession.id == ChatMessage.session_id)
        .where(
            ChatMessage.id == message_id,
            ChatMessage.store_id == store.id,
            ChatMessage.user_id == user.id,
            ChatSession.store_id == store.id,
            ChatSession.user_id == user.id,
        )
    )
    if msg is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy tin nhắn này.",
        )
    if msg.role != "assistant":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Chỉ có thể đánh giá câu trả lời của Trợ lý AI.",
        )
    msg.feedback = payload.feedback
    msg.feedback_note = payload.note if payload.feedback is not None else None
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return _to_message_out(msg, db=db, store_id=store.id)


def _require_memory_owner(user: User) -> None:
    if normalize_role(user.role) != "owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Chỉ chủ cửa hàng mới có quyền quản lý Quy tắc cửa hàng.",
        )


def _count_active_store_memories(db: Session, store_id: int) -> int:
    return int(
        db.scalar(
            select(func.count(StoreMemory.id)).where(
                StoreMemory.store_id == store_id,
                StoreMemory.is_active.is_(True),
            )
        )
        or 0
    )


@router.get("/memories", response_model=list[StoreMemoryOut])
def list_store_memories(
    user: User = Depends(get_current_user),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> list[StoreMemoryOut]:
    """Owner-only list of saved purchasing rules and operational preferences for the store."""
    _require_memory_owner(user)
    rows = db.scalars(
        select(StoreMemory)
        .where(StoreMemory.store_id == store.id)
        .order_by(StoreMemory.is_active.desc(), StoreMemory.updated_at.desc(), StoreMemory.id.desc())
    ).all()
    return [StoreMemoryOut.model_validate(r) for r in rows]


@router.post("/memories", response_model=StoreMemoryOut, status_code=status.HTTP_201_CREATED)
def create_store_memory(
    payload: StoreMemoryCreateRequest,
    user: User = Depends(get_current_user),
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> StoreMemoryOut:
    """Owner-only creation of a store memory rule (max 30 active memories per store)."""
    _require_memory_owner(user)
    if _count_active_store_memories(db, store.id) >= MAX_ACTIVE_STORE_MEMORIES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Cửa hàng đã đạt giới hạn tối đa {MAX_ACTIVE_STORE_MEMORIES} quy tắc đang bật. "
                "Vui lòng tắt hoặc xóa bớt quy tắc cũ trước khi thêm mới."
            ),
        )
    now = utcnow()
    row = StoreMemory(
        store_id=store.id,
        user_id=user.id,
        category=payload.category,
        content=payload.content,
        source=payload.source,
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return StoreMemoryOut.model_validate(row)


@router.patch("/memories/{memory_id}", response_model=StoreMemoryOut)
def update_store_memory(
    memory_id: int,
    payload: StoreMemoryUpdateRequest,
    user: User = Depends(get_current_user),
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> StoreMemoryOut:
    """Owner-only partial update of a store memory (content, category, or active status)."""
    _require_memory_owner(user)
    row = db.scalar(
        select(StoreMemory).where(
            StoreMemory.id == memory_id,
            StoreMemory.store_id == store.id,
        )
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy quy tắc cửa hàng này.",
        )
    if (
        "is_active" in payload.model_fields_set
        and payload.is_active is True
        and not row.is_active
        and _count_active_store_memories(db, store.id) >= MAX_ACTIVE_STORE_MEMORIES
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Cửa hàng đã đạt giới hạn tối đa {MAX_ACTIVE_STORE_MEMORIES} quy tắc đang bật. "
                "Vui lòng tắt hoặc xóa bớt quy tắc cũ trước khi bật lại."
            ),
        )
    if "category" in payload.model_fields_set and payload.category is not None:
        row.category = payload.category
    if "content" in payload.model_fields_set and payload.content is not None:
        row.content = payload.content
    if "is_active" in payload.model_fields_set and payload.is_active is not None:
        row.is_active = payload.is_active
    row.updated_at = utcnow()
    db.add(row)
    db.commit()
    db.refresh(row)
    return StoreMemoryOut.model_validate(row)


@router.delete("/memories/{memory_id}")
def delete_store_memory(
    memory_id: int,
    user: User = Depends(get_current_user),
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Owner-only permanent deletion of a store memory rule."""
    _require_memory_owner(user)
    row = db.scalar(
        select(StoreMemory).where(
            StoreMemory.id == memory_id,
            StoreMemory.store_id == store.id,
        )
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy quy tắc cửa hàng này.",
        )
    db.delete(row)
    db.commit()
    return {"ok": True, "deleted_memory_id": memory_id}


@router.get("/mentions", response_model=list[CopilotMentionOut])
def search_copilot_mentions(
    q: str = Query(default="", max_length=120),
    _user: User = Depends(get_current_user),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> list[CopilotMentionOut]:
    """Return up to 12 non-financial @mention suggestions (SKUs and suppliers) for the store."""
    snap, upload, sku_overrides = _load_active_snapshot_context(db, store)
    if snap is None:
        return []

    horizon = store.default_horizon_days if store.default_horizon_days in {7, 14, 30} else 7
    snapshot_dict = _build_snapshot_dict(snap, upload)
    _items, meta = scale_horizon_items(
        snapshot_dict,
        horizon_days=horizon,
        risk_level="expected",
        sku_overrides=sku_overrides,
    )
    if not meta:
        return []

    supplier_counts: dict[str, int] = {}
    for m in meta.values():
        sup = str(m.get("supplier") or "").strip()
        if sup:
            supplier_counts[sup] = supplier_counts.get(sup, 0) + 1

    q_fold = fold_vi(q)
    if not q_fold:
        sorted_skus = sorted(
            meta.items(),
            key=lambda kv: (
                float(kv[1]["days_of_cover"]) if kv[1].get("days_of_cover") is not None else 999.0,
                fold_vi(str(kv[1].get("product_name") or kv[0])),
            ),
        )
        sorted_sups = sorted(
            supplier_counts.items(),
            key=lambda kv: (-kv[1], fold_vi(kv[0])),
        )
        sku_mentions = [
            CopilotMentionOut(
                kind="sku",
                id=sku,
                label=str(m.get("product_name") or sku),
                sublabel=(
                    f"{sku} · {str(m.get('supplier') or '').strip()}"
                    if str(m.get("supplier") or "").strip()
                    else sku
                ),
            )
            for sku, m in sorted_skus
        ]
        sup_mentions = [
            CopilotMentionOut(
                kind="supplier",
                id=sup_name,
                label=sup_name,
                sublabel=f"Nhà cung cấp · {cnt} mặt hàng",
            )
            for sup_name, cnt in sorted_sups
        ]
        primary_skus = sku_mentions[:8]
        primary_sups = sup_mentions[: max(0, 12 - len(primary_skus))]
        combined = primary_skus + primary_sups
        if len(combined) < 12:
            combined.extend(sku_mentions[len(primary_skus) : len(primary_skus) + (12 - len(combined))])
        return combined[:12]

    tokens = [tok for tok in q_fold.split() if tok]
    scored: list[tuple[int, int, str, CopilotMentionOut]] = []

    for sup_name, cnt in supplier_counts.items():
        sup_f = fold_vi(sup_name)
        score = 0
        if sup_f.startswith(q_fold):
            score = 95
        elif q_fold in sup_f:
            score = 75
        elif tokens and all(tok in sup_f for tok in tokens):
            score = 55
        if score > 0:
            scored.append(
                (
                    score,
                    0,
                    sup_f,
                    CopilotMentionOut(
                        kind="supplier",
                        id=sup_name,
                        label=sup_name,
                        sublabel=f"Nhà cung cấp · {cnt} mặt hàng",
                    ),
                )
            )

    for sku, m in meta.items():
        product_name = str(m.get("product_name") or sku)
        supplier = str(m.get("supplier") or "").strip()
        sku_f = fold_vi(sku)
        name_f = fold_vi(product_name)
        sup_f = fold_vi(supplier)
        hay_core = f"{sku_f} {name_f}"
        hay_all = f"{hay_core} {sup_f}".strip()

        score = 0
        if sku_f == q_fold or name_f.startswith(q_fold):
            score = 100
        elif sku_f.startswith(q_fold):
            score = 90
        elif q_fold in name_f or q_fold in sku_f:
            score = 70
        elif tokens and all(tok in hay_core for tok in tokens):
            score = 50
        elif q_fold in hay_all or (tokens and all(tok in hay_all for tok in tokens)):
            score = 30

        if score > 0:
            scored.append(
                (
                    score,
                    1,
                    name_f,
                    CopilotMentionOut(
                        kind="sku",
                        id=sku,
                        label=product_name,
                        sublabel=f"{sku} · {supplier}" if supplier else sku,
                    ),
                )
            )

    scored.sort(key=lambda entry: (-entry[0], entry[1], entry[2]))
    return [entry[3] for entry in scored[:12]]


@router.get("/audit-logs", response_model=list[CopilotAuditLogOut])
def list_copilot_audit_logs(
    user: User = Depends(get_current_user),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> list[CopilotAuditLogOut]:
    """Owner-only security and tool-calling audit trail for the store."""
    if normalize_role(user.role) != "owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Chỉ chủ cửa hàng mới có quyền xem nhật ký bảo mật Trợ lý AI.",
        )
    rows = db.scalars(
        select(CopilotAuditLog)
        .where(CopilotAuditLog.store_id == store.id)
        .order_by(CopilotAuditLog.id.desc())
        .limit(50)
    ).all()
    return [_to_audit_out(r) for r in rows]


@router.post("/actions/{proposal_uid}/confirm", response_model=CopilotActionConfirmResponse)
def copilot_confirm_action_proposal(
    proposal_uid: str,
    request: Request,
    user: User = Depends(get_current_user),
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> CopilotActionConfirmResponse:
    """Atomically confirm and execute one Owner-owned pending CopilotActionProposal (zero chat quota)."""
    enforce_rate_limit(
        request,
        bucket="copilot_action_confirm",
        subject=f"store:{store.id}",
        limit=15,
        window_seconds=60,
        detail="Bạn xác nhận thao tác AI quá nhanh. Vui lòng thử lại sau ít giây.",
    )
    settings = get_app_settings(request)
    return confirm_action_proposal(db, store, user, proposal_uid, settings=settings)


@router.post("/actions/{proposal_uid}/cancel", response_model=CopilotActionProposalOut)
def copilot_cancel_action_proposal(
    proposal_uid: str,
    user: User = Depends(get_current_user),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> CopilotActionProposalOut:
    """Cancel one Owner-owned pending CopilotActionProposal (zero chat quota)."""
    return cancel_action_proposal(db, store, user, proposal_uid)


def _trim_messages_for_regenerate(
    db: Session,
    *,
    session: ChatSession,
    store_id: int,
    user_id: int,
    regenerate_from_message_id: int,
) -> None:
    target = db.scalar(
        select(ChatMessage).where(
            ChatMessage.id == regenerate_from_message_id,
            ChatMessage.session_id == session.id,
            ChatMessage.store_id == store_id,
            ChatMessage.user_id == user_id,
        )
    )
    if target is None:
        return

    cutoff_id = target.id
    if target.role == "assistant":
        prev_user = db.scalar(
            select(ChatMessage)
            .where(
                ChatMessage.session_id == session.id,
                ChatMessage.store_id == store_id,
                ChatMessage.user_id == user_id,
                ChatMessage.id < target.id,
                ChatMessage.role == "user",
            )
            .order_by(ChatMessage.id.desc())
            .limit(1)
        )
        if prev_user is not None:
            cutoff_id = prev_user.id

    to_delete = db.scalars(
        select(ChatMessage).where(
            ChatMessage.session_id == session.id,
            ChatMessage.store_id == store_id,
            ChatMessage.user_id == user_id,
            ChatMessage.id >= cutoff_id,
        )
    ).all()
    for row in to_delete:
        db.delete(row)
    db.flush()


def _prepare_copilot_turn(
    *,
    payload: CopilotAskRequest,
    request: Request,
    user: User,
    store: Store,
    sub: Subscription,
    db: Session,
    t0: float,
) -> tuple[Any, str, ChatSession, list[dict[str, str]], list[Any], dict[str, dict[str, Any]], dict[str, Any], dict[str, Any]]:
    settings = get_app_settings(request)
    user_role = normalize_role(user.role)

    # Layer 5: Per-store sliding-window rate limit
    decision = check_rate_limit(
        request,
        bucket="copilot_ask",
        subject=f"store:{store.id}",
        limit=settings.copilot_rate_limit_per_min,
        window_seconds=60,
    )
    if not decision.allowed:
        db.add(
            CopilotAuditLog(
                store_id=store.id,
                user_id=user.id,
                user_role=user_role,
                session_id=payload.session_id,
                question=payload.question,
                intent="security_refusal",
                tools_called_json=[],
                decision="rate_limited",
                denied_reason="rate_limit_exceeded",
                used_cloud_llm=False,
                estimated_tokens=0,
                token_source="none",
                latency_ms=int((time.perf_counter() - t0) * 1000),
                created_at=utcnow(),
            )
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Bạn đang gửi câu hỏi quá nhanh. Vui lòng đợi khoảng 1 phút rồi hỏi tiếp nhé.",
            headers=decision.to_headers(include_retry_after=True),
        )

    # Layer 5b: Per-store monthly AI quota guardrail
    _m_lbl, used_month, monthly_limit, _ic, _cc, _blk, _tok, _pc, _pe, _qr = _compute_monthly_quota(
        db, store.id, sub, settings
    )
    if monthly_limit > 0 and used_month >= monthly_limit:
        db.add(
            CopilotAuditLog(
                store_id=store.id,
                user_id=user.id,
                user_role=user_role,
                session_id=payload.session_id,
                question=payload.question,
                intent="security_refusal",
                tools_called_json=[],
                decision="quota_exceeded",
                denied_reason="monthly_quota_exceeded",
                used_cloud_llm=False,
                estimated_tokens=0,
                token_source="none",
                latency_ms=int((time.perf_counter() - t0) * 1000),
                created_at=utcnow(),
            )
        )
        db.commit()
        is_paid_plan = _pc != "trial"
        monthly_limit_fmt = f"{monthly_limit:,}".replace(",", ".")
        if is_paid_plan:
            quota_detail = (
                f"Cửa hàng đã dùng hết hạn mức {monthly_limit_fmt} lượt hỏi Trợ lý AI trong tháng này. "
                "Vui lòng chờ sang đầu tháng mới."
            )
        else:
            paid_plan_row = db.scalar(
                select(SubscriptionPlan).where(SubscriptionPlan.plan_code == "starter_monthly")
            )
            paid_limit = (
                max(0, int(paid_plan_row.ai_quota_monthly))
                if paid_plan_row is not None
                else int(settings.copilot_monthly_quota_paid)
            )
            paid_limit_fmt = f"{paid_limit:,}".replace(",", ".")
            upgrade_hint = (
                "Vui lòng nâng cấp gói để sử dụng không giới hạn lượt hỏi mỗi tháng."
                if paid_limit == 0
                else f"Vui lòng nâng cấp gói để có {paid_limit_fmt} lượt mỗi tháng."
            )
            quota_detail = (
                f"Cửa hàng đã dùng hết hạn mức {monthly_limit_fmt} lượt hỏi Trợ lý AI trong kỳ dùng thử 14 ngày. "
                f"{upgrade_hint}"
            )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=quota_detail,
        )

    # Resolve or create strictly tenant- & user-scoped ChatSession
    session: ChatSession | None = None
    if payload.session_id is not None:
        session = db.scalar(
            select(ChatSession).where(
                ChatSession.id == payload.session_id,
                ChatSession.store_id == store.id,
                ChatSession.user_id == user.id,
            )
        )
        if session is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Không tìm thấy cuộc trò chuyện thuộc tài khoản của bạn.",
            )
    else:
        title_preview = _build_concise_session_title(payload.question)
        session = ChatSession(
            store_id=store.id,
            user_id=user.id,
            title=title_preview,
            summary_text=None,
            is_pinned=False,
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        db.add(session)
        db.flush()

    if payload.regenerate_from_message_id is not None:
        _trim_messages_for_regenerate(
            db,
            session=session,
            store_id=store.id,
            user_id=user.id,
            regenerate_from_message_id=payload.regenerate_from_message_id,
        )

    prior_rows = db.scalars(
        select(ChatMessage)
        .where(
            ChatMessage.session_id == session.id,
            ChatMessage.store_id == store.id,
            ChatMessage.user_id == user.id,
        )
        .order_by(ChatMessage.id.desc())
        .limit(10)
    ).all()
    history = [
        {"role": r.role, "content": r.content}
        for r in reversed(prior_rows)
        if not r.security_blocked
    ]

    snap, upload, sku_overrides = _load_active_snapshot_context(db, store)
    snapshot_dict = _build_snapshot_dict(snap, upload)
    items, meta = scale_horizon_items(
        snapshot_dict,
        horizon_days=payload.horizon_days,
        risk_level="expected",
        sku_overrides=sku_overrides,
    )
    return settings, user_role, session, history, items, meta, snapshot_dict, sku_overrides


def _coerce_nonneg_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return None


def _persist_copilot_turn(
    *,
    db: Session,
    session: ChatSession,
    store: Store,
    user: User,
    user_role: str,
    question: str,
    meta_data: dict[str, Any],
    latency_ms: int,
) -> int:
    now = utcnow()
    if session.title == "Cuộc trò chuyện mới" and question.strip():
        session.title = _build_concise_session_title(question)
    session.updated_at = now

    action_dict = meta_data.get("action")
    persisted_action_envelope: dict[str, Any] = dict(action_dict) if isinstance(action_dict, dict) else {}
    persisted_action_envelope["_rich"] = {
        "response_type": meta_data.get("response_type") or "text",
        "mode": meta_data.get("mode") or "internal",
        "masked_financials": bool(meta_data.get("masked_financials", True)),
        "context": dict(meta_data.get("context") or {}),
        "data": meta_data.get("data") if isinstance(meta_data.get("data"), dict) else None,
        "actions": list(meta_data.get("actions") or []),
        "follow_ups": list(meta_data.get("follow_ups") or []),
        "tool_steps": list(meta_data.get("tool_steps") or []),
        "data_scope_note": meta_data.get("data_scope_note"),
    }

    answer_text = str(meta_data.get("answer_text") or "")
    intent = str(meta_data.get("intent") or "summary")
    tools_used = list(meta_data.get("tools_used") or [])
    highlights = list(meta_data.get("highlights") or [])
    cards_raw = [c for c in (meta_data.get("cards") or []) if isinstance(c, dict) and c.get("card_type")]
    used_cloud = bool(meta_data.get("used_cloud_llm", False))
    sec_blocked = bool(meta_data.get("security_blocked", False))
    denied_reason = meta_data.get("denied_reason")

    db.add(
        ChatMessage(
            session_id=session.id,
            store_id=store.id,
            user_id=user.id,
            role="user",
            content=question,
            intent=intent,
            tools_used_json=[],
            highlights_json=[],
            action_json=None,
            used_cloud_llm=False,
            security_blocked=sec_blocked,
            cards_json=[],
            created_at=now,
        )
    )
    assistant_msg = ChatMessage(
        session_id=session.id,
        store_id=store.id,
        user_id=user.id,
        role="assistant",
        content=answer_text,
        intent=intent,
        tools_used_json=tools_used,
        highlights_json=highlights,
        action_json=persisted_action_envelope,
        used_cloud_llm=used_cloud,
        security_blocked=sec_blocked,
        cards_json=cards_raw,
        created_at=now,
    )
    db.add(assistant_msg)
    db.flush()

    # Link any CopilotActionProposal created during this turn to assistant_msg.id
    proposal_uids = [
        str((c.get("data") or {}).get("proposal_uid") or "").strip()
        for c in cards_raw
        if c.get("card_type") == "action_proposal" and isinstance(c.get("data"), dict)
    ]
    proposal_uids = [u for u in proposal_uids if u]
    if proposal_uids:
        prop_rows = db.scalars(
            select(CopilotActionProposal).where(
                CopilotActionProposal.store_id == store.id,
                CopilotActionProposal.user_id == user.id,
                CopilotActionProposal.proposal_uid.in_(proposal_uids),
            )
        ).all()
        for pr in prop_rows:
            if pr.message_id is None:
                pr.message_id = assistant_msg.id

    update_session_rolling_summary(db, session)

    prompt_toks = _coerce_nonneg_int(meta_data.get("prompt_tokens")) or 0
    completion_toks = _coerce_nonneg_int(meta_data.get("completion_tokens")) or 0
    tok_source = str(meta_data.get("token_source") or "").strip().lower()
    raw_model_name = str(meta_data.get("model_name") or "").strip()[:128]
    model_name = raw_model_name or None

    if prompt_toks + completion_toks > 0:
        tok_source = "actual"
        est_tokens = prompt_toks + completion_toks
        stored_prompt_tokens: int | None = prompt_toks
        stored_completion_tokens: int | None = completion_toks
    elif used_cloud:
        tok_source = "estimated"
        est_tokens = max(1, (len(question) + len(answer_text)) // 3)
        stored_prompt_tokens = None
        stored_completion_tokens = None
    else:
        tok_source = "none"
        est_tokens = 0
        stored_prompt_tokens = None
        stored_completion_tokens = None

    db.add(
        CopilotAuditLog(
            store_id=store.id,
            user_id=user.id,
            user_role=user_role,
            session_id=session.id,
            question=question,
            intent=intent,
            tools_called_json=tools_used,
            decision="denied" if sec_blocked else "allowed",
            denied_reason=denied_reason,
            used_cloud_llm=used_cloud,
            estimated_tokens=est_tokens,
            prompt_tokens=stored_prompt_tokens,
            completion_tokens=stored_completion_tokens,
            token_source=tok_source,
            model_name=model_name,
            latency_ms=latency_ms,
            created_at=now,
        )
    )
    db.commit()
    return int(assistant_msg.id)


def _format_sse_frame(event_name: str, data: dict[str, Any]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/ask/stream")
def copilot_ask_stream(
    payload: CopilotAskRequest,
    request: Request,
    user: User = Depends(get_current_user),
    store: Store = Depends(get_current_store),
    sub: Subscription = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """True SSE streaming Agentic Copilot endpoint emitting live tool steps, cards, and text tokens."""
    from api.services.public_sandbox import is_public_sandbox_user

    if is_public_sandbox_user(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Chế độ xem thử chỉ hỗ trợ các câu hỏi gợi ý sẵn. Tạo tài khoản miễn phí 14 ngày để trò chuyện tự do với Trợ lý AI.",
            headers={"X-Error-Code": "DEMO_READONLY"},
        )
    t0 = time.perf_counter()
    settings, user_role, session, history, items, meta, snapshot_dict, sku_overrides = _prepare_copilot_turn(
        payload=payload,
        request=request,
        user=user,
        store=store,
        sub=sub,
        db=db,
        t0=t0,
    )
    # Commit newly created session / trimmed messages before streaming starts
    db.commit()

    def _event_generator() -> Iterator[str]:
        accumulated_text: list[str] = []
        accumulated_cards: list[dict[str, Any]] = []
        partial_telemetry: dict[str, Any] = {}
        persisted = False
        try:
            for evt in run_copilot_agent_stream(
                db=db,
                store=store,
                user=user,
                settings=settings,
                session_id=session.id,
                session_title=session.title,
                session_summary=session.summary_text,
                items=items,
                meta=meta,
                snapshot_dict=snapshot_dict,
                sku_overrides=sku_overrides,
                question=payload.question,
                horizon_days=payload.horizon_days,
                current_budget_vnd=payload.current_budget_vnd,
                history=history,
                current_page=payload.current_page,
                selected_sku=payload.selected_sku,
                mentioned_skus=payload.mentioned_skus,
                stream_tokens=True,
            ):
                evt_name = str(evt.get("event") or "message")
                evt_data = evt.get("data") if isinstance(evt.get("data"), dict) else {}
                for tel_key in ("prompt_tokens", "completion_tokens", "token_source", "model_name"):
                    if evt_data.get(tel_key) is not None:
                        partial_telemetry[tel_key] = evt_data.get(tel_key)

                if evt_name == "text_delta":
                    accumulated_text.append(str(evt_data.get("delta") or ""))
                elif evt_name == "card":
                    accumulated_cards.append(evt_data)
                elif evt_name == "meta":
                    latency_ms = int((time.perf_counter() - t0) * 1000)
                    meta_payload = {
                        **evt_data,
                        "prompt_tokens": evt_data.get(
                            "prompt_tokens", partial_telemetry.get("prompt_tokens")
                        ),
                        "completion_tokens": evt_data.get(
                            "completion_tokens", partial_telemetry.get("completion_tokens")
                        ),
                        "token_source": evt_data.get(
                            "token_source", partial_telemetry.get("token_source")
                        ),
                        "model_name": evt_data.get(
                            "model_name", partial_telemetry.get("model_name")
                        ),
                    }
                    msg_id = _persist_copilot_turn(
                        db=db,
                        session=session,
                        store=store,
                        user=user,
                        user_role=user_role,
                        question=payload.question,
                        meta_data=meta_payload,
                        latency_ms=latency_ms,
                    )
                    persisted = True
                    evt_data = {**evt_data, "message_id": msg_id}

                yield _format_sse_frame(evt_name, evt_data)
        except GeneratorExit:
            # Client aborted mid-stream: persist partial valid text cleanly if non-empty
            partial = "".join(accumulated_text).strip()
            if not persisted and (partial or accumulated_cards):
                try:
                    cloud_allowed = bool(
                        store.ai_cloud_enabled
                        and (settings.llm_api_key or "").strip()
                        and is_feature_enabled(
                            db,
                            "ai_cloud_copilot",
                            store_id=store.id,
                            plan_code=resolve_effective_plan_code(sub),
                        )
                    )
                    _persist_copilot_turn(
                        db=db,
                        session=session,
                        store=store,
                        user=user,
                        user_role=user_role,
                        question=payload.question,
                        meta_data={
                            "intent": "summary",
                            "answer_text": partial or "Đã dừng phản hồi theo yêu cầu của bạn.",
                            "cards": accumulated_cards,
                            "used_cloud_llm": cloud_allowed,
                            "security_blocked": False,
                            "mode": (
                                ("cloud_masked" if store.ai_mask_cost else "cloud_full")
                                if cloud_allowed
                                else "internal"
                            ),
                            "masked_financials": bool(store.ai_mask_cost) or user_role != "owner",
                            **partial_telemetry,
                        },
                        latency_ms=int((time.perf_counter() - t0) * 1000),
                    )
                except Exception:
                    db.rollback()
            raise
        except Exception:
            yield _format_sse_frame(
                "error",
                {
                    "detail": "Hiện chưa kết nối được với Trợ lý AI. Vui lòng thử lại sau ít giây.",
                    "retryable": True,
                },
            )
            yield _format_sse_frame("done", {"ok": False})

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/ask", response_model=CopilotAskResponse)
def copilot_ask(
    payload: CopilotAskRequest,
    request: Request,
    user: User = Depends(get_current_user),
    store: Store = Depends(get_current_store),
    sub: Subscription = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> CopilotAskResponse:
    """Answer store questions using the Agentic Copilot v3 orchestrator (JSON backward-compatible)."""
    from api.services.public_sandbox import is_public_sandbox_user

    if is_public_sandbox_user(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Chế độ xem thử chỉ hỗ trợ các câu hỏi gợi ý sẵn. Tạo tài khoản miễn phí 14 ngày để trò chuyện tự do với Trợ lý AI.",
            headers={"X-Error-Code": "DEMO_READONLY"},
        )
    t0 = time.perf_counter()
    settings, user_role, session, history, items, meta, snapshot_dict, sku_overrides = _prepare_copilot_turn(
        payload=payload,
        request=request,
        user=user,
        store=store,
        sub=sub,
        db=db,
        t0=t0,
    )

    response, denied_reason = run_copilot_agent(
        db=db,
        store=store,
        user=user,
        settings=settings,
        session_id=session.id,
        session_title=session.title,
        session_summary=session.summary_text,
        items=items,
        meta=meta,
        snapshot_dict=snapshot_dict,
        sku_overrides=sku_overrides,
        question=payload.question,
        horizon_days=payload.horizon_days,
        current_budget_vnd=payload.current_budget_vnd,
        history=history,
        current_page=payload.current_page,
        selected_sku=payload.selected_sku,
        mentioned_skus=payload.mentioned_skus,
    )

    latency_ms = int((time.perf_counter() - t0) * 1000)
    msg_id = _persist_copilot_turn(
        db=db,
        session=session,
        store=store,
        user=user,
        user_role=user_role,
        question=payload.question,
        meta_data={
            "intent": response.intent,
            "answer_text": response.answer_text,
            "highlights": list(response.highlights),
            "action": response.action.model_dump() if response.action else None,
            "used_cloud_llm": response.used_cloud_llm,
            "tools_used": list(response.tools_used),
            "security_blocked": response.security_blocked,
            "denied_reason": denied_reason,
            "response_type": response.response_type,
            "mode": response.mode,
            "masked_financials": response.masked_financials,
            "context": dict(response.context),
            "data": response.data,
            "cards": [c.model_dump() for c in response.cards],
            "actions": [a.model_dump() for a in response.actions],
            "follow_ups": list(response.follow_ups),
            "tool_steps": [s.model_dump() for s in response.tool_steps],
            "data_scope_note": response.data_scope_note,
            "prompt_tokens": getattr(response, "prompt_tokens", None),
            "completion_tokens": getattr(response, "completion_tokens", None),
            "token_source": getattr(response, "token_source", None),
            "model_name": getattr(response, "model_name", None),
        },
        latency_ms=latency_ms,
    )
    response.message_id = msg_id
    return response


@router.post("/simulate-budget", response_model=CopilotSimulateBudgetResponse)
def copilot_simulate_budget(
    payload: CopilotSimulateBudgetRequest,
    request: Request,
    user: User = Depends(get_current_user),
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> CopilotSimulateBudgetResponse:
    """Run real read-only OR-Tools MIP budget simulation for interactive What-if switching in Copilot."""
    enforce_rate_limit(
        request,
        bucket="copilot_simulate_budget",
        subject=f"store:{store.id}",
        limit=20,
        window_seconds=60,
        detail="Bạn đang mô phỏng ngân sách quá nhanh. Vui lòng đợi ít giây rồi thử lại.",
    )
    user_role = normalize_role(user.role)
    can_fin = user_role == "owner"
    snap, upload, sku_overrides = _load_active_snapshot_context(db, store)
    snapshot_dict = _build_snapshot_dict(snap, upload)
    items, meta = scale_horizon_items(
        snapshot_dict,
        horizon_days=payload.horizon_days,
        risk_level="expected",
        sku_overrides=sku_overrides,
    )
    pos_ctx = load_store_pos_context(db, store)
    data_scope_note = build_data_scope_note(pos_ctx, len(meta))
    store_default_scaled = _scale_default_budget(store.default_budget_vnd, payload.horizon_days)
    sim_data, action, actions, _res = compute_budget_simulation_payload(
        items=items,
        meta=meta,
        horizon_days=payload.horizon_days,
        budget_vnd=int(round(payload.budget_vnd)),
        store_default_budget=store_default_scaled,
        can_view_financials=can_fin,
    )
    return CopilotSimulateBudgetResponse(
        data=sim_data,
        action=action,
        actions=actions,
        data_scope_note=data_scope_note,
    )


@router.post("/public-demo-ask")
def copilot_public_demo_ask(
    payload: CopilotAskRequest,
    request: Request,
    user: User = Depends(get_current_user),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Zero-LLM, zero-DB-write deterministic Copilot answers for curated public sandbox demo prompts."""
    from api.services.public_sandbox import (
        build_public_sandbox_copilot_reply,
        is_public_sandbox_user,
    )
    from api.services.rate_limit import extract_client_ip

    if not is_public_sandbox_user(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Endpoint này chỉ dành cho phiên xem thử cửa hàng mẫu.",
        )
    enforce_rate_limit(
        request,
        bucket="sandbox_copilot_ask",
        subject=extract_client_ip(request),
        limit=15,
        window_seconds=60,
        detail="Bạn đang hỏi Trợ lý AI trong chế độ xem thử quá nhanh. Vui lòng đợi ít giây.",
    )
    return build_public_sandbox_copilot_reply(
        db=db,
        store=store,
        question=payload.question,
        horizon_days=payload.horizon_days,
        budget_vnd=float(payload.current_budget_vnd or store.default_budget_vnd or 6_000_000),
    )
