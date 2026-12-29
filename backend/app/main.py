from contextlib import asynccontextmanager
import asyncio
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.api.v1 import (
    admin,
    auth,
    community,
    exports,
    marketplace,
    meal_passes,
    media,
    messes,
    owner_dashboard,
    owner_employees,
    owner_menu,
    owner_operations,
    owner_profile,
    payments,
    plans,
    student_budget,
    subscriptions,
)
from app.core.config import get_settings
from app.core.errors import (
    AppError,
    app_error_handler,
    http_exception_handler,
    unhandled_exception_handler,
    validation_exception_handler,
)
from app.core.security_middleware import SecurityHeadersMiddleware
from app.db.session import AsyncSessionLocal, engine
from app.services.expiry_scheduler import run_expiry_and_reminders

settings = get_settings()


async def _periodic_expiry_loop() -> None:
    while True:
        try:
            async with AsyncSessionLocal() as db:
                await run_expiry_and_reminders(db)
        except Exception:
            pass
        await asyncio.sleep(3600)


@asynccontextmanager
async def lifespan(_: FastAPI):
    task = asyncio.create_task(_periodic_expiry_loop())
    try:
        yield
    finally:
        task.cancel()


app = FastAPI(
    title="Messora API",
    version="0.7.0",
    description="Multi-Tenant SaaS Mess Management Platform & Local Food Marketplace",
    docs_url="/docs" if not settings.is_production else None,
    redoc_url="/redoc" if not settings.is_production else None,
    lifespan=lifespan,
)

app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Razorpay-Signature", "X-Cron-Secret"],
)

app.add_exception_handler(AppError, app_error_handler)
app.add_exception_handler(HTTPException, http_exception_handler)
app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(Exception, unhandled_exception_handler)

upload_path = Path(settings.UPLOAD_DIR)
(upload_path / "photos").mkdir(parents=True, exist_ok=True)
(upload_path / "docs").mkdir(parents=True, exist_ok=True)
(upload_path / "public-media").mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(upload_path)), name="uploads")

api_v1 = APIRouter(prefix="/api/v1")


@api_v1.get("/health", tags=["Health"])
async def health_check() -> dict:
    db_status = "ok"
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as exc:
        db_status = f"error: {exc.__class__.__name__}"

    return {
        "status": "ok" if db_status == "ok" else "degraded",
        "service": settings.APP_NAME,
        "environment": settings.APP_ENV,
        "database": db_status,
    }


@app.get("/health", tags=["Health"])
async def root_health_check() -> dict:
    return await health_check()


api_v1.include_router(auth.router)
api_v1.include_router(messes.router)
api_v1.include_router(admin.router)
api_v1.include_router(owner_dashboard.router)
api_v1.include_router(owner_profile.router)
api_v1.include_router(owner_profile.payment_settings_router)
api_v1.include_router(owner_employees.router)
api_v1.include_router(owner_menu.router)
api_v1.include_router(owner_operations.router)
api_v1.include_router(marketplace.router)
api_v1.include_router(subscriptions.router)
api_v1.include_router(payments.router)
api_v1.include_router(student_budget.router)
api_v1.include_router(meal_passes.router)
api_v1.include_router(community.router)
api_v1.include_router(media.router)
api_v1.include_router(exports.router)
api_v1.include_router(plans.router)

app.include_router(api_v1)
