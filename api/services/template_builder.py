"""Harmonized downloadable Excel templates (.xlsx) and ZIP bundle for non-KiotViet uploads."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import io
import zipfile

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from src.spreadsheet_security import sanitize_spreadsheet_cell

_VN_TZ = timezone(timedelta(hours=7))

_HEADER_FILL = PatternFill(start_color="0F7B4F", end_color="0F7B4F", fill_type="solid")
_GUIDE_HEADER_FILL = PatternFill(start_color="1F3A2C", end_color="1F3A2C", fill_type="solid")
_HEADER_FONT = Font(name="Arial", size=10, bold=True, color="FFFFFF")
_BODY_FONT = Font(name="Arial", size=10, color="111C16")
_THIN_BORDER = Border(
    left=Side(style="thin", color="D4DCD7"),
    right=Side(style="thin", color="D4DCD7"),
    top=Side(style="thin", color="D4DCD7"),
    bottom=Side(style="thin", color="D4DCD7"),
)

_BRANCH_DEFAULT = "Cửa hàng chính"

_SALES_HEADERS = [
    "Ngày giao dịch",
    "Số hóa đơn",
    "Mã sản phẩm (SKU)",
    "Tên sản phẩm",
    "ĐVT",
    "Số lượng",
    "Đơn giá bán (VND)",
    "Thành tiền (VND)",
    "Giá vốn (VND)",
]

_STOCK_HEADERS = [
    "Mã hàng",
    "Tên hàng",
    "Tồn kho hiện tại",
    "ĐVT",
    "Ngày chốt tồn",
    "Chi nhánh",
]

_TERMS_HEADERS = [
    "Mã hàng",
    "ĐVT",
    "Giá nhập hiện tại",
    "Số ĐVT mỗi kiện",
    "SL đặt tối thiểu",
    "Nhà cung cấp",
    "Thời gian giao (ngày)",
]


@dataclass(frozen=True)
class _SampleSku:
    sku: str
    product_name: str
    unit: str
    sell_price: int
    cost_price: int
    stock_qty: int
    pack_size: int
    moq: int
    supplier: str
    lead_days: int
    invoice_qtys: tuple[int, int, int, int]


_SAMPLE_SKUS: tuple[_SampleSku, ...] = (
    _SampleSku(
        sku="HH001",
        product_name="Mì Hảo Hảo tôm chua cay (thùng 30 gói)",
        unit="Thùng",
        sell_price=115000,
        cost_price=96000,
        stock_qty=4,
        pack_size=1,
        moq=2,
        supplier="NPP Ánh Dương",
        lead_days=1,
        invoice_qtys=(5, 4, 6, 5),
    ),
    _SampleSku(
        sku="VM002",
        product_name="Sữa tươi Vinamilk 180ml (lốc 4 hộp)",
        unit="Lốc",
        sell_price=34000,
        cost_price=28500,
        stock_qty=6,
        pack_size=12,
        moq=12,
        supplier="NPP Sữa Việt",
        lead_days=2,
        invoice_qtys=(10, 12, 11, 13),
    ),
    _SampleSku(
        sku="ST003",
        product_name="Nước tăng lực Sting dâu (thùng 24 chai)",
        unit="Thùng",
        sell_price=215000,
        cost_price=185000,
        stock_qty=3,
        pack_size=1,
        moq=2,
        supplier="NPP Nước Giải Khát Minh Phát",
        lead_days=1,
        invoice_qtys=(4, 5, 4, 6),
    ),
    _SampleSku(
        sku="NS004",
        product_name="Nước mắm Nam Ngư 750ml",
        unit="Chai",
        sell_price=48000,
        cost_price=39500,
        stock_qty=10,
        pack_size=12,
        moq=12,
        supplier="NPP Gia Vị Thành Đạt",
        lead_days=2,
        invoice_qtys=(6, 5, 7, 6),
    ),
    _SampleSku(
        sku="DA005",
        product_name="Dầu ăn Neptune 1L",
        unit="Chai",
        sell_price=62000,
        cost_price=52000,
        stock_qty=14,
        pack_size=12,
        moq=6,
        supplier="NPP Gia Vị Thành Đạt",
        lead_days=2,
        invoice_qtys=(4, 5, 4, 5),
    ),
    _SampleSku(
        sku="OM006",
        product_name="Bột giặt OMO Matic túi 3.6kg",
        unit="Túi",
        sell_price=195000,
        cost_price=162000,
        stock_qty=18,
        pack_size=4,
        moq=4,
        supplier="NPP Tiêu Dùng Miền Nam",
        lead_days=3,
        invoice_qtys=(2, 2, 3, 2),
    ),
)

_DAY_OFFSETS = (26, 18, 10, 1)


def _vn_today():
    return datetime.now(_VN_TZ).date()


def _sanitize_row(values: list[object]) -> list[object]:
    return [sanitize_spreadsheet_cell(val, preserve_numbers=True) for val in values]


def _style_worksheet(ws, *, numeric_cols: set[int]) -> None:
    ws.freeze_panes = "A2"
    ws.row_dimensions[1].height = 26
    max_col = ws.max_column or 1
    max_row = ws.max_row or 1

    for col_idx in range(1, max_col + 1):
        header_cell = ws.cell(row=1, column=col_idx)
        header_cell.fill = _HEADER_FILL
        header_cell.font = _HEADER_FONT
        header_cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        header_cell.border = _THIN_BORDER

        max_len = len(str(header_cell.value or ""))
        for row_idx in range(2, max_row + 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            cell.font = _BODY_FONT
            cell.border = _THIN_BORDER
            if col_idx in numeric_cols:
                cell.number_format = "#,##0"
                cell.alignment = Alignment(horizontal="right", vertical="center")
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center")
            val_len = len(str(cell.value or ""))
            if val_len > max_len:
                max_len = val_len

        width = max(14, min(42, max_len + 5))
        ws.column_dimensions[get_column_letter(col_idx)].width = width


def _add_guide_sheet(
    wb: openpyxl.Workbook,
    title_text: str,
    column_guides: list[tuple[str, str, str, str]],
) -> None:
    ws = wb.create_sheet(title="Huong_dan")
    ws.append([title_text, "", "", ""])
    ws.merge_cells("A1:D1")
    ws["A1"].font = Font(name="Arial", size=12, bold=True, color="0F7B4F")
    ws.row_dimensions[1].height = 26

    notes = [
        "1. Giữ nguyên dòng tiêu đề cột ở hàng 1 của sheet đầu tiên (không đổi tên sheet 1 hoặc chèn dòng trống lên trên).",
        "2. Xóa các dòng dữ liệu ví dụ ở sheet 1 rồi dán dữ liệu thật của cửa hàng bạn (hoặc tải thẳng file xuất từ Sapo, MISA, Sổ Bán Hàng, KiotViet).",
        "3. Đảm bảo Mã hàng (SKU) và ĐVT khớp nhau giữa 3 file để hệ thống tính tồn kho & đề xuất nhập hàng chính xác.",
    ]
    for line in notes:
        ws.append([line, "", "", ""])
        r = ws.max_row
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=4)
        ws.cell(row=r, column=1).font = _BODY_FONT

    ws.append(["", "", "", ""])
    ws.append(["Tên cột", "Yêu cầu", "Giải thích", "Ví dụ"])
    hdr_row = ws.max_row
    ws.row_dimensions[hdr_row].height = 24
    for col_idx in range(1, 5):
        c = ws.cell(row=hdr_row, column=col_idx)
        c.fill = _GUIDE_HEADER_FILL
        c.font = _HEADER_FONT
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = _THIN_BORDER

    for row in column_guides:
        ws.append(list(row))
        r = ws.max_row
        for col_idx in range(1, 5):
            c = ws.cell(row=r, column=col_idx)
            c.font = _BODY_FONT
            c.border = _THIN_BORDER
            c.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)

    for col_idx, w in ((1, 24), (2, 16), (3, 48), (4, 28)):
        ws.column_dimensions[get_column_letter(col_idx)].width = w


def _workbook_to_bytes(wb: openpyxl.Workbook) -> bytes:
    wb.active = 0
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def build_sales_template_bytes() -> bytes:
    """Build harmonized 6-SKU grocery sales history template (.xlsx) with guide sheet."""
    today = _vn_today()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Lich_su_ban_hang"
    ws.append(_SALES_HEADERS)

    rows_with_dates: list[tuple[str, _SampleSku, int]] = []
    for day_idx, offset in enumerate(_DAY_OFFSETS):
        sale_date = (today - timedelta(days=offset)).isoformat()
        for item in _SAMPLE_SKUS:
            rows_with_dates.append((sale_date, item, item.invoice_qtys[day_idx]))

    for idx, (sale_date, item, qty) in enumerate(rows_with_dates, start=1):
        ws.append(
            _sanitize_row(
                [
                    sale_date,
                    f"HD{idx:03d}",
                    item.sku,
                    item.product_name,
                    item.unit,
                    qty,
                    item.sell_price,
                    qty * item.sell_price,
                    item.cost_price,
                ]
            )
        )

    _style_worksheet(ws, numeric_cols={6, 7, 8, 9})
    sample_date = (today - timedelta(days=1)).isoformat()
    _add_guide_sheet(
        wb,
        "HƯỚNG DẪN CHUẨN BỊ FILE LỊCH SỬ BÁN HÀNG",
        [
            ("Ngày giao dịch", "Bắt buộc", "Ngày bán hàng theo định dạng YYYY-MM-DD hoặc DD/MM/YYYY", sample_date),
            ("Số hóa đơn", "Bắt buộc", "Mã hóa đơn / mã đơn hàng dùng để nhóm theo lần mua", "HD001"),
            ("Mã sản phẩm (SKU)", "Bắt buộc", "Mã định danh duy nhất của mặt hàng, khớp với file Tồn kho", "HH001"),
            ("Tên sản phẩm", "Bắt buộc", "Tên hiển thị đầy đủ của sản phẩm", "Mì Hảo Hảo tôm chua cay (thùng 30 gói)"),
            ("ĐVT", "Bắt buộc", "Đơn vị bán chuẩn (Thùng, Lốc, Chai, Gói...)", "Thùng"),
            ("Số lượng", "Bắt buộc", "Số lượng bán ra trên dòng hóa đơn (số dương)", "5"),
            ("Đơn giá bán (VND)", "Khuyến nghị", "Giá bán 1 ĐVT tại thời điểm bán", "115000"),
            ("Thành tiền (VND)", "Bắt buộc", "Tổng tiền bán của dòng hàng (Số lượng x Đơn giá)", "575000"),
            ("Giá vốn (VND)", "Khuyến nghị", "Giá nhập/vốn 1 ĐVT để tính lợi nhuận & ngân sách nhập", "96000"),
        ],
    )
    return _workbook_to_bytes(wb)


def build_stock_template_bytes() -> bytes:
    """Build harmonized 6-SKU current inventory template (.xlsx) synced with sales dates."""
    today_iso = _vn_today().isoformat()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Ton_kho"
    ws.append(_STOCK_HEADERS)

    for item in _SAMPLE_SKUS:
        ws.append(
            _sanitize_row(
                [
                    item.sku,
                    item.product_name,
                    item.stock_qty,
                    item.unit,
                    today_iso,
                    _BRANCH_DEFAULT,
                ]
            )
        )

    _style_worksheet(ws, numeric_cols={3})
    _add_guide_sheet(
        wb,
        "HƯỚNG DẪN CHUẨN BỊ FILE TỒN KHO HIỆN TẠI",
        [
            ("Mã hàng", "Bắt buộc", "Mã hàng (SKU) khớp 100% với cột Mã hàng trong file Bán hàng", "HH001"),
            ("Tên hàng", "Khuyến nghị", "Tên hàng giúp đối chiếu nhanh khi kiểm tra dữ liệu", "Mì Hảo Hảo tôm chua cay"),
            (
                "Tồn kho hiện tại",
                "Bắt buộc",
                "Số lượng hàng thực tế có thể bán. Nhập số 0 nếu đã hết hàng; KHÔNG để trống ô Tồn kho (ô trống được hiểu là chưa kiểm kho, không tự coi là 0)",
                "4 (hoặc 0 nếu hết)",
            ),
            ("ĐVT", "Bắt buộc", "Đơn vị tính khớp với ĐVT trong file Bán hàng", "Thùng"),
            ("Ngày chốt tồn", "Khuyến nghị", "Ngày kiểm kê tồn kho (nên gần ngày bán mới nhất)", today_iso),
            ("Chi nhánh", "Tùy chọn", "Tên cửa hàng/chi nhánh (để trống hoặc dùng 1 tên thống nhất)", _BRANCH_DEFAULT),
        ],
    )
    return _workbook_to_bytes(wb)


def build_terms_template_bytes() -> bytes:
    """Build harmonized 6-SKU purchase-terms template (.xlsx) preserving exact canonical headers."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Dieu_kien_nhap"
    ws.append(_TERMS_HEADERS)

    for item in _SAMPLE_SKUS:
        ws.append(
            _sanitize_row(
                [
                    item.sku,
                    item.unit,
                    item.cost_price,
                    item.pack_size,
                    item.moq,
                    item.supplier,
                    item.lead_days,
                ]
            )
        )

    _style_worksheet(ws, numeric_cols={3, 4, 5, 7})
    _add_guide_sheet(
        wb,
        "HƯỚNG DẪN CHUẨN BỊ FILE GIÁ NHẬP & NHÀ CUNG CẤP (TÙY CHỌN)",
        [
            ("Mã hàng", "Bắt buộc", "Mã hàng (SKU) khớp với file Bán hàng và Tồn kho", "HH001"),
            ("ĐVT", "Bắt buộc", "Đơn vị tính nhập/bán chuẩn của mặt hàng", "Thùng"),
            ("Giá nhập hiện tại", "Bắt buộc", "Giá nhập mới nhất từ nhà cung cấp (VND / 1 ĐVT)", "96000"),
            ("Số ĐVT mỗi kiện", "Bắt buộc", "Quy cách làm tròn bội số khi đặt hàng (ví dụ 1, 12, 24)", "1"),
            ("SL đặt tối thiểu", "Bắt buộc", "Số lượng tối thiểu mỗi lần đặt nhà cung cấp (MOQ)", "2"),
            ("Nhà cung cấp", "Khuyến nghị", "Tên nhà cung cấp để hệ thống tự gom đơn và tạo tin nhắn Zalo", "NPP Ánh Dương"),
            ("Thời gian giao (ngày)", "Tùy chọn", "Số ngày từ lúc đặt đến khi nhận hàng", "1"),
        ],
    )
    return _workbook_to_bytes(wb)


def build_templates_bundle_zip_bytes() -> bytes:
    """Bundle all 3 harmonized .xlsx templates plus a UTF-8 quick-start TXT into one ZIP archive."""
    readme_text = (
        "RETAILPILOT AI - BO FILE MAU NHAP DU LIEU EXCEL / CSV\n"
        "====================================================\n\n"
        "1. Cac tep trong bo mau nay:\n"
        "   - 01_mau_lich_su_ban_hang.xlsx  (Bat buoc): Hoa don / lich su ban hang.\n"
        "   - 02_mau_ton_kho_hien_tai.xlsx  (Bat buoc): So luong ton kho hien tai.\n"
        "   - 03_mau_gia_nhap_va_ncc.xlsx   (Tuy chon): Gia nhap, quy cach, MOQ va nha cung cap.\n\n"
        "2. Cach su dung nhanh:\n"
        "   - Ban co the tai len truc tiep bo 3 file mau nay de xem thu he thong phan tich.\n"
        "   - Khi dung du lieu that: xoa cac dong mau o sheet dau tien va dan du lieu cua tiem.\n"
        "   - Neu dung Sapo, MISA eShop, So Ban Hang, iPOS hay KiotViet: ban co the tai len\n"
        "     truc tiep file xuat Excel (.xlsx) hoac CSV (.csv) ma khong can sua ten cot thu cong.\n\n"
        "3. Luu y quan trong:\n"
        "   - Giu nguyen dinh dang .xlsx hoac .csv (khong dung file .xls cu).\n"
        "   - Ma hang (SKU) va DVT can giong nhau giua file Ban hang va file Ton kho.\n"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("01_mau_lich_su_ban_hang.xlsx", build_sales_template_bytes())
        zf.writestr("02_mau_ton_kho_hien_tai.xlsx", build_stock_template_bytes())
        zf.writestr("03_mau_gia_nhap_va_ncc.xlsx", build_terms_template_bytes())
        zf.writestr("HUONG_DAN_NHAP_FILE.txt", readme_text.encode("utf-8"))
    return buf.getvalue()
