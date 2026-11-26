"""Platform configuration, core subscription plan catalog, system announcements, and feature flags."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified
from fastapi import APIRouter, Depends, HTTPException, Request, status

from api.auth import (
    as_utc,
    effective_subscription_status,
    get_admin_actor,
    get_app_settings,
    get_current_store,
    get_current_verified_user,
    get_optional_current_user,
    require_admin_key,
)
from api.db import get_db
from api.models import (
    FeatureFlag,
    Store,
    Subscription,
    SubscriptionPlan,
    SystemAnnouncement,
    User,
    utcnow,
)
from api.schemas import (
    CORE_PLAN_CODES,
    AdminDeleteResponse,
    AdminPlanOut,
    AdminPlanUpdateRequest,
    FeatureFlagOut,
    FeatureFlagUpdateRequest,
    PublicSystemInfoOut,
    SystemAnnouncementCreateRequest,
    SystemAnnouncementOut,
    SystemAnnouncementUpdateRequest,
    SystemFeaturesOut,
)
from api.services.admin_audit import record_admin_audit
from api.services.billing_service import (
    _default_plan_specs,
    seed_default_subscription_plans,
)
from api.services.feature_flags import (
    evaluate_flags_for_store,
    resolve_effective_plan_code,
    seed_default_feature_flags,
)

router = APIRouter(tags=["admin-platform"])

_CORE_PLAN_ORDER: dict[str, int] = {code: idx for idx, code in enumerate(CORE_PLAN_CODES)}
_NON_DEACTIVATABLE_CORE_PLANS: frozenset[str] = frozenset(
    {"trial", "starter_monthly", "starter_yearly"}
)


def _count_active_stores_by_plan(db: Session) -> dict[str, int]:
    """Count non-deleted stores with an active or trialing subscription per core plan_code."""
    counts: dict[str, int] = {code: 0 for code in CORE_PLAN_CODES}
    subs = db.scalars(
        select(Subscription)
        .join(Store, Subscription.store_id == Store.id)
        .join(User, Store.owner_id == User.id)
        .where(User.deleted_at.is_(None))
    ).all()
    for sub in subs:
        eff_status = effective_subscription_status(sub)
        if eff_status in {"trialing", "active"}:
            code = (sub.plan_code or "").strip().lower()
            if code in counts:
                counts[code] += 1
    return counts


def _serialize_admin_plan(plan: SubscriptionPlan, active_stores_count: int) -> AdminPlanOut:
    raw_features = plan.features_json if isinstance(plan.features_json, list) else []
    features = [str(item).strip() for item in raw_features if str(item).strip()]
    return AdminPlanOut(
        plan_code=plan.plan_code,
        name=plan.name,
        description=plan.description or "",
        price_vnd=int(plan.price_vnd),
        billing_cycle=plan.billing_cycle,
        period_days=int(plan.period_days),
        ai_quota_monthly=int(plan.ai_quota_monthly),
        features=features,
        is_public=bool(plan.is_public),
        is_active=bool(plan.is_active),
        is_custom_price=bool(getattr(plan, "is_custom_price", False)),
        sort_order=int(plan.sort_order or 0),
        active_stores_count=int(active_stores_count),
        updated_at=as_utc(plan.updated_at) or utcnow(),
    )


def _serialize_announcement(row: SystemAnnouncement) -> SystemAnnouncementOut:
    return SystemAnnouncementOut(
        id=row.id,
        title=row.title,
        message=row.message,
        severity=row.severity,
        audience=row.audience,
        cta_label=row.cta_label,
        cta_url=row.cta_url,
        is_dismissible=bool(row.is_dismissible),
        is_active=bool(row.is_active),
        starts_at=as_utc(row.starts_at),
        ends_at=as_utc(row.ends_at),
        created_by=row.created_by,
        created_at=as_utc(row.created_at) or utcnow(),
        updated_at=as_utc(row.updated_at) or utcnow(),
    )


def _serialize_feature_flag(flag: FeatureFlag) -> FeatureFlagOut:
    return FeatureFlagOut(
        flag_key=flag.flag_key,
        name=flag.name,
        description=flag.description or "",
        is_enabled=bool(flag.is_enabled),
        rollout_mode=flag.rollout_mode or "all",
        allowed_plans=[
            str(p).strip().lower()
            for p in (flag.allowed_plans_json or [])
            if str(p).strip()
        ]
        if isinstance(flag.allowed_plans_json, list)
        else [],
        allowed_store_ids=[
            int(sid)
            for sid in (flag.allowed_store_ids_json or [])
            if isinstance(sid, int) and not isinstance(sid, bool) and sid > 0
        ]
        if isinstance(flag.allowed_store_ids_json, list)
        else [],
        blocked_store_ids=[
            int(sid)
            for sid in (flag.blocked_store_ids_json or [])
            if isinstance(sid, int) and not isinstance(sid, bool) and sid > 0
        ]
        if isinstance(flag.blocked_store_ids_json, list)
        else [],
        updated_by=flag.updated_by or "system",
        updated_at=as_utc(flag.updated_at) or utcnow(),
    )


# ---------------------------------------------------------------------------
# Admin Plan Management (4 core plans)
# ---------------------------------------------------------------------------


@router.get(
    "/admin/plans",
    response_model=list[AdminPlanOut],
    dependencies=[Depends(require_admin_key)],
)
def list_admin_plans(
    request: Request,
    db: Session = Depends(get_db),
) -> list[AdminPlanOut]:
    """List the 4 core commercial subscription plans with live active store counts."""
    settings = get_app_settings(request)
    seed_default_subscription_plans(db, settings)

    plans = list(
        db.scalars(
            select(SubscriptionPlan).where(
                SubscriptionPlan.plan_code.in_(CORE_PLAN_CODES)
            )
        ).all()
    )
    plans.sort(
        key=lambda p: (
            int(p.sort_order or 0),
            _CORE_PLAN_ORDER.get(p.plan_code, 99),
        )
    )
    active_counts = _count_active_stores_by_plan(db)
    return [
        _serialize_admin_plan(plan, active_counts.get(plan.plan_code, 0))
        for plan in plans
    ]


@router.patch("/admin/plans/{plan_code}", response_model=AdminPlanOut)
def update_admin_plan(
    plan_code: str,
    payload: AdminPlanUpdateRequest,
    request: Request,
    actor: tuple[int | None, str] = Depends(get_admin_actor),
    db: Session = Depends(get_db),
) -> AdminPlanOut:
    """Update a core subscription plan configuration or reset it to .env defaults."""
    clean_code = (plan_code or "").strip().lower()
    if clean_code not in CORE_PLAN_CODES:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy gói dịch vụ chuẩn.",
        )

    settings = get_app_settings(request)
    seed_default_subscription_plans(db, settings)

    plan = db.scalar(
        select(SubscriptionPlan).where(SubscriptionPlan.plan_code == clean_code)
    )
    if plan is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy gói dịch vụ.",
        )

    if payload.is_active is False and clean_code in _NON_DEACTIVATABLE_CORE_PLANS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Không thể tắt trạng thái hoạt động của các gói dịch vụ lõi.",
        )

    now = utcnow()
    fields_set = payload.model_fields_set

    if payload.reset_to_env_default:
        default_spec = next(
            (s for s in _default_plan_specs(settings) if s["plan_code"] == clean_code),
            None,
        )
        if default_spec is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Không tìm thấy cấu hình mặc định cho gói dịch vụ này.",
            )
        plan.name = str(default_spec["name"])
        plan.description = str(default_spec["description"])
        plan.price_vnd = int(default_spec["price_vnd"])
        plan.ai_quota_monthly = int(default_spec["ai_quota_monthly"])
        plan.features_json = list(default_spec["features_json"])
        flag_modified(plan, "features_json")
        plan.is_custom_price = False
    else:
        for field_name in (
            "name",
            "description",
            "price_vnd",
            "ai_quota_monthly",
            "is_public",
            "is_active",
            "sort_order",
        ):
            if field_name in fields_set:
                setattr(plan, field_name, getattr(payload, field_name))

        if "features" in fields_set and payload.features is not None:
            plan.features_json = list(payload.features)
            flag_modified(plan, "features_json")

        if "price_vnd" in fields_set or "ai_quota_monthly" in fields_set:
            plan.is_custom_price = True

    plan.updated_at = now
    db.add(plan)

    record_admin_audit(
        db,
        actor,
        action="plan.update",
        target_type="subscription_plan",
        target_id=None,
        target_label=f"{plan.plan_code} · {plan.name}",
        details={
            "plan_code": plan.plan_code,
            "reset_to_env_default": bool(payload.reset_to_env_default),
            "changed_fields": sorted(fields_set),
            "price_vnd": int(plan.price_vnd),
            "ai_quota_monthly": int(plan.ai_quota_monthly),
            "is_public": bool(plan.is_public),
            "is_active": bool(plan.is_active),
            "is_custom_price": bool(plan.is_custom_price),
        },
    )
    db.commit()
    db.refresh(plan)

    active_counts = _count_active_stores_by_plan(db)
    return _serialize_admin_plan(plan, active_counts.get(plan.plan_code, 0))


# ---------------------------------------------------------------------------
# Admin System Announcements
# ---------------------------------------------------------------------------


@router.get(
    "/admin/announcements",
    response_model=list[SystemAnnouncementOut],
    dependencies=[Depends(require_admin_key)],
)
def list_admin_announcements(
    db: Session = Depends(get_db),
) -> list[SystemAnnouncementOut]:
    """List all system announcements newest-first for Admin management."""
    rows = db.scalars(
        select(SystemAnnouncement).order_by(
            SystemAnnouncement.created_at.desc(),
            SystemAnnouncement.id.desc(),
        )
    ).all()
    return [_serialize_announcement(row) for row in rows]


@router.post(
    "/admin/announcements",
    response_model=SystemAnnouncementOut,
    status_code=status.HTTP_201_CREATED,
)
def create_admin_announcement(
    payload: SystemAnnouncementCreateRequest,
    actor: tuple[int | None, str] = Depends(get_admin_actor),
    db: Session = Depends(get_db),
) -> SystemAnnouncementOut:
    """Create a new platform-wide system announcement banner."""
    now = utcnow()
    row = SystemAnnouncement(
        title=payload.title,
        message=payload.message,
        severity=payload.severity,
        audience=payload.audience,
        cta_label=payload.cta_label,
        cta_url=payload.cta_url,
        is_dismissible=bool(payload.is_dismissible),
        is_active=bool(payload.is_active),
        starts_at=as_utc(payload.starts_at),
        ends_at=as_utc(payload.ends_at),
        created_by=(actor[1] or "X-Admin-Key")[:255],
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.flush()

    record_admin_audit(
        db,
        actor,
        action="announcement.create",
        target_type="system_announcement",
        target_id=row.id,
        target_label=row.title,
        details={
            "severity": row.severity,
            "audience": row.audience,
            "is_active": bool(row.is_active),
            "is_dismissible": bool(row.is_dismissible),
        },
    )
    db.commit()
    db.refresh(row)
    return _serialize_announcement(row)


@router.patch(
    "/admin/announcements/{announcement_id}",
    response_model=SystemAnnouncementOut,
)
def update_admin_announcement(
    announcement_id: int,
    payload: SystemAnnouncementUpdateRequest,
    actor: tuple[int | None, str] = Depends(get_admin_actor),
    db: Session = Depends(get_db),
) -> SystemAnnouncementOut:
    """Update an existing system announcement while validating its merged active window."""
    row = db.scalar(
        select(SystemAnnouncement).where(SystemAnnouncement.id == announcement_id)
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy thông báo hệ thống.",
        )

    fields_set = payload.model_fields_set
    merged_starts = (
        as_utc(payload.starts_at) if "starts_at" in fields_set else as_utc(row.starts_at)
    )
    merged_ends = (
        as_utc(payload.ends_at) if "ends_at" in fields_set else as_utc(row.ends_at)
    )
    if (
        merged_starts is not None
        and merged_ends is not None
        and merged_ends <= merged_starts
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Thời điểm kết thúc thông báo phải sau thời điểm bắt đầu.",
        )

    for field_name in fields_set:
        val = getattr(payload, field_name)
        if field_name in {"starts_at", "ends_at"}:
            val = as_utc(val)
        setattr(row, field_name, val)

    row.updated_at = utcnow()
    db.add(row)

    record_admin_audit(
        db,
        actor,
        action="announcement.update",
        target_type="system_announcement",
        target_id=row.id,
        target_label=row.title,
        details={
            "changed_fields": sorted(fields_set),
            "severity": row.severity,
            "audience": row.audience,
            "is_active": bool(row.is_active),
        },
    )
    db.commit()
    db.refresh(row)
    return _serialize_announcement(row)


@router.delete(
    "/admin/announcements/{announcement_id}",
    response_model=AdminDeleteResponse,
)
def delete_admin_announcement(
    announcement_id: int,
    actor: tuple[int | None, str] = Depends(get_admin_actor),
    db: Session = Depends(get_db),
) -> AdminDeleteResponse:
    """Delete a system announcement banner."""
    row = db.scalar(
        select(SystemAnnouncement).where(SystemAnnouncement.id == announcement_id)
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy thông báo hệ thống.",
        )

    deleted_id = int(row.id)
    deleted_title = row.title
    record_admin_audit(
        db,
        actor,
        action="announcement.delete",
        target_type="system_announcement",
        target_id=deleted_id,
        target_label=deleted_title,
        details={"severity": row.severity, "audience": row.audience},
    )
    db.delete(row)
    db.commit()
    return AdminDeleteResponse(
        ok=True,
        deleted_id=deleted_id,
        message="Đã xóa thông báo hệ thống.",
    )


# ---------------------------------------------------------------------------
# Admin Feature Flags
# ---------------------------------------------------------------------------


@router.get(
    "/admin/feature-flags",
    response_model=list[FeatureFlagOut],
    dependencies=[Depends(require_admin_key)],
)
def list_admin_feature_flags(
    db: Session = Depends(get_db),
) -> list[FeatureFlagOut]:
    """Ensure default feature flags are seeded and return all flags ordered by flag_key."""
    seed_default_feature_flags(db)
    rows = db.scalars(
        select(FeatureFlag).order_by(FeatureFlag.flag_key.asc())
    ).all()
    return [_serialize_feature_flag(row) for row in rows]


@router.patch("/admin/feature-flags/{flag_key}", response_model=FeatureFlagOut)
def update_admin_feature_flag(
    flag_key: str,
    payload: FeatureFlagUpdateRequest,
    actor: tuple[int | None, str] = Depends(get_admin_actor),
    db: Session = Depends(get_db),
) -> FeatureFlagOut:
    """Update a runtime feature flag's enablement, rollout mode, or target plan/store lists."""
    seed_default_feature_flags(db)
    clean_key = (flag_key or "").strip()
    flag = db.scalar(select(FeatureFlag).where(FeatureFlag.flag_key == clean_key))
    if flag is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy Feature Flag.",
        )

    fields_set = payload.model_fields_set
    if "is_enabled" in fields_set and payload.is_enabled is not None:
        flag.is_enabled = bool(payload.is_enabled)
    if "rollout_mode" in fields_set and payload.rollout_mode is not None:
        flag.rollout_mode = str(payload.rollout_mode)
    if "name" in fields_set and payload.name is not None:
        flag.name = str(payload.name)
    if "description" in fields_set and payload.description is not None:
        flag.description = str(payload.description)
    if "allowed_plans" in fields_set and payload.allowed_plans is not None:
        flag.allowed_plans_json = [str(p) for p in payload.allowed_plans]
        flag_modified(flag, "allowed_plans_json")
    if "allowed_store_ids" in fields_set and payload.allowed_store_ids is not None:
        flag.allowed_store_ids_json = [int(sid) for sid in payload.allowed_store_ids]
        flag_modified(flag, "allowed_store_ids_json")
    if "blocked_store_ids" in fields_set and payload.blocked_store_ids is not None:
        flag.blocked_store_ids_json = [int(sid) for sid in payload.blocked_store_ids]
        flag_modified(flag, "blocked_store_ids_json")

    flag.updated_by = (actor[1] or "X-Admin-Key")[:255]
    flag.updated_at = utcnow()
    db.add(flag)

    record_admin_audit(
        db,
        actor,
        action="feature_flag.update",
        target_type="feature_flag",
        target_id=None,
        target_label=f"{flag.flag_key} · {flag.name}",
        details={
            "flag_key": flag.flag_key,
            "changed_fields": sorted(fields_set),
            "is_enabled": bool(flag.is_enabled),
            "rollout_mode": flag.rollout_mode,
            "allowed_plans": list(flag.allowed_plans_json or []),
            "allowed_store_ids": list(flag.allowed_store_ids_json or []),
            "blocked_store_ids": list(flag.blocked_store_ids_json or []),
        },
    )
    db.commit()
    db.refresh(flag)
    return _serialize_feature_flag(flag)


# ---------------------------------------------------------------------------
# Public / Customer System Endpoints
# ---------------------------------------------------------------------------


def _resolve_optional_user_store(db: Session, user: User | None) -> Store | None:
    if user is None:
        return None
    store = db.scalar(
        select(Store).where(Store.owner_id == user.id).order_by(Store.id.asc())
    )
    if store is None and getattr(user, "store_id", None) is not None:
        store = db.scalar(select(Store).where(Store.id == user.store_id))
    return store


def _resolve_target_audiences(db: Session, user: User | None) -> set[str]:
    if user is None:
        return {"all"}
    store = _resolve_optional_user_store(db, user)
    if store is None:
        return {"all"}

    audiences: set[str] = {"all", "authenticated"}
    sub = db.scalar(select(Subscription).where(Subscription.store_id == store.id))
    eff_status = effective_subscription_status(sub)
    if eff_status in {"pending_activation", "trialing"}:
        audiences.add("trial")
    elif eff_status == "active":
        audiences.add("paid")
    else:
        audiences.add("expired")
    return audiences


@router.get("/system/announcements/active", response_model=list[SystemAnnouncementOut])
def list_active_system_announcements(
    user: User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
) -> list[SystemAnnouncementOut]:
    """Return active announcements matching the caller's time window and audience (fail-soft auth)."""
    now = utcnow()
    audiences = _resolve_target_audiences(db, user)
    rows = db.scalars(
        select(SystemAnnouncement)
        .where(
            SystemAnnouncement.is_active.is_(True),
            SystemAnnouncement.audience.in_(tuple(audiences)),
        )
        .order_by(
            SystemAnnouncement.created_at.desc(),
            SystemAnnouncement.id.desc(),
        )
    ).all()

    active_rows: list[SystemAnnouncementOut] = []
    for row in rows:
        starts_at = as_utc(row.starts_at)
        ends_at = as_utc(row.ends_at)
        if starts_at is not None and starts_at > now:
            continue
        if ends_at is not None and ends_at <= now:
            continue
        active_rows.append(_serialize_announcement(row))
    return active_rows


@router.get("/system/features", response_model=SystemFeaturesOut)
def get_system_features(
    _user: User = Depends(get_current_verified_user),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> SystemFeaturesOut:
    """Evaluate all feature flags for the authenticated store and its effective plan."""
    sub = db.scalar(select(Subscription).where(Subscription.store_id == store.id))
    plan_code = resolve_effective_plan_code(sub)
    flags = evaluate_flags_for_store(db, store_id=store.id, plan_code=plan_code)
    return SystemFeaturesOut(flags=flags)


def _clean_opt(value: str | None) -> str | None:
    return (value or "").strip() or None


@router.get("/system/public-info", response_model=PublicSystemInfoOut)
def get_public_system_info(request: Request) -> PublicSystemInfoOut:
    """Return public support, refund policy window, legal metadata, and AI provider disclosure."""
    settings = get_app_settings(request)

    llm_api_key = (settings.llm_api_key or "").strip()
    ai_provider_label = (
        "Trợ lý AI RetailPilot" if llm_api_key else "Chế độ cơ bản RetailPilot"
    )

    return PublicSystemInfoOut(
        support_email=(getattr(settings, "support_email", "") or "hotro@retailpilot.vn").strip()
        or "hotro@retailpilot.vn",
        support_hours=(
            getattr(settings, "support_hours", "") or "Thứ 2 – Thứ 7 (8:00 – 18:00)"
        ).strip()
        or "Thứ 2 – Thứ 7 (8:00 – 18:00)",
        support_hotline=_clean_opt(getattr(settings, "support_hotline", None)),
        support_zalo_url=_clean_opt(getattr(settings, "support_zalo_url", None)),
        company_legal_name=_clean_opt(getattr(settings, "company_legal_name", None)),
        company_tax_code=_clean_opt(getattr(settings, "company_tax_code", None)),
        company_address=_clean_opt(getattr(settings, "company_address", None)),
        refund_request_window_days=max(
            1, int(getattr(settings, "refund_request_window_days", 14) or 14)
        ),
        payment_order_ttl_minutes=max(
            1, int(getattr(settings, "payment_order_ttl_minutes", 30) or 30)
        ),
        ai_provider_label=ai_provider_label,
    )
