"""FastAPI application factory for the RetailPilot AI SaaS backend."""
from __future__ import annotations

from contextlib import asynccontextmanager
import logging
import os
from pathlib import Path
from typing import AsyncIterator
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from sqlalchemy import select

from api.auth import _extract_token, decode_access_token, hash_password
from api.config import PROJECT_ROOT, Settings, get_settings
from api.db import create_engine_and_session, init_db
from api.models import User, utcnow
from api.routers.admin import router as admin_router
from api.routers.admin_ops import router as admin_ops_router
from api.routers.admin_platform import router as admin_platform_router
from api.routers.auth import router as auth_router
from api.routers.billing import router as billing_router
from api.routers.copilot import router as copilot_router
from api.routers.dashboard import router as dashboard_router
from api.routers.datasets import router as datasets_router
from api.routers.notifications import router as notifications_router
from api.routers.orders import router as orders_router
from api.routers.pos_sync import router as pos_sync_router
from api.routers.store import router as store_router
from api.routers.support import router as support_router
from api.routers.webhooks import router as webhooks_router
from api.services.billing_service import seed_default_subscription_plans
from api.services.feature_flags import seed_default_feature_flags
from api.services.pos_scheduler import PosSyncScheduler
from api.services.rate_limit import check_rate_limit, create_rate_limiter, extract_client_ip
from api.services.trial_service import backfill_existing_trial_claims

logger = logging.getLogger("retailpilot.api")

_NO_CACHE_HEADERS = {
    "Cache-Control": "no-cache, no-store, must-revalidate",
    "Pragma": "no-cache",
}
_NO_CACHE_FILENAMES = {"index.html", "sw.js", "manifest.webmanifest"}


_STATIC_ASSET_EXTENSIONS = (
    ".js",
    ".mjs",
    ".cjs",
    ".css",
    ".svg",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".gif",
    ".ico",
    ".webmanifest",
    ".json",
    ".map",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".txt",
    ".xml",
)


def _ensure_bootstrap_admin(session_factory: object, cfg: Settings) -> None:
    """Create the platform admin user on startup when ADMIN_EMAIL and ADMIN_PASSWORD are set."""
    admin_email = (cfg.admin_email or "").strip().lower()
    admin_password = cfg.admin_password or ""
    if not admin_email or len(admin_password) < 6:
        return
    db = session_factory()  # type: ignore[operator]
    try:
        now = utcnow()
        existing = db.scalar(select(User).where(User.identifier == admin_email))
        if existing is None:
            db.add(
                User(
                    identifier=admin_email,
                    password_hash=hash_password(admin_password),
                    full_name=cfg.admin_full_name or "Quản trị viên RetailPilot",
                    role="admin",
                    store_id=None,
                    is_active=True,
                    email_verified=True,
                    email_verified_at=now,
                    created_at=now,
                )
            )
            db.commit()
        else:
            changed = False
            if (existing.role or "").strip().lower() != "admin":
                existing.role = "admin"
                existing.is_active = True
                changed = True
            if not bool(getattr(existing, "email_verified", False)):
                existing.email_verified = True
                changed = True
            if getattr(existing, "email_verified_at", None) is None:
                existing.email_verified_at = now
                changed = True
            if changed:
                db.add(existing)
                db.commit()
    finally:
        db.close()


def _run_startup_plan_seed(session_factory: object, cfg: Settings) -> None:
    """Idempotently seed default subscription plans on startup."""
    db = session_factory()  # type: ignore[operator]
    try:
        changed = seed_default_subscription_plans(db, cfg)
        if changed:
            logger.info("Startup subscription_plans seed updated %d plan rows.", changed)
    except Exception as exc:
        try:
            db.rollback()
        except Exception:
            pass
        logger.warning("Startup subscription_plans seed failed: %s", exc)
    finally:
        db.close()


def _run_startup_feature_flag_seed(session_factory: object) -> None:
    """Idempotently seed default feature flags on startup."""
    db = session_factory()  # type: ignore[operator]
    try:
        changed = seed_default_feature_flags(db)
        if changed:
            logger.info("Startup feature_flags seed inserted %d flag rows.", changed)
    except Exception as exc:
        try:
            db.rollback()
        except Exception:
            pass
        logger.warning("Startup feature_flags seed failed: %s", exc)
    finally:
        db.close()


def _run_startup_trial_claim_backfill(session_factory: object, cfg: Settings) -> None:
    """Idempotently backfill trial_claims for pre-existing non-pending stores on startup."""
    db = session_factory()  # type: ignore[operator]
    try:
        inserted = backfill_existing_trial_claims(db, cfg)
        if inserted:
            logger.info("Startup trial_claims backfill inserted %d claim rows.", inserted)
    except Exception as exc:
        try:
            db.rollback()
        except Exception:
            pass
        logger.warning("Startup trial_claims backfill failed: %s", exc)
    finally:
        db.close()


_FIELD_LABELS_VI: dict[str, str] = {
    "identifier": "Email",
    "email": "Email",
    "new_email": "Email mới",
    "password": "Mật khẩu",
    "current_password": "Mật khẩu hiện tại",
    "new_password": "Mật khẩu mới",
    "full_name": "Họ và tên",
    "store_name": "Tên cửa hàng",
    "name": "Tên",
    "retailer_name": "Tên gian hàng",
    "client_id": "Client ID",
    "client_secret": "Mã bảo mật",
    "otp_code": "Mã xác minh",
    "token": "Liên kết xác thực",
    "phone": "Số điện thoại",
    "budget_vnd": "Số tiền vốn",
    "current_budget_vnd": "Số tiền vốn hiện tại",
    "default_budget_vnd": "Ngân sách mặc định",
    "budgets_vnd": "Danh sách mức vốn",
    "horizon_days": "Khung ngày dự kiến",
    "default_horizon_days": "Khung ngày dự kiến",
    "plan_code": "Gói dịch vụ",
    "question": "Câu hỏi",
    "reason": "Lý do",
    "subject": "Tiêu đề",
    "description": "Nội dung mô tả",
    "body": "Nội dung",
    "note": "Ghi chú",
    "content": "Nội dung",
    "bank_name": "Tên ngân hàng",
    "bank_account_no": "Số tài khoản ngân hàng",
    "bank_account_name": "Tên chủ tài khoản",
    "confirm_text": "Chuỗi xác nhận",
    "supplier": "Nhà cung cấp",
    "supplier_name": "Nhà cung cấp",
    "sku": "Mã hàng",
    "pack_size": "Quy cách đóng kiện",
    "minimum_order_qty": "Số lượng đặt tối thiểu",
    "purchase_unit_cost": "Giá nhập",
    "received_qty": "Số lượng thực nhận",
    "sync_hour_vn": "Giờ đồng bộ",
    "morning_digest_hour_vn": "Giờ gửi bản tin sáng",
    "sales_file": "Tệp hóa đơn bán hàng",
    "stock_file": "Tệp tồn kho",
    "terms_file": "Tệp điều kiện nhập",
    "file": "Tệp dữ liệu",
    "title": "Tiêu đề",
}


def _extract_validation_field_key(loc: object) -> str:
    if not isinstance(loc, (list, tuple)):
        return ""
    for part in reversed(loc):
        if isinstance(part, str) and part not in {"body", "query", "path", "header", "cookie"}:
            return part
    return ""


def _translate_validation_error(err: dict[str, object]) -> str:
    err_type = str(err.get("type") or "").strip()
    raw_msg = str(err.get("msg") or "").strip()
    ctx = err.get("ctx") if isinstance(err.get("ctx"), dict) else {}
    field_key = _extract_validation_field_key(err.get("loc"))
    field_label = _FIELD_LABELS_VI.get(field_key, "Thông tin")

    if err_type == "json_invalid":
        return "Dữ liệu gửi lên không đúng định dạng. Vui lòng kiểm tra lại."

    if "email" in err_type or "not a valid email" in raw_msg.lower():
        return "Vui lòng nhập địa chỉ email hợp lệ."

    if err_type == "value_error" or raw_msg.startswith("Value error, "):
        cleaned = raw_msg.removeprefix("Value error, ").strip()
        if cleaned and any(ord(ch) > 127 for ch in cleaned):
            return cleaned
        return f"{field_label} chưa hợp lệ. Vui lòng kiểm tra lại."

    if err_type == "missing":
        return f"Vui lòng nhập {field_label}."

    if err_type == "string_too_short":
        if field_key == "otp_code":
            return "Mã xác minh phải gồm đúng 6 chữ số."
        min_len = ctx.get("min_length")
        if min_len == 1:
            return f"{field_label} không được để trống."
        if min_len is not None:
            return f"{field_label} phải có ít nhất {min_len} ký tự."
        return f"{field_label} quá ngắn."

    if err_type == "string_too_long":
        if field_key == "otp_code":
            return "Mã xác minh phải gồm đúng 6 chữ số."
        max_len = ctx.get("max_length")
        if max_len is not None:
            return f"{field_label} tối đa {max_len} ký tự."
        return f"{field_label} quá dài."

    if err_type == "too_short":
        return f"{field_label} chưa đủ số lượng mục tối thiểu."

    if err_type == "too_long":
        return f"{field_label} vượt quá số lượng mục cho phép."

    if err_type == "greater_than":
        gt = ctx.get("gt")
        if gt is not None:
            return f"{field_label} phải lớn hơn {gt}."
        return f"{field_label} chưa hợp lệ."

    if err_type == "greater_than_equal":
        ge = ctx.get("ge")
        if ge is not None:
            return f"{field_label} phải lớn hơn hoặc bằng {ge}."
        return f"{field_label} chưa hợp lệ."

    if err_type == "less_than":
        lt = ctx.get("lt")
        if lt is not None:
            return f"{field_label} phải nhỏ hơn {lt}."
        return f"{field_label} chưa hợp lệ."

    if err_type == "less_than_equal":
        le = ctx.get("le")
        if le is not None:
            return f"{field_label} phải nhỏ hơn hoặc bằng {le}."
        return f"{field_label} chưa hợp lệ."

    if err_type in {"int_parsing", "int_from_float", "int_type", "float_parsing", "float_type"}:
        return f"{field_label} phải là số hợp lệ."

    if err_type in {"bool_parsing", "bool_type"}:
        return f"{field_label} chưa đúng định dạng."

    if err_type in {"literal_error", "enum"}:
        if field_key in {"horizon_days", "default_horizon_days"}:
            return "Khung ngày dự kiến chỉ hỗ trợ 7, 14 hoặc 30 ngày."
        if field_key == "plan_code":
            return "Vui lòng chọn gói dịch vụ hợp lệ."
        return f"Giá trị của {field_label} không hợp lệ."

    if raw_msg and any(ord(ch) > 127 for ch in raw_msg):
        return raw_msg
    return f"{field_label} chưa hợp lệ. Vui lòng kiểm tra lại."


def _apply_security_headers(response: Response, cfg: Settings) -> Response:
    """Apply baseline HTTP security headers onto an outgoing response."""
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
    )
    if cfg.cookie_secure:
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    return response


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure a FastAPI application instance."""
    cfg = settings or get_settings()
    if cfg.is_production:
        security_errors = cfg.production_security_errors()
        if security_errors:
            raise RuntimeError(
                "Cấu hình production chưa đạt chuẩn bảo mật: " + " | ".join(security_errors)
            )
        for warning in cfg.production_security_warnings():
            logger.warning("Production config notice: %s", warning)

    engine, session_factory = create_engine_and_session(cfg.database_url)
    init_db(engine)
    _run_startup_plan_seed(session_factory, cfg)
    _run_startup_feature_flag_seed(session_factory)
    _ensure_bootstrap_admin(session_factory, cfg)
    _run_startup_trial_claim_backfill(session_factory, cfg)

    scheduler = (
        PosSyncScheduler(session_factory=session_factory, settings=cfg)
        if cfg.pos_sync_scheduler_enabled
        else None
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if scheduler is not None:
            scheduler.start()
        try:
            yield
        finally:
            if scheduler is not None:
                scheduler.stop()

    fastapi_app = FastAPI(
        title="RetailPilot AI API",
        version="1.0.0",
        description="Backend SaaS API for RetailPilot AI inventory planning & decision intelligence.",
        lifespan=lifespan,
        docs_url=None if cfg.is_production else "/docs",
        redoc_url=None if cfg.is_production else "/redoc",
        openapi_url=None if cfg.is_production else "/openapi.json",
    )
    fastapi_app.state.settings = cfg
    fastapi_app.state.engine = engine
    fastapi_app.state.session_factory = session_factory
    fastapi_app.state.pos_scheduler = scheduler
    fastapi_app.state.auth_rate_limiter = create_rate_limiter(cfg, session_factory)

    _trusted_origins: set[str] = set()
    for raw_origin in [*cfg.cors_origins, cfg.app_public_url]:
        parsed = urlparse((raw_origin or "").strip())
        if parsed.scheme and parsed.netloc:
            _trusted_origins.add(f"{parsed.scheme.lower()}://{parsed.netloc.lower()}")

    @fastapi_app.middleware("http")
    async def add_security_headers_and_csrf_guard(request: Request, call_next) -> Response:
        # Defense-in-depth CSRF check for cookie-authenticated state-changing requests
        if (
            request.method in {"POST", "PUT", "PATCH", "DELETE"}
            and request.cookies.get(cfg.cookie_name)
            and not request.headers.get("authorization")
            and not request.headers.get("x-admin-key")
            and not request.headers.get("x-webhook-secret")
        ):
            origin_hdr = (request.headers.get("origin") or "").strip()
            referer_hdr = (request.headers.get("referer") or "").strip()
            source_hdr = origin_hdr or referer_hdr
            if source_hdr:
                parsed_src = urlparse(source_hdr)
                src_origin = (
                    f"{parsed_src.scheme.lower()}://{parsed_src.netloc.lower()}"
                    if parsed_src.scheme and parsed_src.netloc
                    else ""
                )
                req_host = (request.headers.get("host") or "").strip().lower()
                same_host = bool(parsed_src.netloc and req_host and parsed_src.netloc.lower() == req_host)
                if not same_host and src_origin not in _trusted_origins:
                    return JSONResponse(
                        status_code=403,
                        content={"detail": "Yêu cầu bị từ chối do kiểm tra nguồn gốc bảo mật."},
                    )

        req_path = request.url.path
        # Server-enforced read-only guard & per-IP rate limiting for Public Sandbox Demo sessions
        if request.method != "OPTIONS" and req_path.startswith("/api/v1/"):
            raw_tok = _extract_token(request, cfg)
            is_sandbox_req = False
            if raw_tok:
                try:
                    tok_payload = decode_access_token(raw_tok, settings=cfg)
                    is_sandbox_req = bool(tok_payload.get("sbx"))
                except Exception:
                    is_sandbox_req = False
            if is_sandbox_req:
                sandbox_write_allowlist = {
                    "/api/v1/auth/public-demo",
                    "/api/v1/auth/logout",
                    "/api/v1/auth/login",
                    "/api/v1/auth/register",
                    "/api/v1/orders/optimize",
                    "/api/v1/orders/compare-budgets",
                    "/api/v1/copilot/public-demo-ask",
                }
                if (
                    request.method in {"POST", "PUT", "PATCH", "DELETE"}
                    and req_path not in sandbox_write_allowlist
                ):
                    return _apply_security_headers(
                        JSONResponse(
                            status_code=403,
                            content={
                                "detail": "Bạn đang ở chế độ xem thử chỉ-xem. Tạo tài khoản miễn phí 14 ngày để lưu dữ liệu và dùng cho cửa hàng của bạn.",
                                "code": "DEMO_READONLY",
                            },
                            headers={"X-Error-Code": "DEMO_READONLY"},
                        ),
                        cfg,
                    )
                if cfg.auth_rate_limit_enabled:
                    is_compute = req_path in {
                        "/api/v1/orders/optimize",
                        "/api/v1/orders/compare-budgets",
                        "/api/v1/copilot/public-demo-ask",
                    }
                    sbx_decision = check_rate_limit(
                        request,
                        bucket="sandbox_compute" if is_compute else "sandbox_read",
                        subject=extract_client_ip(request),
                        limit=30 if is_compute else 120,
                        window_seconds=60,
                    )
                    if not sbx_decision.allowed:
                        return _apply_security_headers(
                            JSONResponse(
                                status_code=429,
                                content={
                                    "detail": "Phiên xem thử đang gửi quá nhiều yêu cầu. Vui lòng đợi ít giây hoặc tạo tài khoản miễn phí."
                                },
                                headers=sbx_decision.to_headers(include_retry_after=True),
                            ),
                            cfg,
                        )

        if (
            request.method != "OPTIONS"
            and req_path.startswith("/api/v1/")
            and req_path not in {"/api/v1/health", "/api/v1/webhooks/vietqr", "/api/v1/admin"}
            and not req_path.startswith("/api/v1/admin/")
        ):
            global_limit = int(getattr(cfg, "api_global_rate_limit_per_min", 240) or 0)
            if cfg.auth_rate_limit_enabled and global_limit > 0:
                decision = check_rate_limit(
                    request,
                    bucket="api_global",
                    subject=extract_client_ip(request),
                    limit=global_limit,
                    window_seconds=60,
                )
                if not decision.allowed:
                    return _apply_security_headers(
                        JSONResponse(
                            status_code=429,
                            content={
                                "detail": "Bạn đang gửi quá nhiều yêu cầu. Vui lòng thử lại sau ít giây."
                            },
                            headers=decision.to_headers(include_retry_after=True),
                        ),
                        cfg,
                    )

        response: Response = await call_next(request)
        rl_headers = getattr(request.state, "rate_limit_headers", None)
        if rl_headers:
            for k, v in rl_headers.items():
                response.headers.setdefault(k, v)
        return _apply_security_headers(response, cfg)

    fastapi_app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[
            "X-Error-Code",
            "Retry-After",
            "X-RateLimit-Limit",
            "X-RateLimit-Remaining",
            "X-RateLimit-Reset",
        ],
    )

    @fastapi_app.exception_handler(RequestValidationError)
    async def vietnamese_validation_exception_handler(
        _request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        messages = [
            _translate_validation_error(err)
            for err in exc.errors()
            if isinstance(err, dict)
        ]
        deduped = list(dict.fromkeys(m for m in messages if m))
        detail = " ".join(deduped) if deduped else "Thông tin gửi lên chưa hợp lệ. Vui lòng kiểm tra lại."
        return JSONResponse(
            status_code=422,
            content={"detail": detail},
        )

    @fastapi_app.get("/api/v1/health", tags=["health"])
    def healthcheck() -> dict[str, str]:
        return {"status": "ok"}

    fastapi_app.include_router(auth_router, prefix="/api/v1")
    fastapi_app.include_router(store_router, prefix="/api/v1")
    fastapi_app.include_router(billing_router, prefix="/api/v1")
    fastapi_app.include_router(datasets_router, prefix="/api/v1")
    fastapi_app.include_router(dashboard_router, prefix="/api/v1")
    fastapi_app.include_router(orders_router, prefix="/api/v1")
    fastapi_app.include_router(copilot_router, prefix="/api/v1")
    fastapi_app.include_router(pos_sync_router, prefix="/api/v1")
    fastapi_app.include_router(webhooks_router, prefix="/api/v1")
    fastapi_app.include_router(admin_router, prefix="/api/v1")
    fastapi_app.include_router(admin_ops_router, prefix="/api/v1")
    fastapi_app.include_router(admin_platform_router, prefix="/api/v1")
    fastapi_app.include_router(support_router, prefix="/api/v1")
    fastapi_app.include_router(notifications_router, prefix="/api/v1")

    custom_dist = (os.environ.get("WEB_DIST_DIR") or "").strip()
    web_dist = (Path(custom_dist) if custom_dist else (PROJECT_ROOT / "web" / "dist")).resolve()
    index_html = web_dist / "index.html"
    if index_html.is_file():
        assets_dir = web_dist / "assets"
        if assets_dir.is_dir():
            fastapi_app.mount(
                "/assets",
                StaticFiles(directory=str(assets_dir)),
                name="web-assets",
            )

        @fastapi_app.exception_handler(StarletteHTTPException)
        async def spa_fallback_exception_handler(
            request: Request,
            exc: StarletteHTTPException,
        ) -> Response:
            path = request.url.path
            if (
                exc.status_code == 404
                and request.method in {"GET", "HEAD"}
                and path != "/api"
                and not path.startswith("/api/")
                and path not in {"/docs", "/redoc", "/openapi.json"}
                and not path.startswith(("/docs/", "/redoc/"))
            ):
                normalized = path.lstrip("/")
                if normalized:
                    candidate = (web_dist / normalized).resolve()
                    if candidate.is_relative_to(web_dist) and candidate.is_file():
                        if candidate.name.lower() in _NO_CACHE_FILENAMES:
                            return FileResponse(candidate, headers=_NO_CACHE_HEADERS)
                        return FileResponse(candidate)

                is_static_prefix = path in {"/assets", "/icons"} or path.startswith(
                    ("/assets/", "/icons/")
                )
                last_segment = normalized.rsplit("/", 1)[-1].lower() if normalized else ""
                is_static_file_ext = last_segment.endswith(_STATIC_ASSET_EXTENSIONS)
                if is_static_prefix or is_static_file_ext:
                    return await http_exception_handler(request, exc)

                return FileResponse(index_html, headers=_NO_CACHE_HEADERS)
            return await http_exception_handler(request, exc)

    return fastapi_app


app = create_app()
