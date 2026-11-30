"""SQLAlchemy 2.0 ORM models for multi-tenant RetailPilot AI SaaS persistence."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from api.db import Base, TZDateTime


def utcnow() -> datetime:
    """Return current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class User(Base):
    """Registered store owner or staff account."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    identifier: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="owner", nullable=False)
    store_id: Mapped[int | None] = mapped_column(Integer, index=True, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    token_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    email_verified_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    avatar_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    failed_login_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, nullable=False)

    stores: Mapped[list["Store"]] = relationship(
        back_populates="owner", cascade="all, delete-orphan"
    )


class Store(Base):
    """Single-branch tenant store workspace owned by a user."""

    __tablename__ = "stores"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    business_type: Mapped[str] = mapped_column(String(64), default="grocery", nullable=False)
    pos_source: Mapped[str] = mapped_column(String(64), default="standard", nullable=False)
    default_budget_vnd: Mapped[int] = mapped_column(BigInteger, default=6_000_000, nullable=False)
    default_horizon_days: Mapped[int] = mapped_column(Integer, default=7, nullable=False)
    column_mappings_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    ai_cloud_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    ai_mask_cost: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    morning_digest_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    morning_digest_hour_vn: Mapped[int] = mapped_column(Integer, default=7, nullable=False)
    morning_digest_last_sent_date: Mapped[str | None] = mapped_column(String(16), nullable=True)
    active_upload_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    dataset_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_demo_mode: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    onboarding_dismissed_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, nullable=False)

    owner: Mapped["User"] = relationship(back_populates="stores")
    subscription: Mapped["Subscription | None"] = relationship(
        back_populates="store", uselist=False, cascade="all, delete-orphan"
    )
    sku_overrides: Mapped[list["StoreSkuOverride"]] = relationship(
        back_populates="store", cascade="all, delete-orphan"
    )
    uploads: Mapped[list["DatasetUpload"]] = relationship(
        back_populates="store", cascade="all, delete-orphan"
    )
    snapshots: Mapped[list["AnalysisSnapshot"]] = relationship(
        back_populates="store", cascade="all, delete-orphan"
    )
    purchase_orders: Mapped[list["PurchaseOrder"]] = relationship(
        back_populates="store", cascade="all, delete-orphan"
    )
    chat_sessions: Mapped[list["ChatSession"]] = relationship(
        back_populates="store", cascade="all, delete-orphan"
    )
    copilot_audit_logs: Mapped[list["CopilotAuditLog"]] = relationship(
        back_populates="store", cascade="all, delete-orphan"
    )
    payment_transactions: Mapped[list["PaymentTransaction"]] = relationship(
        back_populates="store", cascade="all, delete-orphan"
    )
    payment_orders: Mapped[list["PaymentOrder"]] = relationship(
        back_populates="store", cascade="all, delete-orphan"
    )
    refund_requests: Mapped[list["RefundRequest"]] = relationship(
        back_populates="store", cascade="all, delete-orphan"
    )
    pos_connection: Mapped["PosConnection | None"] = relationship(
        back_populates="store", uselist=False, cascade="all, delete-orphan"
    )
    memories: Mapped[list["StoreMemory"]] = relationship(
        back_populates="store", cascade="all, delete-orphan"
    )
    action_proposals: Mapped[list["CopilotActionProposal"]] = relationship(
        back_populates="store", cascade="all, delete-orphan"
    )
    support_tickets: Mapped[list["SupportTicket"]] = relationship(
        back_populates="store", cascade="all, delete-orphan"
    )


class StoreSkuOverride(Base):
    """Per-store SKU supplier, cost, pack size, and MOQ overrides."""

    __tablename__ = "store_sku_overrides"
    __table_args__ = (UniqueConstraint("store_id", "sku", name="uq_store_sku_override"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    store_id: Mapped[int] = mapped_column(
        ForeignKey("stores.id", ondelete="CASCADE"), index=True, nullable=False
    )
    sku: Mapped[str] = mapped_column(String(128), nullable=False)
    supplier_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    purchase_unit_cost: Mapped[float | None] = mapped_column(Float, nullable=True)
    pack_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    minimum_order_qty: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        TZDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    store: Mapped["Store"] = relationship(back_populates="sku_overrides")


class Subscription(Base):
    """Store trial and paid subscription record."""

    __tablename__ = "subscriptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    store_id: Mapped[int] = mapped_column(
        ForeignKey("stores.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )
    plan_code: Mapped[str] = mapped_column(String(64), default="trial", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="trialing", nullable=False)
    is_lifetime: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    custom_ai_quota_monthly: Mapped[int | None] = mapped_column(Integer, nullable=True)
    admin_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    trial_started_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    activation_deadline_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    trial_ends_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    current_period_end: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    upgrade_request_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    upgrade_requested_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    upgrade_rejected_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    upgrade_rejected_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        TZDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    store: Mapped["Store"] = relationship(back_populates="subscription")


class DatasetUpload(Base):
    """Uploaded or POS-synced dataset metadata and validation state."""

    __tablename__ = "dataset_uploads"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    store_id: Mapped[int] = mapped_column(
        ForeignKey("stores.id", ondelete="CASCADE"), index=True, nullable=False
    )
    pos_source: Mapped[str] = mapped_column(String(64), default="standard", nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="ready", nullable=False)
    data_sha256: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    filenames_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    storage_dir: Mapped[str] = mapped_column(Text, default="", nullable=False)
    has_terms_file: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    inventory_confirmed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    purchase_terms_confirmed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reconciliation_issues_json: Mapped[list[Any]] = mapped_column(
        JSON, default=list, nullable=False
    )
    warnings_json: Mapped[list[Any]] = mapped_column(JSON, default=list, nullable=False)
    import_mode: Mapped[str] = mapped_column(String(32), default="replace_all", nullable=False)
    import_summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    branch: Mapped[str | None] = mapped_column(String(255), nullable=True)
    stock_date: Mapped[str | None] = mapped_column(String(64), nullable=True)
    update_scope: Mapped[str] = mapped_column(String(32), default="all", nullable=False)
    sales_coverage_start: Mapped[str | None] = mapped_column(String(32), nullable=True)
    sales_coverage_end: Mapped[str | None] = mapped_column(String(32), nullable=True)
    coverage_status: Mapped[str] = mapped_column(String(32), default="insufficient", nullable=False)
    readiness_status: Mapped[str] = mapped_column(String(32), default="insufficient", nullable=False)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, nullable=False)

    store: Mapped["Store"] = relationship(back_populates="uploads")


class AnalysisSnapshot(Base):
    """Cached core engine analytics and forecast output per dataset upload."""

    __tablename__ = "analysis_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    store_id: Mapped[int] = mapped_column(
        ForeignKey("stores.id", ondelete="CASCADE"), index=True, nullable=False
    )
    upload_id: Mapped[int] = mapped_column(
        ForeignKey("dataset_uploads.id", ondelete="CASCADE"), index=True, nullable=False
    )
    overview_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    sku_summary_json: Mapped[list[Any]] = mapped_column(JSON, default=list, nullable=False)
    forecast_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    stock_and_terms_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    short_history_fallback: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, nullable=False)

    store: Mapped["Store"] = relationship(back_populates="snapshots")


class PurchaseOrder(Base):
    """Confirmed purchase order with supplier grouping, audit payload, and goods receipt tracking."""

    __tablename__ = "purchase_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    store_id: Mapped[int] = mapped_column(
        ForeignKey("stores.id", ondelete="CASCADE"), index=True, nullable=False
    )
    upload_id: Mapped[int | None] = mapped_column(
        ForeignKey("dataset_uploads.id", ondelete="SET NULL"), index=True, nullable=True
    )
    status: Mapped[str] = mapped_column(String(32), default="confirmed", nullable=False)
    horizon_days: Mapped[int] = mapped_column(Integer, default=7, nullable=False)
    budget_vnd: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    total_cost_vnd: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    item_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    approval_stamp: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    supplier_groups_json: Mapped[list[Any]] = mapped_column(JSON, default=list, nullable=False)
    items_json: Mapped[list[Any]] = mapped_column(JSON, default=list, nullable=False)
    audit_payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    received_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    received_items_json: Mapped[list[Any]] = mapped_column(JSON, default=list, nullable=False)
    receipt_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    kiotviet_po_sync_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, nullable=False)

    store: Mapped["Store"] = relationship(back_populates="purchase_orders")


class ChatSession(Base):
    """Multi-turn Copilot conversation session scoped strictly to a tenant store."""

    __tablename__ = "chat_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    store_id: Mapped[int] = mapped_column(
        ForeignKey("stores.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    title: Mapped[str] = mapped_column(String(255), default="Cuộc trò chuyện mới", nullable=False)
    summary_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_pinned: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        TZDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    store: Mapped["Store"] = relationship(back_populates="chat_sessions")
    messages: Mapped[list["ChatMessage"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="ChatMessage.id.asc()",
    )


class ChatMessage(Base):
    """Individual user or assistant turn persisted inside a ChatSession."""

    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(
        ForeignKey("chat_sessions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    store_id: Mapped[int] = mapped_column(
        ForeignKey("stores.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # "user" | "assistant"
    content: Mapped[str] = mapped_column(Text, nullable=False)
    intent: Mapped[str | None] = mapped_column(String(64), nullable=True)
    tools_used_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    highlights_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    action_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    used_cloud_llm: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    security_blocked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    feedback: Mapped[str | None] = mapped_column(String(16), nullable=True)
    feedback_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    cards_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, nullable=False)

    session: Mapped["ChatSession"] = relationship(back_populates="messages")


class StoreMemory(Base):
    """Owner-curated store purchasing rules and operational preferences for Copilot v3."""

    __tablename__ = "store_memories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    store_id: Mapped[int] = mapped_column(
        ForeignKey("stores.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    category: Mapped[str] = mapped_column(String(32), default="purchasing_rule", nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(16), default="user", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        TZDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    store: Mapped["Store"] = relationship(back_populates="memories")


class CopilotActionProposal(Base):
    """Human-in-the-Loop persisted action proposal awaiting explicit Owner confirmation."""

    __tablename__ = "copilot_action_proposals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    proposal_uid: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    store_id: Mapped[int] = mapped_column(
        ForeignKey("stores.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    session_id: Mapped[int | None] = mapped_column(
        ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=True
    )
    message_id: Mapped[int | None] = mapped_column(
        ForeignKey("chat_messages.id", ondelete="SET NULL"), nullable=True
    )
    action_type: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    preview_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False)
    result_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, nullable=False)

    store: Mapped["Store"] = relationship(back_populates="action_proposals")


class CopilotAuditLog(Base):
    """Security, quota, and tool-usage audit log for every Copilot query."""

    __tablename__ = "copilot_audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    store_id: Mapped[int] = mapped_column(
        ForeignKey("stores.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_role: Mapped[str] = mapped_column(String(32), default="owner", nullable=False)
    session_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    intent: Mapped[str] = mapped_column(String(64), default="summary", nullable=False)
    tools_called_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    decision: Mapped[str] = mapped_column(String(32), default="allowed", nullable=False)
    denied_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    used_cloud_llm: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    estimated_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    completion_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    token_source: Mapped[str] = mapped_column(String(16), default="none", nullable=False)
    model_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, nullable=False)

    store: Mapped["Store"] = relationship(back_populates="copilot_audit_logs")


class PasswordResetToken(Base):
    """Single-use hashed password reset token with short TTL."""

    __tablename__ = "password_reset_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    code_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    requested_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, nullable=False)


class PaymentTransaction(Base):
    """Idempotent VietQR bank transfer webhook record for automatic subscription activation."""

    __tablename__ = "payment_transactions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    store_id: Mapped[int | None] = mapped_column(
        ForeignKey("stores.id", ondelete="SET NULL"), index=True, nullable=True
    )
    provider: Mapped[str] = mapped_column(String(32), default="sepay", nullable=False)
    external_tx_id: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    amount_vnd: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    transfer_content: Mapped[str] = mapped_column(Text, default="", nullable=False)
    plan_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="applied", nullable=False)
    payment_order_id: Mapped[int | None] = mapped_column(Integer, index=True, nullable=True)
    receipt_number: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    period_start: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    period_end: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    raw_payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, nullable=False)

    store: Mapped["Store | None"] = relationship(back_populates="payment_transactions")


class SubscriptionPlan(Base):
    """Single-source commercial subscription plan catalog."""

    __tablename__ = "subscription_plans"

    plan_code: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    price_vnd: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    billing_cycle: Mapped[str] = mapped_column(String(32), nullable=False)
    period_days: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    ai_quota_monthly: Mapped[int] = mapped_column(Integer, default=1000, nullable=False)
    features_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    is_public: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_custom_price: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        TZDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )


class PaymentOrder(Base):
    """Trackable per-checkout VietQR payment order with unique bank-safe order code."""

    __tablename__ = "payment_orders"
    __table_args__ = (
        UniqueConstraint("store_id", "idempotency_key", name="uq_payment_order_store_idemp"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    store_id: Mapped[int] = mapped_column(
        ForeignKey("stores.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True
    )
    plan_code: Mapped[str] = mapped_column(String(64), nullable=False)
    order_type: Mapped[str] = mapped_column(String(32), default="new", nullable=False)
    amount_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False)
    period_days: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="pending", index=True, nullable=False)
    bank_name: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    bank_bin: Mapped[str] = mapped_column(String(16), default="", nullable=False)
    account_no: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    account_name: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    transfer_content: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    customer_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reject_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)
    payment_tx_id: Mapped[int | None] = mapped_column(
        ForeignKey("payment_transactions.id", ondelete="SET NULL"), index=True, nullable=True
    )
    expires_at: Mapped[datetime] = mapped_column(TZDateTime, index=True, nullable=False)
    paid_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime, default=utcnow, index=True, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        TZDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    store: Mapped["Store"] = relationship(back_populates="payment_orders")


class RefundRequest(Base):
    """Customer-submitted refund request tracked through admin review and settlement."""

    __tablename__ = "refund_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    store_id: Mapped[int] = mapped_column(
        ForeignKey("stores.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True
    )
    payment_tx_id: Mapped[int] = mapped_column(
        ForeignKey("payment_transactions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    amount_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    bank_name: Mapped[str] = mapped_column(String(128), nullable=False)
    bank_account_no: Mapped[str] = mapped_column(String(64), nullable=False)
    bank_account_name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="open", index=True, nullable=False)
    admin_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime, default=utcnow, index=True, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        TZDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    store: Mapped["Store"] = relationship(back_populates="refund_requests")


class PosConnection(Base):
    """Single-branch automated POS API connector (KiotViet / Sapo) with encrypted credentials."""

    __tablename__ = "pos_connections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    store_id: Mapped[int] = mapped_column(
        ForeignKey("stores.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )
    provider: Mapped[str] = mapped_column(String(32), default="kiotviet", nullable=False)
    retailer_name: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    encrypted_credentials: Mapped[str] = mapped_column(Text, default="", nullable=False)
    use_test_mode: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    auto_sync_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sync_hour_vn: Mapped[int] = mapped_column(Integer, default=22, nullable=False)
    last_synced_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    last_sync_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    last_sync_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    branch_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    branch_name: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    branches_cache_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    suppliers_cache_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    last_sync_diagnostics_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        TZDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    store: Mapped["Store"] = relationship(back_populates="pos_connection")


class AdminAuditLog(Base):
    """Immutable audit trail of platform administrator actions."""

    __tablename__ = "admin_audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True
    )
    actor_identifier: Mapped[str] = mapped_column(String(255), default="X-Admin-Key", nullable=False)
    action: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    target_type: Mapped[str] = mapped_column(String(32), default="system", nullable=False)
    target_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    target_label: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, index=True, nullable=False)


class EmailVerificationCode(Base):
    """Single-use hashed 6-digit OTP for signup email verification and verified email change."""

    __tablename__ = "email_verification_codes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    purpose: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    target_email: Mapped[str] = mapped_column(String(255), nullable=False)
    code_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    invalidated_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    requested_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, index=True, nullable=False)


class UserSession(Base):
    """Per-device login session referenced by JWT sid claim for targeted revocation."""

    __tablename__ = "user_sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    device_label: Mapped[str] = mapped_column(String(128), default="Trình duyệt web", nullable=False)
    user_agent: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    ip_address: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(TZDateTime, index=True, nullable=True)


class TrialClaim(Base):
    """HMAC-hashed anti-abuse ledger tracking email and KiotViet identifiers that claimed a free trial."""

    __tablename__ = "trial_claims"
    __table_args__ = (UniqueConstraint("claim_type", "claim_hash", name="uq_trial_claim_type_hash"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    claim_type: Mapped[str] = mapped_column(String(32), nullable=False)
    claim_hash: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    store_id: Mapped[int | None] = mapped_column(
        ForeignKey("stores.id", ondelete="SET NULL"), index=True, nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, nullable=False)


class EmailLog(Base):
    """Persistent delivery log and retry queue for transactional lifecycle emails."""

    __tablename__ = "email_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True
    )
    store_id: Mapped[int | None] = mapped_column(
        ForeignKey("stores.id", ondelete="SET NULL"), index=True, nullable=True
    )
    email_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    recipient: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    body_text: Mapped[str] = mapped_column(Text, nullable=False)
    body_html: Mapped[str | None] = mapped_column(Text, nullable=True)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="queued", index=True, nullable=False)
    dedupe_key: Mapped[str | None] = mapped_column(String(160), unique=True, nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, index=True, nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    next_retry_at: Mapped[datetime | None] = mapped_column(TZDateTime, index=True, nullable=True)


class SecurityAuditLog(Base):
    """Immutable security and account lifecycle audit trail."""

    __tablename__ = "security_audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True
    )
    store_id: Mapped[int | None] = mapped_column(
        ForeignKey("stores.id", ondelete="SET NULL"), index=True, nullable=True
    )
    event_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    ip_address: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    user_agent: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, index=True, nullable=False)


class SupportTicket(Base):
    """Customer support ticket tracked through triage, two-way replies, and resolution."""

    __tablename__ = "support_tickets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticket_code: Mapped[str] = mapped_column(String(24), unique=True, index=True, nullable=False)
    store_id: Mapped[int] = mapped_column(
        ForeignKey("stores.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True
    )
    category: Mapped[str] = mapped_column(String(32), default="other", nullable=False)
    priority: Mapped[str] = mapped_column(String(16), default="normal", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="open", index=True, nullable=False)
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    assigned_admin: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_customer_reply_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    last_admin_reply_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, index=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        TZDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    store: Mapped["Store"] = relationship(back_populates="support_tickets")
    messages: Mapped[list["SupportTicketMessage"]] = relationship(
        back_populates="ticket",
        cascade="all, delete-orphan",
        order_by="SupportTicketMessage.created_at.asc(), SupportTicketMessage.id.asc()",
    )


class SupportTicketMessage(Base):
    """Individual customer reply, public admin reply, or internal admin note on a SupportTicket."""

    __tablename__ = "support_ticket_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticket_id: Mapped[int] = mapped_column(
        ForeignKey("support_tickets.id", ondelete="CASCADE"), index=True, nullable=False
    )
    sender_role: Mapped[str] = mapped_column(String(16), nullable=False)
    sender_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    sender_label: Mapped[str] = mapped_column(String(255), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    is_internal: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, index=True, nullable=False)

    ticket: Mapped["SupportTicket"] = relationship(back_populates="messages")


class SystemAnnouncement(Base):
    """Platform-wide maintenance or release banner targeted by audience and time window."""

    __tablename__ = "system_announcements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(16), default="info", nullable=False)
    audience: Mapped[str] = mapped_column(String(32), default="authenticated", nullable=False)
    cta_label: Mapped[str | None] = mapped_column(String(80), nullable=True)
    cta_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_dismissible: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)
    starts_at: Mapped[datetime | None] = mapped_column(TZDateTime, index=True, nullable=True)
    ends_at: Mapped[datetime | None] = mapped_column(TZDateTime, index=True, nullable=True)
    created_by: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        TZDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )


class FeatureFlag(Base):
    """Runtime feature toggle evaluated globally, by plan, or by store allow/block lists."""

    __tablename__ = "feature_flags"

    flag_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    rollout_mode: Mapped[str] = mapped_column(String(24), default="all", nullable=False)
    allowed_plans_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    allowed_store_ids_json: Mapped[list[int]] = mapped_column(JSON, default=list, nullable=False)
    blocked_store_ids_json: Mapped[list[int]] = mapped_column(JSON, default=list, nullable=False)
    updated_by: Mapped[str] = mapped_column(String(255), default="system", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        TZDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )


class SystemHeartbeat(Base):
    """Persistent background worker heartbeat for multi-container production health checks."""

    __tablename__ = "system_heartbeats"

    service_name: Mapped[str] = mapped_column(String(64), primary_key=True)
    status: Mapped[str] = mapped_column(String(24), default="idle", nullable=False)
    poll_interval_seconds: Mapped[int] = mapped_column(Integer, default=900, nullable=False)
    last_tick_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    last_tick_duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_tick_summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    last_tick_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        TZDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )


class RateLimitBucket(Base):
    """Shared PostgreSQL/SQLite sliding-window counter bucket for multi-worker rate limiting."""

    __tablename__ = "rate_limit_buckets"

    bucket_key: Mapped[str] = mapped_column(String(255), primary_key=True)
    window_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    window_start_ts: Mapped[float] = mapped_column(Float, nullable=False)
    hit_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    prev_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(TZDateTime, index=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        TZDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )


class Notification(Base):
    """In-app notification feed item scoped to a verified user (and optional store)."""

    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    store_id: Mapped[int | None] = mapped_column(
        ForeignKey("stores.id", ondelete="CASCADE"), index=True, nullable=True
    )
    category: Mapped[str] = mapped_column(
        String(32), default="system", index=True, nullable=False
    )
    severity: Mapped[str] = mapped_column(String(16), default="info", nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    body: Mapped[str] = mapped_column(Text, default="", nullable=False)
    action_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    dedupe_key: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TZDateTime, default=utcnow, index=True, nullable=False
    )


class DatasetAuditLog(Base):
    """Tenant audit trail for dataset commits, replace_all, source switches, and rollbacks."""

    __tablename__ = "dataset_audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    store_id: Mapped[int] = mapped_column(
        ForeignKey("stores.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True
    )
    action: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    upload_id: Mapped[int | None] = mapped_column(Integer, index=True, nullable=True)
    previous_upload_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pos_source: Mapped[str] = mapped_column(String(64), default="standard", nullable=False)
    branch: Mapped[str | None] = mapped_column(String(255), nullable=True)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, index=True, nullable=False)


class DatasetPreviewSession(Base):
    """Short-lived staged import preview bound to store dataset_version & bundle SHA-256."""

    __tablename__ = "dataset_preview_sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    store_id: Mapped[int] = mapped_column(
        ForeignKey("stores.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(24), default="pending", index=True, nullable=False)
    base_upload_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    base_dataset_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    pos_source: Mapped[str] = mapped_column(String(64), default="standard", nullable=False)
    import_mode: Mapped[str] = mapped_column(String(32), default="merge_history", nullable=False)
    update_scope: Mapped[str] = mapped_column(String(32), default="all", nullable=False)
    branch: Mapped[str | None] = mapped_column(String(255), nullable=True)
    stock_date: Mapped[str | None] = mapped_column(String(64), nullable=True)
    sales_coverage_start: Mapped[str | None] = mapped_column(String(32), nullable=True)
    sales_coverage_end: Mapped[str | None] = mapped_column(String(32), nullable=True)
    coverage_status: Mapped[str] = mapped_column(String(32), default="insufficient", nullable=False)
    readiness_status: Mapped[str] = mapped_column(String(32), default="insufficient", nullable=False)
    bundle_sha256: Mapped[str] = mapped_column(String(128), nullable=False)
    filenames_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    storage_dir: Mapped[str] = mapped_column(Text, default="", nullable=False)
    column_mappings_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    preview_summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    warnings_json: Mapped[list[Any]] = mapped_column(JSON, default=list, nullable=False)
    reconciliation_issues_json: Mapped[list[Any]] = mapped_column(JSON, default=list, nullable=False)
    can_commit: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    bundle_status: Mapped[str] = mapped_column(String(24), default="needs_fix", nullable=False)
    has_terms_file: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    inventory_confirmed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    purchase_terms_confirmed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    short_history_fallback: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ready_skus_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)
    committed_upload_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(TZDateTime, index=True, nullable=False)
    committed_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utcnow, index=True, nullable=False)
