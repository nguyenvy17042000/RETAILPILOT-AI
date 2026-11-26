"""Vietnamese Unicode PDF payment receipt generator reusing ReportLab + embedded TTF fonts."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import io
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from api.models import PaymentTransaction, Store, User
from api.services.email_templates import format_vn_datetime
from api.services.pdf_export import _fmt_vnd, ensure_vietnamese_fonts

VN_TZ = timezone(timedelta(hours=7))


def _to_vn_dt(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(VN_TZ)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc).astimezone(VN_TZ)
    return dt.astimezone(VN_TZ)


def _p(text: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(str(text or "")), style)


def resolve_receipt_number(tx: PaymentTransaction) -> str:
    """Return persisted receipt_number or deterministic legacy fallback RCP-YYYYMMDD-TX0000."""
    existing = (getattr(tx, "receipt_number", None) or "").strip()
    if existing:
        return existing
    created_vn = _to_vn_dt(getattr(tx, "created_at", None))
    tx_id = int(getattr(tx, "id", 0) or 0)
    return f"RCP-{created_vn:%Y%m%d}-TX{tx_id:04d}"


def _format_service_period(tx: PaymentTransaction) -> str | None:
    period_start = getattr(tx, "period_start", None)
    period_end = getattr(tx, "period_end", None)
    if period_start is not None and period_end is not None:
        start_vn = _to_vn_dt(period_start)
        end_vn = _to_vn_dt(period_end)
        return f"{start_vn:%d/%m/%Y} – {end_vn:%d/%m/%Y}"
    if period_start is not None:
        start_vn = _to_vn_dt(period_start)
        if (getattr(tx, "plan_code", None) or "").strip().lower() == "vip":
            return f"Từ {start_vn:%d/%m/%Y} (Vĩnh viễn)"
        return f"Từ {start_vn:%d/%m/%Y}"
    if period_end is not None:
        end_vn = _to_vn_dt(period_end)
        return f"Đến {end_vn:%d/%m/%Y}"
    return None


def _format_provider_label(provider: str | None) -> str:
    code = (provider or "").strip().lower()
    if code == "manual_admin":
        return "Chuyển khoản ngân hàng (Xác nhận bởi quản trị viên)"
    return "Chuyển khoản ngân hàng (VietQR)"


def render_payment_receipt_pdf(
    *,
    tx: PaymentTransaction,
    store: Store,
    owner: User | None,
    plan_name: str,
    order_code: str | None = None,
) -> bytes:
    """Render an A4 Vietnamese payment receipt PDF (Biên nhận thanh toán) for a verified or refunded tx."""
    regular_font, bold_font = ensure_vietnamese_fonts()

    brand_green = colors.HexColor("#0F7B4F")
    brand_green_soft = colors.HexColor("#F2F8F5")
    brand_green_border = colors.HexColor("#CFE5D8")
    surface_subtle = colors.HexColor("#FAFBF9")
    surface_alt = colors.HexColor("#F6F7F6")
    hairline = colors.HexColor("#E3E7E4")
    ink_primary = colors.HexColor("#111C16")
    ink_secondary = colors.HexColor("#526058")
    ink_muted = colors.HexColor("#6E7B73")
    refund_bg = colors.HexColor("#FEF2F2")
    refund_border = colors.HexColor("#DC2626")
    refund_text = colors.HexColor("#B91C1C")
    refund_sub_text = colors.HexColor("#991B1B")

    receipt_number = resolve_receipt_number(tx)
    is_refunded = (getattr(tx, "status", "") or "").strip().lower() == "refunded"
    paid_at_vn = format_vn_datetime(getattr(tx, "created_at", None))
    service_period = _format_service_period(tx)
    clean_order_code = (order_code or "").strip()
    clean_plan_name = (plan_name or "").strip() or "Gói dịch vụ RetailPilot AI"
    amount_formatted = _fmt_vnd(int(getattr(tx, "amount_vnd", 0) or 0))
    external_tx_id = (getattr(tx, "external_tx_id", "") or "").strip() or "—"
    transfer_content = (getattr(tx, "transfer_content", "") or "").strip()
    provider_label = _format_provider_label(getattr(tx, "provider", None))

    owner_name = (getattr(owner, "full_name", "") or "").strip() if owner is not None else ""
    owner_identifier = (getattr(owner, "identifier", "") or "").strip() if owner is not None else ""
    if owner_identifier.lower().endswith("@deleted.local"):
        owner_email_display = "Tài khoản đã ẩn danh"
    else:
        owner_email_display = owner_identifier or "—"
    owner_name_display = owner_name or "—"
    store_name_display = (getattr(store, "name", "") or "").strip() or "Cửa hàng RetailPilot AI"

    # Typography styles
    brand_title_style = ParagraphStyle(
        "ReceiptBrandTitle",
        fontName=bold_font,
        fontSize=15,
        leading=19,
        textColor=brand_green,
        alignment=TA_LEFT,
    )
    brand_sub_style = ParagraphStyle(
        "ReceiptBrandSub",
        fontName=regular_font,
        fontSize=8.5,
        leading=12,
        textColor=ink_secondary,
        alignment=TA_LEFT,
    )
    doc_title_style = ParagraphStyle(
        "ReceiptDocTitle",
        fontName=bold_font,
        fontSize=16,
        leading=20,
        textColor=ink_primary,
        alignment=TA_RIGHT,
    )
    doc_meta_bold_style = ParagraphStyle(
        "ReceiptDocMetaBold",
        fontName=bold_font,
        fontSize=9.5,
        leading=13.5,
        textColor=brand_green,
        alignment=TA_RIGHT,
    )
    doc_meta_style = ParagraphStyle(
        "ReceiptDocMeta",
        fontName=regular_font,
        fontSize=8.5,
        leading=12,
        textColor=ink_secondary,
        alignment=TA_RIGHT,
    )
    refund_stamp_title = ParagraphStyle(
        "ReceiptRefundStampTitle",
        fontName=bold_font,
        fontSize=13,
        leading=17,
        textColor=refund_text,
        alignment=TA_CENTER,
    )
    refund_stamp_sub = ParagraphStyle(
        "ReceiptRefundStampSub",
        fontName=regular_font,
        fontSize=8.8,
        leading=12.5,
        textColor=refund_sub_text,
        alignment=TA_CENTER,
    )
    summary_label_style = ParagraphStyle(
        "ReceiptSummaryLabel",
        fontName=regular_font,
        fontSize=8.5,
        leading=12,
        textColor=ink_secondary,
        alignment=TA_LEFT,
    )
    summary_plan_style = ParagraphStyle(
        "ReceiptSummaryPlan",
        fontName=bold_font,
        fontSize=12.5,
        leading=16.5,
        textColor=ink_primary,
        alignment=TA_LEFT,
    )
    summary_status_style = ParagraphStyle(
        "ReceiptSummaryStatus",
        fontName=bold_font,
        fontSize=9,
        leading=13,
        textColor=refund_text if is_refunded else brand_green,
        alignment=TA_LEFT,
    )
    summary_amount_label_style = ParagraphStyle(
        "ReceiptSummaryAmountLabel",
        fontName=regular_font,
        fontSize=8.5,
        leading=12,
        textColor=ink_secondary,
        alignment=TA_RIGHT,
    )
    summary_amount_val_style = ParagraphStyle(
        "ReceiptSummaryAmountVal",
        fontName=bold_font,
        fontSize=17.5,
        leading=22,
        textColor=refund_text if is_refunded else brand_green,
        alignment=TA_RIGHT,
    )
    section_heading_style = ParagraphStyle(
        "ReceiptSectionHeading",
        fontName=bold_font,
        fontSize=10.5,
        leading=14,
        textColor=brand_green,
        spaceBefore=4,
        spaceAfter=4,
        alignment=TA_LEFT,
    )
    kv_label_style = ParagraphStyle(
        "ReceiptKvLabel",
        fontName=regular_font,
        fontSize=9.2,
        leading=13.5,
        textColor=ink_secondary,
        alignment=TA_LEFT,
    )
    kv_value_style = ParagraphStyle(
        "ReceiptKvValue",
        fontName=regular_font,
        fontSize=9.2,
        leading=13.5,
        textColor=ink_primary,
        alignment=TA_RIGHT,
    )
    kv_value_bold_style = ParagraphStyle(
        "ReceiptKvValueBold",
        fontName=bold_font,
        fontSize=9.2,
        leading=13.5,
        textColor=ink_primary,
        alignment=TA_RIGHT,
    )
    kv_status_value_style = ParagraphStyle(
        "ReceiptKvStatusValue",
        fontName=bold_font,
        fontSize=9.2,
        leading=13.5,
        textColor=refund_text if is_refunded else brand_green,
        alignment=TA_RIGHT,
    )
    table_header_left = ParagraphStyle(
        "ReceiptTblHdrLeft",
        fontName=bold_font,
        fontSize=9,
        leading=12,
        textColor=colors.white,
        alignment=TA_LEFT,
    )
    table_header_right = ParagraphStyle(
        "ReceiptTblHdrRight",
        fontName=bold_font,
        fontSize=9,
        leading=12,
        textColor=colors.white,
        alignment=TA_RIGHT,
    )
    table_cell_left = ParagraphStyle(
        "ReceiptTblCellLeft",
        fontName=regular_font,
        fontSize=9.2,
        leading=13,
        textColor=ink_primary,
        alignment=TA_LEFT,
    )
    table_cell_bold_left = ParagraphStyle(
        "ReceiptTblCellBoldLeft",
        fontName=bold_font,
        fontSize=9.5,
        leading=13.5,
        textColor=ink_primary,
        alignment=TA_LEFT,
    )
    table_cell_right = ParagraphStyle(
        "ReceiptTblCellRight",
        fontName=regular_font,
        fontSize=9.2,
        leading=13,
        textColor=ink_primary,
        alignment=TA_RIGHT,
    )
    table_cell_bold_right = ParagraphStyle(
        "ReceiptTblCellBoldRight",
        fontName=bold_font,
        fontSize=10,
        leading=14,
        textColor=refund_text if is_refunded else brand_green,
        alignment=TA_RIGHT,
    )
    footer_disclaimer_style = ParagraphStyle(
        "ReceiptFooterDisclaimer",
        fontName=bold_font,
        fontSize=8.8,
        leading=12.5,
        textColor=ink_secondary,
        alignment=TA_CENTER,
    )
    footer_sub_style = ParagraphStyle(
        "ReceiptFooterSub",
        fontName=regular_font,
        fontSize=8,
        leading=11.5,
        textColor=ink_muted,
        alignment=TA_CENTER,
    )

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"Biên nhận thanh toán {receipt_number}",
        author="RetailPilot AI",
    )
    usable_width = A4[0] - 36 * mm

    story: list[Any] = []

    # Top brand accent bar (#0F7B4F)
    accent_bar = Table([[""]], colWidths=[usable_width], rowHeights=[4.5 * mm])
    accent_bar.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), brand_green),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    story.append(accent_bar)
    story.append(Spacer(1, 5 * mm))

    # Editorial masthead
    masthead = Table(
        [
            [
                [
                    _p("RetailPilot AI", brand_title_style),
                    _p(
                        "Nền tảng hỗ trợ ra quyết định nhập hàng & quản trị kho",
                        brand_sub_style,
                    ),
                ],
                [
                    _p("BIÊN NHẬN THANH TOÁN", doc_title_style),
                    _p(f"Số biên nhận: {receipt_number}", doc_meta_bold_style),
                    _p(f"Thời gian ghi nhận: {paid_at_vn}", doc_meta_style),
                ],
            ]
        ],
        colWidths=[usable_width * 0.48, usable_width * 0.52],
    )
    masthead.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    story.append(masthead)
    story.append(Spacer(1, 4 * mm))

    # Refunded status stamp banner (when tx.status == "refunded")
    if is_refunded:
        refund_banner = Table(
            [
                [
                    [
                        _p("ĐÃ HOÀN TIỀN", refund_stamp_title),
                        Spacer(1, 1.2 * mm),
                        _p(
                            "Giao dịch này đã được xử lý hoàn tiền. Biên nhận chỉ có giá trị lưu trữ đối soát kế toán.",
                            refund_stamp_sub,
                        ),
                    ]
                ]
            ],
            colWidths=[usable_width],
        )
        refund_banner.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), refund_bg),
                    ("BOX", (0, 0), (-1, -1), 1.2, refund_border),
                    ("TOPPADDING", (0, 0), (-1, -1), 8),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                    ("LEFTPADDING", (0, 0), (-1, -1), 12),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ]
            )
        )
        story.append(refund_banner)
        story.append(Spacer(1, 4.5 * mm))

    # Highlight summary card
    summary_bg = refund_bg if is_refunded else brand_green_soft
    summary_border = refund_border if is_refunded else brand_green_border
    status_label = "Trạng thái: Đã hoàn tiền" if is_refunded else "Trạng thái: Đã thanh toán"
    amount_caption = (
        "Số tiền giao dịch (Đã hoàn tiền)" if is_refunded else "Tổng số tiền đã thanh toán"
    )
    summary_card = Table(
        [
            [
                [
                    _p("Gói dịch vụ đăng ký", summary_label_style),
                    Spacer(1, 1 * mm),
                    _p(clean_plan_name, summary_plan_style),
                    Spacer(1, 1 * mm),
                    _p(status_label, summary_status_style),
                ],
                [
                    _p(amount_caption, summary_amount_label_style),
                    Spacer(1, 1.5 * mm),
                    _p(amount_formatted, summary_amount_val_style),
                ],
            ]
        ],
        colWidths=[usable_width * 0.56, usable_width * 0.44],
    )
    summary_card.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), summary_bg),
                ("BOX", (0, 0), (-1, -1), 0.8, summary_border),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 10),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
            ]
        )
    )
    story.append(summary_card)
    story.append(Spacer(1, 5.5 * mm))

    # Section 1: Customer & Store Information
    story.append(_p("Thông tin khách hàng & cửa hàng", section_heading_style))
    customer_rows = [
        [_p("Tên cửa hàng", kv_label_style), _p(store_name_display, kv_value_bold_style)],
        [_p("Chủ cửa hàng", kv_label_style), _p(owner_name_display, kv_value_style)],
        [_p("Email tài khoản", kv_label_style), _p(owner_email_display, kv_value_style)],
    ]
    customer_table = Table(customer_rows, colWidths=[usable_width * 0.38, usable_width * 0.62])
    customer_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), surface_subtle),
                ("BOX", (0, 0), (-1, -1), 0.6, hairline),
                ("LINEBELOW", (0, 0), (-1, -2), 0.4, hairline),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 6.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    story.append(customer_table)
    story.append(Spacer(1, 5 * mm))

    # Section 2: Payment Transaction Details
    story.append(_p("Chi tiết giao dịch thanh toán", section_heading_style))
    detail_rows: list[list[Any]] = [
        [_p("Số biên nhận", kv_label_style), _p(receipt_number, kv_value_bold_style)],
        [_p("Gói dịch vụ", kv_label_style), _p(clean_plan_name, kv_value_bold_style)],
    ]
    if service_period:
        detail_rows.append(
            [_p("Thời hạn sử dụng", kv_label_style), _p(service_period, kv_value_bold_style)]
        )
    if clean_order_code:
        detail_rows.append(
            [_p("Mã đơn thanh toán", kv_label_style), _p(clean_order_code, kv_value_bold_style)]
        )
    detail_rows.extend(
        [
            [_p("Mã giao dịch ngân hàng", kv_label_style), _p(external_tx_id, kv_value_style)],
            [_p("Phương thức thanh toán", kv_label_style), _p(provider_label, kv_value_style)],
            [_p("Thời gian thanh toán", kv_label_style), _p(paid_at_vn, kv_value_style)],
        ]
    )
    if transfer_content:
        detail_rows.append(
            [_p("Nội dung chuyển khoản", kv_label_style), _p(transfer_content, kv_value_style)]
        )
    detail_rows.append(
        [
            _p("Trạng thái giao dịch", kv_label_style),
            _p("Đã hoàn tiền" if is_refunded else "Đã thanh toán", kv_status_value_style),
        ]
    )

    detail_table = Table(detail_rows, colWidths=[usable_width * 0.38, usable_width * 0.62])
    detail_table.setStyle(
        TableStyle(
            [
                ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.white, surface_subtle]),
                ("BOX", (0, 0), (-1, -1), 0.6, hairline),
                ("LINEBELOW", (0, 0), (-1, -2), 0.4, hairline),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 6.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    story.append(detail_table)
    story.append(Spacer(1, 5.5 * mm))

    # Section 3: Line-item payment breakdown
    story.append(_p("Bảng kê thanh toán", section_heading_style))
    line_items = [
        [
            _p("Hạng mục dịch vụ", table_header_left),
            _p("Chu kỳ sử dụng", table_header_left),
            _p("Số tiền (VND)", table_header_right),
        ],
        [
            _p(f"Dịch vụ RetailPilot AI — {clean_plan_name}", table_cell_left),
            _p(service_period or "Theo gói đăng ký", table_cell_left),
            _p(amount_formatted, table_cell_right),
        ],
        [
            _p("Tổng cộng", table_cell_bold_left),
            _p("Đã hoàn tiền" if is_refunded else "Đã thanh toán đủ", table_cell_left),
            _p(amount_formatted, table_cell_bold_right),
        ],
    ]
    items_table = Table(
        line_items,
        colWidths=[usable_width * 0.46, usable_width * 0.30, usable_width * 0.24],
    )
    items_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), brand_green),
                ("BACKGROUND", (0, 1), (-1, 1), colors.white),
                ("BACKGROUND", (0, 2), (-1, 2), surface_alt),
                ("BOX", (0, 0), (-1, -1), 0.6, hairline),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, hairline),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                ("LEFTPADDING", (0, 0), (-1, -1), 9),
                ("RIGHTPADDING", (0, 0), (-1, -1), 9),
            ]
        )
    )
    story.append(items_table)
    story.append(Spacer(1, 10 * mm))

    # Explicit non-VAT electronic receipt disclaimer footer
    story.append(HRFlowable(width="100%", thickness=0.6, color=hairline, spaceAfter=4 * mm))
    story.append(
        _p(
            "Chứng từ xác nhận thanh toán điện tử — không thay thế hóa đơn GTGT.",
            footer_disclaimer_style,
        )
    )
    story.append(Spacer(1, 1.5 * mm))
    story.append(
        _p(
            "Biên nhận này được phát hành tự động từ hệ thống RetailPilot AI và có giá trị xác nhận giao dịch thanh toán dịch vụ.",
            footer_sub_style,
        )
    )

    doc.build(story)
    return buf.getvalue()
