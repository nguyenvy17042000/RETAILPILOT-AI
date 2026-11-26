"""Environment-driven settings for the RetailPilot AI FastAPI backend."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_JWT_SECRET = "retailpilot-dev-jwt-secret-key-2026-change-in-prod"


def _load_dotenv_file(path: Path) -> dict[str, str]:
    """Read KEY=VALUE pairs from a local .env file without overriding process environment."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    try:
        content = path.read_text(encoding="utf-8")
    except OSError:
        return values
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        if key.startswith("export "):
            key = key[7:].strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in {'"', "'"}:
            val = val[1:-1]
        if key:
            values[key] = val
    return values


def _env_str(name: str, default: str, file_env: dict[str, str]) -> str:
    raw = os.getenv(name)
    if raw is not None and raw.strip():
        return raw.strip()
    from_file = file_env.get(name, "").strip()
    return from_file or default


def _env_int(name: str, default: int, file_env: dict[str, str] | None = None) -> int:
    raw = os.getenv(name, "").strip()
    if not raw and file_env:
        raw = file_env.get(name, "").strip()
    if not raw:
        return default
    return int(raw)


def _env_float(name: str, default: float, file_env: dict[str, str] | None = None) -> float:
    raw = os.getenv(name, "").strip()
    if not raw and file_env:
        raw = file_env.get(name, "").strip()
    if not raw:
        return default
    return float(raw)


def _env_bool(name: str, default: bool, file_env: dict[str, str] | None = None) -> bool:
    raw = os.getenv(name, "").strip().lower()
    if not raw and file_env:
        raw = file_env.get(name, "").strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


def _env_csv(name: str, default: list[str], file_env: dict[str, str] | None = None) -> list[str]:
    raw = os.getenv(name, "").strip()
    if not raw and file_env:
        raw = file_env.get(name, "").strip()
    if not raw:
        return list(default)
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass
class Settings:
    """Application runtime configuration loaded from environment variables."""

    app_env: str = "development"  # "development" | "production"
    database_url: str = field(
        default_factory=lambda: f"sqlite:///{(PROJECT_ROOT / 'retailpilot.db').as_posix()}"
    )
    jwt_secret: str = DEFAULT_JWT_SECRET
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 24 * 7
    admin_api_key: str = ""
    admin_email: str = ""
    admin_password: str = ""
    admin_full_name: str = "Quản trị viên RetailPilot"
    app_public_url: str = "http://127.0.0.1:8000"
    credential_encryption_key: str = ""

    # Storage (local filesystem default; switch to Cloudflare R2 / S3 via .env)
    storage_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "storage")
    storage_backend: str = "local"  # "local" | "r2" | "cloudflare_r2" | "s3"
    s3_endpoint_url: str = ""
    s3_bucket: str = ""
    s3_region: str = "auto"
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""
    s3_key_prefix: str = "retailpilot"

    # Cloudflare Edge Service Worker (R2 + Workers AI + AI Gateway + KV + Tunnel)
    cloudflare_edge_url: str = ""
    cloudflare_edge_secret: str = ""
    cloudflare_ai_gateway_id: str = ""
    cloudflare_r2_bucket: str = ""
    cloudflare_public_hostname: str = ""

    # Email service ("console" local outbox default; switch to "smtp" or "resend" via .env)
    email_provider: str = "console"  # "console" | "smtp" | "resend"
    email_from: str = "RetailPilot AI <no-reply@retailpilot.vn>"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_use_tls: bool = True
    resend_api_key: str = ""
    expose_dev_reset_code: bool = False

    # Auth brute-force rate limits (sliding window)
    auth_rate_limit_enabled: bool = True
    auth_login_rate_limit_per_min: int = 15
    auth_register_rate_limit_per_min: int = 10
    auth_reset_rate_limit_per_min: int = 5

    # Admin portal rate limits (sliding window)
    admin_rate_limit_read_per_min: int = 120
    admin_rate_limit_write_per_min: int = 40
    rate_limit_backend: str = "auto"  # "auto" | "db" | "memory"
    api_global_rate_limit_per_min: int = 240
    webhook_rate_limit_per_min: int = 120

    # Email verification, password reset, login lockout & trial activation
    email_otp_ttl_minutes: int = 5
    email_otp_resend_cooldown_seconds: int = 60
    email_otp_max_attempts: int = 5
    password_reset_ttl_minutes: int = 15
    login_lockout_threshold: int = 5
    login_lockout_minutes: int = 15
    trial_activation_window_days: int = 30

    # Billing & Automated VietQR Webhook (SePay / PayOS)
    vietqr_bank_name: str = "MB Bank"
    vietqr_bank_bin: str = ""
    vietqr_account_no: str = "0123456789"
    vietqr_account_name: str = "RETAILPILOT AI"
    price_monthly_vnd: int = 199_000
    price_yearly_vnd: int = 1_990_000
    payment_webhook_provider: str = "sepay"  # "sepay" | "payos" | "generic"
    payment_webhook_secret: str = ""
    payment_order_ttl_minutes: int = 30
    refund_request_window_days: int = 14

    # LLM & Copilot Quota
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    copilot_rate_limit_per_min: int = 30
    copilot_monthly_quota_trial: int = 100
    copilot_monthly_quota_paid: int = 1000
    ai_input_cost_per_1m_usd: float = 0.59
    ai_output_cost_per_1m_usd: float = 0.79
    usd_to_vnd_rate: int = 25_500

    # Automated POS Sync Scheduler
    pos_sync_scheduler_enabled: bool = False

    # Public Support & Legal Entity Info (Optional — empty hides on UI)
    support_email: str = "hotro@retailpilot.vn"
    support_hours: str = "Thứ 2 – Thứ 7 (8:00 – 18:00)"
    support_hotline: str = ""
    support_zalo_url: str = ""
    company_legal_name: str = ""
    company_tax_code: str = ""
    company_address: str = ""

    # HTTP / Cookie / CORS
    cookie_name: str = "rp_session"
    cookie_secure: bool = False
    cors_origins: list[str] = field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ]
    )

    def __post_init__(self) -> None:
        self.app_env = (self.app_env or "development").strip().lower()
        self.storage_dir = Path(self.storage_dir)
        self.storage_backend = (self.storage_backend or "local").strip().lower()
        self.email_provider = (self.email_provider or "console").strip().lower()
        self.payment_webhook_provider = (
            self.payment_webhook_provider or "sepay"
        ).strip().lower()
        self.rate_limit_backend = (self.rate_limit_backend or "auto").strip().lower()
        if self.rate_limit_backend not in {"auto", "db", "memory"}:
            self.rate_limit_backend = "auto"

    @property
    def is_production(self) -> bool:
        return self.app_env in {"production", "prod"}

    def production_security_errors(self) -> list[str]:
        """Return blocking security misconfigurations that must fail fast in production."""
        errors: list[str] = []
        jwt_val = (self.jwt_secret or "").strip()
        if not jwt_val or jwt_val == DEFAULT_JWT_SECRET or len(jwt_val) < 32:
            errors.append(
                "JWT_SECRET phải là chuỗi ngẫu nhiên mạnh tối thiểu 32 ký tự (không dùng giá trị mặc định)."
            )
        cred_val = (self.credential_encryption_key or "").strip()
        if not cred_val or len(cred_val) < 32:
            errors.append(
                "CREDENTIAL_ENCRYPTION_KEY phải được cấu hình riêng và tối thiểu 32 ký tự."
            )
        if self.expose_dev_reset_code:
            errors.append("EXPOSE_DEV_RESET_CODE phải là false trên môi trường production.")
        if (self.app_public_url or "").strip().lower().startswith("https://") and not self.cookie_secure:
            errors.append("COOKIE_SECURE phải là true khi APP_PUBLIC_URL sử dụng HTTPS.")
        if "change_me_strong_password" in (self.database_url or "").lower():
            errors.append(
                "DATABASE_URL không được dùng mật khẩu mẫu 'change_me_strong_password' trên production."
            )
        return errors

    def production_security_warnings(self) -> list[str]:
        """Return non-blocking operational warnings to surface on production startup."""
        warnings: list[str] = []
        if not self.is_live_email_configured:
            warnings.append(
                "EMAIL_PROVIDER chưa dùng SMTP/Resend thật — tự đặt lại mật khẩu qua email đang tạm khóa."
            )
        if not (self.payment_webhook_secret or "").strip():
            warnings.append(
                "PAYMENT_WEBHOOK_SECRET đang trống — webhook VietQR tự động bị khóa (HTTP 503), chỉ dùng duyệt tay."
            )
        if (self.vietqr_account_no or "").strip() == "0123456789":
            warnings.append(
                "VIETQR_ACCOUNT_NO vẫn đang dùng số tài khoản mẫu mặc định (0123456789)."
            )
        if not self.is_postgres:
            warnings.append(
                "DATABASE_URL đang dùng SQLite — nên chuyển sang PostgreSQL trước khi mở rộng nhiều cửa hàng."
            )
        if self.rate_limit_backend == "memory":
            warnings.append(
                "RATE_LIMIT_BACKEND đang đặt là 'memory' trên production — nên dùng 'auto' hoặc 'db' để chia sẻ giới hạn tần suất giữa các worker PostgreSQL."
            )
        return warnings

    @property
    def is_postgres(self) -> bool:
        return self.database_url.lower().startswith(("postgresql", "postgres"))

    @property
    def is_cloudflare_edge_configured(self) -> bool:
        return bool(self.cloudflare_edge_url and self.cloudflare_edge_secret)

    @property
    def is_r2_edge_configured(self) -> bool:
        return self.storage_backend in {"r2", "cloudflare_r2"} and self.is_cloudflare_edge_configured

    @property
    def is_r2_s3_configured(self) -> bool:
        return (
            self.storage_backend in {"r2", "s3"}
            and bool(self.s3_endpoint_url)
            and bool(self.s3_bucket)
            and bool(self.s3_access_key_id)
            and bool(self.s3_secret_access_key)
        )

    @property
    def is_r2_storage_configured(self) -> bool:
        return self.is_r2_edge_configured or self.is_r2_s3_configured

    @property
    def is_live_email_configured(self) -> bool:
        if self.email_provider == "resend":
            return bool(self.resend_api_key)
        if self.email_provider == "smtp":
            return bool(self.smtp_host)
        return False

    @classmethod
    def from_env(cls, env_file: Path | None = None) -> "Settings":
        """Construct Settings from process environment variables with local .env fallback."""
        file_env = _load_dotenv_file(env_file if env_file is not None else PROJECT_ROOT / ".env")
        default_db = f"sqlite:///{(PROJECT_ROOT / 'retailpilot.db').as_posix()}"
        default_storage = str(PROJECT_ROOT / "storage")
        email_provider = _env_str("EMAIL_PROVIDER", "console", file_env).lower()
        return cls(
            app_env=_env_str("APP_ENV", "development", file_env).lower(),
            database_url=_env_str("DATABASE_URL", default_db, file_env),
            jwt_secret=_env_str("JWT_SECRET", DEFAULT_JWT_SECRET, file_env),
            jwt_expire_minutes=_env_int("JWT_EXPIRE_MINUTES", 60 * 24 * 7, file_env),
            admin_api_key=_env_str("ADMIN_API_KEY", "", file_env),
            admin_email=_env_str("ADMIN_EMAIL", "", file_env).lower(),
            admin_password=_env_str("ADMIN_PASSWORD", "", file_env),
            admin_full_name=_env_str("ADMIN_FULL_NAME", "Quản trị viên RetailPilot", file_env),
            app_public_url=_env_str("APP_PUBLIC_URL", "http://127.0.0.1:8000", file_env),
            credential_encryption_key=_env_str("CREDENTIAL_ENCRYPTION_KEY", "", file_env),
            storage_dir=Path(_env_str("STORAGE_DIR", default_storage, file_env)),
            storage_backend=_env_str("STORAGE_BACKEND", "local", file_env),
            s3_endpoint_url=_env_str("S3_ENDPOINT_URL", "", file_env),
            s3_bucket=_env_str("S3_BUCKET", "", file_env),
            s3_region=_env_str("S3_REGION", "auto", file_env),
            s3_access_key_id=_env_str("S3_ACCESS_KEY_ID", "", file_env),
            s3_secret_access_key=_env_str("S3_SECRET_ACCESS_KEY", "", file_env),
            s3_key_prefix=_env_str("S3_KEY_PREFIX", "retailpilot", file_env),
            cloudflare_edge_url=_env_str("CLOUDFLARE_EDGE_URL", "", file_env).rstrip("/"),
            cloudflare_edge_secret=_env_str("CLOUDFLARE_EDGE_SECRET", "", file_env),
            cloudflare_ai_gateway_id=_env_str("CLOUDFLARE_AI_GATEWAY_ID", "", file_env),
            cloudflare_r2_bucket=_env_str("CLOUDFLARE_R2_BUCKET", "", file_env),
            cloudflare_public_hostname=_env_str("CLOUDFLARE_PUBLIC_HOSTNAME", "", file_env),
            email_provider=email_provider,
            email_from=_env_str("EMAIL_FROM", "RetailPilot AI <no-reply@retailpilot.vn>", file_env),
            smtp_host=_env_str("SMTP_HOST", "", file_env),
            smtp_port=_env_int("SMTP_PORT", 587, file_env),
            smtp_user=_env_str("SMTP_USER", "", file_env),
            smtp_password=_env_str("SMTP_PASSWORD", "", file_env),
            smtp_use_tls=_env_bool("SMTP_USE_TLS", True, file_env),
            resend_api_key=_env_str("RESEND_API_KEY", "", file_env),
            expose_dev_reset_code=_env_bool("EXPOSE_DEV_RESET_CODE", False, file_env),
            auth_rate_limit_enabled=_env_bool("AUTH_RATE_LIMIT_ENABLED", True, file_env),
            auth_login_rate_limit_per_min=_env_int("AUTH_LOGIN_RATE_LIMIT_PER_MIN", 15, file_env),
            auth_register_rate_limit_per_min=_env_int("AUTH_REGISTER_RATE_LIMIT_PER_MIN", 10, file_env),
            auth_reset_rate_limit_per_min=_env_int("AUTH_RESET_RATE_LIMIT_PER_MIN", 5, file_env),
            admin_rate_limit_read_per_min=_env_int("ADMIN_RATE_LIMIT_READ_PER_MIN", 120, file_env),
            admin_rate_limit_write_per_min=_env_int("ADMIN_RATE_LIMIT_WRITE_PER_MIN", 40, file_env),
            rate_limit_backend=_env_str("RATE_LIMIT_BACKEND", "auto", file_env).lower(),
            api_global_rate_limit_per_min=_env_int("API_GLOBAL_RATE_LIMIT_PER_MIN", 240, file_env),
            webhook_rate_limit_per_min=_env_int("WEBHOOK_RATE_LIMIT_PER_MIN", 120, file_env),
            email_otp_ttl_minutes=_env_int("EMAIL_OTP_TTL_MINUTES", 5, file_env),
            email_otp_resend_cooldown_seconds=_env_int(
                "EMAIL_OTP_RESEND_COOLDOWN_SECONDS", 60, file_env
            ),
            email_otp_max_attempts=_env_int("EMAIL_OTP_MAX_ATTEMPTS", 5, file_env),
            password_reset_ttl_minutes=_env_int("PASSWORD_RESET_TTL_MINUTES", 15, file_env),
            login_lockout_threshold=_env_int("LOGIN_LOCKOUT_THRESHOLD", 5, file_env),
            login_lockout_minutes=_env_int("LOGIN_LOCKOUT_MINUTES", 15, file_env),
            trial_activation_window_days=_env_int("TRIAL_ACTIVATION_WINDOW_DAYS", 30, file_env),
            vietqr_bank_name=_env_str("VIETQR_BANK_NAME", "MB Bank", file_env),
            vietqr_bank_bin=_env_str("VIETQR_BANK_BIN", "", file_env),
            vietqr_account_no=_env_str("VIETQR_ACCOUNT_NO", "0123456789", file_env),
            vietqr_account_name=_env_str("VIETQR_ACCOUNT_NAME", "RETAILPILOT AI", file_env),
            price_monthly_vnd=_env_int("PRICE_MONTHLY_VND", 199_000, file_env),
            price_yearly_vnd=_env_int("PRICE_YEARLY_VND", 1_990_000, file_env),
            payment_webhook_provider=_env_str("PAYMENT_WEBHOOK_PROVIDER", "sepay", file_env),
            payment_webhook_secret=_env_str("PAYMENT_WEBHOOK_SECRET", "", file_env),
            payment_order_ttl_minutes=_env_int("PAYMENT_ORDER_TTL_MINUTES", 30, file_env),
            refund_request_window_days=_env_int("REFUND_REQUEST_WINDOW_DAYS", 14, file_env),
            llm_base_url=_env_str("LLM_BASE_URL", "", file_env),
            llm_api_key=_env_str("LLM_API_KEY", "", file_env),
            llm_model=_env_str("LLM_MODEL", "", file_env),
            copilot_rate_limit_per_min=_env_int("COPILOT_RATE_LIMIT_PER_MIN", 30, file_env),
            copilot_monthly_quota_trial=_env_int("COPILOT_MONTHLY_QUOTA_TRIAL", 100, file_env),
            copilot_monthly_quota_paid=_env_int("COPILOT_MONTHLY_QUOTA_PAID", 1000, file_env),
            ai_input_cost_per_1m_usd=_env_float("AI_INPUT_COST_PER_1M_USD", 0.59, file_env),
            ai_output_cost_per_1m_usd=_env_float("AI_OUTPUT_COST_PER_1M_USD", 0.79, file_env),
            usd_to_vnd_rate=_env_int("USD_TO_VND_RATE", 25_500, file_env),
            pos_sync_scheduler_enabled=_env_bool("POS_SYNC_SCHEDULER_ENABLED", False, file_env),
            support_email=_env_str("SUPPORT_EMAIL", "hotro@retailpilot.vn", file_env),
            support_hours=_env_str("SUPPORT_HOURS", "Thứ 2 – Thứ 7 (8:00 – 18:00)", file_env),
            support_hotline=_env_str("SUPPORT_HOTLINE", "", file_env),
            support_zalo_url=_env_str("SUPPORT_ZALO_URL", "", file_env),
            company_legal_name=_env_str("COMPANY_LEGAL_NAME", "", file_env),
            company_tax_code=_env_str("COMPANY_TAX_CODE", "", file_env),
            company_address=_env_str("COMPANY_ADDRESS", "", file_env),
            cookie_secure=_env_bool("COOKIE_SECURE", False, file_env),
            cors_origins=_env_csv(
                "CORS_ORIGINS",
                [
                    "http://localhost:5173",
                    "http://127.0.0.1:5173",
                    "http://localhost:3000",
                    "http://127.0.0.1:3000",
                ],
                file_env,
            ),
        )


def get_settings() -> Settings:
    """Return Settings constructed from environment variables."""
    return Settings.from_env()
