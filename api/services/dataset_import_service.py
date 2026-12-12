"""Shared Milestone 2 import preparation, preview staging, atomic commit, rollback, and pruning service."""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import hashlib
import io
from typing import Any, Literal
import uuid

from fastapi import HTTPException, status
import openpyxl
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from api.auth import as_utc
from api.config import Settings
from api.models import (
    AnalysisSnapshot,
    DatasetAuditLog,
    DatasetPreviewSession,
    DatasetUpload,
    PosConnection,
    PurchaseOrder,
    Store,
    StoreSkuOverride,
    User,
    utcnow,
)
from api.schemas import (
    DatasetHistoryItemOut,
    DatasetRollbackOut,
    DatasetUploadActionOut,
    DatasetUploadOut,
    ImportPreviewOut,
)
from api.services.dataset_merge_service import (
    SalesMergeResult,
    merge_sales_datasets,
    xlsx_bytes_to_sanitized_csv_bytes,
)
from api.services.engine_adapter import AnalysisBundle, run_upload_analysis
from api.services.pos_adapters import (
    NormalizedFileResult,
    canonicalize_column_mapping,
    normalize_pos_file_with_metadata,
    sanitize_filename,
)
from api.services.storage_service import (
    delete_preview_bundle,
    delete_upload_storage_dir,
    persist_preview_bundle,
    persist_upload_bundle,
    read_persisted_upload_file,
    read_preview_bundle_file,
)
from api.services.trial_service import activate_trial_if_pending
from src.cleaner import _parse_date
from src.spreadsheet_security import sanitize_spreadsheet_cell, sanitize_spreadsheet_text

PREVIEW_TTL_MINUTES = 30
DEFAULT_KEEP_VERSIONS = 10
VALID_UPDATE_SCOPES = {"all", "sales_only", "stock_only", "terms_only"}
OPEN_PO_STATUSES = {"draft", "open", "confirmed", "sent", "partially_received"}


@dataclass
class PreparedImportResult:
    """Normalized, merged, analyzed import bundle ready for either staging or direct commit."""

    norm_pos: str
    import_mode: str
    update_scope: str
    branch: str | None
    stock_date: str | None
    sales_coverage_start: str | None
    sales_coverage_end: str | None
    coverage_status: str
    readiness_status: str
    readiness_label: str
    observed_sales_days: int
    complete_months_count: int
    prev_upload: DatasetUpload | None
    prev_is_demo: bool
    prev_pos_source: str | None
    filenames: dict[str, str]
    disk_files: dict[str, tuple[str, bytes]]
    staged_bundle_sha256: str
    bundle: AnalysisBundle
    import_summary_json: dict[str, Any]
    blocking_conflicts: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    supplied_mappings: dict[str, Any] | None = None
    has_terms_mapping_update: bool = False
    dropped_pii_columns_count: int = 0
    will_pause_kiotviet_auto_sync: bool = False
    will_cleanup_demo_data: bool = False
    can_commit: bool = False


def persist_bytes_matching_extension(orig_name: str, canonical_xlsx_bytes: bytes) -> bytes:
    """Persist sanitized canonical CSV if original file was .csv, else normalized .xlsx."""
    if orig_name.lower().endswith(".csv"):
        return xlsx_bytes_to_sanitized_csv_bytes(canonical_xlsx_bytes)
    return canonical_xlsx_bytes


def compute_staged_bundle_sha256(disk_files: dict[str, tuple[str, bytes]]) -> str:
    """Compute a deterministic integrity hash over sanitized staged files."""
    hasher = hashlib.sha256()
    for kind in sorted(disk_files.keys()):
        fname, content = disk_files[kind]
        safe_name = sanitize_filename(fname)
        hasher.update(kind.encode("utf-8"))
        hasher.update(b":")
        hasher.update(safe_name.encode("utf-8"))
        hasher.update(b":")
        hasher.update(str(len(content)).encode("ascii"))
        hasher.update(b":")
        hasher.update(content)
        hasher.update(b"\n")
    return hasher.hexdigest()


def build_snapshot_from_dict(
    store_id: int,
    upload_id: int,
    snap_dict: dict[str, Any],
    *,
    short_history_fallback: bool,
) -> AnalysisSnapshot:
    """Build an AnalysisSnapshot ORM record from a serialized snapshot dict."""
    snap = copy.deepcopy(snap_dict or {})
    overview = dict(snap.get("overview") or {})
    monthly_summary = snap.get("monthly_summary") or []
    if isinstance(monthly_summary, list) and monthly_summary:
        overview["monthly_summary"] = monthly_summary
    return AnalysisSnapshot(
        store_id=store_id,
        upload_id=upload_id,
        overview_json=overview,
        sku_summary_json=snap.get("sku_summary") or [],
        forecast_json=snap.get("forecast") or {},
        stock_and_terms_json=snap.get("stock_and_terms") or {},
        short_history_fallback=bool(short_history_fallback),
        created_at=utcnow(),
    )


def merge_store_column_mappings(
    store: Store,
    supplied_mappings: dict[str, Any] | None,
    has_terms: bool,
) -> None:
    """Persist new per-kind column mapping overrides onto the store."""
    if not supplied_mappings:
        return
    updated = copy.deepcopy(store.column_mappings_json or {})
    kinds: tuple[Literal["sales", "stock", "terms"], ...] = (
        ("sales", "stock", "terms") if has_terms else ("sales", "stock")
    )
    for k_kind in kinds:
        kind_map = canonicalize_column_mapping(supplied_mappings, k_kind)
        if kind_map:
            merged_kind = dict(updated.get(k_kind) or {})
            merged_kind.update(kind_map)
            updated[k_kind] = merged_kind
    store.column_mappings_json = updated


def cleanup_demo_store_data(db: Session, store_id: int) -> None:
    """Remove demo PurchaseOrders and POS-* demo SKU overrides when switching to real data."""
    demo_ids = list(
        db.scalars(
            select(DatasetUpload.id).where(
                DatasetUpload.store_id == store_id,
                DatasetUpload.is_demo.is_(True),
            )
        ).all()
    )
    if demo_ids:
        db.execute(
            delete(PurchaseOrder).where(
                PurchaseOrder.store_id == store_id,
                PurchaseOrder.upload_id.in_(demo_ids),
            )
        )
    overrides = db.scalars(
        select(StoreSkuOverride).where(StoreSkuOverride.store_id == store_id)
    ).all()
    for ov in overrides:
        if ov.sku.startswith("POS-"):
            db.delete(ov)


def pause_kiotviet_auto_sync_if_switched(
    db: Session,
    store_id: int,
    target_pos_source: str,
    now_utc: datetime | None = None,
) -> bool:
    """Disable scheduled KiotViet auto-sync when switching to a file/other active source."""
    if (target_pos_source or "").strip().lower() == "kiotviet":
        return False
    conns = db.scalars(
        select(PosConnection).where(
            PosConnection.store_id == store_id,
            PosConnection.auto_sync_enabled.is_(True),
        )
    ).all()
    paused_any = False
    now = now_utc or utcnow()
    for conn in conns:
        if (conn.provider or "").strip().lower() == "kiotviet":
            conn.auto_sync_enabled = False
            conn.updated_at = now
            db.add(conn)
            paused_any = True
    return paused_any


def _will_pause_kiotviet_auto_sync(db: Session, store_id: int, target_pos_source: str) -> bool:
    if (target_pos_source or "").strip().lower() == "kiotviet":
        return False
    active_conn_id = db.scalar(
        select(PosConnection.id)
        .where(
            PosConnection.store_id == store_id,
            PosConnection.provider == "kiotviet",
            PosConnection.auto_sync_enabled.is_(True),
        )
        .limit(1)
    )
    return active_conn_id is not None


def to_upload_action_out(
    upload: DatasetUpload,
    store: Store,
    *,
    ready_skus_count: int,
    short_history_fallback: bool,
    pos_auto_sync_paused: bool = False,
) -> DatasetUploadActionOut:
    base = DatasetUploadOut.model_validate(upload).model_dump()
    return DatasetUploadActionOut(
        **base,
        active_upload_id=store.active_upload_id,
        is_demo_mode=store.is_demo_mode,
        dataset_version=int(store.dataset_version or 1),
        pos_auto_sync_paused=pos_auto_sync_paused,
        ready_skus_count=ready_skus_count,
        short_history_fallback=short_history_fallback,
    )


def _read_prev_upload_and_kind_file(
    *,
    settings: Settings,
    prev_upload: DatasetUpload,
    kind: Literal["sales", "stock", "terms"],
    required: bool,
) -> tuple[str, bytes] | None:
    filenames_map = (
        prev_upload.filenames_json if isinstance(prev_upload.filenames_json, dict) else {}
    )
    orig_name = str(filenames_map.get(kind) or "").strip()
    if not orig_name:
        if required:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Phiên dữ liệu hiện tại không có đủ tệp gốc để cập nhật từng phần.",
            )
        return None
    if not prev_upload.storage_dir:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Không tìm thấy thư mục lưu trữ của dữ liệu hiện tại để cập nhật từng phần.",
        )
    raw = read_persisted_upload_file(
        settings=settings,
        storage_dir=prev_upload.storage_dir,
        orig_name=orig_name,
        kind=kind,
    )
    if raw is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                f"Không đọc được tệp {kind} hiện tại từ kho lưu trữ. "
                "Vui lòng thử lại hoặc tải lên trọn bộ tệp mới."
            ),
        )
    return (orig_name, raw)


def resolve_and_prepare_import(
    *,
    db: Session,
    settings: Settings,
    store: Store,
    sales_payload: tuple[str, bytes] | None,
    stock_payload: tuple[str, bytes] | None,
    terms_payload: tuple[str, bytes] | None,
    pos_source: str,
    branch: str = "",
    stock_date: str = "",
    sales_coverage_start: str = "",
    sales_coverage_end: str = "",
    supplied_mappings: dict[str, Any] | None = None,
    import_mode: Literal["merge_history", "replace_all"] = "merge_history",
    update_scope: Literal["all", "sales_only", "stock_only", "terms_only"] = "all",
    confirm_branch_switch: bool = False,
    confirm_source_switch: bool = False,
    allow_full_invoice_replacement: bool = False,
    allow_conflicts_in_preview: bool = False,
) -> PreparedImportResult:
    """Validate, normalize, merge (or carry forward for partial update), and analyze an import."""
    norm_scope = (update_scope or "all").strip().lower()
    if norm_scope not in VALID_UPDATE_SCOPES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Phạm vi cập nhật dữ liệu không hợp lệ.",
        )

    declared_date: str | None = None
    if (stock_date or "").strip():
        declared_date = _parse_date(stock_date.strip())
        if declared_date is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Ngày chốt tồn chưa đúng định dạng (ví dụ: 25/11/2026).",
            )

    cov_start: str | None = None
    if (sales_coverage_start or "").strip():
        cov_start = _parse_date(sales_coverage_start.strip())
        if cov_start is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Ngày bắt đầu kỳ dữ liệu bán hàng chưa đúng định dạng.",
            )

    cov_end: str | None = None
    if (sales_coverage_end or "").strip():
        cov_end = _parse_date(sales_coverage_end.strip())
        if cov_end is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Ngày kết thúc kỳ dữ liệu bán hàng chưa đúng định dạng.",
            )

    prev_upload: DatasetUpload | None = None
    prev_is_demo = bool(store.is_demo_mode)
    prev_pos_source: str | None = None
    prev_branch: str | None = None
    if store.active_upload_id is not None:
        prev_upload = db.scalar(
            select(DatasetUpload).where(
                DatasetUpload.id == store.active_upload_id,
                DatasetUpload.store_id == store.id,
            )
        )
    if prev_upload is not None:
        prev_is_demo = bool(prev_upload.is_demo or store.is_demo_mode)
        if not prev_is_demo and prev_upload.status == "ready":
            prev_pos_source = prev_upload.pos_source
            prev_branch = prev_upload.branch

    # Enforce file presence rules per update_scope
    if norm_scope == "all":
        if sales_payload is None or stock_payload is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Vui lòng tải lên đầy đủ cả file hóa đơn và file tồn kho.",
            )
    else:
        if prev_upload is None or prev_is_demo or prev_upload.status != "ready":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Cần có dữ liệu cửa hàng đang hoạt động trước khi cập nhật từng phần.",
            )
        if norm_scope == "sales_only" and sales_payload is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Cần tải lên file hóa đơn cho chế độ cập nhật hóa đơn.",
            )
        if norm_scope == "stock_only" and stock_payload is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Cần tải lên file tồn kho cho chế độ cập nhật tồn kho.",
            )
        if norm_scope == "terms_only" and terms_payload is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Cần tải lên file điều kiện nhập cho chế độ cập nhật điều kiện nhập.",
            )

    norm_pos = (pos_source or "kiotviet").strip().lower()
    if norm_scope in ("stock_only", "terms_only") and not (pos_source or "").strip() and prev_pos_source:
        norm_pos = prev_pos_source

    def _effective_mapping(kind: Literal["sales", "stock", "terms"]) -> dict[str, str] | None:
        saved = canonicalize_column_mapping(store.column_mappings_json, kind)
        supplied = canonicalize_column_mapping(supplied_mappings, kind)
        merged = {**saved, **supplied}
        return merged or None

    # Resolve sales, stock, and terms inputs (normalizing only newly uploaded files; preserving persisted files losslessly)
    norm_sales_new: NormalizedFileResult | None = None
    norm_stock_new: NormalizedFileResult | None = None
    norm_terms_new: NormalizedFileResult | None = None

    if sales_payload is not None:
        norm_sales_new = normalize_pos_file_with_metadata(
            sales_payload[0],
            sales_payload[1],
            "sales",
            pos_source=norm_pos,
            column_mapping=_effective_mapping("sales"),
        )
        sales_orig_name = sales_payload[0]
        sales_pair = (norm_sales_new.filename, norm_sales_new.content)
        dropped_sales = len(norm_sales_new.dropped_columns)
    else:
        assert prev_upload is not None
        loaded_sales = _read_prev_upload_and_kind_file(
            settings=settings, prev_upload=prev_upload, kind="sales", required=True
        )
        assert loaded_sales is not None
        sales_orig_name = loaded_sales[0]
        sales_pair = loaded_sales
        dropped_sales = 0

    if stock_payload is not None:
        norm_stock_new = normalize_pos_file_with_metadata(
            stock_payload[0],
            stock_payload[1],
            "stock",
            pos_source=norm_pos,
            column_mapping=_effective_mapping("stock"),
        )
        stock_orig_name = stock_payload[0]
        stock_pair = (norm_stock_new.filename, norm_stock_new.content)
        stock_store_bytes = persist_bytes_matching_extension(stock_orig_name, norm_stock_new.content)
        dropped_stock = len(norm_stock_new.dropped_columns)
    else:
        assert prev_upload is not None
        loaded_stock = _read_prev_upload_and_kind_file(
            settings=settings, prev_upload=prev_upload, kind="stock", required=True
        )
        assert loaded_stock is not None
        stock_orig_name = loaded_stock[0]
        stock_pair = loaded_stock
        stock_store_bytes = loaded_stock[1]
        dropped_stock = 0

    terms_orig_name: str | None = None
    terms_pair: tuple[str, bytes] | None = None
    terms_store_bytes: bytes | None = None
    dropped_terms = 0
    if terms_payload is not None:
        norm_terms_new = normalize_pos_file_with_metadata(
            terms_payload[0],
            terms_payload[1],
            "terms",
            pos_source=norm_pos,
            column_mapping=_effective_mapping("terms"),
        )
        terms_orig_name = terms_payload[0]
        terms_pair = (norm_terms_new.filename, norm_terms_new.content)
        terms_store_bytes = persist_bytes_matching_extension(terms_orig_name, norm_terms_new.content)
        dropped_terms = len(norm_terms_new.dropped_columns)
    elif prev_upload is not None and not prev_is_demo and prev_upload.status == "ready":
        loaded_terms = _read_prev_upload_and_kind_file(
            settings=settings, prev_upload=prev_upload, kind="terms", required=False
        )
        if loaded_terms is not None:
            terms_orig_name = loaded_terms[0]
            terms_pair = loaded_terms
            terms_store_bytes = loaded_terms[1]

    effective_branch = branch.strip() or (prev_branch or "") if norm_scope != "all" else branch.strip()

    # Never infer stock_date from sales_through; carry forward prior stock_date ONLY when stock wasn't re-uploaded.
    if stock_payload is None and declared_date is None and prev_upload is not None:
        declared_date = prev_upload.stock_date

    # Preserve verified coverage bounds across stock_only/terms_only updates unless explicitly overridden
    if norm_scope in ("stock_only", "terms_only") and prev_upload is not None:
        if cov_start is None:
            cov_start = prev_upload.sales_coverage_start
        if cov_end is None:
            cov_end = prev_upload.sales_coverage_end

    # Merge sales history when sales are updated, else carry forward persisted sales unchanged
    merge_result: SalesMergeResult | None = None
    blocking_conflicts: list[dict[str, Any]] = []
    if norm_scope in ("all", "sales_only"):
        assert norm_sales_new is not None
        prev_sales_bytes: bytes | None = None
        if prev_upload is not None and not prev_is_demo and prev_upload.status == "ready":
            prev_filenames = (
                prev_upload.filenames_json if isinstance(prev_upload.filenames_json, dict) else {}
            )
            prev_sales_name = str(prev_filenames.get("sales") or "").strip()
            if prev_sales_name and prev_upload.storage_dir:
                prev_sales_bytes = read_persisted_upload_file(
                    settings=settings,
                    storage_dir=prev_upload.storage_dir,
                    orig_name=prev_sales_name,
                    kind="sales",
                )
                if prev_sales_bytes is None and import_mode == "merge_history":
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail=(
                            "Không đọc được file dữ liệu bán hàng hiện tại từ kho lưu trữ để gộp tự động. "
                            "Vui lòng thử lại sau hoặc dùng tùy chọn thay thế toàn bộ."
                        ),
                    )

        merge_result = merge_sales_datasets(
            prev_sales_bytes=prev_sales_bytes,
            new_sales_bytes=norm_sales_new.content,
            store_id=store.id,
            new_pos_source=norm_pos,
            new_branch=effective_branch,
            prev_pos_source=prev_pos_source,
            prev_branch=prev_branch,
            prev_is_demo=prev_is_demo,
            import_mode=import_mode,
            confirm_branch_switch=confirm_branch_switch,
            confirm_source_switch=confirm_source_switch,
            allow_full_invoice_replacement=allow_full_invoice_replacement,
        )
        blocking_conflicts = [c.to_dict() for c in merge_result.blocking_conflicts]
        if blocking_conflicts and not allow_conflicts_in_preview:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(blocking_conflicts[0]["message"]),
            )
        sales_analysis_pair = (norm_sales_new.filename, merge_result.merged_xlsx_bytes)
        sales_store_bytes = persist_bytes_matching_extension(sales_orig_name, merge_result.merged_xlsx_bytes)
        import_summary_json = merge_result.to_summary_dict()
        extra_warnings = list(merge_result.warnings)
    else:
        sales_analysis_pair = sales_pair
        sales_store_bytes = sales_pair[1]
        prior_summary = (
            dict(prev_upload.import_summary_json or {})
            if prev_upload is not None and isinstance(prev_upload.import_summary_json, dict)
            else {}
        )
        import_summary_json = {
            **prior_summary,
            "import_mode": "partial_update",
            "update_scope": norm_scope,
            "new_invoice_count": 0,
            "new_row_count": 0,
            "duplicate_unchanged_rows": 0,
            "sales_preserved": True,
        }
        extra_warnings = []

    try:
        bundle = run_upload_analysis(
            sales_analysis_pair,
            stock_pair,
            terms_file=terms_pair,
            declared_branch=effective_branch,
            declared_date=declared_date,
            keep_suspected_duplicates=True,
            sales_coverage_start=cov_start,
            sales_coverage_end=cov_end,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    # Strict privacy guarantee: persist ONLY allowlist-normalized files (zero raw PII).
    filenames: dict[str, str] = {"sales": sales_orig_name, "stock": stock_orig_name}
    disk_files: dict[str, tuple[str, bytes]] = {
        "sales": (sales_orig_name, sales_store_bytes),
        "stock": (stock_orig_name, stock_store_bytes),
    }
    if terms_orig_name and terms_store_bytes is not None:
        filenames["terms"] = terms_orig_name
        disk_files["terms"] = (terms_orig_name, terms_store_bytes)

    stock_vals_map = (
        ((bundle.snapshot_dict or {}).get("stock_and_terms") or {}).get("stock_values") or {}
        if isinstance(bundle.snapshot_dict, dict)
        else {}
    )
    confirmed_zero_stock_count = sum(
        1 for val in stock_vals_map.values() if isinstance(val, (int, float)) and float(val) == 0.0
    )
    blank_stock_count = sum(
        1
        for iss in (bundle.reconciliation_issues or [])
        if isinstance(iss, dict) and iss.get("Mã lỗi") == "BLANK_STOCK_CELL"
    )
    import_summary_json["confirmed_zero_stock_count"] = int(confirmed_zero_stock_count)
    import_summary_json["blank_stock_count"] = int(blank_stock_count)

    combined_warnings = list(bundle.warnings)
    if blank_stock_count > 0:
        blank_warn = (
            f"Phát hiện {blank_stock_count} mặt hàng để trống ô Tồn kho. "
            "Hệ thống KHÔNG tự coi ô trống là 0 (hết hàng) để tránh gợi ý nhập sai — "
            "vui lòng điền số 0 nếu mặt hàng thực sự đã hết."
        )
        if blank_warn not in combined_warnings:
            combined_warnings.insert(0, blank_warn)
    for mw in extra_warnings:
        if mw and mw not in combined_warnings:
            combined_warnings.append(mw)
    bundle.warnings = combined_warnings
    if isinstance(bundle.snapshot_dict, dict):
        bundle.snapshot_dict["warnings"] = list(combined_warnings)

    readiness_meta = (
        bundle.snapshot_dict.get("forecast_readiness")
        if isinstance(bundle.snapshot_dict, dict)
        else {}
    ) or {}
    readiness_label = str(readiness_meta.get("readiness_label") or "")
    complete_months_count = int(
        len(((bundle.snapshot_dict.get("forecast") or {}).get("complete_months")) or [])
    )

    dropped_pii_cnt = dropped_sales + dropped_stock + dropped_terms
    will_pause = _will_pause_kiotviet_auto_sync(db, store.id, norm_pos)
    will_cleanup_demo = bool(store.is_demo_mode or prev_is_demo)
    staged_sha = compute_staged_bundle_sha256(disk_files)
    can_commit = (bundle.status == "ready") and (len(blocking_conflicts) == 0)

    return PreparedImportResult(
        norm_pos=norm_pos,
        import_mode=import_mode,
        update_scope=norm_scope,
        branch=bundle.branch or (effective_branch or None),
        stock_date=bundle.stock_date,
        sales_coverage_start=cov_start,
        sales_coverage_end=cov_end,
        coverage_status=bundle.coverage_status,
        readiness_status=bundle.readiness_status,
        readiness_label=readiness_label,
        observed_sales_days=bundle.observed_sales_days,
        complete_months_count=complete_months_count,
        prev_upload=prev_upload,
        prev_is_demo=prev_is_demo,
        prev_pos_source=prev_pos_source,
        filenames=filenames,
        disk_files=disk_files,
        staged_bundle_sha256=staged_sha,
        bundle=bundle,
        import_summary_json=import_summary_json,
        blocking_conflicts=blocking_conflicts,
        warnings=combined_warnings,
        supplied_mappings=supplied_mappings,
        has_terms_mapping_update=terms_payload is not None,
        dropped_pii_columns_count=dropped_pii_cnt,
        will_pause_kiotviet_auto_sync=will_pause,
        will_cleanup_demo_data=will_cleanup_demo,
        can_commit=can_commit,
    )


def _preview_to_out(preview: DatasetPreviewSession) -> ImportPreviewOut:
    summary = dict(preview.preview_summary_json or {})
    issues = list(preview.reconciliation_issues_json or [])
    return ImportPreviewOut(
        preview_id=preview.id,
        status=preview.status,
        base_upload_id=preview.base_upload_id,
        base_dataset_version=int(preview.base_dataset_version or 1),
        bundle_sha256=preview.bundle_sha256,
        pos_source=preview.pos_source,
        import_mode=preview.import_mode,
        update_scope=preview.update_scope,
        branch=preview.branch,
        stock_date=preview.stock_date,
        sales_coverage_start=preview.sales_coverage_start,
        sales_coverage_end=preview.sales_coverage_end,
        coverage_status=preview.coverage_status,
        readiness_status=preview.readiness_status,
        readiness_label=str(summary.get("readiness_label") or ""),
        observed_sales_days=int(summary.get("observed_sales_days") or 0),
        complete_months_count=int(summary.get("complete_months_count") or 0),
        ready_skus_count=int(preview.ready_skus_count or 0),
        bundle_status=preview.bundle_status,
        can_commit=bool(preview.can_commit),
        has_terms_file=bool(preview.has_terms_file),
        inventory_confirmed=bool(preview.inventory_confirmed),
        purchase_terms_confirmed=bool(preview.purchase_terms_confirmed),
        short_history_fallback=bool(preview.short_history_fallback),
        filenames_json=dict(preview.filenames_json or {}),
        import_summary_json=dict(summary.get("import_summary") or {}),
        blocking_conflicts=list(summary.get("blocking_conflicts") or []),
        warnings=list(preview.warnings_json or []),
        reconciliation_issues_count=len(issues),
        reconciliation_issues_sample=issues[:50],
        will_pause_kiotviet_auto_sync=bool(summary.get("will_pause_kiotviet_auto_sync", False)),
        will_cleanup_demo_data=bool(summary.get("will_cleanup_demo_data", False)),
        expires_at=as_utc(preview.expires_at) or utcnow(),
        created_at=as_utc(preview.created_at) or utcnow(),
    )


def create_import_preview(
    *,
    db: Session,
    settings: Settings,
    store: Store,
    user: User,
    sales_payload: tuple[str, bytes] | None,
    stock_payload: tuple[str, bytes] | None,
    terms_payload: tuple[str, bytes] | None,
    pos_source: str,
    branch: str = "",
    stock_date: str = "",
    sales_coverage_start: str = "",
    sales_coverage_end: str = "",
    supplied_mappings: dict[str, Any] | None = None,
    import_mode: Literal["merge_history", "replace_all"] = "merge_history",
    update_scope: Literal["all", "sales_only", "stock_only", "terms_only"] = "all",
    confirm_branch_switch: bool = False,
    confirm_source_switch: bool = False,
    allow_full_invoice_replacement: bool = False,
    now_utc: datetime | None = None,
) -> ImportPreviewOut:
    """Stage normalized import bundle and compute WYSIWYG preview without modifying active data."""
    prepared = resolve_and_prepare_import(
        db=db,
        settings=settings,
        store=store,
        sales_payload=sales_payload,
        stock_payload=stock_payload,
        terms_payload=terms_payload,
        pos_source=pos_source,
        branch=branch,
        stock_date=stock_date,
        sales_coverage_start=sales_coverage_start,
        sales_coverage_end=sales_coverage_end,
        supplied_mappings=supplied_mappings,
        import_mode=import_mode,
        update_scope=update_scope,
        confirm_branch_switch=confirm_branch_switch,
        confirm_source_switch=confirm_source_switch,
        allow_full_invoice_replacement=allow_full_invoice_replacement,
        allow_conflicts_in_preview=True,
    )

    now = as_utc(now_utc) or utcnow()
    expires_at = now + timedelta(minutes=PREVIEW_TTL_MINUTES)
    preview_id = uuid.uuid4().hex
    storage_dir = persist_preview_bundle(
        settings=settings,
        store_id=store.id,
        preview_id=preview_id,
        files=prepared.disk_files,
    )

    preview_summary = {
        "import_summary": prepared.import_summary_json,
        "engine_data_sha256": prepared.bundle.data_sha256,
        "blocking_conflicts": prepared.blocking_conflicts,
        "readiness_label": prepared.readiness_label,
        "observed_sales_days": prepared.observed_sales_days,
        "complete_months_count": prepared.complete_months_count,
        "will_pause_kiotviet_auto_sync": prepared.will_pause_kiotviet_auto_sync,
        "will_cleanup_demo_data": prepared.will_cleanup_demo_data,
        "dropped_pii_columns_count": prepared.dropped_pii_columns_count,
        "prev_is_demo": prepared.prev_is_demo,
        "prev_pos_source": prepared.prev_pos_source,
        "confirm_source_switch": bool(confirm_source_switch),
        "has_terms_mapping_update": prepared.has_terms_mapping_update,
    }

    preview = DatasetPreviewSession(
        id=preview_id,
        store_id=store.id,
        user_id=user.id,
        status="pending",
        base_upload_id=store.active_upload_id,
        base_dataset_version=int(store.dataset_version or 1),
        pos_source=prepared.norm_pos,
        import_mode=prepared.import_mode,
        update_scope=prepared.update_scope,
        branch=prepared.branch,
        stock_date=prepared.stock_date,
        sales_coverage_start=prepared.sales_coverage_start,
        sales_coverage_end=prepared.sales_coverage_end,
        coverage_status=prepared.coverage_status,
        readiness_status=prepared.readiness_status,
        bundle_sha256=prepared.staged_bundle_sha256,
        filenames_json=prepared.filenames,
        storage_dir=storage_dir,
        column_mappings_json=prepared.supplied_mappings or {},
        preview_summary_json=preview_summary,
        snapshot_json=prepared.bundle.snapshot_dict,
        warnings_json=prepared.warnings,
        reconciliation_issues_json=prepared.bundle.reconciliation_issues,
        can_commit=prepared.can_commit,
        bundle_status=prepared.bundle.status,
        has_terms_file=prepared.bundle.has_terms_file,
        inventory_confirmed=prepared.bundle.inventory_confirmed,
        purchase_terms_confirmed=prepared.bundle.purchase_terms_confirmed,
        short_history_fallback=prepared.bundle.short_history_fallback,
        ready_skus_count=len(prepared.bundle.ready_skus),
        expires_at=expires_at,
        created_at=now,
    )
    db.add(preview)
    db.commit()
    db.refresh(preview)
    return _preview_to_out(preview)


def build_import_error_report_xlsx(
    *,
    title: str,
    pos_source: str,
    update_scope: str,
    branch: str | None,
    stock_date: str | None,
    coverage_status: str,
    readiness_status: str,
    warnings: list[Any],
    reconciliation_issues: list[Any],
    blocking_conflicts: list[Any] | None = None,
) -> bytes:
    """Export sanitized, zero-PII diagnostic workbook for preview or upload issues."""
    wb = openpyxl.Workbook()
    try:
        ws_sum = wb.active
        ws_sum.title = "TongQuanKiemTra"
        ws_sum.append([sanitize_spreadsheet_cell(title, preserve_numbers=False)])
        ws_sum.append(["Muc", "Gia tri"])
        summary_rows = [
            ("Nguon du lieu", pos_source),
            ("Pham vi cap nhat", update_scope),
            ("Chi nhanh", branch or ""),
            ("Ngay chot ton", stock_date or ""),
            ("Do day du ky", coverage_status),
            ("Muc san sang du bao", readiness_status),
            ("So canh bao", len(warnings)),
            ("So dong can kiem tra", len(reconciliation_issues)),
            ("So xung dot chan", len(blocking_conflicts or [])),
        ]
        for k, v in summary_rows:
            ws_sum.append(
                [
                    sanitize_spreadsheet_text(k),
                    sanitize_spreadsheet_cell(v, preserve_numbers=True),
                ]
            )

        ws_err = wb.create_sheet("DongCanKiemTra")
        ws_err.append(["Loai", "Tep nguon", "Dong", "Ma hang", "Noi dung can xu ly"])

        for conflict in blocking_conflicts or []:
            c_dict = conflict if isinstance(conflict, dict) else {"message": str(conflict)}
            ws_err.append(
                [
                    sanitize_spreadsheet_text("Xung dot chan"),
                    sanitize_spreadsheet_text(""),
                    sanitize_spreadsheet_text(""),
                    sanitize_spreadsheet_text(c_dict.get("sku") or c_dict.get("invoice_id") or ""),
                    sanitize_spreadsheet_text(c_dict.get("message") or ""),
                ]
            )

        for warn in warnings:
            ws_err.append(
                [
                    sanitize_spreadsheet_text("Canh bao"),
                    sanitize_spreadsheet_text(""),
                    sanitize_spreadsheet_text(""),
                    sanitize_spreadsheet_text(""),
                    sanitize_spreadsheet_text(warn),
                ]
            )

        for issue in reconciliation_issues:
            if not isinstance(issue, dict):
                continue
            row_val = issue.get("Dòng")
            if row_val is None:
                row_val = issue.get("row")
            ws_err.append(
                [
                    sanitize_spreadsheet_text("Doi chieu du lieu"),
                    sanitize_spreadsheet_text(issue.get("File") or issue.get("file") or ""),
                    sanitize_spreadsheet_cell(row_val, preserve_numbers=True),
                    sanitize_spreadsheet_text(issue.get("Mã hàng") or issue.get("sku") or ""),
                    sanitize_spreadsheet_text(issue.get("Cần xử lý") or issue.get("message") or ""),
                ]
            )

        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()
    finally:
        wb.close()


def _commit_idempotent_reply(
    *,
    db: Session,
    store: Store,
    preview: DatasetPreviewSession,
    now_audit_paused: bool = False,
) -> DatasetUploadActionOut:
    existing_upload = db.scalar(
        select(DatasetUpload).where(
            DatasetUpload.id == preview.committed_upload_id,
            DatasetUpload.store_id == store.id,
        )
    )
    if existing_upload is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Dữ liệu của lần xác nhận trước không còn khả dụng.",
        )
    return to_upload_action_out(
        existing_upload,
        store,
        ready_skus_count=int(preview.ready_skus_count or 0),
        short_history_fallback=bool(preview.short_history_fallback),
        pos_auto_sync_paused=now_audit_paused,
    )


def commit_import_preview(
    *,
    db: Session,
    settings: Settings,
    store: Store,
    user: User,
    preview_id: str,
    expected_dataset_version: int | None = None,
    expected_bundle_sha256: str | None = None,
    idempotency_key: str | None = None,
    now_utc: datetime | None = None,
) -> DatasetUploadActionOut:
    """Atomically validate and activate a staged preview session with version & SHA-256 guards."""
    preview = db.scalar(
        select(DatasetPreviewSession).where(
            DatasetPreviewSession.id == preview_id,
            DatasetPreviewSession.store_id == store.id,
        )
    )
    if preview is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy phiên xem trước dữ liệu này.",
        )

    req_idem_key = (idempotency_key or "").strip() or None
    now = as_utc(now_utc) or utcnow()

    # 1 & 2. Committed idempotency vs non-pending state
    if preview.status == "committed" and preview.committed_upload_id is not None:
        if req_idem_key and preview.idempotency_key and req_idem_key == preview.idempotency_key:
            return _commit_idempotent_reply(db=db, store=store, preview=preview)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Phiên xem trước này đã được xác nhận trước đó.",
        )

    expires_at = as_utc(preview.expires_at)
    if preview.status == "expired" or (expires_at is not None and now > expires_at):
        if preview.status == "pending":
            preview.status = "expired"
            db.add(preview)
            db.commit()
        delete_preview_bundle(
            settings=settings,
            storage_dir=preview.storage_dir,
            filenames_map=preview.filenames_json,
        )
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Phiên kiểm tra trước khi cập nhật đã hết hạn (30 phút). Vui lòng tải kiểm tra lại.",
        )

    if preview.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Phiên xem trước này đã bị thay thế bởi bản cập nhật mới hơn.",
        )

    # 3. Blocking conflicts & readiness checks
    summary = dict(preview.preview_summary_json or {})
    blocking = list(summary.get("blocking_conflicts") or [])
    if blocking:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(blocking[0].get("message") or "Còn xung đột dữ liệu cần xử lý trước khi xác nhận."),
        )
    if not preview.can_commit or preview.bundle_status != "ready":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Bộ dữ liệu xem trước chưa sẵn sàng kích hoạt. Vui lòng kiểm tra báo cáo lỗi.",
        )

    # 4. Version & SHA-256 optimistic concurrency guards
    if (
        expected_dataset_version is not None
        and int(expected_dataset_version) != int(preview.base_dataset_version)
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Phiên bản dữ liệu kỳ vọng không khớp với phiên bản của bản xem trước.",
        )

    if int(store.dataset_version or 1) != int(preview.base_dataset_version):
        preview.status = "superseded"
        db.add(preview)
        db.commit()
        delete_preview_bundle(
            settings=settings,
            storage_dir=preview.storage_dir,
            filenames_map=preview.filenames_json,
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Dữ liệu cửa hàng đã được cập nhật ở một phiên khác sau khi bạn xem trước. "
                "Vui lòng tải và kiểm tra lại để tránh ghi đè ngoài ý muốn."
            ),
        )

    if expected_bundle_sha256 and expected_bundle_sha256.strip() != preview.bundle_sha256:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Mã kiểm tra toàn vẹn của bộ tệp không khớp với bản đã xem trước.",
        )

    # 5. Re-read staged files and verify SHA-256 integrity
    filenames_map = dict(preview.filenames_json or {})
    staged_files: dict[str, tuple[str, bytes]] = {}
    for kind, orig_name in filenames_map.items():
        name_str = str(orig_name or "").strip()
        if not name_str:
            continue
        raw_bytes = read_preview_bundle_file(
            settings=settings,
            storage_dir=preview.storage_dir,
            orig_name=name_str,
            kind=str(kind),
        )
        if raw_bytes is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Không tìm thấy đầy đủ tệp tạm của phiên xem trước. Vui lòng xem trước lại.",
            )
        staged_files[str(kind)] = (name_str, raw_bytes)

    if not staged_files or compute_staged_bundle_sha256(staged_files) != preview.bundle_sha256:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Dữ liệu tạm của phiên xem trước đã bị thay đổi hoặc không toàn vẹn.",
        )

    # 6. Persist permanent upload, snapshot, and execute atomic conditional updates
    snap_dict = dict(preview.snapshot_json or {})
    bundle_sha_for_upload = str(summary.get("engine_data_sha256") or preview.bundle_sha256)
    upload = DatasetUpload(
        store_id=store.id,
        pos_source=preview.pos_source,
        is_demo=False,
        status=preview.bundle_status,
        data_sha256=bundle_sha_for_upload,
        filenames_json=filenames_map,
        storage_dir="",
        has_terms_file=bool(preview.has_terms_file),
        inventory_confirmed=bool(preview.inventory_confirmed),
        purchase_terms_confirmed=bool(preview.purchase_terms_confirmed),
        reconciliation_issues_json=list(preview.reconciliation_issues_json or []),
        warnings_json=list(preview.warnings_json or []),
        import_mode=preview.import_mode,
        import_summary_json=dict(summary.get("import_summary") or {}),
        branch=preview.branch,
        stock_date=preview.stock_date,
        update_scope=preview.update_scope,
        sales_coverage_start=preview.sales_coverage_start,
        sales_coverage_end=preview.sales_coverage_end,
        coverage_status=preview.coverage_status,
        readiness_status=preview.readiness_status,
        created_at=now,
    )
    db.add(upload)
    db.flush()

    permanent_dir = persist_upload_bundle(
        settings=settings,
        store_id=store.id,
        upload_id=upload.id,
        files=staged_files,
    )
    upload.storage_dir = permanent_dir
    db.add(
        build_snapshot_from_dict(
            store.id,
            upload.id,
            snap_dict,
            short_history_fallback=bool(preview.short_history_fallback),
        )
    )

    was_demo_before_commit = bool(store.is_demo_mode or summary.get("prev_is_demo"))
    res_preview = db.execute(
        update(DatasetPreviewSession)
        .where(
            DatasetPreviewSession.id == preview.id,
            DatasetPreviewSession.store_id == store.id,
            DatasetPreviewSession.status == "pending",
        )
        .values(
            status="committed",
            committed_upload_id=upload.id,
            idempotency_key=req_idem_key,
            committed_at=now,
        )
    )
    res_store = db.execute(
        update(Store)
        .where(
            Store.id == store.id,
            Store.dataset_version == preview.base_dataset_version,
        )
        .values(
            active_upload_id=upload.id,
            dataset_version=int(preview.base_dataset_version) + 1,
            is_demo_mode=False,
            pos_source=preview.pos_source,
        )
    )
    if res_preview.rowcount != 1 or res_store.rowcount != 1:
        db.rollback()
        delete_upload_storage_dir(
            settings=settings,
            storage_dir=permanent_dir,
            filenames_map=filenames_map,
        )
        fresh_preview = db.scalar(
            select(DatasetPreviewSession).where(
                DatasetPreviewSession.id == preview_id,
                DatasetPreviewSession.store_id == store.id,
            )
        )
        if (
            fresh_preview is not None
            and fresh_preview.status == "committed"
            and fresh_preview.committed_upload_id is not None
            and req_idem_key
            and fresh_preview.idempotency_key == req_idem_key
        ):
            db.refresh(store)
            return _commit_idempotent_reply(db=db, store=store, preview=fresh_preview)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Dữ liệu cửa hàng vừa được thay đổi đồng thời. Vui lòng xem trước lại.",
        )

    db.refresh(store)
    db.refresh(preview)

    # 7. Atomic post-activation cleanup & audit
    merge_store_column_mappings(
        store,
        preview.column_mappings_json or None,
        has_terms=bool(summary.get("has_terms_mapping_update")),
    )
    if was_demo_before_commit:
        cleanup_demo_store_data(db, store.id)

    pos_auto_sync_paused = pause_kiotviet_auto_sync_if_switched(
        db, store.id, preview.pos_source, now_utc=now
    )
    db.execute(
        update(DatasetPreviewSession)
        .where(
            DatasetPreviewSession.store_id == store.id,
            DatasetPreviewSession.id != preview.id,
            DatasetPreviewSession.status == "pending",
        )
        .values(status="superseded")
    )
    activate_trial_if_pending(db, settings, store, now_utc=now)

    prev_pos = summary.get("prev_pos_source")
    audit_action = (
        "source_switch"
        if (
            not summary.get("prev_is_demo")
            and prev_pos
            and str(prev_pos) != preview.pos_source
            and bool(summary.get("confirm_source_switch"))
        )
        else ("replace_all" if preview.import_mode == "replace_all" else "upload_commit")
    )
    import_sum = dict(summary.get("import_summary") or {})
    db.add(
        DatasetAuditLog(
            store_id=store.id,
            user_id=user.id,
            action=audit_action,
            upload_id=upload.id,
            previous_upload_id=preview.base_upload_id,
            pos_source=preview.pos_source,
            branch=preview.branch,
            details_json={
                "status": preview.bundle_status,
                "preview_id": preview.id,
                "import_mode": preview.import_mode,
                "update_scope": preview.update_scope,
                "new_invoice_count": int(import_sum.get("new_invoice_count") or 0),
                "new_row_count": int(import_sum.get("new_row_count") or 0),
                "duplicate_unchanged_rows": int(import_sum.get("duplicate_unchanged_rows") or 0),
                "cancelled_existing_invoices": int(import_sum.get("cancelled_existing_invoices") or 0),
                "return_rows_added": int(import_sum.get("return_rows_added") or 0),
                "stripped_column_count": int(summary.get("dropped_pii_columns_count") or 0),
                "pos_auto_sync_paused": pos_auto_sync_paused,
            },
            created_at=now,
        )
    )
    db.add(store)
    db.commit()
    db.refresh(upload)
    db.refresh(store)

    delete_preview_bundle(
        settings=settings,
        storage_dir=preview.storage_dir,
        filenames_map=filenames_map,
    )
    prune_old_dataset_versions(db=db, settings=settings, store_id=store.id)

    return to_upload_action_out(
        upload,
        store,
        ready_skus_count=int(preview.ready_skus_count or 0),
        short_history_fallback=bool(preview.short_history_fallback),
        pos_auto_sync_paused=pos_auto_sync_paused,
    )


def list_dataset_history(db: Session, store: Store) -> list[DatasetHistoryItemOut]:
    """List tenant dataset uploads annotated with active & rollback eligibility flags."""
    uploads = db.scalars(
        select(DatasetUpload)
        .where(DatasetUpload.store_id == store.id)
        .order_by(DatasetUpload.created_at.desc(), DatasetUpload.id.desc())
    ).all()
    snap_upload_ids = set(
        db.scalars(
            select(AnalysisSnapshot.upload_id).where(AnalysisSnapshot.store_id == store.id)
        ).all()
    )
    items: list[DatasetHistoryItemOut] = []
    for up in uploads:
        is_active = store.active_upload_id == up.id
        can_activate = (not up.is_demo) and up.status == "ready" and (up.id in snap_upload_ids)
        items.append(
            DatasetHistoryItemOut(
                id=up.id,
                store_id=up.store_id,
                pos_source=up.pos_source,
                is_demo=up.is_demo,
                status=up.status,
                import_mode=up.import_mode,
                update_scope=up.update_scope,
                branch=up.branch,
                stock_date=up.stock_date,
                sales_coverage_start=up.sales_coverage_start,
                sales_coverage_end=up.sales_coverage_end,
                coverage_status=up.coverage_status,
                readiness_status=up.readiness_status,
                is_active=is_active,
                can_activate=can_activate,
                filenames_json=dict(up.filenames_json or {}),
                import_summary_json=dict(up.import_summary_json or {}),
                warnings_json=list(up.warnings_json or []),
                reconciliation_issues_count=len(up.reconciliation_issues_json or []),
                created_at=as_utc(up.created_at) or utcnow(),
            )
        )
    return items


def activate_dataset_version(
    *,
    db: Session,
    store: Store,
    user: User,
    upload_id: int,
    now_utc: datetime | None = None,
) -> DatasetRollbackOut:
    """Safely roll back store.active_upload_id to a prior ready real version without deleting open POs."""
    target = db.scalar(
        select(DatasetUpload).where(
            DatasetUpload.id == upload_id,
            DatasetUpload.store_id == store.id,
        )
    )
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy phiên bản dữ liệu này cho cửa hàng.",
        )
    if target.is_demo or target.status != "ready":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Chỉ có thể khôi phục về phiên bản dữ liệu thật đang ở trạng thái sẵn sàng.",
        )

    snap = db.scalar(
        select(AnalysisSnapshot).where(
            AnalysisSnapshot.store_id == store.id,
            AnalysisSnapshot.upload_id == target.id,
        )
    )
    if snap is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Phiên bản này không còn ảnh chụp phân tích để khôi phục.",
        )

    previous_upload_id = store.active_upload_id
    if previous_upload_id == target.id and not bool(store.is_demo_mode):
        return DatasetRollbackOut(
            ok=True,
            active_upload_id=target.id,
            previous_upload_id=previous_upload_id,
            dataset_version=int(store.dataset_version or 1),
            pos_source=target.pos_source,
            already_active=True,
            message="Phiên bản dữ liệu này hiện đang được sử dụng.",
        )

    cur_ver = int(store.dataset_version or 1)
    res_store = db.execute(
        update(Store)
        .where(
            Store.id == store.id,
            Store.dataset_version == cur_ver,
        )
        .values(
            active_upload_id=target.id,
            dataset_version=cur_ver + 1,
            is_demo_mode=False,
            pos_source=target.pos_source,
        )
    )
    if res_store.rowcount != 1:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Dữ liệu cửa hàng vừa được thay đổi đồng thời. Vui lòng tải lại trang.",
        )
    db.refresh(store)

    now = as_utc(now_utc) or utcnow()
    # Flag open POs for review without deleting any order
    open_pos = db.scalars(
        select(PurchaseOrder).where(
            PurchaseOrder.store_id == store.id,
            PurchaseOrder.status.in_(tuple(OPEN_PO_STATUSES)),
        )
    ).all()
    open_po_ids: list[int] = []
    for po in open_pos:
        payload = dict(po.audit_payload_json or {})
        payload["needs_review_after_rollback"] = True
        payload["rollback_target_upload_id"] = target.id
        payload["rollback_flagged_at"] = now.isoformat()
        po.audit_payload_json = payload
        flag_modified(po, "audit_payload_json")
        db.add(po)
        open_po_ids.append(int(po.id))

    pos_auto_sync_paused = pause_kiotviet_auto_sync_if_switched(
        db, store.id, target.pos_source, now_utc=now
    )
    db.execute(
        update(DatasetPreviewSession)
        .where(
            DatasetPreviewSession.store_id == store.id,
            DatasetPreviewSession.status == "pending",
        )
        .values(status="superseded")
    )

    warnings: list[str] = []
    if open_po_ids:
        warnings.append(
            f"Có {len(open_po_ids)} đơn đặt hàng đang mở đã được gắn cờ cần kiểm tra lại sau khi hoàn tác dữ liệu."
        )
    if pos_auto_sync_paused:
        warnings.append(
            "Đã tạm dừng đồng bộ KiotViet tự động vì phiên bản vừa khôi phục dùng dữ liệu tệp tải lên."
        )

    db.add(
        DatasetAuditLog(
            store_id=store.id,
            user_id=user.id,
            action="rollback",
            upload_id=target.id,
            previous_upload_id=previous_upload_id,
            pos_source=target.pos_source,
            branch=target.branch,
            details_json={
                "dataset_version": int(store.dataset_version or 1),
                "open_po_review_count": len(open_po_ids),
                "open_po_ids": open_po_ids,
                "pos_auto_sync_paused": pos_auto_sync_paused,
            },
            created_at=now,
        )
    )
    db.commit()
    db.refresh(store)

    return DatasetRollbackOut(
        ok=True,
        active_upload_id=target.id,
        previous_upload_id=previous_upload_id,
        dataset_version=int(store.dataset_version or 1),
        pos_source=target.pos_source,
        already_active=False,
        pos_auto_sync_paused=pos_auto_sync_paused,
        open_po_review_count=len(open_po_ids),
        open_po_ids=open_po_ids,
        warnings=warnings,
        message=f"Đã khôi phục dữ liệu về phiên bản #{target.id}.",
    )


def purge_expired_previews(
    *,
    db: Session,
    settings: Settings,
    now_utc: datetime | None = None,
) -> int:
    """Mark timed-out preview sessions as expired, delete staged files, and purge old records."""
    now = as_utc(now_utc) or utcnow()
    stale_pending = db.scalars(
        select(DatasetPreviewSession).where(
            DatasetPreviewSession.status == "pending",
            DatasetPreviewSession.expires_at < now,
        )
    ).all()
    purged = 0
    for session_row in stale_pending:
        session_row.status = "expired"
        db.add(session_row)
        delete_preview_bundle(
            settings=settings,
            storage_dir=session_row.storage_dir,
            filenames_map=session_row.filenames_json,
        )
        purged += 1

    cutoff_old = now - timedelta(hours=24)
    old_terminal = db.scalars(
        select(DatasetPreviewSession).where(
            DatasetPreviewSession.status != "pending",
            DatasetPreviewSession.created_at < cutoff_old,
        )
    ).all()
    for row in old_terminal:
        delete_preview_bundle(
            settings=settings,
            storage_dir=row.storage_dir,
            filenames_map=row.filenames_json,
        )
        db.delete(row)

    if stale_pending or old_terminal:
        db.commit()
    return purged


def prune_old_dataset_versions(
    *,
    db: Session,
    settings: Settings,
    store_id: int,
    keep_count: int = DEFAULT_KEEP_VERSIONS,
) -> int:
    """Retain active upload, open-PO uploads, and newest N real uploads; remove older snapshots/files."""
    store = db.scalar(select(Store).where(Store.id == store_id))
    if store is None:
        return 0

    uploads = db.scalars(
        select(DatasetUpload)
        .where(DatasetUpload.store_id == store_id, DatasetUpload.is_demo.is_(False))
        .order_by(DatasetUpload.id.desc())
    ).all()
    if len(uploads) <= keep_count:
        return 0

    protected_ids: set[int] = {up.id for up in uploads[: max(1, int(keep_count))]}
    if store.active_upload_id is not None:
        protected_ids.add(int(store.active_upload_id))

    open_po_upload_ids = db.scalars(
        select(PurchaseOrder.upload_id).where(
            PurchaseOrder.store_id == store_id,
            PurchaseOrder.upload_id.is_not(None),
            PurchaseOrder.status.in_(tuple(OPEN_PO_STATUSES)),
        )
    ).all()
    for uid in open_po_upload_ids:
        if uid is not None:
            protected_ids.add(int(uid))

    to_delete = [up for up in uploads if up.id not in protected_ids]
    if not to_delete:
        return 0

    del_ids = [up.id for up in to_delete]
    for up in to_delete:
        delete_upload_storage_dir(
            settings=settings,
            storage_dir=up.storage_dir,
            filenames_map=up.filenames_json,
        )

    db.execute(
        delete(AnalysisSnapshot).where(
            AnalysisSnapshot.store_id == store_id,
            AnalysisSnapshot.upload_id.in_(del_ids),
        )
    )
    db.execute(
        delete(DatasetUpload).where(
            DatasetUpload.store_id == store_id,
            DatasetUpload.id.in_(del_ids),
        )
    )
    db.commit()
    return len(del_ids)
