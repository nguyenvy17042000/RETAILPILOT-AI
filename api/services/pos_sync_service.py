"""Single-branch automated POS API connector (KiotViet & Sapo) with authenticated credential encryption."""
from __future__ import annotations

import base64
from datetime import date, timedelta
import hashlib
import hmac
import io
import json
import logging
import math
import re
import secrets
import time
from typing import Any, Callable
import urllib.error
import urllib.parse
import urllib.request

import openpyxl

from api.config import Settings

logger = logging.getLogger("retailpilot.pos_sync")

KIOTVIET_TOKEN_URL = "https://id.kiotviet.vn/connect/token"
KIOTVIET_API_BASE = "https://public.kiotapi.com"
KIOTVIET_PAGE_SIZE = 100
KIOTVIET_MAX_PAGES = 50  # Up to 5,000 products or 5,000 invoices per monthly slice
KIOTVIET_INITIAL_BACKFILL_DAYS = 365  # 12 full months -> unlocks full Walk-forward ML (>= 6 complete months)
KIOTVIET_INCREMENTAL_LOOKBACK_DAYS = 14  # Fast nightly overlap catching new & recently cancelled invoices
KIOTVIET_WINDOW_CHUNK_DAYS = 31  # Monthly slice per query to stay fast and avoid API timeouts
POS_MAX_HISTORY_DAYS = 730  # Keep up to 24 months of rolling history during incremental merges
KIOTVIET_DEFAULT_LOOKBACK_DAYS = KIOTVIET_INITIAL_BACKFILL_DAYS
KIOTVIET_CANCELLED_INVOICE_STATUSES = {2, 5}  # 2 = Đã hủy, 5 = Không giao được
KIOTVIET_OPEN_PO_STATUSES = {0, 1}  # 0 = Phiếu tạm, 1 = Đang xử lý / Chờ giao hàng
SAPO_PAGE_SIZE = 100
SAPO_MAX_PAGES = 20
DEFAULT_SUPPLIER_NAME = "Nhà cung cấp chung"


def _derive_keys(settings: Settings) -> tuple[bytes, bytes]:
    raw_secret = (settings.credential_encryption_key or settings.jwt_secret or "rp-key").encode("utf-8")
    enc_key = hashlib.pbkdf2_hmac("sha256", raw_secret, b"retailpilot-pos-enc-v1", 100_000, dklen=32)
    mac_key = hashlib.pbkdf2_hmac("sha256", raw_secret, b"retailpilot-pos-mac-v1", 100_000, dklen=32)
    return enc_key, mac_key


def _keystream(enc_key: bytes, nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        block = hashlib.sha256(enc_key + nonce + counter.to_bytes(4, "big")).digest()
        out.extend(block)
        counter += 1
    return bytes(out[:length])


def encrypt_credentials(creds: dict[str, str], settings: Settings) -> str:
    """Encrypt POS client credentials with authenticated Encrypt-then-MAC (pure stdlib)."""
    enc_key, mac_key = _derive_keys(settings)
    plaintext = json.dumps(creds, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    nonce = secrets.token_bytes(16)
    stream = _keystream(enc_key, nonce, len(plaintext))
    ciphertext = bytes(a ^ b for a, b in zip(plaintext, stream))
    tag = hmac.new(mac_key, nonce + ciphertext, hashlib.sha256).digest()
    blob = base64.urlsafe_b64encode(nonce + tag + ciphertext).decode("ascii")
    return f"v1:{blob}"


def decrypt_credentials(encrypted: str, settings: Settings) -> dict[str, str]:
    """Verify MAC and decrypt stored POS credentials."""
    if not encrypted or not encrypted.startswith("v1:"):
        return {}
    try:
        raw = base64.urlsafe_b64decode(encrypted[3:].encode("ascii"))
    except Exception:
        return {}
    if len(raw) < 48:
        return {}
    nonce, tag, ciphertext = raw[:16], raw[16:48], raw[48:]
    enc_key, mac_key = _derive_keys(settings)
    expected_tag = hmac.new(mac_key, nonce + ciphertext, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected_tag):
        return {}
    stream = _keystream(enc_key, nonce, len(ciphertext))
    plaintext = bytes(a ^ b for a, b in zip(ciphertext, stream))
    try:
        parsed = json.loads(plaintext.decode("utf-8"))
        return {str(k): str(v) for k, v in parsed.items()} if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def mask_credential_hint(creds: dict[str, str]) -> str:
    cid = (creds.get("client_id") or "").strip()
    if not cid:
        return ""
    if len(cid) <= 4:
        return "****"
    return f"{cid[:2]}***{cid[-4:]}"


def _build_xlsx_bytes(sheet_name: str, headers: list[str], rows: list[list[Any]]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet_name
    ws.append(headers)
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _generate_local_test_pos_bundle(
    provider: str,
    retailer_name: str,
) -> tuple[tuple[str, bytes], tuple[str, bytes], tuple[str, bytes]]:
    """Build a realistic single-branch grocery Excel bundle for local POS sync & demo mode.

    Starts cleanly on the 1st of the month 7 months prior to today (~7.5 months total) with
    12 everyday Vietnamese grocery SKUs exhibiting genuine growth momentum, weekend/payday
    rhythms, and realistic stock health (urgent low-stock, healthy, and overstock items) so
    Walk-forward ML genuinely outperforms the flat 3-month average on trending items.
    """
    today = date.today()
    start_year, start_month = today.year, today.month - 7
    while start_month <= 0:
        start_month += 12
        start_year -= 1
    start_dt = date(start_year, start_month, 1)
    total_days = (today - start_dt).days

    # (sku, name, unit, cost, price, stock, pack, moq, supplier, lead, base_daily, monthly_growth, seasonal_amp, phase)
    skus = [
        ("POS-MI01", "Mì Hảo Hảo tôm chua cay (thùng 30 gói)", "Thùng", 96_000, 118_000, 6, 1, 2, "NPP Ánh Dương", 1, 1.75, 0.065, 0.04, 0.0),
        ("POS-SU01", "Sữa tươi Vinamilk 180ml (lốc 4)", "Lốc", 26_500, 33_000, 9, 6, 6, "NPP Sữa Minh", 1, 2.70, 0.075, 0.05, 0.5),
        ("POS-DA01", "Dầu ăn Neptune Gold 1L", "Chai", 48_000, 59_000, 20, 6, 6, "NPP Ánh Dương", 2, 1.10, 0.045, 0.04, 1.0),
        ("POS-TR01", "Trứng gà tươi CP (vỉ 10 quả)", "Vỉ", 28_000, 35_000, 8, 5, 5, "NPP Thực Phẩm An Khang", 1, 2.35, 0.060, 0.05, 1.4),
        ("POS-BI01", "Bia Tiger thùng 24 lon 330ml", "Thùng", 325_000, 375_000, 28, 1, 2, "Đại lý Nước 24h", 1, 0.52, -0.040, 0.06, 0.2),
        ("POS-OG01", "Bột giặt Omo 800g", "Túi", 39_000, 48_000, 42, 6, 6, "NPP Hóa Mỹ Phẩm Gia Đình", 2, 0.50, -0.025, 0.04, 1.7),
        ("POS-NM01", "Nước mắm Nam Ngư 500ml", "Chai", 24_000, 31_000, 22, 6, 6, "NPP Ánh Dương", 2, 1.15, 0.040, 0.04, 0.8),
        ("POS-NN01", "Nước ngọt Coca-Cola (lốc 6 lon)", "Lốc", 46_000, 56_000, 6, 4, 4, "Đại lý Nước 24h", 1, 1.65, 0.070, 0.05, 1.1),
        ("POS-GA01", "Gạo ST25 thơm dẻo (túi 5kg)", "Túi", 148_000, 178_000, 3, 2, 2, "NPP Thực Phẩm An Khang", 2, 0.72, 0.055, 0.04, 0.3),
        ("POS-CF01", "Cà phê hòa tan G7 3in1 (hộp 18 gói)", "Hộp", 52_000, 65_000, 24, 6, 6, "NPP Ánh Dương", 1, 1.05, 0.050, 0.05, 0.6),
        ("POS-DU01", "Đường tinh luyện Biên Hòa 1kg", "Gói", 22_000, 28_000, 26, 6, 6, "NPP Thực Phẩm An Khang", 1, 1.25, 0.030, 0.03, 1.2),
        ("POS-NS01", "Nước khoáng LaVie 500ml (thùng 24 chai)", "Thùng", 82_000, 102_000, 18, 2, 2, "Đại lý Nước 24h", 1, 0.95, 0.055, 0.05, 0.9),
    ]

    sales_rows: list[list[Any]] = []
    inv_no = 1
    for step in range(total_days + 1):
        dt = start_dt + timedelta(days=step)
        dt_str = dt.isoformat()
        month_progress = step / 30.4375
        is_weekend = dt.weekday() >= 5
        payday_boost = 1.10 if (dt.day <= 4 or 15 <= dt.day <= 17) else 1.0
        for idx, (
            sku,
            name,
            unit,
            _cost,
            price,
            _stock,
            _pack,
            _moq,
            _sup,
            _lead,
            base_daily,
            growth,
            seasonal_amp,
            phase,
        ) in enumerate(skus):
            trend = (1.0 + growth) ** month_progress
            seasonal = 1.0 + seasonal_amp * math.sin((2.0 * math.pi * month_progress / 6.0) + phase)
            wk_mult = 1.22 if is_weekend else 0.94
            expected = base_daily * trend * seasonal * wk_mult * payday_boost
            ripple = ((step * 17 + idx * 31) % 10) / 10.0
            qty = int(math.floor(expected + ripple))
            if qty <= 0:
                continue
            sales_rows.append(
                [
                    f"HD-{provider.upper()}-{inv_no:05d}",
                    dt_str,
                    sku,
                    name,
                    unit,
                    qty,
                    qty * price,
                ]
            )
            inv_no += 1

    stock_rows = [
        [sku, name, unit, stock, 0, today.isoformat()]
        for sku, name, unit, _c, _p, stock, *_rest in skus
    ]
    terms_rows = [
        [sku, unit, cost, pack, moq, supplier, lead]
        for sku, _n, unit, cost, _p, _st, pack, moq, supplier, lead, *_rest in skus
    ]

    slug = (retailer_name or provider).strip().replace(" ", "_").lower()[:24]
    sales_bytes = _build_xlsx_bytes(
        "HoaDon",
        ["Mã hóa đơn", "Thời gian", "Mã hàng", "Tên hàng", "ĐVT", "Số lượng", "Thành tiền"],
        sales_rows,
    )
    stock_bytes = _build_xlsx_bytes(
        "TonKho",
        ["Mã hàng", "Tên hàng", "ĐVT", "Có thể bán", "Đang về", "Ngày chốt tồn"],
        stock_rows,
    )
    terms_bytes = _build_xlsx_bytes(
        "DieuKienNhap",
        ["Mã hàng", "ĐVT", "Giá nhập hiện tại", "Số ĐVT mỗi kiện", "SL đặt tối thiểu", "Nhà cung cấp", "Thời gian giao (ngày)"],
        terms_rows,
    )
    return (
        (f"{provider}_{slug}_sales.xlsx", sales_bytes),
        (f"{provider}_{slug}_stock.xlsx", stock_bytes),
        (f"{provider}_{slug}_terms.xlsx", terms_bytes),
    )


def _kiotviet_get_token(client_id: str, client_secret: str) -> str:
    body = urllib.parse.urlencode(
        {
            "scopes": "PublicApi.Access",
            "grant_type": "client_credentials",
            "client_id": client_id,
            "client_secret": client_secret,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        KIOTVIET_TOKEN_URL,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15.0) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    token = str(data.get("access_token") or "").strip()
    if not token:
        raise ValueError(
            "KiotViet chưa xác thực được kết nối. Hãy kiểm tra lại Tên gian hàng, Client ID (không phải email) và Mã bảo mật rồi thử lại."
        )
    return token


def _kiotviet_get_json(
    url: str,
    token: str,
    retailer: str,
    *,
    max_retries: int = 2,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Perform authenticated GET to KiotViet Public API with polite 429/5xx retry."""
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        req = urllib.request.Request(
            url,
            headers={
                "Authorization": f"Bearer {token}",
                "Retailer": retailer,
                "Accept": "application/json",
            },
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=20.0) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code in {429, 502, 503, 504} and attempt < max_retries:
                retry_after_raw = exc.headers.get("Retry-After") if exc.headers else None
                delay = _safe_float(retry_after_raw, 0.5 * (attempt + 1))
                sleep_fn(min(max(delay, 0.1), 5.0))
                continue
            raise
        except AssertionError:
            raise
        except Exception as exc:
            last_exc = exc
            if attempt < max_retries:
                sleep_fn(0.4 * (attempt + 1))
                continue
            raise
    assert last_exc is not None
    raise last_exc


def _kiotviet_fetch_all_pages(
    endpoint_path: str,
    params: dict[str, Any],
    token: str,
    retailer: str,
    *,
    page_size: int | None = None,
    max_pages: int | None = None,
    max_retries: int = 2,
    sleep_fn: Callable[[float], None] = time.sleep,
    truncation_out: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Paginate KiotViet Public API endpoint using currentItem until all items or max_pages are fetched."""
    eff_page_size = page_size if page_size is not None else KIOTVIET_PAGE_SIZE
    eff_max_pages = max_pages if max_pages is not None else KIOTVIET_MAX_PAGES
    all_items: list[dict[str, Any]] = []
    current_item = 0
    last_total: int | None = None
    finished_naturally = False

    for _ in range(eff_max_pages):
        query_params = {**params, "pageSize": eff_page_size, "currentItem": current_item}
        query_str = urllib.parse.urlencode(query_params, doseq=True)
        url = f"{KIOTVIET_API_BASE}{endpoint_path}?{query_str}"
        payload = _kiotviet_get_json(url, token, retailer, max_retries=max_retries, sleep_fn=sleep_fn)

        batch = payload.get("data")
        if not isinstance(batch, list) or not batch:
            finished_naturally = True
            break

        all_items.extend(item for item in batch if isinstance(item, dict))
        current_item += len(batch)

        raw_total = payload.get("total")
        total = int(raw_total) if isinstance(raw_total, (int, float)) else None
        if total is not None:
            last_total = total
        if len(batch) < eff_page_size:
            finished_naturally = True
            break
        if total is not None and current_item >= total:
            finished_naturally = True
            break

    is_truncated = not finished_naturally and (
        (last_total is not None and current_item < last_total)
        or (last_total is None and len(all_items) >= eff_page_size * eff_max_pages)
    )
    if truncation_out is not None:
        truncation_out.clear()
        truncation_out.update(
            {
                "truncated": is_truncated,
                "fetched": len(all_items),
                "reported_total": last_total,
            }
        )
    if is_truncated:
        logger.warning(
            "KiotViet '%s' %s hit pagination ceiling (%d fetched / reported total=%s, max_pages=%d).",
            retailer,
            endpoint_path,
            len(all_items),
            last_total,
            eff_max_pages,
        )

    return all_items


def _normalize_kiotviet_branches(raw_branches: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Normalize KiotViet /branches payload with active branches ordered first."""
    active: list[dict[str, Any]] = []
    inactive: list[dict[str, Any]] = []
    seen_ids: set[int] = set()
    for b in raw_branches:
        if not isinstance(b, dict) or b.get("id") is None:
            continue
        try:
            bid = int(b["id"])
        except (TypeError, ValueError):
            continue
        if bid in seen_ids:
            continue
        seen_ids.add(bid)
        name = str(b.get("branchName") or b.get("name") or f"Chi nhánh #{bid}").strip() or f"Chi nhánh #{bid}"
        is_active = bool(b.get("isActive", True))
        entry = {"id": bid, "name": name, "is_active": is_active}
        if is_active:
            active.append(entry)
        else:
            inactive.append(entry)
    return active + inactive


def _normalize_kiotviet_suppliers(raw_suppliers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Normalize KiotViet /suppliers payload, skipping entries without id or name."""
    out: list[dict[str, Any]] = []
    seen_ids: set[int] = set()
    for s in raw_suppliers:
        if not isinstance(s, dict) or s.get("id") is None:
            continue
        try:
            sid = int(s["id"])
        except (TypeError, ValueError):
            continue
        if sid in seen_ids:
            continue
        name = str(s.get("name") or "").strip()
        if not name:
            continue
        seen_ids.add(sid)
        out.append({"id": sid, "code": str(s.get("code") or "").strip(), "name": name})
    return out


def discover_kiotviet_store(
    *,
    retailer_name: str,
    creds: dict[str, str],
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Authenticate with KiotViet and discover active branches, suppliers, and catalog size."""
    retailer = (retailer_name or "").strip()
    cid = (creds.get("client_id") or "").strip()
    csec = (creds.get("client_secret") or "").strip()
    if not retailer or not cid or not csec:
        raise ValueError("Vui lòng nhập đầy đủ Tên gian hàng, Client ID và Mã bảo mật KiotViet.")

    token = _kiotviet_get_token(cid, csec)
    raw_branches = _kiotviet_fetch_all_pages("/branches", {}, token, retailer, sleep_fn=sleep_fn)
    raw_suppliers = _kiotviet_fetch_all_pages("/suppliers", {}, token, retailer, sleep_fn=sleep_fn)
    probe = _kiotviet_get_json(f"{KIOTVIET_API_BASE}/products?pageSize=1", token, retailer, sleep_fn=sleep_fn)

    branches = _normalize_kiotviet_branches(raw_branches)
    suppliers = _normalize_kiotviet_suppliers(raw_suppliers)
    default_branch_id = next((b["id"] for b in branches if b["is_active"]), None)
    total_products = int(probe.get("total") or len(probe.get("data") or []))

    return {
        "ok": True,
        "retailer_name": retailer,
        "product_count": total_products,
        "branches": branches,
        "suppliers": suppliers,
        "default_branch_id": default_branch_id,
        "message": (
            f"Kết nối thành công tới gian hàng KiotViet '{retailer}' "
            f"({total_products} hàng hóa, {len(branches)} chi nhánh)."
        ),
    }


def _iter_date_windows(
    from_date: date,
    to_date: date,
    *,
    chunk_days: int = KIOTVIET_WINDOW_CHUNK_DAYS,
) -> list[tuple[date, date]]:
    """Split an inclusive [from_date, to_date] range into contiguous slices of at most chunk_days."""
    if from_date > to_date:
        return [(to_date, to_date)]
    step = max(1, int(chunk_days))
    windows: list[tuple[date, date]] = []
    cursor = from_date
    while cursor <= to_date:
        w_end = min(to_date, cursor + timedelta(days=step - 1))
        windows.append((cursor, w_end))
        cursor = w_end + timedelta(days=1)
    return windows


def _kiotviet_fetch_invoices_in_windows(
    from_date: date,
    to_date: date,
    token: str,
    retailer: str,
    *,
    branch_id: int | None = None,
    chunk_days: int | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    warnings_out: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Pull KiotViet invoices across monthly slices, filter by branch if set, and deduplicate by ID/code."""
    eff_chunk = chunk_days if chunk_days is not None else KIOTVIET_WINDOW_CHUNK_DAYS
    deduped: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    target_branch_id = int(branch_id) if branch_id is not None else None
    for w_start, w_end in _iter_date_windows(from_date, to_date, chunk_days=eff_chunk):
        params: dict[str, Any] = {
            "fromPurchaseDate": w_start.isoformat(),
            "toPurchaseDate": w_end.isoformat(),
            "includeInvoiceDelivery": "false",
        }
        if target_branch_id is not None:
            params["branchIds"] = target_branch_id
        slice_trunc: dict[str, Any] = {}
        batch = _kiotviet_fetch_all_pages(
            "/invoices",
            params,
            token,
            retailer,
            sleep_fn=sleep_fn,
            truncation_out=slice_trunc,
        )
        if slice_trunc.get("truncated") and warnings_out is not None:
            reported = slice_trunc.get("reported_total")
            fetched = slice_trunc.get("fetched", len(batch))
            total_note = f"/{reported}" if reported else ""
            warnings_out.append(
                f"Kỳ hóa đơn {w_start.strftime('%d/%m/%Y')} – {w_end.strftime('%d/%m/%Y')} mới đọc được {fetched}{total_note} "
                "hóa đơn do lượng hóa đơn quá lớn trong một kỳ."
            )
        for inv in batch:
            if target_branch_id is not None:
                raw_inv_branch = inv.get("branchId")
                if raw_inv_branch is not None:
                    try:
                        if int(raw_inv_branch) != target_branch_id:
                            continue
                    except (TypeError, ValueError):
                        continue
            key = str(inv.get("id") or inv.get("code") or "").strip()
            if key and key in seen_keys:
                continue
            if key:
                seen_keys.add(key)
            deduped.append(inv)
    return deduped


def merge_sales_xlsx_bytes(
    previous_sales_bytes: bytes,
    fresh_sales_rows: list[list[Any]],
    *,
    overlap_from_date: str,
    retention_cutoff_date: str,
    default_branch: str = "",
) -> tuple[list[str], list[list[Any]]]:
    """Merge a fresh incremental sales delta into a previously persisted sales.xlsx.

    Rows dated >= overlap_from_date in the previous file are evicted and replaced by fresh_sales_rows
    so newly cancelled or edited invoices inside the overlap window are cleanly reconciled.
    Older rows within retention_cutoff_date are preserved and deduplicated by invoice code.
    """
    fresh_inv_codes = {str(r[0]).strip() for r in fresh_sales_rows if r and str(r[0]).strip()}
    historical_rows: list[list[Any]] = []
    any_cost = any(len(r) >= 8 and _safe_float(r[7], 0.0) > 0 for r in fresh_sales_rows)
    any_branch = bool(default_branch.strip()) or any(len(r) >= 9 and str(r[8] or "").strip() for r in fresh_sales_rows)

    try:
        wb = openpyxl.load_workbook(io.BytesIO(previous_sales_bytes), read_only=True, data_only=True)
        ws = wb.active
        all_prev = list(ws.iter_rows(values_only=True))
        wb.close()
    except Exception as exc:
        logger.warning("Could not read previous sales.xlsx for incremental merge: %s", exc)
        all_prev = []

    if len(all_prev) >= 2:
        headers = [str(h or "").strip().lower() for h in all_prev[0]]
        def _col_idx(*candidates: str) -> int | None:
            for i, h in enumerate(headers):
                if any(c in h for c in candidates):
                    return i
            return None

        idx_inv = _col_idx("mã hóa đơn", "số hóa đơn", "hóa đơn", "invoice")
        idx_dt = _col_idx("thời gian", "ngày", "date")
        idx_sku = _col_idx("mã hàng", "mã sản phẩm", "sku")
        idx_name = _col_idx("tên hàng", "tên sản phẩm", "mặt hàng")
        idx_unit = _col_idx("đvt", "đơn vị")
        idx_qty = _col_idx("số lượng", "qty")
        idx_rev = _col_idx("thành tiền", "revenue")
        idx_cost = _col_idx("giá vốn", "unit_cost")
        idx_branch = _col_idx("chi nhánh", "branch")

        if None not in (idx_inv, idx_dt, idx_sku, idx_name, idx_unit, idx_qty, idx_rev):
            for raw in all_prev[1:]:
                if not raw:
                    continue
                inv_code = str(raw[idx_inv] or "").strip()  # type: ignore[index]
                dt_raw = raw[idx_dt]  # type: ignore[index]
                dt_str = dt_raw.isoformat()[:10] if hasattr(dt_raw, "isoformat") else str(dt_raw or "").strip()[:10]
                sku = str(raw[idx_sku] or "").strip()  # type: ignore[index]
                if not inv_code or not dt_str or not sku:
                    continue
                if dt_str < retention_cutoff_date:
                    continue
                if dt_str >= overlap_from_date:
                    continue
                if inv_code in fresh_inv_codes:
                    continue
                qty = _safe_float(raw[idx_qty], 0.0)  # type: ignore[index]
                if qty <= 0:
                    continue
                rev = _safe_float(raw[idx_rev], 0.0)  # type: ignore[index]
                cost_val = _safe_float(raw[idx_cost], 0.0) if idx_cost is not None and idx_cost < len(raw) else 0.0
                branch_val = (
                    str(raw[idx_branch] or "").strip()
                    if idx_branch is not None and idx_branch < len(raw)
                    else ""
                ) or default_branch.strip()
                if cost_val > 0:
                    any_cost = True
                if branch_val:
                    any_branch = True
                historical_rows.append(
                    [
                        inv_code,
                        dt_str,
                        sku,
                        str(raw[idx_name] or sku).strip(),  # type: ignore[index]
                        str(raw[idx_unit] or "Cái").strip() or "Cái",  # type: ignore[index]
                        qty,
                        round(rev, 2),
                        round(cost_val, 2) if cost_val > 0 else "",
                        branch_val,
                    ]
                )

    normalized_fresh: list[list[Any]] = []
    for r in fresh_sales_rows:
        padded = list(r[:9])
        while len(padded) < 9:
            padded.append("")
        if not str(padded[8] or "").strip() and default_branch.strip():
            padded[8] = default_branch.strip()
        normalized_fresh.append(padded)

    merged = historical_rows + normalized_fresh
    merged.sort(key=lambda r: (str(r[1]), str(r[0]), str(r[2])))

    out_headers = ["Mã hóa đơn", "Thời gian", "Mã hàng", "Tên hàng", "ĐVT", "Số lượng", "Thành tiền"]
    if any_cost:
        out_headers.append("Giá vốn")
    if any_branch:
        out_headers.append("Chi nhánh")

    out_rows: list[list[Any]] = []
    for row in merged:
        projected = list(row[:7])
        if any_cost:
            projected.append(row[7])
        if any_branch:
            projected.append(row[8])
        out_rows.append(projected)
    return out_headers, out_rows


def _is_kiotviet_invoice_cancelled(inv: dict[str, Any]) -> bool:
    """Return True if a KiotViet invoice is cancelled or voided and must be excluded from sales."""
    raw_status = inv.get("status")
    try:
        if raw_status is not None and int(raw_status) in KIOTVIET_CANCELLED_INVOICE_STATUSES:
            return True
    except (TypeError, ValueError):
        pass

    status_text = str(inv.get("statusValue") or "").strip().lower()
    if any(token in status_text for token in ("hủy", "huy", "cancel", "void", "không giao được")):
        return True
    return False


def _kiotviet_fetch_po_metadata(
    token: str,
    retailer: str,
    *,
    branch_id: int | None = None,
    po_rows_out: list[dict[str, Any]] | None = None,
    po_status_out: dict[str, Any] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> tuple[dict[str, float], dict[str, str]]:
    """Best-effort pull of incoming quantities (open POs) and latest real supplier names per SKU."""
    incoming_by_sku: dict[str, float] = {}
    supplier_by_sku: dict[str, str] = {}
    po_trunc: dict[str, Any] = {}
    try:
        po_rows = _kiotviet_fetch_all_pages(
            "/purchaseorders",
            {},
            token,
            retailer,
            max_pages=10,
            sleep_fn=sleep_fn,
            truncation_out=po_trunc,
        )
    except Exception as exc:
        logger.warning("KiotViet purchaseorders fetch failed for '%s': %s", retailer, exc)
        if po_status_out is not None:
            po_status_out.clear()
            po_status_out.update(
                {
                    "status": "failed",
                    "warning": (
                        "Chưa đọc được danh sách phiếu nhập tạm từ KiotViet — "
                        "số lượng hàng đang chờ nhập có thể chưa cập nhật đủ."
                    ),
                }
            )
        return incoming_by_sku, supplier_by_sku

    if po_status_out is not None:
        po_status_out.clear()
        if po_trunc.get("truncated"):
            reported = po_trunc.get("reported_total")
            fetched = po_trunc.get("fetched", len(po_rows))
            total_note = f"/{reported}" if reported else ""
            po_status_out.update(
                {
                    "status": "truncated",
                    "warning": (
                        f"Mới đọc được {fetched}{total_note} phiếu nhập KiotViet gần nhất — "
                        "một số phiếu tạm cũ hơn có thể chưa cộng vào hàng đang chờ nhập."
                    ),
                }
            )
        else:
            po_status_out.update({"status": "ok", "warning": None})

    if po_rows_out is not None:
        po_rows_out.extend(po_rows)

    target_branch_id = int(branch_id) if branch_id is not None else None

    # Sort newest POs first so each SKU maps to its most recent real supplier
    def _po_sort_key(po: dict[str, Any]) -> tuple[str, int]:
        dt = str(po.get("purchaseDate") or po.get("createdDate") or "")
        try:
            pid = int(po.get("id") or 0)
        except (TypeError, ValueError):
            pid = 0
        return (dt, pid)

    for po in sorted(po_rows, key=_po_sort_key, reverse=True):
        if target_branch_id is not None:
            raw_po_branch = po.get("branchId")
            if raw_po_branch is not None:
                try:
                    if int(raw_po_branch) != target_branch_id:
                        continue
                except (TypeError, ValueError):
                    continue

        raw_status = po.get("status")
        try:
            st_int = int(raw_status) if raw_status is not None else -1
        except (TypeError, ValueError):
            st_int = -1
        status_text = str(po.get("statusValue") or "").strip().lower()
        is_cancelled = st_int == 4 or any(tok in status_text for tok in ("hủy", "huy", "cancel"))
        if is_cancelled:
            continue

        sup_name = str(po.get("supplierName") or "").strip()
        if not sup_name and isinstance(po.get("supplier"), dict):
            sup_name = str(po["supplier"].get("name") or "").strip()

        is_open = st_int in KIOTVIET_OPEN_PO_STATUSES
        for detail in po.get("purchaseOrderDetails") or []:
            if not isinstance(detail, dict):
                continue
            code = str(detail.get("productCode") or "").strip()
            if not code:
                continue
            if sup_name and code not in supplier_by_sku:
                supplier_by_sku[code] = sup_name
            if is_open:
                qty = _safe_float(detail.get("quantity"), 0.0)
                if qty > 0:
                    incoming_by_sku[code] = incoming_by_sku.get(code, 0.0) + qty
    return incoming_by_sku, supplier_by_sku


def _kiotviet_fetch_open_po_incoming(
    token: str,
    retailer: str,
    *,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, float]:
    """Backwards-compatible helper returning incoming SKU quantities from open KiotViet purchase orders."""
    incoming_by_sku, _ = _kiotviet_fetch_po_metadata(token, retailer, sleep_fn=sleep_fn)
    return incoming_by_sku


_SAPO_DOMAIN_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.mysapo\.net)?$")


def _sapo_get_json(retailer: str, path: str, api_key: str, api_secret: str) -> dict[str, Any]:
    clean_domain = (
        retailer.strip().lower().replace("https://", "").replace("http://", "").split("/")[0]
    )
    if not _SAPO_DOMAIN_RE.match(clean_domain):
        raise ValueError("Tên gian hàng Sapo không hợp lệ (chỉ chấp nhận tên miền *.mysapo.net).")
    if "." not in clean_domain:
        clean_domain = f"{clean_domain}.mysapo.net"
    url = f"https://{clean_domain}{path}"
    basic = base64.b64encode(f"{api_key}:{api_secret}".encode("utf-8")).decode("ascii")
    req = urllib.request.Request(
        url,
        headers={"Authorization": f"Basic {basic}", "Accept": "application/json"},
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=20.0) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _sapo_fetch_all_pages(
    retailer: str,
    endpoint_path: str,
    list_key: str,
    params: dict[str, Any],
    api_key: str,
    api_secret: str,
    *,
    limit: int = SAPO_PAGE_SIZE,
    max_pages: int = SAPO_MAX_PAGES,
) -> list[dict[str, Any]]:
    all_items: list[dict[str, Any]] = []
    for page in range(1, max_pages + 1):
        query_str = urllib.parse.urlencode({**params, "limit": limit, "page": page})
        payload = _sapo_get_json(retailer, f"{endpoint_path}?{query_str}", api_key, api_secret)
        batch = payload.get(list_key)
        if not isinstance(batch, list) or not batch:
            break
        all_items.extend(item for item in batch if isinstance(item, dict))
        if len(batch) < limit:
            break
    return all_items


def _format_live_pos_error(provider: str, exc: Exception) -> str:
    label = "KiotViet" if provider == "kiotviet" else "Sapo"
    logger.warning("POS live connection error (%s): %s", label, exc)
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code in {400, 401, 403}:
            if provider == "kiotviet":
                return (
                    "KiotViet chưa xác thực được kết nối. Hãy kiểm tra lại Tên gian hàng, "
                    "Client ID (không phải email) và Mã bảo mật rồi thử lại."
                )
            return (
                "Sapo chưa xác thực được kết nối. Hãy kiểm tra lại Tên gian hàng và thông tin kết nối rồi thử lại."
            )
        if exc.code == 404:
            return f"Không tìm thấy gian hàng {label}. Vui lòng kiểm tra lại Tên gian hàng rồi thử lại."
        if exc.code == 429:
            return f"{label} đang xử lý nhiều yêu cầu cùng lúc. Vui lòng đợi ít phút rồi thử lại."
        if exc.code >= 500:
            return f"{label} đang phản hồi chậm hoặc tạm gián đoạn. Vui lòng thử lại sau ít phút."
        if provider == "kiotviet":
            return (
                "KiotViet chưa xác thực được kết nối. Hãy kiểm tra lại Tên gian hàng, "
                "Client ID (không phải email) và Mã bảo mật rồi thử lại."
            )
        return f"{label} tạm thời chưa phản hồi hợp lệ. Vui lòng kiểm tra lại thông tin kết nối rồi thử lại."
    if isinstance(exc, json.JSONDecodeError):
        return f"{label} tạm thời phản hồi dữ liệu chưa đúng định dạng. Vui lòng thử lại sau ít giây."
    if isinstance(exc, ValueError):
        return str(exc)
    if isinstance(exc, TimeoutError) or "timed out" in str(exc).lower():
        return f"Kết nối tới {label} hết thời gian chờ. Vui lòng kiểm tra kết nối mạng và thử lại sau ít giây."
    return f"Chưa kết nối được tới {label}. Vui lòng kiểm tra kết nối mạng và thông tin gian hàng rồi thử lại."


def test_pos_connection(
    *,
    provider: str,
    retailer_name: str,
    creds: dict[str, str],
    use_test_mode: bool,
) -> tuple[bool, str, str]:
    """Test single-branch KiotViet/Sapo connection; returns (ok, mode, Vietnamese message)."""
    if use_test_mode:
        label = "KiotViet" if provider == "kiotviet" else "Sapo"
        return (
            True,
            "test",
            f"Kết nối {label} ở chế độ dùng thử sẵn sàng (gian hàng: {retailer_name or 'mặc định'}).",
        )

    cid = (creds.get("client_id") or "").strip()
    csec = (creds.get("client_secret") or "").strip()
    retailer = (retailer_name or "").strip()
    if not retailer or not cid or not csec:
        return (
            False,
            "live",
            "Vui lòng nhập đầy đủ Tên gian hàng, Client ID và Mã bảo mật trước khi kiểm tra kết nối.",
        )

    try:
        if provider == "kiotviet":
            token = _kiotviet_get_token(cid, csec)
            probe = _kiotviet_get_json(
                f"{KIOTVIET_API_BASE}/products?pageSize=1",
                token,
                retailer,
            )
            total_products = int(probe.get("total") or len(probe.get("data") or []))
            return (
                True,
                "live",
                f"Kết nối thành công tới gian hàng KiotViet '{retailer}' ({total_products} hàng hóa).",
            )
        _sapo_get_json(retailer, "/admin/products.json?limit=1", cid, csec)
        return True, "live", f"Kết nối thành công tới cửa hàng Sapo '{retailer}'."
    except Exception as exc:
        return False, "live", _format_live_pos_error(provider, exc)


def fetch_pos_bundle(
    *,
    provider: str,
    retailer_name: str,
    creds: dict[str, str],
    use_test_mode: bool,
    lookback_days: int | None = None,
    previous_sales_bytes: bytes | None = None,
    today_date: date | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    branch_id: int | None = None,
    diagnostics_out: dict[str, Any] | None = None,
    po_rows_out: list[dict[str, Any]] | None = None,
    branches_out: list[dict[str, Any]] | None = None,
    suppliers_out: list[dict[str, Any]] | None = None,
    progress_cb: Callable[[str], None] | None = None,
) -> tuple[str, tuple[str, bytes], tuple[str, bytes], tuple[str, bytes] | None]:
    """Fetch POS sales + stock (+ terms) using 365-day chunked initial backfill or 14-day incremental merge."""
    def _emit_stage(stage: str) -> None:
        if progress_cb is not None:
            try:
                progress_cb(stage)
            except Exception:
                pass

    if use_test_mode:
        _emit_stage("catalog")
        _emit_stage("inventory")
        _emit_stage("invoices")
        _emit_stage("quality")
        sales_f, stock_f, terms_f = _generate_local_test_pos_bundle(provider, retailer_name)
        return "test", sales_f, stock_f, terms_f

    cid = (creds.get("client_id") or "").strip()
    csec = (creds.get("client_secret") or "").strip()
    retailer = (retailer_name or "").strip()
    if not retailer or not cid or not csec:
        raise ValueError("Thiếu thông tin kết nối KiotViet (Tên gian hàng, Client ID và Mã bảo mật).")

    today = today_date or date.today()
    today_str = today.isoformat()
    is_incremental = previous_sales_bytes is not None and lookback_days is None
    eff_lookback = (
        KIOTVIET_INCREMENTAL_LOOKBACK_DAYS
        if is_incremental
        else (lookback_days if lookback_days is not None else KIOTVIET_INITIAL_BACKFILL_DAYS)
    )
    lookback = max(7, min(int(eff_lookback), POS_MAX_HISTORY_DAYS))
    from_date = today - timedelta(days=lookback)
    from_date_str = from_date.isoformat()
    retention_cutoff_str = (today - timedelta(days=POS_MAX_HISTORY_DAYS)).isoformat()

    if provider == "kiotviet":
        _emit_stage("catalog")
        token = _kiotviet_get_token(cid, csec)
        target_branch_id = int(branch_id) if branch_id is not None else None

        # Best-effort refresh of KiotViet branches and suppliers metadata
        fetched_branches: list[dict[str, Any]] = []
        if branches_out is not None:
            try:
                raw_branches = _kiotviet_fetch_all_pages(
                    "/branches", {}, token, retailer, max_retries=1, sleep_fn=sleep_fn
                )
                fetched_branches = _normalize_kiotviet_branches(raw_branches)
                branches_out.clear()
                branches_out.extend(fetched_branches)
            except Exception as exc:
                logger.info("KiotViet branches optional fetch skipped for '%s': %s", retailer, exc)

        if suppliers_out is not None:
            try:
                raw_suppliers = _kiotviet_fetch_all_pages(
                    "/suppliers", {}, token, retailer, max_retries=1, sleep_fn=sleep_fn
                )
                normalized_suppliers = _normalize_kiotviet_suppliers(raw_suppliers)
                suppliers_out.clear()
                suppliers_out.extend(normalized_suppliers)
            except Exception as exc:
                logger.info("KiotViet suppliers optional fetch skipped for '%s': %s", retailer, exc)

        sync_warnings: list[str] = []
        products_trunc: dict[str, Any] = {}
        # 1. Paginate full active product catalog with inventories (onHand, reserved, cost, onOrder)
        products = _kiotviet_fetch_all_pages(
            "/products",
            {"includeInventory": "true", "isActive": "true"},
            token,
            retailer,
            sleep_fn=sleep_fn,
            truncation_out=products_trunc,
        )
        if products_trunc.get("truncated"):
            reported = products_trunc.get("reported_total")
            fetched = products_trunc.get("fetched", len(products))
            total_note = f"/{reported}" if reported else ""
            sync_warnings.append(
                f"Mới đọc được {fetched}{total_note} mặt hàng từ KiotViet do danh mục quá lớn."
            )

        # 2. Best-effort incoming quantities & real supplier names from KiotViet purchase orders
        _emit_stage("inventory")
        po_status_info: dict[str, Any] = {}
        po_incoming_by_sku, po_supplier_by_sku = _kiotviet_fetch_po_metadata(
            token,
            retailer,
            branch_id=target_branch_id,
            po_rows_out=po_rows_out,
            po_status_out=po_status_info,
            sleep_fn=sleep_fn,
        )
        if po_status_info.get("warning"):
            sync_warnings.append(str(po_status_info["warning"]))

        # 3. Build canonical product metadata lookup (by code AND productId) + stock & terms rows
        primary_branch = retailer
        if target_branch_id is not None:
            matched_branch = next((b for b in fetched_branches if b["id"] == target_branch_id), None)
            if matched_branch and str(matched_branch.get("name") or "").strip():
                primary_branch = str(matched_branch["name"]).strip()
            else:
                for p in products:
                    for inv in (p.get("inventories") or []):
                        if not isinstance(inv, dict):
                            continue
                        raw_bid = inv.get("branchId")
                        try:
                            if raw_bid is not None and int(raw_bid) == target_branch_id:
                                bname = str(inv.get("branchName") or "").strip()
                                if bname:
                                    primary_branch = bname
                                    break
                        except (TypeError, ValueError):
                            continue
                    if primary_branch != retailer:
                        break
        else:
            for p in products:
                for inv in (p.get("inventories") or []):
                    if isinstance(inv, dict) and str(inv.get("branchName") or "").strip():
                        primary_branch = str(inv.get("branchName")).strip()
                        break
                if primary_branch != retailer:
                    break

        sku_meta_by_code: dict[str, dict[str, Any]] = {}
        sku_meta_by_id: dict[str, dict[str, Any]] = {}
        stock_rows: list[list[Any]] = []
        terms_rows: list[list[Any]] = []

        for p in products:
            if p.get("isActive") is False:
                continue
            code = str(p.get("code") or p.get("id") or "").strip()
            if not code:
                continue
            name = str(p.get("name") or code).strip()
            unit = str(p.get("unit") or "").strip() or "Cái"

            inventories = [inv for inv in (p.get("inventories") or []) if isinstance(inv, dict)]
            if inventories:
                if target_branch_id is not None:
                    matched_inventories = []
                    for inv in inventories:
                        raw_bid = inv.get("branchId")
                        if raw_bid is None:
                            continue
                        try:
                            if int(raw_bid) == target_branch_id:
                                matched_inventories.append(inv)
                        except (TypeError, ValueError):
                            continue

                    available_stock = 0.0
                    inv_on_order = 0.0
                    cost_candidates: list[float] = []
                    for inv in matched_inventories:
                        on_hand = _safe_float(inv.get("onHand"), 0.0)
                        reserved = _safe_float(inv.get("reserved"), 0.0)
                        available_stock += max(0.0, on_hand - reserved)
                        inv_on_order += max(0.0, _safe_float(inv.get("onOrder"), 0.0))
                        c_val = _safe_float(inv.get("cost"), 0.0)
                        if c_val > 0:
                            cost_candidates.append(c_val)

                    if cost_candidates:
                        unit_cost = sum(cost_candidates) / len(cost_candidates)
                    else:
                        unit_cost = _safe_float(p.get("purchasePrice"), 0.0)
                        if unit_cost <= 0 and not matched_inventories:
                            fallback_costs = [
                                _safe_float(inv.get("cost"), 0.0)
                                for inv in inventories
                                if _safe_float(inv.get("cost"), 0.0) > 0
                            ]
                            if fallback_costs:
                                unit_cost = sum(fallback_costs) / len(fallback_costs)
                else:
                    available_stock = 0.0
                    inv_on_order = 0.0
                    cost_candidates = []
                    for inv in inventories:
                        on_hand = _safe_float(inv.get("onHand"), 0.0)
                        reserved = _safe_float(inv.get("reserved"), 0.0)
                        available_stock += max(0.0, on_hand - reserved)
                        inv_on_order += max(0.0, _safe_float(inv.get("onOrder"), 0.0))
                        c_val = _safe_float(inv.get("cost"), 0.0)
                        if c_val > 0:
                            cost_candidates.append(c_val)
                    unit_cost = (
                        sum(cost_candidates) / len(cost_candidates)
                        if cost_candidates
                        else _safe_float(p.get("purchasePrice"), 0.0)
                    )
            else:
                on_hand = _safe_float(p.get("onHand"), 0.0)
                reserved = _safe_float(p.get("reserved"), 0.0)
                available_stock = max(0.0, on_hand - reserved)
                inv_on_order = max(0.0, _safe_float(p.get("onOrder"), 0.0))
                unit_cost = _safe_float(p.get("cost"), 0.0) or _safe_float(p.get("purchasePrice"), 0.0)

            incoming_stock = max(inv_on_order, po_incoming_by_sku.get(code, 0.0))
            expected_arrival_str = (
                (today + timedelta(days=2)).isoformat() if incoming_stock > 0 else ""
            )
            meta = {
                "code": code,
                "name": name,
                "unit": unit,
                "unit_cost": round(unit_cost, 2) if unit_cost > 0 else None,
            }
            sku_meta_by_code[code] = meta
            if p.get("id") is not None:
                sku_meta_by_id[str(p.get("id"))] = meta

            stock_rows.append(
                [
                    code,
                    name,
                    unit,
                    round(available_stock, 3),
                    round(incoming_stock, 3),
                    expected_arrival_str,
                    today_str,
                    primary_branch,
                ]
            )
            if unit_cost > 0:
                supplier_name = po_supplier_by_sku.get(code) or DEFAULT_SUPPLIER_NAME
                terms_rows.append([code, unit, round(unit_cost, 2), 1, 1, supplier_name, 2])

        # 4. Paginate invoices across monthly slices over the lookback window & exclude cancelled/void
        _emit_stage("invoices")
        invoice_warnings: list[str] = []
        invoices = _kiotviet_fetch_invoices_in_windows(
            from_date,
            today,
            token,
            retailer,
            branch_id=target_branch_id,
            sleep_fn=sleep_fn,
            warnings_out=invoice_warnings,
        )
        sync_warnings.extend(invoice_warnings)

        _emit_stage("quality")
        sales_rows: list[list[Any]] = []
        skipped_incomplete_lines = 0
        cancelled_invoices_excluded = 0
        gross_invoice_revenue_vnd = 0.0
        analyzed_invoice_revenue_vnd = 0.0
        for inv in invoices:
            if _is_kiotviet_invoice_cancelled(inv):
                cancelled_invoices_excluded += 1
                continue
            inv_code = str(inv.get("code") or inv.get("id") or "").strip()
            p_date = str(inv.get("purchaseDate") or inv.get("createdDate") or today_str)[:10]
            if not inv_code:
                continue

            for d in inv.get("invoiceDetails") or []:
                if not isinstance(d, dict):
                    continue
                qty = _safe_float(d.get("quantity"), 0.0)
                sub = _safe_float(d.get("subTotal"), -1.0)
                if sub < 0:
                    unit_price = _safe_float(d.get("price"), 0.0)
                    discount = _safe_float(d.get("discount"), 0.0)
                    sub = max(0.0, qty * max(0.0, unit_price - discount))
                if qty > 0 and sub > 0:
                    gross_invoice_revenue_vnd += sub

                raw_code = str(d.get("productCode") or "").strip()
                raw_pid = str(d.get("productId") or "").strip()
                meta = sku_meta_by_code.get(raw_code) or sku_meta_by_id.get(raw_pid)
                if meta is None:
                    skipped_incomplete_lines += 1
                    continue

                sku = meta["code"]
                if not sku or qty <= 0:
                    skipped_incomplete_lines += 1
                    continue

                unit = meta["unit"] or str(d.get("unit") or "").strip()
                prod_name = meta["name"] or str(d.get("productName") or "").strip()

                line_unit_cost = _safe_float(d.get("cost"), 0.0) or (
                    float(meta["unit_cost"]) if meta.get("unit_cost") else 0.0
                )
                # Preprocess: require complete selling price (sub > 0), unit cost (> 0), unit, and name
                if not unit or not prod_name or sub <= 0 or line_unit_cost <= 0:
                    skipped_incomplete_lines += 1
                    continue

                analyzed_invoice_revenue_vnd += sub
                sales_rows.append(
                    [
                        inv_code,
                        p_date,
                        sku,
                        prod_name,
                        unit,
                        qty,
                        round(sub, 2),
                        round(line_unit_cost, 2),
                        primary_branch,
                    ]
                )

        if not stock_rows:
            raise ValueError(f"Gian hàng KiotViet '{retailer}' chưa có danh sách hàng hóa đang hoạt động.")

        if previous_sales_bytes is not None:
            sales_headers, final_sales_rows = merge_sales_xlsx_bytes(
                previous_sales_bytes,
                sales_rows,
                overlap_from_date=from_date_str,
                retention_cutoff_date=retention_cutoff_str,
                default_branch=primary_branch,
            )
        else:
            sales_headers = ["Mã hóa đơn", "Thời gian", "Mã hàng", "Tên hàng", "ĐVT", "Số lượng", "Thành tiền", "Giá vốn", "Chi nhánh"]
            final_sales_rows = sales_rows

        if not final_sales_rows:
            raise ValueError(
                f"Không tìm thấy hóa đơn hợp lệ có đủ giá bán và giá vốn trong {lookback} ngày gần nhất trên KiotViet '{retailer}'."
            )

        # Preprocess stock & terms: retain ONLY complete SKUs that actually appear in valid sales history
        valid_sold_skus = {str(row[2]).strip() for row in final_sales_rows if len(row) >= 3 and str(row[2]).strip()}
        filtered_stock_rows = [
            row
            for row in stock_rows
            if str(row[0]).strip() in valid_sold_skus
            and sku_meta_by_code.get(str(row[0]).strip(), {}).get("unit_cost") is not None
        ]
        filtered_stock_skus = {str(row[0]).strip() for row in filtered_stock_rows}
        filtered_terms_rows = [row for row in terms_rows if str(row[0]).strip() in filtered_stock_skus]
        final_sales_rows = [row for row in final_sales_rows if str(row[2]).strip() in filtered_stock_skus]

        skipped_missing_cost_all = [
            meta for meta in sku_meta_by_code.values() if meta.get("unit_cost") is None
        ]
        skipped_unsold_all = [
            meta
            for meta in sku_meta_by_code.values()
            if meta.get("unit_cost") is not None and meta["code"] not in valid_sold_skus
        ]
        if diagnostics_out is not None:
            analyzed_rev_share = (
                round(min(100.0, max(0.0, (analyzed_invoice_revenue_vnd / gross_invoice_revenue_vnd) * 100.0)), 1)
                if gross_invoice_revenue_vnd > 0
                else None
            )
            data_truncated = bool(
                products_trunc.get("truncated")
                or invoice_warnings
                or po_status_info.get("status") == "truncated"
            )
            diagnostics_out.clear()
            diagnostics_out.update(
                {
                    "sync_mode": "incremental_14d" if is_incremental else "full_12m",
                    "branch_name": primary_branch,
                    "total_catalog_skus": len(sku_meta_by_code),
                    "synced_skus": len(filtered_stock_rows),
                    "skipped_missing_cost_count": len(skipped_missing_cost_all),
                    "skipped_unsold_count": len(skipped_unsold_all),
                    "skipped_incomplete_invoice_lines": skipped_incomplete_lines,
                    "cancelled_invoices_excluded": cancelled_invoices_excluded,
                    "data_truncated": data_truncated,
                    "incoming_po_sync_status": str(po_status_info.get("status") or "ok"),
                    "sync_warnings": sync_warnings,
                    "analyzed_revenue_share_pct": analyzed_rev_share,
                    "skipped_missing_cost_skus": [
                        {
                            "sku": m["code"],
                            "product_name": m["name"],
                            "reason": "Thiếu giá vốn trên KiotViet",
                        }
                        for m in skipped_missing_cost_all[:500]
                    ],
                    "skipped_unsold_skus": [
                        {
                            "sku": m["code"],
                            "product_name": m["name"],
                            "reason": "Chưa phát sinh hóa đơn trong kỳ đồng bộ",
                        }
                        for m in skipped_unsold_all[:50]
                    ],
                }
            )

        skipped_catalog_skus = max(0, len(stock_rows) - len(filtered_stock_rows))
        if skipped_catalog_skus or skipped_incomplete_lines:
            logger.info(
                "KiotViet '%s' preprocessing: kept %d complete sold SKUs, skipped %d unsold/incomplete catalog SKUs and %d incomplete invoice lines.",
                retailer,
                len(filtered_stock_rows),
                skipped_catalog_skus,
                skipped_incomplete_lines,
            )

        if not filtered_stock_rows or not final_sales_rows:
            raise ValueError(
                f"Không có mặt hàng nào đủ cả tồn kho, giá bán và giá vốn trên KiotViet '{retailer}'."
            )

        # Align stock cutoff date with latest invoice date when the store had quiet days before today
        latest_sales_date_str = max(str(row[1])[:10] for row in final_sales_rows)
        stock_cutoff_str = today_str
        try:
            latest_sales_dt = date.fromisoformat(latest_sales_date_str)
            if 1 < (today - latest_sales_dt).days <= 14:
                stock_cutoff_str = latest_sales_date_str
        except ValueError:
            pass
        if stock_cutoff_str != today_str:
            for row in filtered_stock_rows:
                row[6] = stock_cutoff_str

        sales_bytes = _build_xlsx_bytes("HoaDon", sales_headers, final_sales_rows)
        stock_bytes = _build_xlsx_bytes(
            "TonKho",
            ["Mã hàng", "Tên hàng", "ĐVT", "Có thể bán", "SL đang về", "Dự kiến nhập", "Ngày chốt tồn", "Chi nhánh"],
            filtered_stock_rows,
        )
        terms_tuple: tuple[str, bytes] | None = None
        if filtered_terms_rows:
            terms_bytes = _build_xlsx_bytes(
                "DieuKienNhap",
                [
                    "Mã hàng",
                    "ĐVT",
                    "Giá nhập hiện tại",
                    "Số ĐVT mỗi kiện",
                    "SL đặt tối thiểu",
                    "Nhà cung cấp",
                    "Thời gian giao (ngày)",
                ],
                filtered_terms_rows,
            )
            terms_tuple = (f"kiotviet_{retailer}_terms.xlsx", terms_bytes)

        return (
            "live",
            (f"kiotviet_{retailer}_sales.xlsx", sales_bytes),
            (f"kiotviet_{retailer}_stock.xlsx", stock_bytes),
            terms_tuple,
        )

    # Sapo live API (with pagination, cancelled order exclusion, and canonical unit mapping)
    products = _sapo_fetch_all_pages(retailer, "/admin/products.json", "products", {}, cid, csec)
    orders = _sapo_fetch_all_pages(
        retailer,
        "/admin/orders.json",
        "orders",
        {"status": "any", "created_on_min": f"{from_date_str}T00:00:00Z"},
        cid,
        csec,
    )

    sapo_unit_by_sku: dict[str, str] = {}
    stock_rows = []
    for p in products:
        for v in p.get("variants") or []:
            if not isinstance(v, dict):
                continue
            sku = str(v.get("sku") or v.get("id") or "").strip()
            if not sku:
                continue
            unit = str(v.get("unit") or "").strip() or "Cái"
            sapo_unit_by_sku[sku] = unit
            stock_rows.append(
                [sku, str(p.get("name") or sku).strip(), unit, max(0.0, _safe_float(v.get("inventory_quantity"), 0.0)), 0, today_str]
            )

    sales_rows = []
    for o in orders:
        if str(o.get("status") or "").strip().lower() in {"cancelled", "canceled", "voided"}:
            continue
        o_code = str(o.get("name") or o.get("id") or "").strip()
        o_date = str(o.get("created_on") or today_str)[:10]
        if not o_code:
            continue
        for li in o.get("line_items") or []:
            if not isinstance(li, dict):
                continue
            sku = str(li.get("sku") or li.get("variant_id") or "").strip()
            qty = _safe_float(li.get("quantity"), 0.0)
            if not sku or qty <= 0:
                continue
            price = _safe_float(li.get("price"), 0.0)
            if price <= 0 or sku not in sapo_unit_by_sku:
                continue
            unit = sapo_unit_by_sku[sku]
            sales_rows.append([o_code, o_date, sku, str(li.get("name") or sku).strip(), unit, qty, round(qty * price, 2), "", retailer])

    if not stock_rows:
        raise ValueError(f"Cửa hàng Sapo '{retailer}' chưa có danh sách hàng hóa.")

    if previous_sales_bytes is not None:
        sapo_headers, final_sapo_rows = merge_sales_xlsx_bytes(
            previous_sales_bytes,
            sales_rows,
            overlap_from_date=from_date_str,
            retention_cutoff_date=retention_cutoff_str,
            default_branch=retailer,
        )
    else:
        sapo_headers = ["Mã hóa đơn", "Thời gian", "Mã hàng", "Tên hàng", "ĐVT", "Số lượng", "Thành tiền", "Chi nhánh"]
        final_sapo_rows = [[*row[:7], row[8]] for row in sales_rows]

    if not final_sapo_rows:
        raise ValueError(f"Không tìm thấy đơn hàng hoàn thành có đủ giá bán trong {lookback} ngày gần nhất trên Sapo '{retailer}'.")

    sapo_sold_skus = {str(r[2]).strip() for r in final_sapo_rows if len(r) >= 3 and str(r[2]).strip()}
    filtered_sapo_stock = [[*row, retailer] for row in stock_rows if str(row[0]).strip() in sapo_sold_skus]

    sales_bytes = _build_xlsx_bytes("HoaDon", sapo_headers, final_sapo_rows)
    stock_bytes = _build_xlsx_bytes(
        "TonKho",
        ["Mã hàng", "Tên hàng", "ĐVT", "Có thể bán", "Đang về", "Ngày chốt tồn", "Chi nhánh"],
        filtered_sapo_stock,
    )
    return "live", (f"sapo_{retailer}_sales.xlsx", sales_bytes), (f"sapo_{retailer}_stock.xlsx", stock_bytes), None
