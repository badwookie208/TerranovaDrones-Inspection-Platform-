"""Pytest fixtures.

Strategy:
- Env vars set BEFORE app modules import (so the engine binds to the test DB
  and AUTH_DEV_BYPASS is on).
- Schema built once per session by RUNNING THE MIGRATIONS — the same
  `alembic upgrade head` Render runs as its preDeployCommand.

  🔴 It used to be `Base.metadata.create_all`, and that made the suite test a
  schema that exists nowhere. Tests ran against exactly what the models
  declare; production ran the migrations and got something else. Nothing
  compared them, so 34 differences accumulated over 29 migrations unseen —
  including 23 timestamp columns that are naive in production while every test
  saw them as timezone-aware (#578, and `alembic/drift_baseline.txt`). A model
  change with no migration passed the entire suite and 500'd on deploy.

  The shortcut was faster; the cost was that green said nothing about the
  thing that ships.
- Each test truncates all tables before running, then creates the org/users
  it needs via the `seeded_org` fixture.

Required: a running Postgres+PostGIS at TEST_DATABASE_URL (default:
postgresql+asyncpg://terranova:terranova@localhost:5432/terranova_test).
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
from uuid import uuid4

# IMPORTANT: env must be set before importing app.*
os.environ.setdefault("ENV", "test")
os.environ.setdefault("AUTH_DEV_BYPASS", "true")
os.environ.setdefault(
    "DATABASE_URL",
    os.environ.get(
        "TEST_DATABASE_URL",
        "postgresql+asyncpg://terranova:terranova@localhost:5432/terranova_test",
    ),
)

import asyncio  # noqa: E402

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.db.models import (  # noqa: E402
    Base,
    DefectType,
    Organization,
    Pilot,
    User,
    UserRole,
    VerticalType,
)
from app.db.session import AsyncSessionLocal, engine  # noqa: E402
from app.main import create_app  # noqa: E402
from tests.db_reset import reset_public_schema  # noqa: E402


@pytest.fixture(scope="session")
def event_loop():
    """Session-scoped loop so session-scoped async fixtures (setup_database) work."""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


def _run_migrations() -> None:
    """`alembic upgrade head`, in a subprocess, against DATABASE_URL.

    A subprocess rather than `alembic.command.upgrade` because alembic's env.py
    ends in `asyncio.run(...)`, which cannot nest inside the loop pytest-asyncio
    is already running. Shelling out also means the suite executes the EXACT
    command Render runs at deploy time — which is the property this whole change
    exists to buy.
    """
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(pathlib.Path(__file__).resolve().parent.parent),
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            "alembic upgrade head failed while building the test schema.\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )


@pytest_asyncio.fixture(scope="session", autouse=True)
async def setup_database():
    """Build the schema from the MIGRATIONS, then seed, once per session."""
    # Clean slate first: `alembic upgrade head` starts from nothing, and a
    # schema left by a create_all-era run would make it fail at 0001. Dropping
    # the schema takes the postgis extension with it — migration 0001 recreates
    # it, which is exactly what happens on a fresh production database.
    # reset_public_schema bounds the wait for the exclusive lock and, on
    # timeout, names the connections holding it. Unbounded, this hung with zero
    # output whenever a second run shared the database — see tests/db_reset.py.
    async with engine.begin() as conn:
        await reset_public_schema(conn)
    await engine.dispose()

    _run_migrations()

    yield

    async with engine.begin() as conn:
        await reset_public_schema(conn)
    await engine.dispose()


@pytest_asyncio.fixture(autouse=True)
async def clean_tables():
    """Truncate all data tables before each test (defect_types reseeded per-test)."""
    async with AsyncSessionLocal() as s:
        # Order matters — children before parents. Easier: CASCADE everything.
        for table in reversed(Base.metadata.sorted_tables):
            await s.execute(text(f'TRUNCATE TABLE "{table.name}" RESTART IDENTITY CASCADE'))
        await s.commit()
    yield


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    """Reset the slowapi limiter before each test so per-IP counters don't
    bleed across tests (the in-memory store is keyed on 127.0.0.1 for every
    test, so site/upload POSTs otherwise accumulate toward the 60/min cap
    and later tests spuriously 429). Rate-limit-specific tests still exercise
    their own within-test bursts."""
    from app.middleware.rate_limit import limiter

    limiter.reset()
    yield


@pytest_asyncio.fixture
async def db():
    async with AsyncSessionLocal() as session:
        yield session


@pytest_asyncio.fixture
async def seeded_full_taxonomy(db):
    """All 11 solar defect codes seeded — for parser/pipeline tests that
    exercise the full Terra type mapping."""
    codes = [
        ("hotspot_single", "Single-cell hotspot", 2),
        ("hotspot_multi", "Multi-cell hotspot cluster", 4),
        ("bypass_diode", "Bypass diode failure", 4),
        ("string_outage", "String outage", 5),
        ("pid", "Potential induced degradation", 3),
        ("cell_crack", "Cell crack", 3),
        ("soiling", "Soiling", 2),
        ("vegetation", "Vegetation shading", 3),
        ("junction_box", "Junction box failure", 4),
        ("disconnected", "Disconnected module", 5),
        ("none_detected", "No defect detected", 1),
    ]
    rows = [
        DefectType(
            id=uuid4(),
            vertical=VerticalType.SOLAR,
            code=c,
            display_name=name,
            default_severity=sev,
        )
        for c, name, sev in codes
    ]
    db.add_all(rows)
    await db.commit()
    return {r.code: r for r in rows}


@pytest_asyncio.fixture
async def seeded_defect_types(db):
    """Insert a handful of solar defect_types for tests to reference."""
    rows = [
        DefectType(
            id=uuid4(),
            vertical=VerticalType.SOLAR,
            code="hotspot_multi",
            display_name="Multi-cell hotspot",
            iec_reference="62446-3 §6.2.2",
            default_severity=4,
        ),
        DefectType(
            id=uuid4(),
            vertical=VerticalType.SOLAR,
            code="string_outage",
            display_name="String outage",
            iec_reference="62446-3 §6.4",
            default_severity=5,
        ),
        DefectType(
            id=uuid4(),
            vertical=VerticalType.SOLAR,
            code="soiling",
            display_name="Soiling",
            iec_reference="62446-3 §6.6",
            default_severity=2,
        ),
    ]
    db.add_all(rows)
    await db.commit()
    return {r.code: r for r in rows}


@pytest_asyncio.fixture
async def seeded_org(db):
    """Create one org + admin + viewer + a Terranova platform-staff user.
    Returns (org, admin, viewer). Staff user (staff@test.dev, reachable via
    `staff_headers`) is seeded too for the cross-org endpoints."""
    org = Organization(name="Test Org", slug="test-org")
    db.add(org)
    await db.flush()
    admin = User(
        organization_id=org.id,
        clerk_user_id="user_test_admin",
        email="admin@test.dev",
        full_name="Admin",
        role=UserRole.ADMIN,
    )
    viewer = User(
        organization_id=org.id,
        clerk_user_id="user_test_viewer",
        email="viewer@test.dev",
        full_name="Viewer",
        role=UserRole.VIEWER,
    )
    # Terranova staff: per-org role is incidental (kept VIEWER so this user
    # isn't an admin recipient in per-org admin queries like the weekly
    # digest); is_platform_staff is what grants the cross-org endpoints +
    # all-orgs read scope.
    staff = User(
        organization_id=org.id,
        clerk_user_id="user_test_staff",
        email="staff@test.dev",
        full_name="Terranova Staff",
        role=UserRole.VIEWER,
        is_platform_staff=True,
    )
    db.add_all([admin, viewer, staff])
    await db.commit()
    await db.refresh(org)
    await db.refresh(admin)
    await db.refresh(viewer)
    return org, admin, viewer


@pytest_asyncio.fixture
async def seeded_other_org(db):
    """A second, unrelated org + user — used for cross-tenant isolation tests."""
    org = Organization(name="Other Org", slug="other-org")
    db.add(org)
    await db.flush()
    user = User(
        organization_id=org.id,
        clerk_user_id="user_other_admin",
        email="other@test.dev",
        full_name="Other Admin",
        role=UserRole.ADMIN,
    )
    db.add(user)
    await db.commit()
    await db.refresh(org)
    return org, user


@pytest_asyncio.fixture
async def seeded_pilot(db):
    """An active marketplace pilot with a linked Clerk identity, reachable via
    `pilot_headers` (dev-pilot- bypass). West Texas home base so the geo-match
    tests and the seeded-site fixtures line up. Returns the Pilot row."""
    pilot = Pilot(
        name="Pat Pilot",
        email="pilot@test.dev",
        clerk_user_id="pilot_test_clerk",
        home_location="SRID=4326;POINT(-102.1 31.9)",
        service_radius_km=300.0,
        status="active",
    )
    db.add(pilot)
    await db.commit()
    await db.refresh(pilot)
    return pilot


@pytest.fixture
def pilot_headers():
    return {"Authorization": "Bearer dev-pilot-pilot@test.dev"}


@pytest.fixture
def admin_headers():
    return {"Authorization": "Bearer dev-admin@test.dev"}


@pytest.fixture
def staff_headers():
    return {"Authorization": "Bearer dev-staff@test.dev"}


@pytest.fixture
def viewer_headers():
    return {"Authorization": "Bearer dev-viewer@test.dev"}


@pytest.fixture
def other_headers():
    return {"Authorization": "Bearer dev-other@test.dev"}


@pytest_asyncio.fixture
async def client():
    app = create_app()
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as c:
        yield c
