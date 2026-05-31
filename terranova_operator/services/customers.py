from __future__ import annotations

"""Filesystem-backed read layer for customers and sites.

Pure Python — no Qt dependency — so it can be unit-tested under the
plain ``tests/`` discovery and reused by future automation that needs
to enumerate customers without spinning a GUI.

Schema discovery
----------------

* Every directory under ``<repo>/customers/`` that contains a
  ``customer.toml`` and is not the ``_template`` directory is treated as
  a customer.
* Every directory under ``<repo>/sites/`` that contains a ``site.toml``
  is treated as one inspection (the platform's site-per-flight model
  per DESIGN.md §4.4).
* A site is associated with a customer when its ``[customer].slug``
  exactly matches a customer's ``[identity].slug``. Sites with a
  missing slug, an empty slug, or a slug that points at no on-disk
  customer are surfaced as orphans rather than dropped.

Empty-field fallback
--------------------

``customer.trade_name`` is canonically empty on real customers whose
trade name matches their legal name (e.g. Orsted). The repository
layer never collapses empty trade names — that's a presentation
decision. :func:`Customer.display_name` does the fallback for the UI.
"""

import logging
import tomllib
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

CUSTOMERS_DIRNAME = "customers"
SITES_DIRNAME = "sites"
TEMPLATE_CUSTOMER_SLUG = "_template"


@dataclass(frozen=True)
class Customer:
    slug: str
    legal_name: str
    trade_name: str
    naics: str
    date_onboarded: str
    total_capacity_mw: float
    inspection_cadence: str
    nda_on_file: bool
    source_path: Path

    @property
    def display_name(self) -> str:
        return self.trade_name or self.legal_name or self.slug


@dataclass(frozen=True)
class Site:
    short_id: str
    name: str
    customer_slug: str
    customer_name: str
    location: str
    capacity_mw: float
    flight_date: str
    aircraft: str
    source_path: Path

    @property
    def is_orphan(self) -> bool:
        return not self.customer_slug


def _read_toml(path: Path) -> dict:
    try:
        with open(path, "rb") as f:
            return tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        logger.warning("customers: could not read %s: %s", path, exc)
        return {}


def _as_str(value: object, default: str = "") -> str:
    return value if isinstance(value, str) else default


def _as_float(value: object, default: float = 0.0) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    return default


def _as_bool(value: object, default: bool = False) -> bool:
    return value if isinstance(value, bool) else default


def parse_customer(customer_dir: Path) -> Customer | None:
    toml_path = customer_dir / "customer.toml"
    if not toml_path.is_file():
        return None
    data = _read_toml(toml_path)
    identity = data.get("identity", {})
    portfolio = data.get("portfolio", {})

    slug = _as_str(identity.get("slug")) or customer_dir.name
    return Customer(
        slug=slug,
        legal_name=_as_str(identity.get("legal_name")),
        trade_name=_as_str(identity.get("trade_name")),
        naics=_as_str(identity.get("naics")),
        date_onboarded=_as_str(identity.get("date_onboarded")),
        nda_on_file=_as_bool(identity.get("nda_on_file")),
        total_capacity_mw=_as_float(portfolio.get("total_capacity_mw")),
        inspection_cadence=_as_str(portfolio.get("inspection_cadence")),
        source_path=customer_dir,
    )


def parse_site(site_dir: Path) -> Site | None:
    toml_path = site_dir / "site.toml"
    if not toml_path.is_file():
        return None
    data = _read_toml(toml_path)
    site = data.get("site", {})
    customer = data.get("customer", {})
    flight = data.get("flight", {})

    return Site(
        short_id=_as_str(site.get("short_id")) or site_dir.name,
        name=_as_str(site.get("name")),
        customer_slug=_as_str(customer.get("slug")),
        customer_name=_as_str(customer.get("name")),
        location=_as_str(site.get("location")),
        capacity_mw=_as_float(site.get("capacity_mw")),
        flight_date=_as_str(flight.get("date")),
        aircraft=_as_str(flight.get("aircraft")),
        source_path=site_dir,
    )


def load_customers(repo_root: Path) -> list[Customer]:
    customers_dir = repo_root / CUSTOMERS_DIRNAME
    if not customers_dir.is_dir():
        return []
    out: list[Customer] = []
    for child in sorted(customers_dir.iterdir()):
        if not child.is_dir():
            continue
        if child.name == TEMPLATE_CUSTOMER_SLUG:
            continue
        # Dot-prefix directories (".archived-acme-20260531-211548", etc.)
        # are the archive surface for soft-deleted customers; skip them
        # so the GUI list reflects active customers only.
        if child.name.startswith("."):
            continue
        parsed = parse_customer(child)
        if parsed is not None:
            out.append(parsed)
    return out


def load_sites(repo_root: Path) -> list[Site]:
    sites_dir = repo_root / SITES_DIRNAME
    if not sites_dir.is_dir():
        return []
    out: list[Site] = []
    for child in sorted(sites_dir.iterdir()):
        if not child.is_dir():
            continue
        parsed = parse_site(child)
        if parsed is not None:
            out.append(parsed)
    return out


def site_counts_by_customer(sites: list[Site]) -> dict[str, int]:
    """Return ``{customer_slug: site_count}`` for every non-orphan site."""
    counts: dict[str, int] = {}
    for site in sites:
        if site.is_orphan:
            continue
        counts[site.customer_slug] = counts.get(site.customer_slug, 0) + 1
    return counts


def sites_for_customer(sites: list[Site], customer_slug: str) -> list[Site]:
    return [s for s in sites if s.customer_slug == customer_slug]


def orphan_sites(sites: list[Site], known_customer_slugs: set[str]) -> list[Site]:
    """Return sites whose slug is empty or points at no known customer."""
    return [s for s in sites if not s.customer_slug or s.customer_slug not in known_customer_slugs]
