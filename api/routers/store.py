"""Tenant store settings, subscription status, upgrade interest, and public pricing endpoints."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.auth import (
    as_utc,
    get_app_settings,
    get_current_store,
    get_current_user,
    get_current_verified_user,
    require_active_subscription,
    require_store_owner,
)
from api.db import get_db
from api.models import (
    ChatSession,
    DatasetUpload,
    PaymentOrder,
    PaymentTransaction,
    PosConnection,
    PurchaseOrder,
    Store,
    StoreSkuOverride,
    Subscription,
    User,
    utcnow,
)
from api.routers.auth import _serialize_store_out
from api.schemas import (
    MorningDigestPreviewOut,
    MorningDigestSendOut,
    OnboardingStatusOut,
    OnboardingStepOut,
    PricingPlanOut,
    PricingResponse,
    StoreOut,
    StorePaymentTxOut,
    StoreSkuOverrideOut,
    StoreSkuOverridesPatchRequest,
    StoreUpdateRequest,
    SubscriptionOut,
    UpgradeRequest,
    VietQRInfoOut,
    VietQRPaymentIntentOut,
)
from api.services.billing_service import get_plan_by_code, get_public_plans
from api.services.feature_flags import is_feature_enabled, resolve_effective_plan_code
from api.services.morning_digest_service import (
    build_morning_digest_preview,
    send_store_morning_digest,
)
from api.services.rate_limit import enforce_rate_limit
from api.services.receipt_pdf import resolve_receipt_number
from api.services.vietqr_service import (
    build_vietqr_emv_payload,
    render_qr_svg_data_uri,
    resolve_bank_bin,
)

router = APIRouter(tags=["store"])


def _get_store_subscription(db: Session, store_id: int) -> Subscription:
    sub = db.scalar(select(Subscription).where(Subscription.store_id == store_id))
    if sub is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy thông tin gói dịch vụ.",
        )
    return sub


def _build_onboarding_status(db: Session, user: User, store: Store) -> OnboardingStatusOut:
    """Compute the 4-step customer onboarding checklist from live store & user state."""
    email_completed = bool(getattr(user, "email_verified", True))

    conn = db.scalar(select(PosConnection).where(PosConnection.store_id == store.id))
    kiotviet_completed = (
        bool(
            conn is not None
            and not conn.use_test_mode
            and (conn.encrypted_credentials or "").strip()
            and (conn.retailer_name or "").strip()
        )
        and not bool(store.is_demo_mode)
        and store.active_upload_id is not None
    )
    active_real_upload = (
        db.scalar(
            select(DatasetUpload.id).where(
                DatasetUpload.id == store.active_upload_id,
                DatasetUpload.store_id == store.id,
                DatasetUpload.is_demo.is_(False),
                DatasetUpload.status == "ready",
            )
        )
        if store.active_upload_id is not None and not bool(store.is_demo_mode)
        else None
    )
    has_real_dataset = active_real_upload is not None

    first_order_completed = (
        db.scalar(
            select(PurchaseOrder.id).where(PurchaseOrder.store_id == store.id).limit(1)
        )
        is not None
    )

    has_chat = (
        db.scalar(select(ChatSession.id).where(ChatSession.store_id == store.id).limit(1))
        is not None
    )
    explore_completed = has_chat or bool(store.morning_digest_enabled)

    steps = [
        OnboardingStepOut(
            key="verify_email",
            title="Xác minh email tài khoản",
            description="Bảo vệ tài khoản và nhận thông báo quan trọng từ hệ thống.",
            completed=email_completed,
            action_label="Xem hồ sơ",
            action_url="/app/settings?section=profile",
        ),
        OnboardingStepOut(
            key="connect_kiotviet",
            title="Thêm dữ liệu cửa hàng (KiotViet hoặc Excel/CSV)",
            description="Kết nối tự động KiotViet hoặc tải tệp bán hàng từ Sapo, MISA, Excel để kích hoạt 14 ngày dùng thử.",
            completed=kiotviet_completed or has_real_dataset,
            action_label="Thêm dữ liệu",
            action_url="/app/connect",
        ),
        OnboardingStepOut(
            key="first_order",
            title="Xác nhận đơn nhập hàng đầu tiên",
            description="Tối ưu số lượng nhập theo vốn và xuất file nhập hàng hoặc gửi Zalo nhà cung cấp.",
            completed=first_order_completed,
            action_label="Lên đơn nhập",
            action_url="/app/orders",
        ),
        OnboardingStepOut(
            key="explore_ai_or_digest",
            title="Hỏi Trợ lý AI hoặc bật Bản tin sáng",
            description="Trao đổi với Trợ lý AI về hàng sắp hết hoặc nhận tóm tắt nhập hàng 07:00 mỗi sáng.",
            completed=explore_completed,
            action_label="Mở Trợ lý AI",
            action_url="/app/assistant",
        ),
    ]

    completed_count = sum(1 for step in steps if step.completed)
    total_steps = len(steps)
    dismissed_at = as_utc(getattr(store, "onboarding_dismissed_at", None))
    return OnboardingStatusOut(
        dismissed=dismissed_at is not None,
        dismissed_at=dismissed_at,
        is_demo_mode=bool(store.is_demo_mode),
        completed_count=completed_count,
        total_steps=total_steps,
        all_completed=completed_count == total_steps,
        steps=steps,
    )


@router.get("/store", response_model=StoreOut)
def get_store(
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> StoreOut:
    """Return the authenticated tenant store profile and preferences."""
    return _serialize_store_out(db, store)


@router.get("/store/onboarding", response_model=OnboardingStatusOut)
def get_store_onboarding(
    user: User = Depends(get_current_verified_user),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> OnboardingStatusOut:
    """Return the live onboarding checklist status for the authenticated store."""
    return _build_onboarding_status(db, user, store)


@router.post("/store/onboarding/dismiss", response_model=OnboardingStatusOut)
def dismiss_store_onboarding(
    request: Request,
    user: User = Depends(get_current_verified_user),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> OnboardingStatusOut:
    """Dismiss the store onboarding checklist banner and return updated onboarding status."""
    enforce_rate_limit(
        request,
        bucket="store_onboarding_dismiss",
        subject=f"store:{store.id}",
        limit=10,
        window_seconds=60,
    )
    store.onboarding_dismissed_at = utcnow()
    db.add(store)
    db.commit()
    db.refresh(store)
    return _build_onboarding_status(db, user, store)


@router.patch("/store", response_model=StoreOut)
def update_store(
    payload: StoreUpdateRequest,
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> StoreOut:
    """Update preferences on the authenticated tenant store (owner-only)."""
    updates = payload.model_dump(exclude_unset=True)
    for field_name, value in updates.items():
        setattr(store, field_name, value)
    db.add(store)
    db.commit()
    db.refresh(store)
    return _serialize_store_out(db, store)


@router.get("/store/morning-digest/preview", response_model=MorningDigestPreviewOut)
def preview_morning_digest(
    request: Request,
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> MorningDigestPreviewOut:
    """Return live morning digest summary card values for the authenticated store (owner-only)."""
    settings = get_app_settings(request)
    return build_morning_digest_preview(db=db, settings=settings, store=store)


@router.post("/store/morning-digest/send-test", response_model=MorningDigestSendOut)
def send_test_morning_digest(
    request: Request,
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> MorningDigestSendOut:
    """Immediately send a preview morning digest email to the store owner (owner-only, active plan)."""
    if not is_feature_enabled(
        db,
        "morning_digest",
        store_id=store.id,
        plan_code=resolve_effective_plan_code(_sub),
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tính năng Bản tin buổi sáng hiện đang tạm tắt bởi quản trị viên.",
        )
    enforce_rate_limit(
        request,
        bucket="morning_digest_test",
        subject=f"store:{store.id}",
        limit=5,
        window_seconds=60,
        detail="Bạn đã gửi thử bản tin quá nhiều lần trong 1 phút. Vui lòng đợi ít giây rồi thử lại.",
    )
    settings = get_app_settings(request)
    return send_store_morning_digest(
        db=db,
        settings=settings,
        store=store,
        force=True,
    )


@router.patch("/store/sku-overrides", response_model=list[StoreSkuOverrideOut])
def patch_store_sku_overrides(
    payload: StoreSkuOverridesPatchRequest,
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> list[StoreSkuOverrideOut]:
    """Upsert per-store SKU supplier, price, pack size, and MOQ overrides."""
    existing_rows = db.scalars(
        select(StoreSkuOverride).where(StoreSkuOverride.store_id == store.id)
    ).all()
    by_sku: dict[str, StoreSkuOverride] = {row.sku: row for row in existing_rows}
    now = utcnow()

    for item in payload.overrides:
        row = by_sku.get(item.sku)
        if row is None:
            row = StoreSkuOverride(
                store_id=store.id,
                sku=item.sku,
                updated_at=now,
            )
            by_sku[item.sku] = row
        updates = item.model_dump(exclude_unset=True)
        updates.pop("sku", None)
        for field_name, value in updates.items():
            setattr(row, field_name, value)
        row.updated_at = now
        db.add(row)

    db.commit()

    refreshed = db.scalars(
        select(StoreSkuOverride)
        .where(StoreSkuOverride.store_id == store.id)
        .order_by(StoreSkuOverride.sku.asc())
    ).all()
    return [StoreSkuOverrideOut.model_validate(r) for r in refreshed]


@router.get("/subscription", response_model=SubscriptionOut)
def get_subscription(
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> SubscriptionOut:
    """Return the store subscription with computed effective status."""
    sub = _get_store_subscription(db, store.id)
    return SubscriptionOut.from_model(sub)


@router.get("/subscription/payments", response_model=list[StorePaymentTxOut])
def list_store_payment_transactions(
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> list[StorePaymentTxOut]:
    """Return recent VietQR payment records strictly scoped to the authenticated store (owner-only)."""
    rows = db.scalars(
        select(PaymentTransaction)
        .where(PaymentTransaction.store_id == store.id)
        .order_by(PaymentTransaction.created_at.desc(), PaymentTransaction.id.desc())
        .limit(20)
    ).all()

    order_ids = {
        int(row.payment_order_id)
        for row in rows
        if row.payment_order_id is not None
    }
    order_code_by_id: dict[int, str] = {}
    if order_ids:
        order_rows = db.execute(
            select(PaymentOrder.id, PaymentOrder.order_code).where(
                PaymentOrder.id.in_(order_ids),
                PaymentOrder.store_id == store.id,
            )
        ).all()
        order_code_by_id = {int(oid): str(code) for oid, code in order_rows}

    result: list[StorePaymentTxOut] = []
    for row in rows:
        receipt_number = (
            resolve_receipt_number(row)
            if row.status in {"applied", "refunded"}
            else (row.receipt_number or None)
        )
        order_code = (
            order_code_by_id.get(int(row.payment_order_id))
            if row.payment_order_id is not None
            else None
        )
        result.append(
            StorePaymentTxOut(
                id=row.id,
                provider=row.provider,
                amount_vnd=row.amount_vnd,
                plan_code=row.plan_code,
                status=row.status,
                transfer_content=row.transfer_content,
                payment_order_id=row.payment_order_id,
                receipt_number=receipt_number,
                order_code=order_code,
                period_start=as_utc(row.period_start),
                period_end=as_utc(row.period_end),
                created_at=as_utc(row.created_at) or row.created_at,
            )
        )
    return result


@router.get("/subscription/vietqr", response_model=VietQRPaymentIntentOut)
def get_subscription_vietqr(
    request: Request,
    plan_code: Literal["starter_monthly", "starter_yearly"] = Query(default="starter_monthly"),
    user: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> VietQRPaymentIntentOut:
    """Generate a self-contained offline EMVCo/NAPAS VietQR SVG for the selected paid plan."""
    settings = get_app_settings(request)
    is_yearly = plan_code == "starter_yearly"
    plan_row = get_plan_by_code(db, settings, plan_code)
    amount_vnd = (
        int(plan_row.price_vnd)
        if plan_row is not None
        else int(settings.price_yearly_vnd if is_yearly else settings.price_monthly_vnd)
    )
    plan_name = (
        (plan_row.name or "").strip() or ("Gói năm" if is_yearly else "Gói tháng")
        if plan_row is not None
        else ("Gói năm" if is_yearly else "Gói tháng")
    )
    bank_bin = resolve_bank_bin(settings.vietqr_bank_name, settings.vietqr_bank_bin)
    ident = (user.identifier or "").strip() or f"RP{store.id}"
    transfer_content = f"RETAILPILOT {ident}"
    emv_payload = build_vietqr_emv_payload(
        bank_bin=bank_bin,
        account_no=settings.vietqr_account_no,
        amount_vnd=amount_vnd,
        description=transfer_content,
    )
    qr_svg_data_uri = render_qr_svg_data_uri(emv_payload)
    return VietQRPaymentIntentOut(
        plan_code=plan_code,
        plan_name=plan_name,
        amount_vnd=amount_vnd,
        bank_name=settings.vietqr_bank_name,
        bank_bin=bank_bin,
        account_no=settings.vietqr_account_no,
        account_name=settings.vietqr_account_name,
        transfer_content=transfer_content,
        emv_payload=emv_payload,
        qr_svg_data_uri=qr_svg_data_uri,
    )


@router.post("/subscription/upgrade-request", response_model=SubscriptionOut)
def request_upgrade(
    payload: UpgradeRequest,
    request: Request,
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> SubscriptionOut:
    """Record a store owner's plan interest and VietQR transfer note for admin review."""
    enforce_rate_limit(
        request,
        bucket="subscription_upgrade_request",
        subject=f"store:{store.id}",
        limit=10,
        window_seconds=60,
        detail="Bạn gửi yêu cầu nâng cấp quá nhiều lần trong 1 phút. Vui lòng thử lại sau ít giây.",
    )
    sub = _get_store_subscription(db, store.id)
    now = utcnow()
    sub.upgrade_request_note = payload.resolved_note()
    sub.upgrade_requested_at = now
    sub.upgrade_rejected_reason = None
    sub.upgrade_rejected_at = None
    sub.updated_at = now
    db.add(sub)
    db.commit()
    db.refresh(sub)
    return SubscriptionOut.from_model(sub)


@router.get("/pricing", response_model=PricingResponse)
def get_pricing(request: Request, db: Session = Depends(get_db)) -> PricingResponse:
    """Return public pricing tiers from subscription_plans and environment-configured VietQR details."""
    settings = get_app_settings(request)
    public_plans = get_public_plans(db, settings)
    trial_plan = get_plan_by_code(db, settings, "trial")
    trial_days = int(trial_plan.period_days) if trial_plan is not None else 14
    trial_ai_quota = (
        int(trial_plan.ai_quota_monthly)
        if trial_plan is not None
        else int(settings.copilot_monthly_quota_trial)
    )

    monthly_plan = next(
        (plan for plan in public_plans if plan.plan_code == "starter_monthly"),
        None,
    )
    monthly_price = (
        int(monthly_plan.price_vnd)
        if monthly_plan is not None and int(monthly_plan.price_vnd) > 0
        else int(settings.price_monthly_vnd)
    )
    monthly_total = monthly_price * 12

    plans_out: list[PricingPlanOut] = []
    for plan in public_plans:
        price_vnd = int(plan.price_vnd)
        savings_pct = 0
        if (
            (plan.billing_cycle == "yearly" or plan.plan_code == "starter_yearly")
            and monthly_total > 0
        ):
            savings_pct = max(0, round((1 - (price_vnd / monthly_total)) * 100))
        features = [str(item) for item in (plan.features_json or []) if str(item).strip()]
        plans_out.append(
            PricingPlanOut(
                plan_code=plan.plan_code,
                name=plan.name,
                price_vnd=price_vnd,
                billing_cycle=plan.billing_cycle,
                savings_pct=savings_pct,
                ai_quota_monthly=int(plan.ai_quota_monthly),
                features=features,
            )
        )

    return PricingResponse(
        currency="VND",
        trial_days=trial_days,
        trial_ai_quota=trial_ai_quota,
        plans=plans_out,
        vietqr=VietQRInfoOut(
            bank_name=settings.vietqr_bank_name,
            account_no=settings.vietqr_account_no,
            account_name=settings.vietqr_account_name,
            transfer_syntax="RETAILPILOT <SĐT hoặc Email>",
        ),
    )
