"""
CLI script: Run the official RetailPilot AI cleaning pipeline on the 10 raw invoice files
inside `DỮ LIỆU CHƯA LÀM SẠCH.zip` to generate:
  1. `data/processed/retailpilot_clean.xlsx`   (locked canonical cleaned workbook)
  2. `data/customer_sales_input_demo.xlsx`     (1-file customer upload demo)
  3. `data/customer_inventory_sample.xlsx`     (optional 31-SKU inventory template)
And automatically verify 100% reconciliation against the Round 1 Excel workbook.
"""
from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.stdout.reconfigure(encoding="utf-8")

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
import pandas as pd

from src.analytics import (
    build_monthly_summary,
    build_overview_stats,
    build_sku_summary,
    detect_anomalies,
    format_monthly_for_export,
    format_sku_for_export,
)
from src.cleaner import (
    export_clean_workbook,
    export_inventory_template_bytes,
    ingest_files,
)
from src.config import (
    CUSTOMER_INPUT_COLUMNS,
    DEFAULT_CLEAN_XLSX,
    DEFAULT_CUSTOMER_INPUT_XLSX,
    DEFAULT_INVENTORY_SAMPLE_XLSX,
    PROCESSED_DIR,
    find_raw_zip,
    find_v1_reference_xlsx,
    to_long_path,
)


def main() -> None:
    raw_zip = find_raw_zip()
    if raw_zip is None:
        raise FileNotFoundError("Không tìm thấy file 'DỮ LIỆU CHƯA LÀM SẠCH.zip' trong workspace.")

    print(f"[1/4] Đang đọc & làm sạch 10 file hóa đơn gốc từ: {raw_zip.name}")
    ds = ingest_files(raw_zip)
    monthly_df = build_monthly_summary(ds)
    sku_df = build_sku_summary(ds)
    anomalies = detect_anomalies(ds)
    stats, overview_df = build_overview_stats(ds, monthly_df, sku_df, anomalies)

    print(f"[2/4] Xuất file dữ liệu chuẩn chính thức: {DEFAULT_CLEAN_XLSX}")
    export_clean_workbook(
        dataset=ds,
        overview_df=overview_df,
        monthly_df=format_monthly_for_export(monthly_df),
        sku_df=format_sku_for_export(sku_df),
        out_path=DEFAULT_CLEAN_XLSX,
    )

    # Remove old throwaway preview file if present
    preview = PROCESSED_DIR / "retailpilot_clean_preview.xlsx"
    if preview.exists():
        preview.unlink()

    print(f"[3/4] Cập nhật file mẫu tồn kho 31 mã Nhóm A: {DEFAULT_INVENTORY_SAMPLE_XLSX}")
    tier_a = sku_df[sku_df["tier_code"] == "A"][["sku", "product_name"]]
    DEFAULT_INVENTORY_SAMPLE_XLSX.parent.mkdir(parents=True, exist_ok=True)
    DEFAULT_INVENTORY_SAMPLE_XLSX.write_bytes(export_inventory_template_bytes(tier_a))

    print("[4/4] Đối chiếu tự động với file Vòng 1 & file khách hàng 1-sheet...")
    v1_ref = find_v1_reference_xlsx()
    if v1_ref is not None:
        ref_clean = pd.read_excel(to_long_path(v1_ref), sheet_name="01_GIAO_DICH_HOP_LE", header=3).dropna(subset=["Ngày YYYY-MM-DD"])
        ref_exc = pd.read_excel(to_long_path(v1_ref), sheet_name="02_CAN_XAC_MINH", header=3).dropna(subset=["File"])
        v1_rev = float(ref_clean["Thành tiền (VND)"].sum())
        v1_gp = float(ref_clean.loc[ref_clean["Dùng lãi gộp?"] == "CÓ", "Lãi gộp tính lại (VND)"].sum())
        assert stats["valid_rows"] == len(ref_clean), f"Row mismatch: {stats['valid_rows']} vs {len(ref_clean)}"
        assert abs(stats["total_revenue"] - v1_rev) < 0.01, f"Rev mismatch: {stats['total_revenue']} vs {v1_rev}"
        assert abs(stats["total_gross_profit"] - v1_gp) < 0.01, f"GP mismatch: {stats['total_gross_profit']} vs {v1_gp}"
        assert stats["exceptions_total"] == len(ref_exc), f"Exc mismatch: {stats['exceptions_total']} vs {len(ref_exc)}"
        print("  -> KHỚP 100% VỚI BẢNG TÍNH VÒNG 1:")
        print(f"     Dòng hợp lệ : {stats['valid_rows']:,} | Ngoại lệ: {stats['exceptions_total']:,}")
        print(f"     Giá trị bán : {stats['total_revenue']:,.2f} VND")
        print(f"     Lãi gộp     : {stats['total_gross_profit']:,.2f} VND ({stats['profit_rows']:,} dòng)")

    if DEFAULT_CUSTOMER_INPUT_XLSX.exists():
        ds_cust = ingest_files(DEFAULT_CUSTOMER_INPUT_XLSX)
        assert len(ds_cust.clean_df) == stats["valid_rows"]
        assert abs(float(ds_cust.clean_df["revenue"].sum()) - stats["total_revenue"]) < 0.01
        assert len(ds_cust.exceptions_df) == stats["exceptions_total"]
        print(f"  -> KHỚP 100% KHI NẠP LẠI FILE KHÁCH HÀNG: {DEFAULT_CUSTOMER_INPUT_XLSX.name}")


if __name__ == "__main__":
    main()
