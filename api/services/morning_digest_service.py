"""Proactive morning purchasing digest builder, email renderer, and scheduler runner."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import html
import logging
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from api.auth import as_utc, effective_subscription_status
from api.config import Settings
from api.models import PosConnection, Store, Subscription, User, utcnow
from api.schemas import MorningDigestPreviewOut, MorningDigestSendOut
from api.services.copilot_service import format_vnd_compact
from api.services.email_service import send_transactional_email
from api.services.feature_flags import is_feature_enabled, resolve_effective_plan_code
from src.optimizer import ScenarioParams, solve_ortools_mip

logger = logging.getLogger("retailpilot.morning_digest")

VN_TZ = timezone(timedelta(hours=7))


def _format_hour_label(hour_vn: int) -> str:
    return f"{int(hour_vn):02d}:00"


def build_morning_digest_preview(
    *,
    db: Session,
    settings: Settings,
    store: Store,
) -> MorningDigestPreviewOut:
    """Compute a live morning digest summary from the store's latest real snapshot."""
    from api.routers.dashboard import _classify_inventory_status, _prepare_horizon_context

    owner = db.scalar(select(User).where(User.id == store.owner_id))
    recipient_email = (owner.identifier or "").strip() if owner is not None else ""
    horizon_days = store.default_horizon_days if store.default_horizon_days in {7, 14, 30} else 7
    send_hour_vn = int(getattr(store, "morning_digest_hour_vn", 7) or 7)
    base_url = (settings.app_public_url or "http://127.0.0.1:8000").rstrip("/")
    cta_url = f"{base_url}/app/orders"

    ctx = _prepare_horizon_context(db, store, horizon_days)
    has_dataset = bool(ctx.items)

    low_stock_count = 0
    urgent_low_stock_2d_count = 0
    overstock_count = 0
    overstock_capital_vnd = 0.0
    for m in ctx.meta.values():
        bucket = _classify_inventory_status(m)
        if bucket == "low":
            low_stock_count += 1
            if float(m.get("days_of_cover") or 0.0) <= 2.0:
                urgent_low_stock_2d_count += 1
        elif bucket == "overstock":
            overstock_count += 1
            overstock_capital_vnd += float(m.get("capital_vnd") or 0.0)

    recommended_budget_vnd = 0.0
    if ctx.items:
        base_budget = float(store.default_budget_vnd or 6_000_000)
        budget_cap = (
            base_budget
            if horizon_days == 7
            else float(max(100_000, round(base_budget * (horizon_days / 7.0), -3)))
        )
        res = solve_ortools_mip(
            ctx.items,
            ScenarioParams(name=f"Bản tin sáng {horizon_days} ngày", budget=budget_cap),
            time_limit_ms=1000,
        )
        if res.valid:
            recommended_budget_vnd = round(float(res.kpis.get("purchase_cost") or 0.0), 2)

    missing_cost_count = 0
    if not store.is_demo_mode:
        pos_conn = db.scalar(select(PosConnection).where(PosConnection.store_id == store.id))
        diag = (
            pos_conn.last_sync_diagnostics_json
            if pos_conn and isinstance(pos_conn.last_sync_diagnostics_json, dict)
            else None
        )
        if diag:
            try:
                missing_cost_count = max(0, int(diag.get("skipped_missing_cost_count") or 0))
            except (TypeError, ValueError):
                missing_cost_count = 0

    should_send = bool(
        has_dataset and (low_stock_count > 0 or overstock_count > 0 or missing_cost_count > 0)
    )
    subject = f"[RetailPilot AI] Bản tin nhập hàng buổi sáng — {store.name}"
    if low_stock_count > 0:
        subject = f"[RetailPilot AI] {low_stock_count} mặt hàng sắp hết — {store.name}"

    return MorningDigestPreviewOut(
        store_name=store.name,
        recipient_email=recipient_email,
        enabled=bool(getattr(store, "morning_digest_enabled", False)),
        send_hour_vn=send_hour_vn,
        last_sent_date=getattr(store, "morning_digest_last_sent_date", None),
        has_dataset=has_dataset,
        should_send=should_send,
        low_stock_count=low_stock_count,
        urgent_low_stock_2d_count=urgent_low_stock_2d_count,
        overstock_count=overstock_count,
        overstock_capital_vnd=round(overstock_capital_vnd, 2),
        recommended_budget_vnd=recommended_budget_vnd,
        missing_cost_count=missing_cost_count,
        horizon_days=horizon_days,
        subject=subject,
        cta_url=cta_url,
    )


def _normalize_vnd_dots(formatted: str) -> str:
    """Use Vietnamese dots for thousands separators while preserving decimal commas (e.g. 20,4 triệu)."""
    return re.sub(r"(?<=\d),(?=\d{3}(?:[^\d]|$))", ".", formatted)


def render_morning_digest_email(preview: MorningDigestPreviewOut) -> tuple[str, str, str]:
    """Render subject, plain-text body, and clean HTML card for the morning digest email."""
    hour_str = _format_hour_label(preview.send_hour_vn)
    overstock_str = _normalize_vnd_dots(format_vnd_compact(preview.overstock_capital_vnd))
    budget_str = (
        _normalize_vnd_dots(format_vnd_compact(preview.recommended_budget_vnd))
        if preview.recommended_budget_vnd > 0
        else "0đ"
    )
    urgent_line = (
        f" (trong đó {preview.urgent_low_stock_2d_count} mặt hàng dự kiến hết trong 2 ngày)"
        if preview.urgent_low_stock_2d_count > 0
        else ""
    )

    lines = [
        f"Chào chủ tiệm {preview.store_name}!",
        "",
        "Đây là tình hình cửa hàng hôm nay từ RetailPilot AI:",
        f"- Mặt hàng sắp hết: {preview.low_stock_count} mặt hàng{urgent_line}",
        f"- Vốn trong hàng tồn nhiều: {overstock_str} ({preview.overstock_count} mặt hàng)",
        f"- Đề xuất vốn nhập ({preview.horizon_days} ngày): {budget_str}",
    ]
    if preview.missing_cost_count > 0:
        lines.append(
            f"- Dữ liệu cần bổ sung: {preview.missing_cost_count} mặt hàng thiếu giá vốn trên KiotViet"
        )
    lines.extend(
        [
            "",
            f"Xem phương án nhập hàng: {preview.cta_url}",
            "",
            "Bạn có thể bật/tắt hoặc đổi giờ nhận bản tin bất kỳ lúc nào tại mục Cài đặt → Cửa hàng & bản tin.",
        ]
    )
    body_text = "\n".join(lines)

    safe_store = html.escape(preview.store_name)
    safe_cta = html.escape(preview.cta_url, quote=True)
    missing_row = (
        f"""
        <tr>
          <td style="padding:10px 0;color:#526058;font-size:14px;border-top:1px solid #EEF1EF;">Mặt hàng thiếu giá vốn</td>
          <td style="padding:10px 0;text-align:right;font-weight:700;color:#B45309;font-size:14px;border-top:1px solid #EEF1EF;">{preview.missing_cost_count} mặt hàng</td>
        </tr>
        """
        if preview.missing_cost_count > 0
        else ""
    )
    urgent_badge = (
        f'<p style="margin:4px 0 0;font-size:12px;color:#C0362C;">{preview.urgent_low_stock_2d_count} mặt hàng dự kiến hết trong 2 ngày.</p>'
        if preview.urgent_low_stock_2d_count > 0
        else ""
    )

    body_html = f"""<!doctype html>
<html lang="vi">
<body style="margin:0;padding:24px;background:#F4F6F5;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:#111C16;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:520px;margin:0 auto;background:#FFFFFF;border:1px solid #E3E7E4;border-radius:14px;overflow:hidden;">
    <tr>
      <td style="padding:20px 24px;border-bottom:1px solid #EEF1EF;">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
          <tr>
            <td>
              <div style="font-size:15px;font-weight:700;color:#111C16;">RetailPilot AI</div>
              <div style="font-size:12px;color:#526058;margin-top:2px;">Bản tin nhập hàng buổi sáng · {safe_store}</div>
            </td>
            <td style="text-align:right;font-size:12px;font-weight:600;color:#6E7B73;">{hour_str}</td>
          </tr>
        </table>
      </td>
    </tr>
    <tr>
      <td style="padding:20px 24px;">
        <p style="margin:0 0 16px;font-size:14px;line-height:1.5;color:#111C16;">
          Chào chủ tiệm! Đây là tình hình cửa hàng hôm nay:
        </p>
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
          <tr>
            <td style="padding:10px 0;color:#526058;font-size:14px;">Mặt hàng sắp hết</td>
            <td style="padding:10px 0;text-align:right;font-weight:700;color:#C0362C;font-size:14px;">{preview.low_stock_count} mặt hàng</td>
          </tr>
          <tr>
            <td style="padding:10px 0;color:#526058;font-size:14px;border-top:1px solid #EEF1EF;">Vốn trong hàng tồn nhiều</td>
            <td style="padding:10px 0;text-align:right;font-weight:700;color:#111C16;font-size:14px;border-top:1px solid #EEF1EF;">{html.escape(overstock_str)}</td>
          </tr>
          <tr>
            <td style="padding:10px 0;color:#526058;font-size:14px;border-top:1px solid #EEF1EF;">Đề xuất vốn nhập ({preview.horizon_days} ngày)</td>
            <td style="padding:10px 0;text-align:right;font-weight:700;color:#0F7B4F;font-size:14px;border-top:1px solid #EEF1EF;">{html.escape(budget_str)}</td>
          </tr>
          {missing_row}
        </table>
        {urgent_badge}
        <div style="margin-top:20px;">
          <a href="{safe_cta}" style="display:block;text-align:center;background:#0F7B4F;color:#FFFFFF;text-decoration:none;font-weight:600;font-size:14px;padding:12px 18px;border-radius:10px;">
            Xem phương án nhập hàng
          </a>
        </div>
        <p style="margin:16px 0 0;font-size:11px;color:#6E7B73;line-height:1.5;">
          Bản tin chỉ gửi khi cửa hàng có mặt hàng cần chú ý. Bạn có thể tắt hoặc đổi giờ gửi trong mục Cài đặt.
        </p>
      </td>
    </tr>
  </table>
</body>
</html>"""

    return preview.subject, body_text, body_html


def send_store_morning_digest(
    *,
    db: Session,
    settings: Settings,
    store: Store,
    force: bool = False,
    now_utc: datetime | None = None,
) -> MorningDigestSendOut:
    """Send the morning digest email to the store owner via configured Email provider."""
    now = as_utc(now_utc) or utcnow()
    today_vn_str = now.astimezone(VN_TZ).date().isoformat()
    preview = build_morning_digest_preview(db=db, settings=settings, store=store)

    if "@" not in preview.recipient_email:
        return MorningDigestSendOut(
            sent=False,
            provider=settings.email_provider,
            recipient=preview.recipient_email,
            subject=preview.subject,
            message="Tài khoản chủ cửa hàng chưa đăng ký bằng địa chỉ email hợp lệ nên không thể gửi bản tin.",
            preview=preview,
        )

    if not force and not preview.should_send:
        return MorningDigestSendOut(
            sent=False,
            provider=settings.email_provider,
            recipient=preview.recipient_email,
            subject=preview.subject,
            message="Cửa hàng hiện chưa có cảnh báo tồn kho đáng chú ý — tạm bỏ qua để tránh làm phiền.",
            preview=preview,
        )

    subject, body_text, body_html = render_morning_digest_email(preview)
    delivery = send_transactional_email(
        settings=settings,
        recipient=preview.recipient_email,
        subject=subject,
        body_text=body_text,
        body_html=body_html,
    )

    if delivery.delivered and not force:
        store.morning_digest_last_sent_date = today_vn_str
        db.add(store)
        db.commit()
        preview.last_sent_date = today_vn_str

    if delivery.delivered:
        msg = (
            f"Đã gửi email bản tin sáng thử nghiệm tới {preview.recipient_email}."
            if force
            else f"Đã gửi bản tin buổi sáng tới {preview.recipient_email}."
        )
    else:
        logger.warning("Morning digest delivery failed for store %s via %s: %s", store.id, delivery.provider, delivery.detail)
        msg = "Chưa gửi được email bản tin sáng. Vui lòng kiểm tra cấu hình email hoặc thử lại sau."

    return MorningDigestSendOut(
        sent=delivery.delivered,
        provider=delivery.provider,
        recipient=preview.recipient_email,
        subject=subject,
        message=msg,
        preview=preview,
    )


def run_due_morning_digests(
    *,
    db: Session,
    settings: Settings,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Send morning digest emails for all opt-in stores whose VN send hour matches now."""
    now = as_utc(now_utc) or utcnow()
    now_vn = now.astimezone(VN_TZ)
    current_hour_vn = now_vn.hour
    today_vn_str = now_vn.date().isoformat()

    stores = db.scalars(
        select(Store).where(Store.morning_digest_enabled.is_(True))
    ).all()

    sent = 0
    skipped = 0
    failed = 0
    results: list[dict[str, Any]] = []

    for store in stores:
        sub = db.scalar(select(Subscription).where(Subscription.store_id == store.id))
        if sub is None or effective_subscription_status(sub) not in {"trialing", "active"}:
            skipped += 1
            continue

        if not is_feature_enabled(
            db,
            "morning_digest",
            store_id=store.id,
            plan_code=resolve_effective_plan_code(sub),
        ):
            skipped += 1
            continue

        if int(getattr(store, "morning_digest_hour_vn", 7) or 7) != current_hour_vn:
            skipped += 1
            continue

        if getattr(store, "morning_digest_last_sent_date", None) == today_vn_str:
            skipped += 1
            continue

        try:
            res = send_store_morning_digest(
                db=db,
                settings=settings,
                store=store,
                force=False,
                now_utc=now,
            )
            if res.sent:
                sent += 1
                results.append(
                    {
                        "store_id": store.id,
                        "store_name": store.name,
                        "status": "sent",
                        "recipient": res.recipient,
                    }
                )
            else:
                skipped += 1
                results.append(
                    {
                        "store_id": store.id,
                        "store_name": store.name,
                        "status": "skipped",
                        "message": res.message,
                    }
                )
        except Exception as exc:
            failed += 1
            logger.warning("Morning digest failed for store %s: %s", store.id, exc)
            results.append(
                {
                    "store_id": store.id,
                    "store_name": store.name,
                    "status": "failed",
                    "message": str(exc),
                }
            )

    return {
        "checked": len(stores),
        "sent": sent,
        "skipped": skipped,
        "failed": failed,
        "run_at_vn": now_vn.isoformat(),
        "results": results,
    }
