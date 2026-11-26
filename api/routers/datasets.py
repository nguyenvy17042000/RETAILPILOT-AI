"""Dataset upload, POS header inspection, and template endpoints."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import threading
from typing import Any, Literal

from fastapi import (
    APIRouter,
    Body,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Request,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from api.auth import (
    as_utc,
    get_app_settings,
    get_current_store,
    require_connectable_subscription,
    require_store_owner,
)
from api.db import get_db
from api.models import (
    AnalysisSnapshot,
    DatasetAuditLog,
    DatasetPreviewSession,
    DatasetUpload,
    PurchaseOrder,
    Store,
    Subscription,
    User,
    utcnow,
)
from api.schemas import (
    DatasetHistoryItemOut,
    DatasetRollbackOut,
    DatasetUploadActionOut,
    DatasetUploadOut,
    DemoModeExitOut,
    HeaderInspectOut,
    ImportPreviewCommitRequest,
    ImportPreviewOut,
    PosSyncRunResponse,
)
from api.services.dataset_import_service import (
    activate_dataset_version,
    build_import_error_report_xlsx,
    build_snapshot_from_dict,
    cleanup_demo_store_data,
    commit_import_preview,
    create_import_preview,
    list_dataset_history,
    merge_store_column_mappings,
    pause_kiotviet_auto_sync_if_switched,
    prune_old_dataset_versions,
    resolve_and_prepare_import,
    to_upload_action_out,
)
from api.services.engine_adapter import AnalysisBundle
from api.services.pos_adapters import (
    MAX_UPLOAD_BYTES,
    canonicalize_column_mapping,
    inspect_file_headers,
    sanitize_filename,
    validate_upload_file,
)
from api.services.rate_limit import enforce_rate_limit
from api.services.storage_service import delete_upload_storage_dir, persist_upload_bundle
from api.services.template_builder import (
    build_sales_template_bytes,
    build_stock_template_bytes,
    build_templates_bundle_zip_bytes,
    build_terms_template_bytes,
)
from api.services.trial_service import activate_trial_if_pending
from src.config import to_long_path

router = APIRouter(prefix="/datasets", tags=["datasets"])

_STORE_UPLOAD_LOCK = threading.Lock()
_STORE_UPLOAD_IN_FLIGHT: set[int] = set()


def _build_snapshot_from_bundle(store_id: int, upload_id: int, bundle: AnalysisBundle) -> AnalysisSnapshot:
    return build_snapshot_from_dict(
        store_id,
        upload_id,
        bundle.snapshot_dict,
        short_history_fallback=bundle.short_history_fallback,
    )


def _to_action_out(
    upload: DatasetUpload,
    store: Store,
    *,
    ready_skus_count: int,
    short_history_fallback: bool,
    pos_auto_sync_paused: bool = False,
) -> DatasetUploadActionOut:
    return to_upload_action_out(
        upload,
        store,
        ready_skus_count=ready_skus_count,
        short_history_fallback=short_history_fallback,
        pos_auto_sync_paused=pos_auto_sync_paused,
    )


async def _read_and_validate_upload(upload: UploadFile) -> tuple[str, bytes]:
    filename = sanitize_filename(upload.filename or "upload.xlsx")
    raw = await upload.read(MAX_UPLOAD_BYTES + 1)
    validate_upload_file(filename, raw)
    return filename, raw


def _parse_column_mappings_json(raw_json: str) -> dict[str, Any] | None:
    stripped = (raw_json or "").strip()
    if not stripped:
        return None
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Cấu hình ghép cột dữ liệu không đúng định dạng.",
        ) from exc
    if not isinstance(parsed, dict):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Cấu hình ghép cột dữ liệu không hợp lệ.",
        )
    return parsed


def _merge_store_column_mappings(
    store: Store,
    supplied_mappings: dict[str, Any] | None,
    has_terms: bool,
) -> None:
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


@router.post("/inspect-headers", response_model=HeaderInspectOut)
async def inspect_headers(
    request: Request,
    file: UploadFile = File(...),
    kind: Literal["sales", "stock", "terms"] = Form(...),
    pos_source: str = Form(default="kiotviet"),
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_connectable_subscription),
) -> HeaderInspectOut:
    """Inspect column headers of an uploaded .xlsx/.csv file and detect missing fields."""
    enforce_rate_limit(
        request,
        bucket="dataset_inspect",
        subject=f"store:{store.id}",
        limit=15,
        window_seconds=60,
        detail="Bạn đang kiểm tra tệp dữ liệu quá nhanh. Vui lòng thử lại sau ít giây.",
    )
    filename, content = await _read_and_validate_upload(file)
    saved_mapping = canonicalize_column_mapping(store.column_mappings_json, kind) or None
    result = inspect_file_headers(
        filename=filename,
        content=content,
        kind=kind,
        pos_source=pos_source,
        saved_mapping=saved_mapping,
    )
    return HeaderInspectOut.model_validate(result)


@router.post("/preview", response_model=ImportPreviewOut)
async def preview_datasets(
    request: Request,
    sales_file: UploadFile | None = File(default=None),
    stock_file: UploadFile | None = File(default=None),
    terms_file: UploadFile | None = File(default=None),
    pos_source: str = Form(default="kiotviet"),
    branch: str = Form(default=""),
    stock_date: str = Form(default=""),
    sales_coverage_start: str = Form(default=""),
    sales_coverage_end: str = Form(default=""),
    column_mappings_json: str = Form(default=""),
    import_mode: Literal["merge_history", "replace_all"] = Form(default="merge_history"),
    update_scope: Literal["all", "sales_only", "stock_only", "terms_only"] = Form(default="all"),
    confirm_branch_switch: bool = Form(default=False),
    confirm_source_switch: bool = Form(default=False),
    allow_full_invoice_replacement: bool = Form(default=False),
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_connectable_subscription),
    db: Session = Depends(get_db),
) -> ImportPreviewOut:
    """Validate, stage, and preview an import without modifying active dashboard or forecast state."""
    enforce_rate_limit(
        request,
        bucket="dataset_upload",
        subject=f"store:{store.id}",
        limit=15,
        window_seconds=60,
        detail="Bạn kiểm tra tệp dữ liệu quá nhiều lần trong 1 phút. Vui lòng đợi ít giây rồi thử lại.",
    )
    sales_payload = (
        await _read_and_validate_upload(sales_file)
        if sales_file is not None and (sales_file.filename or "").strip()
        else None
    )
    stock_payload = (
        await _read_and_validate_upload(stock_file)
        if stock_file is not None and (stock_file.filename or "").strip()
        else None
    )
    terms_payload = (
        await _read_and_validate_upload(terms_file)
        if terms_file is not None and (terms_file.filename or "").strip()
        else None
    )
    supplied_mappings = _parse_column_mappings_json(column_mappings_json)

    return create_import_preview(
        db=db,
        settings=get_app_settings(request),
        store=store,
        user=_owner,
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
    )


@router.get("/preview/{preview_id}/report")
def download_preview_error_report(
    preview_id: str,
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> Response:
    """Download sanitized zero-PII inspection workbook for a staged preview session."""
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
    summary = dict(preview.preview_summary_json or {})
    xlsx_bytes = build_import_error_report_xlsx(
        title=f"Bao cao kiem tra du lieu truoc khi cap nhat ({preview.id[:8]})",
        pos_source=preview.pos_source,
        update_scope=preview.update_scope,
        branch=preview.branch,
        stock_date=preview.stock_date,
        coverage_status=preview.coverage_status,
        readiness_status=preview.readiness_status,
        warnings=list(preview.warnings_json or []),
        reconciliation_issues=list(preview.reconciliation_issues_json or []),
        blocking_conflicts=list(summary.get("blocking_conflicts") or []),
    )
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="retailpilot_kiem_tra_{preview.id[:8]}.xlsx"',
        },
    )


@router.post("/preview/{preview_id}/commit", response_model=DatasetUploadActionOut)
def commit_preview_dataset(
    preview_id: str,
    request: Request,
    payload: ImportPreviewCommitRequest | None = Body(default=None),
    idempotency_key_header: str | None = Header(default=None, alias="Idempotency-Key"),
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_connectable_subscription),
    db: Session = Depends(get_db),
) -> DatasetUploadActionOut:
    """Atomically activate a previously reviewed import preview session."""
    enforce_rate_limit(
        request,
        bucket="dataset_upload",
        subject=f"store:{store.id}",
        limit=15,
        window_seconds=60,
        detail="Bạn xác nhận cập nhật dữ liệu quá nhanh. Vui lòng đợi ít giây rồi thử lại.",
    )
    eff_idem_key = (
        payload.idempotency_key if payload is not None and payload.idempotency_key else None
    ) or idempotency_key_header

    with _STORE_UPLOAD_LOCK:
        if store.id in _STORE_UPLOAD_IN_FLIGHT:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Đang có một lần cập nhật dữ liệu khác cho cửa hàng này. Vui lòng đợi hoàn tất rồi thử lại.",
            )
        _STORE_UPLOAD_IN_FLIGHT.add(store.id)

    try:
        return commit_import_preview(
            db=db,
            settings=get_app_settings(request),
            store=store,
            user=_owner,
            preview_id=preview_id,
            expected_dataset_version=payload.expected_dataset_version if payload else None,
            expected_bundle_sha256=payload.expected_bundle_sha256 if payload else None,
            idempotency_key=eff_idem_key,
        )
    finally:
        with _STORE_UPLOAD_LOCK:
            _STORE_UPLOAD_IN_FLIGHT.discard(store.id)


@router.post("/upload", response_model=DatasetUploadActionOut)
async def upload_datasets(
    request: Request,
    sales_file: UploadFile | None = File(default=None),
    stock_file: UploadFile | None = File(default=None),
    terms_file: UploadFile | None = File(default=None),
    pos_source: str = Form(default="kiotviet"),
    branch: str = Form(default=""),
    stock_date: str = Form(default=""),
    sales_coverage_start: str = Form(default=""),
    sales_coverage_end: str = Form(default=""),
    column_mappings_json: str = Form(default=""),
    import_mode: Literal["merge_history", "replace_all"] = Form(default="merge_history"),
    update_scope: Literal["all", "sales_only", "stock_only", "terms_only"] = Form(default="all"),
    confirm_branch_switch: bool = Form(default=False),
    confirm_source_switch: bool = Form(default=False),
    allow_full_invoice_replacement: bool = Form(default=False),
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_connectable_subscription),
    db: Session = Depends(get_db),
) -> DatasetUploadActionOut:
    """Normalize POS uploads, safely merge history without PII, run engine analysis, and commit."""
    enforce_rate_limit(
        request,
        bucket="dataset_upload",
        subject=f"store:{store.id}",
        limit=10,
        window_seconds=60,
        detail="Bạn tải tệp dữ liệu lên quá nhiều lần trong 1 phút. Vui lòng đợi ít giây rồi thử lại.",
    )
    sales_payload = (
        await _read_and_validate_upload(sales_file)
        if sales_file is not None and (sales_file.filename or "").strip()
        else None
    )
    stock_payload = (
        await _read_and_validate_upload(stock_file)
        if stock_file is not None and (stock_file.filename or "").strip()
        else None
    )
    terms_payload: tuple[str, bytes] | None = None
    if terms_file is not None and (terms_file.filename or "").strip():
        terms_payload = await _read_and_validate_upload(terms_file)

    supplied_mappings = _parse_column_mappings_json(column_mappings_json)
    settings = get_app_settings(request)

    with _STORE_UPLOAD_LOCK:
        if store.id in _STORE_UPLOAD_IN_FLIGHT:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Đang có một lần cập nhật dữ liệu khác cho cửa hàng này. Vui lòng đợi hoàn tất rồi thử lại.",
            )
        _STORE_UPLOAD_IN_FLIGHT.add(store.id)

    try:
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
            allow_conflicts_in_preview=False,
        )

        now = utcnow()
        bundle = prepared.bundle
        upload = DatasetUpload(
            store_id=store.id,
            pos_source=prepared.norm_pos,
            is_demo=False,
            status=bundle.status,
            data_sha256=bundle.data_sha256,
            filenames_json=prepared.filenames,
            storage_dir="",
            has_terms_file=bundle.has_terms_file,
            inventory_confirmed=bundle.inventory_confirmed,
            purchase_terms_confirmed=bundle.purchase_terms_confirmed,
            reconciliation_issues_json=bundle.reconciliation_issues,
            warnings_json=prepared.warnings,
            import_mode=prepared.import_mode,
            import_summary_json=prepared.import_summary_json,
            branch=prepared.branch,
            stock_date=prepared.stock_date,
            update_scope=prepared.update_scope,
            sales_coverage_start=prepared.sales_coverage_start,
            sales_coverage_end=prepared.sales_coverage_end,
            coverage_status=prepared.coverage_status,
            readiness_status=prepared.readiness_status,
            created_at=now,
        )
        db.add(upload)
        db.flush()

        upload_location = persist_upload_bundle(
            settings=settings,
            store_id=store.id,
            upload_id=upload.id,
            files=prepared.disk_files,
        )
        upload.storage_dir = upload_location
        db.add(_build_snapshot_from_bundle(store.id, upload.id, bundle))

        was_demo_before_commit = bool(store.is_demo_mode or prepared.prev_is_demo)
        pos_auto_sync_paused = False
        if bundle.status == "ready":
            cur_ver = int(store.dataset_version or 1)
            res_store = db.execute(
                update(Store)
                .where(
                    Store.id == store.id,
                    Store.dataset_version == cur_ver,
                )
                .values(
                    active_upload_id=upload.id,
                    dataset_version=cur_ver + 1,
                    is_demo_mode=False,
                    pos_source=prepared.norm_pos,
                )
            )
            if res_store.rowcount != 1:
                db.rollback()
                delete_upload_storage_dir(
                    settings=settings,
                    storage_dir=upload_location,
                    filenames_map=prepared.filenames,
                )
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Dữ liệu cửa hàng vừa được cập nhật đồng thời. Vui lòng thử lại.",
                )
            db.refresh(store)
            if was_demo_before_commit:
                cleanup_demo_store_data(db, store.id)
            pos_auto_sync_paused = pause_kiotviet_auto_sync_if_switched(
                db, store.id, prepared.norm_pos, now_utc=now
            )
            db.execute(
                update(DatasetPreviewSession)
                .where(
                    DatasetPreviewSession.store_id == store.id,
                    DatasetPreviewSession.status == "pending",
                )
                .values(status="superseded")
            )
            activate_trial_if_pending(db, settings, store, now_utc=now)

        merge_store_column_mappings(
            store,
            prepared.supplied_mappings,
            has_terms=prepared.has_terms_mapping_update,
        )
        db.add(store)

        prev_upload = prepared.prev_upload
        audit_action = (
            "source_switch"
            if (
                prev_upload is not None
                and not prepared.prev_is_demo
                and prepared.prev_pos_source != prepared.norm_pos
                and confirm_source_switch
            )
            else ("replace_all" if prepared.import_mode == "replace_all" else "upload_commit")
        )
        import_sum = prepared.import_summary_json
        db.add(
            DatasetAuditLog(
                store_id=store.id,
                user_id=_owner.id,
                action=audit_action,
                upload_id=upload.id,
                previous_upload_id=prev_upload.id if prev_upload is not None else None,
                pos_source=prepared.norm_pos,
                branch=prepared.branch,
                details_json={
                    "status": bundle.status,
                    "import_mode": prepared.import_mode,
                    "update_scope": prepared.update_scope,
                    "new_invoice_count": int(import_sum.get("new_invoice_count") or 0),
                    "new_row_count": int(import_sum.get("new_row_count") or 0),
                    "duplicate_unchanged_rows": int(import_sum.get("duplicate_unchanged_rows") or 0),
                    "cancelled_existing_invoices": int(import_sum.get("cancelled_existing_invoices") or 0),
                    "return_rows_added": int(import_sum.get("return_rows_added") or 0),
                    "stripped_column_count": prepared.dropped_pii_columns_count,
                    "pos_auto_sync_paused": pos_auto_sync_paused,
                },
                created_at=now,
            )
        )

        db.commit()
        db.refresh(upload)
        db.refresh(store)

        prune_old_dataset_versions(db=db, settings=settings, store_id=store.id)

        return _to_action_out(
            upload,
            store,
            ready_skus_count=len(bundle.ready_skus),
            short_history_fallback=bundle.short_history_fallback,
            pos_auto_sync_paused=pos_auto_sync_paused,
        )
    finally:
        with _STORE_UPLOAD_LOCK:
            _STORE_UPLOAD_IN_FLIGHT.discard(store.id)


@router.get("/history", response_model=list[DatasetHistoryItemOut])
def get_dataset_history(
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> list[DatasetHistoryItemOut]:
    """Return store upload history annotated with active state and rollback eligibility."""
    return list_dataset_history(db=db, store=store)


@router.post("/demo", response_model=PosSyncRunResponse)
def activate_demo_dataset(
    request: Request,
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_connectable_subscription),
    db: Session = Depends(get_db),
) -> PosSyncRunResponse:
    """Activate built-in 7.5-month grocery demo dataset for stores without real data yet."""
    enforce_rate_limit(
        request,
        bucket="dataset_demo",
        subject=f"store:{store.id}",
        limit=5,
        window_seconds=60,
        detail="Bạn thao tác chế độ dữ liệu mẫu quá nhanh. Vui lòng thử lại sau ít giây.",
    )
    has_real_ready = (
        db.scalar(
            select(DatasetUpload.id)
            .where(
                DatasetUpload.store_id == store.id,
                DatasetUpload.is_demo.is_(False),
                DatasetUpload.status == "ready",
            )
            .limit(1)
        )
        is not None
    )
    if (store.active_upload_id is not None and not bool(store.is_demo_mode)) or has_real_ready:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cửa hàng đã có dữ liệu thật từ KiotViet hoặc tệp tải lên nên không thể chuyển sang dữ liệu mẫu.",
        )

    if bool(store.is_demo_mode) and store.active_upload_id is not None:
        upload = db.scalar(
            select(DatasetUpload).where(
                DatasetUpload.id == store.active_upload_id,
                DatasetUpload.store_id == store.id,
                DatasetUpload.is_demo.is_(True),
                DatasetUpload.status == "ready",
            )
        )
        snap = (
            db.scalar(
                select(AnalysisSnapshot).where(
                    AnalysisSnapshot.store_id == store.id,
                    AnalysisSnapshot.upload_id == upload.id,
                )
            )
            if upload is not None
            else None
        )
        if upload is not None and snap is not None:
            return PosSyncRunResponse(
                ok=True,
                provider="kiotviet",
                mode="test",
                upload_id=upload.id,
                ready_skus_count=len(snap.sku_summary_json or []),
                synced_at=as_utc(upload.created_at) or utcnow(),
                message="Cửa hàng đang sử dụng bộ dữ liệu tạp hóa mẫu (7,5 tháng).",
            )

    from api.services.pos_scheduler import activate_store_demo_dataset

    return activate_store_demo_dataset(
        db=db,
        settings=get_app_settings(request),
        store=store,
    )


@router.delete("/demo", response_model=DemoModeExitOut)
def exit_demo_dataset(
    request: Request,
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> DemoModeExitOut:
    """Exit sample demo mode and remove demo uploads/snapshots without touching real store data."""
    enforce_rate_limit(
        request,
        bucket="dataset_demo",
        subject=f"store:{store.id}",
        limit=10,
        window_seconds=60,
        detail="Bạn thao tác chế độ dữ liệu mẫu quá nhanh. Vui lòng thử lại sau ít giây.",
    )
    if not bool(store.is_demo_mode):
        return DemoModeExitOut(
            ok=True,
            is_demo_mode=False,
            active_upload_id=store.active_upload_id,
            message="Cửa hàng hiện không ở chế độ dữ liệu mẫu.",
        )

    demo_ids = list(
        db.scalars(
            select(DatasetUpload.id).where(
                DatasetUpload.store_id == store.id,
                DatasetUpload.is_demo.is_(True),
            )
        ).all()
    )
    if demo_ids:
        db.execute(
            delete(PurchaseOrder).where(
                PurchaseOrder.store_id == store.id,
                PurchaseOrder.upload_id.in_(demo_ids),
            )
        )
        db.execute(
            delete(AnalysisSnapshot).where(
                AnalysisSnapshot.store_id == store.id,
                AnalysisSnapshot.upload_id.in_(demo_ids),
            )
        )
        db.execute(
            delete(DatasetUpload).where(
                DatasetUpload.store_id == store.id,
                DatasetUpload.id.in_(demo_ids),
            )
        )

    latest_real_id = db.scalar(
        select(DatasetUpload.id)
        .where(
            DatasetUpload.store_id == store.id,
            DatasetUpload.is_demo.is_(False),
            DatasetUpload.status == "ready",
        )
        .order_by(DatasetUpload.id.desc())
        .limit(1)
    )
    store.is_demo_mode = False
    store.active_upload_id = latest_real_id
    store.dataset_version = int(store.dataset_version or 1) + 1
    db.add(store)
    db.commit()

    return DemoModeExitOut(
        ok=True,
        is_demo_mode=False,
        active_upload_id=store.active_upload_id,
        message="Đã thoát chế độ dữ liệu mẫu. Bạn có thể kết nối KiotViet hoặc tải tệp Excel / CSV của cửa hàng.",
    )


@router.get("", response_model=list[DatasetUploadOut])
def list_datasets(
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> list[DatasetUploadOut]:
    """List all dataset uploads for the authenticated tenant store, newest first."""
    uploads = db.scalars(
        select(DatasetUpload)
        .where(DatasetUpload.store_id == store.id)
        .order_by(DatasetUpload.created_at.desc(), DatasetUpload.id.desc())
    ).all()
    return [DatasetUploadOut.model_validate(item) for item in uploads]


@router.get("/templates-bundle")
def download_templates_bundle() -> Response:
    """Return a ZIP archive containing all 3 harmonized Excel templates plus a quick guide."""
    content = build_templates_bundle_zip_bytes()
    return Response(
        content=content,
        media_type="application/zip",
        headers={
            "Content-Disposition": 'attachment; filename="retailpilot_bo_file_mau.zip"',
        },
    )


@router.get("/templates/{kind}")
def download_template(kind: Literal["sales", "stock", "terms"]) -> Response:
    """Return a harmonized downloadable .xlsx template for sales, stock, or purchase terms."""
    if kind == "sales":
        content = build_sales_template_bytes()
    elif kind == "stock":
        content = build_stock_template_bytes()
    else:
        content = build_terms_template_bytes()

    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="retailpilot_template_{kind}.xlsx"',
        },
    )


@router.post("/{upload_id}/activate", response_model=DatasetRollbackOut)
def activate_dataset(
    upload_id: int,
    request: Request,
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_connectable_subscription),
    db: Session = Depends(get_db),
) -> DatasetRollbackOut:
    """Safely roll back the active dataset version and flag open POs for review."""
    enforce_rate_limit(
        request,
        bucket="dataset_upload",
        subject=f"store:{store.id}",
        limit=15,
        window_seconds=60,
        detail="Bạn chuyển phiên bản dữ liệu quá nhanh. Vui lòng thử lại sau ít giây.",
    )
    with _STORE_UPLOAD_LOCK:
        if store.id in _STORE_UPLOAD_IN_FLIGHT:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Đang có một lần cập nhật dữ liệu khác cho cửa hàng này. Vui lòng đợi hoàn tất rồi thử lại.",
            )
        _STORE_UPLOAD_IN_FLIGHT.add(store.id)

    try:
        return activate_dataset_version(
            db=db,
            store=store,
            user=_owner,
            upload_id=upload_id,
        )
    finally:
        with _STORE_UPLOAD_LOCK:
            _STORE_UPLOAD_IN_FLIGHT.discard(store.id)


@router.get("/{upload_id}/error-report")
def download_upload_error_report(
    upload_id: int,
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> Response:
    """Download sanitized zero-PII diagnostic workbook for a committed dataset upload."""
    upload = db.scalar(
        select(DatasetUpload).where(
            DatasetUpload.id == upload_id,
            DatasetUpload.store_id == store.id,
        )
    )
    if upload is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy bản tải dữ liệu này.",
        )
    xlsx_bytes = build_import_error_report_xlsx(
        title=f"Bao cao kiem tra du lieu phien #{upload.id}",
        pos_source=upload.pos_source,
        update_scope=upload.update_scope,
        branch=upload.branch,
        stock_date=upload.stock_date,
        coverage_status=upload.coverage_status,
        readiness_status=upload.readiness_status,
        warnings=list(upload.warnings_json or []),
        reconciliation_issues=list(upload.reconciliation_issues_json or []),
        blocking_conflicts=[],
    )
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="retailpilot_bao_cao_loi_{upload.id}.xlsx"',
        },
    )
