"""Single-branch automated live POS Sync endpoints (KiotViet Public API)."""
from __future__ import annotations

import urllib.error

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from api.auth import (
    get_app_settings,
    get_current_store,
    require_connectable_subscription,
    require_store_owner,
)
from api.db import get_db
from api.models import PosConnection, Store, Subscription, User, utcnow
from api.schemas import (
    DEFAULT_STORE_NAME,
    KiotVietBranchOut,
    KiotVietSupplierOut,
    PosSyncConfigOut,
    PosSyncConfigUpdateRequest,
    PosSyncDiscoverRequest,
    PosSyncDiscoverResponse,
    PosSyncHistoryEntryOut,
    PosSyncRunResponse,
    PosSyncTestResponse,
    SyncDiagnosticsOut,
)
from api.services.pos_scheduler import (
    PosSyncExecutionError,
    execute_store_pos_sync,
)
from api.services.pos_sync_progress import PosSyncAlreadyRunningError, get_sync_progress
from api.services.pos_sync_service import (
    _format_live_pos_error,
    decrypt_credentials,
    discover_kiotviet_store,
    encrypt_credentials,
    mask_credential_hint,
    test_pos_connection,
)
from api.services.rate_limit import enforce_rate_limit

router = APIRouter(prefix="/pos-sync", tags=["pos-sync"])


def _lookup_cached_branch_name(conn: PosConnection, branch_id: int | None) -> str:
    if branch_id is None or not isinstance(conn.branches_cache_json, list):
        return ""
    for entry in conn.branches_cache_json:
        if not isinstance(entry, dict):
            continue
        try:
            if int(entry.get("id")) == int(branch_id):
                return str(entry.get("name") or "").strip()
        except (TypeError, ValueError):
            continue
    return ""


def _serialize_config(conn: PosConnection | None, settings: object) -> PosSyncConfigOut:
    if conn is None:
        return PosSyncConfigOut()
    creds = decrypt_credentials(conn.encrypted_credentials, settings)  # type: ignore[arg-type]

    branches: list[KiotVietBranchOut] = []
    for raw_b in conn.branches_cache_json or []:
        if not isinstance(raw_b, dict) or raw_b.get("id") is None:
            continue
        try:
            branches.append(KiotVietBranchOut.model_validate(raw_b))
        except Exception:
            continue

    suppliers: list[KiotVietSupplierOut] = []
    for raw_s in conn.suppliers_cache_json or []:
        if not isinstance(raw_s, dict) or raw_s.get("id") is None or not raw_s.get("name"):
            continue
        try:
            suppliers.append(KiotVietSupplierOut.model_validate(raw_s))
        except Exception:
            continue

    last_diag: SyncDiagnosticsOut | None = None
    sync_history: list[PosSyncHistoryEntryOut] = []
    raw_diag = conn.last_sync_diagnostics_json
    if isinstance(raw_diag, dict) and raw_diag:
        raw_hist = raw_diag.get("_sync_history")
        if isinstance(raw_hist, list):
            for entry in raw_hist:
                if not isinstance(entry, dict):
                    continue
                try:
                    sync_history.append(PosSyncHistoryEntryOut.model_validate(entry))
                except Exception:
                    continue
        diag_clean = {k: v for k, v in raw_diag.items() if k != "_sync_history"}
        if diag_clean:
            try:
                last_diag = SyncDiagnosticsOut.model_validate(diag_clean)
            except Exception:
                last_diag = None

    if not sync_history and conn.last_synced_at is not None:
        inferred_type: str = (
            "manual"
            if (last_diag is not None and last_diag.sync_mode == "incremental_14d")
            else "full_backfill"
        )
        inferred_status: str = (
            "failed" if (conn.last_sync_status or "").lower() == "failed" else "success"
        )
        sync_history.append(
            PosSyncHistoryEntryOut(
                synced_at=conn.last_synced_at,
                sync_type="manual" if inferred_type == "manual" else "full_backfill",
                status="failed" if inferred_status == "failed" else "success",
                branch_name=conn.branch_name or (last_diag.branch_name if last_diag else ""),
                synced_skus=int(last_diag.synced_skus) if last_diag else 0,
                message=str(conn.last_sync_message or ""),
            )
        )

    return PosSyncConfigOut(
        provider="sapo" if conn.provider == "sapo" else "kiotviet",
        retailer_name=conn.retailer_name,
        has_credentials=bool(creds.get("client_id") and creds.get("client_secret")),
        has_client_secret=bool(creds.get("client_secret")),
        credential_hint=mask_credential_hint(creds),
        use_test_mode=bool(conn.use_test_mode),
        auto_sync_enabled=bool(conn.auto_sync_enabled),
        sync_hour_vn=int(conn.sync_hour_vn),
        branch_id=conn.branch_id,
        branch_name=conn.branch_name or "",
        branches=branches,
        suppliers=suppliers,
        last_sync_diagnostics=last_diag,
        sync_history=sync_history,
        last_synced_at=conn.last_synced_at,
        last_sync_status=conn.last_sync_status,
        last_sync_message=conn.last_sync_message,
    )


@router.get("/config", response_model=PosSyncConfigOut)
def get_pos_sync_config(
    request: Request,
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    db: Session = Depends(get_db),
) -> PosSyncConfigOut:
    """Return masked single-branch POS API sync configuration for the store (owner-only)."""
    settings = get_app_settings(request)
    conn = db.scalar(select(PosConnection).where(PosConnection.store_id == store.id))
    return _serialize_config(conn, settings)


@router.put("/config", response_model=PosSyncConfigOut)
def update_pos_sync_config(
    payload: PosSyncConfigUpdateRequest,
    request: Request,
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_connectable_subscription),
    db: Session = Depends(get_db),
) -> PosSyncConfigOut:
    """Save single-branch KiotViet / Sapo sync settings with encrypted API credentials."""
    enforce_rate_limit(
        request,
        bucket="pos_sync_config",
        subject=f"store:{store.id}",
        limit=10,
        window_seconds=60,
        detail="Bạn đang lưu cấu hình KiotViet quá nhanh. Vui lòng thử lại sau ít giây.",
    )
    settings = get_app_settings(request)
    conn = db.scalar(select(PosConnection).where(PosConnection.store_id == store.id))
    now = utcnow()
    if conn is None:
        conn = PosConnection(store_id=store.id, updated_at=now)
        db.add(conn)

    prev_branch_id = conn.branch_id
    prev_retailer = (conn.retailer_name or "").strip()

    existing_creds = decrypt_credentials(conn.encrypted_credentials, settings)
    next_cid = (payload.client_id or "").strip() or existing_creds.get("client_id", "")
    next_csec = (payload.client_secret or "").strip() or existing_creds.get("client_secret", "")
    if next_cid or next_csec:
        conn.encrypted_credentials = encrypt_credentials(
            {"client_id": next_cid, "client_secret": next_csec},
            settings,
        )

    if payload.use_test_mode:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Hệ thống chỉ hỗ trợ kết nối trực tiếp gian hàng KiotViet thật, không hỗ trợ chế độ dữ liệu mẫu.",
        )

    conn.provider = payload.provider
    conn.retailer_name = payload.retailer_name.strip()
    conn.use_test_mode = False
    conn.auto_sync_enabled = bool(payload.auto_sync_enabled)
    conn.sync_hour_vn = int(payload.sync_hour_vn)

    if "branch_id" in payload.model_fields_set:
        conn.branch_id = payload.branch_id
        if prev_branch_id != payload.branch_id:
            # Switching branch must trigger a full 12-month backfill on the next sync
            conn.last_sync_status = None
            if "branch_name" not in payload.model_fields_set or payload.branch_name is None:
                conn.branch_name = _lookup_cached_branch_name(conn, payload.branch_id)

    if "branch_name" in payload.model_fields_set and payload.branch_name is not None:
        conn.branch_name = payload.branch_name.strip()
    elif conn.branch_id is not None and not str(conn.branch_name or "").strip():
        conn.branch_name = _lookup_cached_branch_name(conn, conn.branch_id)

    if prev_retailer and conn.retailer_name and prev_retailer.lower() != conn.retailer_name.lower():
        conn.last_sync_status = None

    if (
        not conn.use_test_mode
        and conn.retailer_name
        and (store.name or "").strip() == DEFAULT_STORE_NAME
    ):
        store.name = conn.retailer_name
        db.add(store)

    conn.updated_at = now
    db.commit()
    db.refresh(conn)
    return _serialize_config(conn, settings)


@router.post("/discover", response_model=PosSyncDiscoverResponse)
def discover_store_kiotviet(
    payload: PosSyncDiscoverRequest,
    request: Request,
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_connectable_subscription),
    db: Session = Depends(get_db),
) -> PosSyncDiscoverResponse:
    """Authenticate with KiotViet and discover active branches, suppliers, and catalog size (owner-only)."""
    enforce_rate_limit(
        request,
        bucket="pos_sync_discover",
        subject=f"store:{store.id}",
        limit=10,
        window_seconds=60,
        detail="Bạn kiểm tra kết nối KiotViet quá nhiều lần trong 1 phút. Vui lòng đợi ít giây rồi thử lại.",
    )
    settings = get_app_settings(request)
    conn = db.scalar(select(PosConnection).where(PosConnection.store_id == store.id))
    existing_creds = (
        decrypt_credentials(conn.encrypted_credentials, settings) if conn is not None else {}
    )
    cid = (payload.client_id or "").strip() or existing_creds.get("client_id", "")
    csec = (payload.client_secret or "").strip() or existing_creds.get("client_secret", "")
    if not cid or not csec:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Vui lòng nhập đầy đủ Client ID và Mã bảo mật KiotViet để kiểm tra kết nối.",
        )

    try:
        result = discover_kiotviet_store(
            retailer_name=payload.retailer_name,
            creds={"client_id": cid, "client_secret": csec},
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except urllib.error.HTTPError as exc:
        http_code = (
            status.HTTP_400_BAD_REQUEST
            if exc.code in {400, 401, 403, 404}
            else status.HTTP_502_BAD_GATEWAY
        )
        raise HTTPException(
            status_code=http_code,
            detail=_format_live_pos_error("kiotviet", exc),
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=_format_live_pos_error("kiotviet", exc),
        ) from exc

    if conn is not None:
        conn.branches_cache_json = result["branches"]
        conn.suppliers_cache_json = result["suppliers"]
        flag_modified(conn, "branches_cache_json")
        flag_modified(conn, "suppliers_cache_json")
        conn.updated_at = utcnow()
        db.add(conn)
        db.commit()

    return PosSyncDiscoverResponse.model_validate(result)


@router.post("/test", response_model=PosSyncTestResponse)
def test_store_pos_sync(
    request: Request,
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_connectable_subscription),
    db: Session = Depends(get_db),
) -> PosSyncTestResponse:
    """Verify live KiotViet API handshake (requires real saved credentials)."""
    enforce_rate_limit(
        request,
        bucket="pos_sync_test",
        subject=f"store:{store.id}",
        limit=10,
        window_seconds=60,
        detail="Bạn kiểm tra kết nối KiotViet quá nhiều lần trong 1 phút. Vui lòng đợi ít giây rồi thử lại.",
    )
    settings = get_app_settings(request)
    conn = db.scalar(select(PosConnection).where(PosConnection.store_id == store.id))
    if conn is None or conn.use_test_mode or not (conn.encrypted_credentials or "").strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Chưa cấu hình kết nối KiotViet. Vui lòng nhập Tên gian hàng, Client ID và Mã bảo mật trước khi kiểm tra.",
        )
    provider = conn.provider if conn.provider in {"kiotviet", "sapo"} else "kiotviet"
    retailer = conn.retailer_name or store.name
    creds = decrypt_credentials(conn.encrypted_credentials, settings)

    ok, mode, message = test_pos_connection(
        provider=provider,
        retailer_name=retailer,
        creds=creds,
        use_test_mode=False,
    )
    return PosSyncTestResponse(
        ok=ok,
        provider=provider,
        mode="live" if mode == "live" else "test",
        message=message,
    )


@router.get("/progress")
def get_store_pos_sync_progress(
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
) -> dict[str, object]:
    """Return real per-stage progress of the store's active or latest POS sync job."""
    return get_sync_progress(store.id)


@router.post("/run", response_model=PosSyncRunResponse)
def run_store_pos_sync(
    request: Request,
    full_backfill: bool = Query(default=False),
    _owner: User = Depends(require_store_owner),
    store: Store = Depends(get_current_store),
    _sub: Subscription = Depends(require_connectable_subscription),
    db: Session = Depends(get_db),
) -> PosSyncRunResponse:
    """Pull live sales & inventory from KiotViet and rebuild analytics snapshot."""
    enforce_rate_limit(
        request,
        bucket="pos_sync_run",
        subject=f"store:{store.id}",
        limit=5,
        window_seconds=60,
        detail="Bạn đang yêu cầu đồng bộ dữ liệu quá liên tục. Vui lòng đợi 1 phút trước khi đồng bộ lại.",
    )
    settings = get_app_settings(request)
    conn = db.scalar(select(PosConnection).where(PosConnection.store_id == store.id))
    now = utcnow()
    if conn is None or conn.use_test_mode or not (conn.encrypted_credentials or "").strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Chưa kết nối gian hàng KiotViet. Vui lòng nhập Tên gian hàng, Client ID và Mã bảo mật trước khi đồng bộ.",
        )

    try:
        return execute_store_pos_sync(
            db=db,
            settings=settings,
            store=store,
            conn=conn,
            now_utc=now,
            force_full_backfill=full_backfill,
        )
    except PosSyncAlreadyRunningError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except PosSyncExecutionError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
