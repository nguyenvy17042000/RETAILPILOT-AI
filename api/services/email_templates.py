"""Shared responsive Vietnamese HTML and plain-text lifecycle email templates for RetailPilot AI."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import html
from typing import Any

VN_TZ = timezone(timedelta(hours=7))

SUPPORTED_LIFECYCLE_EMAIL_TYPES = frozenset(
    {
        "verify_email",
        "welcome",
        "reset_password",
        "password_changed",
        "email_change_otp",
        "email_changed",
        "account_deleted",
        "security_alert",
        "payment_success",
        "payment_failed",
        "trial_ending",
        "subscription_expiring",
        "subscription_expired",
        "refund_status_updated",
        "support_ticket_reply",
    }
)

_REFUND_STATUS_META: dict[str, tuple[str, str, str, str]] = {
    "open": (
        "Đã tiếp nhận yêu cầu hoàn tiền",
        "Đang chờ xem xét",
        "Chúng tôi đã tiếp nhận yêu cầu hoàn tiền cho cửa hàng của bạn và sẽ kiểm tra, phản hồi trong thời gian sớm nhất.",
        "neutral",
    ),
    "approved": (
        "Yêu cầu hoàn tiền đã được phê duyệt",
        "Đã phê duyệt — chờ chuyển khoản hoàn",
        "Yêu cầu hoàn tiền của bạn đã được phê duyệt. Bộ phận kế toán sẽ thực hiện chuyển khoản hoàn tiền về tài khoản ngân hàng bạn đã cung cấp.",
        "success",
    ),
    "refunded": (
        "Đã hoàn tất chuyển khoản hoàn tiền",
        "Đã hoàn tiền",
        "Khoản hoàn tiền cho giao dịch của cửa hàng bạn đã được chuyển khoản hoàn tất. Bạn có thể kiểm tra tài khoản ngân hàng nhận tiền và tải lại biên nhận có dấu xác nhận hoàn tiền trong mục Cài đặt → Gói cước & hỗ trợ.",
        "success",
    ),
    "rejected": (
        "Yêu cầu hoàn tiền chưa được chấp thuận",
        "Từ chối",
        "Rất tiếc, yêu cầu hoàn tiền của bạn chưa đáp ứng điều kiện phê duyệt. Vui lòng xem ghi chú chi tiết từ quản trị viên bên dưới.",
        "warning",
    ),
}


def format_vn_datetime(dt: datetime | None = None) -> str:
    """Format a datetime in Vietnam time (GMT+7) as DD/MM/YYYY HH:MM (GMT+7)."""
    current = dt if dt is not None else datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    vn_dt = current.astimezone(VN_TZ)
    return vn_dt.strftime("%d/%m/%Y %H:%M (GMT+7)")


def _clean_text(value: Any, default: str = "") -> str:
    text = str(value).strip() if value is not None else ""
    return text or default


def _clean_subject(subject: str) -> str:
    return " ".join((subject or "").replace("\r", " ").replace("\n", " ").split())[:255]


def _clean_ttl(value: Any, default: int) -> int:
    try:
        parsed = int(value)
        return parsed if parsed > 0 else default
    except (TypeError, ValueError):
        return default


def _parse_optional_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(round(value))
    text = str(value).strip().lower()
    for suffix in ("vnđ", "vnd", "đ", "d"):
        if text.endswith(suffix):
            text = text[: -len(suffix)].strip()
            break
    text = text.replace(",", "").replace(".", "").replace(" ", "")
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        return None


def _clean_non_negative_int(value: Any, default: int = 0) -> int:
    parsed = _parse_optional_int(value)
    if parsed is None:
        return default
    return max(0, parsed)


def _format_vnd(value: Any) -> str:
    parsed = _parse_optional_int(value)
    if parsed is None:
        return _clean_text(value, "0đ")
    return f"{parsed:,}đ".replace(",", ".")


def _safe_http_url(raw_url: Any) -> str:
    url = _clean_text(raw_url)
    if url.lower().startswith(("http://", "https://")):
        return url
    return ""


def _esc(value: Any) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def _render_detail_rows(rows: list[tuple[str, str]]) -> str:
    """Render clean hairline key-value rows inside a subtle bordered panel."""
    if not rows:
        return ""
    tr_parts: list[str] = []
    for idx, (label, value) in enumerate(rows):
        border_style = "border-top:1px solid #EEF1EF;" if idx > 0 else ""
        tr_parts.append(
            f"""
            <tr>
              <td style="padding:10px 0;{border_style}color:#526058;font-size:13px;line-height:1.5;vertical-align:top;width:40%;">{_esc(label)}</td>
              <td style="padding:10px 0;{border_style}color:#111C16;font-size:13px;font-weight:600;line-height:1.5;text-align:right;word-break:break-word;">{_esc(value)}</td>
            </tr>
            """
        )
    return f"""
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin:18px 0;background:#FAFBF9;border:1px solid #E3E7E4;border-radius:10px;padding:4px 16px;">
          {''.join(tr_parts)}
        </table>
    """


def _render_otp_box(otp_code: str, caption: str) -> str:
    return f"""
        <div style="margin:22px 0;padding:20px 16px;background:#F2F8F5;border:1px solid #CFE5D8;border-radius:10px;text-align:center;">
          <div style="font-size:12px;color:#526058;margin-bottom:8px;">{_esc(caption)}</div>
          <div style="font-family:'SFMono-Regular',Consolas,'Liberation Mono',Menlo,monospace;font-size:30px;font-weight:700;letter-spacing:8px;color:#0F7B4F;line-height:1.2;">
            {_esc(otp_code)}
          </div>
        </div>
    """


def _render_cta_button(label: str, url: str) -> str:
    safe_url = _safe_http_url(url)
    if not safe_url:
        return ""
    escaped_url = _esc(safe_url)
    return f"""
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin:22px 0 12px;">
          <tr>
            <td align="center">
              <a href="{escaped_url}" style="display:inline-block;background-color:#0F7B4F;color:#FFFFFF;text-decoration:none;font-weight:600;font-size:14px;line-height:1.2;padding:13px 26px;border-radius:10px;">
                {_esc(label)}
              </a>
            </td>
          </tr>
        </table>
    """


def _render_fallback_url(url: str) -> str:
    safe_url = _safe_http_url(url)
    if not safe_url:
        return ""
    escaped_url = _esc(safe_url)
    return f"""
        <p style="margin:12px 0 0;font-size:12px;line-height:1.6;color:#526058;">
          Nếu nút bấm không hoạt động, hãy sao chép và dán liên kết sau vào trình duyệt:
        </p>
        <p style="margin:6px 0 0;padding:10px 12px;background:#F6F7F6;border:1px solid #E3E7E4;border-radius:8px;font-size:12px;line-height:1.5;word-break:break-all;">
          <a href="{escaped_url}" style="color:#0F7B4F;text-decoration:none;">{escaped_url}</a>
        </p>
    """


def _render_callout(message: str, *, tone: str = "neutral") -> str:
    if tone == "warning":
        bg = "#FEF7EC"
        border = "#F3D9B1"
        color = "#7C4A03"
    elif tone == "success":
        bg = "#F2F8F5"
        border = "#CFE5D8"
        color = "#0F7B4F"
    else:
        bg = "#F6F7F6"
        border = "#E3E7E4"
        color = "#526058"
    return f"""
        <div style="margin:18px 0 0;padding:12px 14px;background:{bg};border:1px solid {border};border-radius:10px;font-size:13px;line-height:1.6;color:{color};">
          {_esc(message)}
        </div>
    """


def _wrap_html_email(
    *,
    title: str,
    subtitle: str,
    content_html: str,
    preheader: str = "",
) -> str:
    safe_preheader = _esc(preheader)
    preheader_block = (
        f'<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:transparent;">{safe_preheader}</div>'
        if preheader
        else ""
    )
    return f"""<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1.0" />
  <title>{_esc(title)}</title>
</head>
<body style="margin:0;padding:0;background-color:#F6F7F6;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,'Helvetica Neue',Arial,sans-serif;color:#111C16;-webkit-font-smoothing:antialiased;">
  {preheader_block}
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#F6F7F6;padding:28px 14px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:560px;margin:0 auto;background-color:#FFFFFF;border:1px solid #E3E7E4;border-radius:14px;overflow:hidden;">
          <tr>
            <td style="background-color:#0F7B4F;padding:20px 26px;">
              <div style="font-size:17px;font-weight:700;letter-spacing:-0.01em;color:#FFFFFF;">RetailPilot AI</div>
              <div style="font-size:12px;color:#DCF2E7;margin-top:3px;">{_esc(subtitle)}</div>
            </td>
          </tr>
          <tr>
            <td style="padding:26px;">
              <h1 style="margin:0 0 14px;font-size:20px;line-height:1.35;font-weight:700;color:#111C16;">{_esc(title)}</h1>
              {content_html}
            </td>
          </tr>
          <tr>
            <td style="padding:16px 26px;background-color:#FAFBF9;border-top:1px solid #E3E7E4;">
              <p style="margin:0;font-size:12px;line-height:1.6;color:#6E7B73;">
                Email này được gửi tự động từ hệ thống bảo mật và vận hành RetailPilot AI. Vui lòng không trả lời trực tiếp email này.
              </p>
              <p style="margin:6px 0 0;font-size:11px;line-height:1.5;color:#6E7B73;">
                RetailPilot AI — Nền tảng hỗ trợ quyết định nhập hàng &amp; quản trị kho cho cửa hàng bán lẻ.
              </p>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""


def render_lifecycle_email(email_type: str, context: dict[str, Any]) -> tuple[str, str, str]:
    """Render (subject, body_text, body_html) for a lifecycle or billing email."""
    kind = (email_type or "").strip().lower()
    ctx = context or {}
    full_name = _clean_text(ctx.get("full_name"), "bạn")

    if kind == "verify_email":
        otp_code = _clean_text(ctx.get("otp_code"))
        ttl_minutes = _clean_ttl(ctx.get("ttl_minutes"), 5)
        subject = _clean_subject("[RetailPilot AI] Mã xác minh email tài khoản")
        body_text = "\n".join(
            [
                f"Xin chào {full_name},",
                "",
                "Cảm ơn bạn đã đăng ký tài khoản RetailPilot AI.",
                f"Mã xác minh email của bạn là: {otp_code}",
                "",
                f"Mã có hiệu lực trong {ttl_minutes} phút và chỉ sử dụng một lần.",
                "Vì lý do bảo mật, vui lòng không chia sẻ mã này cho bất kỳ ai.",
                "Nếu bạn không thực hiện đăng ký này, hãy bỏ qua email.",
            ]
        )
        content_html = (
            f'<p style="margin:0 0 12px;font-size:14px;line-height:1.65;color:#111C16;">Xin chào <strong>{_esc(full_name)}</strong>,</p>'
            '<p style="margin:0;font-size:14px;line-height:1.65;color:#111C16;">'
            "Vui lòng nhập mã xác minh gồm 6 chữ số bên dưới để hoàn tất kích hoạt địa chỉ email cho tài khoản RetailPilot AI của bạn:"
            "</p>"
            + _render_otp_box(otp_code, "Mã xác minh tài khoản")
            + f'<p style="margin:0;font-size:13px;line-height:1.6;color:#526058;">Mã có hiệu lực trong <strong>{ttl_minutes} phút</strong> và chỉ sử dụng được một lần.</p>'
            + _render_callout(
                "Không chia sẻ mã xác minh này với bất kỳ ai. Nếu bạn không yêu cầu tạo tài khoản, bạn có thể an tâm bỏ qua email này."
            )
        )
        body_html = _wrap_html_email(
            title="Xác minh địa chỉ email",
            subtitle="Xác thực tài khoản mới",
            content_html=content_html,
            preheader=f"Mã xác minh tài khoản RetailPilot AI có hiệu lực trong {ttl_minutes} phút.",
        )
        return subject, body_text, body_html

    if kind == "welcome":
        store_name = _clean_text(ctx.get("store_name"), "cửa hàng của bạn")
        app_url = _safe_http_url(ctx.get("app_url"))
        subject = _clean_subject(f"[RetailPilot AI] Chào mừng {store_name} đến với RetailPilot AI")
        lines = [
            f"Xin chào {full_name},",
            "",
            f"Email của bạn đã được xác minh thành công cho không gian cửa hàng {store_name} trên RetailPilot AI.",
            "",
            "Các bước tiếp theo để bắt đầu:",
            "1. Kết nối gian hàng KiotViet để đồng bộ dữ liệu bán hàng & tồn kho.",
            "2. Gói dùng thử miễn phí 14 ngày sẽ tự động kích hoạt ngay khi lần đồng bộ dữ liệu đầu tiên hoàn tất.",
            "3. Xem cảnh báo hàng sắp hết, hàng tồn nhiều và phương án nhập hàng tối ưu vốn.",
        ]
        if app_url:
            lines.extend(["", "Truy cập RetailPilot AI tại đây:", app_url])
        body_text = "\n".join(lines)
        content_html = (
            f'<p style="margin:0 0 12px;font-size:14px;line-height:1.65;color:#111C16;">Xin chào <strong>{_esc(full_name)}</strong>,</p>'
            f'<p style="margin:0 0 14px;font-size:14px;line-height:1.65;color:#111C16;">'
            f"Địa chỉ email của bạn đã được xác minh thành công. Không gian làm việc cho <strong>{_esc(store_name)}</strong> đã sẵn sàng."
            "</p>"
            '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin:14px 0;background:#FAFBF9;border:1px solid #E3E7E4;border-radius:10px;padding:14px 16px;">'
            '<tr><td style="padding:4px 0;font-size:13px;line-height:1.6;color:#111C16;"><strong>1. Kết nối dữ liệu bán hàng:</strong> Kết nối gian hàng KiotViet để đồng bộ trực tiếp hóa đơn và tồn kho.</td></tr>'
            '<tr><td style="padding:4px 0;font-size:13px;line-height:1.6;color:#111C16;"><strong>2. Kích hoạt 14 ngày dùng thử:</strong> Thời hạn dùng thử chỉ bắt đầu tính sau lần đồng bộ dữ liệu thật đầu tiên.</td></tr>'
            '<tr><td style="padding:4px 0;font-size:13px;line-height:1.6;color:#111C16;"><strong>3. Ra quyết định nhập hàng:</strong> Theo dõi mặt hàng sắp hết, vốn tồn kho và đề xuất đặt hàng tối ưu.</td></tr>'
            "</table>"
            + _render_cta_button("Bắt đầu kết nối cửa hàng", app_url)
            + _render_fallback_url(app_url)
        )
        body_html = _wrap_html_email(
            title="Chào mừng bạn đến với RetailPilot AI",
            subtitle=f"Không gian cửa hàng · {store_name}",
            content_html=content_html,
            preheader=f"Tài khoản {store_name} đã sẵn sàng kết nối dữ liệu và dùng thử 14 ngày.",
        )
        return subject, body_text, body_html

    if kind == "reset_password":
        reset_url = _safe_http_url(ctx.get("reset_url")) or _clean_text(ctx.get("reset_url"))
        ttl_minutes = _clean_ttl(ctx.get("ttl_minutes"), 15)
        subject = _clean_subject("[RetailPilot AI] Liên kết đặt lại mật khẩu")
        body_text = "\n".join(
            [
                f"Xin chào {full_name},",
                "",
                "Chúng tôi nhận được yêu cầu đặt lại mật khẩu cho tài khoản RetailPilot AI của bạn.",
                "Hãy mở liên kết dưới đây để tạo mật khẩu mới:",
                reset_url,
                "",
                f"Liên kết có hiệu lực trong {ttl_minutes} phút và chỉ sử dụng một lần.",
                "Nếu bạn không yêu cầu đặt lại mật khẩu, hãy bỏ qua email này — tài khoản của bạn vẫn an toàn.",
            ]
        )
        content_html = (
            f'<p style="margin:0 0 12px;font-size:14px;line-height:1.65;color:#111C16;">Xin chào <strong>{_esc(full_name)}</strong>,</p>'
            '<p style="margin:0;font-size:14px;line-height:1.65;color:#111C16;">'
            "Chúng tôi đã nhận được yêu cầu đặt lại mật khẩu cho tài khoản RetailPilot AI của bạn. Nhấn nút bên dưới để thiết lập mật khẩu mới:"
            "</p>"
            + _render_cta_button("Đặt lại mật khẩu", reset_url)
            + f'<p style="margin:6px 0 0;font-size:13px;line-height:1.6;color:#526058;text-align:center;">Liên kết có hiệu lực trong <strong>{ttl_minutes} phút</strong> và chỉ dùng một lần.</p>'
            + _render_fallback_url(reset_url)
            + _render_callout(
                "Nếu bạn không thực hiện yêu cầu này, vui lòng bỏ qua email. Mật khẩu hiện tại của bạn sẽ không bị thay đổi."
            )
        )
        body_html = _wrap_html_email(
            title="Đặt lại mật khẩu tài khoản",
            subtitle="Khôi phục quyền truy cập",
            content_html=content_html,
            preheader=f"Liên kết đặt lại mật khẩu RetailPilot AI có hiệu lực trong {ttl_minutes} phút.",
        )
        return subject, body_text, body_html

    if kind == "password_changed":
        changed_at_vn = _clean_text(ctx.get("changed_at_vn"), format_vn_datetime())
        ip_address = _clean_text(ctx.get("ip_address"))
        app_url = _safe_http_url(ctx.get("app_url"))
        subject = _clean_subject("[RetailPilot AI] Mật khẩu tài khoản vừa được thay đổi")
        details: list[tuple[str, str]] = [("Thời gian thực hiện", changed_at_vn)]
        if ip_address:
            details.append(("Địa chỉ IP", ip_address))
        lines = [
            f"Xin chào {full_name},",
            "",
            "Mật khẩu tài khoản RetailPilot AI của bạn vừa được thay đổi thành công.",
            f"- Thời gian: {changed_at_vn}",
        ]
        if ip_address:
            lines.append(f"- Địa chỉ IP: {ip_address}")
        lines.extend(
            [
                "",
                "Để đảm bảo an toàn, các phiên đăng nhập khác đã được tự động đăng xuất.",
                "Nếu bạn không thực hiện thay đổi này, hãy đặt lại mật khẩu ngay lập tức.",
            ]
        )
        if app_url:
            lines.extend(["", f"Mở trang bảo mật: {app_url}"])
        body_text = "\n".join(lines)
        content_html = (
            f'<p style="margin:0 0 12px;font-size:14px;line-height:1.65;color:#111C16;">Xin chào <strong>{_esc(full_name)}</strong>,</p>'
            '<p style="margin:0;font-size:14px;line-height:1.65;color:#111C16;">'
            "Mật khẩu đăng nhập tài khoản RetailPilot AI của bạn vừa được cập nhật. Các phiên đăng nhập trên thiết bị khác đã được thu hồi để bảo vệ cửa hàng của bạn."
            "</p>"
            + _render_detail_rows(details)
            + _render_cta_button("Kiểm tra tài khoản", app_url)
            + _render_callout(
                "Nếu bạn không thực hiện thay đổi mật khẩu này, hãy sử dụng chức năng Quên mật khẩu trên trang đăng nhập để khôi phục quyền kiểm soát tài khoản ngay lập tức.",
                tone="warning",
            )
        )
        body_html = _wrap_html_email(
            title="Mật khẩu đã được thay đổi",
            subtitle="Thông báo bảo mật tài khoản",
            content_html=content_html,
            preheader="Mật khẩu tài khoản RetailPilot AI của bạn vừa được cập nhật.",
        )
        return subject, body_text, body_html

    if kind == "email_change_otp":
        otp_code = _clean_text(ctx.get("otp_code"))
        new_email = _clean_text(ctx.get("new_email"))
        ttl_minutes = _clean_ttl(ctx.get("ttl_minutes"), 5)
        subject = _clean_subject("[RetailPilot AI] Mã xác minh đổi địa chỉ email")
        body_text = "\n".join(
            [
                f"Xin chào {full_name},",
                "",
                f"Bạn vừa yêu cầu đổi email đăng nhập RetailPilot AI sang địa chỉ: {new_email}",
                f"Mã xác minh đổi email của bạn là: {otp_code}",
                "",
                f"Mã có hiệu lực trong {ttl_minutes} phút và chỉ sử dụng một lần.",
                "Nếu bạn không yêu cầu thay đổi này, hãy bỏ qua email và kiểm tra lại mật khẩu tài khoản.",
            ]
        )
        content_html = (
            f'<p style="margin:0 0 12px;font-size:14px;line-height:1.65;color:#111C16;">Xin chào <strong>{_esc(full_name)}</strong>,</p>'
            f'<p style="margin:0;font-size:14px;line-height:1.65;color:#111C16;">'
            f"Bạn đang yêu cầu chuyển địa chỉ email đăng nhập sang <strong>{_esc(new_email)}</strong>. "
            "Vui lòng nhập mã xác minh bên dưới để xác nhận sở hữu hộp thư mới:"
            "</p>"
            + _render_otp_box(otp_code, "Mã xác minh đổi email")
            + f'<p style="margin:0;font-size:13px;line-height:1.6;color:#526058;">Mã có hiệu lực trong <strong>{ttl_minutes} phút</strong> và chỉ dùng một lần.</p>'
            + _render_callout(
                "Không chia sẻ mã này cho bất kỳ ai. Nếu bạn không thực hiện yêu cầu đổi email, hãy bỏ qua thư này."
            )
        )
        body_html = _wrap_html_email(
            title="Xác minh đổi địa chỉ email",
            subtitle="Cập nhật thông tin tài khoản",
            content_html=content_html,
            preheader=f"Mã xác minh đổi email sang {new_email} có hiệu lực trong {ttl_minutes} phút.",
        )
        return subject, body_text, body_html

    if kind == "email_changed":
        old_email = _clean_text(ctx.get("old_email"))
        new_email = _clean_text(ctx.get("new_email"))
        is_old_recipient = bool(ctx.get("is_old_recipient", False))
        changed_at_vn = _clean_text(ctx.get("changed_at_vn"), format_vn_datetime())
        subject = _clean_subject("[RetailPilot AI] Địa chỉ email đăng nhập đã được cập nhật")
        details = [
            ("Email trước đây", old_email),
            ("Email mới", new_email),
            ("Thời gian cập nhật", changed_at_vn),
        ]
        if is_old_recipient:
            body_text = "\n".join(
                [
                    f"Xin chào {full_name},",
                    "",
                    "Địa chỉ email đăng nhập tài khoản RetailPilot AI của bạn vừa được thay đổi:",
                    f"- Email trước đây: {old_email}",
                    f"- Email mới: {new_email}",
                    f"- Thời gian: {changed_at_vn}",
                    "",
                    "Các phiên đăng nhập trên thiết bị khác đã bị thu hồi.",
                    "Từ thời điểm này, thông báo hệ thống sẽ được gửi tới địa chỉ email mới.",
                    "Nếu bạn không thực hiện thay đổi này, vui lòng liên hệ quản trị viên RetailPilot AI ngay lập tức.",
                ]
            )
            content_html = (
                f'<p style="margin:0 0 12px;font-size:14px;line-height:1.65;color:#111C16;">Xin chào <strong>{_esc(full_name)}</strong>,</p>'
                '<p style="margin:0;font-size:14px;line-height:1.65;color:#111C16;">'
                "Địa chỉ email đăng nhập tài khoản RetailPilot AI gắn với hộp thư này vừa được chuyển sang một địa chỉ mới:"
                "</p>"
                + _render_detail_rows(details)
                + _render_callout(
                    "Nếu bạn không ủy quyền thay đổi này, hãy kiểm tra lại quyền truy cập hộp thư và thông báo ngay cho bộ phận quản trị RetailPilot AI.",
                    tone="warning",
                )
            )
        else:
            body_text = "\n".join(
                [
                    f"Xin chào {full_name},",
                    "",
                    "Địa chỉ email mới của bạn đã được xác nhận làm email đăng nhập chính trên RetailPilot AI:",
                    f"- Email trước đây: {old_email}",
                    f"- Email mới: {new_email}",
                    f"- Thời gian: {changed_at_vn}",
                    "",
                    "Từ nay, hãy sử dụng địa chỉ email mới này để đăng nhập và nhận thông báo từ hệ thống.",
                ]
            )
            content_html = (
                f'<p style="margin:0 0 12px;font-size:14px;line-height:1.65;color:#111C16;">Xin chào <strong>{_esc(full_name)}</strong>,</p>'
                '<p style="margin:0;font-size:14px;line-height:1.65;color:#111C16;">'
                "Địa chỉ email này đã được xác minh và cập nhật thành công làm email đăng nhập chính cho tài khoản RetailPilot AI của bạn."
                "</p>"
                + _render_detail_rows(details)
                + _render_callout(
                    "Các phiên đăng nhập trên những thiết bị khác đã được đăng xuất để đảm bảo an toàn. Bạn hãy dùng email mới cho những lần đăng nhập tiếp theo."
                )
            )
        body_html = _wrap_html_email(
            title="Địa chỉ email đã được cập nhật",
            subtitle="Thông báo bảo mật tài khoản",
            content_html=content_html,
            preheader="Địa chỉ email đăng nhập RetailPilot AI của bạn vừa được thay đổi.",
        )
        return subject, body_text, body_html

    if kind == "account_deleted":
        deleted_at_vn = _clean_text(ctx.get("deleted_at_vn"), format_vn_datetime())
        subject = _clean_subject("[RetailPilot AI] Xác nhận đã xóa tài khoản")
        details = [
            ("Trạng thái tài khoản", "Đã xóa vĩnh viễn"),
            ("Thời gian hoàn tất", deleted_at_vn),
        ]
        body_text = "\n".join(
            [
                f"Xin chào {full_name},",
                "",
                f"Yêu cầu xóa tài khoản RetailPilot AI của bạn đã được xử lý hoàn tất vào lúc {deleted_at_vn}.",
                "",
                "Các dữ liệu đã được gỡ bỏ ngay lập tức:",
                "- Thông tin hồ sơ cá nhân và toàn bộ phiên đăng nhập trên mọi thiết bị.",
                "- Khóa kết nối KiotViet, lịch đồng bộ tự động và bản tin buổi sáng.",
                "- Dữ liệu bán hàng/tồn kho, kết quả dự báo bán hàng và dữ liệu vận hành cửa hàng.",
                "",
                "Theo quy định kế toán và phòng chống lạm dụng hệ thống, chúng tôi chỉ lưu giữ tối thiểu hồ sơ giao dịch thanh toán (nếu có) và mã bảo mật ẩn danh chống dùng thử lặp lại.",
                "",
                "Cảm ơn bạn đã tin tưởng và trải nghiệm RetailPilot AI.",
            ]
        )
        content_html = (
            f'<p style="margin:0 0 12px;font-size:14px;line-height:1.65;color:#111C16;">Xin chào <strong>{_esc(full_name)}</strong>,</p>'
            '<p style="margin:0;font-size:14px;line-height:1.65;color:#111C16;">'
            "Yêu cầu xóa tài khoản RetailPilot AI của bạn đã được hoàn tất. Mọi phiên đăng nhập đã bị thu hồi và kết nối cửa hàng đã được ngắt hoàn toàn."
            "</p>"
            + _render_detail_rows(details)
            + '<p style="margin:14px 0 6px;font-size:13px;font-weight:600;color:#111C16;">Dữ liệu đã được xóa ngay lập tức:</p>'
            + '<ul style="margin:0 0 14px;padding-left:20px;font-size:13px;line-height:1.65;color:#526058;">'
            + "<li>Thông tin cá nhân, mật khẩu và toàn bộ phiên đăng nhập.</li>"
            + "<li>Thông tin kết nối KiotViet, lịch đồng bộ tự động và bản tin buổi sáng.</li>"
            + "<li>Dữ liệu bán hàng/tồn kho, kết quả dự báo bán hàng và lịch sử hỏi đáp Trợ lý AI.</li>"
            + "</ul>"
            + _render_callout(
                "Hồ sơ giao dịch thanh toán (nếu phát sinh) và mã bảo mật ẩn danh chống dùng thử lặp lại được lưu tối thiểu theo nghĩa vụ kế toán và vận hành. Cảm ơn bạn đã đồng hành cùng RetailPilot AI."
            )
        )
        body_html = _wrap_html_email(
            title="Xác nhận xóa tài khoản",
            subtitle="Hoàn tất yêu cầu quản lý dữ liệu",
            content_html=content_html,
            preheader="Tài khoản RetailPilot AI và dữ liệu cửa hàng của bạn đã được xóa.",
        )
        return subject, body_text, body_html

    if kind == "security_alert":
        alert_title = _clean_text(ctx.get("alert_title"), "Hoạt động bảo mật đáng chú ý")
        alert_detail = _clean_text(
            ctx.get("alert_detail"),
            "Hệ thống vừa ghi nhận một sự kiện bảo mật quan trọng trên tài khoản RetailPilot AI của bạn.",
        )
        occurred_at_vn = _clean_text(ctx.get("occurred_at_vn"), format_vn_datetime())
        ip_address = _clean_text(ctx.get("ip_address"))
        app_url = _safe_http_url(ctx.get("app_url"))
        subject = _clean_subject(f"[RetailPilot AI] Cảnh báo bảo mật: {alert_title}")
        details: list[tuple[str, str]] = [
            ("Sự kiện", alert_title),
            ("Thời gian ghi nhận", occurred_at_vn),
        ]
        if ip_address:
            details.append(("Địa chỉ IP", ip_address))
        lines = [
            f"Xin chào {full_name},",
            "",
            f"Cảnh báo bảo mật: {alert_title}",
            alert_detail,
            "",
            f"- Thời gian: {occurred_at_vn}",
        ]
        if ip_address:
            lines.append(f"- Địa chỉ IP: {ip_address}")
        lines.extend(
            [
                "",
                "Nếu bạn không nhận ra hoạt động này, hãy đổi mật khẩu và kiểm tra danh sách thiết bị đang đăng nhập ngay lập tức.",
            ]
        )
        if app_url:
            lines.extend(["", f"Kiểm tra tài khoản: {app_url}"])
        body_text = "\n".join(lines)
        content_html = (
            f'<p style="margin:0 0 12px;font-size:14px;line-height:1.65;color:#111C16;">Xin chào <strong>{_esc(full_name)}</strong>,</p>'
            + _render_callout(alert_detail, tone="warning")
            + _render_detail_rows(details)
            + _render_cta_button("Kiểm tra bảo mật tài khoản", app_url)
            + _render_fallback_url(app_url)
            + '<p style="margin:14px 0 0;font-size:13px;line-height:1.6;color:#526058;">'
            "Nếu đây là thao tác của bạn, bạn có thể bỏ qua thông báo này. Nếu không, hãy đổi mật khẩu và đăng xuất các thiết bị lạ ngay lập tức."
            "</p>"
        )
        body_html = _wrap_html_email(
            title=alert_title,
            subtitle="Cảnh báo bảo mật tài khoản",
            content_html=content_html,
            preheader=f"Cảnh báo bảo mật RetailPilot AI: {alert_title}",
        )
        return subject, body_text, body_html

    if kind == "payment_success":
        store_name = _clean_text(ctx.get("store_name"), "cửa hàng của bạn")
        plan_label = _clean_text(ctx.get("plan_label"), "Gói dịch vụ")
        amount_display = _format_vnd(ctx.get("amount_vnd"))
        tx_id = _clean_text(ctx.get("tx_id"))
        receipt_number = _clean_text(ctx.get("receipt_number"))
        order_code = _clean_text(ctx.get("order_code"))
        period_end_vn = _clean_text(ctx.get("period_end_vn"))
        billing_url = _safe_http_url(ctx.get("billing_url"))

        subject = _clean_subject(f"[RetailPilot AI] Đã kích hoạt {plan_label} cho {store_name}")
        details: list[tuple[str, str]] = [
            ("Cửa hàng", store_name),
            ("Gói dịch vụ", plan_label),
            ("Số tiền thanh toán", amount_display),
        ]
        if tx_id:
            details.append(("Mã giao dịch", tx_id))
        if receipt_number:
            details.append(("Số biên nhận", receipt_number))
        if order_code:
            details.append(("Mã đơn thanh toán", order_code))
        if period_end_vn:
            details.append(("Hiệu lực đến", period_end_vn))

        lines = [
            f"Xin chào {full_name},",
            "",
            f"Thanh toán cho cửa hàng {store_name} đã được xác nhận thành công. Gói {plan_label} đã được kích hoạt ngay lập tức.",
            "",
        ]
        for label, value in details:
            lines.append(f"- {label}: {value}")
        lines.extend(
            [
                "",
                "Bạn có thể xem lịch sử thanh toán và tải biên nhận điện tử (PDF) bất kỳ lúc nào trong mục Cài đặt → Gói cước & hỗ trợ.",
                "RetailPilot AI không tự động thu phí gia hạn ngoài ý muốn.",
            ]
        )
        if billing_url:
            lines.extend(["", f"Xem gói dịch vụ & tải biên nhận: {billing_url}"])
        lines.extend(["", "Cảm ơn bạn đã đồng hành cùng RetailPilot AI."])
        body_text = "\n".join(lines)

        content_html = (
            f'<p style="margin:0 0 12px;font-size:14px;line-height:1.65;color:#111C16;">Xin chào <strong>{_esc(full_name)}</strong>,</p>'
            f'<p style="margin:0;font-size:14px;line-height:1.65;color:#111C16;">'
            f"Hệ thống đã xác nhận thanh toán cho cửa hàng <strong>{_esc(store_name)}</strong> và kích hoạt <strong>{_esc(plan_label)}</strong> thành công."
            "</p>"
            + _render_detail_rows(details)
            + _render_cta_button("Xem gói dịch vụ & tải biên nhận", billing_url)
            + _render_fallback_url(billing_url)
            + _render_callout(
                "Biên nhận thanh toán điện tử (PDF) đã sẵn sàng trong mục Cài đặt → Gói cước & hỗ trợ. RetailPilot AI không tự động trừ tiền gia hạn ngoài ý muốn.",
                tone="success",
            )
        )
        body_html = _wrap_html_email(
            title="Thanh toán thành công",
            subtitle=f"Xác nhận kích hoạt · {store_name}",
            content_html=content_html,
            preheader=f"Đã kích hoạt {plan_label} cho {store_name} ({amount_display}).",
        )
        return subject, body_text, body_html

    if kind == "payment_failed":
        store_name = _clean_text(ctx.get("store_name"), "cửa hàng của bạn")
        reason = _clean_text(ctx.get("reason"), "Giao dịch chưa thể đối soát tự động.")
        order_code = _clean_text(ctx.get("order_code"))
        received_int = _parse_optional_int(ctx.get("received_vnd"))
        expected_int = _parse_optional_int(ctx.get("expected_vnd"))
        is_underpaid = received_int is not None and expected_int is not None
        raw_cta_url = ctx.get("billing_url") or ctx.get("checkout_url")
        if isinstance(raw_cta_url, str) and raw_cta_url.strip().rstrip("/").endswith("/app/checkout"):
            base_part = raw_cta_url.strip().rstrip("/")[: -len("/app/checkout")]
            raw_cta_url = f"{base_part}/app/settings?section=billing"
        billing_url = _safe_http_url(raw_cta_url)

        if is_underpaid:
            subject = _clean_subject(f"[RetailPilot AI] Giao dịch chưa đủ số tiền cho {store_name}")
            title_text = "Giao dịch thanh toán chưa đủ số tiền"
            guidance_text = (
                "Lưu ý quan trọng: Vui lòng KHÔNG chuyển khoản bù phần tiền thiếu. "
                "Hệ thống chỉ đối soát tự động theo từng giao dịch đủ số tiền; "
                "hãy liên hệ bộ phận hỗ trợ RetailPilot AI để được đối soát thủ công, "
                "hoặc tạo một đơn thanh toán mới với đúng số tiền yêu cầu."
            )
        else:
            subject = _clean_subject(f"[RetailPilot AI] Chưa thể xác nhận thanh toán cho {store_name}")
            title_text = "Chưa thể xác nhận thanh toán"
            guidance_text = (
                "Nếu bạn đã chuyển khoản thành công từ ngân hàng, vui lòng kiểm tra lại mã đơn thanh toán "
                "hoặc liên hệ bộ phận hỗ trợ RetailPilot AI để được đối soát thủ công. "
                "Bạn cũng có thể tạo đơn thanh toán mới với đúng số tiền và nội dung chuyển khoản."
            )

        details = [("Cửa hàng", store_name)]
        if order_code:
            details.append(("Mã đơn thanh toán", order_code))
        if received_int is not None:
            details.append(("Số tiền đã nhận", _format_vnd(received_int)))
        if expected_int is not None:
            details.append(("Số tiền yêu cầu", _format_vnd(expected_int)))
        if is_underpaid and expected_int > received_int:
            details.append(("Chênh lệch còn thiếu", _format_vnd(expected_int - received_int)))
        details.append(("Lý do", reason))

        lines = [
            f"Xin chào {full_name},",
            "",
            f"Hệ thống chưa thể kích hoạt gói dịch vụ cho cửa hàng {store_name} từ giao dịch thanh toán vừa ghi nhận.",
            "",
        ]
        for label, value in details:
            lines.append(f"- {label}: {value}")
        lines.extend(["", guidance_text])
        if billing_url:
            lines.extend(["", f"Kiểm tra gói cước & thanh toán: {billing_url}"])
        body_text = "\n".join(lines)

        content_html = (
            f'<p style="margin:0 0 12px;font-size:14px;line-height:1.65;color:#111C16;">Xin chào <strong>{_esc(full_name)}</strong>,</p>'
            f'<p style="margin:0;font-size:14px;line-height:1.65;color:#111C16;">'
            f"Hệ thống chưa thể hoàn tất kích hoạt gói dịch vụ cho cửa hàng <strong>{_esc(store_name)}</strong> từ giao dịch thanh toán gần nhất."
            "</p>"
            + _render_detail_rows(details)
            + _render_callout(guidance_text, tone="warning")
            + _render_cta_button("Kiểm tra gói cước & thanh toán", billing_url)
            + _render_fallback_url(billing_url)
        )
        body_html = _wrap_html_email(
            title=title_text,
            subtitle=f"Thông báo thanh toán · {store_name}",
            content_html=content_html,
            preheader=f"Giao dịch thanh toán cho {store_name} cần kiểm tra lại.",
        )
        return subject, body_text, body_html

    if kind == "trial_ending":
        store_name = _clean_text(ctx.get("store_name"), "cửa hàng của bạn")
        days_remaining = _clean_non_negative_int(ctx.get("days_remaining"), 0)
        trial_end_vn = _clean_text(ctx.get("trial_end_vn"))
        checkout_url = _safe_http_url(ctx.get("checkout_url"))

        if days_remaining == 1:
            subject = _clean_subject(f"[RetailPilot AI] Dùng thử của {store_name} chỉ còn 1 ngày")
            title_text = "Gói dùng thử chỉ còn 1 ngày"
        elif days_remaining > 0:
            subject = _clean_subject(
                f"[RetailPilot AI] Dùng thử của {store_name} còn {days_remaining} ngày"
            )
            title_text = f"Gói dùng thử còn {days_remaining} ngày"
        else:
            subject = _clean_subject(f"[RetailPilot AI] Gói dùng thử của {store_name} sắp kết thúc")
            title_text = "Gói dùng thử sắp kết thúc"

        details = [
            ("Cửa hàng", store_name),
            ("Gói hiện tại", "Dùng thử miễn phí 14 ngày"),
            ("Thời gian còn lại", f"{days_remaining} ngày"),
        ]
        if trial_end_vn:
            details.append(("Thời điểm kết thúc", trial_end_vn))

        lines = [
            f"Xin chào {full_name},",
            "",
            (
                f"Thời gian dùng thử miễn phí của cửa hàng {store_name} còn {days_remaining} ngày"
                + (f" (kết thúc vào {trial_end_vn})." if trial_end_vn else ".")
            ),
            "",
        ]
        for label, value in details:
            lines.append(f"- {label}: {value}")
        lines.extend(
            [
                "",
                "Nâng cấp gói ngay giúp đồng bộ KiotViet, dự báo nhu cầu và Trợ lý AI tiếp tục hoạt động liền mạch không gián đoạn.",
                "RetailPilot AI không tự động thu phí sau khi hết dùng thử — bạn hoàn toàn chủ động quyết định.",
            ]
        )
        if checkout_url:
            lines.extend(["", f"Nâng cấp gói dịch vụ: {checkout_url}"])
        body_text = "\n".join(lines)

        content_html = (
            f'<p style="margin:0 0 12px;font-size:14px;line-height:1.65;color:#111C16;">Xin chào <strong>{_esc(full_name)}</strong>,</p>'
            f'<p style="margin:0;font-size:14px;line-height:1.65;color:#111C16;">'
            f"Gói dùng thử miễn phí của cửa hàng <strong>{_esc(store_name)}</strong> sắp kết thúc. "
            "Hãy nâng cấp sớm để duy trì liên tục đồng bộ KiotViet, dự báo nhu cầu bán hàng và Trợ lý AI."
            "</p>"
            + _render_detail_rows(details)
            + _render_cta_button("Nâng cấp gói ngay", checkout_url)
            + _render_fallback_url(checkout_url)
            + _render_callout(
                "RetailPilot AI không tự động trừ tiền sau khi hết hạn dùng thử. Bạn chỉ thanh toán khi chủ động lựa chọn gói dịch vụ phù hợp.",
                tone="warning" if days_remaining <= 1 else "neutral",
            )
        )
        body_html = _wrap_html_email(
            title=title_text,
            subtitle=f"Nhắc nhở dùng thử · {store_name}",
            content_html=content_html,
            preheader=(
                f"Gói dùng thử cho {store_name} kết thúc vào {trial_end_vn}."
                if trial_end_vn
                else f"Gói dùng thử cho {store_name} sắp kết thúc."
            ),
        )
        return subject, body_text, body_html

    if kind == "subscription_expiring":
        store_name = _clean_text(ctx.get("store_name"), "cửa hàng của bạn")
        plan_label = _clean_text(ctx.get("plan_label"), "Gói dịch vụ")
        days_remaining = _clean_non_negative_int(ctx.get("days_remaining"), 0)
        period_end_vn = _clean_text(ctx.get("period_end_vn"))
        checkout_url = _safe_http_url(ctx.get("checkout_url"))

        if days_remaining > 0:
            subject = _clean_subject(
                f"[RetailPilot AI] {plan_label} của {store_name} sẽ hết hạn sau {days_remaining} ngày"
            )
            title_text = f"Gói dịch vụ sắp hết hạn ({days_remaining} ngày)"
        else:
            subject = _clean_subject(f"[RetailPilot AI] {plan_label} của {store_name} sắp hết hạn")
            title_text = "Gói dịch vụ sắp hết hạn"

        details = [
            ("Cửa hàng", store_name),
            ("Gói hiện tại", plan_label),
            ("Thời gian còn lại", f"{days_remaining} ngày"),
        ]
        if period_end_vn:
            details.append(("Ngày hết hạn", period_end_vn))

        lines = [
            f"Xin chào {full_name},",
            "",
            (
                f"{plan_label} của cửa hàng {store_name} sẽ hết hạn sau {days_remaining} ngày"
                + (f" (vào lúc {period_end_vn})." if period_end_vn else ".")
            ),
            "",
        ]
        for label, value in details:
            lines.append(f"- {label}: {value}")
        lines.extend(
            [
                "",
                "Khi gia hạn sớm, toàn bộ số ngày còn lại của chu kỳ hiện tại sẽ được cộng dồn trọn vẹn vào thời hạn mới — không bị mất ngày nào.",
                "RetailPilot AI không tự động trừ tiền gia hạn.",
            ]
        )
        if checkout_url:
            lines.extend(["", f"Gia hạn gói ngay: {checkout_url}"])
        body_text = "\n".join(lines)

        content_html = (
            f'<p style="margin:0 0 12px;font-size:14px;line-height:1.65;color:#111C16;">Xin chào <strong>{_esc(full_name)}</strong>,</p>'
            f'<p style="margin:0;font-size:14px;line-height:1.65;color:#111C16;">'
            f"<strong>{_esc(plan_label)}</strong> của cửa hàng <strong>{_esc(store_name)}</strong> sắp đến ngày hết hạn. "
            "Bạn có thể gia hạn sớm ngay hôm nay để không làm gián đoạn hoạt động đồng bộ và lập đơn nhập hàng."
            "</p>"
            + _render_detail_rows(details)
            + _render_cta_button("Gia hạn gói ngay", checkout_url)
            + _render_fallback_url(checkout_url)
            + _render_callout(
                "Toàn bộ số ngày còn lại trong chu kỳ hiện tại sẽ được cộng dồn đầy đủ khi bạn gia hạn sớm. Hệ thống không tự động thu phí gia hạn.",
                tone="warning" if days_remaining <= 3 else "neutral",
            )
        )
        body_html = _wrap_html_email(
            title=title_text,
            subtitle=f"Nhắc nhở gia hạn · {store_name}",
            content_html=content_html,
            preheader=(
                f"{plan_label} của {store_name} sẽ hết hạn vào {period_end_vn}."
                if period_end_vn
                else f"{plan_label} của {store_name} sắp hết hạn."
            ),
        )
        return subject, body_text, body_html

    if kind == "subscription_expired":
        store_name = _clean_text(ctx.get("store_name"), "cửa hàng của bạn")
        plan_label = _clean_text(ctx.get("plan_label"), "Gói dịch vụ")
        expired_at_vn = _clean_text(ctx.get("expired_at_vn"), format_vn_datetime())
        checkout_url = _safe_http_url(ctx.get("checkout_url"))

        subject = _clean_subject(f"[RetailPilot AI] {plan_label} của {store_name} đã hết hạn")
        details = [
            ("Cửa hàng", store_name),
            ("Gói dịch vụ", plan_label),
            ("Trạng thái hiện tại", "Đã hết hạn (chế độ chỉ xem)"),
            ("Thời điểm hết hạn", expired_at_vn),
        ]

        lines = [
            f"Xin chào {full_name},",
            "",
            f"{plan_label} của cửa hàng {store_name} đã hết hạn vào lúc {expired_at_vn}.",
            "",
        ]
        for label, value in details:
            lines.append(f"- {label}: {value}")
        lines.extend(
            [
                "",
                "Dữ liệu cửa hàng của bạn vẫn được lưu giữ an toàn. Bạn vẫn có thể đăng nhập để:",
                "- Xem lại lịch sử cửa hàng, báo cáo tổng quan và toàn bộ đơn nhập hàng trước đây.",
                "- Tải lại các tệp xuất đơn nhập hàng cũ và biên nhận thanh toán (PDF).",
                "- Gia hạn gói dịch vụ bất kỳ lúc nào để mở lại đầy đủ tính năng.",
                "",
                "Các tính năng đồng bộ KiotViet, tạo dự báo nhu cầu mới, tối ưu đơn nhập hàng mới và hỏi đáp mới với Trợ lý AI sẽ tạm dừng cho đến khi gói được gia hạn.",
            ]
        )
        if checkout_url:
            lines.extend(["", f"Gia hạn gói để tiếp tục sử dụng: {checkout_url}"])
        body_text = "\n".join(lines)

        content_html = (
            f'<p style="margin:0 0 12px;font-size:14px;line-height:1.65;color:#111C16;">Xin chào <strong>{_esc(full_name)}</strong>,</p>'
            f'<p style="margin:0;font-size:14px;line-height:1.65;color:#111C16;">'
            f"<strong>{_esc(plan_label)}</strong> của cửa hàng <strong>{_esc(store_name)}</strong> đã hết hạn và tài khoản hiện đã chuyển sang chế độ chỉ xem."
            "</p>"
            + _render_detail_rows(details)
            + '<p style="margin:14px 0 6px;font-size:13px;font-weight:600;color:#111C16;">Dữ liệu của bạn vẫn an toàn và luôn sẵn sàng truy cập:</p>'
            + '<ul style="margin:0 0 14px;padding-left:20px;font-size:13px;line-height:1.65;color:#526058;">'
            + "<li>Xem lại lịch sử hoạt động cửa hàng, tồn kho và danh sách đơn nhập hàng đã tạo.</li>"
            + "<li>Tải lại các tệp xuất đơn nhập hàng trước đây và biên nhận thanh toán (PDF).</li>"
            + "<li>Gia hạn gói dịch vụ bất kỳ lúc nào để mở lại ngay đồng bộ KiotViet, dự báo nhu cầu và Trợ lý AI.</li>"
            + "</ul>"
            + _render_cta_button("Gia hạn gói ngay", checkout_url)
            + _render_fallback_url(checkout_url)
            + _render_callout(
                "Các tính năng đồng bộ KiotViet, tạo dự báo mới, tối ưu đơn nhập hàng mới và hỏi đáp mới với Trợ lý AI hiện đang tạm dừng. Toàn bộ lịch sử cửa hàng và tệp xuất đơn nhập hàng cũ của bạn vẫn truy cập bình thường.",
                tone="neutral",
            )
        )
        body_html = _wrap_html_email(
            title="Gói dịch vụ đã hết hạn",
            subtitle=f"Trạng thái gói dịch vụ · {store_name}",
            content_html=content_html,
            preheader=f"{plan_label} của {store_name} đã hết hạn — lịch sử cửa hàng và tệp xuất đơn nhập hàng cũ vẫn truy cập bình thường.",
        )
        return subject, body_text, body_html

    if kind == "refund_status_updated":
        store_name = _clean_text(ctx.get("store_name"), "cửa hàng của bạn")
        status_raw = _clean_text(ctx.get("status"), "open")
        status_key = status_raw.lower()
        amount_display = _format_vnd(ctx.get("amount_vnd"))
        receipt_number = _clean_text(ctx.get("receipt_number"))
        admin_note = _clean_text(ctx.get("admin_note"))
        billing_url = _safe_http_url(ctx.get("billing_url"))

        title_text, status_label, intro_text, callout_tone = _REFUND_STATUS_META.get(
            status_key,
            (
                "Cập nhật trạng thái yêu cầu hoàn tiền",
                status_raw,
                "Trạng thái yêu cầu hoàn tiền của cửa hàng bạn vừa được cập nhật.",
                "neutral",
            ),
        )
        subject = _clean_subject(f"[RetailPilot AI] {title_text} — {store_name}")

        details = [
            ("Cửa hàng", store_name),
            ("Trạng thái yêu cầu", status_label),
            ("Số tiền hoàn", amount_display),
        ]
        if receipt_number:
            details.append(("Số biên nhận", receipt_number))
        if admin_note:
            details.append(("Ghi chú từ quản trị viên", admin_note))

        lines = [
            f"Xin chào {full_name},",
            "",
            intro_text,
            "",
        ]
        for label, value in details:
            lines.append(f"- {label}: {value}")
        if billing_url:
            lines.extend(["", f"Xem chi tiết thanh toán & hoàn tiền: {billing_url}"])
        body_text = "\n".join(lines)

        closing_note = (
            f"Ghi chú từ bộ phận quản trị: {admin_note}"
            if admin_note
            else "Bạn có thể theo dõi đầy đủ trạng thái yêu cầu hoàn tiền và lịch sử thanh toán trong mục Cài đặt → Gói cước & hỗ trợ."
        )
        content_html = (
            f'<p style="margin:0 0 12px;font-size:14px;line-height:1.65;color:#111C16;">Xin chào <strong>{_esc(full_name)}</strong>,</p>'
            f'<p style="margin:0;font-size:14px;line-height:1.65;color:#111C16;">{_esc(intro_text)}</p>'
            + _render_detail_rows(details)
            + _render_callout(closing_note, tone=callout_tone)
            + _render_cta_button("Xem lịch sử thanh toán", billing_url)
            + _render_fallback_url(billing_url)
        )
        body_html = _wrap_html_email(
            title=title_text,
            subtitle=f"Yêu cầu hoàn tiền · {store_name}",
            content_html=content_html,
            preheader=f"{title_text} ({amount_display}) cho {store_name}.",
        )
        return subject, body_text, body_html

    if kind == "support_ticket_reply":
        recipient_name = _clean_text(ctx.get("recipient_name"), full_name)
        store_name = _clean_text(ctx.get("store_name"), "cửa hàng của bạn")
        ticket_code = _clean_text(ctx.get("ticket_code"))
        ticket_subject = _clean_text(ctx.get("subject"), "Yêu cầu hỗ trợ")
        status_label = _clean_text(ctx.get("status_label"), "Chờ phản hồi từ bạn")
        raw_preview = " ".join(_clean_text(ctx.get("reply_preview")).split())
        reply_preview = (
            raw_preview[:357].rstrip() + "..."
            if len(raw_preview) > 360
            else raw_preview
        )
        action_url = _safe_http_url(ctx.get("action_url"))

        code_prefix = f"{ticket_code} — " if ticket_code else ""
        subject = _clean_subject(
            f"[RetailPilot AI] Phản hồi yêu cầu hỗ trợ {code_prefix}{ticket_subject}"
        )

        details: list[tuple[str, str]] = [("Cửa hàng", store_name)]
        if ticket_code:
            details.append(("Mã yêu cầu", ticket_code))
        details.append(("Tiêu đề", ticket_subject))
        if status_label:
            details.append(("Trạng thái hiện tại", status_label))

        lines = [
            f"Xin chào {recipient_name},",
            "",
            f"Đội ngũ hỗ trợ RetailPilot AI vừa phản hồi yêu cầu hỗ trợ của cửa hàng {store_name}.",
            "",
        ]
        for label, value in details:
            lines.append(f"- {label}: {value}")
        if reply_preview:
            lines.extend(["", "Nội dung phản hồi:", reply_preview])
        if action_url:
            lines.extend(["", f"Xem chi tiết và trả lời trực tiếp trên ứng dụng: {action_url}"])
        lines.extend(
            [
                "",
                "Vui lòng phản hồi trực tiếp trong mục Cài đặt → Gói cước & hỗ trợ trên ứng dụng để đội ngũ hỗ trợ theo dõi liền mạch.",
            ]
        )
        body_text = "\n".join(lines)

        content_html = (
            f'<p style="margin:0 0 12px;font-size:14px;line-height:1.65;color:#111C16;">Xin chào <strong>{_esc(recipient_name)}</strong>,</p>'
            f'<p style="margin:0;font-size:14px;line-height:1.65;color:#111C16;">'
            f"Đội ngũ hỗ trợ RetailPilot AI vừa gửi phản hồi cho yêu cầu hỗ trợ của cửa hàng <strong>{_esc(store_name)}</strong>."
            "</p>"
            + _render_detail_rows(details)
            + (
                _render_callout(f"Nội dung phản hồi: {reply_preview}", tone="success")
                if reply_preview
                else ""
            )
            + _render_cta_button("Xem và trả lời yêu cầu", action_url)
            + _render_fallback_url(action_url)
            + _render_callout(
                "Vui lòng phản hồi trực tiếp trong mục Cài đặt → Gói cước & hỗ trợ trên ứng dụng để đội ngũ hỗ trợ theo dõi liền mạch.",
                tone="neutral",
            )
        )
        body_html = _wrap_html_email(
            title="Phản hồi yêu cầu hỗ trợ",
            subtitle=f"Hỗ trợ khách hàng · {ticket_code or store_name}",
            content_html=content_html,
            preheader=(
                f"Phản hồi mới cho yêu cầu {ticket_code}: {ticket_subject}"
                if ticket_code
                else f"Phản hồi mới cho yêu cầu hỗ trợ: {ticket_subject}"
            ),
        )
        return subject, body_text, body_html

    raise ValueError(f"Unsupported lifecycle email_type: {email_type!r}")


def render_pos_sync_failed_email(
    store_name: str,
    reason: str,
    settings_url: str,
) -> tuple[str, str, str]:
    """Render (subject, body_text, body_html) for a nightly KiotViet sync failure alert."""
    clean_store = _clean_text(store_name, "cửa hàng của bạn")
    clean_reason = _clean_text(
        reason,
        "Hệ thống tạm thời chưa thể kết nối tới gian hàng KiotViet trong phiên đồng bộ đêm nay.",
    )
    safe_url = _safe_http_url(settings_url)

    subject = _clean_subject(
        f"[RetailPilot AI] Đồng bộ KiotViet ban đêm chưa thành công — {clean_store}"
    )
    details: list[tuple[str, str]] = [
        ("Cửa hàng", clean_store),
        ("Trạng thái", "Chưa hoàn tất đồng bộ tự động"),
        ("Chi tiết", clean_reason),
    ]

    lines = [
        f"Chào chủ tiệm {clean_store},",
        "",
        f"Phiên đồng bộ dữ liệu KiotViet tự động ban đêm cho {clean_store} chưa thành công.",
        "",
    ]
    for label, value in details:
        lines.append(f"- {label}: {value}")
    lines.extend(
        [
            "",
            "Dữ liệu bán hàng và tồn kho gần nhất của cửa hàng vẫn được giữ nguyên an toàn.",
            "Bạn vui lòng mở mục Cài đặt → Kết nối KiotViet để kiểm tra lại thông tin kết nối và bấm đồng bộ lại.",
        ]
    )
    if safe_url:
        lines.extend(["", f"Kiểm tra kết nối KiotViet tại đây: {safe_url}"])
    body_text = "\n".join(lines)

    content_html = (
        f'<p style="margin:0 0 12px;font-size:14px;line-height:1.65;color:#111C16;">Chào chủ tiệm <strong>{_esc(clean_store)}</strong>,</p>'
        f'<p style="margin:0;font-size:14px;line-height:1.65;color:#111C16;">'
        f"Phiên đồng bộ dữ liệu KiotViet tự động ban đêm cho cửa hàng <strong>{_esc(clean_store)}</strong> chưa hoàn tất."
        "</p>"
        + _render_detail_rows(details)
        + _render_callout(
            "Dữ liệu bán hàng và tồn kho trước đó của cửa hàng vẫn được giữ nguyên an toàn. Bạn có thể kiểm tra lại kết nối KiotViet và bấm đồng bộ lại bất kỳ lúc nào.",
            tone="warning",
        )
        + _render_cta_button("Kiểm tra kết nối KiotViet", safe_url)
        + _render_fallback_url(safe_url)
    )
    body_html = _wrap_html_email(
        title="Đồng bộ KiotViet ban đêm chưa thành công",
        subtitle=f"Thông báo đồng bộ · {clean_store}",
        content_html=content_html,
        preheader=f"Phiên đồng bộ KiotViet tự động của {clean_store} cần kiểm tra lại.",
    )
    return subject, body_text, body_html
