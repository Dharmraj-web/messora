import os
from collections.abc import AsyncGenerator

# Force dev/mock providers during pytest so .env SMTP settings never send real emails in automated tests
os.environ["EMAIL_OTP_PROVIDER"] = "dev"
os.environ["PAYMENT_PROVIDER"] = "mock"
os.environ["RAZORPAY_MODE"] = "mock"
os.environ["RAZORPAY_ROUTE_ENABLED"] = "false"

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.v1.meal_passes import _FALLBACK_FAIL_TIMESTAMPS
from app.core.config import get_settings, normalize_async_database_url
from app.core.deps import get_db
from app.core.rate_limit import reset_rate_limiter
from app.db.base import Base
from app.main import app
from app.services.cache_service import invalidate_public_mess_cache


TEST_DB_URL = os.getenv(
    "TEST_DATABASE_URL",
    os.getenv("DATABASE_URL", "postgresql+asyncpg://postgres:postgres@127.0.0.1:5432/messora_test"),
)


@pytest.fixture(autouse=True)
def _reset_limits(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(get_settings(), "EMAIL_OTP_PROVIDER", "dev")
    monkeypatch.setattr(get_settings(), "PAYMENT_PROVIDER", "mock")
    monkeypatch.setattr(get_settings(), "RAZORPAY_MODE", "mock")
    monkeypatch.setattr(get_settings(), "RAZORPAY_ROUTE_ENABLED", False)
    reset_rate_limiter()
    _FALLBACK_FAIL_TIMESTAMPS.clear()
    invalidate_public_mess_cache()
    yield
    reset_rate_limiter()
    _FALLBACK_FAIL_TIMESTAMPS.clear()
    invalidate_public_mess_cache()


@pytest_asyncio.fixture(scope="session")
async def test_engine():
    db_url, connect_args = normalize_async_database_url(TEST_DB_URL)
    engine = create_async_engine(db_url, connect_args=connect_args, echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest_asyncio.fixture()
async def db_session(test_engine) -> AsyncGenerator[AsyncSession, None]:
    session_factory = async_sessionmaker(bind=test_engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as session:
        for table in reversed(Base.metadata.sorted_tables):
            await session.execute(text(f'TRUNCATE TABLE "{table.name}" RESTART IDENTITY CASCADE'))
        await session.commit()
        yield session


@pytest_asyncio.fixture()
async def client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac
    app.dependency_overrides.clear()
