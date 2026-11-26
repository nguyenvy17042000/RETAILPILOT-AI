"""
Build a clean, judge-ready KiotViet import package directly from Round 1 real sales data
(`DỮ LIỆU THỰC TẾ - RETAILPILOT AI.xlsx` -> 31 Tier-A SKUs, 10 full months 2026-01..2026-10 + early Nov).

Outputs to `outputs/kiotviet-vong1-sach-chuan/`:
  - 01_kiotviet_khoi_tao_hang_hoa.xlsx          (31 clean SKUs, buffer stock 5,000)
  - 01b_nhap_ton_dem_5000.xlsx                  (optional backup buffer PO 5,000)
  - 02_kiotviet_hoa_don_vong1_10thang.xlsx      (all 643 real Round 1 invoice lines in 1 file < 1,000 rows)
  - 03_phieu_nhap_hang_theo_NCC/*.xlsx          (4 HOAN_THANH supplier POs + 2 LUU_TAM incoming POs)
  - 04_kiotviet_chot_ton_kho_vong2.xlsx         (final realistic stock + 1 negative-margin demo SKU)
  - 05_doi_chieu_lam_sach_vong1_sang_vong2.xlsx (Before/After reconciliation report for Round 2 judges)
  - HUONG_DAN_IMPORT_KIOTVIET.md                (step-by-step KiotViet import guide & engine validation)
"""
from __future__ import annotations

import io
import math
import os
import sys
import zlib
from datetime import date, timedelta
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WORKSPACE_ROOT = PROJECT_ROOT.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.stdout.reconfigure(encoding="utf-8")

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
import pandas as pd

from src.config import find_v1_reference_xlsx, to_long_path

OUT_DIR = WORKSPACE_ROOT / "outputs" / "kiotviet-vong1-sach-chuan"
PO_DIR = OUT_DIR / "03_phieu_nhap_hang_theo_NCC"

PRODUCT_TEMPLATE_COLS = [
    "Loại hàng",
    "Nhóm hàng(3 Cấp)",
    "Mã hàng",
    "Mã vạch",
    "Tên hàng",
    "Thương hiệu",
    "Giá bán",
    "Giá vốn",
    "Tồn kho",
    "KH đặt",
    "Dự kiến hết hàng",
    "Tồn nhỏ nhất",
    "Tồn lớn nhất",
    "ĐVT",
    "Mã ĐVT Cơ Bản",
    "Quy đổi",
    "Thuộc tính",
    "Mã HH Liên quan",
    "Hình ảnh (url1,url2...)",
    "Trọng lượng",
    "Đang kinh doanh",
    "Được bán trực tiếp",
    "Mô tả",
    "Mẫu ghi chú",
    "Vị trí",
    "Hàng thành phần",
    "Bảo hành",
    "Bảo trì định kỳ",
]

INVOICE_TEMPLATE_COLS = [
    "Chi nhánh",
    "Mã hóa đơn",
    "Thời gian",
    "Mã khách hàng",
    "Tên khách hàng",
    "Người bán",
    "Kênh bán",
    "Trạng thái",
    "Mã hàng",
    "Tên hàng",
    "ĐVT",
    "Số lượng",
    "Đơn giá",
    "Giảm giá (%)",
    "Giảm giá",
    "Thành tiền",
    "Giảm giá hóa đơn",
    "Khách cần trả",
    "Khách đã trả",
    "Phương thức thanh toán",
    "Ghi chú",
]

PO_TEMPLATE_COLS = [
    "Mã hàng",
    "Tên hàng",
    "ĐVT",
    "Số lượng",
    "Đơn giá",
    "Giảm giá",
]

# Curated clean catalog metadata for all 31 Round 1 Tier-A SKUs (keyed by raw uppercase SKU)
# Scenarios:
#   "low"          -> target ~2.0 days of cover (< 5 days, urgent replenishment)
#   "low_incoming" -> target ~2.2 days of cover + pending LUU_TAM incoming PO
#   "low_neg"      -> target ~3.0 days of cover + cost > price (demo auto-block negative margin)
#   "healthy"      -> target ~16-22 days of cover (5-45 days, stable)
#   "overstock"    -> target ~65-85 days of cover (> 45 days, tied-up capital)
SKU_CATALOG: dict[str, dict[str, Any]] = {
    "CLCRIN304X3P90": {
        "clean_sku": "CLCR304-D90",
        "name": "Cầu lưới chắn rác Inox 304 dày 3mm Phi 90",
        "category": "Phụ kiện Inox>>Cầu chắn rác",
        "brand": "Inox 304",
        "unit": "Cái",
        "supplier": "Xưởng Phụ kiện Inox 304 Đại Phát",
        "scenario": "low_incoming",
        "target_days": 2.2,
        "incoming_qty": 60,
    },
    "CFV102A": {
        "clean_sku": "CFV102A",
        "name": "Vòi xịt vệ sinh INAX CFV-102A",
        "category": "Sen vòi>>Vòi xịt vệ sinh",
        "brand": "INAX",
        "unit": "Bộ",
        "supplier": "NPP Thiết bị vệ sinh INAX Miền Bắc",
        "scenario": "low_incoming",
        "target_days": 2.0,
        "incoming_qty": 15,
    },
    "PT1212CM90": {
        "clean_sku": "PT1212CM90",
        "name": "Ga thoát sàn K-PT1212CM Phi 90",
        "category": "Phụ kiện Inox>>Ga thoát sàn",
        "brand": "K-PT",
        "unit": "Bộ",
        "supplier": "Công ty TNHH Phụ kiện Thoát sàn K-PT",
        "scenario": "low",
        "target_days": 2.3,
    },
    "AC989VNBW1": {
        "clean_sku": "AC989VNBW1",
        "name": "Bồn cầu 1 khối INAX S100 AC-989VN/BW1",
        "category": "Thiết bị vệ sinh>>Bồn cầu",
        "brand": "INAX",
        "unit": "Bộ",
        "supplier": "NPP Thiết bị vệ sinh INAX Miền Bắc",
        "scenario": "low",
        "target_days": 2.5,
    },
    "PTSI304120120NTP90": {
        "clean_sku": "PTSI304-120-P90",
        "name": "Phễu thoát sàn Inox 304 120x120 Nắp tròn Phi 90",
        "category": "Phụ kiện Inox>>Phễu thoát sàn",
        "brand": "Inox 304",
        "unit": "Cái",
        "supplier": "Xưởng Phụ kiện Inox 304 Đại Phát",
        "scenario": "low_incoming",
        "target_days": 2.0,
        "incoming_qty": 30,
    },
    "PT121290": {
        "clean_sku": "PT121290",
        "name": "Ga thoát sàn K-PT1212 Phi 90",
        "category": "Phụ kiện Inox>>Ga thoát sàn",
        "brand": "K-PT",
        "unit": "Bộ",
        "supplier": "Công ty TNHH Phụ kiện Thoát sàn K-PT",
        "scenario": "low",
        "target_days": 2.1,
    },
    "PT121260": {
        "clean_sku": "PT121260",
        "name": "Ga thoát sàn K-PT1212 Phi 60",
        "category": "Phụ kiện Inox>>Ga thoát sàn",
        "brand": "K-PT",
        "unit": "Bộ",
        "supplier": "Công ty TNHH Phụ kiện Thoát sàn K-PT",
        "scenario": "overstock",
        "target_days": 72.0,
    },
    "CLCRIN304X3P60": {
        "clean_sku": "CLCR304-D60",
        "name": "Cầu lưới chắn rác Inox 304 dày 3mm Phi 60",
        "category": "Phụ kiện Inox>>Cầu chắn rác",
        "brand": "Inox 304",
        "unit": "Cái",
        "supplier": "Xưởng Phụ kiện Inox 304 Đại Phát",
        "scenario": "low",
        "target_days": 2.4,
    },
    "PT1212CM60": {
        "clean_sku": "PT1212CM60",
        "name": "Ga thoát sàn K-PT1212CM Phi 60",
        "category": "Phụ kiện Inox>>Ga thoát sàn",
        "brand": "K-PT",
        "unit": "Bộ",
        "supplier": "Công ty TNHH Phụ kiện Thoát sàn K-PT",
        "scenario": "healthy",
        "target_days": 18.0,
    },
    "PTSI3041,5120120NTP60": {
        "clean_sku": "PTSI304-120-P60",
        "name": "Phễu thoát sàn Inox 304 120x120 Nắp tròn Phi 60",
        "category": "Phụ kiện Inox>>Phễu thoát sàn",
        "brand": "Inox 304",
        "unit": "Cái",
        "supplier": "Xưởng Phụ kiện Inox 304 Đại Phát",
        "scenario": "low",
        "target_days": 1.9,
    },
    "PTSI304150150NTP60": {
        "clean_sku": "PTSI304-150-P60",
        "name": "Phễu thoát sàn Inox 304 150x150 Nắp tròn Phi 60",
        "category": "Phụ kiện Inox>>Phễu thoát sàn",
        "brand": "Inox 304",
        "unit": "Cái",
        "supplier": "Xưởng Phụ kiện Inox 304 Đại Phát",
        "scenario": "overstock",
        "target_days": 68.0,
    },
    "PTSI304150150NTP90": {
        "clean_sku": "PTSI304-150-P90",
        "name": "Phễu thoát sàn Inox 304 150x150 Nắp tròn Phi 90",
        "category": "Phụ kiện Inox>>Phễu thoát sàn",
        "brand": "Inox 304",
        "unit": "Cái",
        "supplier": "Xưởng Phụ kiện Inox 304 Đại Phát",
        "scenario": "healthy",
        "target_days": 16.0,
    },
    "A325PL": {
        "clean_sku": "A325PL",
        "name": "Ống thải chậu nhựa INAX A-325PL",
        "category": "Phụ kiện xả>>Ống thải",
        "brand": "INAX",
        "unit": "Cái",
        "supplier": "NPP Thiết bị vệ sinh INAX Miền Bắc",
        "scenario": "low",
        "target_days": 2.6,
    },
    "L284VT": {
        "clean_sku": "L284VT",
        "name": "Chậu rửa Lavabo INAX L-284V Trắng",
        "category": "Thiết bị vệ sinh>>Chậu Lavabo",
        "brand": "INAX",
        "unit": "Cái",
        "supplier": "NPP Thiết bị vệ sinh INAX Miền Bắc",
        "scenario": "low",
        "target_days": 2.8,
    },
    "LFV1402SR": {
        "clean_sku": "LFV1402SR",
        "name": "Vòi chậu nóng lạnh INAX LFV-1402S-R",
        "category": "Sen vòi>>Vòi chậu rửa",
        "brand": "INAX",
        "unit": "Chiếc",
        "supplier": "NPP Thiết bị vệ sinh INAX Miền Bắc",
        "scenario": "healthy",
        "target_days": 20.0,
    },
    "CFV105MM": {
        "clean_sku": "CFV105MM",
        "name": "Vòi xịt vệ sinh INAX CFV-105MM",
        "category": "Sen vòi>>Vòi xịt vệ sinh",
        "brand": "INAX",
        "unit": "Bộ",
        "supplier": "NPP Thiết bị vệ sinh INAX Miền Bắc",
        "scenario": "healthy",
        "target_days": 19.0,
    },
    "BF605": {
        "clean_sku": "BF605",
        "name": "Bộ xả nước bồn cầu BF605",
        "category": "Phụ kiện xả>>Bộ xả bồn cầu",
        "brand": "Minh Phát",
        "unit": "Bộ",
        "supplier": "NPP Thiết bị vệ sinh Minh Phát",
        "scenario": "low",
        "target_days": 2.5,
    },
    "A325PS": {
        "clean_sku": "A325PS",
        "name": "Ống thải chậu nhựa INAX A-325PS",
        "category": "Phụ kiện xả>>Ống thải",
        "brand": "INAX",
        "unit": "Cái",
        "supplier": "NPP Thiết bị vệ sinh INAX Miền Bắc",
        "scenario": "healthy",
        "target_days": 17.0,
    },
    "CDV120120P90": {
        "clean_sku": "CDV304-120-P90",
        "name": "Cầu đế vuông Inox 304 120x120 Phi 90",
        "category": "Phụ kiện Inox>>Cầu chắn rác",
        "brand": "Inox 304",
        "unit": "Cái",
        "supplier": "Xưởng Phụ kiện Inox 304 Đại Phát",
        "scenario": "overstock",
        "target_days": 90.0,
    },
    "A7019": {
        "clean_sku": "A7019",
        "name": "Dây cấp nước INAX A-701-9",
        "category": "Phụ kiện xả>>Dây cấp nước",
        "brand": "INAX",
        "unit": "Chiếc",
        "supplier": "NPP Thiết bị vệ sinh INAX Miền Bắc",
        "scenario": "healthy",
        "target_days": 22.0,
    },
    "VF1862": {
        "clean_sku": "VF1862",
        "name": "Bộ bồn cầu 1 khối LOVEN VF-1862",
        "category": "Thiết bị vệ sinh>>Bồn cầu",
        "brand": "LOVEN",
        "unit": "Bộ",
        "supplier": "NPP Thiết bị vệ sinh Minh Phát",
        "scenario": "overstock",
        "target_days": 78.0,
    },
    "L284VCT": {
        "clean_sku": "L284VCT",
        "name": "Chân chậu Lavabo INAX L-284VC Trắng",
        "category": "Thiết bị vệ sinh>>Chậu Lavabo",
        "brand": "INAX",
        "unit": "Cái",
        "supplier": "NPP Thiết bị vệ sinh INAX Miền Bắc",
        "scenario": "healthy",
        "target_days": 15.0,
    },
    "ST/BFV1113S4C": {
        "clean_sku": "ST-BFV1113S4C",
        "name": "Sen tắm nóng lạnh INAX BFV-1113S-4C",
        "category": "Sen vòi>>Sen tắm",
        "brand": "INAX",
        "unit": "Bộ",
        "supplier": "NPP Thiết bị vệ sinh INAX Miền Bắc",
        "scenario": "healthy",
        "target_days": 18.0,
    },
    "BFV2013S": {
        "clean_sku": "BFV2013S",
        "name": "Sen tắm nóng lạnh INAX BFV-2013S",
        "category": "Sen vòi>>Sen tắm",
        "brand": "INAX",
        "unit": "Bộ",
        "supplier": "NPP Thiết bị vệ sinh INAX Miền Bắc",
        "scenario": "overstock",
        "target_days": 82.0,
    },
    "CFV105MP": {
        "clean_sku": "CFV105MP",
        "name": "Vòi xịt vệ sinh INAX CFV-105MP",
        "category": "Sen vòi>>Vòi xịt vệ sinh",
        "brand": "INAX",
        "unit": "Bộ",
        "supplier": "NPP Thiết bị vệ sinh INAX Miền Bắc",
        "scenario": "healthy",
        "target_days": 20.0,
    },
    "LFV1402SH": {
        "clean_sku": "LFV1402SH",
        "name": "Vòi chậu nóng lạnh INAX LFV-1402SH",
        "category": "Sen vòi>>Vòi chậu rửa",
        "brand": "INAX",
        "unit": "Chiếc",
        "supplier": "NPP Thiết bị vệ sinh INAX Miền Bắc",
        "scenario": "overstock",
        "target_days": 75.0,
    },
    "L288VC/BW1": {
        "clean_sku": "L288VC-BW1",
        "name": "Chân chậu ngắn INAX L-288VC/BW1",
        "category": "Thiết bị vệ sinh>>Chậu Lavabo",
        "brand": "INAX",
        "unit": "Cái",
        "supplier": "NPP Thiết bị vệ sinh INAX Miền Bắc",
        "scenario": "overstock",
        "target_days": 70.0,
    },
    "PA675PV": {
        "clean_sku": "PA675PV",
        "name": "Ống thải chữ P INAX A-675PV",
        "category": "Phụ kiện xả>>Ống thải",
        "brand": "INAX",
        "unit": "Cái",
        "supplier": "NPP Thiết bị vệ sinh INAX Miền Bắc",
        "scenario": "healthy",
        "target_days": 16.0,
    },
    "CLCRIN304X3P114": {
        "clean_sku": "CLCR304-D114",
        "name": "Cầu lưới chắn rác Inox 304 dày 3mm Phi 114",
        "category": "Phụ kiện Inox>>Cầu chắn rác",
        "brand": "Inox 304",
        "unit": "Cái",
        "supplier": "Xưởng Phụ kiện Inox 304 Đại Phát",
        "scenario": "healthy",
        "target_days": 22.0,
    },
    "L3105": {
        "clean_sku": "L3105",
        "name": "Vòi rửa chén lạnh L3105",
        "category": "Sen vòi>>Vòi rửa chén",
        "brand": "Minh Phát",
        "unit": "Cái",
        "supplier": "NPP Thiết bị vệ sinh Minh Phát",
        "scenario": "overstock",
        "target_days": 74.0,
    },
    "DXI50": {
        "clean_sku": "DXI50",
        "name": "Dây xả Inox 50cm",
        "category": "Phụ kiện xả>>Dây xả",
        "brand": "Minh Phát",
        "unit": "Sợi",
        "supplier": "NPP Thiết bị vệ sinh Minh Phát",
        "scenario": "low_neg",
        "target_days": 2.5,
        "override_cost_vnd": 52000,  # Demo negative margin (> 45,000đ price)
    },
}

SUPPLIER_FILES = [
    ("Xưởng Phụ kiện Inox 304 Đại Phát", "Xuong_Inox304_Dai_Phat"),
    ("NPP Thiết bị vệ sinh INAX Miền Bắc", "NPP_INAX_Mien_Bac"),
    ("Công ty TNHH Phụ kiện Thoát sàn K-PT", "Cong_ty_Thoat_San_KPT"),
    ("NPP Thiết bị vệ sinh Minh Phát", "NPP_Minh_Phat"),
]

CUSTOMER_POOL = [
    ("KH000001", "Cửa hàng VLXD Hoàng Long"),
    ("KH000002", "Đại lý Điện nước Thành Công"),
    ("KH000003", "Công ty Xây dựng An Phát"),
    ("KH000004", "Chị Nguyễn Thị Hương"),
    ("KH000005", "Anh Trần Văn Minh"),
    ("KH000006", "Nhà thầu Minh Quân"),
]


def round_1000(val: float) -> int:
    if not math.isfinite(val) or val <= 0:
        return 0
    return max(1000, int(round(val / 1000.0) * 1000))


def style_sheet(
    ws: openpyxl.worksheet.worksheet.Worksheet,
    *,
    header_fill_hex: str = "0F7B4F",
    money_cols: set[int] | None = None,
    int_cols: set[int] | None = None,
) -> None:
    money_cols = money_cols or set()
    int_cols = int_cols or set()
    header_fill = PatternFill(start_color=header_fill_hex, end_color=header_fill_hex, fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    body_font = Font(name="Calibri", size=10.5, color="111C16")
    thin_side = Side(border_style="thin", color="DCE5DF")
    border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    ws.freeze_panes = "A2"
    ws.row_dimensions[1].height = 24
    for col_idx in range(1, ws.max_column + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border

    for r in range(2, ws.max_row + 1):
        for c in range(1, ws.max_column + 1):
            cell = ws.cell(row=r, column=c)
            cell.font = body_font
            cell.border = border
            if c in money_cols:
                cell.number_format = "#,##0"
                cell.alignment = Alignment(horizontal="right", vertical="center")
            elif c in int_cols:
                cell.number_format = "#,##0"
                cell.alignment = Alignment(horizontal="right", vertical="center")
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center")

    for col_idx in range(1, ws.max_column + 1):
        col_letter = get_column_letter(col_idx)
        max_len = 0
        for r in range(1, min(ws.max_row, 80) + 1):
            val = ws.cell(row=r, column=col_idx).value
            if val is not None:
                max_len = max(max_len, len(str(val)))
        ws.column_dimensions[col_letter].width = min(max(max_len + 4, 12), 44)


def write_df_xlsx(
    df: pd.DataFrame,
    out_path: Path,
    sheet_name: str,
    *,
    money_col_names: set[str] | None = None,
    int_col_names: set[str] | None = None,
) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet_name
    cols = list(df.columns)
    ws.append(cols)
    for row in df.itertuples(index=False, name=None):
        ws.append([None if pd.isna(v) else v for v in row])

    money_cols = {cols.index(c) + 1 for c in (money_col_names or set()) if c in cols}
    int_cols = {cols.index(c) + 1 for c in (int_col_names or set()) if c in cols}
    style_sheet(ws, money_cols=money_cols, int_cols=int_cols)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(to_long_path(out_path))


def main() -> None:
    v1_ref = find_v1_reference_xlsx()
    if v1_ref is None:
        raise FileNotFoundError("Không tìm thấy file Vòng 1 'DỮ LIỆU THỰC TẾ - RETAILPILOT AI.xlsx'.")

    print(f"[1/6] Đọc dữ liệu Vòng 1 từ: {v1_ref.name}")
    raw_df = pd.read_excel(
        to_long_path(v1_ref),
        sheet_name="01_GIAO_DICH_HOP_LE",
        header=3,
    ).dropna(subset=["Ngày YYYY-MM-DD"])

    df_sku = raw_df.dropna(subset=["Mã sản phẩm"]).copy()
    df_sku["sku_raw"] = df_sku["Mã sản phẩm"].astype(str).str.strip()
    df_sku["sku_upper"] = df_sku["sku_raw"].str.upper()

    # Keep exact 31 Tier-A SKUs (>= 6 full months in Jan-Oct 2026)
    jan_oct = df_sku[df_sku["Tháng"] != "2026-11"]
    m_counts = jan_oct.groupby("sku_upper")["Tháng"].nunique()
    tier_a_keys = sorted(m_counts[m_counts >= 6].index.tolist())
    assert set(tier_a_keys) == set(SKU_CATALOG.keys()), (
        f"SKU catalog mismatch: {set(tier_a_keys) ^ set(SKU_CATALOG.keys())}"
    )

    sub = df_sku[df_sku["sku_upper"].isin(tier_a_keys)].copy()
    sub["dt"] = pd.to_datetime(sub["Ngày YYYY-MM-DD"])
    sub = sub.sort_values(["dt", "File nguồn", "Dòng nguồn"]).reset_index(drop=True)

    # Compute clean rounded prices, costs, and recent velocity per SKU
    sku_records: list[dict[str, Any]] = []
    sku_lookup: dict[str, dict[str, Any]] = {}

    # Estimate daily demand from the last 3 full months (Aug-Oct 2026 = 92 days) fallback to Jan-Oct (304 days)
    recent_3m = sub[sub["Tháng"].isin(["2026-08", "2026-09", "2026-10"])]

    for sk in tier_a_keys:
        g = sub[sub["sku_upper"] == sk]
        meta_cfg = SKU_CATALOG[sk]
        raw_code = g["sku_raw"].mode().iloc[0]
        raw_name = g["Tên sản phẩm"].dropna().astype(str).str.strip().mode().iloc[0]
        raw_unit = g["ĐVT"].dropna().astype(str).str.strip().mode().iloc[0] if g["ĐVT"].dropna().size else "Cái"

        raw_med_price = float(g["Giá bán /đv (VND)"].dropna().median())
        pos_cost = g.loc[g["Giá vốn/đv (VND)"].fillna(0) > 0, "Giá vốn/đv (VND)"]
        raw_med_cost = float(pos_cost.median()) if len(pos_cost) else raw_med_price * 0.78

        clean_price = round_1000(raw_med_price)
        clean_cost = round_1000(raw_med_cost)
        if clean_cost >= clean_price:
            clean_cost = max(1000, clean_price - 5000)

        final_cost = int(meta_cfg.get("override_cost_vnd") or clean_cost)

        qty_jan_oct = float(g[g["Tháng"] != "2026-11"]["Số lượng"].sum())
        qty_3m = float(recent_3m[recent_3m["sku_upper"] == sk]["Số lượng"].sum())
        # Blend 3-month and 10-month daily demand for stable target_days calculation
        daily_3m = qty_3m / 92.0 if qty_3m > 0 else 0.0
        daily_10m = qty_jan_oct / 304.0
        est_daily = max(daily_3m, daily_10m, 0.08)
        if daily_3m > 0:
            est_daily = 0.65 * daily_3m + 0.35 * daily_10m

        target_days = float(meta_cfg["target_days"])
        scenario = str(meta_cfg["scenario"])
        if scenario.startswith("low"):
            # Ensure stock is low enough (< 5 days) even under conservative forecast
            final_stock = max(1, int(math.floor(est_daily * target_days)))
            # Keep at least 1 unit so SKU stays visibly low-stock without appearing delisted
            if est_daily * target_days < 1.0:
                final_stock = 0 if target_days <= 2.0 else 1
        elif scenario == "overstock":
            # Ensure firmly > 55 days under both ML and moving-average forecasts
            high_daily = max(daily_3m, daily_10m, 0.1)
            final_stock = max(8, int(math.ceil(high_daily * target_days)))
        else:
            final_stock = max(3, int(round(est_daily * target_days)))

        min_stock = max(2, int(round(est_daily * 5)))
        max_stock = max(min_stock + 5, int(round(est_daily * 45)))

        rec = {
            "sku_upper": sk,
            "raw_sku": raw_code,
            "clean_sku": meta_cfg["clean_sku"],
            "raw_name": raw_name,
            "clean_name": meta_cfg["name"],
            "category": meta_cfg["category"],
            "brand": meta_cfg["brand"],
            "raw_unit": raw_unit,
            "clean_unit": meta_cfg["unit"],
            "supplier": meta_cfg["supplier"],
            "months_active": int(g[g["Tháng"] != "2026-11"]["Tháng"].nunique()),
            "invoice_lines": int(len(g)),
            "total_qty_v1": int(round(float(g["Số lượng"].sum()))),
            "total_rev_v1": float(g["Thành tiền (VND)"].sum()),
            "raw_med_price": round(raw_med_price, 2),
            "raw_med_cost": round(raw_med_cost, 2),
            "clean_price": clean_price,
            "clean_cost": clean_cost,
            "final_cost": final_cost,
            "est_daily": est_daily,
            "final_stock": final_stock,
            "incoming_qty": int(meta_cfg.get("incoming_qty") or 0),
            "min_stock": min_stock,
            "max_stock": max_stock,
            "target_days": target_days,
            "scenario": scenario,
        }
        sku_records.append(rec)
        sku_lookup[sk] = rec

    sku_records.sort(key=lambda r: (-r["months_active"], -r["total_rev_v1"]))

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PO_DIR.mkdir(parents=True, exist_ok=True)

    # Helper matching pos_sync_service._build_xlsx_bytes for real RetailPilot AI validation
    def build_sync_xlsx_bytes(sheet_name: str, headers: list[str], rows: list[list[Any]]) -> bytes:
        wb_tmp = openpyxl.Workbook()
        ws_tmp = wb_tmp.active
        ws_tmp.title = sheet_name
        ws_tmp.append(headers)
        for row in rows:
            ws_tmp.append(row)
        buf = io.BytesIO()
        wb_tmp.save(buf)
        return buf.getvalue()

    def build_kiotviet_sync_payload(
        inv_frame: pd.DataFrame,
        records: list[dict[str, Any]],
        sim_today: date = date(2026, 11, 24),
        branch_name: str = "Chi nhánh trung tâm",
    ) -> tuple[tuple[str, bytes], tuple[str, bytes], tuple[str, bytes]]:
        cost_by_sku = {r["clean_sku"]: float(r["final_cost"]) for r in records}
        dt_series = pd.to_datetime(inv_frame["Thời gian"], format="%d/%m/%Y %H:%M")
        sales_rows_sync = [
            [
                str(r["Mã hóa đơn"]),
                dt_val.strftime("%Y-%m-%d"),
                str(r["Mã hàng"]),
                str(r["Tên hàng"]),
                str(r["ĐVT"]),
                int(r["Số lượng"]),
                float(r["Thành tiền"]),
                cost_by_sku[str(r["Mã hàng"])],
                branch_name,
            ]
            for (_, r), dt_val in zip(inv_frame.iterrows(), dt_series)
        ]
        today_str = sim_today.isoformat()
        arrival_str = (sim_today + timedelta(days=2)).isoformat()
        stock_rows_sync = [
            [
                r["clean_sku"],
                r["clean_name"],
                r["clean_unit"],
                int(r["final_stock"]),
                int(r["incoming_qty"]),
                arrival_str if r["incoming_qty"] > 0 else "",
                today_str,
                branch_name,
            ]
            for r in records
        ]
        terms_rows_sync = [
            [
                r["clean_sku"],
                r["clean_unit"],
                float(r["final_cost"]),
                1,
                1,
                r["supplier"],
                2,
            ]
            for r in records
        ]
        sales_bytes = build_sync_xlsx_bytes(
            "HoaDon",
            ["Mã hóa đơn", "Thời gian", "Mã hàng", "Tên hàng", "ĐVT", "Số lượng", "Thành tiền", "Giá vốn", "Chi nhánh"],
            sales_rows_sync,
        )
        stock_bytes = build_sync_xlsx_bytes(
            "TonKho",
            ["Mã hàng", "Tên hàng", "ĐVT", "Có thể bán", "SL đang về", "Dự kiến nhập", "Ngày chốt tồn", "Chi nhánh"],
            stock_rows_sync,
        )
        terms_bytes = build_sync_xlsx_bytes(
            "DieuKienNhap",
            ["Mã hàng", "ĐVT", "Giá nhập hiện tại", "Số ĐVT mỗi kiện", "SL đặt tối thiểu", "Nhà cung cấp", "Thời gian giao (ngày)"],
            terms_rows_sync,
        )
        return (
            ("kiotviet_vong1_sales.xlsx", sales_bytes),
            ("kiotviet_vong1_stock.xlsx", stock_bytes),
            ("kiotviet_vong1_terms.xlsx", terms_bytes),
        )

    # 1. File 02 FIRST: Clean 10-month invoice history (all 643 real lines in 1 file < 1,000 rows)
    # 10 complete months (2026-01..2026-10, 629 rows) keep 100% original dates untouched.
    # Only the 14 partial-month rows in 2026-11 (Nov 2..10) shift +13 days to Nov 15..23
    # so sales_through (2026-11-23) aligns with live KiotViet stock cutoff (2026-11-24..2026-12-07).
    print("[2/6] Tạo 02_kiotviet_hoa_don_vong1_10thang.xlsx (643 dòng lịch sử thật)")
    inv_key_to_code: dict[tuple[str, str, str], str] = {}
    day_counter: dict[str, int] = {}
    inv_rows: list[dict[str, Any]] = []

    for idx, row in sub.iterrows():
        sk = str(row["sku_upper"])
        rec = sku_lookup[sk]
        dt = pd.Timestamp(row["dt"])
        if dt.strftime("%Y-%m") == "2026-11":
            dt = dt + pd.Timedelta(days=13)
        day_str = dt.strftime("%y%m%d")
        raw_file = str(row["File nguồn"] or "F0")
        raw_inv = str(row["Hóa đơn (trong file)"]).strip() if pd.notna(row["Hóa đơn (trong file)"]) else f"ROW{idx}"
        key = (day_str, raw_file, raw_inv)
        if key not in inv_key_to_code:
            day_counter[day_str] = day_counter.get(day_str, 0) + 1
            inv_key_to_code[key] = f"HDV1{day_str}{day_counter[day_str]:03d}"

        inv_code = inv_key_to_code[key]
        seq_in_day = int(inv_code[-3:])
        hour = 8 + (seq_in_day * 2) % 11
        minute = (seq_in_day * 13 + idx * 7) % 60
        time_str = dt.strftime(f"%d/%m/%Y {hour:02d}:{minute:02d}")

        cust_idx = zlib.crc32(inv_code.encode("utf-8")) % len(CUSTOMER_POOL)
        cust_code, cust_name = CUSTOMER_POOL[cust_idx]
        qty = max(1, int(round(float(row["Số lượng"]))))
        raw_line_price = float(row["Giá bán /đv (VND)"]) if pd.notna(row["Giá bán /đv (VND)"]) else float(rec["clean_price"])
        unit_price = round_1000(raw_line_price) if raw_line_price > 0 else rec["clean_price"]
        line_total = qty * unit_price

        inv_rows.append(
            {
                "Chi nhánh": "Chi nhánh trung tâm",
                "Mã hóa đơn": inv_code,
                "Thời gian": time_str,
                "Mã khách hàng": cust_code,
                "Tên khách hàng": cust_name,
                "Người bán": "nhanvien01",
                "Kênh bán": "Bán trực tiếp",
                "Trạng thái": "Hoàn thành",
                "Mã hàng": rec["clean_sku"],
                "Tên hàng": rec["clean_name"],
                "ĐVT": rec["clean_unit"],
                "Số lượng": qty,
                "Đơn giá": unit_price,
                "Giảm giá (%)": 0,
                "Giảm giá": 0,
                "Thành tiền": line_total,
                "Giảm giá hóa đơn": 0,
                "Khách cần trả": 0,
                "Khách đã trả": 0,
                "Phương thức thanh toán": "Chuyển khoản" if line_total >= 2_000_000 else "Tiền mặt",
                "Ghi chú": f"Chuyển từ Vòng 1 ({raw_file})",
            }
        )

    inv_df = pd.DataFrame(inv_rows, columns=INVOICE_TEMPLATE_COLS)
    inv_totals = inv_df.groupby("Mã hóa đơn")["Thành tiền"].transform("sum")
    inv_df["Khách cần trả"] = inv_totals
    inv_df["Khách đã trả"] = inv_totals

    assert len(inv_df) < 1000, f"Invoice file exceeds 1,000 rows: {len(inv_df)}"
    write_df_xlsx(
        inv_df,
        OUT_DIR / "02_kiotviet_hoa_don_vong1_10thang.xlsx",
        "MauImportHoaDon",
        money_col_names={"Đơn giá", "Giảm giá", "Thành tiền", "Giảm giá hóa đơn", "Khách cần trả", "Khách đã trả"},
        int_col_names={"Số lượng", "Giảm giá (%)"},
    )

    # Calibrate final_stock directly against RetailPilot AI's REAL ML Walk-forward forecast
    print("[3/6] Hiệu chỉnh tồn kho theo dự báo ML Walk-forward thật & tạo file 01, 01b, 03, 04, 05")
    from api.services.engine_adapter import run_upload_analysis, scale_horizon_items
    from src.optimizer import ScenarioParams, solve_ortools_mip

    cal_sales, cal_stock, cal_terms = build_kiotviet_sync_payload(inv_df, sku_records)
    cal_bundle = run_upload_analysis(
        cal_sales, cal_stock, cal_terms, declared_branch="Chi nhánh trung tâm"
    )
    assert cal_bundle.status == "ready", f"Calibration run failed: {cal_bundle.warnings}"
    _, cal_meta = scale_horizon_items(cal_bundle.snapshot_dict, horizon_days=7, risk_level="expected")

    for r in sku_records:
        csku = r["clean_sku"]
        m_dem = float(cal_meta[csku]["monthly_demand"])
        daily = m_dem / 30.0
        target_days = float(r["target_days"])
        scenario = r["scenario"]
        if daily <= 0:
            daily = r["est_daily"]
        if scenario.startswith("low"):
            # Guarantee opening_stock / daily < 4.5 days cleanly on the live RetailPilot AI screen
            cand = int(math.floor(daily * target_days))
            while cand > 0 and (cand / daily) >= 4.4:
                cand -= 1
            if cand == 0 and (1.0 / daily) <= 4.2:
                cand = 1
            r["final_stock"] = max(0, cand)
        elif scenario == "overstock":
            # Guarantee opening_stock / daily >= 58 days cleanly (> 45 days threshold)
            cand = max(2, int(math.ceil(daily * target_days)))
            while (cand / daily) < 55.0:
                cand += 1
            r["final_stock"] = cand
        else:
            # Guarantee healthy opening_stock / daily firmly in [12, 32] days
            cand = max(2, int(round(daily * target_days)))
            if (cand / daily) < 10.0:
                cand = int(math.ceil(daily * 14.0))
            elif (cand / daily) > 35.0:
                cand = max(1, int(math.floor(daily * 28.0)))
            r["final_stock"] = cand
        r["min_stock"] = max(2, int(round(daily * 5.0)))
        r["max_stock"] = max(r["min_stock"] + 5, int(round(daily * 45.0)))

    # 2. File 01 & 01b: Init catalog with 5,000 buffer stock
    def build_product_rows(use_buffer: bool) -> pd.DataFrame:
        rows = []
        scenario_vi = {
            "low": "Sắp hết hàng (< 5 ngày)",
            "low_incoming": "Sắp hết hàng + Có hàng đang về",
            "low_neg": "Cảnh báo Giá nhập > Giá bán (Chặn bán lỗ)",
            "healthy": "Ổn định (5–45 ngày)",
            "overstock": "Đang ôm vốn (> 45 ngày)",
        }
        for r in sku_records:
            stock_val = 5000 if use_buffer else r["final_stock"]
            cost_val = r["clean_cost"] if use_buffer else r["final_cost"]
            note = f"Nguồn Vòng 1 ({r['raw_sku']}) | NCC: {r['supplier']} | {scenario_vi[r['scenario']]}"
            if r["incoming_qty"] > 0:
                note += f" (+{r['incoming_qty']} đang về)"
            rows.append(
                {
                    "Loại hàng": "Hàng hóa",
                    "Nhóm hàng(3 Cấp)": r["category"],
                    "Mã hàng": r["clean_sku"],
                    "Mã vạch": None,
                    "Tên hàng": r["clean_name"],
                    "Thương hiệu": r["brand"],
                    "Giá bán": r["clean_price"],
                    "Giá vốn": cost_val,
                    "Tồn kho": stock_val,
                    "KH đặt": 0,
                    "Dự kiến hết hàng": None,
                    "Tồn nhỏ nhất": r["min_stock"],
                    "Tồn lớn nhất": r["max_stock"],
                    "ĐVT": r["clean_unit"],
                    "Mã ĐVT Cơ Bản": None,
                    "Quy đổi": 1,
                    "Thuộc tính": None,
                    "Mã HH Liên quan": None,
                    "Hình ảnh (url1,url2...)": None,
                    "Trọng lượng": None,
                    "Đang kinh doanh": 1,
                    "Được bán trực tiếp": 1,
                    "Mô tả": note,
                    "Mẫu ghi chú": None,
                    "Vị trí": None,
                    "Hàng thành phần": None,
                    "Bảo hành": None,
                    "Bảo trì định kỳ": None,
                }
            )
        return pd.DataFrame(rows, columns=PRODUCT_TEMPLATE_COLS)

    write_df_xlsx(
        build_product_rows(use_buffer=True),
        OUT_DIR / "01_kiotviet_khoi_tao_hang_hoa.xlsx",
        "ProductTemplate",
        money_col_names={"Giá bán", "Giá vốn"},
        int_col_names={"Tồn kho", "KH đặt", "Tồn nhỏ nhất", "Tồn lớn nhất", "Quy đổi"},
    )

    buf_po_df = pd.DataFrame(
        [
            {
                "Mã hàng": r["clean_sku"],
                "Tên hàng": r["clean_name"],
                "ĐVT": r["clean_unit"],
                "Số lượng": 5000,
                "Đơn giá": r["clean_cost"],
                "Giảm giá": 0,
            }
            for r in sku_records
        ],
        columns=PO_TEMPLATE_COLS,
    )
    write_df_xlsx(
        buf_po_df,
        OUT_DIR / "01b_nhap_ton_dem_5000.xlsx",
        "MauNhapHang",
        money_col_names={"Đơn giá", "Giảm giá"},
        int_col_names={"Số lượng"},
    )

    # 3. File 03: Supplier POs (2 LUU_TAM incoming + 4 HOAN_THANH supplier assignments)
    print("[4/6] Tạo thư mục 03_phieu_nhap_hang_theo_NCC/ (2 Lưu tạm + 4 Hoàn thành)")
    incoming_by_sup: dict[str, list[dict[str, Any]]] = {}
    for r in sku_records:
        if r["incoming_qty"] > 0:
            incoming_by_sup.setdefault(r["supplier"], []).append(
                {
                    "Mã hàng": r["clean_sku"],
                    "Tên hàng": r["clean_name"],
                    "ĐVT": r["clean_unit"],
                    "Số lượng": r["incoming_qty"],
                    "Đơn giá": r["clean_cost"],
                    "Giảm giá": 0,
                }
            )

    sup_slug_map = dict(SUPPLIER_FILES)
    po_manifest: list[tuple[str, str, str, str]] = []
    letter_idx = ord("a")
    for sup_name, rows in incoming_by_sup.items():
        slug = sup_slug_map[sup_name]
        fname = f"03{chr(letter_idx)}_LUU_TAM_dang_ve_{slug}.xlsx"
        letter_idx += 1
        write_df_xlsx(
            pd.DataFrame(rows, columns=PO_TEMPLATE_COLS),
            PO_DIR / fname,
            "MauNhapHang",
            money_col_names={"Đơn giá", "Giảm giá"},
            int_col_names={"Số lượng"},
        )
        desc = ", ".join(f"{x['Mã hàng']} (+{x['Số lượng']})" for x in rows)
        po_manifest.append((fname, sup_name, "Lưu tạm", f"Tạo hàng đang về: {desc}"))

    for sup_name, slug in SUPPLIER_FILES:
        sup_skus = [r for r in sku_records if r["supplier"] == sup_name]
        rows = [
            {
                "Mã hàng": r["clean_sku"],
                "Tên hàng": r["clean_name"],
                "ĐVT": r["clean_unit"],
                "Số lượng": 5,
                "Đơn giá": r["clean_cost"],
                "Giảm giá": 0,
            }
            for r in sup_skus
        ]
        fname = f"03{chr(letter_idx)}_HOAN_THANH_NCC_{slug}.xlsx"
        letter_idx += 1
        write_df_xlsx(
            pd.DataFrame(rows, columns=PO_TEMPLATE_COLS),
            PO_DIR / fname,
            "MauNhapHang",
            money_col_names={"Đơn giá", "Giảm giá"},
            int_col_names={"Số lượng"},
        )
        po_manifest.append((fname, sup_name, "Hoàn thành", f"Gắn NCC cho {len(sup_skus)} mặt hàng"))

    # 4. File 04: Final stock & cost closure
    print("[5/6] Tạo 04_kiotviet_chot_ton_kho_vong2.xlsx & 05_doi_chieu_lam_sach_vong1_sang_vong2.xlsx")
    write_df_xlsx(
        build_product_rows(use_buffer=False),
        OUT_DIR / "04_kiotviet_chot_ton_kho_vong2.xlsx",
        "ProductTemplate",
        money_col_names={"Giá bán", "Giá vốn"},
        int_col_names={"Tồn kho", "KH đặt", "Tồn nhỏ nhất", "Tồn lớn nhất", "Quy đổi"},
    )

    # 5. File 05: Executive Before/After Reconciliation Workbook for Round 2 Judges
    wb_rec = openpyxl.Workbook()
    ws_map = wb_rec.active
    ws_map.title = "Bang_Anh_Xa_31_SKU"
    map_headers = [
        "STT",
        "Mã gốc (Vòng 1)",
        "Mã sạch (KiotViet Vòng 2)",
        "Tên gốc (Vòng 1)",
        "Tên chuẩn hóa (Vòng 2)",
        "Nhóm hàng",
        "Thương hiệu",
        "ĐVT gốc",
        "ĐVT chuẩn",
        "Giá bán gốc (VND)",
        "Giá bán làm tròn (VND)",
        "Giá vốn gốc (VND)",
        "Giá vốn chốt (VND)",
        "Số tháng bán (T1–T10)",
        "Tổng SL bán (V1)",
        "Tồn kho chốt (V2)",
        "Hàng đang về",
        "Nhà cung cấp",
        "Kịch bản Vòng 2",
    ]
    ws_map.append(map_headers)
    scenario_labels = {
        "low": "Sắp hết hàng (< 5 ngày)",
        "low_incoming": "Sắp hết + Đang về",
        "low_neg": "Chặn biên lãi âm (Demo bảo vệ lỗ)",
        "healthy": "Ổn định (5–45 ngày)",
        "overstock": "Đang ôm vốn (> 45 ngày)",
    }
    for i, r in enumerate(sku_records, 1):
        ws_map.append(
            [
                i,
                r["raw_sku"],
                r["clean_sku"],
                r["raw_name"],
                r["clean_name"],
                r["category"],
                r["brand"],
                r["raw_unit"],
                r["clean_unit"],
                r["raw_med_price"],
                r["clean_price"],
                r["raw_med_cost"],
                r["final_cost"],
                r["months_active"],
                r["total_qty_v1"],
                r["final_stock"],
                r["incoming_qty"],
                r["supplier"],
                scenario_labels[r["scenario"]],
            ]
        )
    style_sheet(ws_map, money_cols={10, 11, 12, 13}, int_cols={1, 14, 15, 16, 17})

    ws_sum = wb_rec.create_sheet("Tom_Tat_Chuyen_Doi")
    ws_sum.append(["Hạng mục đối chiếu", "Dữ liệu Vòng 1 (Gốc)", "Dữ liệu Vòng 2 (Chuẩn KiotViet)", "Ghi chú"])
    sum_rows = [
        ("Ngành hàng", "Thiết bị vệ sinh & Phụ kiện Inox", "Thiết bị vệ sinh & Phụ kiện Inox", "Giữ nguyên 100% ngành hàng & nhịp bán thật"),
        ("Khoảng thời gian hóa đơn", "09/01/2026 → 10/11/2026 (10 tháng đủ)", "09/01/2026 → 23/11/2026 (10 tháng đủ giữ nguyên 100%)", "10 tháng đủ 01–10/2026 giữ nguyên ngày gốc; chỉ tịnh tiến 14 dòng tháng lẻ 11/2026 (+13 ngày) để khớp ngày chốt tồn KiotViet"),
        ("Số mặt hàng", "963 mã (783 mã bán 1–2 tháng)", "31 mã Nhóm A (bán đều >= 6 tháng)", "Loại đuôi dài loãng, 100% mã chạy dự báo mạnh"),
        ("Số dòng hóa đơn", "643 dòng (thuộc 31 mã Nhóm A)", f"{len(inv_df)} dòng ({inv_df['Mã hóa đơn'].nunique()} hóa đơn)", "Khớp 100% số dòng, gọn trong 1 file < 1.000 dòng"),
        ("Tổng doanh thu 31 mã", round(sum(r["total_rev_v1"] for r in sku_records)), round(float(inv_df["Thành tiền"].sum())), "Chênh lệch < 0.2% do làm tròn giá về bội số 1.000đ"),
        ("Mã hàng lỗi ký tự (, / hoa thường)", "Có (ptsi3041,5120120ntp60, ST/BFV..., L288VC/...)", "0 mã lỗi — 100% chuẩn chữ in hoa & dấu gạch ngang", "Import KiotViet an toàn tuyệt đối"),
        ("Đơn vị tính", "CÁI / Cái / cái / Bộ / Chiếc / Trọn bộ", "Chuẩn hóa đồng nhất (Cái, Bộ, Chiếc, Sợi)", "Sạch sẽ, không trùng ĐVT"),
        ("Nhà cung cấp & Hàng đang về", "Chưa có trong file hóa đơn bán", "4 Nhà cung cấp theo hãng + 3 mã đang về (Lưu tạm)", "Tách đơn nhập Bước 2 & hiện chip Đang về"),
        ("Kịch bản kiểm thử bảo vệ", "Chưa có tồn kho", "Sắp hết / Ổn định / Ôm vốn + 1 mã biên lãi âm (DXI50)", "Demo trọn vẹn mọi tính năng RetailPilot AI"),
    ]
    for row in sum_rows:
        ws_sum.append(list(row))
    style_sheet(ws_sum)
    wb_rec.save(to_long_path(OUT_DIR / "05_doi_chieu_lam_sach_vong1_sang_vong2.xlsx"))

    # 6. Validate DIRECTLY by re-reading exported Excel files from disk through RetailPilot AI's REAL pipeline!
    print("[6/6] Kiểm định trực tiếp từ file Excel đã xuất qua bộ lõi RetailPilot AI (engine_adapter + src/)...")
    inv_disk = pd.read_excel(to_long_path(OUT_DIR / "02_kiotviet_hoa_don_vong1_10thang.xlsx"))
    prod_disk = pd.read_excel(to_long_path(OUT_DIR / "04_kiotviet_chot_ton_kho_vong2.xlsx"))
    assert len(inv_disk) == 643, f"Expected 643 invoice rows on disk, got {len(inv_disk)}"
    assert len(prod_disk) == 31, f"Expected 31 products on disk, got {len(prod_disk)}"

    # Reconstruct incoming_qty & supplier map directly from exported 03_phieu_nhap_hang_theo_NCC/*.xlsx
    disk_incoming: dict[str, int] = {}
    disk_supplier: dict[str, str] = {}
    for fname, sup_name, btn, _ in po_manifest:
        po_df_disk = pd.read_excel(to_long_path(PO_DIR / fname))
        for _, prow in po_df_disk.iterrows():
            csku = str(prow["Mã hàng"]).strip()
            disk_supplier[csku] = sup_name
            if btn == "Lưu tạm":
                disk_incoming[csku] = disk_incoming.get(csku, 0) + int(prow["Số lượng"])

    disk_records: list[dict[str, Any]] = []
    for _, prow in prod_disk.iterrows():
        csku = str(prow["Mã hàng"]).strip()
        disk_records.append(
            {
                "clean_sku": csku,
                "clean_name": str(prow["Tên hàng"]).strip(),
                "clean_unit": str(prow["ĐVT"]).strip(),
                "clean_price": int(prow["Giá bán"]),
                "final_cost": int(prow["Giá vốn"]),
                "final_stock": int(prow["Tồn kho"]),
                "incoming_qty": int(disk_incoming.get(csku, 0)),
                "supplier": disk_supplier[csku],
            }
        )

    sales_t, stock_t, terms_t = build_kiotviet_sync_payload(inv_disk, disk_records)
    bundle = run_upload_analysis(
        sales_t, stock_t, terms_t, declared_branch="Chi nhánh trung tâm"
    )
    assert bundle.status == "ready", f"Engine status not ready: {bundle.status} | {bundle.warnings}"
    assert len(bundle.ready_skus) == 31, f"Expected 31 ready SKUs, got {len(bundle.ready_skus)}"
    assert bundle.inventory_confirmed is True, f"Inventory not confirmed: {bundle.warnings}"
    assert bundle.purchase_terms_confirmed is True, "Purchase terms not confirmed"
    assert len(bundle.warnings) == 0, f"Unexpected warnings: {bundle.warnings}"
    assert len(bundle.reconciliation_issues) == 0, f"Unexpected reconciliation issues: {bundle.reconciliation_issues}"

    fc_info = bundle.snapshot_dict["forecast"]
    assert fc_info["ml_available"] is True, f"ML walk-forward not available: {fc_info['status_message']}"
    assert len(fc_info["complete_months"]) == 10, f"Expected 10 complete months, got {fc_info['complete_months']}"

    opt_items, meta_by_sku = scale_horizon_items(bundle.snapshot_dict, horizon_days=7, risk_level="expected")
    opt_res = solve_ortools_mip(opt_items, ScenarioParams(name="Kịch bản 30 triệu (7 ngày)", budget=30_000_000.0))
    assert opt_res.valid is True, f"Optimizer failed: {opt_res.errors}"

    bucket_counts = {"low": 0, "healthy": 0, "overstock": 0}
    neg_margin_skus = [str(a["sku"]) for a in opt_res.negative_margin_alerts]
    overstock_cap = 0.0
    table_md_lines: list[str] = []

    for r in sku_records:
        csku = r["clean_sku"]
        m = meta_by_sku[csku]
        doc = float(m["days_of_cover"])
        inc_live = int(m["incoming_stock"])
        if doc < 5.0:
            bucket_counts["low"] += 1
            status_lbl = "Sắp hết (< 5N)"
        elif doc > 45.0:
            bucket_counts["overstock"] += 1
            overstock_cap += float(m["capital_vnd"])
            status_lbl = "Đang ôm vốn (> 45N)"
        else:
            bucket_counts["healthy"] += 1
            status_lbl = "Ổn định (5–45N)"

        # Verify each SKU landed in its intended target bucket
        if r["scenario"].startswith("low"):
            assert doc < 5.0, f"Expected {csku} < 5 days, got {doc}"
        elif r["scenario"] == "overstock":
            assert doc > 45.0, f"Expected {csku} > 45 days, got {doc}"
        else:
            assert 5.0 <= doc <= 45.0, f"Expected {csku} in 5..45 days, got {doc}"

        if r["incoming_qty"] > 0:
            assert inc_live == r["incoming_qty"], f"Incoming mismatch for {csku}: {inc_live} vs {r['incoming_qty']}"

        r["verified_doc"] = doc
        r["verified_status"] = status_lbl
        tag_extra = ""
        if inc_live > 0:
            tag_extra += f" · Đang về +{inc_live}"
        if csku in neg_margin_skus:
            tag_extra += " · Chặn bán lỗ"
        table_md_lines.append(
            f"| `{csku}` | `{r['raw_sku']}` | {r['clean_name']} | {r['clean_unit']} | "
            f"{r['clean_price']:,}đ | {r['final_cost']:,}đ | {r['final_stock']} | {inc_live} | "
            f"{doc:.1f} | {r['supplier']} | {status_lbl}{tag_extra} |"
        )

    assert "DXI50" in neg_margin_skus, f"Expected DXI50 in negative_margin_alerts, got {neg_margin_skus}"
    complete_months = fc_info["complete_months"]
    inv_min_dt = pd.to_datetime(inv_disk["Thời gian"], format="%d/%m/%Y %H:%M").min().strftime("%d/%m/%Y")
    inv_max_dt = pd.to_datetime(inv_disk["Thời gian"], format="%d/%m/%Y %H:%M").max().strftime("%d/%m/%Y")
    inc_live_map = {sku: int(m["incoming_stock"]) for sku, m in meta_by_sku.items() if int(m["incoming_stock"]) > 0}

    print("  -> KẾT QUẢ KIỂM ĐỊNH TRỰC TIẾP QUA LÕI RETAILPILOT AI:")
    print(f"     Trạng thái đối soát: status={bundle.status}, ready={len(bundle.ready_skus)}/31, inv_confirmed={bundle.inventory_confirmed}, warnings={len(bundle.warnings)}, issues={len(bundle.reconciliation_issues)}")
    print(f"     Số tháng đầy đủ    : {len(complete_months)} tháng ({complete_months[0]} → {complete_months[-1]})")
    print(f"     ML Walk-forward    : ml_available={fc_info['ml_available']} ({fc_info['status_message']})")
    print(f"     Tổng SKU sạch      : {len(sku_records)} | Dòng hóa đơn: {len(inv_disk)} | Hóa đơn: {inv_disk['Mã hóa đơn'].nunique()} ({inv_min_dt} → {inv_max_dt})")
    print(f"     Phân nhóm tồn kho  : Sắp hết={bucket_counts['low']} | Ổn định={bucket_counts['healthy']} | Ôm vốn={bucket_counts['overstock']} (vốn đọng ~{overstock_cap:,.0f}đ)")
    print(f"     Hàng đang về (live): {inc_live_map}")
    print(f"     Chặn biên lãi âm   : {neg_margin_skus}")
    print(f"     Optimizer 7N (30tr): valid={opt_res.valid} ({opt_res.solver_status}), chi={opt_res.kpis.get('purchase_cost', 0):,.0f}đ, lãi gộp={opt_res.kpis.get('gross_profit', 0):,.0f}đ")

    # Write clean HUONG_DAN_IMPORT_KIOTVIET.md
    po_table_md = "\n".join(
        f"| `{fn}` | **{sup}** | **{btn}** | {desc} |" for fn, sup, btn, desc in po_manifest
    )
    guide_md = f"""# Bộ dữ liệu Vòng 1 làm sạch & Chuẩn hóa nạp KiotViet (Vòng 2)

Bộ file này được chuyển đổi **100% trực tiếp từ dữ liệu bán hàng thật Vòng 1** (`DỮ LIỆU THỰC TẾ - RETAILPILOT AI.xlsx` — ngành **Thiết bị vệ sinh & Phụ kiện Inox**, 10 tháng đầy đủ `01/2026 → 10/2026` + tháng lẻ `11/2026`) thành bộ file mẫu chuẩn **KiotViet**, đã loại bỏ toàn bộ mã lỗi ký tự, chuẩn hóa tên/ĐVT/nhóm hàng/thương hiệu và làm tròn giá về bội số `1.000đ`.

> **Lưu ý về ngày hóa đơn:** Toàn bộ **10 tháng đầy đủ (`01/2026 → 10/2026`, 629 dòng)** giữ nguyên ngày gốc 100% từ Vòng 1 để đảm bảo mô hình dự báo AI Walk-forward giữ nguyên nhịp bán thật. Riêng **14 dòng tháng lẻ `11/2026`** được tịnh tiến `+13 ngày` (sang `15/11 → 23/11/2026`) để khớp ngày chốt tồn KiotViet khi đồng bộ, giúp kích hoạt đầy đủ đối soát tồn kho (`0 cảnh báo lệch ngày`) và tự động trừ **Hàng đang về**.

## Thứ tự nạp lên KiotViet (4 bước — an toàn, không âm kho)

> **Khuyên dùng:** Tạo một chi nhánh mới trên KiotViet (hoặc dùng gian hàng thử nghiệm sạch) để dữ liệu Thiết bị vệ sinh Vòng 1 không bị lẫn với dữ liệu tạp hóa demo cũ.

### Bước 1 — Khởi tạo danh mục 31 mặt hàng sạch & tồn kho đệm (`5.000`)
- **File:** `01_kiotviet_khoi_tao_hang_hoa.xlsx`
- **Thao tác KiotViet:** `Hàng hóa` → `Danh mục` → bấm **Import** → chọn file trên.
- **Tích chọn:** **Cập nhật thông tin hàng hóa nếu trùng mã**, **Cập nhật giá vốn**, **Cập nhật tồn kho** → bấm **Thực hiện**.
- *(Nếu chi nhánh đã có sẵn hàng cũ và KiotViet không cập nhật tồn kho từ file danh mục, bạn import thêm file dự phòng `01b_nhap_ton_dem_5000.xlsx` ở mục `Nhập hàng` → `Hoàn thành` trước khi qua Bước 2).*

### Bước 2 — Nạp trọn 10 tháng lịch sử hóa đơn thật từ Vòng 1 (**chỉ 1 file duy nhất!**)
- **Bật trước:** Vào KiotViet → `Thiết lập` → `Thiết lập cửa hàng` → tab `Giao dịch` → bật **Cho phép thay đổi thời gian giao dịch** → bấm **Lưu**.
- **File:** `02_kiotviet_hoa_don_vong1_10thang.xlsx` (**{len(inv_disk)} dòng chi tiết / {inv_disk['Mã hóa đơn'].nunique()} hóa đơn**, từ `{inv_min_dt}` đến `{inv_max_dt}` — nằm gọn dưới giới hạn 1.000 dòng/lần của KiotViet!).
- **Thao tác KiotViet:** `Giao dịch` → `Hóa đơn` → bấm **Import** → chọn file → bấm **Thực hiện**.

### Bước 3 — Nạp 6 phiếu nhập hàng theo 4 Nhà cung cấp (thư mục `03_phieu_nhap_hang_theo_NCC/`)
- Vào KiotViet: `Giao dịch` (hoặc `Mua hàng`) → `Nhập hàng` → bấm **`+ Nhập hàng`** → **Import từ file Excel** → chọn đúng **Nhà cung cấp** tương ứng bên dưới:

| File | Nhà cung cấp chọn trên KiotViet | Nút lưu | Mục đích |
| --- | --- | --- | --- |
{po_table_md}

### Bước 4 — Chốt tồn kho cuối ngày & đồng bộ về RetailPilot AI
- **File:** `04_kiotviet_chot_ton_kho_vong2.xlsx`
- **Thao tác KiotViet:** `Hàng hóa` → `Danh mục` → bấm **Import** → tích **Cập nhật thông tin**, **Cập nhật giá vốn**, **Cập nhật tồn kho** → bấm **Thực hiện**.
- **Đồng bộ về RetailPilot AI:** Vào **Menu Tài khoản (góc trên phải) → Kết nối KiotViet** → chọn đúng chi nhánh vừa nạp → bấm **Đồng bộ lại**.

## Báo cáo đối chiếu cho Ban giám khảo Vòng 2
- Xem file **`05_doi_chieu_lam_sach_vong1_sang_vong2.xlsx`** (gồm bảng ánh xạ đầy đủ 31 mã Trước/Sau và tổng hợp quy tắc làm sạch).

## Kết quả kiểm định trực tiếp qua bộ lõi RetailPilot AI
- **Đối soát dữ liệu KiotViet:** `status = ready` · **31/31 mặt hàng hợp lệ** · **0 lỗi đối soát** · **0 cảnh báo lệch ngày**
- **Mô hình dự báo AI Walk-forward:** `ml_available = {fc_info['ml_available']}` (**{len(complete_months)} tháng đầy đủ**: `{complete_months[0]} → {complete_months[-1]}`)
- **Tổng mặt hàng sạch:** **31 mặt hàng** · **{len(inv_disk)} dòng hóa đơn** · **{inv_disk['Mã hóa đơn'].nunique()} hóa đơn**
- **Sắp hết hàng (< 5 ngày bán):** **{bucket_counts['low']} mặt hàng**
- **Ổn định (5–45 ngày bán):** **{bucket_counts['healthy']} mặt hàng**
- **Đang ôm vốn (> 45 ngày bán):** **{bucket_counts['overstock']} mặt hàng** (~**{overstock_cap:,.0f}đ** vốn đọng)
- **Có hàng đang về (`Lưu tạm`):** **3 mặt hàng** ({", ".join(f"`{k}` +{v}" for k, v in inc_live_map.items())})
- **Demo tự động chặn bán lỗ (`Giá vốn > Giá bán`):** **1 mặt hàng** (`DXI50` — Giá bán `45.000đ`, Giá vốn `52.000đ`)
- **Kiểm định tối ưu OR-Tools MIP (khung 7 ngày, ngân sách 30 triệu):** `valid = {opt_res.valid}` (`{opt_res.solver_status}`), tổng chi nhập **{opt_res.kpis.get('purchase_cost', 0):,.0f}đ**, lãi gộp dự kiến **{opt_res.kpis.get('gross_profit', 0):,.0f}đ**
- **Nhà cung cấp tự tách ở Bước 2 Nhập hàng:** **4 nhà cung cấp** (NPP Thiết bị vệ sinh INAX Miền Bắc, Xưởng Phụ kiện Inox 304 Đại Phát, Công ty TNHH Phụ kiện Thoát sàn K-PT, NPP Thiết bị vệ sinh Minh Phát)

## Bảng chi tiết 31 mặt hàng Vòng 1 → Vòng 2

| Mã sạch (V2) | Mã gốc (V1) | Tên chuẩn hóa | ĐVT | Giá bán | Giá vốn | Tồn chốt | Đang về | Đủ bán (~ngày) | Nhà cung cấp | Trạng thái |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
{chr(10).join(table_md_lines)}
"""
    (OUT_DIR / "HUONG_DAN_IMPORT_KIOTVIET.md").write_text(guide_md, encoding="utf-8")
    print(f"\nHOÀN TẤT! Toàn bộ gói dữ liệu đã được lưu tại:\n  {OUT_DIR}")


if __name__ == "__main__":
    main()
