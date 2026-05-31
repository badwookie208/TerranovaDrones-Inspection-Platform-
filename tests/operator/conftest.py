from __future__ import annotations

"""Fixtures for the operator-HMI tests.

Forces ``QT_QPA_PLATFORM=offscreen`` before any PySide6 import so the
suite runs identically under the CI Windows runner and on a developer
laptop without a display. CI also sets the env var on the pytest step
as belt-and-braces, but the assignment here makes ``pytest tests/operator``
work locally without environment setup.

Synthetic repo fixtures
-----------------------

:func:`make_synthetic_customer` and :func:`make_synthetic_site` build
minimal TOML files matching the schemas in ``customers/_template/``
and ``sites/*/site.toml`` so tests don't depend on the real on-disk
data (which evolves between PRs).
"""

import os
import textwrap
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _write(path: Path, contents: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(contents).lstrip(), encoding="utf-8")


def make_synthetic_customer(
    repo_root: Path,
    slug: str,
    *,
    legal_name: str = "Synthetic Holdings",
    trade_name: str = "",
    total_capacity_mw: float = 100.0,
    inspection_cadence: str = "annual",
    date_onboarded: str = "2026-01-01",
) -> Path:
    customer_dir = repo_root / "customers" / slug
    _write(
        customer_dir / "customer.toml",
        f"""
        [identity]
        legal_name     = "{legal_name}"
        trade_name     = "{trade_name}"
        slug           = "{slug}"
        naics          = "221114"
        date_onboarded = "{date_onboarded}"
        nda_on_file    = false

        [portfolio]
        total_capacity_mw  = {total_capacity_mw}
        inspection_cadence = "{inspection_cadence}"
        """,
    )
    return customer_dir


def make_synthetic_site(
    repo_root: Path,
    folder: str,
    *,
    name: str,
    customer_slug: str,
    customer_name: str = "",
    flight_date: str = "2026-03-15",
    capacity_mw: float = 50.0,
    location: str = "Test Basin, TX",
    aircraft: str = "M3T",
) -> Path:
    site_dir = repo_root / "sites" / folder
    slug_line = f'slug = "{customer_slug}"\n' if customer_slug else ""
    _write(
        site_dir / "site.toml",
        f"""
        [site]
        name        = "{name}"
        short_id    = "{folder}"
        capacity_mw = {capacity_mw}
        location    = "{location}"

        [customer]
        {slug_line}name = "{customer_name or customer_slug}"

        [flight]
        date     = "{flight_date}"
        aircraft = "{aircraft}"
        """,
    )
    return site_dir


@pytest.fixture
def synthetic_repo(tmp_path: Path) -> Path:
    """A tmp_path repo with two customers and a mix of associated / orphan sites."""
    make_synthetic_customer(
        tmp_path, "acme", trade_name="Acme Energy", total_capacity_mw=850
    )
    make_synthetic_customer(tmp_path, "permian", legal_name="Orsted", total_capacity_mw=120)
    # _template should be ignored.
    make_synthetic_customer(tmp_path, "_template")

    make_synthetic_site(
        tmp_path, "acme-east-2026-03-15", name="Acme East", customer_slug="acme",
        flight_date="2026-03-15",
    )
    make_synthetic_site(
        tmp_path, "acme-west-2026-04-20", name="Acme West", customer_slug="acme",
        flight_date="2026-04-20",
    )
    make_synthetic_site(
        tmp_path, "permian-1-2026-05-01", name="Permian 1", customer_slug="permian",
        flight_date="2026-05-01",
    )
    # Orphan: slug points at a customer that doesn't exist.
    make_synthetic_site(
        tmp_path, "ghost-2026-05-22", name="Ghost", customer_slug="terranova-demo",
        flight_date="2026-05-22",
    )
    # Orphan: empty slug.
    make_synthetic_site(
        tmp_path, "example-methane-2026-05-20", name="Example Methane", customer_slug="",
        flight_date="2026-05-20",
    )
    return tmp_path
