"""Legacy storage PII header scanner and strict-allowlist scrubber for R2 & local uploads."""
from __future__ import annotations

import csv
import io
import os
from pathlib import Path
import re
from typing import Any, Literal
import unicodedata

import openpyxl
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.config import Settings
from api.models import DatasetUpload
from api.services.pos_adapters import (
    _AUXILIARY_ALIASES,
    _KIND_CONFIG,
    _norm_header,
    normalize_pos_file_with_metadata,
)
from api.services.storage_service import read_persisted_upload_file
from src.config import CANONICAL_COLUMN_ALIASES, to_long_path

KNOWN_PII_HEADER_PATTERNS: tuple[str, ...] = (
    "tên khách hàng",
    "khách hàng",
    "số điện thoại",
    "điện thoại",
    "sđt",
    "sdt",
    "địa chỉ",
    "email",
    "mã số thuế",
    "mst",
    "cmnd",
    "cccd",
    "người mua",
    "người nhận",
    "ghi chú",
    "customer name",
    "phone",
    "address",
    "tax id",
)


def _allowed_headers_norm() -> set[str]:
    allowed: set[str] = set()
    for cfg in _KIND_CONFIG.values():
        for hdr in (*cfg["required"], *cfg["optional"]):
            allowed.add(_norm_header(hdr))
    for aux_map in _AUXILIARY_ALIASES.values():
        for hdr in aux_map.keys():
            allowed.add(_norm_header(hdr))
    for aliases in CANONICAL_COLUMN_ALIASES.values():
        for alias in aliases:
            allowed.add(_norm_header(alias))
    return allowed


def _is_pii_header(header: str) -> bool:
    norm = _norm_header(header)
    if not norm:
        return False
    return any(pat in norm for pat in KNOWN_PII_HEADER_PATTERNS)


def _select_header_from_candidates(rows: list[list[Any]]) -> list[str]:
    best: list[str] = []
    for row in rows:
        cleaned = [
            unicodedata.normalize("NFC", str(c or "")).replace("\ufeff", "").strip()
            for c in row
            if str(c or "").strip()
        ]
        if len(cleaned) > len(best):
            best = cleaned
    return best


def _read_header_row_only(filename: str, content: bytes) -> list[str]:
    ext = Path(filename).suffix.lower()
    if ext == ".csv":
        text: str | None = None
        for enc in ("utf-8-sig", "utf-8", "cp1258", "latin1"):
            try:
                text = content.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if not text:
            return []
        non_empty: list[str] = []
        for line in io.StringIO(text):
            if line.strip():
                non_empty.append(line)
                if len(non_empty) >= 15:
                    break
        if not non_empty:
            return []
        sample_rows: list[list[Any]] = []
        for line in non_empty:
            delim = ";" if line.count(";") > line.count(",") else ","
            sample_rows.append(next(csv.reader([line], delimiter=delim), []))
        return _select_header_from_candidates(sample_rows)

    if ext == ".xlsx":
        try:
            wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True, read_only=True)
        except Exception:
            return []
        try:
            ws = wb[wb.sheetnames[0]]
            sample_rows = [list(r) for r in ws.iter_rows(min_row=1, max_row=15, values_only=True)]
            return _select_header_from_candidates(sample_rows)
        finally:
            wb.close()
    return []


def scan_persisted_files_for_pii(
    *,
    settings: Settings,
    db: Session | None = None,
) -> list[dict[str, Any]]:
    """Inspect header rows only of stored files to flag legacy unstripped or PII columns."""
    allowed = _allowed_headers_norm()
    findings: list[dict[str, Any]] = []
    seen_targets: set[str] = set()

    def _inspect_bytes(
        *,
        location_label: str,
        filename: str,
        content: bytes,
        store_id: int | None,
        upload_id: int | None,
        kind: str,
    ) -> None:
        headers = _read_header_row_only(filename, content)
        if not headers:
            return
        unexpected = [h for h in headers if _norm_header(h) not in allowed]
        pii_cols = [h for h in headers if _is_pii_header(h) or (h in unexpected and _is_pii_header(h))]
        if unexpected or pii_cols:
            findings.append(
                {
                    "store_id": store_id,
                    "upload_id": upload_id,
                    "kind": kind,
                    "location": location_label,
                    "unexpected_columns": unexpected,
                    "pii_columns": sorted(set(pii_cols)),
                }
            )

    if db is not None:
        uploads = db.scalars(select(DatasetUpload)).all()
        for up in uploads:
            filenames = up.filenames_json if isinstance(up.filenames_json, dict) else {}
            for kind in ("sales", "stock", "terms"):
                orig_name = str(filenames.get(kind) or "").strip()
                if not orig_name or not up.storage_dir:
                    continue
                target_key = f"{up.storage_dir}/{kind}_{orig_name}"
                seen_targets.add(target_key)
                raw = read_persisted_upload_file(
                    settings=settings,
                    storage_dir=up.storage_dir,
                    orig_name=orig_name,
                    kind=kind,
                )
                if raw:
                    _inspect_bytes(
                        location_label=target_key,
                        filename=orig_name,
                        content=raw,
                        store_id=up.store_id,
                        upload_id=up.id,
                        kind=kind,
                    )

    root = Path(settings.storage_dir)
    if os.path.isdir(to_long_path(root)):
        for dirpath, _dirnames, filenames in os.walk(to_long_path(root)):
            for fname in filenames:
                if not fname.lower().endswith((".xlsx", ".csv")):
                    continue
                full = Path(dirpath) / fname
                full_key = str(full)
                # Try to derive store_id / upload_id from directory hierarchy <root>/<store>/<upload>/<kind>_<name>
                kind = "unknown"
                for prefix in ("sales_", "stock_", "terms_"):
                    if fname.startswith(prefix):
                        kind = prefix[:-1]
                        orig_part = fname[len(prefix) :]
                        alt_key = f"{dirpath}/{kind}_{orig_part}"
                        if alt_key in seen_targets:
                            kind = "__skip__"
                        break
                if kind == "__skip__" or full_key in seen_targets:
                    continue
                try:
                    rel_parts = Path(dirpath).resolve().relative_to(root.resolve()).parts
                except Exception:
                    rel_parts = ()
                s_id = int(rel_parts[0]) if len(rel_parts) >= 1 and rel_parts[0].isdigit() else None
                u_id = int(rel_parts[1]) if len(rel_parts) >= 2 and rel_parts[1].isdigit() else None
                try:
                    with open(to_long_path(full), "rb") as fh:
                        content = fh.read()
                except OSError:
                    continue
                _inspect_bytes(
                    location_label=full_key,
                    filename=fname,
                    content=content,
                    store_id=s_id,
                    upload_id=u_id,
                    kind=kind,
                )

    return findings


def scrub_persisted_file_pii(
    filename: str,
    content: bytes,
    kind: Literal["sales", "stock", "terms"],
    pos_source: str = "excel",
) -> tuple[str, bytes, list[str]]:
    """Strip unmapped/PII columns from a legacy persisted upload file via allowlist normalization."""
    res = normalize_pos_file_with_metadata(
        filename=filename,
        content=content,
        kind=kind,
        pos_source=pos_source,
    )
    return res.filename, res.content, res.dropped_columns
