from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Callable, Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WORKSPACE_ROOT = PROJECT_ROOT.parent
STANDALONE_GROCERY_DEMO_DIR = WORKSPACE_ROOT / "outputs" / "retailpilot-tap-hoa-kiotviet-demo"
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

_TEMP_BOOT_DIR: str | None = None


def pytest_configure(config: pytest.Config) -> None:
    """Ensure importing api.main during test collection never writes into the workspace."""
    global _TEMP_BOOT_DIR
    _TEMP_BOOT_DIR = tempfile.mkdtemp(prefix="rp_pytest_boot_")
    os.environ["DATABASE_URL"] = f"sqlite:///{(Path(_TEMP_BOOT_DIR) / 'boot.db').as_posix()}"
    os.environ["STORAGE_DIR"] = str(Path(_TEMP_BOOT_DIR) / "storage")
    os.environ.setdefault("JWT_SECRET", "test-jwt-secret-key-at-least-32-bytes-long")
    os.environ.setdefault("ADMIN_API_KEY", "test-admin-secret-key")


def pytest_unconfigure(config: pytest.Config) -> None:
    """Clean up temporary boot directory after test session."""
    if _TEMP_BOOT_DIR and os.path.exists(_TEMP_BOOT_DIR):
        shutil.rmtree(_TEMP_BOOT_DIR, ignore_errors=True)


@pytest.fixture()
def test_settings(tmp_path: Path):
    from api.config import Settings

    db_path = tmp_path / "test_retailpilot.db"
    storage_dir = tmp_path / "storage"
    storage_dir.mkdir(parents=True, exist_ok=True)
    return Settings(
        database_url=f"sqlite:///{db_path.as_posix()}",
        jwt_secret="test-jwt-secret-key-at-least-32-bytes-long",
        admin_api_key="test-admin-secret-key",
        storage_dir=storage_dir,
        vietqr_bank_name="Vietcombank",
        vietqr_account_no="1029384756",
        vietqr_account_name="CONG TY RETAILPILOT",
        price_monthly_vnd=199_000,
        price_yearly_vnd=1_990_000,
    )


@pytest.fixture()
def app(test_settings):
    from api.main import create_app

    fastapi_app = create_app(test_settings)
    yield fastapi_app
    fastapi_app.state.engine.dispose()


@pytest.fixture()
def client(app) -> Generator[TestClient, None, None]:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def db_session(app) -> Generator[Session, None, None]:
    session: Session = app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(scope="session")
def standalone_grocery_files() -> dict[str, tuple[str, bytes]]:
    sales_path = STANDALONE_GROCERY_DEMO_DIR / "01_hoa_don_chi_tiet.xlsx"
    stock_path = STANDALONE_GROCERY_DEMO_DIR / "02_danh_sach_hang_hoa_ton_kho.xlsx"
    terms_path = STANDALONE_GROCERY_DEMO_DIR / "03_dieu_kien_nhap_hang.xlsx"
    return {
        "sales": (sales_path.name, sales_path.read_bytes()),
        "stock": (stock_path.name, stock_path.read_bytes()),
        "terms": (terms_path.name, terms_path.read_bytes()),
    }


@pytest.fixture()
def auth_headers_factory(app, client: TestClient) -> Callable[..., dict[str, str]]:
    from api.models import User, utcnow

    def _create_user_headers(
        identifier: str,
        store_name: str = "Tiệm tạp hóa Mẫu",
        password: str = "Password123!",
        full_name: str = "Chủ tiệm",
        business_type: str = "grocery",
        *,
        verify_email: bool = True,
    ) -> dict[str, str]:
        reg_email = identifier if "@" in identifier else f"{identifier}@test.retailpilot.vn"
        resp = client.post(
            "/api/v1/auth/register",
            json={
                "identifier": reg_email,
                "password": password,
                "full_name": full_name,
                "store_name": store_name,
                "business_type": business_type,
            },
        )
        assert resp.status_code == 201, resp.text
        if verify_email:
            session = app.state.session_factory()
            try:
                user = session.query(User).filter(User.identifier == reg_email).first()
                if user is not None and not bool(user.email_verified):
                    user.email_verified = True
                    user.email_verified_at = utcnow()
                    session.add(user)
                    session.commit()
            finally:
                session.close()
        token = resp.json()["access_token"]
        return {"Authorization": f"Bearer {token}"}

    return _create_user_headers


@pytest.fixture()
def uploaded_store_headers_factory(
    client: TestClient,
    auth_headers_factory: Callable[..., dict[str, str]],
    standalone_grocery_files: dict[str, tuple[str, bytes]],
) -> Callable[..., dict[str, str]]:
    xlsx_mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

    def _create_uploaded_store_headers(
        identifier: str,
        store_name: str = "Tạp hóa Minh Tâm",
        password: str = "Password123!",
        full_name: str = "Chủ tiệm",
        business_type: str = "grocery",
    ) -> dict[str, str]:
        headers = auth_headers_factory(
            identifier=identifier,
            store_name=store_name,
            password=password,
            full_name=full_name,
            business_type=business_type,
        )
        up = client.post(
            "/api/v1/datasets/upload",
            headers=headers,
            data={"pos_source": "kiotviet"},
            files={
                "sales_file": (
                    standalone_grocery_files["sales"][0],
                    standalone_grocery_files["sales"][1],
                    xlsx_mime,
                ),
                "stock_file": (
                    standalone_grocery_files["stock"][0],
                    standalone_grocery_files["stock"][1],
                    xlsx_mime,
                ),
                "terms_file": (
                    standalone_grocery_files["terms"][0],
                    standalone_grocery_files["terms"][1],
                    xlsx_mime,
                ),
            },
        )
        assert up.status_code == 200, up.text
        assert up.json()["status"] == "ready"
        return headers

    return _create_uploaded_store_headers
