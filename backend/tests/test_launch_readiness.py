import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.db.bootstrap_prod import bootstrap_production_admin
from app.db.models import Mess, Payment, Subscription, User
from app.db.reset_for_production import main as reset_cli_main, reset_database_for_production
from app.db.seed import run_seed


@pytest.mark.asyncio
async def test_health_endpoints_report_ok_db(client: AsyncClient):
    r_root = await client.get("/health")
    assert r_root.status_code == 200
    assert r_root.json()["status"] == "ok"
    assert r_root.json()["database"] == "ok"

    r_api = await client.get("/api/v1/health")
    assert r_api.status_code == 200
    assert r_api.json()["status"] == "ok"
    assert r_api.json()["database"] == "ok"


@pytest.mark.asyncio
async def test_seed_refuses_to_run_in_production(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("APP_ENV", "production")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="Refusing to run development seed.py"):
            await run_seed()
    finally:
        monkeypatch.delenv("APP_ENV", raising=False)
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_production_bootstrap_idempotent_with_zero_dummy_data(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.delenv("SUPER_ADMIN_EMAIL", raising=False)
    monkeypatch.delenv("SUPER_ADMIN_PASSWORD", raising=False)
    with pytest.raises(RuntimeError, match="SUPER_ADMIN_EMAIL"):
        await bootstrap_production_admin(db_session)

    monkeypatch.setenv("SUPER_ADMIN_EMAIL", "launch-admin@messora.in")
    monkeypatch.setenv("SUPER_ADMIN_PASSWORD", "ProdLaunch#98765")
    monkeypatch.setenv("SUPER_ADMIN_NAME", "Launch Admin")

    first = await bootstrap_production_admin(db_session)
    assert first["created"] is True
    assert first["email"] == "launch-admin@messora.in"

    second = await bootstrap_production_admin(db_session)
    assert second["created"] is False
    assert second["user_id"] == first["user_id"]

    # Strictly zero sample messes, subscriptions, or payments created
    assert (await db_session.scalar(select(func.count(Mess.id)))) == 0
    assert (await db_session.scalar(select(func.count(Subscription.id)))) == 0
    assert (await db_session.scalar(select(func.count(Payment.id)))) == 0
    assert (await db_session.scalar(select(func.count(User.id)))) == 1


@pytest.mark.asyncio
async def test_reset_for_production_requires_confirm_flag_and_wipes_cleanly(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    # CLI without --confirm-wipe must refuse with exit code 2
    assert reset_cli_main([]) == 2

    with pytest.raises(RuntimeError, match="confirm-wipe"):
        await reset_database_for_production(db_session, confirm_wipe=False)

    monkeypatch.setenv("SUPER_ADMIN_EMAIL", "wipe-admin@messora.in")
    monkeypatch.setenv("SUPER_ADMIN_PASSWORD", "ProdLaunch#98765")
    await bootstrap_production_admin(db_session)

    summary = await reset_database_for_production(db_session, confirm_wipe=True)
    assert summary["after"]["messes"] == 0
    assert summary["after"]["users_non_admin"] == 0
    assert summary["after"]["users_total"] == 0


def test_cors_strips_wildcard_and_supports_secret_key_alias():
    s = Settings(
        _env_file=None,
        APP_ENV="production",
        CORS_ORIGINS="https://messora.vercel.app, *, https://www.messora.in",
        SECRET_KEY="super-long-production-secret-key-at-least-32-chars",
    )
    assert "*" not in s.cors_origins_list
    assert s.cors_origins_list == ["https://messora.vercel.app", "https://www.messora.in"]
    assert s.JWT_SECRET_KEY == "super-long-production-secret-key-at-least-32-chars"
