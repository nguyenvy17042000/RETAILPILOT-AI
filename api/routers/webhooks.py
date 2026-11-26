"""Automated VietQR bank-transfer webhooks (SePay, PayOS, generic) for instant plan activation."""
from __future__ import annotations

from datetime import datetime
import hmac
import re
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from api.auth import get_app_settings
from api.config import Settings
from api.db import get_db
from api.models import PaymentOrder, PaymentTransaction, Store, User, utcnow
from api.schemas import VietQRWebhookResponse
from api.services.billing_service import (
    CLAIMABLE_ORDER_STATUSES,
    StoreOwnerDeletedError,
    apply_verified_payment,
    extract_order_code,
    get_plan_by_code,
    is_store_owner_deleted,
    queue_payment_failed_email,
    queue_payment_success_email,
)
from api.services.rate_limit import (
    enforce_rate_limit,
    extract_client_ip,
    is_rate_limit_exceeded,
)

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


def _verify_webhook_secret(
    settings: Settings,
    authorization: str | None,
    x_webhook_secret: str | None,
) -> None:
    expected = (settings.payment_webhook_secret or "").strip()
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Webhook thanh toán tự động chưa được cấu hình khóa xác thực. Vui lòng dùng quy trình duyệt thủ công trong trang quản trị.",
        )
    provided = ""
    if x_webhook_secret and x_webhook_secret.strip():
        provided = x_webhook_secret.strip()
    elif authorization and authorization.strip():
        parts = authorization.strip().split(None, 1)
        provided = parts[1].strip() if len(parts) == 2 else parts[0].strip()

    if not provided or not hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Khóa xác thực webhook thanh toán không hợp lệ.",
        )


def _extract_transfer_fields(body: dict[str, Any], default_provider: str) -> tuple[str, str, int, str]:
    """Normalize SePay, PayOS, or generic bank-transfer webhook payloads."""
    data = body.get("data") if isinstance(body.get("data"), dict) else body
    provider = str(body.get("provider") or default_provider or "sepay").strip().lower()

    raw_id = (
        data.get("id")
        or data.get("referenceCode")
        or data.get("reference")
        or data.get("transaction_id")
        or body.get("id")
        or ""
    )
    tx_id = str(raw_id).strip()

    raw_amount = (
        data.get("transferAmount")
        or data.get("amount")
        or body.get("transferAmount")
        or body.get("amount")
        or 0
    )
    try:
        amount_vnd = int(round(float(raw_amount)))
    except (TypeError, ValueError):
        amount_vnd = 0

    content = str(
        data.get("content")
        or data.get("description")
        or body.get("content")
        or body.get("description")
        or ""
    ).strip()

    return provider, tx_id, amount_vnd, content


def _match_store_from_transfer_content(db: Session, content: str) -> Store | None:
    """Resolve single-branch Store from VietQR transfer memo (RETAILPILOT <phone/email> or RP<id>)."""
    text = (content or "").strip()
    if not text:
        return None

    # 1. Explicit store code like "RP12" or "RETAILPILOT STORE 12"
    m_store = re.search(r"\bRP[-\s]?(\d+)\b", text, re.IGNORECASE)
    if m_store:
        st = db.scalar(select(Store).where(Store.id == int(m_store.group(1))))
        if st is not None:
            return st

    # 2. Match email or phone identifier against store owners (longest-first + boundary-safe to avoid substring collision)
    owners = sorted(
        db.scalars(select(User).where(User.role == "owner")).all(),
        key=lambda u: len((u.identifier or "").strip()),
        reverse=True,
    )
    low_text = text.lower()
    tokens = {tok for tok in re.split(r"[\s,;:|/\\]+", low_text) if tok}
    digits_tokens = {re.sub(r"\D+", "", tok) for tok in tokens}
    for owner in owners:
        ident = (owner.identifier or "").strip().lower()
        if not ident:
            continue
        matched = ident in tokens or bool(
            re.search(rf"(?<![a-z0-9._+-]){re.escape(ident)}(?![a-z0-9._+-])", low_text)
        )
        if not matched:
            ident_digits = re.sub(r"\D+", "", ident)
            if len(ident_digits) >= 8 and ident_digits in digits_tokens:
                matched = True
        if matched:
            st = db.scalar(select(Store).where(Store.owner_id == owner.id).order_by(Store.id.asc()))
            if st is not None:
                return st
    return None


def _persist_non_applied_transaction(
    *,
    db: Session,
    store_id: int | None,
    payment_order_id: int | None,
    provider: str,
    tx_id: str,
    amount_vnd: int,
    content: str,
    plan_code: str | None,
    tx_status: str,
    raw_payload: dict[str, Any],
    now: datetime,
    message: str,
    order_to_mark_underpaid: PaymentOrder | None = None,
) -> tuple[VietQRWebhookResponse, bool]:
    """Persist an unmatched, underpaid, or needs_review PaymentTransaction safely under race conditions."""
    tx = PaymentTransaction(
        store_id=store_id,
        payment_order_id=payment_order_id,
        provider=provider,
        external_tx_id=tx_id,
        amount_vnd=amount_vnd,
        transfer_content=content,
        plan_code=plan_code,
        status=tx_status,
        raw_payload_json=raw_payload,
        created_at=now,
    )
    db.add(tx)
    if order_to_mark_underpaid is not None:
        order_to_mark_underpaid.status = "underpaid"
        order_to_mark_underpaid.updated_at = now
        db.add(order_to_mark_underpaid)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return (
            VietQRWebhookResponse(
                ok=True,
                status="duplicate_ignored",
                transaction_id=tx_id,
                store_id=store_id,
                plan_code=plan_code,
                message=f"Giao dịch {tx_id} đã được xử lý đồng thời trước đó — bỏ qua an toàn.",
            ),
            True,
        )

    return (
        VietQRWebhookResponse(
            ok=True,
            status=tx_status,
            transaction_id=tx_id,
            store_id=store_id,
            plan_code=plan_code,
            message=message,
        ),
        False,
    )


def process_vietqr_transfer(
    *,
    db: Session,
    settings: Settings,
    provider: str,
    tx_id: str,
    amount_vnd: int,
    content: str,
    raw_payload: dict[str, Any],
    explicit_store_id: int | None = None,
    background_tasks: BackgroundTasks | None = None,
    session_factory: sessionmaker[Session] | None = None,
) -> VietQRWebhookResponse:
    """Idempotently record a VietQR transfer and atomically activate the matching store's subscription."""
    if not tx_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Thiếu mã giao dịch (transaction id) trong payload webhook.",
        )

    # 1. Deduplicate by external bank transaction ID
    existing = db.scalar(
        select(PaymentTransaction).where(PaymentTransaction.external_tx_id == tx_id)
    )
    if existing is not None:
        return VietQRWebhookResponse(
            ok=True,
            status="duplicate_ignored",
            transaction_id=tx_id,
            store_id=existing.store_id,
            plan_code=existing.plan_code,
            message="Giao dịch này đã được xử lý trước đó.",
        )

    now = utcnow()

    # 2. Match trackable PaymentOrder by unique order_code in bank transfer memo
    order_code = extract_order_code(content)
    order: PaymentOrder | None = None
    if order_code:
        candidate = db.scalar(
            select(PaymentOrder).where(PaymentOrder.order_code == order_code)
        )
        if candidate is not None and (
            explicit_store_id is None or candidate.store_id == explicit_store_id
        ):
            order = candidate

    if order is not None:
        order_store = db.scalar(select(Store).where(Store.id == order.store_id))

        # Already finalized order or deleted/inactive owner: persist as needs_review (never drop real money, never double-activate)
        if (
            order.status in {"paid", "cancelled", "rejected"}
            or order_store is None
            or is_store_owner_deleted(db, order_store)
        ):
            reason_msg = (
                "Chủ cửa hàng đã xóa hoặc bị khóa tài khoản — giao dịch đã được ghi nhận để quản trị viên hoàn tiền."
                if order_store is None or is_store_owner_deleted(db, order_store)
                else f"Đơn {order.order_code} đã ở trạng thái '{order.status}' — giao dịch được chuyển sang chờ quản trị viên đối soát."
            )
            resp, _ = _persist_non_applied_transaction(
                db=db,
                store_id=order.store_id,
                payment_order_id=order.id,
                provider=provider,
                tx_id=tx_id,
                amount_vnd=amount_vnd,
                content=content,
                plan_code=order.plan_code,
                tx_status="needs_review",
                raw_payload=raw_payload,
                now=now,
                message=reason_msg,
            )
            return resp

        # Underpaid transfer for a matched PaymentOrder
        if amount_vnd < int(order.amount_vnd):
            received_fmt = f"{int(amount_vnd):,}đ".replace(",", ".")
            expected_fmt = f"{int(order.amount_vnd):,}đ".replace(",", ".")
            resp, was_dup = _persist_non_applied_transaction(
                db=db,
                store_id=order.store_id,
                payment_order_id=order.id,
                provider=provider,
                tx_id=tx_id,
                amount_vnd=amount_vnd,
                content=content,
                plan_code=order.plan_code,
                tx_status="ignored_underpaid",
                raw_payload=raw_payload,
                now=now,
                message=(
                    f"Số tiền chuyển khoản ({received_fmt}) thấp hơn giá trị đơn {order.order_code} "
                    f"({expected_fmt}), cần quản trị viên đối soát."
                ),
                order_to_mark_underpaid=order,
            )
            if not was_dup:
                queue_payment_failed_email(
                    db,
                    settings,
                    store=order_store,
                    reason=(
                        "Số tiền chuyển khoản thấp hơn giá trị đơn thanh toán. "
                        "Vui lòng không chuyển khoản bổ sung phần chênh lệch — hãy liên hệ bộ phận hỗ trợ "
                        "để đối soát hoặc tạo đơn thanh toán mới với đúng tổng số tiền."
                    ),
                    order_code=order.order_code,
                    received_vnd=amount_vnd,
                    expected_vnd=int(order.amount_vnd),
                    background_tasks=background_tasks,
                    session_factory=session_factory,
                )
            return resp

        # Sufficient transfer: atomically claim PaymentOrder before activating subscription
        claim_res = db.execute(
            update(PaymentOrder)
            .where(
                PaymentOrder.id == order.id,
                PaymentOrder.status.in_(CLAIMABLE_ORDER_STATUSES),
            )
            .values(status="paid", paid_at=now, updated_at=now)
            .execution_options(synchronize_session=False)
        )
        if int(claim_res.rowcount or 0) == 0:
            resp, _ = _persist_non_applied_transaction(
                db=db,
                store_id=order.store_id,
                payment_order_id=order.id,
                provider=provider,
                tx_id=tx_id,
                amount_vnd=amount_vnd,
                content=content,
                plan_code=order.plan_code,
                tx_status="needs_review",
                raw_payload=raw_payload,
                now=now,
                message=(
                    f"Đơn {order.order_code} đã được xác nhận bởi một luồng xử lý đồng thời khác — "
                    "giao dịch được ghi nhận để quản trị viên kiểm tra đối soát."
                ),
            )
            return resp

        try:
            sub, primary_tx, _receipt_no = apply_verified_payment(
                db,
                settings,
                store=order_store,
                plan_code=order.plan_code,
                amount_vnd=amount_vnd,
                period_days=int(order.period_days),
                provider=provider,
                external_tx_id=tx_id,
                transfer_content=content,
                raw_payload=raw_payload,
                order=order,
                extend_existing=True,
                now_utc=now,
            )
            db.commit()
        except StoreOwnerDeletedError:
            db.rollback()
            resp, _ = _persist_non_applied_transaction(
                db=db,
                store_id=order.store_id,
                payment_order_id=order.id,
                provider=provider,
                tx_id=tx_id,
                amount_vnd=amount_vnd,
                content=content,
                plan_code=order.plan_code,
                tx_status="needs_review",
                raw_payload=raw_payload,
                now=now,
                message="Chủ cửa hàng đã xóa hoặc bị khóa tài khoản — giao dịch đã được ghi nhận để quản trị viên hoàn tiền.",
            )
            return resp
        except IntegrityError:
            db.rollback()
            return VietQRWebhookResponse(
                ok=True,
                status="duplicate_ignored",
                transaction_id=tx_id,
                store_id=order.store_id,
                plan_code=order.plan_code,
                message=f"Giao dịch {tx_id} đã được xử lý đồng thời trước đó — bỏ qua an toàn.",
            )

        queue_payment_success_email(
            db,
            settings,
            store=order_store,
            sub=sub,
            tx=primary_tx,
            order_code=order.order_code,
            background_tasks=background_tasks,
            session_factory=session_factory,
        )
        return VietQRWebhookResponse(
            ok=True,
            status="applied",
            transaction_id=tx_id,
            store_id=order_store.id,
            plan_code=order.plan_code,
            message=f"Đã tự động kích hoạt {order.plan_code} cho cửa hàng {order_store.name} (đơn {order.order_code}).",
        )

    # 3. Legacy transfer fallback (no PaymentOrder matched)
    store = (
        db.scalar(select(Store).where(Store.id == explicit_store_id))
        if explicit_store_id is not None
        else _match_store_from_transfer_content(db, content)
    )

    if store is None:
        resp, _ = _persist_non_applied_transaction(
            db=db,
            store_id=None,
            payment_order_id=None,
            provider=provider,
            tx_id=tx_id,
            amount_vnd=amount_vnd,
            content=content,
            plan_code=None,
            tx_status="unmatched",
            raw_payload=raw_payload,
            now=now,
            message="Đã lưu giao dịch nhưng chưa khớp được cửa hàng từ nội dung chuyển khoản.",
        )
        return resp

    if is_store_owner_deleted(db, store):
        resp, _ = _persist_non_applied_transaction(
            db=db,
            store_id=store.id,
            payment_order_id=None,
            provider=provider,
            tx_id=tx_id,
            amount_vnd=amount_vnd,
            content=content,
            plan_code=None,
            tx_status="needs_review",
            raw_payload=raw_payload,
            now=now,
            message="Chủ cửa hàng đã xóa hoặc bị khóa tài khoản — giao dịch đã được ghi nhận để quản trị viên hoàn tiền.",
        )
        return resp

    yearly_plan = get_plan_by_code(db, settings, "starter_yearly")
    monthly_plan = get_plan_by_code(db, settings, "starter_monthly")
    yearly_price = (
        int(yearly_plan.price_vnd)
        if yearly_plan is not None and int(yearly_plan.price_vnd) > 0
        else int(settings.price_yearly_vnd)
    )
    monthly_price = (
        int(monthly_plan.price_vnd)
        if monthly_plan is not None and int(monthly_plan.price_vnd) > 0
        else int(settings.price_monthly_vnd)
    )
    yearly_days = (
        int(yearly_plan.period_days)
        if yearly_plan is not None and int(yearly_plan.period_days) > 0
        else 365
    )
    monthly_days = (
        int(monthly_plan.period_days)
        if monthly_plan is not None and int(monthly_plan.period_days) > 0
        else 30
    )

    plan_code: str | None = None
    period_days = 0
    if amount_vnd >= yearly_price:
        plan_code = "starter_yearly"
        period_days = yearly_days
    elif amount_vnd >= monthly_price:
        plan_code = "starter_monthly"
        period_days = monthly_days

    if plan_code is None:
        resp, was_dup = _persist_non_applied_transaction(
            db=db,
            store_id=store.id,
            payment_order_id=None,
            provider=provider,
            tx_id=tx_id,
            amount_vnd=amount_vnd,
            content=content,
            plan_code=None,
            tx_status="ignored_underpaid",
            raw_payload=raw_payload,
            now=now,
            message="Số tiền chuyển khoản thấp hơn mức gói tối thiểu, cần quản trị viên kiểm tra.",
        )
        if not was_dup:
            queue_payment_failed_email(
                db,
                settings,
                store=store,
                reason=(
                    "Số tiền chuyển khoản thấp hơn mức gói dịch vụ tối thiểu. "
                    "Vui lòng không chuyển khoản bổ sung phần chênh lệch — hãy liên hệ bộ phận hỗ trợ "
                    "để đối soát hoặc tạo đơn thanh toán mới trên hệ thống."
                ),
                received_vnd=amount_vnd,
                expected_vnd=monthly_price,
                background_tasks=background_tasks,
                session_factory=session_factory,
            )
        return resp

    try:
        sub, primary_tx, _receipt_no = apply_verified_payment(
            db,
            settings,
            store=store,
            plan_code=plan_code,
            amount_vnd=amount_vnd,
            period_days=period_days,
            provider=provider,
            external_tx_id=tx_id,
            transfer_content=content,
            raw_payload=raw_payload,
            extend_existing=True,
            now_utc=now,
        )
        db.commit()
    except StoreOwnerDeletedError:
        db.rollback()
        resp, _ = _persist_non_applied_transaction(
            db=db,
            store_id=store.id,
            payment_order_id=None,
            provider=provider,
            tx_id=tx_id,
            amount_vnd=amount_vnd,
            content=content,
            plan_code=plan_code,
            tx_status="needs_review",
            raw_payload=raw_payload,
            now=now,
            message="Chủ cửa hàng đã xóa hoặc bị khóa tài khoản — giao dịch đã được ghi nhận để quản trị viên hoàn tiền.",
        )
        return resp
    except IntegrityError:
        db.rollback()
        return VietQRWebhookResponse(
            ok=True,
            status="duplicate_ignored",
            transaction_id=tx_id,
            store_id=store.id,
            plan_code=plan_code,
            message=f"Giao dịch {tx_id} đã được xử lý đồng thời trước đó — bỏ qua an toàn.",
        )

    queue_payment_success_email(
        db,
        settings,
        store=store,
        sub=sub,
        tx=primary_tx,
        background_tasks=background_tasks,
        session_factory=session_factory,
    )
    return VietQRWebhookResponse(
        ok=True,
        status="applied",
        transaction_id=tx_id,
        store_id=store.id,
        plan_code=plan_code,
        message=f"Đã tự động kích hoạt {plan_code} cho cửa hàng {store.name}.",
    )


@router.post("/vietqr", response_model=VietQRWebhookResponse)
def receive_vietqr_webhook(
    body: dict[str, Any],
    request: Request,
    background_tasks: BackgroundTasks,
    authorization: str | None = Header(default=None),
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
    db: Session = Depends(get_db),
) -> VietQRWebhookResponse:
    """Receive incoming VietQR bank-transfer webhook from SePay or PayOS and auto-activate plan."""
    client_ip = extract_client_ip(request)
    settings = get_app_settings(request)
    limited, retry_after = is_rate_limit_exceeded(
        request,
        bucket="webhook_auth_fail",
        subject=client_ip,
        limit=20,
        window_seconds=60,
    )
    if limited:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Quá nhiều lần xác thực webhook thanh toán thất bại. Vui lòng thử lại sau ít phút.",
            headers={"Retry-After": str(retry_after)},
        )

    try:
        _verify_webhook_secret(settings, authorization, x_webhook_secret)
    except HTTPException as exc:
        if exc.status_code in {status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN}:
            enforce_rate_limit(
                request,
                bucket="webhook_auth_fail",
                subject=client_ip,
                limit=20,
                window_seconds=60,
                detail="Quá nhiều lần xác thực webhook thanh toán thất bại. Vui lòng thử lại sau ít phút.",
            )
        raise

    webhook_limit = int(getattr(settings, "webhook_rate_limit_per_min", 120) or 120)
    enforce_rate_limit(
        request,
        bucket="webhook_vietqr",
        subject=client_ip,
        limit=webhook_limit,
        window_seconds=60,
        detail="Quá nhiều yêu cầu webhook thanh toán trong 1 phút. Vui lòng thử lại sau.",
    )

    provider, tx_id, amount_vnd, content = _extract_transfer_fields(
        body, settings.payment_webhook_provider
    )
    return process_vietqr_transfer(
        db=db,
        settings=settings,
        provider=provider,
        tx_id=tx_id,
        amount_vnd=amount_vnd,
        content=content,
        raw_payload=body,
        background_tasks=background_tasks,
        session_factory=getattr(request.app.state, "session_factory", None),
    )
