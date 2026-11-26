"""SQLAlchemy 2.0 database engine, session factory, and safe additive migrations."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Generator

from fastapi import Request
from sqlalchemy import DateTime, Engine, create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.types import TypeDecorator


class Base(DeclarativeBase):
    """Declarative base class for all RetailPilot AI ORM models."""


class TZDateTime(TypeDecorator):
    """DateTime type that preserves UTC timezone awareness across SQLite and PostgreSQL."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def process_result_value(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


def create_engine_and_session(database_url: str) -> tuple[Engine, sessionmaker[Session]]:
    """Create a SQLAlchemy engine and configured sessionmaker for SQLite or PostgreSQL."""
    is_sqlite = database_url.startswith("sqlite")
    if is_sqlite:
        is_memory = ":memory:" in database_url
        engine = create_engine(
            database_url,
            connect_args={"check_same_thread": False, "timeout": 15},
        )

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection: Any, _connection_record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=15000")
            if not is_memory:
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.close()
    else:
        engine = create_engine(
            database_url,
            pool_pre_ping=True,
            pool_size=10,
            max_overflow=15,
            pool_timeout=15,
        )

    session_factory = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )
    return engine, session_factory


def _ensure_columns(engine: Engine, table_name: str, additions: list[tuple[str, str]]) -> None:
    """Safely add missing columns on pre-existing SQLite/PostgreSQL databases without data loss."""
    insp = inspect(engine)
    if table_name not in insp.get_table_names():
        return
    existing = {c["name"] for c in insp.get_columns(table_name)}
    missing = [(col, ddl) for col, ddl in additions if col not in existing]
    if not missing:
        return
    is_pg = engine.dialect.name.startswith("postgres")
    add_clause = "ADD COLUMN IF NOT EXISTS" if is_pg else "ADD COLUMN"
    with engine.begin() as conn:
        for col, ddl in missing:
            conn.execute(text(f"ALTER TABLE {table_name} {add_clause} {col} {ddl}"))


def _run_schema_init(engine: Engine) -> None:
    """Create missing tables and apply safe additive column migrations."""
    Base.metadata.create_all(bind=engine)

    is_pg = engine.dialect.name.startswith("postgres")
    bool_true = "TRUE" if is_pg else "1"
    bool_false = "FALSE" if is_pg else "0"
    json_list_default = "'[]'::json" if is_pg else "'[]'"
    json_obj_default = "'{}'::json" if is_pg else "'{}'"
    ts_type = "TIMESTAMP WITH TIME ZONE" if is_pg else "DATETIME"

    _ensure_columns(
        engine,
        "stores",
        [
            ("morning_digest_enabled", f"BOOLEAN NOT NULL DEFAULT {bool_false}"),
            ("morning_digest_hour_vn", "INTEGER NOT NULL DEFAULT 7"),
            ("morning_digest_last_sent_date", "VARCHAR(16)"),
            ("onboarding_dismissed_at", ts_type),
            ("dataset_version", "INTEGER NOT NULL DEFAULT 1"),
        ],
    )
    _ensure_columns(
        engine,
        "subscriptions",
        [
            ("is_lifetime", f"BOOLEAN NOT NULL DEFAULT {bool_false}"),
            ("custom_ai_quota_monthly", "INTEGER"),
            ("admin_note", "TEXT"),
            ("upgrade_rejected_reason", "TEXT"),
            ("upgrade_rejected_at", ts_type),
            ("trial_started_at", ts_type),
            ("activation_deadline_at", ts_type),
        ],
    )
    _ensure_columns(
        engine,
        "users",
        [
            ("role", "VARCHAR(32) NOT NULL DEFAULT 'owner'"),
            ("store_id", "INTEGER"),
            ("is_active", f"BOOLEAN NOT NULL DEFAULT {bool_true}"),
            ("token_version", "INTEGER NOT NULL DEFAULT 0"),
            ("email_verified", f"BOOLEAN NOT NULL DEFAULT {bool_true}"),
            ("email_verified_at", ts_type),
            ("phone", "VARCHAR(32)"),
            ("avatar_url", "TEXT"),
            ("last_login_at", ts_type),
            ("failed_login_attempts", "INTEGER NOT NULL DEFAULT 0"),
            ("locked_until", ts_type),
            ("deleted_at", ts_type),
        ],
    )
    _ensure_columns(
        engine,
        "password_reset_tokens",
        [
            ("requested_ip", "VARCHAR(64)"),
        ],
    )
    _ensure_columns(
        engine,
        "purchase_orders",
        [
            ("received_at", ts_type),
            ("received_items_json", f"JSON NOT NULL DEFAULT {json_list_default}"),
            ("receipt_note", "TEXT"),
            ("kiotviet_po_sync_json", f"JSON NOT NULL DEFAULT {json_obj_default}"),
        ],
    )
    _ensure_columns(
        engine,
        "copilot_audit_logs",
        [
            ("estimated_tokens", "INTEGER NOT NULL DEFAULT 0"),
            ("prompt_tokens", "INTEGER"),
            ("completion_tokens", "INTEGER"),
            ("token_source", "VARCHAR(16) NOT NULL DEFAULT 'none'"),
            ("model_name", "VARCHAR(128)"),
        ],
    )
    _ensure_columns(
        engine,
        "pos_connections",
        [
            ("branch_id", "INTEGER"),
            ("branch_name", "VARCHAR(255) NOT NULL DEFAULT ''"),
            ("branches_cache_json", f"JSON NOT NULL DEFAULT {json_list_default}"),
            ("suppliers_cache_json", f"JSON NOT NULL DEFAULT {json_list_default}"),
            ("last_sync_diagnostics_json", f"JSON NOT NULL DEFAULT {json_obj_default}"),
        ],
    )
    _ensure_columns(
        engine,
        "chat_sessions",
        [
            ("summary_text", "TEXT"),
            ("is_pinned", f"BOOLEAN NOT NULL DEFAULT {bool_false}"),
        ],
    )
    _ensure_columns(
        engine,
        "chat_messages",
        [
            ("feedback", "VARCHAR(16)"),
            ("feedback_note", "TEXT"),
            ("cards_json", f"JSON NOT NULL DEFAULT {json_list_default}"),
        ],
    )
    _ensure_columns(
        engine,
        "dataset_uploads",
        [
            ("import_mode", "VARCHAR(32) NOT NULL DEFAULT 'replace_all'"),
            ("import_summary_json", f"JSON NOT NULL DEFAULT {json_obj_default}"),
            ("update_scope", "VARCHAR(32) NOT NULL DEFAULT 'all'"),
            ("sales_coverage_start", "VARCHAR(32)"),
            ("sales_coverage_end", "VARCHAR(32)"),
            ("coverage_status", "VARCHAR(32) NOT NULL DEFAULT 'insufficient'"),
            ("readiness_status", "VARCHAR(32) NOT NULL DEFAULT 'insufficient'"),
        ],
    )
    _ensure_columns(
        engine,
        "payment_transactions",
        [
            ("payment_order_id", "INTEGER"),
            ("receipt_number", "VARCHAR(64)"),
            ("period_start", ts_type),
            ("period_end", ts_type),
        ],
    )


def init_db(engine: Engine) -> None:
    """Register all ORM models and synchronize schema safely across concurrent workers."""
    import api.models  # noqa: F401

    if engine.dialect.name.startswith("postgres"):
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as lock_conn:
            lock_conn.execute(text("SELECT pg_advisory_lock(7842102)"))
            try:
                _run_schema_init(engine)
            finally:
                lock_conn.execute(text("SELECT pg_advisory_unlock(7842102)"))
    else:
        _run_schema_init(engine)


def get_db(request: Request) -> Generator[Session, None, None]:
    """Yield a scoped SQLAlchemy session bound to the current FastAPI app instance."""
    session_factory: sessionmaker[Session] = request.app.state.session_factory
    db = session_factory()
    try:
        yield db
    finally:
        db.close()
