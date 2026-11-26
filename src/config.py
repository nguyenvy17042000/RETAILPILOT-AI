"""Central configuration, constants, demo presets, and path utilities for RetailPilot AI."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WORKSPACE_ROOT = PROJECT_ROOT.parent
DATA_DIR = PROJECT_ROOT / "data"
PROCESSED_DIR = DATA_DIR / "processed"
AUDIT_DIR = PROJECT_ROOT / "audit_logs"

DEFAULT_CLEAN_XLSX = PROCESSED_DIR / "retailpilot_clean.xlsx"
DEFAULT_CUSTOMER_INPUT_XLSX = DATA_DIR / "customer_sales_input_demo.xlsx"
DEFAULT_INVENTORY_SAMPLE_XLSX = DATA_DIR / "customer_inventory_sample.xlsx"

# Deterministic ML seed & methodology thresholds
RANDOM_STATE = 42
HIGH_MARGIN_THRESHOLD = 0.75          # Isolates extreme outliers like DXI60 (92.1%)
TIER_A_MIN_MONTHS = 6                 # Regular SKUs eligible for AI forecasting & Tab 3-4 planning
TIER_B_MIN_MONTHS = 2                 # Sparse SKUs (2-5 months) -> baseline lookup in Tab 2
GLOBAL_PANEL_MIN_MONTHS = 3           # Minimum historical active months (< t) to enter ML training panel
MIN_COMPLETE_MONTHS_FOR_ML = 6        # Graceful degradation threshold for custom uploads

# Data validation tolerances (matching Round 1 Sheet 08)
MULTIPLICATION_ABS_TOL = 1.0
MULTIPLICATION_REL_TOL = 0.00001      # 0.001%
ERROR_TOKENS = {"#N/A", "#DIV/0!", "#VALUE!", "#REF!", "#NAME?", "#NUM!", "#NULL!"}
EXCLUDED_NAME_PATTERNS = ("tổng cộng", "dòng kiểm tra")

# Column alias mapping (strict whitelist: any unrecognized / PII column is dropped)
CANONICAL_COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "date": ("ngày giao dịch", "ngày yyyy-mm-dd", "ngày (yyyy-mm-dd)", "ngày", "date", "ngay", "thời gian", "thời gian bán"),
    "invoice_id": ("số hóa đơn", "hóa đơn (trong file)", "hóa đơn", "invoice_id", "invoice", "so hoa don", "mã hóa đơn"),
    "sku": ("mã sản phẩm (sku)", "mã sản phẩm", "mã hàng", "mã sku", "sku", "ma hang", "ma san pham"),
    "product_name": ("tên sản phẩm", "mặt hàng", "tên hàng", "product_name", "ten san pham"),
    "unit": ("đvt", "đơn vị tính", "unit", "dvt"),
    "quantity": ("số lượng", "sl", "quantity", "qty", "so luong"),
    "unit_price": (
        "đơn giá bán (vnd)", "giá bán /đv (vnd)", "giá bán/đv (vnd)",
        "đơn giá (vnd)", "đơn giá", "giá bán", "unit_price", "price", "don gia",
    ),
    "revenue": ("thành tiền (vnd)", "thành tiền", "doanh thu", "revenue", "thanh tien", "thành tiền hàng"),
    "unit_cost": (
        "giá vốn (vnd)", "giá vốn/đv (vnd)", "giá vốn", "giá nhập",
        "unit_cost", "cost", "cogs", "gia von",
    ),
    "source_profit": ("lãi/lỗ trong nguồn (vnd)", "lãi lỗ", "source_profit"),
    "transaction_id": ("mã giao dịch", "ma giao dich", "id giao dịch", "transaction_id", "tx_id", "line_id"),
    "discount": ("chiết khấu", "chiet khau", "tiền chiết khấu", "tien chiet khau", "giảm giá", "giam gia", "discount"),
    "discount_pct": ("chiết khấu (%)", "chiet khau (%)", "% chiết khấu", "tỷ lệ chiết khấu", "discount_pct", "discount_rate"),
    "tax": ("thuế vat", "thue vat", "tiền thuế", "tien thue", "thuế", "thue", "vat", "tax"),
    "source_file": ("file nguồn", "source_file"),
    "source_row": ("dòng nguồn", "source_row"),
    "branch": ("chi nhánh",),
    "status": (
        "trạng thái",
        "trạng thái hóa đơn",
        "trạng thái đơn hàng",
        "tình trạng",
        "tình trạng đơn",
        "trạng thái chứng từ",
        "status",
        "order status",
        "invoice status",
        "trang thai",
    ),
    "tx_type": (
        "loại giao dịch",
        "loại chứng từ",
        "loại hóa đơn",
        "loại phiếu",
        "transaction type",
        "document type",
        "voucher type",
    ),
}

# Customer-facing standard 9-column schema (zero system-calculated columns, zero PII)
CUSTOMER_INPUT_COLUMNS = [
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

# Tab 4 quick demo presets (locked in Design Doc Section 6.4)
DEMO_PRESETS: dict[str, dict] = {
    "v1_baseline_vs_shock": {
        "label": "Mẫu V1: 90tr vs 45tr sốc giá",
        "description": "Tái tạo chính xác Bảng 4 / Sheet 06 Vòng 1 trên Top 8 mã tiêu biểu.",
        "scope": "top8",
        "demand_source": "baseline_v1",
        "solver": "mip",
        "scenario_a": {
            "name": "Kế hoạch cơ sở (V1)",
            "budget": 90_000_000,
            "cost_delta": 0.0,
            "price_delta": 0.0,
            "demand_delta": 0.0,
            "risk_level": "expected",
        },
        "scenario_b": {
            "name": "Kịch bản sốc giá & giảm vốn",
            "budget": 45_000_000,
            "cost_delta": 0.05,
            "price_delta": -0.05,
            "demand_delta": 0.20,
            "risk_level": "expected",
        },
    },
    "idle_cash_75m": {
        "label": "Bẫy tiền lẻ: 75tr (MIP vs Greedy)",
        "description": "Cùng vốn 75 triệu: OR-Tools MIP tự giảm 3 vòi xịt để mua thêm 1 bồn cầu, giảm tiền dư từ 3,52tr xuống 40k và tăng lãi +129.521đ.",
        "scope": "top8",
        "demand_source": "baseline_v1",
        "solver": "mip",
        "scenario_a": {
            "name": "Ngân sách 75tr (Cơ sở)",
            "budget": 75_000_000,
            "cost_delta": 0.0,
            "price_delta": 0.0,
            "demand_delta": 0.0,
            "risk_level": "expected",
        },
        "scenario_b": {
            "name": "Ngân sách 50tr (Thắt chặt)",
            "budget": 50_000_000,
            "cost_delta": 0.0,
            "price_delta": 0.0,
            "demand_delta": 0.0,
            "risk_level": "expected",
        },
    },
    "price_shock_90m": {
        "label": "Sốc giá cứu lỗ: 90tr",
        "description": "Giá vốn +5% & giá bán -5% làm bồn cầu AC989VNBW1 bị lỗ -127.678đ/bộ; OR-Tools MIP tự chặn không nhập, tránh lỗ >1 triệu so với Greedy V1.",
        "scope": "top8",
        "demand_source": "baseline_v1",
        "solver": "mip",
        "scenario_a": {
            "name": "Giá bình thường (90tr)",
            "budget": 90_000_000,
            "cost_delta": 0.0,
            "price_delta": 0.0,
            "demand_delta": 0.0,
            "risk_level": "expected",
        },
        "scenario_b": {
            "name": "Sốc giá +5% vốn / -5% bán (90tr)",
            "budget": 90_000_000,
            "cost_delta": 0.05,
            "price_delta": -0.05,
            "demand_delta": 0.20,
            "risk_level": "expected",
        },
    },
}


def to_long_path(path: str | Path) -> str:
    """Return a Windows extended-length path when needed (safe when LongPathsEnabled=0)."""
    abs_p = os.path.abspath(str(path))
    if os.name == "nt" and not abs_p.startswith("\\\\?\\") and len(abs_p) >= 240:
        return "\\\\?\\" + abs_p
    return abs_p


def find_raw_zip(search_root: Path = WORKSPACE_ROOT) -> Optional[Path]:
    """Locate DỮ LIỆU CHƯA LÀM SẠCH.zip in the workspace."""
    for root, _, files in os.walk(str(search_root)):
        for f in files:
            if f.lower().endswith(".zip") and "CHƯA LÀM SẠCH" in f.upper():
                return Path(root) / f
    return None


def find_v1_reference_xlsx(search_root: Path = WORKSPACE_ROOT) -> Optional[Path]:
    """Locate the Round 1 reference Excel workbook for automated reconciliation tests."""
    for root, _, files in os.walk(str(search_root)):
        for f in files:
            if f.lower().endswith(".xlsx") and "DỮ LIỆU THỰC TẾ" in f.upper():
                return Path(root) / f
    return None
