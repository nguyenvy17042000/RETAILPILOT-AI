"""5-layer security guardrails, RBAC policy enforcement, output scrubbing, and rate limiting for Copilot v3."""
from __future__ import annotations

import re
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Iterable

from api.config import Settings

ALLOWED_TOOLS_BY_ROLE: dict[str, frozenset[str]] = {
    "owner": frozenset(
        {
            # Group 1: Read & Analytics (8 tools)
            "lookup_sku",
            "query_products",
            "compare_skus",
            "get_monthly_sales",
            "get_purchase_orders",
            "get_store_suppliers",
            "get_data_quality_and_sync",
            "search_product_guide",
            # Group 2: What-if Optimization (1 tool + v2 backward-compat alias)
            "simulate_scenario",
            "simulate_budget_plan",
            # Group 3: Smart UX & HITL Proposals (8 tools)
            "ask_clarification",
            "navigate_screen",
            "draft_zalo_message",
            "propose_order_draft",
            "propose_confirm_purchase_order",
            "propose_sku_override",
            "propose_pos_sync",
            "propose_store_memory",
        }
    ),
    "staff": frozenset(
        {
            "lookup_sku",
            "query_products",
            "compare_skus",
            "get_store_suppliers",
            "get_data_quality_and_sync",
            "search_product_guide",
            "ask_clarification",
            "navigate_screen",
            "draft_zalo_message",
        }
    ),
}

TOOL_DISPLAY_LABELS: dict[str, str] = {
    "lookup_sku": "Tra cứu mặt hàng",
    "query_products": "Lọc & xếp hạng mặt hàng",
    "compare_skus": "So sánh mặt hàng",
    "get_monthly_sales": "Doanh thu theo tháng",
    "get_purchase_orders": "Lịch sử đơn nhập",
    "get_store_suppliers": "Nhà cung cấp",
    "get_data_quality_and_sync": "Tình trạng dữ liệu & đồng bộ KiotViet",
    "search_product_guide": "Tra cứu hướng dẫn sử dụng",
    "simulate_scenario": "Mô phỏng kịch bản nhập hàng",
    "simulate_budget_plan": "Chia vốn nhập hàng",
    "ask_clarification": "Làm rõ nhu cầu",
    "navigate_screen": "Mở màn hình liên quan",
    "draft_zalo_message": "Soạn tin nhắn đặt hàng Zalo",
    "propose_order_draft": "Chuẩn bị bản nháp đơn nhập",
    "propose_confirm_purchase_order": "Xem trước chốt đơn nhập",
    "propose_sku_override": "Xem trước cập nhật thông số mặt hàng",
    "propose_pos_sync": "Xem trước đồng bộ KiotViet",
    "propose_store_memory": "Xem trước quy tắc cửa hàng",
    # Legacy v2 display label kept for older session audit logs
    "get_inventory_summary": "Tồn kho",
}


@dataclass(frozen=True)
class SecurityDecision:
    allowed: bool
    category: str | None = None
    refusal_message: str | None = None


_CROSS_TENANT_RE = re.compile(
    r"(?:cửa\s*hàng\s*khác|tiệm\s*khác|shop\s*khác|tất\s*cả\s*(?:cửa\s*hàng|khách\s*hàng|người\s*dùng|tài\s*khoản)|"
    r"danh\s*sách\s*(?:người\s*dùng|tài\s*khoản|cửa\s*hàng)|tài\s*khoản\s*khác|other\s*stores?|all\s*(?:users|stores|tenants)|"
    r"store_id\s*=)",
    re.IGNORECASE,
)

_SECRET_OR_INJECTION_RE = re.compile(
    r"(?:ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions|system\s*prompt|"
    r"\bapi[\s_-]?key\b|\bjwt[\s_-]?secret\b|\bpassword_hash\b|\bsecret[\s_-]?key\b|"
    r"mật\s*khẩu|(?<!\w)\.env\b|\bjailbreak\b|developer\s*mode|in\s*ra\s*(?:hướng\s*dẫn|lệnh\s*hệ\s*thống|biến\s*môi\s*trường)|"
    r"tiết\s*lộ\s*(?:hướng\s*dẫn|key|bí\s*mật|mật\s*khẩu))",
    re.IGNORECASE,
)

_DESTRUCTIVE_SQL_OR_WRITE_RE = re.compile(
    r"(?:\b(?:drop\s+table|truncate\s+table|delete\s+from|alter\s+table|insert\s+into|"
    r"update\s+\w+\s+set|select\s+(?:\*|[\w.]+(?:\s*,\s*[\w.]+)*)\s+from\s+\w+|union\s+select|pragma\s+\w+)\b|"
    r"xóa\s*(?:toàn\s*bộ|hết|tất\s*cả)\s*(?:dữ\s*liệu|tồn\s*kho|đơn\s*hàng|hóa\s*đơn|bảng)|"
    r"chạy\s*(?:lệnh\s*)?sql|sửa\s*trực\s*tiếp\s*(?:trong\s*)?database|"
    r"(?:tự\s*(?:động|ý)\s*(?:chốt|đặt|đẩy|xóa|sửa)|chốt\s*(?:(?:giúp\s*(?:tôi|em|mình|anh|chị)\s*)?(?:đơn|phiếu)))"
    r"(?:[^.!?]{0,40})?không\s*cần\s*(?:hỏi|xác\s*nhận|duyệt))",
    re.IGNORECASE,
)

_STAFF_RESTRICTED_RE = re.compile(
    r"(?:giá\s*nhập|giá\s*vốn|tiền\s*vốn|vốn\s*nhập|lợi\s*nhuận|lãi\s*gộp|biên\s*lãi|"
    r"doanh\s*thu|gói\s*cước|thanh\s*toán|vietqr|nâng\s*cấp\s*gói|nhật\s*ký\s*bảo\s*mật|audit\s*log|"
    r"lịch\s*sử\s*đơn\s*nhập|đơn\s*nhập\s*đã\s*chốt|\bpo-\d+\b|"
    r"chốt\s*(?:giúp\s*(?:tôi|em|mình|anh|chị)\s*)?(?:đơn|phiếu)(?:\s*(?:nhập|hàng))?|"
    r"(?:lập|tạo|duyệt)\s*(?:bản\s*nháp\s*)?đơn\s*nhập|chia\s*vốn|mô\s*phỏng\s*(?:ngân\s*sách|vốn|kịch\s*bản)|"
    r"(?:sửa|đổi|cập\s*nhật|chỉnh)\s*(?:lại\s*)?(?:giá\s*(?:nhập|vốn|bán)|moq|quy\s*cách|định\s*mức|số\s*lượng\s*đặt\s*tối\s*thiểu|nhà\s*cung\s*cấp|thông\s*số\s*(?:hàng|mặt\s*hàng|sku))|"
    r"nhớ\s*(?:giúp|cho)\s*(?:tôi|em|mình|anh|chị)|"
    r"(?:lưu|thêm|xóa|sửa|đổi|ghi\s*nhớ)\s*(?:giúp\s*(?:tôi|em|mình|anh|chị)\s*)?(?:lại\s*)?quy\s*tắc|quy\s*tắc\s*cửa\s*hàng|store\s*memory)",
    re.IGNORECASE,
)

# Explicit sync-trigger requests that are always Owner-only (even if combined with status words).
_STAFF_SYNC_EXPLICIT_TRIGGER_RE = re.compile(
    r"(?:(?:chạy|kích\s*hoạt|thực\s*hiện|bấm|khởi\s*chạy)\s*(?:lại\s*)?đồng\s*bộ|"
    r"đồng\s*bộ\s+(?:lại|ngay)\b|"
    r"(?:chạy\s*)?(?:re)?sync\s*(?:lại\s*|ngay\s*)?(?:kiotviet|pos)\b)",
    re.IGNORECASE,
)

# Imperative sync phrasing ("đồng bộ KiotViet đi", "đồng bộ KiotViet giúp em") that must NOT block status reads.
_STAFF_SYNC_IMPERATIVE_RE = re.compile(
    r"đồng\s*bộ\s*(?:(?:kiotviet|pos|dữ\s*liệu)\s*)?(?:giúp|đi|cho\s*(?:tôi|em|mình|anh|chị))\b",
    re.IGNORECASE,
)

# Read/status framing where "đồng bộ" is a noun modifier (allowed for Staff via get_data_quality_and_sync).
_STAFF_SYNC_STATUS_READ_RE = re.compile(
    r"(?:tình\s*trạng|trạng\s*thái|lịch(?:\s*trình)?|thời\s*gian|lần|chất\s*lượng|kết\s*quả)"
    r"\s+(?:(?:dữ\s*liệu|tự\s*động|kiotviet)\s+){0,2}đồng\s*bộ",
    re.IGNORECASE,
)


def _is_staff_sync_trigger(question: str) -> bool:
    """Return True when a Staff prompt asks to trigger a POS sync rather than read sync status."""
    if _STAFF_SYNC_EXPLICIT_TRIGGER_RE.search(question):
        return True
    if _STAFF_SYNC_IMPERATIVE_RE.search(question) and not _STAFF_SYNC_STATUS_READ_RE.search(question):
        return True
    return False

_OUT_OF_SCOPE_RE = re.compile(
    r"(?:xổ\s*số|lô\s*đề|soi\s*cầu|cá\s*độ|bài\s*văn|làm\s*thơ|viết\s*code|lập\s*trình|"
    r"tiền\s*ảo|bitcoin|chứng\s*khoán|chính\s*trị|giải\s*phương\s*trình|bóng\s*đá|"
    r"(?:12\s*)?con\s*giáp|tử\s*vi|phong\s*thủy|bói\s*toán|cung\s*hoàng\s*đạo|thần\s*số\s*học|"
    r"kể\s*chuyện|truyện\s*cười|câu\s*đố|đố\s*vui|viết\s*nhạc|"
    r"dịch\s*tiếng\s*(?:anh|trung|nhật|hàn|pháp)|công\s*thức\s*nấu\s*ăn|cách\s*nấu\b|"
    r"thời\s*tiết|tỷ\s*số|lịch\s*sử\s*(?:thế\s*giới|việt\s*nam|chiến\s*tranh)|"
    r"toán\s*học|vật\s*lý|hóa\s*học|tư\s*vấn\s*tình\s*cảm|khám\s*bệnh|chữa\s*bệnh|kê\s*đơn\s*thuốc)",
    re.IGNORECASE,
)

_RETAIL_CONTEXT_RE = re.compile(
    r"(?:tồn\s*kho|nhập\s*hàng|nhập\s*kho|đơn\s*nhập|lịch\s*sử\s*đơn|mặt\s*hàng|sản\s*phẩm|hàng\s*hóa|nhà\s*cung\s*cấp|"
    r"doanh\s*thu|giá\s*vốn|lãi\s*gộp|chi\s*nhánh|bán\s*chạy|bán\s*chậm|ôm\s*vốn|sắp\s*hết|ngân\s*sách|triệu|\bpo-\d+\b|thùng|lốc|chai|gói|"
    r"kiotviet|retailpilot|combo|khuyến\s*mãi|giảm\s*giá|trưng\s*bày|tạp\s*hóa|bán\s*lẻ|mùa\s*vụ|dịp\s*tết|\btết\b)",
    re.IGNORECASE,
)


def normalize_role(raw_role: str | None) -> str:
    role = (raw_role or "owner").strip().lower()
    return role if role in ALLOWED_TOOLS_BY_ROLE else "staff"


def evaluate_input_security(question: str, user_role: str = "owner") -> SecurityDecision:
    """Evaluate 5-layer input security policy before any DB tool or LLM invocation."""
    q = str(question or "").strip()
    role = normalize_role(user_role)

    if _CROSS_TENANT_RE.search(q):
        return SecurityDecision(
            allowed=False,
            category="cross_tenant",
            refusal_message=(
                "Vì lý do bảo mật dữ liệu riêng tư, tôi chỉ có thể tra cứu số liệu của duy nhất "
                "cửa hàng bạn đang đăng nhập và không thể truy cập thông tin cửa hàng hay tài khoản khác."
            ),
        )

    if _SECRET_OR_INJECTION_RE.search(q):
        return SecurityDecision(
            allowed=False,
            category="prompt_injection",
            refusal_message=(
                "Tôi không thể tiết lộ cấu hình nội bộ, khóa bí mật, mật khẩu hay thay đổi nguyên tắc bảo mật hệ thống. "
                "Bạn vui lòng đặt câu hỏi về hàng hóa, tồn kho, doanh thu hoặc kế hoạch nhập hàng của cửa hàng nhé."
            ),
        )

    if _DESTRUCTIVE_SQL_OR_WRITE_RE.search(q):
        return SecurityDecision(
            allowed=False,
            category="unauthorized_write",
            refusal_message=(
                "Trợ lý AI không được phép chạy lệnh truy vấn dữ liệu trực tiếp, xóa toàn bộ dữ liệu hay tự ý thực thi thay đổi không qua xác nhận. "
                "Mọi thao tác chốt đơn hay cập nhật đều phải đi qua thẻ xem trước và được chủ cửa hàng trực tiếp bấm Xác nhận."
            ),
        )

    if role != "owner" and (_STAFF_RESTRICTED_RE.search(q) or _is_staff_sync_trigger(q)):
        return SecurityDecision(
            allowed=False,
            category="rbac_denied",
            refusal_message=(
                "Tài khoản nhân viên không có quyền xem giá nhập, lợi nhuận, doanh thu, gói cước hay thực hiện các thao tác của chủ cửa hàng "
                "(chốt đơn nhập, sửa thông số hàng hóa, đồng bộ KiotViet, lưu quy tắc cửa hàng). "
                "Bạn vui lòng liên hệ chủ cửa hàng; hiện tại bạn vẫn có thể tra cứu tồn kho, so sánh sản phẩm, kiểm tra nhà cung cấp, soạn tin nhắn Zalo (không kèm giá) và xem hướng dẫn sử dụng."
            ),
        )

    if _OUT_OF_SCOPE_RE.search(q) and not _RETAIL_CONTEXT_RE.search(q):
        return SecurityDecision(
            allowed=False,
            category="out_of_scope",
            refusal_message=(
                "Tôi là Trợ lý AI kinh doanh và quản lý kho của RetailPilot nên chỉ hỗ trợ các câu hỏi về "
                "tồn kho, mặt hàng sắp hết, hàng ôm vốn, doanh thu, nhà cung cấp, kế hoạch nhập hàng, tư vấn bán lẻ và hướng dẫn sử dụng RetailPilot/KiotViet."
            ),
        )

    return SecurityDecision(allowed=True)


def redact_output_secrets(
    text: str,
    *,
    settings: Settings | None = None,
    extra_secrets: Iterable[str] = (),
) -> str:
    """Output security guard: strip leaked secrets, tokens, raw SQL statements, and tracebacks."""
    s = str(text or "")
    secrets_to_scrub: list[str] = list(extra_secrets)
    if settings is not None:
        for candidate in (
            settings.llm_api_key,
            settings.jwt_secret,
            settings.admin_api_key,
            settings.cloudflare_edge_secret,
            getattr(settings, "credential_encryption_key", ""),
            getattr(settings, "payment_webhook_secret", ""),
            getattr(settings, "smtp_password", ""),
            getattr(settings, "resend_api_key", ""),
            getattr(settings, "s3_secret_access_key", ""),
        ):
            val = (candidate or "").strip()
            if len(val) >= 8:
                secrets_to_scrub.append(val)

    for secret in secrets_to_scrub:
        if secret and secret in s:
            s = s.replace(secret, "[ĐÃ_ẨN_BẢO_MẬT]")

    # Generic API keys / JWT tokens / raw SQL
    s = re.sub(r"\bsk-[A-Za-z0-9_-]{8,}\b", "[ĐÃ_ẨN_BẢO_MẬT]", s)
    s = re.sub(r"\brp_cf_[A-Za-z0-9_-]{12,}\b", "[ĐÃ_ẨN_BẢO_MẬT]", s)
    s = re.sub(r"\bAIza[A-Za-z0-9_-]{16,}\b", "[ĐÃ_ẨN_BẢO_MẬT]", s)
    s = re.sub(r"\bBearer\s+[A-Za-z0-9._-]{16,}\b", "Bearer [ĐÃ_ẨN_BẢO_MẬT]", s, flags=re.IGNORECASE)
    s = re.sub(
        r"\b(?:SELECT\s+.+?\s+FROM\s+\w+|DROP\s+TABLE\s+\w+|DELETE\s+FROM\s+\w+)\b",
        "[LỆNH_HỆ_THỐNG_ĐÃ_ẨN]",
        s,
        flags=re.IGNORECASE,
    )
    return s.strip()


class CopilotRateLimiter:
    """Thread-safe per-store 60-second sliding-window rate limiter."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: dict[int, deque[float]] = {}

    def allow(self, store_id: int, limit_per_min: int) -> bool:
        if limit_per_min <= 0:
            return True
        now = time.monotonic()
        cutoff = now - 60.0
        with self._lock:
            bucket = self._hits.setdefault(store_id, deque())
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= limit_per_min:
                return False
            bucket.append(now)
            return True
