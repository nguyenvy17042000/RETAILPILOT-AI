"""Dataset upload, POS header inspection, and template endpoints."""
from __future__ import annotations

import copy
import io
import json
import os
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile, status
import openpyxl
import pandas as pd
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from api.auth import (
    as_utc,
    get_app_settings,
    get_current_store,
    require_connectable_subscription,
    require_store_owner,
)
from api.db import get_db
from api.models import AnalysisSnapshot, DatasetUpload, PurchaseOrder, Store, Subscription, User, utcnow
from api.schemas import (
    DatasetUploadActionOut,
    DatasetUploadOut,
    DemoModeExitOut,
    HeaderInspectOut,
    PosSyncRunResponse,
)
from api.services.engine_adapter import AnalysisBundle, run_upload_analysis
from api.services.pos_adapters import (
    MAX_UPLOAD_BYTES,
    canonicalize_column_mapping,
    inspect_file_headers,
    normalize_pos_file,
    sanitize_filename,
    validate_upload_file,
)
from api.services.rate_limit import enforce_rate_limit
from api.services.storage_service import persist_upload_bundle
from api.services.trial_service import activate_trial_if_pending
from src.cleaner import (
    _parse_date,
    export_customer_template_bytes,
    export_inventory_template_bytes,
)
from src.config import to_long_path

router = APIRouter(prefix="/datasets", tags=["datasets"])

_TERMS_TEMPLATE_HEADERS = [
    "Mã hàng",
    "ĐVT",
    "Giá nhập hiện tại",
    "Số ĐVT mỗi kiện",
    "SL đặt tối thiểu",
    "Nhà cung cấp",
    "Thời gian giao (ngày)",
]
_TERMS_TEMPLATE_SAMPLE_ROW = ["HH001", "Thùng", 96000, 1, 2, "NPP Ánh Dương", 1]


def _write_upload_files(
    storage_dir: Path,
    store_id: int,
    upload_id: int,
    files: dict[str, tuple[str, bytes]],
) -> Path:
    """Persist uploaded bytes under <storage_dir>/<store_id>/<upload_id>/ using Windows long paths."""
    target_dir = Path(storage_dir) / str(store_id) / str(upload_id)
    os.makedirs(to_long_path(target_dir), exist_ok=True)
    for kind, (orig_name, content) in files.items():
        safe_name = sanitize_filename(orig_name)
        dest_path = target_dir / f"{kind}_{safe_name}"
        with open(to_long_path(dest_path), "wb") as handle:
            handle.write(content)
    return target_dir


def _build_snapshot_from_bundle(store_id: int, upload_id: int, bundle: AnalysisBundle) -> AnalysisSnapshot:
    snap = copy.deepcopy(bundle.snapshot_dict)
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
        short_history_fallback=bundle.short_history_fallback,
        created_at=utcnow(),
    )


def _to_action_out(
    upload: DatasetUpload,
    store: Store,
    *,
    ready_skus_count: int,
    short_history_fallback: bool,
) -> DatasetUploadActionOut:
    base = DatasetUploadOut.model_validate(upload).model_dump()
    return DatasetUploadActionOut(
        **base,
        active_upload_id=store.active_upload_id,
        is_demo_mode=store.is_demo_mode,
        ready_skus_count=ready_skus_count,
        short_history_fallback=short_history_fallback,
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


def _build_stock_template_bytes() -> bytes:
    """Build stock template using src.cleaner.export_inventory_template_bytes with ĐVT & stock date."""
    sample_skus = pd.DataFrame(
        [
            {"sku": "HH001", "product_name": "Mì Hảo Hảo tôm chua cay (thùng 30 gói)"},
            {"sku": "VM002", "product_name": "Sữa tươi Vinamilk 180ml (lốc 4)"},
        ]
    )
    base_bytes = export_inventory_template_bytes(sample_skus)
    wb = openpyxl.load_workbook(io.BytesIO(base_bytes))
    ws = wb.active
    template_stock_date = "2026-11-01"
    ws.cell(row=1, column=4, value="ĐVT")
    ws.cell(row=1, column=5, value="Ngày chốt tồn")
    ws.cell(row=2, column=3, value=4)
    ws.cell(row=2, column=4, value="Thùng")
    ws.cell(row=2, column=5, value=template_stock_date)
    ws.cell(row=3, column=3, value=6)
    ws.cell(row=3, column=4, value="Lốc")
    ws.cell(row=3, column=5, value=template_stock_date)
    out_buf = io.BytesIO()
    wb.save(out_buf)
    wb.close()
    return out_buf.getvalue()


def _build_terms_template_bytes() -> bytes:
    """Build downloadable purchase-terms .xlsx template with 1 sample grocery row."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Dieu_kien_nhap"
    ws.append(_TERMS_TEMPLATE_HEADERS)
    ws.append(_TERMS_TEMPLATE_SAMPLE_ROW)
    out_buf = io.BytesIO()
    wb.save(out_buf)
    wb.close()
    return out_buf.getvalue()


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


@router.post("/upload", response_model=DatasetUploadActionOut)
async def upload_datasets(
    request: Request,
    sales_file: UploadFile = File(...),
    stock_file: UploadFile = File(...),
    terms_file: UploadFile | None = File(default=None),
    pos_source: str = Form(default="kiotviet"),
    branch: str = Form(default=""),
    stock_date: str = Form(default=""),
    column_mappings_json: str = Form(default=""),
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_connectable_subscription),
    db: Session = Depends(get_db),
) -> DatasetUploadActionOut:
    """Normalize POS uploads, run core engine analysis, and persist tenant upload + snapshot."""
    enforce_rate_limit(
        request,
        bucket="dataset_upload",
        subject=f"store:{store.id}",
        limit=10,
        window_seconds=60,
        detail="Bạn tải tệp dữ liệu lên quá nhiều lần trong 1 phút. Vui lòng đợi ít giây rồi thử lại.",
    )
    sales_name, sales_bytes = await _read_and_validate_upload(sales_file)
    stock_name, stock_bytes = await _read_and_validate_upload(stock_file)
    terms_payload: tuple[str, bytes] | None = None
    if terms_file is not None and (terms_file.filename or "").strip():
        terms_payload = await _read_and_validate_upload(terms_file)

    supplied_mappings = _parse_column_mappings_json(column_mappings_json)

    declared_date: str | None = None
    if stock_date.strip():
        declared_date = _parse_date(stock_date.strip())
        if declared_date is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Ngày chốt tồn chưa đúng định dạng (ví dụ: 25/11/2026).",
            )

    def _effective_mapping(kind: Literal["sales", "stock", "terms"]) -> dict[str, str] | None:
        saved = canonicalize_column_mapping(store.column_mappings_json, kind)
        supplied = canonicalize_column_mapping(supplied_mappings, kind)
        merged = {**saved, **supplied}
        return merged or None

    norm_pos = (pos_source or "kiotviet").strip().lower()
    norm_sales = normalize_pos_file(
        sales_name, sales_bytes, "sales", pos_source=norm_pos, column_mapping=_effective_mapping("sales")
    )
    norm_stock = normalize_pos_file(
        stock_name, stock_bytes, "stock", pos_source=norm_pos, column_mapping=_effective_mapping("stock")
    )
    norm_terms = (
        normalize_pos_file(
            terms_payload[0],
            terms_payload[1],
            "terms",
            pos_source=norm_pos,
            column_mapping=_effective_mapping("terms"),
        )
        if terms_payload is not None
        else None
    )

    bundle = run_upload_analysis(
        norm_sales,
        norm_stock,
        terms_file=norm_terms,
        declared_branch=branch.strip(),
        declared_date=declared_date,
    )

    filenames: dict[str, str] = {"sales": sales_name, "stock": stock_name}
    disk_files: dict[str, tuple[str, bytes]] = {
        "sales": (sales_name, sales_bytes),
        "stock": (stock_name, stock_bytes),
    }
    if terms_payload is not None:
        filenames["terms"] = terms_payload[0]
        disk_files["terms"] = terms_payload

    upload = DatasetUpload(
        store_id=store.id,
        pos_source=norm_pos,
        is_demo=False,
        status=bundle.status,
        data_sha256=bundle.data_sha256,
        filenames_json=filenames,
        storage_dir="",
        has_terms_file=bundle.has_terms_file,
        inventory_confirmed=bundle.inventory_confirmed,
        purchase_terms_confirmed=bundle.purchase_terms_confirmed,
        reconciliation_issues_json=bundle.reconciliation_issues,
        warnings_json=bundle.warnings,
        branch=bundle.branch,
        stock_date=bundle.stock_date,
        created_at=utcnow(),
    )
    db.add(upload)
    db.flush()

    settings = get_app_settings(request)
    upload_location = persist_upload_bundle(
        settings=settings,
        store_id=store.id,
        upload_id=upload.id,
        files=disk_files,
    )
    upload.storage_dir = upload_location

    snapshot = _build_snapshot_from_bundle(store.id, upload.id, bundle)
    db.add(snapshot)

    _merge_store_column_mappings(store, supplied_mappings, has_terms=terms_payload is not None)
    if bundle.status == "ready":
        store.active_upload_id = upload.id
        store.is_demo_mode = False
        store.pos_source = norm_pos
    db.add(store)

    if bundle.status == "ready" and not upload.is_demo:
        activate_trial_if_pending(db, settings, store)

    db.commit()
    db.refresh(upload)
    db.refresh(store)

    return _to_action_out(
        upload,
        store,
        ready_skus_count=len(bundle.ready_skus),
        short_history_fallback=bundle.short_history_fallback,
    )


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
    db.add(store)
    db.commit()

    return DemoModeExitOut(
        ok=True,
        is_demo_mode=False,
        active_upload_id=store.active_upload_id,
        message="Đã thoát chế độ dữ liệu mẫu. Bạn có thể kết nối KiotViet để dùng dữ liệu thật của cửa hàng.",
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


@router.get("/templates/{kind}")
def download_template(kind: Literal["sales", "stock", "terms"]) -> Response:
    """Return a clean downloadable .xlsx template for sales, stock, or purchase terms."""
    if kind == "sales":
        content = export_customer_template_bytes("xlsx")
    elif kind == "stock":
        content = _build_stock_template_bytes()
    else:
        content = _build_terms_template_bytes()

    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="retailpilot_template_{kind}.xlsx"',
        },
    )
