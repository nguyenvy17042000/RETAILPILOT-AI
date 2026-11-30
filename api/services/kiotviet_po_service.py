"""Pure KiotViet Purchase Order Excel/ZIP exporter and Draft PO API push service."""
from __future__ import annotations

import io
import json
import logging
import re
import socket
import time
import unicodedata
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from src.spreadsheet_security import sanitize_spreadsheet_text

from api.services.pos_sync_service import (
    DEFAULT_SUPPLIER_NAME,
    KIOTVIET_API_BASE,
    _kiotviet_fetch_all_pages,
    _safe_float,
)

logger = logging.getLogger("retailpilot.kiotviet_po")
VN_TZ = timezone(timedelta(hours=7))

KIOTVIET_IMPORT_SHEET_NAME = "MauNhapHang"
KIOTVIET_IMPORT_HEADERS = [
    "Mã hàng",
    "Tên hàng",
    "ĐVT",
    "Số lượng",
    "Đơn giá",
    "Giảm giá",
]

_HEADER_FILL_HEX = "0F766E"
_HEADER_FONT_HEX = "FFFFFF"
_FALLBACK_SUPPLIER_SLUG = "nha_cung_cap"
_SUPPLIER_SELECTION_REQUIRED_MSG = (
    "Vui lòng chọn nhà cung cấp KiotViet tương ứng trước khi đẩy phiếu tạm."
)


class KiotVietPoValidationError(ValueError):
    """Validation/precondition error for KiotViet PO export or draft PO push (HTTP 422)."""

    def __init__(
        self,
        message: str,
        available_suppliers: list[dict[str, Any]] | None = None,
        missing_skus: list[str] | None = None,
    ) -> None:
        super().__init__(message)
        self.available_suppliers = (
            list(available_suppliers) if available_suppliers is not None else None
        )
        self.missing_skus = list(missing_skus) if missing_skus is not None else None


class KiotVietPoUpstreamError(RuntimeError):
    """HTTP or network error returned when communicating with KiotViet API (HTTP 502/504)."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        is_timeout: bool = False,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.is_timeout = is_timeout


def _strip_vietnamese_diacritics(text: str) -> str:
    """Remove Vietnamese accents while preserving ASCII letter case (đ/Đ -> d/D)."""
    s = str(text or "").replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFKD", s)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _fold_vi(text: str) -> str:
    """Fold Vietnamese text into lowercase ASCII-normalized single-spaced comparison form."""
    stripped = _strip_vietnamese_diacritics(text).lower()
    return re.sub(r"\s+", " ", stripped).strip()


def _positive_order_qty(item: dict[str, Any]) -> int:
    raw = item.get("order_qty")
    if raw is None or raw == "":
        return 0
    try:
        return int(raw)
    except (TypeError, ValueError):
        return int(_safe_float(raw, 0.0))


def slugify_ascii_filename(text: str, max_len: int = 40) -> str:
    """Convert supplier/label text to a strictly ASCII HTTP-header-safe filename slug."""
    eff_max = max(1, int(max_len))
    stripped = _strip_vietnamese_diacritics(text)
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", stripped, flags=re.ASCII)
    slug = re.sub(r"_+", "_", slug).strip("_")
    if len(slug) > eff_max:
        slug = slug[:eff_max].strip("_")
    if not slug:
        fallback = _FALLBACK_SUPPLIER_SLUG[:eff_max].strip("_")
        return fallback or "ncc"[:eff_max]
    return slug


def build_kiotviet_import_excel_bytes(items: list[dict[str, Any]]) -> bytes:
    """Build a KiotViet-compatible 6-column purchase import .xlsx workbook (sheet MauNhapHang)."""
    rows: list[list[Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        qty = _positive_order_qty(item)
        if qty <= 0:
            continue
        sku = sanitize_spreadsheet_text(str(item.get("sku") or "").strip())
        if not sku:
            raise KiotVietPoValidationError(
                "Thiếu mã hàng cho sản phẩm cần xuất file nhập hàng KiotViet."
            )
        product_name = sanitize_spreadsheet_text(str(item.get("product_name") or "").strip()) or sku
        unit = sanitize_spreadsheet_text(str(item.get("unit") or "").strip()) or "Cái"
        unit_cost = int(round(_safe_float(item.get("purchase_unit_cost"), 0.0)))
        rows.append([sku, product_name, unit, qty, unit_cost, 0])

    if not rows:
        raise KiotVietPoValidationError(
            "Không có mặt hàng nào có số lượng đặt lớn hơn 0 để xuất file nhập hàng KiotViet."
        )

    wb = openpyxl.Workbook()
    try:
        ws = wb.active
        ws.title = KIOTVIET_IMPORT_SHEET_NAME
        ws.append(list(KIOTVIET_IMPORT_HEADERS))

        header_fill = PatternFill(
            fill_type="solid",
            start_color=_HEADER_FILL_HEX,
            end_color=_HEADER_FILL_HEX,
        )
        header_font = Font(bold=True, color=_HEADER_FONT_HEX)
        header_align = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[1].height = 24
        for col_idx in range(1, len(KIOTVIET_IMPORT_HEADERS) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = header_align

        center_align = Alignment(horizontal="center", vertical="center")
        right_align = Alignment(horizontal="right", vertical="center")
        left_align = Alignment(horizontal="left", vertical="center")

        for row in rows:
            ws.append(row)
            r_idx = ws.max_row
            ws.cell(row=r_idx, column=1).alignment = left_align
            ws.cell(row=r_idx, column=2).alignment = left_align
            ws.cell(row=r_idx, column=3).alignment = center_align
            for num_col in (4, 5, 6):
                ncell = ws.cell(row=r_idx, column=num_col)
                ncell.alignment = right_align
                ncell.number_format = "#,##0"

        ws.freeze_panes = "A2"

        min_widths = (16, 36, 12, 14, 16, 14)
        max_widths = (28, 56, 20, 18, 22, 16)
        for col_idx, (min_w, max_w) in enumerate(zip(min_widths, max_widths), start=1):
            longest = len(str(KIOTVIET_IMPORT_HEADERS[col_idx - 1]))
            for row in rows:
                longest = max(longest, len(str(row[col_idx - 1])))
            col_letter = get_column_letter(col_idx)
            ws.column_dimensions[col_letter].width = min(max(min_w, longest + 4), max_w)

        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()
    finally:
        wb.close()


def build_kiotviet_import_zip_bytes(
    order_id: int,
    supplier_groups: list[dict[str, Any]],
) -> bytes:
    """Build an in-memory ZIP (ZIP_DEFLATED) containing one KiotViet .xlsx per supplier group."""
    order_num = int(order_id)
    buf = io.BytesIO()
    used_slugs_lower: set[str] = set()
    written_count = 0

    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for group in supplier_groups:
            if not isinstance(group, dict):
                continue
            positive_items = [
                it
                for it in (group.get("items") or [])
                if isinstance(it, dict) and _positive_order_qty(it) > 0
            ]
            if not positive_items:
                continue

            raw_supplier = str(
                group.get("supplier") or group.get("supplier_name") or ""
            ).strip()
            base_slug = slugify_ascii_filename(raw_supplier)
            final_slug = base_slug
            suffix = 2
            while final_slug.lower() in used_slugs_lower:
                final_slug = f"{base_slug}_{suffix}"
                suffix += 1
            used_slugs_lower.add(final_slug.lower())

            xlsx_bytes = build_kiotviet_import_excel_bytes(positive_items)
            entry_name = f"nhap_hang_kiotviet_PO-{order_num:05d}_{final_slug}.xlsx"
            zf.writestr(entry_name, xlsx_bytes)
            written_count += 1

    if written_count == 0:
        raise KiotVietPoValidationError(
            "Không có nhóm nhà cung cấp nào có mặt hàng cần nhập để đóng gói tệp tải về cho KiotViet."
        )

    return buf.getvalue()


def resolve_kiotviet_supplier(
    supplier_name: str,
    available_suppliers: list[dict[str, Any]],
    *,
    explicit_supplier_id: int | None = None,
) -> dict[str, Any]:
    """Resolve a RetailPilot supplier group against real KiotViet suppliers."""
    suppliers_list = [s for s in available_suppliers if isinstance(s, dict)]

    if explicit_supplier_id is not None:
        try:
            target_id = int(explicit_supplier_id)
        except (TypeError, ValueError) as exc:
            raise KiotVietPoValidationError(
                "Mã nhà cung cấp KiotViet không hợp lệ.",
                available_suppliers=suppliers_list,
            ) from exc
        for sup in suppliers_list:
            raw_id = sup.get("id")
            if raw_id is None:
                continue
            try:
                if int(raw_id) == target_id:
                    return sup
            except (TypeError, ValueError):
                continue
        raise KiotVietPoValidationError(
            "Không tìm thấy nhà cung cấp KiotViet đã chọn. Vui lòng chọn lại từ danh sách.",
            available_suppliers=suppliers_list,
        )

    folded_target = _fold_vi(supplier_name)
    if not folded_target or folded_target == _fold_vi(DEFAULT_SUPPLIER_NAME):
        raise KiotVietPoValidationError(
            _SUPPLIER_SELECTION_REQUIRED_MSG,
            available_suppliers=suppliers_list,
        )

    for sup in suppliers_list:
        if sup.get("id") is None:
            continue
        if _fold_vi(str(sup.get("name") or "")) == folded_target:
            return sup

    for sup in suppliers_list:
        if sup.get("id") is None:
            continue
        code_folded = _fold_vi(str(sup.get("code") or ""))
        if code_folded and code_folded == folded_target:
            return sup

    raise KiotVietPoValidationError(
        _SUPPLIER_SELECTION_REQUIRED_MSG,
        available_suppliers=suppliers_list,
    )


def _extract_kiotviet_error_detail(exc: urllib.error.HTTPError) -> str:
    try:
        raw = exc.read()
    except Exception:
        return ""
    if not raw:
        return ""
    try:
        parsed = json.loads(raw.decode("utf-8", errors="replace"))
    except Exception:
        return ""
    if isinstance(parsed, dict):
        status_obj = parsed.get("responseStatus")
        if isinstance(status_obj, dict) and status_obj.get("message"):
            return str(status_obj["message"]).strip()[:240]
        if parsed.get("message"):
            return str(parsed["message"]).strip()[:240]
    return ""


def _is_timeout_exception(exc: BaseException) -> bool:
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return True
    if isinstance(exc, urllib.error.URLError):
        reason = exc.reason
        if isinstance(reason, (TimeoutError, socket.timeout)):
            return True
        if "timed out" in str(reason).lower():
            return True
    return "timed out" in str(exc).lower()


def _format_kiotviet_upstream_error(exc: Exception, action_label: str) -> KiotVietPoUpstreamError:
    if isinstance(exc, KiotVietPoUpstreamError):
        return exc
    logger.warning("KiotViet PO upstream error during '%s': %s", action_label, exc)
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code in {400, 401, 403}:
            return KiotVietPoUpstreamError(
                "KiotViet chưa xác thực được kết nối. Hãy kiểm tra lại Tên gian hàng, "
                "Client ID (không phải email) và Mã bảo mật trong mục Cài đặt rồi thử lại.",
                status_code=exc.code,
            )
        if exc.code == 429:
            return KiotVietPoUpstreamError(
                "KiotViet đang xử lý nhiều yêu cầu cùng lúc. Vui lòng thử lại sau ít phút.",
                status_code=exc.code,
            )
        if exc.code == 504:
            return KiotVietPoUpstreamError(
                "KiotViet phản hồi chậm khi tạo phiếu. "
                "Vui lòng bấm 'Đối soát KiotViet' trước khi thử lại để tránh tạo trùng phiếu.",
                status_code=504,
                is_timeout=True,
            )
        detail = _extract_kiotviet_error_detail(exc)
        if detail:
            return KiotVietPoUpstreamError(
                f"KiotViet chưa chấp nhận yêu cầu {action_label}: {detail}",
                status_code=exc.code,
            )
        return KiotVietPoUpstreamError(
            f"KiotViet chưa phản hồi thành công khi {action_label}. Vui lòng thử lại sau ít giây.",
            status_code=exc.code,
        )
    if _is_timeout_exception(exc):
        return KiotVietPoUpstreamError(
            f"Kết nối KiotViet hết thời gian chờ khi {action_label}. "
            "Hệ thống chưa xác nhận được phiếu đã tạo hay chưa — hãy bấm 'Đối soát KiotViet' trước khi gửi lại.",
            status_code=504,
            is_timeout=True,
        )
    if isinstance(exc, urllib.error.URLError):
        return KiotVietPoUpstreamError(
            f"Chưa kết nối được tới KiotViet khi {action_label}. Vui lòng kiểm tra mạng và thử lại."
        )
    return KiotVietPoUpstreamError(
        f"Chưa kết nối được tới KiotViet khi {action_label}. Vui lòng thử lại sau."
    )


def _kiotviet_post_json(
    url: str,
    payload: dict[str, Any],
    token: str,
    retailer: str,
    *,
    max_retries: int = 2,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Perform authenticated POST JSON to KiotViet Public API (retry only 429/503 to prevent duplicate POs)."""
    body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {token}",
        "Retailer": retailer,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        req = urllib.request.Request(
            url,
            data=body_bytes,
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=20.0) as resp:
                parsed = json.loads(resp.read().decode("utf-8"))
                if not isinstance(parsed, dict):
                    raise KiotVietPoUpstreamError(
                        "KiotViet trả về dữ liệu phiếu nhập tạm không hợp lệ."
                    )
                return parsed
        except KiotVietPoUpstreamError:
            raise
        except urllib.error.HTTPError as exc:
            last_exc = exc
            # Only retry strictly non-committed transient statuses (429 / 503); never blind-retry 500/502/504 on POST.
            is_retryable = exc.code in {429, 503}
            if is_retryable and attempt < max_retries:
                retry_after_raw = exc.headers.get("Retry-After") if exc.headers else None
                delay = _safe_float(retry_after_raw, 0.5 * (attempt + 1))
                sleep_fn(min(max(delay, 0.1), 5.0))
                continue
            raise _format_kiotviet_upstream_error(exc, "tạo phiếu nhập tạm") from exc
        except Exception as exc:
            raise _format_kiotviet_upstream_error(exc, "tạo phiếu nhập tạm") from exc

    assert last_exc is not None
    raise _format_kiotviet_upstream_error(last_exc, "tạo phiếu nhập tạm") from last_exc


def _map_kiotviet_po_status(raw_status: Any) -> str:
    try:
        code = int(raw_status)
    except (TypeError, ValueError):
        s = str(raw_status or "").strip().lower()
        if s in {"completed", "complete", "3"}:
            return "completed"
        if s in {"cancelled", "canceled", "4"}:
            return "cancelled"
        return "draft"
    if code == 3:
        return "completed"
    if code == 4:
        return "cancelled"
    return "draft"


def find_existing_kiotviet_pos_for_order(
    *,
    token: str,
    retailer: str,
    branch_id: int | None,
    order_id: int,
    lookback_days: int = 14,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> list[dict[str, Any]]:
    """Query recent KiotViet purchase orders matching marker PO-{order_id:05d} to prevent duplicate creation."""
    marker = f"PO-{int(order_id):05d}"
    since = (datetime.now(VN_TZ) - timedelta(days=max(1, lookback_days))).strftime("%Y-%m-%d")
    params: dict[str, Any] = {
        "fromPurchaseDate": since,
        "includePayment": "false",
    }
    if branch_id is not None:
        params["branchIds"] = str(int(branch_id))
    try:
        raw_pos = _kiotviet_fetch_all_pages(
            "/purchaseorders",
            params,
            token,
            retailer,
            sleep_fn=sleep_fn,
        )
    except Exception as exc:
        raise _format_kiotviet_upstream_error(exc, "đối soát phiếu nhập KiotViet") from exc

    matches: list[dict[str, Any]] = []
    for po in raw_pos:
        if not isinstance(po, dict):
            continue
        desc = str(po.get("description") or "")
        if marker not in desc:
            continue
        raw_id = po.get("id")
        if raw_id is None:
            continue
        try:
            po_id = int(raw_id)
        except (TypeError, ValueError):
            continue
        raw_sup_id = po.get("supplierId")
        try:
            sup_id = int(raw_sup_id) if raw_sup_id is not None else 0
        except (TypeError, ValueError):
            sup_id = 0
        raw_branch_id = po.get("branchId")
        try:
            br_id = int(raw_branch_id) if raw_branch_id is not None else branch_id
        except (TypeError, ValueError):
            br_id = branch_id
        matches.append(
            {
                "po_id": po_id,
                "po_code": str(po.get("code") or f"PN-{po_id}").strip(),
                "supplier_id": sup_id,
                "supplier_name": str(po.get("supplierName") or "").strip(),
                "branch_id": br_id,
                "branch_name": str(po.get("branchName") or "").strip(),
                "total_vnd": round(_safe_float(po.get("total"), 0.0), 2),
                "status": _map_kiotviet_po_status(po.get("status")),
                "purchase_date": str(po.get("purchaseDate") or po.get("createdDate") or "").strip() or None,
            }
        )
    return matches


def push_supplier_draft_po_to_kiotviet(
    *,
    token: str,
    retailer: str,
    branch_id: int,
    supplier: dict[str, Any],
    order_id: int,
    horizon_days: int,
    items: list[dict[str, Any]],
    note: str | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Validate SKUs against KiotViet active catalog and create a Draft Purchase Order."""
    positive_items = [
        it for it in items if isinstance(it, dict) and _positive_order_qty(it) > 0
    ]
    if not positive_items:
        raise KiotVietPoValidationError(
            "Không có mặt hàng nào có số lượng đặt lớn hơn 0 để đẩy phiếu tạm lên KiotViet."
        )

    if not isinstance(supplier, dict) or supplier.get("id") is None:
        raise KiotVietPoValidationError(
            "Thiếu thông tin nhà cung cấp KiotViet để tạo phiếu nhập tạm."
        )
    try:
        supplier_id = int(supplier["id"])
        branch_id_int = int(branch_id)
    except (TypeError, ValueError) as exc:
        raise KiotVietPoValidationError(
            "Thông tin chi nhánh hoặc nhà cung cấp KiotViet không hợp lệ."
        ) from exc

    try:
        products = _kiotviet_fetch_all_pages(
            "/products",
            {"isActive": "true"},
            token,
            retailer,
            sleep_fn=sleep_fn,
        )
    except Exception as exc:
        raise _format_kiotviet_upstream_error(exc, "tải danh mục hàng hóa") from exc

    product_id_by_code: dict[str, int] = {}
    product_id_by_code_ci: dict[str, int] = {}
    for prod in products:
        if not isinstance(prod, dict) or prod.get("isActive") is False:
            continue
        code = str(prod.get("code") or prod.get("productCode") or "").strip()
        raw_pid = prod.get("id")
        if not code or raw_pid is None:
            continue
        try:
            pid = int(raw_pid)
        except (TypeError, ValueError):
            continue
        product_id_by_code[code] = pid
        product_id_by_code_ci.setdefault(code.lower(), pid)

    missing_skus: list[str] = []
    missing_seen: set[str] = set()
    resolved_entries: list[tuple[dict[str, Any], str, int]] = []
    for item in positive_items:
        sku = str(item.get("sku") or "").strip()
        if not sku:
            raise KiotVietPoValidationError(
                "Thiếu mã hàng cho sản phẩm cần đẩy phiếu tạm lên KiotViet."
            )
        pid = product_id_by_code.get(sku)
        if pid is None:
            pid = product_id_by_code_ci.get(sku.lower())
        if pid is None:
            if sku not in missing_seen:
                missing_seen.add(sku)
                missing_skus.append(sku)
            continue
        resolved_entries.append((item, sku, pid))

    if missing_skus:
        raise KiotVietPoValidationError(
            f"Các mã hàng chưa tồn tại trên KiotViet: {', '.join(missing_skus)}.",
            missing_skus=missing_skus,
        )

    details: list[dict[str, Any]] = []
    for item, sku, pid in resolved_entries:
        qty = _positive_order_qty(item)
        name = str(item.get("product_name") or "").strip() or sku
        raw_price = round(_safe_float(item.get("purchase_unit_cost"), 0.0), 2)
        unit_cost: int | float = int(raw_price) if raw_price.is_integer() else raw_price
        details.append(
            {
                "productId": pid,
                "productCode": sku,
                "productName": name,
                "quantity": qty,
                "price": unit_cost,
                "discount": 0,
            }
        )

    desc = (
        f"Tạo từ RetailPilot AI (PO-{int(order_id):05d} · khung {int(horizon_days)} ngày)"
    )
    clean_note = str(note or "").strip()
    if clean_note:
        desc = f"{desc} · {clean_note}"

    body = {
        "branchId": branch_id_int,
        "supplierId": supplier_id,
        "isDraft": True,
        "discount": 0,
        "description": desc,
        "purchaseOrderDetails": details,
    }

    resp = _kiotviet_post_json(
        f"{KIOTVIET_API_BASE}/purchaseorders",
        body,
        token,
        retailer,
        max_retries=2,
        sleep_fn=sleep_fn,
    )

    raw_po_id = resp.get("id")
    if raw_po_id is None:
        raise KiotVietPoUpstreamError(
            "KiotViet không trả về mã định danh phiếu nhập tạm hợp lệ."
        )
    try:
        po_id = int(raw_po_id)
    except (TypeError, ValueError) as exc:
        raise KiotVietPoUpstreamError(
            "KiotViet trả về mã định danh phiếu nhập tạm không hợp lệ."
        ) from exc

    po_code = str(resp.get("code") or "").strip() or f"PN-{po_id}"
    total_vnd = round(sum(d["quantity"] * d["price"] for d in details), 2)

    return {
        "po_id": po_id,
        "po_code": po_code,
        "supplier_id": supplier_id,
        "supplier_name": str(supplier.get("name") or "").strip(),
        "branch_id": branch_id_int,
        "item_count": len(details),
        "total_vnd": total_vnd,
        "status": "draft",
    }
