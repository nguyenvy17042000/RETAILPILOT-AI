"""POS column adapters, file validation, header inspection, and canonical .xlsx normalization."""
from __future__ import annotations

import csv
from dataclasses import dataclass
import io
import itertools
from pathlib import Path
import re
from typing import Any, Literal
import unicodedata

from fastapi import HTTPException, status
import openpyxl
import pandas as pd

from src.cleaner import _match_canonical_column
from src.config import CANONICAL_COLUMN_ALIASES


MAX_UPLOAD_BYTES = 20 * 1024 * 1024
LEGACY_XLS_ERROR_MESSAGE = (
    "Định dạng .xls cũ chưa được hỗ trợ. "
    "Hãy mở file bằng Excel → Lưu dưới dạng .xlsx rồi tải lại."
)
SUPPORTED_EXTENSIONS = {".xlsx", ".csv"}
SUPPORTED_KINDS = {"sales", "stock", "terms"}

_SHEET_NAMES: dict[str, str] = {
    "sales": "Lich_su_ban_hang",
    "stock": "Ton_kho",
    "terms": "Dieu_kien_nhap",
}


@dataclass
class HeaderInspectResult:
    """Header detection and required-field gap summary for an uploaded POS file."""

    filename: str
    kind: Literal["sales", "stock", "terms"]
    pos_source: str
    columns: list[str]
    detected_mapping: dict[str, str | None]
    missing_fields: list[str]
    required_field_labels: dict[str, str]
    needs_mapping: bool


_SALES_REQUIRED = (
    "Ngày bán",
    "Mã hóa đơn",
    "Mã hàng",
    "Tên hàng",
    "ĐVT",
    "Số lượng",
    "Thành tiền",
)
_SALES_OPTIONAL = ("Giá vốn",)
_SALES_LABELS = {
    "Ngày bán": "Ngày bán",
    "Mã hóa đơn": "Mã hóa đơn",
    "Mã hàng": "Mã hàng",
    "Tên hàng": "Tên hàng",
    "ĐVT": "Đơn vị tính",
    "Số lượng": "Số lượng bán",
    "Thành tiền": "Thành tiền",
}

_STOCK_REQUIRED = ("Mã hàng", "ĐVT", "Có thể bán")
_STOCK_OPTIONAL = ("Ngày chốt tồn", "Chi nhánh", "SL đang về", "Dự kiến nhập")
_STOCK_LABELS = {
    "Mã hàng": "Mã hàng",
    "ĐVT": "Đơn vị tính",
    "Có thể bán": "Tồn kho có thể bán",
}

_TERMS_REQUIRED = (
    "Mã hàng",
    "ĐVT",
    "Giá nhập hiện tại",
    "Số ĐVT mỗi kiện",
    "SL đặt tối thiểu",
)
_TERMS_OPTIONAL = ("Nhà cung cấp", "Thời gian giao (ngày)")
_TERMS_LABELS = {
    "Mã hàng": "Mã hàng",
    "ĐVT": "Đơn vị tính",
    "Giá nhập hiện tại": "Giá nhập hiện tại",
    "Số ĐVT mỗi kiện": "Số lượng mỗi kiện (Quy cách)",
    "SL đặt tối thiểu": "Số lượng đặt tối thiểu",
}

# Base aliases shared across kiotviet, sapo, ipos, and generic excel exports.
_COMMON_ALIASES: dict[str, dict[str, tuple[str, ...]]] = {
    "sales": {
        "Ngày bán": (
            "ngày bán",
            "ngày bán hàng",
            "ngày giao dịch",
            "thời gian",
            "ngày tạo đơn",
            "ngày chứng từ",
            "ngày lập",
            "ngày hóa đơn",
            "ngày ghi nhận",
            "ngày hoàn thành",
            "ngày thanh toán",
            "ngày tạo",
            "ngày (yyyy-mm-dd)",
            "ngày yyyy-mm-dd",
            "ngày",
            "date",
            "order date",
            "transaction date",
            "ngay ban",
            "ngay giao dich",
        ),
        "Mã hóa đơn": (
            "mã hóa đơn",
            "số hóa đơn",
            "số phiếu",
            "mã đơn hàng",
            "mã chứng từ",
            "số chứng từ",
            "mã đơn",
            "số đơn hàng",
            "số bill",
            "mã bill",
            "hóa đơn",
            "hóa đơn (trong file)",
            "invoice_id",
            "invoice id",
            "invoice no",
            "order id",
            "ma hoa don",
            "so hoa don",
        ),
        "Mã hàng": (
            "mã hàng",
            "mã sku",
            "sku",
            "mã sản phẩm",
            "mã sản phẩm (sku)",
            "mã hàng hóa",
            "mã phiên bản",
            "mã món",
            "product code",
            "item code",
            "ma hang",
            "ma san pham",
        ),
        "Tên hàng": (
            "tên hàng",
            "tên sản phẩm",
            "mặt hàng",
            "tên hàng hóa",
            "tên hàng hóa, dịch vụ",
            "tên phiên bản",
            "tên món",
            "product_name",
            "product name",
            "item name",
            "ten hang",
            "ten san pham",
        ),
        "ĐVT": (
            "đvt",
            "đơn vị tính",
            "đơn vị",
            "unit",
            "uom",
            "dvt",
            "don vi tinh",
        ),
        "Số lượng": (
            "số lượng",
            "sl bán",
            "sl xuất",
            "sl",
            "số lượng bán",
            "quantity",
            "qty",
            "so luong",
        ),
        "Thành tiền": (
            "thành tiền",
            "thành tiền (vnd)",
            "doanh thu",
            "tổng tiền",
            "tổng thanh toán",
            "tiền hàng",
            "thành tiền sau ck",
            "thành tiền hàng",
            "tổng tiền hàng",
            "doanh thu thuần",
            "thanh toán",
            "revenue",
            "amount",
            "total",
            "thanh tien",
        ),
        "Giá vốn": (
            "giá vốn",
            "giá vốn (vnd)",
            "giá vốn/đv (vnd)",
            "đơn giá vốn",
            "giá trị vốn",
            "giá nhập",
            "giá vốn/đơn vị",
            "chi phí vốn",
            "unit_cost",
            "unit cost",
            "cost",
            "cogs",
            "gia von",
        ),
    },
    "stock": {
        "Mã hàng": (
            "mã hàng",
            "mã sku",
            "sku",
            "mã sản phẩm",
            "mã sản phẩm (sku)",
            "mã hàng hóa",
            "mã phiên bản",
            "mã món",
            "product code",
            "item code",
            "ma hang",
            "ma san pham",
        ),
        "ĐVT": (
            "đvt",
            "đơn vị tính",
            "đơn vị",
            "unit",
            "uom",
            "dvt",
            "don vi tinh",
        ),
        "Có thể bán": (
            "có thể bán",
            "tồn kho",
            "tồn cuối",
            "tồn cuối kỳ",
            "tồn thực tế",
            "tồn kho hiện tại",
            "tồn kho đầu kỳ",
            "sl tồn",
            "sl tồn cuối",
            "số lượng tồn",
            "số lượng tồn kho",
            "stock",
            "available stock",
            "on hand",
            "inventory",
            "ton kho",
        ),
        "Ngày chốt tồn": (
            "ngày chốt tồn",
            "ngày tồn kho",
            "ngày chốt",
            "ngày kiểm kho",
            "stock date",
        ),
        "Chi nhánh": (
            "chi nhánh",
            "tên chi nhánh",
            "cửa hàng",
            "kho hàng",
            "kho",
            "branch",
        ),
        "SL đang về": (
            "sl đang về",
            "số lượng đang về",
            "hàng đang về",
            "đang về",
            "incoming",
        ),
        "Dự kiến nhập": (
            "dự kiến nhập",
            "ngày dự kiến nhận",
            "ngày dự kiến nhập",
            "expected arrival",
        ),
    },
    "terms": {
        "Mã hàng": (
            "mã hàng",
            "mã sku",
            "sku",
            "mã sản phẩm",
            "mã sản phẩm (sku)",
            "mã hàng hóa",
            "ma hang",
            "ma san pham",
        ),
        "ĐVT": (
            "đvt",
            "đơn vị tính",
            "đơn vị",
            "unit",
            "uom",
            "dvt",
            "don vi tinh",
        ),
        "Giá nhập hiện tại": (
            "giá nhập hiện tại",
            "giá nhập hiện tại (vnd/đvt)",
            "giá báo hiện tại",
            "giá nhập chuẩn",
            "giá nhập",
            "đơn giá nhập",
            "đơn giá mua",
            "giá mua",
            "purchase price",
            "unit cost",
            "gia nhap",
        ),
        "Số ĐVT mỗi kiện": (
            "số đvt mỗi kiện",
            "số đơn vị mỗi kiện",
            "quy cách",
            "quy cách đóng gói",
            "đóng gói",
            "hệ số quy đổi",
            "pack size",
            "quy cach",
        ),
        "SL đặt tối thiểu": (
            "sl đặt tối thiểu",
            "sl đặt tối thiểu (đvt)",
            "số lượng đặt tối thiểu",
            "moq",
            "tối thiểu",
            "đặt tối thiểu",
            "min order qty",
            "minimum order qty",
        ),
        "Nhà cung cấp": (
            "nhà cung cấp",
            "tên nhà cung cấp",
            "mã nhà cung cấp",
            "tên ncc",
            "npp",
            "nhà phân phối",
            "ncc",
            "supplier",
        ),
        "Thời gian giao (ngày)": (
            "thời gian giao (ngày)",
            "thời gian giao",
            "thời gian giao hàng",
            "số ngày giao hàng",
            "số ngày giao",
            "lead time",
            "lead days",
        ),
    },
}

# POS-specific preferred aliases evaluated before generic shared aliases.
_POS_PRIORITY_ALIASES: dict[str, dict[str, dict[str, tuple[str, ...]]]] = {
    "kiotviet": {
        "sales": {
            "Ngày bán": ("thời gian", "ngày bán", "ngày giao dịch"),
            "Mã hóa đơn": ("mã hóa đơn", "số hóa đơn"),
            "Mã hàng": ("mã hàng", "mã hàng hóa"),
            "Tên hàng": ("tên hàng", "tên hàng hóa"),
            "Số lượng": ("số lượng", "sl"),
            "Thành tiền": ("thành tiền", "doanh thu"),
            "Giá vốn": ("giá vốn", "giá vốn (vnd)"),
        },
        "stock": {
            "Có thể bán": ("có thể bán", "tồn kho", "tồn kho hiện tại"),
        },
        "terms": {
            "Nhà cung cấp": ("mã nhà cung cấp", "nhà cung cấp", "tên ncc"),
        },
    },
    "sapo": {
        "sales": {
            "Ngày bán": ("ngày tạo đơn", "ngày ghi nhận", "ngày chứng từ", "ngày bán"),
            "Mã hóa đơn": ("mã đơn hàng", "mã đơn", "mã hóa đơn"),
            "Mã hàng": ("mã sku", "sku", "mã phiên bản", "mã sản phẩm", "mã hàng"),
            "Tên hàng": ("tên sản phẩm", "tên phiên bản", "tên hàng"),
            "ĐVT": ("đơn vị", "đơn vị tính", "đvt"),
            "Số lượng": ("sl bán", "số lượng bán", "số lượng"),
            "Thành tiền": ("thành tiền sau ck", "tổng tiền", "doanh thu", "thành tiền"),
            "Giá vốn": ("đơn giá vốn", "giá vốn", "giá nhập"),
        },
        "stock": {
            "Mã hàng": ("mã sku", "sku", "mã sản phẩm", "mã hàng"),
            "ĐVT": ("đơn vị", "đơn vị tính", "đvt"),
            "Có thể bán": ("có thể bán", "tồn cuối", "sl tồn", "tồn kho"),
        },
        "terms": {
            "Giá nhập hiện tại": ("giá nhập", "đơn giá nhập", "giá nhập hiện tại"),
            "Số ĐVT mỗi kiện": ("quy cách", "đóng gói", "số đvt mỗi kiện"),
            "SL đặt tối thiểu": ("moq", "tối thiểu", "sl đặt tối thiểu"),
            "Nhà cung cấp": ("tên ncc", "npp", "nhà cung cấp"),
        },
    },
    "ipos": {
        "sales": {
            "Ngày bán": ("ngày chứng từ", "ngày hóa đơn", "thời gian", "ngày bán"),
            "Mã hóa đơn": ("số hóa đơn", "mã chứng từ", "số bill", "mã hóa đơn"),
            "Mã hàng": ("mã món", "mã hàng", "mã sku", "mã sản phẩm"),
            "Tên hàng": ("tên món", "tên hàng", "mặt hàng", "tên sản phẩm"),
            "ĐVT": ("đơn vị tính", "đơn vị", "đvt"),
            "Số lượng": ("sl", "số lượng", "sl bán"),
            "Thành tiền": ("tổng tiền", "thành tiền", "thanh toán", "doanh thu"),
        },
        "stock": {
            "Có thể bán": ("tồn cuối", "sl tồn", "tồn kho", "có thể bán"),
        },
    },
    "misa": {
        "sales": {
            "Ngày bán": ("ngày chứng từ", "ngày hóa đơn", "ngày lập", "ngày bán hàng", "ngày bán"),
            "Mã hóa đơn": ("số chứng từ", "số hóa đơn", "số phiếu", "mã hóa đơn"),
            "Mã hàng": ("mã hàng hóa", "mã hàng", "mã sku", "mã sản phẩm"),
            "Tên hàng": ("tên hàng hóa", "tên hàng hóa, dịch vụ", "tên hàng", "tên sản phẩm"),
            "ĐVT": ("đơn vị tính", "đvt", "đơn vị"),
            "Số lượng": ("số lượng", "sl xuất", "sl bán"),
            "Thành tiền": ("thành tiền", "tiền hàng", "tổng thanh toán", "doanh thu"),
            "Giá vốn": ("giá vốn", "đơn giá vốn", "giá trị vốn"),
        },
        "stock": {
            "Mã hàng": ("mã hàng hóa", "mã hàng", "mã sku"),
            "ĐVT": ("đơn vị tính", "đvt", "đơn vị"),
            "Có thể bán": ("số lượng tồn kho", "số lượng tồn", "tồn cuối kỳ", "tồn kho", "có thể bán"),
        },
        "terms": {
            "Mã hàng": ("mã hàng hóa", "mã hàng", "mã sku"),
            "ĐVT": ("đơn vị tính", "đvt", "đơn vị"),
            "Giá nhập hiện tại": ("đơn giá mua", "đơn giá nhập", "giá nhập", "giá nhập hiện tại"),
            "Nhà cung cấp": ("tên nhà cung cấp", "nhà cung cấp", "mã nhà cung cấp"),
        },
    },
    "sobanhang": {
        "sales": {
            "Ngày bán": ("ngày tạo đơn", "ngày bán", "ngày lập", "thời gian"),
            "Mã hóa đơn": ("mã đơn hàng", "mã đơn", "mã hóa đơn", "số hóa đơn"),
            "Mã hàng": ("mã sản phẩm", "mã hàng", "sku", "mã sku"),
            "Tên hàng": ("tên sản phẩm", "tên hàng", "tên hàng hóa"),
            "ĐVT": ("đơn vị", "đơn vị tính", "đvt"),
            "Số lượng": ("số lượng", "sl bán", "sl"),
            "Thành tiền": ("tổng thanh toán", "thành tiền", "tổng tiền", "doanh thu"),
            "Giá vốn": ("giá vốn", "giá nhập"),
        },
        "stock": {
            "Mã hàng": ("mã sản phẩm", "mã hàng", "sku"),
            "ĐVT": ("đơn vị", "đơn vị tính", "đvt"),
            "Có thể bán": ("tồn kho", "tồn thực tế", "số lượng tồn", "có thể bán"),
        },
    },
    "excel": {},
    "standard": {},
    "other": {},
}

# Non-required auxiliary columns that src/cleaner.py and src/planning_inputs.py recognize cleanly.
_AUXILIARY_ALIASES: dict[str, dict[str, tuple[str, ...]]] = {
    "sales": {
        "Đơn giá": (
            "đơn giá",
            "đơn giá bán (vnd)",
            "đơn giá bán",
            "giá bán /đv (vnd)",
            "giá bán/đv (vnd)",
            "đơn giá (vnd)",
            "giá bán",
            "unit_price",
            "unit price",
            "price",
            "don gia",
        ),
        "Chi nhánh": ("chi nhánh", "tên chi nhánh", "cửa hàng", "branch"),
        "Mã giao dịch": ("mã giao dịch", "ma giao dich", "id giao dịch", "transaction_id", "tx_id", "line_id"),
        "Chiết khấu": ("chiết khấu", "chiet khau", "tiền chiết khấu", "tien chiet khau", "giảm giá", "giam gia", "discount"),
        "Chiết khấu (%)": ("chiết khấu (%)", "chiet khau (%)", "% chiết khấu", "tỷ lệ chiết khấu", "discount_pct", "discount_rate"),
        "Thuế VAT": ("thuế vat", "thue vat", "tiền thuế", "tien thue", "thuế", "thue", "vat", "tax"),
    },
    "stock": {
        "Tên hàng": ("tên hàng", "tên sản phẩm", "mặt hàng", "tên hàng hóa"),
    },
    "terms": {
        "Ngày báo giá": ("ngày báo giá", "quote date"),
        "Chi nhánh": ("chi nhánh", "tên chi nhánh", "cửa hàng", "branch"),
        "Tên hàng": ("tên hàng", "tên sản phẩm", "mặt hàng", "tên hàng hóa"),
    },
}

_KIND_CONFIG: dict[str, dict[str, Any]] = {
    "sales": {
        "required": _SALES_REQUIRED,
        "optional": _SALES_OPTIONAL,
        "labels": _SALES_LABELS,
    },
    "stock": {
        "required": _STOCK_REQUIRED,
        "optional": _STOCK_OPTIONAL,
        "labels": _STOCK_LABELS,
    },
    "terms": {
        "required": _TERMS_REQUIRED,
        "optional": _TERMS_OPTIONAL,
        "labels": _TERMS_LABELS,
    },
}


def sanitize_filename(filename: str) -> str:
    """Return a safe basename without directory traversal components."""
    raw = (filename or "").replace("\\", "/").strip()
    name = Path(raw).name if raw else ""
    cleaned = re.sub(r"[\x00-\x1f<>:\"/\\|?*]+", "_", name).strip()
    return cleaned or "upload.xlsx"


def _norm_header(text: str) -> str:
    cleaned = unicodedata.normalize("NFC", str(text or "")).replace("\ufeff", "")
    return re.sub(r"\s+", " ", cleaned.strip().casefold())


def validate_upload_file(filename: str, content: bytes) -> None:
    """Validate uploaded POS file extension and 20MB size limit."""
    safe_name = sanitize_filename(filename)
    ext = Path(safe_name).suffix.lower()

    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="Dung lượng file vượt quá giới hạn 20MB mỗi tệp.",
        )

    if ext == ".xls":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=LEGACY_XLS_ERROR_MESSAGE,
        )

    if ext not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Định dạng file '{safe_name}' chưa được hỗ trợ. Vui lòng dùng file .xlsx hoặc .csv.",
        )

    if not content:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"File '{safe_name}' đang bị rỗng.",
        )


def _validate_kind(kind: str) -> Literal["sales", "stock", "terms"]:
    norm_kind = (kind or "").strip().lower()
    if norm_kind not in SUPPORTED_KINDS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Loại tệp dữ liệu không hợp lệ (chỉ hỗ trợ hóa đơn bán hàng, tồn kho hoặc điều kiện nhập).",
        )
    return norm_kind  # type: ignore[return-value]


def _ordered_aliases_for_target(kind: str, target: str, pos_source: str) -> tuple[str, ...]:
    src_key = (pos_source or "kiotviet").strip().lower()
    priority = _POS_PRIORITY_ALIASES.get(src_key, {}).get(kind, {}).get(target, ())
    base = _COMMON_ALIASES.get(kind, {}).get(target) or _AUXILIARY_ALIASES.get(kind, {}).get(target, ())
    seen: set[str] = set()
    ordered: list[str] = []
    for alias in (*priority, *base):
        norm = _norm_header(alias)
        if norm and norm not in seen:
            seen.add(norm)
            ordered.append(norm)
    return tuple(ordered)


def _score_header_row(row_values: list[Any], kind: str, pos_source: str) -> int:
    alias_set: set[str] = set()
    for target in (*_KIND_CONFIG[kind]["required"], *_KIND_CONFIG[kind]["optional"]):
        alias_set.update(_ordered_aliases_for_target(kind, target, pos_source))
    return sum(1 for val in row_values if _norm_header(str(val or "")) in alias_set)


def _detect_header_index(rows: list[list[Any]], kind: str, pos_source: str) -> int:
    if not rows:
        return 0
    scan_limit = min(len(rows), 15)
    best_alias_idx = -1
    best_alias_score = 0
    best_width_idx = 0
    best_width = -1
    for idx in range(scan_limit):
        row = rows[idx]
        non_empty = sum(1 for cell in row if str(cell if cell is not None else "").strip() != "")
        if non_empty > best_width:
            best_width = non_empty
            best_width_idx = idx
        score = _score_header_row(row, kind, pos_source)
        if score >= 2 and score > best_alias_score:
            best_alias_score = score
            best_alias_idx = idx
    return best_alias_idx if best_alias_idx >= 0 else best_width_idx


def _decode_csv_text(safe_name: str, content: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1258", "latin1"):
        try:
            return content.decode(enc)
        except UnicodeDecodeError:
            continue
    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail=f"Không thể đọc mã chữ trong file CSV '{safe_name}'.",
    )


def _first_non_empty_lines(text: str, limit: int = 15) -> list[str]:
    lines: list[str] = []
    for line in io.StringIO(text):
        stripped = line.rstrip("\r\n")
        if stripped.strip():
            lines.append(stripped)
            if len(lines) >= limit:
                break
    return lines


def _infer_csv_delimiter(non_empty_lines: list[str], kind: str, pos_source: str) -> str:
    """Choose ',' or ';' across the first 15 non-empty lines based on header alias/width scoring."""
    sample_text = "\n".join(non_empty_lines[:15])
    best_delim = ","
    best_score: tuple[int, int, int, int] = (-1, -1, -1, -1)
    for delim in (",", ";"):
        try:
            sample_rows = list(csv.reader(io.StringIO(sample_text), delimiter=delim))
        except csv.Error:
            continue
        alias_scores = [_score_header_row(row, kind, pos_source) for row in sample_rows]
        best_alias = max(alias_scores, default=0)
        widths = [sum(1 for c in row if str(c or "").strip()) for row in sample_rows]
        max_width = max(widths, default=0)
        total_cells = sum(widths)
        candidate = (1 if best_alias >= 2 else 0, best_alias, max_width, total_cells)
        if candidate > best_score:
            best_score = candidate
            best_delim = delim
    return best_delim


def _read_csv_rows(
    safe_name: str,
    content: bytes,
    kind: Literal["sales", "stock", "terms"],
    pos_source: str,
    max_rows: int | None = None,
) -> list[list[Any]]:
    text = _decode_csv_text(safe_name, content)
    non_empty_lines = _first_non_empty_lines(text, limit=15)
    if not non_empty_lines:
        return []
    delimiter = _infer_csv_delimiter(non_empty_lines, kind, pos_source)
    try:
        reader = csv.reader(io.StringIO(text), delimiter=delimiter)
        row_iter = itertools.islice(reader, max_rows) if max_rows is not None else reader
        return [list(row) for row in row_iter]
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Không thể đọc tệp CSV '{safe_name}'. Vui lòng kiểm tra lại định dạng tệp.",
        ) from exc


def _read_xlsx_rows(
    safe_name: str,
    content: bytes,
    max_rows: int | None = None,
) -> list[list[Any]]:
    try:
        wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True, read_only=True)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Không thể đọc file Excel '{safe_name}'. Vui lòng kiểm tra định dạng .xlsx hợp lệ.",
        ) from exc
    try:
        preferred = ("01_transactions_clean", "Lich_su_ban_hang", "Ton_kho", "Dieu_kien_nhap")
        sheet_name = next((s for s in preferred if s in wb.sheetnames), wb.sheetnames[0])
        ws = wb[sheet_name]
        row_iter = ws.iter_rows(values_only=True)
        if max_rows is not None:
            row_iter = itertools.islice(row_iter, max_rows)
        return [list(row) for row in row_iter]
    finally:
        wb.close()


def _read_tabular_file(
    filename: str,
    content: bytes,
    kind: Literal["sales", "stock", "terms"],
    pos_source: str,
    max_rows: int | None = None,
) -> tuple[list[str], list[list[Any]]]:
    """Read raw headers and aligned data rows from a validated .xlsx or .csv file."""
    safe_name = sanitize_filename(filename)
    ext = Path(safe_name).suffix.lower()
    raw_rows = (
        _read_csv_rows(safe_name, content, kind, pos_source, max_rows=max_rows)
        if ext == ".csv"
        else _read_xlsx_rows(safe_name, content, max_rows=max_rows)
    )

    if not raw_rows:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"File '{safe_name}' không có dữ liệu tiêu đề cột.",
        )

    hdr_idx = _detect_header_index(raw_rows, kind, pos_source)
    raw_header_row = raw_rows[hdr_idx]

    col_indices: list[int] = []
    columns: list[str] = []
    seen_headers: dict[str, int] = {}
    for col_i, cell in enumerate(raw_header_row):
        header_text = unicodedata.normalize("NFC", str(cell if cell is not None else "")).replace("\ufeff", "").strip()
        if not header_text:
            continue
        if header_text in seen_headers:
            seen_headers[header_text] += 1
            header_text = f"{header_text}_{seen_headers[header_text]}"
        else:
            seen_headers[header_text] = 1
        col_indices.append(col_i)
        columns.append(header_text)

    if not columns:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"File '{safe_name}' không có tiêu đề cột hợp lệ.",
        )

    data_rows: list[list[Any]] = []
    for raw_row in raw_rows[hdr_idx + 1 :]:
        aligned = [raw_row[i] if i < len(raw_row) else None for i in col_indices]
        if any(v is not None and str(v).strip() != "" for v in aligned):
            data_rows.append(aligned)

    return columns, data_rows


def canonicalize_column_mapping(
    raw_mapping: dict[str, Any] | None,
    kind: Literal["sales", "stock", "terms"],
    columns: list[str] | None = None,
) -> dict[str, str]:
    """Normalize saved/custom mapping into {canonical_target: exact_source_column}."""
    if not raw_mapping:
        return {}

    # Unwrap nested {"sales": {...}, "stock": {...}} if passed directly.
    if kind in raw_mapping and isinstance(raw_mapping[kind], dict):
        candidate_map = raw_mapping[kind]
    elif any(k in SUPPORTED_KINDS and isinstance(raw_mapping.get(k), dict) for k in raw_mapping):
        candidate_map = {}
    else:
        candidate_map = raw_mapping

    valid_targets = {
        *_KIND_CONFIG[kind]["required"],
        *_KIND_CONFIG[kind]["optional"],
        *_AUXILIARY_ALIASES[kind].keys(),
    }
    target_by_norm = {_norm_header(t): t for t in valid_targets}
    col_by_exact = {col: col for col in columns} if columns is not None else None
    col_by_norm = {_norm_header(col): col for col in columns} if columns is not None else None

    resolved: dict[str, str] = {}
    for raw_k, raw_v in candidate_map.items():
        if raw_v is None or not isinstance(raw_k, str) or not isinstance(raw_v, str):
            continue
        k_str = raw_k.strip()
        v_str = raw_v.strip()
        if not k_str or not v_str:
            continue

        k_norm = _norm_header(k_str)
        v_norm = _norm_header(v_str)

        if k_norm in target_by_norm:
            target = target_by_norm[k_norm]
            if col_by_exact is not None and col_by_norm is not None:
                matched_col = col_by_exact.get(v_str) or col_by_norm.get(v_norm)
                if matched_col:
                    resolved[target] = matched_col
            else:
                resolved[target] = v_str
        elif v_norm in target_by_norm:
            target = target_by_norm[v_norm]
            if col_by_exact is not None and col_by_norm is not None:
                matched_col = col_by_exact.get(k_str) or col_by_norm.get(k_norm)
                if matched_col:
                    resolved[target] = matched_col
            else:
                resolved[target] = k_str

    return resolved


def _resolve_mappings(
    columns: list[str],
    kind: Literal["sales", "stock", "terms"],
    pos_source: str,
    custom_mapping: dict[str, Any] | None = None,
) -> tuple[dict[str, str | None], dict[str, str]]:
    """Resolve 1-to-1 canonical target mapping plus auxiliary column renames."""
    cfg = _KIND_CONFIG[kind]
    all_targets = (*cfg["required"], *cfg["optional"])
    col_by_norm = {_norm_header(col): col for col in columns}

    explicit = canonicalize_column_mapping(custom_mapping, kind, columns)
    assigned_targets: dict[str, str | None] = {target: None for target in all_targets}
    used_cols: set[str] = set()

    # Apply explicit custom/saved mappings first so user choices take precedence.
    for target in all_targets:
        chosen = explicit.get(target)
        if chosen and chosen not in used_cols:
            assigned_targets[target] = chosen
            used_cols.add(chosen)

    # Auto-detect remaining unmapped canonical targets in POS-priority order.
    for target in all_targets:
        if assigned_targets[target] is not None:
            continue
        for alias_norm in _ordered_aliases_for_target(kind, target, pos_source):
            matched_col = col_by_norm.get(alias_norm)
            if matched_col and matched_col not in used_cols:
                assigned_targets[target] = matched_col
                used_cols.add(matched_col)
                break

    # Auto-detect auxiliary optional columns (e.g., Đơn giá, Chi nhánh, Chiết khấu).
    aux_renames: dict[str, str] = {}
    for aux_target in _AUXILIARY_ALIASES[kind]:
        chosen_aux = explicit.get(aux_target)
        if chosen_aux and chosen_aux not in used_cols:
            aux_renames[chosen_aux] = aux_target
            used_cols.add(chosen_aux)
            continue
        for alias_norm in _ordered_aliases_for_target(kind, aux_target, pos_source):
            matched_col = col_by_norm.get(alias_norm)
            if matched_col and matched_col not in used_cols:
                aux_renames[matched_col] = aux_target
                used_cols.add(matched_col)
                break

    return assigned_targets, aux_renames


def inspect_file_headers(
    filename: str,
    content: bytes,
    kind: Literal["sales", "stock", "terms"],
    pos_source: str = "kiotviet",
    saved_mapping: dict[str, str] | None = None,
) -> HeaderInspectResult:
    """Inspect file headers, auto-detect POS aliases, and report missing canonical fields."""
    norm_kind = _validate_kind(kind)
    validate_upload_file(filename, content)
    safe_name = sanitize_filename(filename)
    norm_pos = (pos_source or "kiotviet").strip().lower()

    columns, _ = _read_tabular_file(safe_name, content, norm_kind, norm_pos, max_rows=15)
    detected_mapping, _ = _resolve_mappings(columns, norm_kind, norm_pos, custom_mapping=saved_mapping)

    cfg = _KIND_CONFIG[norm_kind]
    missing_fields = [target for target in cfg["required"] if not detected_mapping.get(target)]

    return HeaderInspectResult(
        filename=safe_name,
        kind=norm_kind,
        pos_source=norm_pos,
        columns=columns,
        detected_mapping=detected_mapping,
        missing_fields=missing_fields,
        required_field_labels=dict(cfg["labels"]),
        needs_mapping=len(missing_fields) > 0,
    )


def _cell_for_xlsx(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        stripped = value.strip()
        return stripped if stripped != "" else None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return value


_TARGET_TO_ENGINE_KEY: dict[str, dict[str, str]] = {
    "sales": {
        "Ngày bán": "date",
        "Mã hóa đơn": "invoice_id",
        "Mã hàng": "sku",
        "Tên hàng": "product_name",
        "ĐVT": "unit",
        "Số lượng": "quantity",
        "Thành tiền": "revenue",
        "Giá vốn": "unit_cost",
        "Đơn giá": "unit_price",
        "Chi nhánh": "branch",
        "Mã giao dịch": "transaction_id",
        "Chiết khấu": "discount",
        "Chiết khấu (%)": "discount_pct",
        "Thuế VAT": "tax",
    },
    "stock": {
        "Mã hàng": "sku",
        "ĐVT": "unit",
        "Có thể bán": "stock",
        "Ngày chốt tồn": "date",
        "Chi nhánh": "branch",
        "SL đang về": "incoming",
        "Dự kiến nhập": "arrival",
        "Tên hàng": "product_name",
    },
    "terms": {
        "Mã hàng": "sku",
        "ĐVT": "unit",
        "Giá nhập hiện tại": "price",
        "Số ĐVT mỗi kiện": "pack",
        "SL đặt tối thiểu": "minimum",
        "Nhà cung cấp": "supplier",
        "Thời gian giao (ngày)": "lead_days",
        "Ngày báo giá": "quote_date",
        "Chi nhánh": "branch",
        "Tên hàng": "product_name",
    },
}

_PLANNING_ALIASES: dict[str, tuple[str, ...]] = {
    "stock": ("có thể bán", "tồn kho đầu kỳ", "tồn kho hiện tại", "tồn kho", "stock", "inventory"),
    "date": ("ngày chốt tồn", "ngày tồn kho"),
    "incoming": ("sl đang về", "số lượng đang về"),
    "arrival": ("dự kiến nhập", "ngày dự kiến nhận"),
    "price": ("giá nhập hiện tại", "giá nhập hiện tại (vnd/đvt)", "giá báo hiện tại"),
    "pack": ("số đvt mỗi kiện", "số đơn vị mỗi kiện"),
    "minimum": ("sl đặt tối thiểu", "sl đặt tối thiểu (đvt)", "số lượng đặt tối thiểu", "moq"),
    "supplier": ("mã nhà cung cấp", "nhà cung cấp"),
    "quote_date": ("ngày báo giá",),
    "lead_days": ("thời gian giao (ngày)", "thời gian giao"),
    "branch": ("chi nhánh",),
}


def _mapped_collision_sets(
    kind: Literal["sales", "stock", "terms"],
    mapped_targets: set[str],
    pos_source: str,
) -> tuple[set[str], set[str]]:
    """Return (blocked_header_norms, mapped_engine_keys) for dropping alias-colliding columns."""
    blocked_norms: set[str] = set()
    mapped_engine_keys: set[str] = set()
    engine_map = _TARGET_TO_ENGINE_KEY[kind]

    for target in mapped_targets:
        blocked_norms.add(_norm_header(target))
        blocked_norms.update(_ordered_aliases_for_target(kind, target, pos_source))
        eng_key = engine_map.get(target)
        if eng_key:
            mapped_engine_keys.add(eng_key)
            for alias in CANONICAL_COLUMN_ALIASES.get(eng_key, ()):
                blocked_norms.add(_norm_header(alias))
            for alias in _PLANNING_ALIASES.get(eng_key, ()):
                blocked_norms.add(_norm_header(alias))

    return blocked_norms, mapped_engine_keys


def normalize_pos_file(
    filename: str,
    content: bytes,
    kind: Literal["sales", "stock", "terms"],
    pos_source: str = "kiotviet",
    column_mapping: dict[str, str] | None = None,
) -> tuple[str, bytes]:
    """Normalize POS columns to canonical Vietnamese headers and emit clean .xlsx bytes."""
    norm_kind = _validate_kind(kind)
    validate_upload_file(filename, content)
    safe_name = sanitize_filename(filename)
    norm_pos = (pos_source or "kiotviet").strip().lower()

    columns, data_rows = _read_tabular_file(safe_name, content, norm_kind, norm_pos)
    detected_mapping, aux_renames = _resolve_mappings(
        columns, norm_kind, norm_pos, custom_mapping=column_mapping
    )

    col_rename: dict[str, str] = dict(aux_renames)
    for target, src_col in detected_mapping.items():
        if src_col:
            col_rename[src_col] = target

    # Place mapped canonical columns first in deterministic canonical order, and drop any
    # unmapped column whose header collides with aliases of an already-mapped target.
    canonical_order = (
        *_KIND_CONFIG[norm_kind]["required"],
        *_KIND_CONFIG[norm_kind]["optional"],
        *_AUXILIARY_ALIASES[norm_kind].keys(),
    )
    order_rank = {target: idx for idx, target in enumerate(canonical_order)}
    mapped_pairs = sorted(
        ((idx, col_rename[src_col]) for idx, src_col in enumerate(columns) if src_col in col_rename),
        key=lambda item: (order_rank.get(item[1], len(order_rank)), item[0]),
    )

    blocked_norms, mapped_engine_keys = _mapped_collision_sets(
        norm_kind, set(col_rename.values()), norm_pos
    )
    unmapped_pairs: list[tuple[int, str]] = []
    for idx, src_col in enumerate(columns):
        if src_col in col_rename:
            continue
        if _norm_header(src_col) in blocked_norms:
            continue
        if norm_kind == "sales" and _match_canonical_column(src_col) in mapped_engine_keys:
            continue
        unmapped_pairs.append((idx, src_col))

    selected_pairs = [*mapped_pairs, *unmapped_pairs]
    keep_indices = [idx for idx, _ in selected_pairs]
    out_headers = [header for _, header in selected_pairs]

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = _SHEET_NAMES[norm_kind]
    ws.append(out_headers)
    for row in data_rows:
        ws.append([_cell_for_xlsx(row[i]) for i in keep_indices])

    buf = io.BytesIO()
    wb.save(buf)
    wb.close()

    out_name = f"{Path(safe_name).stem}.xlsx"
    return out_name, buf.getvalue()
