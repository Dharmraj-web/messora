from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings, normalize_async_database_url

settings = get_settings()
db_url, connect_args = normalize_async_database_url(settings.DATABASE_URL)

if settings.DB_STATEMENT_TIMEOUT_MS > 0:
    connect_args.setdefault("server_settings", {})["statement_timeout"] = str(settings.DB_STATEMENT_TIMEOUT_MS)

engine = create_async_engine(
    db_url,
    connect_args=connect_args,
    pool_pre_ping=True,
    pool_size=settings.DB_POOL_SIZE,
    max_overflow=settings.DB_MAX_OVERFLOW,
    pool_recycle=settings.DB_POOL_RECYCLE,
    echo=False,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)
