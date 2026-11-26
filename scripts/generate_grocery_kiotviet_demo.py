"""Generate 3 standalone KiotViet-formatted Excel input files for a realistic Vietnamese grocery store.

Outputs to `outputs/retailpilot-tap-hoa-kiotviet-demo/` (completely isolated outside `retailpilot_ai/`):
  - 01_hoa_don_chi_tiet.xlsx      (8 complete months: 2026-03-01 .. 2026-10-31, 38 grocery SKUs)
  - 02_danh_sach_hang_hoa_ton_kho.xlsx (Stock snapshot on 2026-11-01 with low-stock, incoming & overstock items)
  - 03_dieu_kien_nhap_hang.xlsx   (Purchase terms across 5 Vietnamese distributors, pack sizes, MOQ, lead times)
"""
from __future__ import annotations

import datetime as dt
import math
import random
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

WORKSPACE_ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = WORKSPACE_ROOT / "outputs" / "retailpilot-tap-hoa-kiotviet-demo"
BRANCH_NAME = "Tạp hóa Minh Tâm - Cơ sở chính"
STOCK_DATE = dt.datetime(2026, 11, 1, 0, 0)
QUOTE_DATE = dt.datetime(2026, 10, 28, 0, 0)
ARRIVAL_DATE = dt.datetime(2026, 11, 4, 0, 0)

# (sku, name, unit, supplier, sell_price, buy_cost, avg_daily_qty, opening_stock, incoming_stock, pack, moq, lead_days, start_month)
# start_month: 3 = all 8 months (Tier A), 6/7 = shorter history (Tier B), 10 = very recent SKU
GROCERY_CATALOG: list[tuple[str, str, str, str, int, int, float, int, int, int, int, int, int]] = [
    # --- 1. Mì & Thực phẩm khô (NPP Ánh Dương) ---
    ("TH-MI01", "Mì Hảo Hảo tôm chua cay (thùng 30 gói)", "Thùng", "NPP Ánh Dương", 118000, 96000, 2.6, 3, 0, 1, 2, 2, 3),
    ("TH-MI02", "Mì Omachi xốt bò hầm (thùng 30 gói)", "Thùng", "NPP Ánh Dương", 215000, 178000, 1.3, 2, 0, 1, 1, 2, 3),
    ("TH-MI03", "Phở Cung Đình bò (thùng 30 gói)", "Thùng", "NPP Ánh Dương", 225000, 186000, 0.8, 7, 0, 1, 1, 2, 3),
    ("TH-MI04", "Miến Phú Hương sườn heo (thùng 24 gói)", "Thùng", "NPP Ánh Dương", 210000, 172000, 0.5, 6, 0, 1, 1, 3, 3),
    ("TH-GA01", "Gạo thơm ST25 túi 5kg", "Túi", "NPP Ánh Dương", 175000, 145000, 1.5, 4, 5, 1, 5, 2, 3),
    ("TH-CH01", "Cháo tươi Cây Thị thịt bằm (lốc 6)", "Lốc", "NPP Ánh Dương", 132000, 105000, 0.9, 10, 0, 1, 2, 2, 6),

    # --- 2. Gia vị & Dầu ăn (NPP Ánh Dương) ---
    ("TH-GV01", "Dầu ăn Neptune Gold 1L", "Chai", "NPP Ánh Dương", 59000, 48000, 2.0, 3, 0, 2, 6, 2, 3),
    ("TH-GV02", "Dầu ăn Tường An Cooking 1L", "Chai", "NPP Ánh Dương", 52000, 42000, 1.6, 14, 0, 2, 6, 2, 3),
    ("TH-GV03", "Nước mắm Nam Ngư 500ml", "Chai", "NPP Ánh Dương", 46000, 37000, 2.2, 4, 0, 2, 6, 2, 3),
    ("TH-GV04", "Nước mắm Chinsu Cá Hồi 500ml", "Chai", "NPP Ánh Dương", 64000, 52000, 0.9, 12, 0, 2, 4, 2, 3),
    ("TH-GV05", "Nước tương Tam Thái Tử 500ml", "Chai", "NPP Ánh Dương", 24000, 18500, 1.5, 18, 0, 2, 6, 2, 3),
    ("TH-GV06", "Hạt nêm Knorr thịt thăn 400g", "Gói", "NPP Ánh Dương", 42000, 34000, 1.4, 3, 0, 2, 6, 2, 3),
    ("TH-GV07", "Đường trắng Biên Hòa 1kg", "Gói", "NPP Ánh Dương", 29000, 22500, 2.4, 4, 0, 2, 10, 2, 3),
    ("TH-GV08", "Bột ngọt Ajinomoto 400g", "Gói", "NPP Ánh Dương", 38000, 30500, 1.1, 15, 0, 2, 4, 2, 3),
    ("TH-GV09", "Tương ớt Chinsu 250g", "Chai", "NPP Ánh Dương", 16000, 12000, 1.7, 22, 0, 6, 6, 2, 6),

    # --- 3. Sữa & Đồ uống dinh dưỡng (NPP Sữa Minh) ---
    ("TH-SU01", "Sữa tươi Vinamilk 180ml (lốc 4)", "Lốc", "NPP Sữa Minh", 33000, 26500, 4.2, 6, 0, 2, 6, 1, 3),
    ("TH-SU02", "Sữa tươi TH true MILK 180ml (lốc 4)", "Lốc", "NPP Sữa Minh", 38000, 30500, 2.5, 5, 10, 2, 6, 1, 3),
    ("TH-SU03", "Sữa đậu nành Fami Nguyên Chất (lốc 6)", "Lốc", "NPP Sữa Minh", 31000, 24500, 2.8, 5, 0, 2, 6, 1, 3),
    ("TH-SU04", "Sữa lúa mạch Milo 180ml (lốc 4)", "Lốc", "NPP Sữa Minh", 36000, 29000, 2.3, 18, 0, 2, 6, 1, 3),
    ("TH-SU05", "Sữa đặc Ông Thọ đỏ lon 380g", "Lon", "NPP Sữa Minh", 27000, 21500, 2.4, 5, 0, 4, 8, 2, 3),
    ("TH-SU06", "Sữa uống lên men Yakult (lốc 5)", "Lốc", "NPP Sữa Minh", 28000, 22500, 2.6, 4, 0, 2, 6, 1, 3),
    ("TH-SU07", "Sữa chua ăn Vinamilk có đường (lốc 4)", "Lốc", "NPP Sữa Minh", 27000, 21000, 2.9, 16, 0, 2, 6, 1, 6),

    # --- 4. Nước giải khát, Nước suối & Bia (Đại lý Nước 24h) ---
    ("TH-NG01", "Coca-Cola lon 320ml (thùng 24)", "Thùng", "Đại lý Nước 24h", 215000, 176000, 1.2, 2, 0, 1, 2, 2, 3),
    ("TH-NG02", "Pepsi lon 320ml (thùng 24)", "Thùng", "Đại lý Nước 24h", 210000, 172000, 0.9, 9, 0, 1, 2, 2, 3),
    ("TH-NG03", "Nước suối Aquafina 500ml (thùng 24)", "Thùng", "Đại lý Nước 24h", 108000, 84000, 1.6, 3, 4, 1, 3, 1, 3),
    ("TH-NG04", "Nước khoáng LaVie 500ml (thùng 24)", "Thùng", "Đại lý Nước 24h", 112000, 88000, 1.3, 11, 0, 1, 2, 1, 3),
    ("TH-NG05", "Trà xanh Không Độ 455ml (thùng 24)", "Thùng", "Đại lý Nước 24h", 205000, 168000, 1.0, 2, 0, 1, 2, 2, 3),
    ("TH-NG06", "Nước tăng lực Red Bull (lốc 6 lon)", "Lốc", "Đại lý Nước 24h", 74000, 61000, 2.1, 4, 0, 2, 4, 2, 3),
    ("TH-NG07", "Nước ngọt Sting dâu 330ml (thùng 24)", "Thùng", "Đại lý Nước 24h", 218000, 179000, 1.1, 10, 0, 1, 2, 2, 7),
    # Overstock beers (high tied-up capital)
    ("TH-BI01", "Bia Tiger thùng 24 lon 330ml", "Thùng", "Đại lý Nước 24h", 375000, 325000, 0.35, 28, 0, 1, 2, 2, 3),
    ("TH-BI02", "Bia Saigon Special thùng 24 lon", "Thùng", "Đại lý Nước 24h", 335000, 288000, 0.25, 19, 0, 1, 2, 2, 3),

    # --- 5. Hóa mỹ phẩm & Giặt tẩy (NPP Hóa Mỹ Phẩm Gia Đình) ---
    ("TH-HM01", "Nước rửa chén Sunlight chanh 750g", "Chai", "NPP Hóa Mỹ Phẩm Gia Đình", 33000, 26000, 1.5, 3, 0, 2, 6, 3, 3),
    ("TH-HM02", "Giấy vệ sinh Pulppy lốc 10 cuộn", "Lốc", "NPP Hóa Mỹ Phẩm Gia Đình", 88000, 71000, 1.0, 2, 4, 1, 3, 3, 3),
    # Overstock household items (>60 days cover)
    ("TH-HM03", "Bột giặt Omo 800g", "Túi", "NPP Hóa Mỹ Phẩm Gia Đình", 49000, 39000, 0.4, 52, 0, 2, 4, 3, 3),
    ("TH-HM04", "Nước xả vải Downy Nắng Mai 800ml", "Túi", "NPP Hóa Mỹ Phẩm Gia Đình", 68000, 54000, 0.3, 34, 0, 2, 4, 3, 3),
    ("TH-HM05", "Kem đánh răng P/S Bảo vệ 123 180g", "Tuýp", "NPP Hóa Mỹ Phẩm Gia Đình", 36000, 28000, 0.35, 36, 0, 3, 6, 3, 3),

    # --- 6. Trứng, Bánh kẹo & Đồ tươi (NPP Thực Phẩm Tươi An Khang) ---
    ("TH-TP01", "Trứng gà tươi CP (vỉ 10 quả)", "Vỉ", "NPP Thực Phẩm Tươi An Khang", 35000, 28000, 3.6, 5, 0, 1, 5, 1, 3),
    ("TH-TP02", "Xúc xích tiệt trùng Vissan gói 5 cây", "Gói", "NPP Thực Phẩm Tươi An Khang", 24000, 18500, 2.2, 4, 0, 2, 6, 2, 3),
    # Overstock biscuit
    ("TH-TP03", "Bánh quy Cosy Marie gói 336g", "Gói", "NPP Thực Phẩm Tươi An Khang", 42000, 33000, 0.28, 29, 0, 2, 4, 3, 3),
]


def _style_sheet(ws, headers: list[str]) -> None:
    header_fill = PatternFill(start_color="0F7B4F", end_color="0F7B4F", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.freeze_panes = "A2"


def _autofit_columns(ws) -> None:
    for col in ws.columns:
        max_len = 0
        col_letter = col[0].column_letter
        for cell in col:
            val = "" if cell.value is None else str(cell.value)
            if len(val) > max_len:
                max_len = len(val)
        ws.column_dimensions[col_letter].width = min(max(max_len + 3, 12), 46)


def _add_notes_sheet(wb: openpyxl.Workbook, lines: list[tuple[str, str]]) -> None:
    ws = wb.create_sheet(title="Ghi_chu")
    _style_sheet(ws, ["Mục", "Mô tả"])
    for k, v in lines:
        ws.append([k, v])
    _autofit_columns(ws)


def generate_files(out_dir: Path = OUT_DIR) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(20261123)

    # 1) 01_hoa_don_chi_tiet.xlsx (2026-03-01 .. 2026-10-31)
    wb_sales = openpyxl.Workbook()
    ws_sales = wb_sales.active
    ws_sales.title = "Hoa_don_chi_tiet"
    sales_headers = [
        "Mã hóa đơn",
        "Thời gian",
        "Chi nhánh",
        "Mã hàng",
        "Tên hàng",
        "ĐVT",
        "Số lượng",
        "Đơn giá",
        "Thành tiền",
        "Giá vốn",
    ]
    _style_sheet(ws_sales, sales_headers)

    start_date = dt.date(2026, 3, 1)
    end_date = dt.date(2026, 10, 31)
    day = start_date
    total_sales_rows = 0

    while day <= end_date:
        weekday = day.weekday()  # 0=Mon .. 6=Sun
        weekend_mult = 1.38 if weekday in (5, 6) else (1.15 if weekday == 4 else 0.92)
        # Mild upward seasonal demand toward year-end
        month_progress = (day.month - 3) / 7.0
        season_mult = 0.94 + 0.14 * month_progress

        inv_seq = 1
        items_in_current_inv = 0
        current_inv_id = f"HD{day.strftime('%Y%m%d')}-{inv_seq:03d}"

        for (
            sku,
            name,
            unit,
            _supplier,
            sell_price,
            buy_cost,
            avg_daily,
            _stock,
            _incoming,
            _pack,
            _moq,
            _lead,
            sku_start_month,
        ) in GROCERY_CATALOG:
            if day.month < sku_start_month:
                continue
            expected = avg_daily * weekend_mult * season_mult
            # Deterministic Poisson-like draw around expected daily velocity
            noise = rng.uniform(0.65, 1.35)
            raw_qty = expected * noise
            whole = int(math.floor(raw_qty))
            frac = raw_qty - whole
            qty = whole + (1 if rng.random() < frac else 0)
            if qty <= 0:
                continue

            if items_in_current_inv >= 4:
                inv_seq += 1
                items_in_current_inv = 0
                current_inv_id = f"HD{day.strftime('%Y%m%d')}-{inv_seq:03d}"

            revenue = qty * sell_price
            ws_sales.append(
                [
                    current_inv_id,
                    dt.datetime(day.year, day.month, day.day, 0, 0),
                    BRANCH_NAME,
                    sku,
                    name,
                    unit,
                    qty,
                    sell_price,
                    revenue,
                    buy_cost,
                ]
            )
            items_in_current_inv += 1
            total_sales_rows += 1

        day += dt.timedelta(days=1)

    for row_idx in range(2, ws_sales.max_row + 1):
        ws_sales.cell(row=row_idx, column=2).number_format = "yyyy-mm-dd"
    _autofit_columns(ws_sales)
    _add_notes_sheet(
        wb_sales,
        [
            ("Cửa hàng giả lập", BRANCH_NAME),
            ("Chuẩn định dạng", "KiotViet — Hóa đơn bán hàng chi tiết"),
            ("Giai đoạn dữ liệu", "2026-03-01 đến 2026-10-31 (8 tháng lịch đầy đủ)"),
            ("Tổng số mặt hàng", f"{len(GROCERY_CATALOG)} mặt hàng tạp hóa (6 nhóm ngành, 5 nhà cung cấp)"),
            ("Tổng số dòng hóa đơn", str(total_sales_rows)),
            ("Mục đích", "Dùng để tự tải lên RetailPilot AI ở môi trường production test thực tế"),
        ],
    )
    sales_path = out_dir / "01_hoa_don_chi_tiet.xlsx"
    wb_sales.save(sales_path)

    # 2) 02_danh_sach_hang_hoa_ton_kho.xlsx
    wb_stock = openpyxl.Workbook()
    ws_stock = wb_stock.active
    ws_stock.title = "Danh_sach_hang_hoa"
    stock_headers = [
        "Mã hàng",
        "Tên hàng",
        "ĐVT",
        "Chi nhánh",
        "Tồn kho",
        "Ngày chốt tồn",
        "SL đang về",
        "Dự kiến nhập",
    ]
    _style_sheet(ws_stock, stock_headers)

    for (
        sku,
        name,
        unit,
        _supplier,
        _sell,
        _cost,
        _avg,
        opening_stock,
        incoming_stock,
        _pack,
        _moq,
        _lead,
        _start_m,
    ) in GROCERY_CATALOG:
        ws_stock.append(
            [
                sku,
                name,
                unit,
                BRANCH_NAME,
                opening_stock,
                STOCK_DATE,
                incoming_stock,
                ARRIVAL_DATE if incoming_stock > 0 else None,
            ]
        )

    for row_idx in range(2, ws_stock.max_row + 1):
        ws_stock.cell(row=row_idx, column=6).number_format = "yyyy-mm-dd"
        if ws_stock.cell(row=row_idx, column=8).value is not None:
            ws_stock.cell(row=row_idx, column=8).number_format = "yyyy-mm-dd"
    _autofit_columns(ws_stock)
    _add_notes_sheet(
        wb_stock,
        [
            ("Cửa hàng giả lập", BRANCH_NAME),
            ("Chuẩn định dạng", "KiotViet — Danh sách hàng hóa & Tồn kho"),
            ("Ngày chốt tồn", "2026-11-01 (liền sau ngày hóa đơn cuối 2026-10-31)"),
            ("Tình trạng kho", "Có đủ hàng sắp hết (<3 ngày), hàng đang về (4 mã), hàng ổn định và hàng ôm vốn (>50 ngày)"),
        ],
    )
    stock_path = out_dir / "02_danh_sach_hang_hoa_ton_kho.xlsx"
    wb_stock.save(stock_path)

    # 3) 03_dieu_kien_nhap_hang.xlsx
    wb_terms = openpyxl.Workbook()
    ws_terms = wb_terms.active
    ws_terms.title = "Dieu_kien_nhap_hang"
    terms_headers = [
        "Mã hàng",
        "Tên hàng",
        "ĐVT",
        "Chi nhánh",
        "Mã nhà cung cấp",
        "Giá nhập hiện tại",
        "Ngày báo giá",
        "Số ĐVT mỗi kiện",
        "SL đặt tối thiểu",
        "Thời gian giao (ngày)",
    ]
    _style_sheet(ws_terms, terms_headers)

    for (
        sku,
        name,
        unit,
        supplier,
        _sell,
        buy_cost,
        _avg,
        _stock,
        _incoming,
        pack,
        moq,
        lead_days,
        _start_m,
    ) in GROCERY_CATALOG:
        ws_terms.append(
            [
                sku,
                name,
                unit,
                BRANCH_NAME,
                supplier,
                buy_cost,
                QUOTE_DATE,
                pack,
                moq,
                lead_days,
            ]
        )

    for row_idx in range(2, ws_terms.max_row + 1):
        ws_terms.cell(row=row_idx, column=7).number_format = "yyyy-mm-dd"
    _autofit_columns(ws_terms)
    _add_notes_sheet(
        wb_terms,
        [
            ("Cửa hàng giả lập", BRANCH_NAME),
            ("Chuẩn định dạng", "Điều kiện nhập hàng theo nhà cung cấp (tùy chọn bổ sung cho KiotViet)"),
            ("Nhà cung cấp", "NPP Ánh Dương, NPP Sữa Minh, Đại lý Nước 24h, NPP Hóa Mỹ Phẩm Gia Đình, NPP Thực Phẩm Tươi An Khang"),
            ("Ghi chú", "Có đủ quy cách thùng/lốc, SL đặt tối thiểu (MOQ) và thời gian giao hàng"),
        ],
    )
    terms_path = out_dir / "03_dieu_kien_nhap_hang.xlsx"
    wb_terms.save(terms_path)

    return {"sales": sales_path, "stock": stock_path, "terms": terms_path}


if __name__ == "__main__":
    paths = generate_files()
    for k, p in paths.items():
        print(f"Generated {k}: {p} ({p.stat().st_size:,} bytes)")
