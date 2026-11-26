"""Vietnamese Unicode PDF purchase order generator using ReportLab + embedded TTF fonts."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import io
import os
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


VN_TZ = timezone(timedelta(hours=7))

_REGISTERED_FONT_PAIR: tuple[str, str] | None = None


def _candidate_font_pairs() -> list[tuple[str, str, Path, Path]]:
    win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    return [
        ("SegoeUI", "SegoeUI-Bold", win_fonts / "segoeui.ttf", win_fonts / "segoeuib.ttf"),
        ("Arial", "Arial-Bold", win_fonts / "arial.ttf", win_fonts / "arialbd.ttf"),
        ("Tahoma", "Tahoma-Bold", win_fonts / "tahoma.ttf", win_fonts / "tahomabd.ttf"),
        (
            "DejaVuSans",
            "DejaVuSans-Bold",
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ),
        (
            "LiberationSans",
            "LiberationSans-Bold",
            Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
            Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
        ),
        (
            "NotoSans",
            "NotoSans-Bold",
            Path("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"),
            Path("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
        ),
        (
            "Arial",
            "Arial-Bold",
            Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
            Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
        ),
    ]


def ensure_vietnamese_fonts() -> tuple[str, str]:
    """Locate and register a Unicode TTF font pair supporting full Vietnamese diacritics."""
    global _REGISTERED_FONT_PAIR
    if _REGISTERED_FONT_PAIR is not None:
        reg_name, bold_name = _REGISTERED_FONT_PAIR
        registered = set(pdfmetrics.getRegisteredFontNames())
        if reg_name in registered and bold_name in registered:
            return _REGISTERED_FONT_PAIR

    for regular_name, bold_name, regular_path, bold_path in _candidate_font_pairs():
        if not regular_path.is_file():
            continue
        effective_bold_path = bold_path if bold_path.is_file() else regular_path
        registered = set(pdfmetrics.getRegisteredFontNames())
        if regular_name not in registered:
            pdfmetrics.registerFont(TTFont(regular_name, str(regular_path)))
        if bold_name not in registered:
            pdfmetrics.registerFont(TTFont(bold_name, str(effective_bold_path)))
        registerFontFamily(
            regular_name,
            normal=regular_name,
            bold=bold_name,
            italic=regular_name,
            boldItalic=bold_name,
        )
        _REGISTERED_FONT_PAIR = (regular_name, bold_name)
        return _REGISTERED_FONT_PAIR

    raise RuntimeError(
        "Không tìm thấy font Unicode tiếng Việt (Segoe UI, Arial, Tahoma hoặc DejaVuSans) để xuất PDF."
    )


def _fmt_vnd(amount: float | int) -> str:
    return f"{int(round(float(amount))):,}".replace(",", ".") + "đ"


def _fmt_int(value: float | int) -> str:
    return f"{int(round(float(value))):,}".replace(",", ".")


def _format_vn_date(created_at: datetime | None) -> str:
    if created_at is None:
        dt = datetime.now(VN_TZ)
    elif created_at.tzinfo is None:
        dt = created_at.replace(tzinfo=timezone.utc).astimezone(VN_TZ)
    else:
        dt = created_at.astimezone(VN_TZ)
    return dt.strftime("%d/%m/%Y")


def _p(text: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(str(text or "")), style)


def build_purchase_order_pdf_bytes(
    *,
    order_id: int,
    store_name: str,
    horizon_days: int,
    budget_vnd: float | int,
    total_cost_vnd: float | int,
    item_count: int,
    approval_stamp: str,
    supplier_groups: list[dict[str, Any]],
    created_at: datetime | None = None,
    warnings: list[str] | None = None,
) -> bytes:
    """Render a clean Vietnamese A4 purchase order PDF grouped by supplier with embedded TTF fonts."""
    regular_font, bold_font = ensure_vietnamese_fonts()
    brand_teal = colors.HexColor("#0F4C5C")
    light_bg = colors.HexColor("#F1F5F9")
    soft_border = colors.HexColor("#CBD5E1")
    text_dark = colors.HexColor("#0F172A")
    text_muted = colors.HexColor("#475569")
    warn_bg = colors.HexColor("#FFFBEB")
    warn_border = colors.HexColor("#F59E0B")

    title_style = ParagraphStyle(
        "RpTitle",
        fontName=bold_font,
        fontSize=16,
        leading=21,
        textColor=brand_teal,
        alignment=TA_LEFT,
    )
    subtitle_style = ParagraphStyle(
        "RpSubtitle",
        fontName=regular_font,
        fontSize=9.5,
        leading=14,
        textColor=text_muted,
        alignment=TA_LEFT,
    )
    section_style = ParagraphStyle(
        "RpSection",
        fontName=bold_font,
        fontSize=10.5,
        leading=15,
        textColor=brand_teal,
        spaceBefore=6,
        spaceAfter=4,
    )
    cell_left = ParagraphStyle(
        "RpCellLeft",
        fontName=regular_font,
        fontSize=8.8,
        leading=12,
        textColor=text_dark,
        alignment=TA_LEFT,
    )
    cell_right = ParagraphStyle(
        "RpCellRight",
        fontName=regular_font,
        fontSize=8.8,
        leading=12,
        textColor=text_dark,
        alignment=TA_RIGHT,
    )
    cell_center = ParagraphStyle(
        "RpCellCenter",
        fontName=regular_font,
        fontSize=8.8,
        leading=12,
        textColor=text_dark,
        alignment=TA_CENTER,
    )
    cell_bold_left = ParagraphStyle(
        "RpCellBoldLeft",
        fontName=bold_font,
        fontSize=8.8,
        leading=12,
        textColor=text_dark,
        alignment=TA_LEFT,
    )
    cell_bold_right = ParagraphStyle(
        "RpCellBoldRight",
        fontName=bold_font,
        fontSize=8.8,
        leading=12,
        textColor=text_dark,
        alignment=TA_RIGHT,
    )
    header_cell = ParagraphStyle(
        "RpHeaderCell",
        fontName=bold_font,
        fontSize=8.5,
        leading=11,
        textColor=colors.white,
        alignment=TA_CENTER,
    )
    kpi_label_style = ParagraphStyle(
        "RpKpiLabel",
        fontName=regular_font,
        fontSize=8,
        leading=11,
        textColor=text_muted,
        alignment=TA_LEFT,
    )
    kpi_val_style = ParagraphStyle(
        "RpKpiVal",
        fontName=bold_font,
        fontSize=10.5,
        leading=14,
        textColor=text_dark,
        alignment=TA_LEFT,
    )
    footer_style = ParagraphStyle(
        "RpFooter",
        fontName=regular_font,
        fontSize=8,
        leading=11,
        textColor=text_muted,
        alignment=TA_CENTER,
    )

    is_draft = not order_id or int(order_id) <= 0
    date_str = _format_vn_date(created_at)
    doc_title = (
        "Bản nháp phiếu đặt nhập hàng"
        if is_draft
        else f"Phiếu đặt nhập hàng #PO-{int(order_id):05d}"
    )

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
        title=doc_title,
        author=store_name,
    )

    usable_width = A4[0] - 30 * mm

    story: list[Any] = []
    if is_draft:
        story.append(_p("Bản nháp phiếu đặt nhập hàng", title_style))
        story.append(
            _p(
                f"Cửa hàng: {store_name}  |  Trạng thái: Bản nháp (chưa chốt)  |  Ngày lập: {date_str}",
                subtitle_style,
            )
        )
        story.append(
            _p(
                f"Kế hoạch dự kiến: {horizon_days} ngày",
                subtitle_style,
            )
        )
    else:
        order_code = f"PO-{int(order_id):05d}"
        story.append(_p("PHIẾU ĐẶT NHẬP HÀNG", title_style))
        story.append(
            _p(
                f"Cửa hàng: {store_name}  |  Mã đơn: {order_code}  |  Ngày lập: {date_str}",
                subtitle_style,
            )
        )
        story.append(
            _p(
                f"Kế hoạch dự kiến: {horizon_days} ngày  |  Trạng thái phiếu: {approval_stamp or 'Đã chốt đơn'}",
                subtitle_style,
            )
        )
    story.append(Spacer(1, 5 * mm))

    kpi_table = Table(
        [
            [
                _p("Mức vốn dự kiến", kpi_label_style),
                _p("Tổng tiền tạm tính", kpi_label_style),
                _p("Số mặt hàng nhập", kpi_label_style),
                _p("Số nhà cung cấp", kpi_label_style),
            ],
            [
                _p(_fmt_vnd(budget_vnd), kpi_val_style),
                _p(_fmt_vnd(total_cost_vnd), kpi_val_style),
                _p(f"{_fmt_int(item_count)} mặt hàng", kpi_val_style),
                _p(f"{len(supplier_groups)} nhà cung cấp", kpi_val_style),
            ],
        ],
        colWidths=[usable_width * 0.27, usable_width * 0.27, usable_width * 0.23, usable_width * 0.23],
    )
    kpi_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), light_bg),
                ("BOX", (0, 0), (-1, -1), 0.6, soft_border),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, soft_border),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    story.append(kpi_table)
    story.append(Spacer(1, 4 * mm))

    if warnings:
        warn_lines = " • ".join(str(w).strip() for w in warnings if str(w).strip())
        if warn_lines:
            warn_box = Table([[_p(f"Lưu ý kiểm tra: {warn_lines}", cell_left)]], colWidths=[usable_width])
            warn_box.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), warn_bg),
                        ("BOX", (0, 0), (-1, -1), 0.7, warn_border),
                        ("TOPPADDING", (0, 0), (-1, -1), 5),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                        ("LEFTPADDING", (0, 0), (-1, -1), 7),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                    ]
                )
            )
            story.append(warn_box)
            story.append(Spacer(1, 3 * mm))

    col_widths = [
        usable_width * 0.06,  # STT
        usable_width * 0.13,  # Mã hàng
        usable_width * 0.32,  # Tên sản phẩm
        usable_width * 0.09,  # Đơn vị
        usable_width * 0.12,  # Số lượng nhập
        usable_width * 0.13,  # Đơn giá
        usable_width * 0.15,  # Thành tiền
    ]

    if not supplier_groups:
        story.append(
            _p("Đơn nhập hiện chưa có mặt hàng nào được chốt số lượng lớn hơn 0.", cell_left)
        )
    else:
        for grp in supplier_groups:
            supplier_name = str(grp.get("supplier") or "Nhà cung cấp chung")
            grp_items = grp.get("items") or []
            grp_total = float(grp.get("total_vnd") or 0.0)
            story.append(
                _p(
                    f"Nhà cung cấp: {supplier_name} ({len(grp_items)} mặt hàng — Tạm tính: {_fmt_vnd(grp_total)})",
                    section_style,
                )
            )
            rows: list[list[Any]] = [
                [
                    _p("STT", header_cell),
                    _p("Mã hàng", header_cell),
                    _p("Tên sản phẩm", header_cell),
                    _p("Đơn vị", header_cell),
                    _p("Số lượng nhập", header_cell),
                    _p("Đơn giá", header_cell),
                    _p("Thành tiền", header_cell),
                ]
            ]
            for idx, item in enumerate(grp_items, start=1):
                qty = int(item.get("order_qty") or 0)
                unit_cost = float(item.get("purchase_unit_cost") or 0.0)
                subtotal = float(item.get("subtotal_vnd") or (qty * unit_cost))
                rows.append(
                    [
                        _p(str(idx), cell_center),
                        _p(str(item.get("sku") or ""), cell_left),
                        _p(str(item.get("product_name") or ""), cell_left),
                        _p(str(item.get("unit") or ""), cell_center),
                        _p(_fmt_int(qty), cell_right),
                        _p(_fmt_vnd(unit_cost), cell_right),
                        _p(_fmt_vnd(subtotal), cell_right),
                    ]
                )

            rows.append(
                [
                    _p("", cell_left),
                    _p("", cell_left),
                    _p(f"Tổng cộng — {supplier_name}", cell_bold_left),
                    _p("", cell_center),
                    _p(_fmt_int(sum(int(it.get("order_qty") or 0) for it in grp_items)), cell_bold_right),
                    _p("", cell_right),
                    _p(_fmt_vnd(grp_total), cell_bold_right),
                ]
            )

            tbl = Table(rows, colWidths=col_widths, repeatRows=1)
            tbl.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), brand_teal),
                        ("BACKGROUND", (0, -1), (-1, -1), light_bg),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, colors.HexColor("#F8FAFC")]),
                        ("BOX", (0, 0), (-1, -1), 0.6, soft_border),
                        ("INNERGRID", (0, 0), (-1, -1), 0.35, soft_border),
                        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                        ("TOPPADDING", (0, 0), (-1, -1), 4),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                        ("LEFTPADDING", (0, 0), (-1, -1), 5),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ]
                )
            )
            story.append(tbl)
            story.append(Spacer(1, 3.5 * mm))

    story.append(Spacer(1, 6 * mm))
    sig_table = Table(
        [
            [
                _p("Người lập phiếu", cell_bold_left),
                _p("Chủ cửa hàng xác nhận", cell_bold_right),
            ],
            [
                _p("(Ký, ghi rõ họ tên)", subtitle_style),
                _p(f"Ngày {date_str}", cell_right),
            ],
        ],
        colWidths=[usable_width * 0.5, usable_width * 0.5],
    )
    sig_table.setStyle(
        TableStyle(
            [
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    story.append(sig_table)
    story.append(Spacer(1, 8 * mm))
    story.append(_p("Phiếu đặt nhập hàng được tổng hợp tự động bởi RetailPilot AI.", footer_style))

    doc.build(story)
    return buf.getvalue()
