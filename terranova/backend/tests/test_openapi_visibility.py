"""OpenAPI / Swagger / ReDoc visibility tests.

Customer-onboarding newcomer-assessment-2026-06-28 S2.2: in prod the
auto-generated docs are hidden by default so the 27-endpoint API
surface isn't enumerable to anonymous visitors. Override via
`expose_openapi_docs=true` for staging + internal-integrator workflows.

The conftest forces env=test so the suite's default `client` fixture
sees docs ENABLED. These tests bypass the default app and construct
a fresh FastAPI instance under different env / override settings to
prove all four states (env=prod + no override / env=prod + override /
env!=prod no matter the override).
"""
from __future__ import annotations

from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app


def _make_settings(**overrides) -> Settings:
    """Build a Settings instance with the given overrides, defaults otherwise.

    Supplies valid prod-auth config (a webhook secret + no dev-bypass) by
    default so the ``env="prod"``/``"staging"`` cases below satisfy the
    fail-closed boot guard in ``Settings`` — these tests exercise OpenAPI
    visibility, not the auth guard, so they must not trip it. Override either
    key explicitly to test the guard itself (see tests/test_config.py).
    """
    base = {
        "env": "test",
        "database_url": "postgresql+asyncpg://terranova:terranova@localhost:5432/terranova_test",
        "clerk_webhook_signing_secret": "whsec_test",
        "auth_dev_bypass": False,
    }
    base.update(overrides)
    return Settings(**base)


def _make_app_with_settings(settings: Settings):
    """Construct a FastAPI app under the given settings.

    `create_app()` reads via `get_settings()`, so patch that name to
    return our override during construction.
    """
    with patch("app.main.get_settings", return_value=settings):
        return create_app()


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
async def test_docs_hidden_in_prod_by_default(path):
    settings = _make_settings(env="prod", expose_openapi_docs=False)
    app = _make_app_with_settings(settings)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.get(path)
    assert r.status_code == 404, (
        f"{path} should 404 when env=prod and expose_openapi_docs=False; "
        f"got {r.status_code}"
    )


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
async def test_docs_visible_in_prod_with_override(path):
    settings = _make_settings(env="prod", expose_openapi_docs=True)
    app = _make_app_with_settings(settings)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.get(path)
    assert r.status_code == 200, (
        f"{path} should 200 when env=prod and expose_openapi_docs=True; "
        f"got {r.status_code}"
    )


@pytest.mark.parametrize("env", ["local", "dev", "staging", "test"])
@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
async def test_docs_visible_in_non_prod_envs(env, path):
    """Override is irrelevant outside prod — docs always visible in
    local / dev / staging / test to keep developer workflow friction-
    free."""
    settings = _make_settings(env=env, expose_openapi_docs=False)
    app = _make_app_with_settings(settings)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.get(path)
    assert r.status_code == 200, (
        f"{path} should 200 when env={env} regardless of override; "
        f"got {r.status_code}"
    )
