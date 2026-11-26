"""Self-contained EMVCo / NAPAS 247 VietQR payload builder and offline SVG QR renderer."""
from __future__ import annotations

import base64
import re
import unicodedata

from reportlab.graphics.barcode import qrencoder

# Official 6-digit NAPAS bank BINs for major Vietnamese banks
BANK_BIN_MAP: dict[str, str] = {
    "mbbank": "970422",
    "mb": "970422",
    "quandoi": "970422",
    "vietcombank": "970436",
    "vcb": "970436",
    "techcombank": "970407",
    "tcb": "970407",
    "bidv": "970418",
    "vietinbank": "970415",
    "icb": "970415",
    "acb": "970416",
    "vpbank": "970432",
    "vpb": "970432",
    "tpbank": "970423",
    "tpb": "970423",
    "agribank": "970405",
    "vba": "970405",
    "sacombank": "970403",
    "stb": "970403",
    "vib": "970441",
    "hdbank": "970437",
    "hdb": "970437",
    "msb": "970426",
    "maritimebank": "970426",
    "ocb": "970448",
    "shb": "970443",
    "eximbank": "970431",
    "eib": "970431",
    "lpbank": "970449",
    "lienvietpostbank": "970449",
    "seabank": "970440",
    "namabank": "970428",
    "nab": "970428",
    "abbank": "970425",
    "bacabank": "970409",
    "ncb": "970419",
    "scb": "970429",
    "vietbank": "970433",
    "pvcombank": "970412",
    "kienlongbank": "970452",
    "saigonbank": "970400",
    "shinhanbank": "970424",
    "shinhan": "970424",
    "wooribank": "970457",
    "timo": "963388",
    "cake": "546034",
    "ubank": "546035",
}


def _strip_accents_ascii(text: str) -> str:
    """Fold Vietnamese diacritics to clean printable ASCII safe for EMVCo TLV fields."""
    replaced = text.replace("đ", "d").replace("Đ", "D")
    nfkd = unicodedata.normalize("NFKD", replaced)
    ascii_only = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"[^\x20-\x7E]", "", ascii_only).strip()


def _tlv(tag: str, value: str) -> str:
    return f"{tag}{len(value):02d}{value}"


def crc16_ccitt_false(data: bytes) -> int:
    """Compute EMVCo CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF, no reflection/XOR)."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def resolve_bank_bin(bank_name: str, explicit_bin: str = "") -> str:
    """Resolve 6-digit NAPAS BIN from explicit env override or Vietnamese bank name."""
    cleaned_bin = re.sub(r"\D+", "", explicit_bin or "")
    if len(cleaned_bin) == 6:
        return cleaned_bin

    raw_digits = re.sub(r"\D+", "", bank_name or "")
    if len(raw_digits) == 6:
        return raw_digits

    key = re.sub(r"[^a-z0-9]+", "", _strip_accents_ascii(bank_name or "").lower())
    if key in BANK_BIN_MAP:
        return BANK_BIN_MAP[key]
    for alias, bin_code in BANK_BIN_MAP.items():
        if alias in key:
            return bin_code
    # Safe default MB Bank BIN when local sample bank is configured
    return "970422"


def build_vietqr_emv_payload(
    *,
    bank_bin: str,
    account_no: str,
    amount_vnd: int,
    description: str,
) -> str:
    """Construct a spec-compliant EMVCo / NAPAS 247 VietQR transfer payload string."""
    clean_bin = re.sub(r"\D+", "", bank_bin)[:6]
    clean_acct = re.sub(r"[^A-Za-z0-9]", "", account_no)[:32]
    clean_desc = _strip_accents_ascii(description)[:50]

    beneficiary = _tlv("00", clean_bin) + _tlv("01", clean_acct)
    merchant_account = (
        _tlv("00", "A000000727")
        + _tlv("01", beneficiary)
        + _tlv("02", "QRIBFTTA")
    )

    parts = [
        _tlv("00", "01"),  # Payload Format Indicator
        _tlv("01", "12" if amount_vnd > 0 else "11"),  # 12 = Dynamic (fixed amount)
        _tlv("38", merchant_account),  # NAPAS 247 VietQR
        _tlv("53", "704"),  # VND
    ]
    if amount_vnd > 0:
        parts.append(_tlv("54", str(int(amount_vnd))))
    parts.append(_tlv("58", "VN"))
    if clean_desc:
        parts.append(_tlv("62", _tlv("08", clean_desc)))

    unsigned = "".join(parts) + "6304"
    crc = crc16_ccitt_false(unsigned.encode("utf-8"))
    return f"{unsigned}{crc:04X}"


def render_qr_svg_data_uri(payload: str, *, quiet_zone: int = 4) -> str:
    """Render an ISO/IEC 18004 QR code as a compact base64 SVG data URI (zero external deps)."""
    qr = qrencoder.QRCode(None, qrencoder.QRErrorCorrectLevel.M)
    qr.addData(payload)
    qr.make()

    count = int(qr.moduleCount)
    total_size = count + quiet_zone * 2
    path_chunks: list[str] = []
    for row in range(count):
        y = row + quiet_zone
        for col in range(count):
            if qr.isDark(row, col):
                x = col + quiet_zone
                path_chunks.append(f"M{x},{y}h1v1h-1z")

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_size} {total_size}" '
        f'width="240" height="240" shape-rendering="crispEdges">'
        f'<rect width="100%" height="100%" fill="#FFFFFF"/>'
        f'<path fill="#111C16" d="{"".join(path_chunks)}"/>'
        f"</svg>"
    )
    encoded = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"
