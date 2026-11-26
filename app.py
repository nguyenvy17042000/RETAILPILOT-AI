"""
RETAILPILOT AI — Trợ lý lập kế hoạch nhập hàng và mô phỏng kinh doanh (Vòng 2 MVP)
Chạy cục bộ bằng lệnh: streamlit run app.py
"""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from hashlib import sha256
import html
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.analytics import (
    build_monthly_summary,
    build_overview_stats,
    build_sku_summary,
    detect_anomalies,
    get_scope_skus,
)
from src.cleaner import (
    CleanDataset,
    export_customer_template_bytes,
    export_inventory_template_bytes,
    ingest_files,
    parse_inventory_upload,
)
from src.config import (
    DEMO_PRESETS,
)
from src.copilot import (
    LLMConfig,
    answer_copilot_question,
    build_executive_brief,
    copilot_llm_prompts,
    narrate_copilot_turn,
    test_llm_connection,
)
from src.forecasting import ForecastResult, get_demand_map, remaining_demand, run_forecasting_pipeline
from src.optimizer import (
    ScenarioParams,
    evaluate_manual_plan,
    solve_greedy_safe,
    solve_greedy_v1,
    solve_ortools_mip,
)
from src.planning_inputs import read_planning_file, reconcile_planning_inputs
from src.simulator import (
    build_audit_payload,
    build_sku_items,
    compare_scenarios,
    compute_approval_stamp,
    export_order_csv_bytes,
    export_order_excel_bytes,
    resolve_purchase_context,
    save_audit_snapshot,
)

# ---------------------------------------------------------------------------
# Page Config & Fresh Emerald Mint SaaS Design System (ui-ux-pro-max)
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="RetailPilot AI — Lập kế hoạch nhập hàng",
    page_icon=None,
    layout="wide",
    initial_sidebar_state="auto",
)

# Design Palette — Fresh Emerald & Mint SaaS Light
INK = "#0F172A"
INK_2 = "#475569"
INK_MUTED = "#64748B"
CANVAS = "#F4F8F6"
SIDEBAR_BG = "#FFFFFF"
SURFACE = "#FFFFFF"
ACCENT = "#059669"
ACCENT_DARK = "#06684D"
MINT_SOFT = "#E8F7F0"
STONE = "#CBD5E1"
STONE_ALT = "#94A3B8"
GRID_COLOR = "#E8F1EC"
OCHRE = "#D97706"
OCHRE_TEXT = "#B45309"
CRIMSON = "#DC2626"

FONT_SANS = "Plus Jakarta Sans, -apple-system, BlinkMacSystemFont, sans-serif"
FONT_MONO = "JetBrains Mono, ui-monospace, SFMono-Regular, monospace"

# Consistent Lucide-style inline SVG outline icons (1.75px stroke, aria-hidden)
_SVG_PATHS: dict[str, str] = {
    "cloud-upload": '<path d="M4 14.9A7 7 0 1 1 15.71 8h1.79a4.5 4.5 0 0 1 2.5 8.24"/><path d="M12 12v9"/><path d="m16 16-4-4-4 4"/>',
    "bar-chart": '<path d="M12 20V10"/><path d="M18 20V4"/><path d="M6 20v-4"/>',
    "history": '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l4 2"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
    "database": '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14a9 3 0 0 0 18 0V5"/><path d="M3 12a9 3 0 0 0 18 0"/>',
    "bolt": '<path d="M13 2 3 14h9l-1 8 10-12h-9l1-8z"/>',
    "lock": '<rect width="18" height="11" x="3" y="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
    "shield-check": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/>',
    "search": '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
    "box": '<path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/><path d="m3.3 7 8.7 5 8.7-5"/><path d="M12 22V12"/>',
    "sparkles": '<path d="m12 3-1.9 5.8a2 2 0 0 1-1.3 1.3L3 12l5.8 1.9a2 2 0 0 1 1.3 1.3L12 21l1.9-5.8a2 2 0 0 1 1.3-1.3L21 12l-5.8-1.9a2 2 0 0 1-1.3-1.3Z"/><path d="M5 3v4"/><path d="M3 5h4"/>',
    "layers": '<polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/>',
    "table": '<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M3 9h18"/><path d="M3 15h18"/><path d="M9 3v18"/>',
    "calendar": '<rect width="18" height="18" x="3" y="4" rx="2"/><path d="M16 2v4"/><path d="M8 2v4"/><path d="M3 10h18"/>',
    "receipt": '<path d="M4 2v20l2-1 2 1 2-1 2 1 2-1 2 1 2-1 2 1V2l-2 1-2-1-2 1-2-1-2 1-2-1-2 1Z"/><path d="M8 7h8"/><path d="M8 11h8"/><path d="M8 15h5"/>',
    "barcode": '<path d="M3 5v14"/><path d="M8 5v14"/><path d="M12 5v14"/><path d="M17 5v14"/><path d="M21 5v14"/>',
    "tag": '<path d="M12 2H2v10l9.29 9.29c.94.94 2.48.94 3.42 0l6.58-6.58c.94-.94.94-2.48 0-3.42L12 2Z"/><path d="M7 7h.01"/>',
    "coins": '<circle cx="8" cy="8" r="6"/><path d="M18.09 10.37A6 6 0 1 1 10.34 18"/><path d="M7 6h1v4"/><path d="m16.71 13.88.7.71-2.82 2.82"/>',
    "wallet": '<path d="M19 7V4a1 1 0 0 0-1-1H5a2 2 0 0 0 0 4h15a1 1 0 0 1 1 1v4h-3a2 2 0 0 0 0 4h3a1 1 0 0 0 1-1v-2a1 1 0 0 0-1-1"/><path d="M3 5v14a2 2 0 0 0 2 2h15a1 1 0 0 0 1-1v-4"/>',
    "laptop": '<rect width="18" height="12" x="3" y="4" rx="2"/><path d="M2 20h20"/>',
    "user-x": '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><line x1="17" x2="22" y1="8" y2="13"/><line x1="22" x2="17" y1="8" y2="13"/>',
    "check-circle": '<circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/>',
    "chevron-right": '<path d="m9 18 6-6-6-6"/>',
    "trending-up": '<polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/>',
}


def _svg_icon(name: str, size: int = 18, color: str = "currentColor", filled_check: bool = False) -> str:
    if filled_check:
        return (
            f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
            f'aria-hidden="true" style="flex-shrink:0;display:inline-block;vertical-align:middle;">'
            f'<circle cx="12" cy="12" r="10" fill="{color}"/>'
            f'<path d="m8.5 12.2 2.3 2.3 4.8-4.8" stroke="#FFFFFF" stroke-width="2.1" '
            f'stroke-linecap="round" stroke-linejoin="round"/></svg>'
        )
    inner = _SVG_PATHS.get(name, _SVG_PATHS["database"])
    return (
        f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" '
        f'aria-hidden="true" style="flex-shrink:0;display:inline-block;vertical-align:middle;">'
        f'{inner}</svg>'
    )


_BRAND_TILE_SVG = (
    '<svg width="38" height="38" viewBox="0 0 38 38" fill="none" aria-hidden="true" '
    'style="flex-shrink:0;filter:drop-shadow(0 4px 10px rgba(5,150,105,0.24));">'
    '<defs><linearGradient id="rpBrandGrad" x1="0" y1="0" x2="38" y2="38" gradientUnits="userSpaceOnUse">'
    '<stop offset="0%" stop-color="#10B981"/><stop offset="100%" stop-color="#047857"/>'
    '</linearGradient></defs>'
    '<rect width="38" height="38" rx="10" fill="url(#rpBrandGrad)"/>'
    '<rect x="9.5" y="19.5" width="4.4" height="9.5" rx="1.6" fill="#FFFFFF" opacity="0.92"/>'
    '<rect x="16.8" y="14" width="4.4" height="15" rx="1.6" fill="#FFFFFF"/>'
    '<rect x="24.1" y="9.5" width="4.4" height="19.5" rx="1.6" fill="#FFFFFF"/>'
    '</svg>'
)

CUSTOM_CSS = """
<style>
    @import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;600&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap');

    :root {
        --rp-canvas: #F4F8F6;
        --rp-sidebar: #FFFFFF;
        --rp-surface: #FFFFFF;
        --rp-ink: #0F172A;
        --rp-ink-2: #475569;
        --rp-ink-muted: #64748B;
        --rp-accent: #059669;
        --rp-accent-dark: #06684D;
        --rp-accent-hover: #04523D;
        --rp-mint-soft: #E8F7F0;
        --rp-mint-bg: #F2FAF6;
        --rp-mint-border: #BCE8D5;
        --rp-border: #E2ECE7;
        --rp-border-strong: #CBDCD4;
        --rp-shadow-card: 0 4px 18px rgba(6, 78, 59, 0.045), 0 1px 2px rgba(15, 23, 42, 0.03);
        --rp-shadow-hover: 0 8px 24px rgba(6, 78, 59, 0.08), 0 2px 4px rgba(15, 23, 42, 0.04);
        --rp-ochre: #B45309;
        --rp-crimson: #DC2626;
    }

    /* Hide noisy Streamlit chrome while preserving sidebar toggle */
    [data-testid="stAppDeployButton"],
    [data-testid="stDeployButton"],
    [data-testid="stMainMenu"],
    #MainMenu,
    footer {
        display: none !important;
        visibility: hidden !important;
    }
    [data-testid="stHeader"] {
        background: transparent !important;
        pointer-events: none;
    }
    [data-testid="stHeader"] button {
        pointer-events: auto;
        cursor: pointer;
    }

    /* Ambient Fresh Mint Canvas & Crisp Sans Typography */
    .stApp {
        background-color: var(--rp-canvas);
        background-image:
            radial-gradient(circle at 92% 4%, rgba(16, 185, 129, 0.11) 0%, rgba(16, 185, 129, 0.03) 26%, transparent 48%),
            radial-gradient(circle at 4% 96%, rgba(5, 150, 105, 0.08) 0%, transparent 40%);
        background-attachment: fixed;
        color: var(--rp-ink);
        font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
    }
    .stApp .stMarkdown,
    .stApp p,
    .stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp h5,
    .stApp label,
    .stApp input,
    .stApp button,
    .stApp select,
    .stApp textarea {
        font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
    }
    .stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp h5 {
        color: var(--rp-ink);
        font-weight: 700;
        letter-spacing: -0.02em;
    }
    .stApp h4 {
        font-size: 16px;
        margin-top: 8px;
        margin-bottom: 12px;
    }
    .stApp h5 {
        font-size: 15px;
        font-weight: 600;
        margin-top: 0;
        margin-bottom: 12px;
    }
    .block-container {
        padding-top: 40px;
        padding-bottom: 48px;
        max-width: 1440px;
    }

    /* Elevated Crisp White Sidebar */
    section[data-testid="stSidebar"] {
        background: linear-gradient(180deg, #FFFFFF 0%, #FFFFFF 78%, #F1FBF6 100%);
        border-right: 1px solid var(--rp-border);
    }
    section[data-testid="stSidebar"] .block-container {
        padding-top: 22px;
        padding-bottom: 24px;
        padding-left: 18px;
        padding-right: 18px;
    }
    .rp-brand-row {
        display: flex;
        align-items: center;
        gap: 11px;
        margin-bottom: 16px;
    }
    .rp-brand-name {
        font-size: 17px;
        font-weight: 700;
        color: var(--rp-ink);
        line-height: 1.2;
        letter-spacing: -0.02em;
    }
    .rp-brand-sub {
        font-size: 11.5px;
        font-weight: 500;
        color: var(--rp-ink-muted);
        line-height: 1.35;
        margin-top: 2px;
    }
    .rp-side-hr {
        border: 0;
        border-top: 1px solid var(--rp-border);
        margin: 14px 0;
    }
    .rp-side-card {
        background: #F9FCFB;
        border: 1px solid var(--rp-border);
        border-radius: 12px;
        padding: 13px 14px;
        margin-bottom: 14px;
    }
    .rp-side-card-head {
        display: flex;
        align-items: center;
        gap: 8px;
        font-size: 13px;
        font-weight: 600;
        color: var(--rp-ink);
        margin-bottom: 8px;
    }
    .rp-side-card-note {
        font-size: 12px;
        line-height: 1.45;
        color: var(--rp-ink-muted);
        margin-top: 8px;
    }
    .rp-side-label {
        display: flex;
        align-items: center;
        gap: 7px;
        font-size: 12.5px;
        font-weight: 600;
        color: var(--rp-ink);
        margin: 10px 0 8px 0;
        line-height: 16px;
    }
    .rp-side-sec {
        background: linear-gradient(180deg, #F3FBF7 0%, #ECFDF5 100%);
        border: 1px solid var(--rp-mint-border);
        border-radius: 12px;
        padding: 13px 14px;
        margin-top: 10px;
    }
    .rp-side-sec-title {
        display: flex;
        align-items: center;
        gap: 7px;
        font-size: 12.5px;
        font-weight: 700;
        color: #065F46;
        margin-bottom: 6px;
    }
    .rp-side-sec-text {
        font-size: 11.5px;
        line-height: 1.5;
        color: #334155;
    }
    .rp-side-meta {
        font-family: 'JetBrains Mono', monospace;
        font-size: 11px;
        color: var(--rp-ink-muted);
        line-height: 18px;
        margin-top: 6px;
    }

    /* Contextual Page Header */
    .rp-page-hdr {
        display: flex;
        flex-wrap: wrap;
        justify-content: space-between;
        align-items: flex-end;
        gap: 12px;
        margin: 8px 0 18px 0;
        padding-bottom: 14px;
        border-bottom: 1px solid var(--rp-border);
    }
    .rp-page-hdr-left {
        display: flex;
        flex-direction: column;
        gap: 6px;
    }
    .rp-page-title-row {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 12px;
    }
    .rp-page-title {
        font-size: clamp(24px, 2.3vw, 30px);
        font-weight: 700;
        color: var(--rp-ink);
        letter-spacing: -0.025em;
        line-height: 1.15;
    }
    .rp-page-sub {
        font-size: 14px;
        font-weight: 400;
        color: var(--rp-ink-2);
        line-height: 1.45;
    }
    .rp-period-pill {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 4px 11px;
        border-radius: 999px;
        background: var(--rp-mint-soft);
        border: 1px solid var(--rp-mint-border);
        color: #065F46;
        font-size: 12.5px;
        font-weight: 600;
        line-height: 1.2;
    }
    .rp-page-meta {
        font-family: 'JetBrains Mono', monospace;
        font-size: 12px;
        font-weight: 500;
        color: var(--rp-ink-muted);
        background: #FFFFFF;
        border: 1px solid var(--rp-border);
        border-radius: 999px;
        padding: 5px 12px;
        line-height: 16px;
    }

    /* Data intake and reconciliation */
    .st-key-rp-data-intake [data-testid="stForm"] {
        border-color: var(--rp-border);
        border-radius: 16px;
        background: var(--rp-surface);
        padding: 20px;
        box-shadow: var(--rp-shadow-card);
    }
    .st-key-rp-data-sources [data-testid="stVerticalBlockBorderWrapper"] {
        height: 100%;
    }
    .rp-source-heading {
        display: flex;
        align-items: center;
        gap: 10px;
        min-height: 40px;
    }
    .rp-source-heading h3 {
        margin: 0 !important;
        padding: 0 !important;
        font-size: 1rem !important;
        line-height: 1.3 !important;
        font-weight: 700 !important;
    }
    .rp-source-role {
        display: block;
        color: var(--rp-ink-2);
        font-size: 0.75rem;
        margin-top: 2px;
    }
    .rp-source-icon {
        display: grid;
        place-items: center;
        flex: 0 0 40px;
        height: 40px;
        border-radius: 10px;
        background: var(--rp-mint-soft);
        color: var(--rp-accent-dark);
    }
    .rp-source-description {
        margin-top: 4px;
        min-height: 2.75em;
        line-height: 1.45;
        font-size: 0.875rem;
        color: var(--rp-ink-2);
    }
    .st-key-rp-data-sources [data-testid="stFileUploaderDropzone"] {
        display: flex;
        flex-direction: column;
        align-items: flex-start;
        gap: 8px;
        min-height: 104px;
        padding: 12px;
        background: var(--rp-mint-bg);
        border: 1px dashed #629D89;
        border-radius: 10px;
        transition: border-color 180ms ease, background-color 180ms ease;
    }
    .st-key-rp-data-sources [data-testid="stFileUploaderDropzone"]:hover,
    .st-key-rp-data-sources [data-testid="stFileUploaderDropzone"]:focus-within {
        background: var(--rp-mint-soft);
        border-color: var(--rp-accent-dark);
    }
    .st-key-rp-data-intake button:focus-visible,
    .st-key-rp-data-intake summary:focus-visible {
        outline: 2px solid var(--rp-accent-dark) !important;
        outline-offset: 2px;
    }
    .st-key-rp-data-sources [data-testid="stFileUploaderDropzone"] button {
        min-height: 40px;
    }
    .st-key-rp-data-results [data-testid="stMetric"] {
        height: 100%;
        padding: 12px 14px;
        background: var(--rp-mint-bg);
        border: 1px solid var(--rp-border);
        border-radius: 12px;
    }
    .st-key-rp-data-results [data-testid="stMetricValue"] {
        font-size: 1.55rem;
        color: var(--rp-accent-dark);
    }
    .st-key-rp-data-results [data-testid="stMetricLabel"] p {
        white-space: normal;
    }

    /* KPI Stat Cards (Active Screens 1-5) */
    .rp-card {
        background: #FFFFFF;
        border: 1px solid var(--rp-border);
        border-radius: 16px;
        padding: 18px 20px;
        height: 100%;
        box-shadow: var(--rp-shadow-card);
        position: relative;
        overflow: hidden;
        transition: border-color 180ms ease, box-shadow 180ms ease;
    }
    .rp-card:hover {
        border-color: var(--rp-mint-border);
        box-shadow: var(--rp-shadow-hover);
    }
    .rp-card-accent-bar {
        position: absolute;
        top: 0;
        left: 0;
        right: 0;
        height: 3px;
    }
    .rp-card-top {
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 8px;
        margin-bottom: 9px;
    }
    .rp-card-label {
        font-size: 13px;
        font-weight: 500;
        color: var(--rp-ink-2);
        line-height: 18px;
    }
    .rp-card-value {
        font-family: 'JetBrains Mono', monospace;
        font-size: clamp(19px, 1.65vw, 24px);
        font-weight: 600;
        color: var(--rp-ink);
        font-variant-numeric: tabular-nums;
        line-height: 1.18;
        white-space: nowrap;
        margin-bottom: 6px;
    }
    .rp-card-sub {
        font-size: 12px;
        font-weight: 400;
        color: var(--rp-ink-muted);
        line-height: 17px;
    }

    /* Inline Status Pill with Crisp Geometric Dot */
    .rp-pill {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 4px 10px;
        border-radius: 999px;
        font-family: 'JetBrains Mono', monospace;
        font-size: 11.5px;
        font-weight: 600;
        line-height: 15px;
        white-space: nowrap;
    }
    .rp-dot {
        width: 6px;
        height: 6px;
        border-radius: 9999px;
        flex-shrink: 0;
        display: inline-block;
    }
    .rp-dot-lg {
        width: 8px;
        height: 8px;
        border-radius: 9999px;
        flex-shrink: 0;
        display: inline-block;
        margin-top: 6px;
    }

    /* Notice Strips */
    .rp-strip {
        display: flex;
        align-items: flex-start;
        gap: 11px;
        background: #FFFFFF;
        border: 1px solid var(--rp-border);
        border-left: 3.5px solid var(--rp-accent);
        border-radius: 12px;
        padding: 13px 16px;
        color: var(--rp-ink);
        font-size: 13.5px;
        line-height: 1.55;
        margin-bottom: 16px;
        box-shadow: var(--rp-shadow-card);
    }
    .rp-strip-warn {
        display: flex;
        align-items: flex-start;
        gap: 11px;
        background: #FFFDF7;
        border: 1px solid #FDE68A;
        border-left: 3.5px solid #D97706;
        border-radius: 12px;
        padding: 13px 16px;
        color: #78350F;
        font-size: 13.5px;
        line-height: 1.55;
        margin-bottom: 16px;
        box-shadow: var(--rp-shadow-card);
    }
    .rp-strip-danger {
        display: flex;
        align-items: flex-start;
        gap: 11px;
        background: #FEF6F6;
        border: 1px solid #FECACA;
        border-left: 3.5px solid #DC2626;
        border-radius: 12px;
        padding: 13px 16px;
        color: #7F1D1D;
        font-size: 13.5px;
        line-height: 1.55;
        margin-bottom: 16px;
    }

    /* Signature Budget Allocation Meter */
    .rp-meter {
        background: #FFFFFF;
        border: 1px solid var(--rp-border);
        border-radius: 16px;
        padding: 18px 22px;
        margin-bottom: 16px;
        box-shadow: var(--rp-shadow-card);
    }
    .rp-meter-head {
        display: flex;
        justify-content: space-between;
        align-items: flex-start;
        gap: 12px;
        margin-bottom: 12px;
    }
    .rp-meter-title {
        font-size: 14.5px;
        font-weight: 600;
        color: var(--rp-ink);
        line-height: 19px;
    }
    .rp-meter-sub {
        font-family: 'JetBrains Mono', monospace;
        font-size: 11.5px;
        font-variant-numeric: tabular-nums;
        color: var(--rp-ink-muted);
        margin-top: 3px;
    }
    .rp-meter-track {
        width: 100%;
        height: 11px;
        background: #E6F4EE;
        border-radius: 999px;
        overflow: hidden;
        margin-bottom: 12px;
    }
    .rp-meter-fill {
        height: 100%;
        border-radius: 999px;
        transition: width 260ms cubic-bezier(0.22, 1, 0.36, 1);
    }
    .rp-meter-stats {
        display: flex;
        flex-wrap: wrap;
        justify-content: space-between;
        gap: 6px 12px;
        font-family: 'JetBrains Mono', monospace;
        font-size: 11.5px;
        font-variant-numeric: tabular-nums;
        color: var(--rp-ink-2);
    }
    .rp-meter-note {
        margin-top: 12px;
        padding-top: 11px;
        border-top: 1px solid var(--rp-border);
        font-size: 13px;
        line-height: 1.55;
        color: var(--rp-ink-2);
    }

    /* Card Internal Header Row */
    .rp-chart-hdr {
        display: flex;
        flex-wrap: wrap;
        justify-content: space-between;
        align-items: center;
        gap: 10px;
        margin-bottom: 10px;
    }
    .rp-chart-title {
        font-size: 15.5px;
        font-weight: 700;
        color: var(--rp-ink);
        letter-spacing: -0.01em;
    }
    .rp-chart-sub {
        font-size: 12.5px;
        color: var(--rp-ink-muted);
        line-height: 1.45;
        margin-top: 2px;
    }

    /* Scenario Accent Markers */
    .rp-scen-a-bar {
        width: 44px;
        height: 3.5px;
        background: #94A3B8;
        border-radius: 999px;
        margin-bottom: 10px;
    }
    .rp-scen-b-bar {
        width: 44px;
        height: 3.5px;
        background: var(--rp-accent);
        border-radius: 999px;
        margin-bottom: 10px;
    }

    /* Anomaly List inside Screen 1 */
    .rp-anom-list {
        display: flex;
        flex-direction: column;
        gap: 10px;
        margin-bottom: 14px;
    }
    .rp-anom-row {
        display: flex;
        align-items: flex-start;
        gap: 10px;
        font-size: 13px;
        line-height: 1.5;
        color: var(--rp-ink);
    }

    /* Inline Code & SKU Tags */
    code {
        font-family: 'JetBrains Mono', monospace !important;
        font-size: 12px;
        background-color: var(--rp-mint-soft);
        color: #065F46;
        padding: 2px 6px;
        border-radius: 5px;
        border: 1px solid rgba(5, 150, 105, 0.14);
    }

    /* Buttons: Crisp Emerald Primary & Clean Outlined Secondary */
    .stButton > button,
    .stDownloadButton > button {
        border-radius: 10px !important;
        font-weight: 600 !important;
        font-size: 13.5px !important;
        padding: 9px 16px !important;
        cursor: pointer !important;
        transition: background-color 180ms cubic-bezier(0.22, 1, 0.36, 1),
                    border-color 180ms cubic-bezier(0.22, 1, 0.36, 1),
                    color 180ms cubic-bezier(0.22, 1, 0.36, 1),
                    box-shadow 180ms cubic-bezier(0.22, 1, 0.36, 1) !important;
    }
    .stButton > button:not([kind="primary"]):not([data-testid="stBaseButton-primary"]),
    .stDownloadButton > button:not([kind="primary"]):not([data-testid="stBaseButton-primary"]) {
        border: 1px solid var(--rp-border-strong) !important;
        background-color: #FFFFFF !important;
        color: var(--rp-ink) !important;
        box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03) !important;
    }
    .stButton > button:not([kind="primary"]):not([data-testid="stBaseButton-primary"]):hover,
    .stDownloadButton > button:not([kind="primary"]):not([data-testid="stBaseButton-primary"]):hover {
        background-color: var(--rp-mint-bg) !important;
        border-color: var(--rp-accent) !important;
        color: #065F46 !important;
    }
    .stButton > button[kind="primary"],
    .stDownloadButton > button[kind="primary"],
    button[data-testid="stBaseButton-primary"] {
        border: 1px solid var(--rp-accent-dark) !important;
        background-color: var(--rp-accent-dark) !important;
        color: #FFFFFF !important;
        box-shadow: 0 3px 10px rgba(6, 104, 77, 0.22) !important;
    }
    .stButton > button[kind="primary"]:hover,
    .stDownloadButton > button[kind="primary"]:hover,
    button[data-testid="stBaseButton-primary"]:hover {
        background-color: var(--rp-accent-hover) !important;
        border-color: var(--rp-accent-hover) !important;
        color: #FFFFFF !important;
        box-shadow: 0 5px 14px rgba(6, 104, 77, 0.30) !important;
    }
    .stButton > button:focus-visible,
    .stDownloadButton > button:focus-visible,
    [data-testid="stBaseButton-segmented_control"]:focus-visible,
    [data-testid="stBaseButton-segmented_controlActive"]:focus-visible,
    input:focus-visible,
    textarea:focus-visible {
        outline: none !important;
        box-shadow: 0 0 0 3px rgba(5, 150, 105, 0.28) !important;
    }

    /* Active 5-Step Segmented Control Navigation Bar */
    [data-testid="stButtonGroup"] {
        background: #FFFFFF;
        border: 1px solid var(--rp-border);
        border-radius: 14px;
        padding: 5px;
        box-shadow: var(--rp-shadow-card);
        gap: 6px !important;
    }
    [data-testid="stBaseButton-segmented_control"] {
        border-radius: 10px !important;
        border: 1px solid transparent !important;
        background-color: transparent !important;
        color: var(--rp-ink-2) !important;
        font-size: 13px !important;
        font-weight: 500 !important;
        cursor: pointer !important;
        transition: background-color 180ms ease, color 180ms ease, border-color 180ms ease !important;
    }
    [data-testid="stBaseButton-segmented_control"]:hover {
        background-color: var(--rp-mint-bg) !important;
        color: #065F46 !important;
    }
    [data-testid="stBaseButton-segmented_controlActive"] {
        border-radius: 10px !important;
        border: 1px solid var(--rp-mint-border) !important;
        background-color: var(--rp-mint-soft) !important;
        color: #065F46 !important;
        font-size: 13px !important;
        font-weight: 700 !important;
        cursor: pointer !important;
        box-shadow: 0 2px 6px rgba(5, 150, 105, 0.10) !important;
    }

    /* Expanders & DataFrames */
    [data-testid="stExpander"] {
        background: #FFFFFF;
        border: 1px solid var(--rp-border) !important;
        border-radius: 12px !important;
        overflow: hidden;
    }
    [data-testid="stMetricValue"],
    [data-testid="stDataFrame"] {
        font-variant-numeric: tabular-nums;
    }

    @media (max-width: 920px) {
        .st-key-rp-data-sources [data-testid="stHorizontalBlock"] {
            display: grid;
            grid-template-columns: minmax(0, 1fr);
        }
        .st-key-rp-data-sources [data-testid="stColumn"],
        .st-key-rp-data-metrics [data-testid="stColumn"] {
            width: 100% !important;
        }
        .st-key-rp-data-metrics [data-testid="stHorizontalBlock"] {
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
        }
        .rp-source-description {
            min-height: 0;
        }
    }
    @media (prefers-reduced-motion: reduce) {
        *, *::before, *::after {
            transition-duration: 0.01ms !important;
            animation-duration: 0.01ms !important;
        }
    }
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Unified Vietnamese Formatting Helpers
# ---------------------------------------------------------------------------
def fmt_int(val: float | int) -> str:
    if val is None or pd.isna(val):
        return "—"
    return f"{int(round(float(val))):,}".replace(",", ".")


def fmt_num(val: float | int, decimals: int = 1) -> str:
    if val is None or pd.isna(val):
        return "—"
    return f"{float(val):,.{decimals}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def fmt_pct(val: float | int, decimals: int = 1, signed: bool = False) -> str:
    if val is None or pd.isna(val):
        return "—"
    fval = float(val)
    prefix = "+" if (signed and fval > 0) else ""
    return f"{prefix}{fmt_num(fval, decimals)}%"


def fmt_vnd(val: float | int, signed: bool = False) -> str:
    if val is None or pd.isna(val):
        return "—"
    fval = float(val)
    prefix = "+" if (signed and fval > 0) else ""
    return f"{prefix}{fmt_int(fval)} đ"


def fmt_vnd_short(val: float | int) -> str:
    if val is None or pd.isna(val):
        return "—"
    fval = float(val)
    if abs(fval) >= 1e9:
        return f"{fmt_num(fval / 1e9, 2)} tỷ đ"
    if abs(fval) >= 1e6:
        return f"{fmt_num(fval / 1e6, 2)} tr đ"
    return fmt_vnd(fval)


# ---------------------------------------------------------------------------
# UI Components (Emerald Mint Pills, Strips, KPI Cards, Budget Meter)
# ---------------------------------------------------------------------------
_TONE_STYLES = {
    "neutral": ("#EEF3F1", "#475569", "#D7E2DD", "#64748B"),
    "accent": ("#E8F7F0", "#065F46", "#BCE8D5", "#059669"),
    "ok": ("#E8F7F0", "#065F46", "#BCE8D5", "#059669"),
    "warn": ("#FFFBEB", "#92400E", "#FDE68A", "#D97706"),
    "danger": ("#FEF2F2", "#991B1B", "#FECACA", "#DC2626"),
}


def status_badge(label: str, tone: str = "neutral") -> str:
    bg, txt, brd, dot = _TONE_STYLES.get(tone, _TONE_STYLES["neutral"])
    return (
        f'<span class="rp-pill" style="background:{bg}; color:{txt}; border:1px solid {brd};">'
        f'<span class="rp-dot" style="background:{dot};"></span>{label}</span>'
    )


def notice_strip(html_body: str, tone: str = "accent") -> None:
    if tone == "danger":
        st.markdown(
            f'<div class="rp-strip-danger"><span class="rp-dot-lg" style="background:{CRIMSON};"></span><div>{html_body}</div></div>',
            unsafe_allow_html=True,
        )
        return
    if tone == "warn":
        st.markdown(
            f'<div class="rp-strip-warn"><span class="rp-dot-lg" style="background:{OCHRE};"></span><div>{html_body}</div></div>',
            unsafe_allow_html=True,
        )
        return
    st.markdown(
        f'<div class="rp-strip"><span class="rp-dot-lg" style="background:{ACCENT};"></span><div>{html_body}</div></div>',
        unsafe_allow_html=True,
    )


def html_block(markup: str) -> None:
    """Strip leading indentation and empty lines so CommonMark never parses HTML as <pre><code>."""
    cleaned = "\n".join(line.lstrip() for line in markup.splitlines() if line.strip())
    st.markdown(cleaned, unsafe_allow_html=True)


def page_header(title: str, period_tag: str, meta_right: str = "", subtitle: str = "") -> None:
    sub_html = f'<div class="rp-page-sub">{subtitle}</div>' if subtitle else ""
    meta_html = f'<div class="rp-page-meta">{meta_right}</div>' if meta_right else ""
    pill_html = f'<span class="rp-period-pill">{period_tag}</span>' if period_tag else ""
    html_block(
        f"""
        <div class="rp-page-hdr">
            <div class="rp-page-hdr-left">
                <div class="rp-page-title-row">
                    <span class="rp-page-title">{title}</span>
                    {pill_html}
                </div>
                {sub_html}
            </div>
            {meta_html}
        </div>
        """
    )


def kpi_card(label: str, value: str, sub: str = "", tone: str = "default", badge_html: str = "") -> None:
    val_color = {
        "default": INK,
        "accent": ACCENT_DARK,
        "warn": OCHRE_TEXT,
        "danger": CRIMSON,
    }.get(tone, INK)
    bar_color = {
        "accent": ACCENT,
        "warn": OCHRE,
        "danger": CRIMSON,
    }.get(tone)
    top_bar = f'<div class="rp-card-accent-bar" style="background:{bar_color};"></div>' if bar_color else ""
    html_block(
        f"""
        <div class="rp-card">
            {top_bar}
            <div class="rp-card-top">
                <div class="rp-card-label">{label}</div>
                {badge_html}
            </div>
            <div class="rp-card-value" style="color:{val_color};">{value}</div>
            <div class="rp-card-sub">{sub}</div>
        </div>
        """
    )


def render_budget_meter(
    title: str,
    spent: float,
    budget: float,
    compliant: bool,
    note_html: str = "",
) -> None:
    pct_raw = (spent / budget * 100.0) if budget > 0 else (100.0 if spent > 0 else 0.0)
    fill_w = min(100.0, max(0.0, pct_raw))
    fill_color = ACCENT if compliant else CRIMSON
    badge = status_badge("Trong hạn mức", "ok") if compliant else status_badge("Vượt ngân sách", "danger")
    rem = budget - spent
    rem_label = (
        f"Còn dư: <strong>{fmt_vnd(rem)}</strong>"
        if rem >= 0
        else f'<span style="color:{CRIMSON};">Vượt mức: <strong>+{fmt_vnd(abs(rem))}</strong></span>'
    )
    note_block = f'<div class="rp-meter-note">{note_html}</div>' if note_html else ""
    html_block(
        f"""
        <div class="rp-meter">
            <div class="rp-meter-head">
                <div>
                    <div class="rp-meter-title">{title}</div>
                    <div class="rp-meter-sub">Ngân sách: {fmt_vnd(budget)}</div>
                </div>
                {badge}
            </div>
            <div class="rp-meter-track">
                <div class="rp-meter-fill" style="width:{fill_w:.1f}%; background:{fill_color};"></div>
            </div>
            <div class="rp-meter-stats">
                <span>Đã phân bổ: <strong>{fmt_vnd(spent)}</strong> ({fmt_pct(pct_raw, 1)})</span>
                <span>{rem_label}</span>
            </div>
            {note_block}
        </div>
        """
    )


# ---------------------------------------------------------------------------
# Cached Data Ingestion, Analytics & ML Forecasting (keyed by content SHA-256)
# ---------------------------------------------------------------------------
@st.cache_data(show_spinner=False)
def load_dataset_from_uploads(
    files_payload: tuple[tuple[str, bytes], ...],
    number_locale: str = "auto",
    keep_suspected_duplicates: bool = False,
    sales_coverage_end: str | None = None,
) -> CleanDataset:
    return ingest_files(
        list(files_payload),
        number_locale=number_locale,
        keep_suspected_duplicates=keep_suspected_duplicates,
        sales_coverage_end=sales_coverage_end,
    )


@st.cache_data(show_spinner=False)
def compute_analytics_and_forecast(
    _dataset: CleanDataset,
    data_sha256: str,
    merge_case: bool,
) -> dict:
    """Cache analytics + ML training strictly by (data_sha256, merge_case) so Tab 3-4 stay < 50ms."""
    _ = data_sha256
    t0 = time.perf_counter()
    monthly_df = build_monthly_summary(_dataset, merge_case=merge_case)
    sku_df = build_sku_summary(_dataset, merge_case=merge_case)
    anomalies = detect_anomalies(_dataset)
    stats, overview_df = build_overview_stats(_dataset, monthly_df, sku_df, anomalies, merge_case=merge_case)
    fc_res = run_forecasting_pipeline(_dataset, sku_df, merge_case=merge_case)
    elapsed = time.perf_counter() - t0
    return {
        "monthly_df": monthly_df,
        "anomalies": anomalies,
        "stats": stats,
        "overview_df": overview_df,
        "forecast": fc_res,
        "trained_at": datetime.now().strftime("%H:%M:%S"),
        "train_elapsed_s": elapsed,
    }


def apply_planning_stock(active_skus, inputs, data_sha256):
    values = inputs["report"].stock_values if inputs and inputs["data_sha256"] == data_sha256 else {}
    values = {sku: qty for sku, qty in values.items() if float(qty).is_integer()}
    in_scope = set(active_skus) & values.keys()
    stock_status = "unknown"
    if in_scope:
        stock_status = "provided"
        if inputs["actual_stock"] and in_scope == set(active_skus):
            stock_status = "confirmed"
    st.session_state["rp_stock_map"] = {sku: values.get(sku, 0) for sku in active_skus}
    st.session_state["rp_known_stock_skus"] = in_scope
    st.session_state["rp_use_review_stock"] = bool(in_scope)
    st.session_state["rp_stock_editor_rev"] = st.session_state.get("rp_stock_editor_rev", 0) + 1
    st.session_state.pop("rp_stock_upload_revision", None)
    st.session_state.pop("rp_manual_stock_date_value", None)
    st.session_state.pop("rp_manual_stock_branch", None)
    st.session_state.pop("rp_reference_plan", None)
    st.session_state["rp_stock_status"] = stock_status
    st.session_state["rp_manual_override_map"] = None


def purchase_context_from_session(summary, skus, dataset, forecast, sales_through):
    applied = st.session_state.get("rp_input_applied")
    review = applied["report"] if applied and applied["data_sha256"] == dataset.data_sha256 else None
    uses_review = bool(review and st.session_state.get("rp_use_review_stock"))
    date_value = st.session_state.get("rp_manual_stock_date_value")
    stock_date = review.stock_date if uses_review else (date_value.isoformat() if date_value else None)
    context = resolve_purchase_context(
        summary, skus, review=review, stock_map=st.session_state.get("rp_stock_map", {}),
        known_stock=st.session_state.get("rp_known_stock_skus", set()), stock_date=stock_date,
        uses_review_stock=uses_review, target_period=forecast.target_period,
        sales_through=dataset.sales_coverage_end or sales_through, has_partial=bool(forecast.partial_reference_period),
    )
    return context, review, uses_review


def purchase_horizon_options(forecast):
    labels = {"full_month": f"Trọn {_period_month_label(forecast.target_period).lower()}"}
    if forecast.partial_reference_period:
        labels["mid_month"] = f"Bổ sung giữa kỳ (trừ lượng đã bán đến {forecast.partial_cutoff_date})"
    return labels


def render_order_deadlines(purchase):
    if purchase.late_order_skus:
        with st.expander(f"{len(purchase.late_order_skus)} mã đặt mới về sau kỳ dự báo"):
            st.caption("Bộ giải không đề xuất đặt mới các mã này cho kỳ đang tính.")
            for sku in purchase.late_order_skus:
                st.text(f"{sku} · Dự kiến về {purchase.order_arrivals[sku]}")


def planning_input_warning(dataset, forecast, skus):
    if not dataset.has_unit_cost:
        return "Thiếu dữ liệu giá vốn. Cần giá vốn dương để tính phương án và lãi gộp mô phỏng."
    if not forecast.complete_months:
        return "Chưa đủ lịch sử. Cần ít nhất một tháng bán hàng hoàn chỉnh trước kỳ dự báo."
    if not skus:
        return "Chưa có mã hàng đủ điều kiện lập kế hoạch. Kiểm tra đơn vị tính và giá vốn của từng mã."
    return None


@st.dialog("Bản xuất kế hoạch", width="large")
def open_purchase_export(result, approval_stamp, settings, inventory_label, planning_label, period, audit_payload, scope):
    revision = settings["plan_revision"]
    st.caption(f"Phiên bản {revision} · {approval_stamp}")
    first, second, third = st.columns(3)
    first.metric("Ngân sách", fmt_vnd(result.kpis["budget"]))
    second.metric("Vốn chốt", fmt_vnd(result.kpis["purchase_cost"]))
    third.metric("Số lượng chốt", fmt_int(result.kpis["total_buy"]))
    prefix = "don_nhap_hang_da_duyet" if approval_stamp.startswith("ĐÃ PHÊ DUYỆT") else "ban_de_xuat_nhap_hang"
    name = f"{prefix}_{period}_{revision}"
    excel, csv, audit = st.columns(3)
    excel.download_button(
        "Tải Excel",
        export_order_excel_bytes(
            result, **settings, inventory_mode_label=inventory_label, planning_mode_label=planning_label,
        ),
        file_name=f"{name}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        on_click="ignore", width="stretch",
    )
    csv.download_button(
        "Tải CSV", export_order_csv_bytes(result, **settings),
        file_name=f"{name}.csv", mime="text/csv", on_click="ignore", width="stretch",
    )
    audit.download_button(
        "Tải kiểm toán JSON", json.dumps(audit_payload, ensure_ascii=False, indent=2).encode("utf-8"),
        file_name=f"audit_plan_{period}_{revision}.json", mime="application/json", on_click="ignore", width="stretch",
    )
    if st.button("Lưu bản chụp kiểm toán vào máy"):
        path = save_audit_snapshot(audit_payload, slug=f"plan_{scope}")
        st.success(f"Đã lưu bản chụp tại audit_logs/{path.name}")


@st.dialog("Bản xuất so sánh A/B", width="large")
def open_scenario_export(payload):
    revision = payload["config"]["comparison_revision"]
    a, b = payload["kpis"]["scenario_a"], payload["kpis"]["scenario_b"]
    st.caption(f"Phiên bản {revision} · {payload['config']['planning_label']}")
    first, second, third = st.columns(3)
    first.metric("Ngân sách A", fmt_vnd(a["budget"]))
    second.metric("Ngân sách B", fmt_vnd(b["budget"]))
    third.metric("Chênh lãi gộp B − A", fmt_vnd(b["gross_profit"] - a["gross_profit"], signed=True))
    st.download_button(
        "Tải kiểm toán so sánh (.json)", json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"),
        file_name=f"audit_whatif_{revision}.json", mime="application/json", on_click="ignore",
    )
    if st.button("Lưu bản chụp so sánh vào máy"):
        saved = save_audit_snapshot(payload, slug=f"whatif_{payload['config']['scope']}_{revision}")
        st.success(f"Đã lưu bản chụp tại {saved.name}")


def render_input_review(active_file, number_locale, keep_suspected_dups):
    with st.container(key="rp-data-intake"):
        if active_file is not None:
            st.subheader("Nhập và đối chiếu dữ liệu")
            st.caption("Tải file mới để cập nhật. Các file bổ sung đã áp dụng được giữ khi dùng cùng bộ hóa đơn.")
        applied = st.session_state.get("rp_input_applied")
        default_branch, default_date = applied["source_context"] if applied else ("", None)
        version = st.session_state.get("rp_input_form_version", 0)
        with st.form(f"rp_input_review_{version}"):
            stock_name = applied["stock"].name if applied and applied["stock"] else None
            terms_name = applied["terms"].name if applied and applied["terms"] else None
            sources = (
                ("Hóa đơn chi tiết", "receipt", "Bắt buộc", "Xuất hóa đơn theo từng dòng hàng từ KiotViet.", ["xlsx", "csv", "zip"], active_file[0] if active_file else None),
                ("Tồn kho", "box", "Có thể bổ sung sau", "Xuất danh sách hàng hóa có số tồn của một chi nhánh.", ["xlsx", "csv"], stock_name),
                ("Điều kiện nhập hàng", "tag", "Có thể bổ sung sau", "Dùng bảng giá nhập, quy cách kiện và số lượng đặt tối thiểu.", ["xlsx", "csv"], terms_name),
            )
            uploads = []
            with st.container(key="rp-data-sources"):
                for column, (label, icon, role, description, formats, current_name) in zip(st.columns(3), sources):
                    with column, st.container(border=True):
                        html_block(
                            f'<div class="rp-source-heading"><span class="rp-source-icon">{_svg_icon(icon, 20)}</span>'
                            f'<div><h3>{label}</h3><span class="rp-source-role">{role}</span></div></div>'
                            f'<div class="rp-source-description">{description}</div>'
                        )
                        uploads.append(st.file_uploader(f"Tải file {label.lower()}", type=formats, label_visibility="collapsed"))
                        if current_name:
                            st.caption(f"Đang dùng · {current_name}")
            sale_upload, stock_upload, terms_upload = uploads
            with st.expander("Chi nhánh và ngày chốt tồn"):
                st.caption("Bổ sung các trường này khi file xuất chưa có thông tin.")
                branch_col, date_col = st.columns(2)
                branch = branch_col.text_input("Chi nhánh")
                stock_date = date_col.date_input("Ngày chốt tồn", value=None)
                sales_end = st.date_input(
                    "Dữ liệu bán hàng đến ngày", value=None,
                    help="Nhập ngày kết thúc phạm vi xuất hóa đơn, kể cả khi ngày đó không có giao dịch.",
                )
            check = st.form_submit_button("Kiểm tra dữ liệu", type="primary")

        if check:
            st.session_state.pop("rp_input_preview", None)
            st.session_state.pop(f"rp_confirm_source_{version}", None)
            try:
                sale_file = (sale_upload.name, sale_upload.getvalue()) if sale_upload else active_file
                if sale_file is None:
                    raise ValueError("Hãy chọn file hóa đơn chi tiết để bắt đầu.")
                coverage_end = sales_end.isoformat() if sales_end else None
                if coverage_end is None and sale_file == active_file:
                    coverage_end = st.session_state.get("rp_sales_coverage_end")
                with st.spinner("Đang đọc hóa đơn và kiểm tra dữ liệu…"):
                    review_dataset = load_dataset_from_uploads(
                        (sale_file,), number_locale=number_locale, keep_suspected_duplicates=keep_suspected_dups,
                        sales_coverage_end=coverage_end,
                    )
                if review_dataset.clean_df.empty:
                    raise ValueError("File hóa đơn chưa có dòng bán hàng hợp lệ.")
                same_sales = applied and applied["data_sha256"] == review_dataset.data_sha256
                extra_files = (
                    {kind: applied[kind] for kind in ("stock", "terms")}
                    if same_sales
                    else {}
                )
                if same_sales:
                    branch = branch or default_branch
                    if stock_upload is None:
                        stock_date = stock_date or default_date
                for upload, kind in ((stock_upload, "stock"), (terms_upload, "terms")):
                    if upload is not None:
                        try:
                            extra_files[kind] = read_planning_file((upload.name, upload.getvalue()), kind, number_locale)
                        except Exception as exc:
                            raise ValueError(f"{upload.name}: {exc}") from exc
                inputs = {
                    "sales": sale_file, "data_sha256": review_dataset.data_sha256,
                    "sales_rows": len(review_dataset.clean_df),
                    "sales_total": float(review_dataset.clean_df.loc[review_dataset.clean_df["use_for_revenue"], "revenue"].sum()),
                    "sales_coverage_end": coverage_end,
                    "stock": extra_files.get("stock"), "terms": extra_files.get("terms"),
                    "source_context": (branch, stock_date),
                }
                inputs["report"] = reconcile_planning_inputs(
                    review_dataset, inputs["stock"], inputs["terms"], branch, stock_date.isoformat() if stock_date else None,
                )
                st.session_state["rp_input_preview"] = inputs
            except Exception as exc:
                st.error(f"Không kiểm tra được bộ dữ liệu: {exc}")

        preview = st.session_state.get("rp_input_preview")
        inputs = preview or applied
        if inputs is None:
            return
        report = inputs["report"]
        with st.container(border=True, key="rp-data-results"):
            st.subheader("Kết quả kiểm tra" if preview else "Bộ dữ liệu đang dùng")
            names = [inputs["sales"][0], *[inputs[key].name for key in ("stock", "terms") if inputs[key]]]
            st.caption(" · ".join(names))
            date_label = datetime.fromisoformat(report.stock_date).strftime("%d/%m/%Y") if report.stock_date else "Chưa xác định"
            st.caption(f"Chi nhánh · {report.branch or 'Chưa xác định'}  |  Ngày chốt tồn · {date_label}")
            if inputs.get("sales_coverage_end"):
                st.caption(f"Dữ liệu bán hàng bao phủ đến {inputs['sales_coverage_end']}.")
            stock_count = inputs["stock"].sku_count if inputs["stock"] else 0
            terms_count = inputs["terms"].sku_count if inputs["terms"] else 0
            with st.container(key="rp-data-metrics"):
                sale_col, stock_col, terms_col, ready_col = st.columns(4)
                sale_col.metric("Dòng bán hợp lệ", fmt_int(inputs["sales_rows"]))
                stock_col.metric("Mã có tồn khớp", f"{fmt_int(len(report.stock_values))} / {fmt_int(stock_count)}" if inputs["stock"] else "Chưa nạp")
                terms_col.metric("Mã trong file điều kiện nhập", fmt_int(terms_count) if inputs["terms"] else "Chưa nạp")
                ready_col.metric("Mã đủ dữ liệu lập kế hoạch", fmt_int(len(report.ready_skus)))
            st.caption(f"Giá trị bán ghi nhận {fmt_num(inputs['sales_total'], 2)} đ.")
            if report.unlinked_sale_rows:
                st.caption(f"{fmt_int(report.unlinked_sale_rows)} dòng bán thiếu mã vẫn được tính vào giá trị bán.")

            if preview:
                actual = False
                if report.stock_values and report.branch:
                    actual = st.checkbox("Xác nhận đây là tồn kho thực tế của chi nhánh", key=f"rp_confirm_source_{version}")
                if st.button("Dùng dữ liệu này", type="primary", key="rp_apply_input_bundle"):
                    preview["actual_stock"] = actual
                    st.session_state["rp_input_applied"] = preview
                    st.session_state["rp_uploaded_file"] = preview["sales"]
                    st.session_state["rp_sales_coverage_end"] = preview.get("sales_coverage_end")
                    st.session_state["rp_input_form_version"] = version + 1
                    st.session_state.pop("rp_input_preview", None)
                    st.session_state.pop("rp_ctx_sig", None)
                    st.session_state.pop("stock_editor_tab3", None)
                    st.rerun()
            if report.issues:
                with st.expander(f"Các mục cần đối chiếu ({fmt_int(len(report.issues))})", expanded=bool(preview)):
                    issues = pd.DataFrame(report.issues)
                    if issues["File"].nunique() > 1:
                        selection = st.selectbox("Lọc theo file", [None, *issues["File"].drop_duplicates()], format_func=lambda value: value or "Tất cả file")
                        if selection is not None:
                            issues = issues[issues["File"] == selection]
                    st.dataframe(issues, hide_index=True, width="stretch", column_config={"Dòng": st.column_config.NumberColumn(format="%d")})
            if not preview and (inputs["stock"] or inputs["terms"]) and st.button("Bỏ các file bổ sung", key="rp_remove_input_bundle"):
                st.session_state.pop("rp_input_applied", None)
                st.session_state.pop("rp_ctx_sig", None)
                st.session_state.pop("stock_editor_tab3", None)
                st.rerun()


# ---------------------------------------------------------------------------
# Sidebar — Emerald SaaS Brand, Dataset Status, Quick Actions, Planning Scope
# ---------------------------------------------------------------------------
active_file: tuple[str, bytes] | None = st.session_state.get("rp_uploaded_file")
dataset: CleanDataset | None = None
number_locale: str = st.session_state.get("rp_number_locale", "auto")
keep_suspected_dups: bool = bool(st.session_state.get("rp_keep_suspected_dups", False))

if active_file is not None:
    fname, fbytes = active_file
    try:
        dataset = load_dataset_from_uploads(
            ((fname, fbytes),),
            number_locale=number_locale,
            keep_suspected_duplicates=keep_suspected_dups,
            sales_coverage_end=st.session_state.get("rp_sales_coverage_end"),
        )
        if len(dataset.clean_df) == 0:
            raise ValueError("File tải lên chưa có dòng giao dịch hợp lệ")
    except Exception as exc:
        st.session_state.pop("rp_uploaded_file", None)
        st.error(f"Không đọc được file dữ liệu đã nạp: {exc}")
        st.stop()

with st.sidebar:
    html_block(
        f"""
        <div class="rp-brand-row">
            {_BRAND_TILE_SVG}
            <div>
                <div class="rp-brand-name">RetailPilot AI</div>
                <div class="rp-brand-sub">Xử lý cục bộ · Kiểm toán minh bạch</div>
            </div>
        </div>
        """
    )

    if active_file is None:
        html_block(
            f"""
            <div class="rp-side-card">
                <div class="rp-side-card-head">{_svg_icon("database", 16, "#059669")}<span>Bộ dữ liệu hiện tại</span></div>
                <div>{status_badge("Chưa nạp dữ liệu", "neutral")}</div>
                <div class="rp-side-card-note">Tải lên file bán hàng để bắt đầu kiểm toán, dự báo và tối ưu nhập hàng.</div>
            </div>
            <div class="rp-side-label">{_svg_icon("bolt", 15, "#059669")}<span>Thao tác nhanh</span></div>
            """
        )
        st.download_button(
            "Mẫu hóa đơn XLSX",
            data=export_customer_template_bytes("xlsx"),
            file_name="mau_du_lieu_khach_hang.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            width="stretch",
            key="dl_side_xlsx",
        )
        st.download_button(
            "Mẫu hóa đơn CSV",
            data=export_customer_template_bytes("csv"),
            file_name="mau_du_lieu_khach_hang.csv",
            mime="text/csv",
            width="stretch",
            key="dl_side_csv",
        )
        html_block(
            f"""
            <div class="rp-side-sec">
                <div class="rp-side-sec-title">{_svg_icon("lock", 15, "#059669")}<span>Dữ liệu của bạn được bảo mật</span></div>
                <div class="rp-side-sec-text">Không lưu trọng số AI cũ. Dữ liệu chỉ xử lý trong RAM phiên làm việc cục bộ; bản kiểm toán JSON chỉ lưu vào <code>audit_logs/</code> khi bạn chủ động bấm Lưu.</div>
            </div>
            """
        )
    else:
        fname, _ = active_file
        short_name = html.escape(fname if len(fname) <= 22 else fname[:19] + "…")
        html_block(
            f"""
            <div class="rp-side-card">
                <div class="rp-side-card-head">{_svg_icon("database", 16, "#059669")}<span>Bộ dữ liệu hiện tại</span></div>
                <div>{status_badge("Đã nạp: " + short_name, "ok")}</div>
            </div>
            """
        )

        if st.button("Xóa cache & Huấn luyện lại", width="stretch", key="btn_retrain_ai"):
            load_dataset_from_uploads.clear()
            compute_analytics_and_forecast.clear()
            st.session_state["rp_retrained_notice"] = True
            st.rerun()

        if st.button("Đổi file / Xóa dữ liệu", width="stretch", key="btn_clear_dataset"):
            load_dataset_from_uploads.clear()
            compute_analytics_and_forecast.clear()
            for k in (
                "rp_uploaded_file", "rp_sales_coverage_end", "rp_ctx_sig", "rp_stock_map", "rp_stock_status",
                "rp_known_stock_skus", "rp_use_review_stock", "rp_stock_upload_revision", "rp_plan_sig",
                "rp_manual_stock_date_value", "rp_manual_stock_branch",
                "rp_manual_override_map", "wf_init", "rp_retrained_notice", "rp_copilot_brief",
                "rp_copilot_draft", "rp_copilot_messages", "rp_copilot_brief_context",
                "rp_number_locale", "rp_keep_suspected_dups",
                "rp_input_applied", "rp_input_preview", "rp_input_form_version", "rp_recheck_inputs",
            ):
                st.session_state.pop(k, None)
            st.rerun()

        st.markdown('<hr class="rp-side-hr">', unsafe_allow_html=True)
        html_block(f'<div class="rp-side-label">{_svg_icon("settings", 15, "#059669")}<span>Chuẩn hóa &amp; Kiểm toán</span></div>')
        merge_case = st.checkbox(
            "Gộp mã không phân biệt hoa/thường",
            value=False,
            help="Bật để tự động gộp các mã hàng chỉ khác chữ hoa/thường (ví dụ K027C và k027c) thành một mã duy nhất.",
        )
        with st.expander("Tùy chọn kiểm toán nâng cao", expanded=False):
            locale_choice = st.selectbox(
                "Định dạng số / tiền tệ",
                options=["auto", "vn", "us"],
                index=["auto", "vn", "us"].index(number_locale),
                format_func=lambda k: {
                    "auto": "Tự động (cảnh báo số mơ hồ)",
                    "vn": "Việt Nam (1.000.000,5)",
                    "us": "Quốc tế (1,000,000.5)",
                }[k],
                key="rp_number_locale_sel",
            )
            dup_choice = st.checkbox(
                "Giữ dòng nghi trùng đã xác minh",
                value=keep_suspected_dups,
                help="Mặc định các dòng giống hệt nhau (không có mã giao dịch riêng) được tạm cách ly chờ xác nhận. Bật khi kế toán xác nhận đây là các dòng thật.",
                key="rp_keep_suspected_dups_chk",
            )
            if locale_choice != number_locale or dup_choice != keep_suspected_dups:
                st.session_state["rp_number_locale"] = locale_choice
                st.session_state["rp_keep_suspected_dups"] = dup_choice
                had_review = st.session_state.pop("rp_input_applied", None)
                had_preview = st.session_state.pop("rp_input_preview", None)
                if had_review or had_preview:
                    st.session_state["rp_recheck_inputs"] = True
                    st.session_state.pop("rp_ctx_sig", None)
                    st.session_state.pop("stock_editor_tab3", None)
                st.rerun()

        cache_sig = f"{dataset.data_sha256}_{number_locale}_{keep_suspected_dups}_{dataset.sales_coverage_end}"
        with st.spinner("Đang làm sạch dữ liệu và huấn luyện mới mô hình AI..."):
            bundle = compute_analytics_and_forecast(dataset, cache_sig, merge_case)

        monthly_df: pd.DataFrame = bundle["monthly_df"]
        anomalies: dict = bundle["anomalies"]
        stats: dict = bundle["stats"]
        fc_res: ForecastResult = bundle["forecast"]
        sku_df = fc_res.planning_sku_df

        scope_skus = {
            key: get_scope_skus(sku_df, key, require_valid_cost=True)
            for key in ("top8", "m8", "tier_a")
        }
        n_top8 = len(scope_skus["top8"])
        n_m8 = len(scope_skus["m8"])
        n_tier_a = len(scope_skus["tier_a"])

        scope_labels = {
            "top8": f"Top {n_top8} mã bán chạy chủ lực" if n_top8 else "Chưa có mã đủ điều kiện",
            "m8": f"Nhóm bán đều ≥ 8 tháng ({n_m8} mã)",
            "tier_a": f"Toàn bộ nhóm bán đều ≥ 6 tháng ({n_tier_a} mã)",
        }
        html_block(f'<div class="rp-side-label" style="margin-top:16px;">{_svg_icon("layers", 15, "#059669")}<span>Phạm vi lập kế hoạch</span></div>')
        selected_scope = st.radio(
            "Phạm vi lập kế hoạch",
            options=[key for key, skus in scope_skus.items() if key == "top8" or skus],
            format_func=lambda k: scope_labels[k],
            label_visibility="collapsed",
        )
        active_skus = scope_skus[selected_scope]

        html_block(
            f"""
            <div class="rp-side-sec">
                <div class="rp-side-sec-title">{_svg_icon("shield-check", 15, "#059669")}<span>Truy vết phiên làm việc</span></div>
                <div class="rp-side-meta">
                    Mã dữ liệu: {dataset.data_sha256[:10]}<br>
                    Kỳ: {stats["date_min"]} → {stats["date_max"]}<br>
                    Huấn luyện: {bundle["trained_at"]} ({fmt_num(bundle["train_elapsed_s"], 1)}s)
                </div>
            </div>
            """
        )

if active_file is None:
    with st.container(key="rp-data-entry"):
        st.title("Nhập dữ liệu cửa hàng")
        st.caption("Tải hóa đơn chi tiết để xem tổng quan bán hàng. Bổ sung tồn kho và điều kiện nhập để kiểm tra dữ liệu lập kế hoạch.")
        render_input_review(None, number_locale, keep_suspected_dups)
    st.stop()

if st.session_state.pop("rp_retrained_notice", False):
    st.toast(f"Đã xóa bộ nhớ tạm và huấn luyện lại AI từ đầu lúc {bundle['trained_at']}")

# Sync reset of manual overrides / stock when dataset or scope changes
ctx_signature = f"{cache_sig}_{merge_case}_{selected_scope}"
if st.session_state.get("rp_ctx_sig") != ctx_signature:
    st.session_state["rp_ctx_sig"] = ctx_signature
    apply_planning_stock(active_skus, st.session_state.get("rp_input_applied"), dataset.data_sha256)
    st.session_state.pop("rp_copilot_brief", None)


# ---------------------------------------------------------------------------
# Top 5-Step View Switcher (keeps exact VIEWS strings for smoke test parity)
# ---------------------------------------------------------------------------
VIEWS = [
    "1. Dữ liệu & Tổng quan",
    "2. Dự báo Nhu cầu AI",
    "3. Kế hoạch Nhập hàng",
    "4. Mô phỏng Kịch bản",
    "5. Cố vấn AI Copilot",
]
active_view = st.segmented_control(
    "Chọn bước làm việc",
    options=VIEWS,
    default=VIEWS[0],
    label_visibility="collapsed",
) or VIEWS[0]


def _period_span_label(complete_months: list[str], partial_months: list[str]) -> str:
    all_m = sorted(set(complete_months + partial_months))
    if not all_m:
        return "Dữ liệu bán hàng"
    first, last = all_m[0], all_m[-1]
    if first[:4] == last[:4]:
        return f"T{int(first[5:7]):02d}–T{int(last[5:7]):02d}/{first[:4]}"
    return f"{first} – {last}"


def _period_month_label(ym: str) -> str:
    if len(ym) >= 7 and ym[4] == "-":
        return f"Tháng {int(ym[5:7]):02d}/{ym[:4]}"
    return ym


# ===========================================================================
# SCREEN 1: TỔNG QUAN KINH DOANH
# ===========================================================================
if active_view == VIEWS[0]:
    page_header(
        "Tổng quan kinh doanh",
        _period_span_label(stats["complete_months"], stats["partial_months"]),
        meta_right=f"{fmt_int(stats['valid_rows'])} dòng hợp lệ · {fmt_int(stats['unique_skus_active'])} SKU",
    )

    if st.session_state.pop("rp_recheck_inputs", False):
        st.info("Cài đặt làm sạch đã đổi. Hãy kiểm tra lại bộ file trước khi dùng tồn kho và điều kiện nhập.")
    render_input_review(active_file, number_locale, keep_suspected_dups)

    if dataset.dropped_columns:
        notice_strip(
            f"<strong>Bảo vệ dữ liệu cá nhân (Luật 91/2025/QH15):</strong> "
            f"Đã tự động loại bỏ {len(dataset.dropped_columns)} cột ngoài danh mục chuẩn: "
            f"<code>{', '.join(dataset.dropped_columns)}</code>",
            tone="accent",
        )

    c1, c2, c3, c4 = st.columns(4, gap="medium")
    with c1:
        kpi_card(
            "Giá trị bán ghi nhận",
            fmt_vnd_short(stats["total_revenue"]),
            f"{fmt_vnd(stats['total_revenue'])} · {fmt_int(stats['trading_days'])} ngày giao dịch",
            tone="default",
        )
    with c2:
        kpi_card(
            "Lãi gộp đủ giá vốn",
            fmt_vnd_short(stats["total_gross_profit"]),
            f"Biên gộp {fmt_pct(stats['gross_margin_pct'], 2)} · {fmt_int(stats['profit_rows'])} dòng",
            tone="accent",
        )
    with c3:
        kpi_card(
            "Giao dịch hợp lệ",
            f"{fmt_int(stats['valid_rows'])} / {fmt_int(stats['raw_candidates'])}",
            f"{fmt_int(stats['unique_skus_active'])} mã hàng · {fmt_int(stats['sku_rows'])} dòng đủ mã",
            tone="default",
        )
    with c4:
        kpi_card(
            "Ngoại lệ cần xác minh",
            f"{fmt_int(stats['exceptions_total'])} dòng",
            f"{fmt_int(stats['exceptions_soft'])} giữ một phần · {fmt_int(stats['exceptions_excluded'])} loại khỏi phân tích",
            tone="warn",
        )

    st.markdown("<div style='height:16px'></div>", unsafe_allow_html=True)

    # Framed Primary Chart Card with single-accent data hierarchy
    with st.container(border=True):
        complete_rev = monthly_df.loc[monthly_df["is_complete_period"], "revenue"] if len(monthly_df) > 0 else pd.Series(dtype=float)
        peak_ym = (
            monthly_df.loc[complete_rev.idxmax(), "year_month"]
            if len(complete_rev) > 0
            else None
        )
        hdr_badges = status_badge("Tháng cao nhất", "accent")
        if stats["partial_months"]:
            hdr_badges += "&nbsp;" + status_badge(f"Kỳ chưa đủ (chốt {stats['date_max']})", "warn")

        html_block(
            f"""
            <div class="rp-chart-hdr">
                <div>
                    <div class="rp-chart-title">Doanh thu và biên lãi gộp theo tháng</div>
                    <div class="rp-chart-sub">Đơn vị triệu đ — cột xanh nhấn tháng cao nhất; cột hổ phách đánh dấu kỳ chưa đủ ngày (*)</div>
                </div>
                <div>{hdr_badges}</div>
            </div>
            """
        )

        if len(monthly_df) > 0:
            bar_colors = []
            for ym, ok in zip(monthly_df["year_month"], monthly_df["is_complete_period"]):
                if not ok:
                    bar_colors.append(OCHRE)
                elif ym == peak_ym:
                    bar_colors.append(ACCENT)
                else:
                    bar_colors.append(STONE)

            fig = make_subplots(specs=[[{"secondary_y": True}]])
            bar_text_colors = ["#FFFFFF" if c in (ACCENT, OCHRE) else INK for c in bar_colors]
            fig.add_trace(
                go.Bar(
                    x=monthly_df["year_month"],
                    y=monthly_df["revenue"] / 1e6,
                    name="Giá trị bán (triệu đ)",
                    marker_color=bar_colors,
                    marker_cornerradius=6,
                    text=[
                        f"{fmt_int(v / 1e6)}" + (" *" if not ok else "")
                        for v, ok in zip(monthly_df["revenue"], monthly_df["is_complete_period"])
                    ],
                    textposition="inside",
                    insidetextanchor="start",
                    constraintext="none",
                    textfont=dict(family=FONT_MONO, size=10.5, color=bar_text_colors),
                ),
                secondary_y=False,
            )
            fig.add_trace(
                go.Scatter(
                    x=monthly_df["year_month"],
                    y=monthly_df["margin_pct"],
                    name="Biên lãi gộp (%)",
                    mode="lines+markers",
                    line=dict(color=INK, width=2.2),
                    marker=dict(size=6, color=INK),
                ),
                secondary_y=True,
            )
            fig.update_traces(cliponaxis=False)
            fig.update_layout(
                template="plotly_white",
                font=dict(family=FONT_SANS, color=INK, size=12),
                height=340,
                margin=dict(l=8, r=16, t=42, b=8),
                paper_bgcolor=SURFACE,
                plot_bgcolor=SURFACE,
                legend=dict(
                    orientation="h",
                    yanchor="bottom",
                    y=1.04,
                    xanchor="right",
                    x=1,
                    font=dict(color=INK_2, size=12),
                ),
                yaxis=dict(
                    title="Triệu đ",
                    gridcolor=GRID_COLOR,
                    range=[0, float(monthly_df["revenue"].max() / 1e6) * 1.18],
                    tickfont=dict(family=FONT_MONO, color=INK_MUTED, size=11),
                    title_font=dict(color=INK_MUTED, size=11),
                ),
                yaxis2=dict(
                    title="Biên lãi (%)",
                    range=[0, max(24.0, float(monthly_df["margin_pct"].max()) * 1.25)],
                    dtick=6,
                    tickfont=dict(family=FONT_MONO, color=INK_2, size=11),
                    title_font=dict(color=INK_2, size=11),
                    showgrid=False,
                ),
                xaxis=dict(tickfont=dict(family=FONT_MONO, color=INK_2, size=11)),
            )
            st.plotly_chart(fig, width="stretch")

    st.markdown("<div style='height:16px'></div>", unsafe_allow_html=True)

    with st.container(border=True):
        dup_status_txt = (
            "đã duyệt giữ lại"
            if dataset.keep_suspected_duplicates
            else "đang tạm cách ly chờ xác nhận (có thể duyệt ở thanh bên)"
        )
        extra_anom_rows = ""
        if stats.get("suspected_duplicate_count", 0) > 0:
            extra_anom_rows += (
                f'<div class="rp-anom-row">'
                f'<span class="rp-dot-lg" style="background:{OCHRE_TEXT};"></span>'
                f'<span><strong>{fmt_int(stats["suspected_duplicate_count"])} dòng nghi trùng</strong> {dup_status_txt}</span>'
                f'</div>'
            )
        if stats.get("ambiguous_number_count", 0) > 0:
            extra_anom_rows += (
                f'<div class="rp-anom-row">'
                f'<span class="rp-dot-lg" style="background:{CRIMSON};"></span>'
                f'<span><strong>{fmt_int(stats["ambiguous_number_count"])} dòng số mơ hồ</strong> (chọn định dạng số VN/Quốc tế ở thanh bên để xác định)</span>'
                f'</div>'
            )
        html_block(
            f"""
            <div class="rp-chart-hdr">
                <div class="rp-chart-title">Cảnh báo chất lượng dữ liệu</div>
                {status_badge("Tự động kiểm tra", "neutral")}
            </div>
            <div class="rp-anom-list">
                <div class="rp-anom-row">
                    <span class="rp-dot-lg" style="background:{OCHRE_TEXT};"></span>
                    <span><strong>{fmt_int(stats['below_cost_count'])} giao dịch</strong> bán dưới giá vốn (lãi gộp âm)</span>
                </div>
                <div class="rp-anom-row">
                    <span class="rp-dot-lg" style="background:{OCHRE_TEXT};"></span>
                    <span><strong>{fmt_int(stats['high_margin_count'])} giao dịch</strong> biên lãi vượt 75%, cần kiểm tra quy cách</span>
                </div>
                <div class="rp-anom-row">
                    <span class="rp-dot-lg" style="background:{INK_MUTED};"></span>
                    <span><strong>{fmt_int(stats['zero_cost_count'])} dòng</strong> có mã hàng nhưng giá vốn bằng 0</span>
                </div>
                <div class="rp-anom-row">
                    <span class="rp-dot-lg" style="background:{INK_MUTED};"></span>
                    <span><strong>{fmt_int(stats['case_collision_count'])} cặp mã</strong> chỉ khác chữ hoa/thường như <code>K027C</code> / <code>k027c</code></span>
                </div>
                {extra_anom_rows}
            </div>
            """
        )

        with st.expander("Chi tiết giao dịch lãi âm và biên cao"):
            anom_df = pd.concat(
                [anomalies["below_cost_df"], anomalies["high_margin_df"]],
                ignore_index=True,
            ).drop_duplicates(subset=["source_file", "source_row"])
            if len(anom_df) > 0:
                st.dataframe(
                    anom_df[["source_file", "source_row", "date", "sku", "quantity", "unit_price", "unit_cost", "gross_profit", "warning_flags"]].rename(
                        columns={
                            "source_file": "File", "source_row": "Dòng", "date": "Ngày",
                            "sku": "Mã SKU", "quantity": "SL", "unit_price": "Giá bán",
                            "unit_cost": "Giá vốn", "gross_profit": "Lãi gộp", "warning_flags": "Cảnh báo",
                        }
                    ),
                    width="stretch",
                    hide_index=True,
                )
            else:
                st.info("Không phát hiện giao dịch bất thường")

        with st.expander("Bảng kiểm soát đối chiếu tổng thể"):
            ov_disp = bundle["overview_df"].copy()
            ov_disp["Giá trị"] = ov_disp["Giá trị"].apply(
                lambda v: fmt_num(v, 2) if isinstance(v, float) else (fmt_int(v) if isinstance(v, int) else str(v))
            )
            st.dataframe(ov_disp, width="stretch", hide_index=True)
    with st.container(border=True):
        html_block(
            f"""
            <div class="rp-chart-hdr">
                <div class="rp-chart-title">Bảng ngoại lệ truy vết</div>
                {status_badge(f"{fmt_int(stats['exceptions_total'])} dòng", "warn")}
            </div>
            """
        )
        exc_df = dataset.exceptions_df.copy()
        if len(exc_df) > 0:
            revenue_flags = exc_df["use_for_revenue"].fillna(False)
            retained = int(revenue_flags.sum())
            st.caption(
                f"{fmt_int(retained)} dòng vẫn tính vào doanh thu · "
                f"{fmt_int(len(exc_df) - retained)} dòng loại khỏi doanh thu"
            )
            reason_labels = {
                "THIEU_GIA_VON": "Thiếu giá vốn",
                "GIA_VON_BANG_0": "Giá vốn bằng 0",
                "THIEU_SO_HOA_DON": "Thiếu số hóa đơn",
                "THIEU_MA_HANG": "Thiếu mã hàng",
                "THIEU_NGAY": "Thiếu ngày bán",
                "THIEU_DON_GIA": "Thiếu đơn giá",
                "SO_LUONG_KHONG_DUONG": "Số lượng không dương",
                "THANH_TIEN_KHONG_DUONG": "Thành tiền không dương",
                "THANH_TIEN_KHONG_DUONG (nghi hàng tặng/0 đồng)": "Thành tiền 0 đồng, cần xác minh",
                "SAI_LECH_CAN_XAC_MINH_CHIET_KHAU": "Cần đối chiếu chiết khấu",
                "SAI_LECH_CAN_XAC_MINH_PHEP_NHAN": "Thành tiền lệch số lượng × đơn giá",
                "DINH_DANG_SO_MO_HO": "Định dạng số cần xác minh",
            }
            reasons = exc_df["error_reasons"].fillna("").str.split("; ").apply(
                lambda codes: [reason_labels.get(code, code) for code in codes if code]
            )
            reason_counts = reasons.explode().value_counts()
            if not reason_counts.empty:
                st.caption(" · ".join(f"{fmt_int(int(count))} {label.lower()}" for label, count in reason_counts.head(3).items()))
            filt = st.radio(
                "Lọc ngoại lệ",
                ["Tất cả", "Giữ trong doanh thu", "Loại khỏi doanh thu"],
                horizontal=True,
            )
            if filt == "Loại khỏi doanh thu":
                exc_df = exc_df[~revenue_flags]
            elif filt == "Giữ trong doanh thu":
                exc_df = exc_df[revenue_flags]

            show_exc = pd.DataFrame({
                "Lý do": reasons.loc[exc_df.index].str.join("; "),
                "Mã SKU": exc_df["sku"].fillna("—"),
                "Dòng": exc_df["source_row"],
                "Giữ doanh thu": np.where(revenue_flags.loc[exc_df.index], "Có", "Không"),
                "Tên hàng": exc_df["product_name"],
                "Ngày": exc_df["date"].fillna("—"),
                "Thành tiền": exc_df["revenue"].apply(lambda v: fmt_vnd(v) if pd.notna(v) else "—"),
                "File": exc_df["source_file"],
            })
            if show_exc.empty:
                st.info("Không có dòng trong nhóm này.")
            else:
                st.dataframe(show_exc, width="stretch", hide_index=True, height=340)
        else:
            st.info("Không có dòng ngoại lệ nào trong bộ dữ liệu này")

# ===========================================================================
# SCREEN 2: DỰ BÁO NHU CẦU (HƯỚNG 3)
# ===========================================================================
elif active_view == VIEWS[1]:
    page_header(
        "Dự báo lượng bán dự kiến",
        _period_month_label(fc_res.target_period),
        meta_right=f"Kiểm định theo thời gian: {fc_res.eval_months[0]}–{fc_res.eval_months[-1]}" if fc_res.eval_months else "Chế độ cơ sở",
    )

    if fc_res.unit_conflicts:
        st.warning(f"{fmt_int(len(fc_res.unit_conflicts))} mã cần đối chiếu đơn vị tính trước khi dự báo và lập kế hoạch.")
        with st.expander("Xem mã cần đối chiếu đơn vị tính"):
            st.dataframe(pd.DataFrame([
                {"Mã SKU": sku, "ĐVT trên hóa đơn": ", ".join("Chưa rõ" if u == "—" else u for u in units)}
                for sku, units in fc_res.unit_conflicts.items()
            ]), hide_index=True, width="stretch")
    if fc_res.gap_months:
        st.warning(
            "Tháng thiếu dữ liệu hoặc chưa đủ: " + ", ".join(fc_res.gap_months)
            + ". Dự báo dùng các tháng đủ liên tiếp sau khoảng gián đoạn."
        )
    cutoff_label = (
        datetime.fromisoformat(fc_res.partial_cutoff_date).strftime("%d/%m/%Y")
        if fc_res.partial_cutoff_date else None
    )
    partial_col_lbl = f"Đã bán đến {cutoff_label}" if cutoff_label else None
    if cutoff_label and not fc_res.partial_actuals_df.empty:
        with st.expander(f"Lượng đã bán đến {cutoff_label}", expanded=fc_res.sku_forecasts_df.empty):
            st.dataframe(
                fc_res.partial_actuals_df.rename(columns={"sku": "Mã SKU", "unit": "ĐVT", "quantity": "Đã bán"}),
                hide_index=True, width="stretch",
            )
    if fc_res.sku_forecasts_df.empty:
        st.info(fc_res.status_message)
        st.stop()

    eligible_counts = sku_df["tier_code"].value_counts()
    new_partial_count = int((~fc_res.partial_actuals_df["sku"].isin(sku_df["sku"])).sum())
    t1, t2, t3, t4 = st.columns(4, gap="medium")
    with t1:
        kpi_card(
            "Tầng ≥ 6 tháng đủ",
            f"{fmt_int(eligible_counts.get('A', 0))} mã",
            "Đủ tháng có phát sinh bán để xét mô hình AI",
            tone="accent",
            badge_html=status_badge("Đủ lịch sử ML", "accent"),
        )
    with t2:
        kpi_card(
            "Tầng 2–5 tháng đủ",
            f"{fmt_int(eligible_counts.get('B', 0))} mã",
            "Bán thưa, chỉ tra cứu trung bình cơ sở",
            tone="warn",
            badge_html=status_badge("Cơ sở", "warn"),
        )
    with t3:
        kpi_card(
            "Tầng 1 tháng đủ",
            f"{fmt_int(eligible_counts.get('C', 0))} mã",
            "Siêu thưa — tách riêng không ép AI đoán",
            tone="default",
            badge_html=status_badge("Quan sát", "neutral"),
        )
    with t4:
        kpi_card(
            "Mới phát sinh kỳ chưa đủ",
            f"{fmt_int(new_partial_count)} mã",
            "Có lượng đã bán trong kỳ đang diễn ra",
            tone="default",
            badge_html=status_badge("Kỳ chưa đủ", "neutral"),
        )

    st.markdown("<div style='height:12px'></div>", unsafe_allow_html=True)
    if fc_res.ml_available:
        ai_cnt = int((fc_res.sku_forecasts_df["selected_source"] == "AI").sum())
        fb_cnt = int(len(fc_res.sku_forecasts_df) - ai_cnt)
        wf_obs = fc_res.holdout_eval_summary.get("walkforward_obs_count", len(fc_res.sku_forecasts_df))
        notice_strip(
            f"{status_badge(f'ML tốt nhất: {fc_res.best_ml_name}', 'accent')} &nbsp;"
            f"Kiểm định cuốn chiếu nhân quả (Walk-forward) trên <strong>{fmt_int(wf_obs)} quan sát SKU ≥ 6 tháng</strong> kỳ {fc_res.eval_months[0]}–{fc_res.eval_months[-1]}; "
            f"dự báo kỳ tới ({fmt_int(len(fc_res.sku_forecasts_df))} mã Nhóm A) tự phân bổ <strong>{fmt_int(ai_cnt)} mã AI</strong>, <strong>{fmt_int(fb_cnt)} mã Fallback cơ sở</strong>. "
            f"<span style='color:{INK_MUTED};'>Lưu ý: hóa đơn phản ánh lượng đã bán (không ghi nhận cầu ẩn khi hết hàng).</span>",
            tone="accent",
        )
    else:
        notice_strip(fc_res.status_message, tone="warn")

    if fc_res.ml_available and len(fc_res.leaderboard_df) > 0:
        col_lb, col_fi = st.columns([1.3, 1.0], gap="medium")
        with col_lb:
            with st.container(border=True):
                html_block(
                    f"""
                    <div class="rp-chart-hdr">
                        <div>
                            <div class="rp-chart-title">Bảng thi đấu kiểm định theo thời gian</div>
                            <div class="rp-chart-sub">Chấm ngoài mẫu kỳ {fc_res.eval_months[0]}–{fc_res.eval_months[-1]}, xếp theo % lệch tổng (WAPE) thấp nhất</div>
                        </div>
                        {status_badge("Walk-forward", "ok")}
                    </div>
                    """
                )
                lb_show = fc_res.leaderboard_df.copy()
                lb_disp = pd.DataFrame({
                    "Hạng": lb_show["rank"],
                    "Phương pháp": lb_show["model"].replace({"Trung bình 3T (V1)": "Trung bình 3 tháng"}),
                    "Phân loại": np.where(lb_show["is_ml"], "Học máy (AI)", "Cơ sở (Thống kê)"),
                    "Sai lệch TB (MAE)": lb_show["MAE"].apply(lambda v: fmt_num(v, 2)),
                    "% Lệch tổng (WAPE)": lb_show["WAPE (%)"].apply(lambda v: fmt_pct(v, 2)),
                    "RMSE": lb_show["RMSE"].apply(lambda v: fmt_num(v, 2)),
                })
                st.dataframe(lb_disp, width="stretch", hide_index=True)

                hs = fc_res.holdout_eval_summary
                if hs:
                    sel_span = f"{hs['selection_months'][0]}–{hs['selection_months'][-1]}"
                    st.caption(
                        f"Kiểm định độc lập (chống chọn thiên lệch): chọn mô hình trên {sel_span} rồi chấm trên {hs['test_month']} "
                        f"({hs['causal_sku_count']} mã đủ điều kiện trước {hs['test_month']}): "
                        f"Hybrid Auto-Fallback WAPE {fmt_pct(hs['hybrid_wape_pct'], 2)} · "
                        f"ML ({hs['selected_ml_model']}) {fmt_pct(hs['ml_wape_pct'], 2)} · "
                        f"TB tích lũy {fmt_pct(hs['exp_mean_wape_pct'], 2)} · "
                        f"TB 3 tháng {fmt_pct(hs['ma3_wape_pct'], 2)}."
                    )
                    st.caption(
                        f"Độ bao phủ Thấp–Cao: {fmt_pct(hs['interval_coverage_pct'], 1)} trên "
                        f"{fmt_int(hs['coverage_observations'])} lượt mã-tháng, "
                        f"gồm {fmt_int(hs['coverage_sku_count'])} mã trong {len(hs['coverage_months'])} kỳ giữ lại."
                    )

        with col_fi:
            with st.container(border=True):
                html_block(
                    f"""
                    <div class="rp-chart-hdr">
                        <div>
                            <div class="rp-chart-title">Yếu tố ảnh hưởng mạnh nhất</div>
                            <div class="rp-chart-sub">Đóng góp quyết định trong mô hình {fc_res.best_ml_name}</div>
                        </div>
                    </div>
                    """
                )
                top_fi = fc_res.feature_importance_df.head(7).iloc[::-1]
                max_idx = len(top_fi) - 1
                fi_colors = [ACCENT if i == max_idx else STONE for i in range(len(top_fi))]
                fig_fi = go.Figure(
                    go.Bar(
                        x=top_fi["importance_pct"],
                        y=top_fi["feature_vi"],
                        orientation="h",
                        marker_color=fi_colors,
                        marker_cornerradius=6,
                        text=[fmt_pct(v, 1) for v in top_fi["importance_pct"]],
                        textposition="outside",
                        textfont=dict(family=FONT_MONO, size=11, color=INK_2),
                    )
                )
                fig_fi.update_traces(cliponaxis=False)
                fig_fi.update_layout(
                    template="plotly_white",
                    font=dict(family=FONT_SANS, color=INK, size=12),
                    height=260,
                    margin=dict(l=8, r=64, t=8, b=8),
                    paper_bgcolor=SURFACE,
                    plot_bgcolor=SURFACE,
                    xaxis=dict(
                        title="Mức đóng góp (%)",
                        gridcolor=GRID_COLOR,
                        range=[0, float(top_fi["importance_pct"].max()) * 1.40],
                        tickfont=dict(family=FONT_MONO, color=INK_MUTED, size=11),
                        title_font=dict(color=INK_MUTED, size=11),
                    ),
                    yaxis=dict(title="", tickfont=dict(color=INK, size=12)),
                )
                st.plotly_chart(fig_fi, width="stretch")

    st.markdown("<div style='height:16px'></div>", unsafe_allow_html=True)

    with st.container(border=True):
        html_block(
            f"""
            <div class="rp-chart-hdr">
                <div>
                    <div class="rp-chart-title">Lượng bán dự kiến trọn {_period_month_label(fc_res.target_period).lower()} — 3 kịch bản nhu cầu</div>
                    <div class="rp-chart-sub">Kịch bản Thấp ≤ Trung tâm ≤ Cao (không phải khoảng tin cậy xác suất tuyệt đối); tự chọn AI hoặc Cơ sở theo từng mã</div>
                </div>
            </div>
            """
        )
        fc_df = fc_res.sku_forecasts_df.copy()
        only_scope = st.checkbox(
            f"Chỉ hiển thị {fmt_int(len(active_skus))} mã thuộc phạm vi đang chọn ({scope_labels[selected_scope]})",
            value=False,
        )
        if only_scope:
            fc_df = fc_df[fc_df["sku"].isin(active_skus)].copy()

        disp_fc = pd.DataFrame({
            "Mã SKU": fc_df["sku"],
            "Tên sản phẩm": fc_df["product_name"],
            "ĐVT": fc_df["sku"].map(sku_df.set_index("sku")["unit"]),
            "KB Trung tâm": fc_df["demand_expected"],
            "Tháng đủ": fc_df["active_complete_months"],
            "Nguồn chọn": np.where(fc_df["selected_source"] == "AI", "AI (Học máy)", "Cơ sở"),
            "Mô hình áp dụng": fc_df["selected_model"].replace({"Trung bình 3T (V1)": "Trung bình 3 tháng"}),
            "KB Thấp": fc_df["demand_conservative"],
            "KB Cao": fc_df["demand_optimistic"],
            "WAPE AI": fc_df["ml_wape_pct"].apply(lambda v: fmt_pct(v, 1)),
            "WAPE Cơ sở": fc_df["base_wape_pct"].apply(lambda v: fmt_pct(v, 1)),
        })
        if partial_col_lbl:
            disp_fc.insert(4, partial_col_lbl, fc_df["partial_month_actual"])
            disp_fc.insert(5, "Còn lại (Trung tâm)", [
                remaining_demand(total, sold)
                for total, sold in zip(fc_df["demand_expected"], fc_df["partial_month_actual"])
            ])
        st.dataframe(disp_fc, width="stretch", hide_index=True, height=340)

    st.markdown("<div style='height:16px'></div>", unsafe_allow_html=True)

    # Unified SKU Deep-Dive Card
    with st.container(border=True):
        html_block(
            """
            <div class="rp-chart-hdr">
                <div>
                    <div class="rp-chart-title">Soi chi tiết và giải thích theo từng mã hàng</div>
                    <div class="rp-chart-sub">Lịch sử bán thực tế, đường kiểm thử quá khứ và khoảng rủi ro kỳ tới</div>
                </div>
            </div>
            """
        )
        if len(fc_df) > 0:
            sku_choices = fc_df["sku"].tolist()
            name_lookup = dict(zip(fc_df["sku"], fc_df["product_name"]))
            pick_sku = st.selectbox(
                "Chọn mã hàng cần kiểm tra",
                options=sku_choices,
                format_func=lambda s: f"{s} — {name_lookup.get(s, '')}",
            )
            row_s = fc_df[fc_df["sku"] == pick_sku].iloc[0]
            src_tone = "accent" if row_s["selected_source"] == "AI" else "warn"
            src_short = "AI" if row_s["selected_source"] == "AI" else "Cơ sở"

            notice_strip(
                f"{status_badge(src_short, src_tone)} &nbsp;<strong><code>{pick_sku}</code> · {row_s['selected_model']}</strong><br>"
                f"<span style='color:{INK_2};'>{row_s['explanation_vi']}</span>",
                tone=src_tone,
            )

            hist_s = fc_res.monthly_history_df[fc_res.monthly_history_df["sku"] == pick_sku].sort_values("year_month")
            bt_s = (
                fc_res.backtest_detail_df[fc_res.backtest_detail_df["sku"] == pick_sku].sort_values("year_month")
                if len(fc_res.backtest_detail_df) > 0
                else pd.DataFrame()
            )

            fig_sku = go.Figure()
            fig_sku.add_trace(
                go.Scatter(
                    x=hist_s["year_month"],
                    y=hist_s["quantity"],
                    name="Thực tế bán",
                    mode="lines+markers",
                    line=dict(color=INK, width=2.5),
                    marker=dict(size=7, color=INK),
                )
            )
            if len(bt_s) > 0 and fc_res.best_ml_name:
                fig_sku.add_trace(
                    go.Scatter(
                        x=bt_s["year_month"],
                        y=bt_s[fc_res.best_ml_name],
                        name=f"Kiểm thử {fc_res.best_ml_name}",
                        mode="lines+markers",
                        line=dict(color=ACCENT, width=2, dash="dot"),
                        marker=dict(size=6, color=ACCENT),
                    )
                )
                fig_sku.add_trace(
                    go.Scatter(
                        x=bt_s["year_month"],
                        y=bt_s["Trung bình 3T (V1)"],
                        name="Kiểm thử Trung bình 3 tháng",
                        mode="lines+markers",
                        line=dict(color=STONE_ALT, width=1.8, dash="dash"),
                        marker=dict(size=5, color=STONE_ALT),
                    )
                )
            fig_sku.add_trace(
                go.Scatter(
                    x=[fc_res.target_period, fc_res.target_period],
                    y=[row_s["demand_conservative"], row_s["demand_optimistic"]],
                    name="Biên độ kịch bản (Thấp – Cao)",
                    mode="lines+markers",
                    line=dict(color=OCHRE, width=8),
                    marker=dict(size=10, symbol="line-ew-open", line=dict(width=2, color=OCHRE)),
                )
            )
            fig_sku.add_trace(
                go.Scatter(
                    x=[fc_res.target_period],
                    y=[row_s["demand_expected"]],
                    name=f"Trung tâm ({fc_res.target_period})",
                    mode="markers+text",
                    marker=dict(size=12, color=ACCENT, symbol="diamond"),
                    text=[f" {fmt_int(row_s['demand_expected'])} đv"],
                    textposition="middle right",
                    textfont=dict(family=FONT_MONO, size=12, color=ACCENT_DARK),
                )
            )
            fig_sku.update_traces(cliponaxis=False)
            fig_sku.update_layout(
                template="plotly_white",
                font=dict(family=FONT_SANS, color=INK, size=12),
                height=340,
                margin=dict(l=8, r=85, t=36, b=8),
                paper_bgcolor=SURFACE,
                plot_bgcolor=SURFACE,
                xaxis=dict(tickfont=dict(family=FONT_MONO, color=INK_2, size=11)),
                yaxis=dict(
                    title="Số lượng (đv)",
                    gridcolor=GRID_COLOR,
                    rangemode="tozero",
                    tickfont=dict(family=FONT_MONO, color=INK_MUTED, size=11),
                    title_font=dict(color=INK_MUTED, size=11),
                ),
                legend=dict(orientation="h", yanchor="bottom", y=1.04, xanchor="right", x=1, font=dict(color=INK_2, size=12)),
            )
            st.plotly_chart(fig_sku, width="stretch")

    st.markdown("<div style='height:12px'></div>", unsafe_allow_html=True)
    with st.expander(f"Tra cứu phụ: {fmt_int(len(fc_res.tier_b_forecasts_df))} mã Nhóm B — Bán thưa (2–5 tháng, chỉ dùng cơ sở)"):
        st.caption("Các mã bán thưa dùng dự báo cơ sở và có thể xuất hiện trong phạm vi Top mã bán chạy.")
        if len(fc_res.tier_b_forecasts_df) > 0:
            visible = ["Mã SKU", "Tên sản phẩm", "Tháng đủ", "Phương pháp", "Tham khảo cơ sở (đv)"]
            if partial_col_lbl:
                visible.append(partial_col_lbl)
            visible.append("Cảnh báo")
            st.dataframe(
                fc_res.tier_b_forecasts_df.rename(
                    columns={
                        "sku": "Mã SKU", "product_name": "Tên sản phẩm",
                        "active_complete_months": "Tháng đủ", "selected_model": "Phương pháp",
                        "demand_expected": "Tham khảo cơ sở (đv)", "partial_month_actual": partial_col_lbl,
                        "note_vi": "Cảnh báo",
                    }
                )[visible],
                width="stretch",
                hide_index=True,
                height=260,
            )

    with st.expander(f"Quan sát riêng: {fmt_int(eligible_counts.get('C', 0))} mã Nhóm C (1 tháng)"):
        tier_c_df = sku_df[sku_df["tier_code"] == "C"][
            ["sku", "product_name", "tier_label", "total_qty", "total_revenue", "ref_price"]
        ].rename(
            columns={
                "sku": "Mã SKU", "product_name": "Tên sản phẩm", "tier_label": "Phân nhóm",
                "total_qty": "Tổng SL", "total_revenue": "Doanh thu (đ)", "ref_price": "Giá bán TB (đ)",
            }
        )
        st.dataframe(tier_c_df, width="stretch", hide_index=True, height=240)


# ===========================================================================
# SCREEN 3: KẾ HOẠCH NHẬP HÀNG TỐI ƯU
# ===========================================================================
elif active_view == VIEWS[2]:
    page_header(
        "Kế hoạch nhập hàng",
        _period_month_label(fc_res.target_period),
        meta_right=f"Phạm vi: {fmt_int(len(active_skus))} SKU · Bộ giải Google OR-Tools MIP",
    )

    if issue := planning_input_warning(dataset, fc_res, active_skus):
        st.warning(issue)
        st.stop()

    @st.fragment
    def render_purchasing_planner():
        if "rp_stock_status" not in st.session_state:
            st.session_state["rp_stock_status"] = "unknown"
        stock_status = st.session_state["rp_stock_status"]
        scope = set(active_skus)
        purchase, review, uses_review_stock = purchase_context_from_session(
            sku_df, active_skus, dataset, fc_res, stats["date_max"],
        )
        known_stock = purchase.known_stock
        buying_terms = purchase.buying_terms
        report_stock_date = purchase.stock_date
        manual_date_key = f"rp_manual_stock_date_{st.session_state['rp_stock_editor_rev']}"
        terms_complete = len(buying_terms) == len(scope)
        planning_branch = review.branch if review else (dataset.branches[0] if len(dataset.branches) == 1 else None)
        can_confirm_terms = terms_complete and bool(review and review.branch)
        invalid_stock_upload = False
        st.caption(
            f"Tồn kho có số liệu: {fmt_int(len(known_stock))}/{fmt_int(len(scope))} mã · "
            f"Điều kiện mua: {fmt_int(len(buying_terms))}/{fmt_int(len(scope))} mã"
            + (f" · Chi nhánh {planning_branch}" if planning_branch else "")
            + (f" · Chốt tồn {report_stock_date}" if report_stock_date else "")
        )
        if not terms_complete:
            st.info("Mã thiếu báo giá đã đối chiếu dùng giá vốn tham chiếu để mô phỏng. Cần đủ điều kiện mua để phê duyệt.")

        if stock_status == "unknown":
            s_warn_c1, s_warn_c2 = st.columns([3.0, 1.2], gap="small")
            with s_warn_c1:
                notice_strip(
                    f"{status_badge('Chưa khai báo tồn kho', 'warn')} &nbsp;"
                    f"<strong>Chưa có số liệu tồn kho thực tế:</strong> Hệ thống KHÔNG tự xem tồn kho chưa nhập là 0 cho đơn hàng thật. "
                    f"Hãy nhập/tải file tồn kho ở khung dưới, hoặc xác nhận chạy ở chế độ <em>Mô phỏng giả định tồn kho = 0</em>.",
                    tone="warn",
                )
            with s_warn_c2:
                if st.button("Giả định tồn = 0 (Mô phỏng)", width="stretch", key="btn_assume_zero_stock"):
                    st.session_state["rp_stock_map"] = {s: 0 for s in active_skus}
                    st.session_state["rp_known_stock_skus"] = set()
                    st.session_state["rp_use_review_stock"] = False
                    st.session_state.pop("rp_manual_stock_branch", None)
                    st.session_state["rp_stock_editor_rev"] += 1
                    st.session_state["rp_stock_status"] = "assumed_zero"
                    st.session_state["rp_manual_override_map"] = None
                    st.rerun()
        elif stock_status == "provided":
            st.info("Kế hoạch đang dùng số tồn đã đối chiếu. Mã thiếu số tồn tạm tính bằng 0 cho mô phỏng.")
        elif stock_status == "assumed_zero":
            notice_strip(
                f"{status_badge('Mô phỏng · Giả định tồn = 0', 'warn')} &nbsp;"
                f"Đang chạy kế hoạch dưới <strong>giả định tồn kho đầu kỳ bằng 0</strong>. File xuất ra sẽ tự động đóng dấu "
                f"<code>BẢN NHÁP MÔ PHỎNG</code> cho đến khi bạn xác nhận số liệu tồn kho thực tế bên dưới.",
                tone="warn",
            )
        else:
            notice_strip(
                f"{status_badge('Đã xác nhận tồn kho', 'ok')} &nbsp;"
                f"Đang dùng số liệu tồn kho thực tế bạn đã khai báo để tính lượng hàng cần bổ sung.",
                tone="accent",
            )

        with st.container(border=True):
            c_cfg1, c_cfg2, c_cfg3 = st.columns([1.0, 1.1, 1.4], gap="medium")
            with c_cfg1:
                budget_m = st.number_input(
                    "Ngân sách nhập hàng (VND)",
                    min_value=0,
                    max_value=5_000_000_000,
                    value=75_000_000,
                    step=5_000_000,
                    format="%d",
                )
            with c_cfg2:
                dem_src_label = st.radio(
                    "Nguồn lượng bán dự kiến",
                    ["Dự báo AI (3 kịch bản)", "Trung bình 3 tháng gần nhất"],
                    horizontal=False,
                )
                dem_src = "ai" if "AI" in dem_src_label else "baseline_v1"
            with c_cfg3:
                risk_map = {"Thấp (tiết kiệm vốn)": "conservative", "Trung tâm (cân bằng)": "expected", "Cao (giảm thiếu hàng)": "optimistic"}
                risk_locked = dem_src == "baseline_v1"
                risk_choice = st.radio(
                    "Kịch bản lượng bán dự kiến",
                    list(risk_map.keys()),
                    index=1,
                    horizontal=True,
                    disabled=risk_locked,
                    help="Khả dụng khi dùng Nguồn = Dự báo AI (3 kịch bản Thấp / Trung tâm / Cao)",
                )
                if risk_locked:
                    st.caption("Đang dùng trung bình 3 tháng nên cố định theo 1 mức lượng bán dự kiến")
                risk_level = risk_map[risk_choice]

            horizon_labels = purchase_horizon_options(fc_res)
            horizon_opts = list(horizon_labels)
            planning_horizon = st.radio(
                "Thời điểm lập kế hoạch",
                horizon_opts,
                index=horizon_opts.index(purchase.default_horizon),
                format_func=lambda k: horizon_labels[k],
                horizontal=True,
                key=f"rp_planning_horizon_tab3_{report_stock_date or 'manual'}_{fc_res.target_period}",
                help="Nếu bạn nhập tồn kho thực tế tại ngày chốt cuối cùng (VD 10/11), chọn 'Bổ sung giữa kỳ' để tự động trừ phần đã bán đầu tháng, tránh mua trùng.",
            )

        with st.expander("Khai báo tồn kho đầu kỳ thực tế hoặc tải file tồn kho mẫu", expanded=(stock_status == "unknown")):
            scope_meta = sku_df[sku_df["sku"].isin(active_skus)][["sku", "product_name"]].copy()
            s_c1, s_c2 = st.columns([1.0, 2.0])
            with s_c1:
                st.download_button(
                    "Tải mẫu tồn kho (.xlsx)",
                    data=export_inventory_template_bytes(scope_meta),
                    file_name="mau_ton_kho_dau_ky.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    width="stretch",
                )
            with s_c2:
                inv_up = st.file_uploader(
                    "Tải file tồn kho hoặc danh sách hàng hóa KiotViet",
                    type=["xlsx", "csv"],
                    key="inv_upload_tab3",
                    help="Xuất một chi nhánh. Ưu tiên cột Có thể bán nếu file có cả số có thể bán và số tồn kho.",
                )
                if inv_up is not None:
                    try:
                        content = inv_up.getvalue()
                        revision = (sha256(content).hexdigest(), planning_branch)
                        if st.session_state.get("rp_stock_upload_revision") != revision:
                            parsed = parse_inventory_upload(inv_up.name, content, expected_branch=planning_branch)
                            supplied = {
                                sku: qty for sku, qty in parsed.items()
                                if sku in scope and np.isfinite(qty) and qty >= 0 and float(qty).is_integer()
                            }
                            if not supplied:
                                raise ValueError("File tồn kho khớp 0 mã có số tồn hợp lệ trong phạm vi.")
                            st.session_state["rp_stock_upload_revision"] = revision
                            st.session_state.pop("rp_manual_stock_date_value", None)
                            st.session_state.pop("rp_manual_stock_branch", None)
                            st.session_state["rp_stock_map"] = {sku: supplied.get(sku, 0) for sku in active_skus}
                            st.session_state["rp_known_stock_skus"] = set(supplied)
                            st.session_state["rp_use_review_stock"] = False
                            st.session_state["rp_stock_status"] = "provided"
                            st.session_state["rp_stock_editor_rev"] += 1
                            st.rerun()
                    except Exception as exc:
                        invalid_stock_upload = True
                        st.error(f"{exc} Hãy bỏ file lỗi hoặc thay bằng file hợp lệ trước khi phê duyệt.")

            stock_edit_df = pd.DataFrame({
                "Mã SKU": active_skus,
                "Tên sản phẩm": [sku_df.set_index("sku").loc[s, "product_name"] for s in active_skus],
                "Tồn có thể bán": pd.Series(
                    [st.session_state["rp_stock_map"].get(s) if s in known_stock else None for s in active_skus],
                    dtype="float64",
                ),
            })
            edited_stock = st.data_editor(
                stock_edit_df,
                disabled=["Mã SKU", "Tên sản phẩm"],
                hide_index=True,
                width="stretch",
                column_config={"Tồn có thể bán": st.column_config.NumberColumn(min_value=0, step=1, format="%d")},
                key=f"stock_editor_tab3_{st.session_state['rp_stock_editor_rev']}",
            )
            supplied = {
                sku: float(qty) for sku, qty in zip(edited_stock["Mã SKU"], edited_stock["Tồn có thể bán"])
                if pd.notna(qty) and np.isfinite(qty) and qty >= 0 and float(qty).is_integer()
            }
            if supplied != {sku: st.session_state["rp_stock_map"][sku] for sku in known_stock}:
                st.session_state["rp_stock_map"] = {sku: supplied.get(sku, 0) for sku in active_skus}
                st.session_state["rp_known_stock_skus"] = set(supplied)
                st.session_state["rp_stock_status"] = "provided" if supplied else "unknown"
                st.session_state["rp_use_review_stock"] = False
                st.session_state.pop("rp_manual_stock_branch", None)
                st.rerun()
            if not uses_review_stock:
                if planning_branch:
                    st.caption(f"Khi xác nhận, bạn xác nhận số tồn này thuộc chi nhánh {planning_branch}.")
                else:
                    st.info("Khai báo chi nhánh trong bước Dữ liệu & Tổng quan để xác nhận tồn thực tế.")
                st.date_input(
                    "Ngày chốt tồn thực tế", value=st.session_state.get("rp_manual_stock_date_value"), key=manual_date_key,
                    help="Cần chọn ngày phản ánh số tồn vừa nhập.",
                    on_change=lambda: st.session_state.update(
                        rp_stock_status="provided",
                        rp_manual_stock_date_value=st.session_state.get(manual_date_key),
                    ),
                )
            if st.button(
                "Xác nhận tồn kho hiện tại",
                disabled=invalid_stock_upload or not planning_branch or known_stock != scope or not report_stock_date,
                key="btn_confirm_stock",
            ):
                if not uses_review_stock:
                    st.session_state["rp_manual_stock_branch"] = planning_branch
                st.session_state["rp_stock_status"] = "confirmed"
                st.rerun()

        dem_map = get_demand_map(sku_df, fc_res, dem_src, risk_level)
        snapshot_matches = purchase.snapshot_matches(planning_horizon)
        if purchase.inbound and snapshot_matches:
            st.caption("Hàng về kịp kỳ được tính riêng vào nguồn cung dự kiến. Vốn mua chỉ tính đơn đặt mới.")
        if not snapshot_matches:
            st.warning("Để phê duyệt, ngày chốt tồn phải cùng ngày hoặc liền sau ngày dữ liệu bán bao phủ và phù hợp kỳ lập kế hoạch.")
        render_order_deadlines(purchase)
        items = purchase.build_items(dem_map, planning_horizon)
        params = ScenarioParams(
            name=f"Kế hoạch {fc_res.target_period} ({risk_choice})",
            budget=float(budget_m),
            risk_level=risk_level,
        )

        mip_res = solve_ortools_mip(items, params)
        safe_grd_res = solve_greedy_safe(items, params)
        grd_res = solve_greedy_v1(items, params)

        if not mip_res.valid:
            notice_strip(
                "<strong>Kiểm tra lại đầu vào:</strong><br>" + "<br>".join(f"• {e}" for e in mip_res.errors),
                tone="danger",
            )
            return

        st.session_state["rp_reference_plan"] = {
            "context": ctx_signature, "period": fc_res.target_period, "budget": int(budget_m),
            "demand_source": dem_src, "risk_level": risk_level, "horizon": planning_horizon,
        }
        plan_sig = sha256(repr((
            ctx_signature, params, dem_src, planning_horizon, planning_branch, report_stock_date,
            items, sorted(buying_terms.items()),
        )).encode()).hexdigest()
        if st.session_state.get("rp_plan_sig") != plan_sig:
            st.session_state["rp_plan_sig"] = plan_sig
            st.session_state["rp_manual_override_map"] = None
        editor_key = f"plan_editor_tab3_{plan_sig}"

        mip_plan_map = dict(zip(mip_res.plan_df["sku"], mip_res.plan_df["buy_qty"].astype(int)))
        cur_buy_map = st.session_state["rp_manual_override_map"] or mip_plan_map

        if mip_res.negative_margin_alerts:
            alert_lines = [
                f"<code>{a['sku']}</code> (Giá bán {fmt_vnd(a['adj_price'])} &lt; Giá vốn {fmt_vnd(a['adj_cost'])}, lỗ {fmt_vnd(a['unit_profit'])}/đv)"
                for a in mip_res.negative_margin_alerts
            ]
            notice_strip(
                f"{status_badge('Chặn lỗ', 'danger')} &nbsp;<strong>Mã biên lãi âm (OR-Tools tự động đặt gợi ý nhập = 0):</strong> "
                + "; ".join(alert_lines),
                tone="danger",
            )

        # Editable Approval Table inside framed card
        with st.container(border=True):
            h_c1, h_c2 = st.columns([3.2, 1.0])
            with h_c1:
                html_block(
                    f"""
                    <div class="rp-chart-hdr" style="margin-bottom:4px;">
                        <div>
                            <div class="rp-chart-title">Bảng duyệt kế hoạch nhập hàng</div>
                            <div class="rp-chart-sub">Tối đa hóa lãi gộp mô phỏng dưới các giả định hiện tại · Chỉnh cột Chốt nhập theo thực tế kho bãi</div>
                        </div>
                        {status_badge(f"OR-Tools · {mip_res.solver_status}", "ok" if mip_res.solver_status == "OPTIMAL" else "warn")}
                    </div>
                    """
                )
            with h_c2:
                if st.button("Đặt lại gợi ý MIP", width="stretch"):
                    st.session_state["rp_manual_override_map"] = None
                    st.session_state.pop(editor_key, None)
                    st.rerun()

            dem_col_title = "Cần thêm giữa kỳ" if planning_horizon == "mid_month" else "Lượng bán dự kiến"
            edit_tbl = pd.DataFrame({
                "Mã SKU": mip_res.plan_df["sku"],
                "Tên sản phẩm": mip_res.plan_df["product_name"],
                dem_col_title: mip_res.plan_df["demand"].astype(int),
                "Tồn kho": mip_res.plan_df["opening_stock"].astype(int),
                "Hàng về kịp kỳ": mip_res.plan_df["incoming_stock"],
                "Giá nhập (đ)": mip_res.plan_df["adj_cost"].round(0),
                "Nguồn giá nhập": mip_res.plan_df["cost_source"],
                "ĐVT / kiện": mip_res.plan_df["pack_size"],
                "Đặt tối thiểu": mip_res.plan_df["minimum_order_qty"],
                "Giá bán (đ)": mip_res.plan_df["adj_price"].round(0),
                "Lãi/vốn (%)": mip_res.plan_df["roi_pct"].round(1),
                "Safe Greedy": [int(safe_grd_res.plan_df.set_index("sku").loc[s, "buy_qty"]) for s in mip_res.plan_df["sku"]],
                "Gợi ý MIP": mip_res.plan_df["buy_qty"].astype(int),
                "Chốt nhập": [int(cur_buy_map.get(s, 0)) for s in mip_res.plan_df["sku"]],
            })
            edited_plan = st.data_editor(
                edit_tbl,
                disabled=[c for c in edit_tbl.columns if c != "Chốt nhập"],
                column_config={
                    "Chốt nhập": st.column_config.NumberColumn("Chốt nhập", min_value=0, step=1, format="%d"),
                    "Giá nhập (đ)": st.column_config.NumberColumn(format="%,.0f"),
                    "Giá bán (đ)": st.column_config.NumberColumn(format="%,.0f"),
                },
                hide_index=True,
                width="stretch",
                key=editor_key,
            )

        new_buy_map = dict(zip(edited_plan["Mã SKU"], edited_plan["Chốt nhập"].astype(int)))
        is_manual = new_buy_map != mip_plan_map
        if is_manual:
            st.session_state["rp_manual_override_map"] = new_buy_map
            final_res = evaluate_manual_plan(items, params, new_buy_map)
        else:
            st.session_state["rp_manual_override_map"] = None
            final_res = mip_res

        stock_branch = review.branch if uses_review_stock else st.session_state.get("rp_manual_stock_branch")
        inv_confirmed = (
            stock_status == "confirmed" and known_stock == scope and bool(report_stock_date) and snapshot_matches
            and bool(planning_branch) and planning_branch == stock_branch and not invalid_stock_upload
        )

        if final_res.override_warnings:
            pre_stamp = compute_approval_stamp(final_res, inventory_confirmed=inv_confirmed)
            notice_strip(
                f"{status_badge(pre_stamp, 'danger')} &nbsp;<strong>Cảnh báo vi phạm chỉnh tay (chỉ xuất dưới dạng bản nháp có đóng dấu kiểm toán):</strong><br>"
                + "<br>".join(f"• {w}" for w in final_res.override_warnings),
                tone="danger",
            )

        # Signature Budget Allocation Meter + fair OR-Tools vs Safe Greedy comparison
        k = final_res.kpis
        gain_vs_safe = mip_res.kpis["gross_profit"] - safe_grd_res.kpis["gross_profit"]
        guard_gain = safe_grd_res.kpis["gross_profit"] - grd_res.kpis["gross_profit"]
        note_parts = []
        if gain_vs_safe > 1.0:
            note_parts.append(
                f"Đối chiếu công bằng với <strong>Safe Greedy (cùng chặn lỗ)</strong> trên vốn {fmt_vnd(budget_m)}: "
                f"thuần túy thuật toán OR-Tools MIP tăng lãi gộp mô phỏng thêm <strong>{fmt_vnd(gain_vs_safe, signed=True)}</strong> "
                f"và giảm tiền nhàn rỗi từ {fmt_vnd(safe_grd_res.kpis['budget_remaining'])} xuống <strong>{fmt_vnd(mip_res.kpis['budget_remaining'])}</strong>."
            )
        if guard_gain > 1.0:
            note_parts.append(
                f"Quy tắc chặn lỗ (Negative-Margin Guard) cứu thêm <strong>{fmt_vnd(guard_gain, signed=True)}</strong> so với Greedy không chặn lỗ."
            )
        meter_note = " ".join(note_parts)

        render_budget_meter(
            title="Phân bổ ngân sách nhập hàng" + (" (Đang chỉnh tay)" if final_res.manual_override else f" · {mip_res.solver_status}"),
            spent=k["purchase_cost"],
            budget=k["budget"],
            compliant=k["budget_compliant"],
            note_html=meter_note,
        )

        # 4 spacious KPI cards (budget compliance lives cleanly on the Budget Meter above)
        m1, m2, m3, m4 = st.columns(4, gap="medium")
        with m1:
            kpi_card(
                "Vốn mua bổ sung",
                fmt_vnd_short(k["purchase_cost"]),
                f"Ngân sách {fmt_vnd(k['budget'])}",
                tone="accent" if k["budget_compliant"] else "danger",
            )
        with m2:
            kpi_card(
                "Giá trị bán mô phỏng",
                fmt_vnd_short(k["revenue"]),
                fmt_vnd(k["revenue"]),
                tone="default",
            )
        with m3:
            kpi_card(
                "Lãi gộp mô phỏng",
                fmt_vnd_short(k["gross_profit"]),
                f"Biên gộp {fmt_pct(k['gross_margin_pct'], 1)} (theo giả định)",
                tone="accent",
            )
        with m4:
            kpi_card(
                "Đáp ứng lượng bán dự kiến",
                fmt_pct(k["fill_rate_pct"], 1),
                f"{fmt_int(k['total_sold'])} / {fmt_int(k['total_demand'])} đv · Chốt {fmt_int(k['total_buy'])} đv",
                tone="default",
            )

        inv_lbl = (
            "Đã xác nhận tồn kho thực tế"
            if inv_confirmed
            else {
                "assumed_zero": "Mô phỏng (Giả định tồn kho = 0)",
                "provided": "Mô phỏng (Tồn kho đã đối chiếu, chưa xác nhận)",
                "confirmed": "Mô phỏng (Tồn kho không đủ điều kiện phê duyệt)",
            }.get(stock_status, "Chưa khai báo tồn kho (Tạm tính = 0)")
        )
        if invalid_stock_upload:
            inv_lbl = "Mô phỏng (File tồn kho tải lên bị từ chối)"

        st.markdown("<div style='height:14px'></div>", unsafe_allow_html=True)
        review_id = sha256(repr((plan_sig, sorted(new_buy_map.items()), inv_confirmed)).encode()).hexdigest()[:12]
        with st.container(border=True):
            ap_c1, ap_c2 = st.columns(2, gap="medium")
            with ap_c1:
                purchase_terms_confirmed = st.checkbox(
                    "Đã xác nhận giá nhập, MOQ & điều kiện nhà cung cấp",
                    value=False,
                    disabled=not can_confirm_terms,
                    key=f"rp_terms_confirmed_tab3_{review_id}",
                )
            with ap_c2:
                approved_by_user = st.checkbox(
                    "Phê duyệt phát hành đơn đề xuất nhập hàng này",
                    value=False,
                    disabled=not (inv_confirmed and purchase_terms_confirmed and final_res.constraints_satisfied),
                    key=f"rp_user_approved_tab3_{review_id}_{purchase_terms_confirmed}",
                )
            approval_stamp = compute_approval_stamp(
                final_res,
                inventory_confirmed=inv_confirmed,
                purchase_terms_confirmed=purchase_terms_confirmed,
                approved_by_user=approved_by_user,
            )
            stamp_tone = (
                "ok"
                if approval_stamp.startswith("ĐÃ PHÊ DUYỆT")
                else ("danger" if approval_stamp.startswith(("BẢN NHÁP", "KHÔNG HỢP LỆ")) else "warn")
            )
            html_block(
                f"""
                <div class="rp-chart-hdr" style="margin-bottom:0;">
                    <div class="rp-chart-sub">Trạng thái phát hành đơn (tự động gắn dấu vào file xuất Excel / CSV / Audit JSON):</div>
                    {status_badge(approval_stamp, stamp_tone)}
                </div>
                """
            )

        revision = sha256(repr((review_id, approval_stamp)).encode()).hexdigest()[:12]
        audit_payload = build_audit_payload(
            data_sha256=dataset.data_sha256,
            config_meta={
                "scope": selected_scope,
                "demand_source": dem_src,
                "risk_level": risk_level,
                "planning_horizon": planning_horizon,
                "inventory_status": st.session_state.get("rp_stock_status", "unknown"),
                "branch": planning_branch,
                "inventory_branch": stock_branch,
                "inventory_confirmed": inv_confirmed,
                "purchase_terms_confirmed": purchase_terms_confirmed,
                "approved_by_user": approved_by_user,
                "approval_stamp": approval_stamp,
                "plan_revision": revision,
                "stock_snapshot_date": report_stock_date,
                "sales_through": dataset.sales_coverage_end or stats["date_max"],
                "new_order_arrival_dates": purchase.order_arrivals,
                "supplier_terms_skus": sorted(buying_terms),
                "merge_case": merge_case,
            },
            results={"approved_plan": final_res, "safe_greedy_benchmark": safe_grd_res, "greedy_v1_benchmark": grd_res},
        )
        if st.button("Chuẩn bị file xuất", type="primary", key="rp_prepare_purchase_export"):
            settings = {
                "inventory_confirmed": inv_confirmed,
                "purchase_terms_confirmed": purchase_terms_confirmed,
                "approved_by_user": approved_by_user,
                "plan_revision": revision,
            }
            open_purchase_export(
                final_res, approval_stamp, settings, inv_lbl, horizon_labels[planning_horizon],
                fc_res.target_period, audit_payload, selected_scope,
            )

    render_purchasing_planner()


# ===========================================================================
# SCREEN 4: MÔ PHỎNG KỊCH BẢN & GIÁ / KHUYẾN MÃI (WHAT-IF DECISION SANDBOX)
# ===========================================================================
elif active_view == VIEWS[3]:
    page_header(
        "Mô phỏng kịch bản",
        "So sánh A – B",
        meta_right=f"Phạm vi: {fmt_int(len(active_skus))} SKU · Tác động vốn, giá và nhu cầu",
    )

    if issue := planning_input_warning(dataset, fc_res, active_skus):
        st.warning(issue)
        st.stop()

    _PRESET_UI = {
        "v1_baseline_vs_shock": {
            "label": "Thắt chặt vốn & sốc giá: 90tr → 45tr",
            "desc": "Mô phỏng cắt nửa ngân sách nhập (90tr xuống 45tr) khi giá nhập +5%, giá bán -5% và nhu cầu tăng +20%.",
        },
        "idle_cash_75m": {
            "label": "Tối ưu tiền nhàn rỗi: 75tr → 50tr",
            "desc": "So sánh hai mức ngân sách nhập 75 và 50 triệu đồng.",
        },
        "price_shock_90m": {
            "label": "Sốc giá cứu lỗ: 90tr",
            "desc": "Thử giá nhập tăng 5% và giá bán giảm 5%. Cảnh báo theo mã dùng kết quả của lần chạy hiện tại.",
        },
    }

    if "wf_init" not in st.session_state:
        p0 = DEMO_PRESETS["v1_baseline_vs_shock"]
        st.session_state.update({
            "wf_init": True,
            "wf_dem_src": "baseline_v1",
            "wf_solver": "mip",
            "wf_a_name": p0["scenario_a"]["name"],
            "wf_a_budget": int(p0["scenario_a"]["budget"]),
            "wf_a_cost": int(p0["scenario_a"]["cost_delta"] * 100),
            "wf_a_price": int(p0["scenario_a"]["price_delta"] * 100),
            "wf_a_dem": int(p0["scenario_a"]["demand_delta"] * 100),
            "wf_a_risk": p0["scenario_a"]["risk_level"],
            "wf_b_name": p0["scenario_b"]["name"],
            "wf_b_budget": int(p0["scenario_b"]["budget"]),
            "wf_b_cost": int(p0["scenario_b"]["cost_delta"] * 100),
            "wf_b_price": int(p0["scenario_b"]["price_delta"] * 100),
            "wf_b_dem": int(p0["scenario_b"]["demand_delta"] * 100),
            "wf_b_risk": p0["scenario_b"]["risk_level"],
            "wf_preset_note": _PRESET_UI["v1_baseline_vs_shock"]["desc"],
        })

    def _apply_preset(preset_key: str) -> None:
        pr = DEMO_PRESETS[preset_key]
        st.session_state.update({
            "wf_dem_src": pr["demand_source"],
            "wf_solver": pr["solver"],
            "wf_a_name": pr["scenario_a"]["name"],
            "wf_a_budget": int(pr["scenario_a"]["budget"]),
            "wf_a_cost": int(pr["scenario_a"]["cost_delta"] * 100),
            "wf_a_price": int(pr["scenario_a"]["price_delta"] * 100),
            "wf_a_dem": int(pr["scenario_a"]["demand_delta"] * 100),
            "wf_a_risk": pr["scenario_a"]["risk_level"],
            "wf_b_name": pr["scenario_b"]["name"],
            "wf_b_budget": int(pr["scenario_b"]["budget"]),
            "wf_b_cost": int(pr["scenario_b"]["cost_delta"] * 100),
            "wf_b_price": int(pr["scenario_b"]["price_delta"] * 100),
            "wf_b_dem": int(pr["scenario_b"]["demand_delta"] * 100),
            "wf_b_risk": pr["scenario_b"]["risk_level"],
            "wf_preset_note": _PRESET_UI[preset_key]["desc"],
        })

    @st.fragment
    def render_whatif_sandbox():
        purchase, review, _ = purchase_context_from_session(
            sku_df, active_skus, dataset, fc_res, stats["date_max"],
        )
        horizon_labels = purchase_horizon_options(fc_res)
        horizons = list(horizon_labels)
        horizon_key = f"wf_horizon_{ctx_signature}_{purchase.stock_date or 'manual'}"
        reference = st.session_state.get("rp_reference_plan")
        use_reference = bool(reference and reference["context"] == ctx_signature)

        def copy_a_to_b():
            for field in ("budget", "cost", "price", "dem", "risk"):
                st.session_state[f"wf_b_{field}"] = st.session_state[f"wf_a_{field}"]
            st.session_state["wf_b_name"] = "Bản sao kịch bản A"
            st.session_state.pop("wf_preset_note", None)

        def load_reference_settings():
            st.session_state.update({
                "wf_dem_src": reference["demand_source"],
                "wf_solver": "mip",
                horizon_key: reference["horizon"],
                "wf_a_name": f"Kế hoạch nhập hàng {reference['period']}",
                "wf_a_budget": reference["budget"],
                "wf_a_cost": 0, "wf_a_price": 0, "wf_a_dem": 0,
                "wf_a_risk": reference["risk_level"],
            })
            copy_a_to_b()

        with st.container(border=True):
            st.markdown('<div class="rp-chart-title" style="margin-bottom:8px;">Kịch bản mô phỏng nhanh</div>', unsafe_allow_html=True)
            p_cols = st.columns(3, gap="small")
            for idx, (pkey, pinfo) in enumerate(DEMO_PRESETS.items()):
                if p_cols[idx].button(_PRESET_UI[pkey]["label"], width="stretch", key=f"btn_{pkey}"):
                    _apply_preset(pkey)
                    st.rerun()

            if st.session_state.get("wf_preset_note"):
                st.caption(st.session_state["wf_preset_note"].rstrip("."))

            actions_a, actions_b = st.columns(2)
            actions_a.button(
                "Dùng thiết lập Kế hoạch nhập hàng", disabled=not use_reference,
                on_click=load_reference_settings,
                help="Lấy ngân sách, nguồn dự báo và kỳ từ kế hoạch hiện tại để làm cơ sở cho cả A và B.",
            )
            actions_b.button("Sao chép A sang B", on_click=copy_a_to_b)

            top_c1, top_c2 = st.columns(2, gap="medium")
            with top_c1:
                wf_dem_src = st.radio(
                    "Nguồn lượng bán dự kiến gốc",
                    ["baseline_v1", "ai"],
                    format_func=lambda x: "Trung bình 3 tháng gần nhất" if x == "baseline_v1" else "Dự báo AI (3 kịch bản)",
                    horizontal=True,
                    key="wf_dem_src",
                )
            with top_c2:
                solver_labels = {
                    "mip": "OR-Tools MIP (Tối ưu nguyên)",
                    "greedy_safe": "Safe Greedy (Có chặn lỗ)",
                    "greedy": "Greedy Vòng 1 (Không chặn lỗ)",
                }
                wf_solver = st.radio(
                    "Bộ giải phân bổ vốn",
                    ["mip", "greedy_safe", "greedy"],
                    format_func=lambda x: solver_labels[x],
                    horizontal=True,
                    key="wf_solver",
                )
            horizon = st.radio(
                "Kỳ lập kế hoạch dùng chung cho A và B", horizons,
                index=horizons.index(purchase.default_horizon), format_func=horizon_labels.get,
                horizontal=True, key=horizon_key,
            )
            st.caption(
                f"Tồn có số liệu {fmt_int(len(purchase.known_stock))}/{fmt_int(len(active_skus))} mã"
                f" · Báo giá đã đối chiếu {fmt_int(len(purchase.buying_terms))}/{fmt_int(len(active_skus))} mã"
                f" · Chốt tồn {purchase.stock_date or 'chưa xác định'}"
            )
            if not purchase.snapshot_matches(horizon):
                st.warning("Ngày chốt tồn lệch kỳ mô phỏng. Hàng đang về không được cộng vào nguồn cung dự kiến.")
            if len(purchase.buying_terms) < len(active_skus):
                st.info("Các mã thiếu điều kiện mua dùng giá vốn tham chiếu để mô phỏng.")
            if len(purchase.known_stock) < len(active_skus):
                st.info("Các mã chưa có số tồn tạm tính bằng 0 trong mô phỏng.")

        risk_opts = ["conservative", "expected", "optimistic"]
        risk_labels = {"conservative": "Thấp", "expected": "Trung tâm", "optimistic": "Cao"}

        col_a, col_b = st.columns(2, gap="medium")
        with col_a:
            with st.container(border=True):
                st.markdown('<div class="rp-scen-a-bar"></div><h5>Kịch bản A · Cơ sở</h5>', unsafe_allow_html=True)
                a_budget = st.number_input("Ngân sách A (VND)", min_value=0, max_value=5_000_000_000, step=5_000_000, key="wf_a_budget")
                a_risk = st.radio(
                    "Kịch bản lượng bán A",
                    risk_opts,
                    format_func=lambda k: risk_labels[k],
                    horizontal=True,
                    disabled=(wf_dem_src == "baseline_v1"),
                    key="wf_a_risk",
                )
                a_c1, a_c2, a_c3 = st.columns(3)
                a_cost = a_c1.slider("Giá nhập mới A (%)", -50, 100, step=1, key="wf_a_cost")
                a_price = a_c2.slider("Giá bán A (%)", -100, 100, step=1, key="wf_a_price")
                a_dem = a_c3.slider("Lượng bán A (%)", -100, 200, step=5, key="wf_a_dem")

        with col_b:
            with st.container(border=True):
                st.markdown('<div class="rp-scen-b-bar"></div><h5>Kịch bản B · Thay đổi</h5>', unsafe_allow_html=True)
                b_budget = st.number_input("Ngân sách B (VND)", min_value=0, max_value=5_000_000_000, step=5_000_000, key="wf_b_budget")
                b_risk = st.radio(
                    "Kịch bản lượng bán B",
                    risk_opts,
                    format_func=lambda k: risk_labels[k],
                    horizontal=True,
                    disabled=(wf_dem_src == "baseline_v1"),
                    key="wf_b_risk",
                )
                b_c1, b_c2, b_c3 = st.columns(3)
                b_cost = b_c1.slider("Giá nhập mới B (%)", -50, 100, step=1, key="wf_b_cost")
                b_price = b_c2.slider("Giá bán B (%)", -100, 100, step=1, key="wf_b_price")
                b_dem = b_c3.slider("Lượng bán B (%)", -100, 200, step=5, key="wf_b_dem")

        render_order_deadlines(purchase)
        dem_a = get_demand_map(sku_df, fc_res, wf_dem_src, a_risk)
        dem_b = get_demand_map(sku_df, fc_res, wf_dem_src, b_risk)
        items_a = purchase.build_items(dem_a, horizon)
        items_b = purchase.build_items(dem_b, horizon)

        pa = ScenarioParams(
            name=st.session_state.get("wf_a_name", "Kịch bản A"),
            budget=float(a_budget),
            cost_delta=a_cost / 100.0,
            price_delta=a_price / 100.0,
            demand_delta=a_dem / 100.0,
            risk_level=a_risk,
        )
        pb = ScenarioParams(
            name=st.session_state.get("wf_b_name", "Kịch bản B"),
            budget=float(b_budget),
            cost_delta=b_cost / 100.0,
            price_delta=b_price / 100.0,
            demand_delta=b_dem / 100.0,
            risk_level=b_risk,
        )

        comp = compare_scenarios(items_a, pa, items_b, pb, solver_mode=wf_solver)
        ra, rb = comp["result_a"], comp["result_b"]

        if not (ra.valid and rb.valid):
            errs = ra.errors + rb.errors
            notice_strip(
                "<strong>Kiểm tra lại đầu vào:</strong><br>" + "<br>".join(f"• {e}" for e in errs),
                tone="danger",
            )
            return

        all_neg = [("Kịch bản A", x) for x in ra.negative_margin_alerts] + [("Kịch bản B", x) for x in rb.negative_margin_alerts]
        if all_neg:
            lines = []
            for lbl, a in all_neg:
                if a["bought_qty"] > 0:
                    decision = "Vẫn nhập dù biên lãi âm" if a["unit_profit"] < 0 else "Vẫn nhập dù không có lãi"
                else:
                    decision = "Đã chặn nhập" if wf_solver != "greedy" else "Không nhập trong kết quả"
                lines.append(
                    f"{status_badge(decision, 'danger')} &nbsp;<strong>{lbl}</strong> · <code>{html.escape(a['sku'])}</code> "
                    f"· Giá bán {fmt_vnd(a['adj_price'])} · Giá nhập {fmt_vnd(a['adj_cost'])} "
                    f"· Lãi gộp {fmt_vnd(a['unit_profit'], signed=True)}/đv · SL nhập {fmt_int(a['bought_qty'])}"
                )
            notice_strip("<br>".join(lines), tone="danger")

        mip_b = rb if wf_solver == "mip" else solve_ortools_mip(items_b, pb)
        safe_b = rb if wf_solver == "greedy_safe" else solve_greedy_safe(items_b, pb)
        grd_b = rb if wf_solver == "greedy" else solve_greedy_v1(items_b, pb)
        diff_mip_safe = mip_b.kpis["gross_profit"] - safe_b.kpis["gross_profit"]
        diff_guard = safe_b.kpis["gross_profit"] - grd_b.kpis["gross_profit"]
        if abs(diff_mip_safe) > 1.0 or diff_guard > 1.0:
            bench_parts = [
                f"{status_badge(f'OR-Tools · {mip_b.solver_status}', 'ok' if mip_b.solver_status == 'OPTIMAL' else 'warn')} &nbsp;<strong>Đối chiếu tách bạch trên Kịch bản B:</strong>"
            ]
            if diff_mip_safe > 1.0:
                bench_parts.append(
                    f"Thuần túy <strong>OR-Tools MIP</strong> đạt {fmt_vnd(mip_b.kpis['gross_profit'])} vs <strong>Safe Greedy (cùng chặn lỗ)</strong> {fmt_vnd(safe_b.kpis['gross_profit'])} (<strong>{fmt_vnd(diff_mip_safe, signed=True)}</strong>)."
                )
            elif abs(diff_mip_safe) <= 1.0:
                bench_parts.append(
                    f"<strong>OR-Tools MIP</strong> và <strong>Safe Greedy (cùng chặn lỗ)</strong> cùng đạt lãi gộp mô phỏng <strong>{fmt_vnd(mip_b.kpis['gross_profit'])}</strong>."
                )
            else:
                bench_parts.append(
                    f"Lãi gộp từ nghiệm OR-Tools đang thấp hơn Safe Greedy <strong>{fmt_vnd(abs(diff_mip_safe))}</strong>."
                )
            if diff_guard > 1.0:
                bench_parts.append(
                    f"Riêng <strong>quy tắc chặn biên lãi âm</strong> ngăn ngừa thất thoát <strong>{fmt_vnd(diff_guard, signed=True)}</strong> so với Greedy Vòng 1 ({fmt_vnd(grd_b.kpis['gross_profit'])})."
                )
            notice_strip(" ".join(bench_parts), tone="accent")

        # Dual compact Budget Meters side by side (A vs B)
        m_a, m_b = st.columns(2, gap="medium")
        with m_a:
            render_budget_meter(
                "Phân bổ vốn · Kịch bản A",
                ra.kpis["purchase_cost"],
                ra.kpis["budget"],
                ra.kpis["budget_compliant"],
            )
        with m_b:
            render_budget_meter(
                "Phân bổ vốn · Kịch bản B",
                rb.kpis["purchase_cost"],
                rb.kpis["budget"],
                rb.kpis["budget_compliant"],
            )

        # Asymmetric [1.8, 1.0] comparison section: zero horizontal table clipping
        res_c1, res_c2 = st.columns([1.8, 1.0], gap="medium")
        with res_c1:
            with st.container(border=True):
                st.markdown('<div class="rp-chart-title" style="margin-bottom:8px;">So sánh chỉ tiêu kinh doanh</div>', unsafe_allow_html=True)
                kdf = comp["kpi_comparison_df"].copy()

                def _fmt_cell(val, ftype):
                    if ftype == "money":
                        return fmt_vnd(val)
                    if ftype == "pct":
                        return fmt_pct(val, 2)
                    return fmt_int(val)

                def _fmt_delta(val, ftype):
                    if ftype == "money":
                        return fmt_vnd(val, signed=True)
                    if ftype == "pct":
                        sign = "+" if val > 0 else ""
                        return f"{sign}{fmt_num(val, 2)} điểm %"
                    sign = "+" if val > 0 else ""
                    return f"{sign}{fmt_int(val)}"

                kdf_show = pd.DataFrame({
                    "Chỉ tiêu": kdf["Chỉ tiêu"].str.replace(" (VND)", "", regex=False),
                    "Kịch bản A": [_fmt_cell(v, f) for v, f in zip(kdf["Kịch bản A"], kdf["fmt"])],
                    "Kịch bản B": [_fmt_cell(v, f) for v, f in zip(kdf["Kịch bản B"], kdf["fmt"])],
                    "Chênh lệch B − A": [_fmt_delta(v, f) for v, f in zip(kdf["Chênh lệch (B - A)"], kdf["fmt"])],
                })
                st.dataframe(kdf_show, width="stretch", hide_index=True, height=388)

        with res_c2:
            with st.container(border=True):
                st.markdown('<div class="rp-chart-title" style="margin-bottom:4px;">Đối chiếu tài chính (triệu đ)</div>', unsafe_allow_html=True)
                cats = ["Vốn mua", "Doanh thu", "Lãi gộp"]
                vals_a = [ra.kpis["purchase_cost"] / 1e6, ra.kpis["revenue"] / 1e6, ra.kpis["gross_profit"] / 1e6]
                vals_b = [rb.kpis["purchase_cost"] / 1e6, rb.kpis["revenue"] / 1e6, rb.kpis["gross_profit"] / 1e6]
                max_y = max(vals_a + vals_b + [1.0]) * 1.24
                min_y = min(vals_a + vals_b + [0.0]) * 1.16
                fig_ab = go.Figure(
                    data=[
                        go.Bar(
                            name="Kịch bản A",
                            x=cats,
                            y=vals_a,
                            marker_color=STONE_ALT,
                            marker_cornerradius=6,
                            text=[fmt_num(v, 1) for v in vals_a],
                            textposition="outside",
                            textfont=dict(family=FONT_MONO, size=10.5, color=INK_2),
                        ),
                        go.Bar(
                            name="Kịch bản B",
                            x=cats,
                            y=vals_b,
                            marker_color=ACCENT,
                            marker_cornerradius=6,
                            text=[fmt_num(v, 1) for v in vals_b],
                            textposition="outside",
                            textfont=dict(family=FONT_MONO, size=10.5, color=ACCENT_DARK),
                        ),
                    ]
                )
                fig_ab.update_traces(cliponaxis=False)
                fig_ab.update_layout(
                    template="plotly_white",
                    font=dict(family=FONT_SANS, color=INK, size=12),
                    barmode="group",
                    bargap=0.30,
                    bargroupgap=0.14,
                    height=388,
                    margin=dict(l=8, r=20, t=40, b=8),
                    paper_bgcolor=SURFACE,
                    plot_bgcolor=SURFACE,
                    xaxis=dict(tickfont=dict(color=INK, size=12)),
                    yaxis=dict(
                        title="Triệu đ",
                        gridcolor=GRID_COLOR,
                        range=[min_y, max_y],
                        tickfont=dict(family=FONT_MONO, color=INK_MUTED, size=11),
                        title_font=dict(color=INK_MUTED, size=11),
                    ),
                    legend=dict(orientation="h", yanchor="bottom", y=1.04, xanchor="right", x=1, font=dict(color=INK_2, size=12)),
                )
                st.plotly_chart(fig_ab, width="stretch")

        st.markdown("<div style='height:12px'></div>", unsafe_allow_html=True)
        with st.expander("Chi tiết thay đổi số lượng nhập theo từng mã hàng (A vs B)"):
            st.dataframe(comp["sku_comparison_df"], width="stretch", hide_index=True)

        applied = st.session_state.get("rp_input_applied") if review else None
        wf_payload = build_audit_payload(
            data_sha256=dataset.data_sha256,
            config_meta={
                "scope": selected_scope, "demand_source": wf_dem_src, "solver": wf_solver, "merge_case": merge_case,
                "period": fc_res.target_period, "planning_horizon": horizon, "planning_label": horizon_labels[horizon],
                "sales_through": dataset.sales_coverage_end or stats["date_max"], "branch": review.branch if review else None,
                "new_order_arrival_dates": purchase.order_arrivals,
                "stock_snapshot_date": purchase.stock_date,
                "stock_status": st.session_state.get("rp_stock_status", "unknown"),
                "stock_snapshot_matches": purchase.snapshot_matches(horizon),
                "stock_known_skus": sorted(purchase.known_stock),
                "quote_source_file": applied["terms"].name if applied and applied["terms"] else None,
                "supplier_terms_skus": sorted(purchase.buying_terms),
                "incoming_arrival_dates": {
                    item.sku: review.matched_stock[item.sku]["arrival"]
                    for item in items_a if item.incoming_stock and review
                },
            },
            results={"scenario_a": ra, "scenario_b": rb},
        )
        wf_payload["comparison"] = {
            "kpis": comp["kpi_comparison_df"].to_dict(orient="records"),
            "per_sku": comp["sku_comparison_df"].to_dict(orient="records"),
        }
        revision_data = {key: value for key, value in wf_payload.items() if key != "timestamp_utc"}
        wf_payload["config"]["comparison_revision"] = sha256(
            json.dumps(revision_data, sort_keys=True, ensure_ascii=False).encode("utf-8"),
        ).hexdigest()[:12]
        if st.button("Chuẩn bị file so sánh", type="primary", key="wf_prepare_export"):
            open_scenario_export(wf_payload)

    render_whatif_sandbox()


# ===========================================================================
# SCREEN 5: CỐ VẤN AI COPILOT (Hybrid LLM Brain + Live OR-Tools Execution)
# ===========================================================================
elif active_view == VIEWS[4]:
    page_header(
        "Cố vấn chiến lược AI Copilot",
        f"Dự báo {_period_month_label(fc_res.target_period)}",
        f"Phạm vi: {scope_labels[selected_scope]}",
    )

    if "rp_llm_config" not in st.session_state:
        st.session_state["rp_llm_config"] = LLMConfig.from_env()
    if "rp_copilot_messages" not in st.session_state:
        st.session_state["rp_copilot_messages"] = []

    cur_llm: LLMConfig = st.session_state["rp_llm_config"]

    with st.expander("Cấu hình LLM tùy chọn", expanded=False):
        st.caption("Copilot tính kết quả cục bộ. Sau mỗi câu trả lời, bạn có thể xem trước nội dung và yêu cầu LLM diễn giải thêm.")
        prov_options = ["openai_compatible", "gemini"]
        prov_labels = {
            "openai_compatible": "Chuẩn OpenAI-Compatible (OpenRouter / Groq / OpenAI / Claude Proxy / Ollama)",
            "gemini": "Google Gemini API (Google AI Studio)",
        }
        c_p1, c_p2 = st.columns([1.4, 1.0], gap="medium")
        with c_p1:
            sel_prov = st.radio(
                "Giao thức kết nối API",
                prov_options,
                index=0 if cur_llm.provider != "gemini" else 1,
                format_func=lambda k: prov_labels[k],
                key="ui_llm_provider",
            )
        with c_p2:
            allow_local = st.checkbox(
                "Cho phép gọi Localhost không cần API Key (Ollama / LM Studio)",
                value=cur_llm.allow_empty_key_for_local,
                key="ui_llm_allow_local",
                help="Bật khi bạn tự host model tại http://localhost:11434/v1 hoặc http://127.0.0.1:1234/v1",
            )
            mask_cost_cloud = st.checkbox(
                "Ẩn đơn giá vốn & giá trị tuyệt đối (VND) khi gọi Cloud API",
                value=cur_llm.mask_cost_for_cloud_llm,
                key="ui_llm_mask_cost",
                help="Bản xem trước sẽ ẩn các cột tiền trong bảng SKU và lọc số tiền VND, email, số điện thoại theo mẫu trong văn bản.",
            )
        default_url = (
            "https://generativelanguage.googleapis.com/v1beta"
            if sel_prov == "gemini" and "openai.com" in cur_llm.base_url
            else (
                "https://api.openai.com/v1"
                if sel_prov == "openai_compatible" and "googleapis.com" in cur_llm.base_url
                else cur_llm.base_url
            )
        )
        default_model = (
            "gemini-2.5-flash"
            if sel_prov == "gemini" and cur_llm.model in ("gpt-4o-mini", "")
            else cur_llm.model
        )

        u_c1, u_c2, u_c3 = st.columns([1.4, 0.9, 1.1], gap="medium")
        with u_c1:
            in_base_url = st.text_input(
                "Link API (Base URL)",
                value=default_url,
                placeholder="https://api.openai.com/v1 hoặc http://localhost:11434/v1",
                key="ui_llm_base_url",
            )
        with u_c2:
            in_model = st.text_input(
                "Tên Model",
                value=default_model,
                placeholder="gemini-2.5-flash / gpt-4o-mini / qwen2.5:7b",
                key="ui_llm_model",
            )
        with u_c3:
            in_api_key = st.text_input(
                "API Key",
                type="password",
                placeholder="Để trống để dùng khóa đã lưu cho URL này",
                key="ui_llm_api_key",
            )

        base_url = in_base_url.strip()
        reuse_key = sel_prov == cur_llm.provider and base_url == cur_llm.base_url
        candidate_cfg = LLMConfig(
            provider=sel_prov,
            base_url=base_url,
            api_key=in_api_key.strip() or (cur_llm.api_key if reuse_key else ""),
            model=in_model.strip(),
            allow_empty_key_for_local=allow_local,
            mask_cost_for_cloud_llm=mask_cost_cloud,
        )
        save_col, test_col, reset_col = st.columns(3)
        if save_col.button("Lưu cấu hình LLM", type="primary", width="stretch", key="btn_save_llm"):
            st.session_state["rp_llm_config"] = candidate_cfg
            st.toast("Đã lưu cấu hình LLM")
            st.rerun()

        if test_col.button("Gửi yêu cầu thử kết nối", width="stretch", key="btn_test_llm",
                           help="Gửi API key và câu hỏi kiểm tra cố định đến URL đang nhập."):
            with st.spinner("Đang kiểm tra kết nối LLM…"):
                ok_conn, msg_conn = test_llm_connection(replace(candidate_cfg, cloud_consent_granted=True))
            if ok_conn:
                st.success(msg_conn)
            else:
                st.warning(msg_conn)

        def reset_llm_config():
            st.session_state["rp_llm_config"] = LLMConfig()
            for key in ("provider", "allow_local", "mask_cost", "base_url", "model", "api_key"):
                st.session_state.pop(f"ui_llm_{key}", None)

        reset_col.button("Xóa cấu hình LLM", width="stretch", key="btn_reset_llm", on_click=reset_llm_config)

    purchase, review, _ = purchase_context_from_session(sku_df, active_skus, dataset, fc_res, stats["date_max"])
    reference = st.session_state.get("rp_reference_plan")
    if not reference or reference["context"] != ctx_signature or reference["period"] != fc_res.target_period:
        reference = None
    horizon = reference["horizon"] if reference else purchase.default_horizon
    budget = reference["budget"] if reference else 75_000_000
    horizon_label = purchase_horizon_options(fc_res)[horizon]
    local_config = LLMConfig()
    purchase_options = dict(purchase_context=purchase, horizon=horizon, reference_plan=reference)
    branch = review.branch if review else None
    if review is None and len(dataset.branches) == 1:
        branch = next(iter(dataset.branches))
    provenance = {
        "branch": branch or "Chưa xác nhận",
        "stock_date": purchase.stock_date or "Chưa khai báo",
        "period": fc_res.target_period,
        "sales_through": dataset.sales_coverage_end or stats["date_max"],
        "scope": scope_labels[selected_scope],
        "horizon": horizon_label,
        "known_stock": len(purchase.known_stock),
        "scope_size": len(active_skus),
        "matched_terms": len(purchase.buying_terms),
        "dated_inbound": len(purchase.inbound) if purchase.snapshot_matches(horizon) else 0,
        "late_order_count": len(purchase.late_order_skus),
        "snapshot_matches": purchase.snapshot_matches(horizon),
        "reference": "Kế hoạch nhập hàng" if reference else "Thiết lập mặc định",
        "data_revision": dataset.data_sha256[:12],
    }
    copilot_context_key = sha256(repr((
        ctx_signature, bundle["trained_at"], provenance, reference, sorted(purchase.stock_map.items()),
        sorted(purchase.buying_terms.items()), sorted(purchase.inbound.items()), sorted(purchase.order_arrivals.items()),
    )).encode()).hexdigest()
    provenance["planning_revision"] = copilot_context_key[:12]
    source_labels = {"ai": "Dự báo AI", "baseline_v1": "Trung bình 3 tháng"}
    risk_labels = {"conservative": "Thấp", "expected": "Trung tâm", "optimistic": "Cao"}
    st.caption(f"Tham chiếu {provenance['reference'].lower()} · {horizon_label} · Ngân sách {fmt_vnd(budget)}")
    if not purchase.snapshot_matches(horizon) or len(purchase.known_stock) < len(active_skus):
        st.info("Kết quả nhập hàng dùng để mô phỏng. Mở Căn cứ trả lời để xem ngày chốt và độ đầy đủ của tồn kho.")

    def render_copilot_basis(turn):
        basis = turn.provenance
        if not basis:
            return
        with st.expander("Căn cứ trả lời"):
            st.text(f"Chi nhánh: {basis['branch']} · Chốt tồn: {basis['stock_date']} · Kỳ dự báo: {basis['period']}")
            st.text(f"Bán hàng đến: {basis['sales_through']} · Phạm vi: {basis['scope']}")
            st.text(f"Bản dữ liệu: {basis['data_revision']} · Bản căn cứ: {basis.get('planning_revision', '—')}")
            if turn.simulation_card is None:
                return
            ep = turn.extracted_params
            st.text(f"{basis['horizon']} · Ngân sách: {fmt_vnd(ep['budget'])} · Tham chiếu: {basis['reference']}")
            st.text(f"{source_labels[ep['demand_source']]} · Kịch bản {risk_labels[ep['risk_level']]}")
            st.text(
                f"Giá nhập {fmt_pct(ep['cost_delta'] * 100, 1, signed=True)} · "
                f"Giá bán {fmt_pct(ep['price_delta'] * 100, 1, signed=True)} · "
                f"Nhu cầu {fmt_pct(ep['demand_delta'] * 100, 1, signed=True)}"
            )
            st.text(
                f"Tồn có số liệu: {basis['known_stock']}/{basis['scope_size']} mã · "
                f"Có điều kiện mua: {basis['matched_terms']}/{basis['scope_size']} mã · "
                f"Hàng về kịp kỳ: {basis['dated_inbound']} mã"
            )
            if basis["known_stock"] < basis["scope_size"]:
                st.warning("Mã thiếu số tồn được tạm tính tồn bằng 0 trong mô phỏng.")
            if basis["matched_terms"] < basis["scope_size"]:
                st.caption("Mã thiếu điều kiện mua dùng giá vốn tham chiếu.")
            if not basis["snapshot_matches"]:
                st.warning("Ngày chốt tồn lệch kỳ lập kế hoạch. Kết quả chỉ dùng để mô phỏng.")
            if basis.get("late_order_count"):
                st.caption(f"{basis['late_order_count']} mã đặt mới về sau kỳ đã được chặn nhập.")

    def render_copilot_narration(turn, key):
        if turn.error_notice:
            st.warning(turn.error_notice)
        if turn.llm_markdown:
            st.markdown("**Diễn giải từ LLM**")
            st.text(turn.llm_markdown)
        allowed_config = replace(cur_llm, cloud_consent_granted=True)
        if not allowed_config.is_configured:
            return turn
        prompts = copilot_llm_prompts(turn, allowed_config)
        if prompts is None:
            return turn
        with st.expander("Xem trước và yêu cầu LLM diễn giải"):
            destination = "LLM trên máy này" if allowed_config.is_local_endpoint else "Cloud API"
            st.text(f"Đích gửi: {destination} · {allowed_config.base_url} · {allowed_config.model}")
            st.caption("Nội dung bên dưới sẽ được gửi cùng thông tin xác thực đã cấu hình.")
            st.code("\n\n".join(prompts), language=None, wrap_lines=True, height=240)
            request_key = sha256(repr((allowed_config, prompts)).encode()).hexdigest()[:16]
            if st.button(f"Đồng ý gửi nội dung đến {destination}", key=f"copilot_send_{key}_{request_key}"):
                with st.spinner("Đang nhận diễn giải từ LLM…"):
                    return narrate_copilot_turn(turn, allowed_config)
        return turn

    if st.session_state.get("rp_copilot_brief_context") != copilot_context_key:
        st.session_state.pop("rp_copilot_brief", None)
        st.session_state["rp_copilot_brief_context"] = copilot_context_key
    if "rp_copilot_brief" not in st.session_state:
        with st.spinner("Đang tổng hợp nhận định chiến lược…"):
            brief = build_executive_brief(
                stats, fc_res, sku_df, active_skus, purchase.stock_map, scope_labels[selected_scope],
                llm_config=local_config, ref_budget=budget, **purchase_options,
            )
            st.session_state["rp_copilot_brief"] = replace(brief, provenance=provenance)
    brief_res = st.session_state["rp_copilot_brief"]

    with st.container(border=True):
        br_c1, br_c2 = st.columns([3.2, 1.0])
        with br_c1:
            html_block(
                f"""
                <div class="rp-chart-hdr" style="margin-bottom:4px;">
                    <div>
                        <div class="rp-chart-title">Nhận định chiến lược &amp; Khuyến nghị hành động</div>
                        <div class="rp-chart-sub">Tổng hợp tự động 3 tầng: Kiểm toán dữ liệu → Dự báo nhu cầu AI → Tối ưu vốn OR-Tools MIP</div>
                    </div>
                    {status_badge(brief_res.provider_label, "accent")}
                </div>
                """
            )
        with br_c2:
            if st.button("Phân tích lại tổng thể", width="stretch", key="btn_refresh_brief"):
                st.session_state.pop("rp_copilot_brief", None)
                st.rerun()

        st.markdown(brief_res.answer_markdown)
        render_copilot_basis(brief_res)
        narrated = render_copilot_narration(brief_res, "brief")
        if narrated is not brief_res:
            st.session_state["rp_copilot_brief"] = narrated
            st.rerun()

    st.markdown("<div style='height:16px'></div>", unsafe_allow_html=True)

    # 2) Interactive Vietnamese What-If & Advisory Chat
    def _render_simulation_card_ui(sim_card) -> None:
        mip = sim_card.mip_result
        safe_grd = sim_card.safe_greedy_result
        grd = sim_card.greedy_result
        k = mip.kpis
        gain_vs_safe = k["gross_profit"] - safe_grd.kpis["gross_profit"]
        guard_gain = safe_grd.kpis["gross_profit"] - grd.kpis["gross_profit"]

        if mip.negative_margin_alerts:
            alert_lines = [
                f"<code>{html.escape(str(a['sku']))}</code> (Giá bán {fmt_vnd(a['adj_price'])} &lt; Giá vốn {fmt_vnd(a['adj_cost'])}, lỗ {fmt_vnd(a['unit_profit'])}/đv → SL nhập = 0)"
                for a in mip.negative_margin_alerts
            ]
            notice_strip(
                f"{status_badge('Chặn lỗ tự động', 'danger')} &nbsp;<strong>OR-Tools MIP đã khóa nhập mặt hàng biên lãi âm:</strong> "
                + "; ".join(alert_lines),
                tone="danger",
            )

        note_parts = []
        if gain_vs_safe > 1.0:
            note_parts.append(
                f"Đối chiếu công bằng với <strong>Safe Greedy (cùng chặn lỗ)</strong> trên vốn {fmt_vnd(k['budget'])}: "
                f"<strong>OR-Tools MIP ({mip.solver_status})</strong> đạt lãi gộp mô phỏng <strong>{fmt_vnd(k['gross_profit'])}</strong> "
                f"(<strong>{fmt_vnd(gain_vs_safe, signed=True)}</strong>) và giảm tiền dư từ {fmt_vnd(safe_grd.kpis['budget_remaining'])} xuống <strong>{fmt_vnd(k['budget_remaining'])}</strong>."
            )
        if guard_gain > 1.0:
            note_parts.append(
                f"Riêng quy tắc chặn lỗ tránh được khoảng <strong>{fmt_vnd(guard_gain, signed=True)}</strong> lãi gộp âm so với Greedy V1."
            )

        render_budget_meter(
            title=f"Phân bổ vốn mô phỏng · Ngân sách {fmt_vnd(k['budget'])} · {mip.solver_status}",
            spent=k["purchase_cost"],
            budget=k["budget"],
            compliant=k["budget_compliant"],
            note_html=" ".join(note_parts),
        )

        safe_map = dict(zip(safe_grd.plan_df["sku"], safe_grd.plan_df["buy_qty"].astype(int)))
        sim_tbl = pd.DataFrame({
            "Mã SKU": mip.plan_df["sku"],
            "Đề xuất MIP": mip.plan_df["buy_qty"].astype(int),
            "Vốn nhập": mip.plan_df["purchase_cost"].apply(fmt_vnd),
            "Tên sản phẩm": mip.plan_df["product_name"],
            "Lượng bán dự kiến": mip.plan_df["demand"].astype(int),
            "Giá nhập": mip.plan_df["adj_cost"].apply(fmt_vnd),
            "Giá bán": mip.plan_df["adj_price"].apply(fmt_vnd),
            "Safe Greedy": [int(safe_map.get(s, 0)) for s in mip.plan_df["sku"]],
            "Lãi gộp mô phỏng": mip.plan_df["gross_profit"].apply(fmt_vnd),
        })
        st.dataframe(
            sim_tbl, width="stretch", hide_index=True,
            column_config={"Tên sản phẩm": st.column_config.TextColumn(width="medium")},
        )

    with st.container(border=True):
        ch_c1, ch_c2 = st.columns([3.3, 0.9])
        with ch_c1:
            html_block(
                """
                <div class="rp-chart-hdr" style="margin-bottom:6px;">
                    <div>
                        <div class="rp-chart-title">Hỏi–Đáp &amp; Điều khiển Mô phỏng OR-Tools bằng Tiếng Việt</div>
                        <div class="rp-chart-sub">Ra lệnh giả định ngân sách, biến động giá vốn/giá bán/nhu cầu bằng câu tiếng Việt tự nhiên để chạy bộ giải tối ưu</div>
                    </div>
                </div>
                """
            )
        with ch_c2:
            if st.button("Xóa lịch sử hỏi đáp", width="stretch", key="btn_clear_copilot_chat"):
                st.session_state["rp_copilot_messages"] = []
                st.session_state.pop("rp_copilot_draft", None)
                st.rerun()

        preset_questions = [
            "Nếu ngân sách giảm còn 55 triệu và giá nhập tăng 5% thì nên nhập những mã nào?",
            "Kịch bản sốc giá cứu lỗ: vốn 90 triệu nhưng giá vốn tăng 5%, giá bán giảm 5%, nhu cầu tăng 20% thì mã nào bị chặn lỗ?",
            "Với ngân sách 75 triệu theo Dự báo AI kỳ tới, nên ưu tiên phân bổ vốn vào mã nào để tối đa lãi gộp?",
            "Chẩn đoán các giao dịch bán dưới giá vốn và các dòng ngoại lệ cần kiểm tra ngay trong dữ liệu",
        ]
        pq_col1, pq_col2 = st.columns(2, gap="small")
        triggered_q: str | None = None
        for idx, q_text in enumerate(preset_questions):
            target_col = pq_col1 if idx % 2 == 0 else pq_col2
            if target_col.button(q_text, width="stretch", key=f"btn_copilot_q_{idx}"):
                triggered_q = q_text

        user_typed_q = st.chat_input(
            "Nhập câu hỏi hoặc kịch bản giả định bằng tiếng Việt (VD: Nếu vốn còn 60 triệu, giá nhập tăng 4%, nhu cầu tăng 15% thì nhập gì?)..."
        )
        active_question = triggered_q or user_typed_q

        def process_copilot_question(question, overrides=None):
            turn = answer_copilot_question(
                question, stats, anomalies, fc_res, sku_df, active_skus, purchase.stock_map,
                llm_config=local_config, default_budget=budget, override_params=overrides, **purchase_options,
            )
            return replace(turn, provenance=provenance)

        if active_question:
            with st.spinner("Đang phân tích câu hỏi…"):
                turn = process_copilot_question(active_question)
            if turn.intent == "whatif_simulation" and turn.extracted_params["needs_confirmation"]:
                st.session_state["rp_copilot_draft"] = (turn, copilot_context_key)
            else:
                st.session_state.pop("rp_copilot_draft", None)
                st.session_state["rp_copilot_messages"].append(turn)

        draft = st.session_state.get("rp_copilot_draft")
        if draft and draft[1] != copilot_context_key:
            st.session_state.pop("rp_copilot_draft")
            st.info("Dữ liệu hoặc thiết lập kế hoạch đã đổi. Hãy gửi lại câu hỏi để cập nhật bản nháp.")
            draft = None
        if draft:
            pending = draft[0]
            ep = pending.extracted_params
            st.text(pending.question)
            st.warning(pending.answer_markdown)
            draft_key = sha256(repr((pending.question, copilot_context_key)).encode()).hexdigest()[:16]
            with st.form(f"copilot_parameters_{draft_key}"):
                st.markdown("**Xác nhận tham số mô phỏng**")
                p1, p2 = st.columns(2)
                with p1:
                    edited_budget = st.number_input("Ngân sách (đ)", min_value=0.0, value=ep["budget"], step=1_000_000.0, format="%.0f")
                    edited_cost = st.number_input("Thay đổi giá nhập (%)", value=round(ep["cost_delta"] * 100, 8), step=1.0)
                    edited_price = st.number_input("Thay đổi giá bán (%)", value=round(ep["price_delta"] * 100, 8), step=1.0)
                with p2:
                    edited_demand = st.number_input("Thay đổi nhu cầu (%)", value=round(ep["demand_delta"] * 100, 8), step=1.0)
                    edited_source = st.selectbox("Nguồn dự báo", list(source_labels), index=list(source_labels).index(ep["demand_source"]), format_func=source_labels.get)
                    edited_risk = st.selectbox("Kịch bản lượng bán", list(risk_labels), index=list(risk_labels).index(ep["risk_level"]), format_func=risk_labels.get)
                run_col, cancel_col = st.columns(2)
                confirm = run_col.form_submit_button("Xác nhận và chạy mô phỏng", type="primary")
                cancel = cancel_col.form_submit_button("Hủy bản nháp")
            if cancel:
                st.session_state.pop("rp_copilot_draft", None)
                st.rerun()
            if confirm:
                if edited_cost <= -100 or edited_price < -100 or edited_demand < -100:
                    st.error("Giá nhập phải giảm dưới 100%. Giá bán và nhu cầu được giảm tối đa 100%.")
                else:
                    overrides = dict(
                        budget=edited_budget, cost_delta=edited_cost / 100, price_delta=edited_price / 100,
                        demand_delta=edited_demand / 100, demand_source=edited_source, risk_level=edited_risk,
                    )
                    with st.spinner("Đang chạy mô phỏng đã xác nhận…"):
                        turn = process_copilot_question(pending.question, overrides)
                    st.session_state["rp_copilot_messages"].append(turn)
                    st.session_state.pop("rp_copilot_draft", None)
                    st.rerun()

        messages: list = st.session_state.get("rp_copilot_messages", [])
        if not messages and not draft:
            st.caption("Chọn một câu hỏi tình huống phía trên hoặc gõ câu hỏi tiếng Việt vào ô chat bên dưới để bắt đầu.")
        else:
            for idx, turn in reversed(list(enumerate(messages))):
                with st.container(border=True):
                    safe_q_html = html.escape(str(turn.question))
                    html_block(
                        f"""
                        <div class="rp-chart-hdr" style="margin-bottom:6px;">
                            <div class="rp-chart-title">Câu hỏi: {safe_q_html}</div>
                            {status_badge(turn.provider_label, "accent")}
                        </div>
                        """
                    )
                    st.markdown(turn.answer_markdown)
                    if turn.simulation_card is not None and turn.simulation_card.mip_result.valid:
                        st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
                        _render_simulation_card_ui(turn.simulation_card)
                    render_copilot_basis(turn)
                    narrated = render_copilot_narration(turn, f"chat_{idx}")
                    if narrated is not turn:
                        messages[idx] = narrated
                        st.rerun()
