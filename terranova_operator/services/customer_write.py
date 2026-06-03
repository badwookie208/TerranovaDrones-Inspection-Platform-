from __future__ import annotations

"""Customer-creation / customer-update write path.

The Customers screen's New + Edit buttons read into a typed payload
(:class:`CustomerPayload`) and call :func:`save_customer` to write it
to disk as ``customers/<slug>/customer.toml``. The edit path reads
the existing file first so any TOML keys outside the form's scope —
``[technical_defaults]``, ``[economics_defaults]``, ``[branding]``,
``[report_preferences]``, ``[severity_thresholds]``, ``[operations]``,
``[compliance]``, ``[notes]`` — are preserved verbatim. The form only
mutates the sections it surfaces.

No Qt dependency. Slug validation rules mirror the documented
constraint in ``customers/_template/customer.toml`` (``slug must be
URL/path-safe and match folder name``).
"""

import copy
import logging
import os
import re
import subprocess
import tomllib
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import tomli_w

from tnv.audit_log import emit_customer_event
from terranova_operator.services.customers import load_sites, sites_for_customer

logger = logging.getLogger(__name__)


CUSTOMERS_DIRNAME = "customers"
TEMPLATE_CUSTOMER_SLUG = "_template"

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}[a-z0-9]$")


@dataclass
class CustomerPayload:
    """Form-level shape; mirrors customer.toml's [identity] / [contacts.*]
    / [portfolio] / [delivery] sections. Only fields surfaced by the
    form live here — unknown TOML keys are preserved by reading the
    existing file at write time."""

    slug: str
    legal_name: str
    trade_name: str = ""
    naics: str = "221114"
    master_agreement: str = ""
    nda_on_file: bool = False
    date_onboarded: str = ""

    primary_name: str = ""
    primary_title: str = ""
    primary_email: str = ""
    primary_phone: str = ""

    technical_name: str = ""
    technical_title: str = ""
    technical_email: str = ""
    technical_phone: str = ""

    billing_name: str = ""
    billing_email: str = ""
    billing_phone: str = ""
    billing_address: str = ""
    ap_email: str = ""
    po_required: bool = False
    payment_terms: str = "Net 30"

    total_sites: int = 0
    total_capacity_mw: float = 0.0
    recurring_inspections: bool = False
    inspection_cadence: str = "annual"
    storm_response_oncall: bool = False

    delivery_method: str = "secure-link"
    secure_link_ttl_days: int = 30
    customer_s3_bucket: str = ""
    customer_s3_path: str = ""
    delivery_sla_hours: int = 48
    weekend_delivery_ok: bool = False


def slugify(text: str) -> str:
    """Derive a slug from a legal name. Lowercase, ASCII letters /
    digits / hyphens; collapses runs of separators, trims leading and
    trailing separators."""
    lower = text.lower()
    out = re.sub(r"[^a-z0-9]+", "-", lower).strip("-")
    return out[:64]


def is_valid_slug(slug: str) -> bool:
    return bool(_SLUG_RE.match(slug)) and slug != TEMPLATE_CUSTOMER_SLUG


def slug_exists(repo_root: Path, slug: str) -> bool:
    return (repo_root / CUSTOMERS_DIRNAME / slug / "customer.toml").is_file()


def customer_toml_path(repo_root: Path, slug: str) -> Path:
    return repo_root / CUSTOMERS_DIRNAME / slug / "customer.toml"


def _existing_data(repo_root: Path, slug: str) -> dict:
    path = customer_toml_path(repo_root, slug)
    if not path.is_file():
        return {}
    try:
        with open(path, "rb") as f:
            return tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        logger.warning("customer_write: could not read %s: %s", path, exc)
        return {}


def _apply_payload(existing: dict, payload: CustomerPayload) -> dict:
    """Merge ``payload`` onto ``existing``; unknown sections survive."""
    out = dict(existing)
    out.setdefault("identity", {})
    out.setdefault("contacts", {})
    out["contacts"].setdefault("primary", {})
    out["contacts"].setdefault("technical", {})
    out["contacts"].setdefault("billing", {})
    out.setdefault("portfolio", {})
    out.setdefault("delivery", {})

    out["identity"].update(
        {
            "legal_name": payload.legal_name,
            "trade_name": payload.trade_name,
            "slug": payload.slug,
            "naics": payload.naics,
            "master_agreement": payload.master_agreement,
            "nda_on_file": payload.nda_on_file,
            "date_onboarded": payload.date_onboarded,
        }
    )
    out["contacts"]["primary"].update(
        {
            "name": payload.primary_name,
            "title": payload.primary_title,
            "email": payload.primary_email,
            "phone": payload.primary_phone,
        }
    )
    out["contacts"]["technical"].update(
        {
            "name": payload.technical_name,
            "title": payload.technical_title,
            "email": payload.technical_email,
            "phone": payload.technical_phone,
        }
    )
    out["contacts"]["billing"].update(
        {
            "name": payload.billing_name,
            "email": payload.billing_email,
            "phone": payload.billing_phone,
            "billing_address": payload.billing_address,
            "ap_email": payload.ap_email,
            "po_required": payload.po_required,
            "payment_terms": payload.payment_terms,
        }
    )
    out["portfolio"].update(
        {
            "total_sites": int(payload.total_sites),
            "total_capacity_mw": float(payload.total_capacity_mw),
            "recurring_inspections": payload.recurring_inspections,
            "inspection_cadence": payload.inspection_cadence,
            "storm_response_oncall": payload.storm_response_oncall,
        }
    )
    out["delivery"].update(
        {
            "method": payload.delivery_method,
            "secure_link_ttl_days": int(payload.secure_link_ttl_days),
            "customer_s3_bucket": payload.customer_s3_bucket,
            "customer_s3_path": payload.customer_s3_path,
            "delivery_sla_hours": int(payload.delivery_sla_hours),
            "weekend_delivery_ok": payload.weekend_delivery_ok,
        }
    )
    return out


def save_customer(repo_root: Path, payload: CustomerPayload) -> Path:
    """Write ``customers/<slug>/customer.toml``.

    For a slug that already exists, the prior file is read first so
    unknown sections (``[technical_defaults]``, ``[branding]``,
    ``[notes]``, etc.) are preserved verbatim. For a fresh slug, a
    minimal file is written from the payload.

    Emits a ``customer.created`` or ``customer.edited`` event to
    ``<customer_dir>/audit_log.jsonl`` via
    :func:`tnv.audit_log.emit_customer_event` — the emit is best-effort
    (never raises) and runs after the TOML write completes.

    Returns the path of the written file.

    Raises:
        ValueError if the slug fails :func:`is_valid_slug`.
    """
    if not is_valid_slug(payload.slug):
        raise ValueError(
            f"Invalid slug {payload.slug!r}: must be lowercase ASCII letters / "
            "digits / hyphens, 3–64 chars, not '_template'."
        )

    existing = _existing_data(repo_root, payload.slug)
    is_create = not existing
    # _apply_payload mutates the nested dicts in ``existing`` in place
    # (shallow copy), so snapshot before merging to compute the diff.
    before_snapshot = copy.deepcopy(existing)
    merged = _apply_payload(existing, payload)

    path = customer_toml_path(repo_root, payload.slug)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        tomli_w.dump(merged, f)

    customer_dir = path.parent
    actor = _operator_actor(repo_root)
    if is_create:
        emit_customer_event(
            customer_dir,
            event_type="customer.created",
            severity="notice",
            customer_slug=payload.slug,
            actor=actor,
            details={
                "slug": payload.slug,
                "legal_name": payload.legal_name,
                "trade_name": payload.trade_name,
            },
        )
    else:
        fields_changed = _diff_customer_fields(before_snapshot, merged)
        emit_customer_event(
            customer_dir,
            event_type="customer.edited",
            severity="notice",
            customer_slug=payload.slug,
            actor=actor,
            details={
                "slug": payload.slug,
                "legal_name": payload.legal_name,
                "trade_name": payload.trade_name,
                "fields_changed": fields_changed,
            },
        )
    return path


def load_payload(repo_root: Path, slug: str) -> CustomerPayload | None:
    """Read an existing customer back into a :class:`CustomerPayload`."""
    if not slug_exists(repo_root, slug):
        return None
    data = _existing_data(repo_root, slug)
    identity = data.get("identity", {})
    contacts = data.get("contacts", {})
    primary = contacts.get("primary", {}) if isinstance(contacts, dict) else {}
    technical = contacts.get("technical", {}) if isinstance(contacts, dict) else {}
    billing = contacts.get("billing", {}) if isinstance(contacts, dict) else {}
    portfolio = data.get("portfolio", {})
    delivery = data.get("delivery", {})

    def _str(d: dict, key: str, default: str = "") -> str:
        v = d.get(key, default)
        return v if isinstance(v, str) else default

    def _bool(d: dict, key: str, default: bool = False) -> bool:
        v = d.get(key, default)
        return v if isinstance(v, bool) else default

    def _int(d: dict, key: str, default: int = 0) -> int:
        v = d.get(key, default)
        return int(v) if isinstance(v, (int, float)) else default

    def _float(d: dict, key: str, default: float = 0.0) -> float:
        v = d.get(key, default)
        return float(v) if isinstance(v, (int, float)) else default

    return CustomerPayload(
        slug=_str(identity, "slug", slug),
        legal_name=_str(identity, "legal_name"),
        trade_name=_str(identity, "trade_name"),
        naics=_str(identity, "naics", "221114"),
        master_agreement=_str(identity, "master_agreement"),
        nda_on_file=_bool(identity, "nda_on_file"),
        date_onboarded=_str(identity, "date_onboarded"),
        primary_name=_str(primary, "name"),
        primary_title=_str(primary, "title"),
        primary_email=_str(primary, "email"),
        primary_phone=_str(primary, "phone"),
        technical_name=_str(technical, "name"),
        technical_title=_str(technical, "title"),
        technical_email=_str(technical, "email"),
        technical_phone=_str(technical, "phone"),
        billing_name=_str(billing, "name"),
        billing_email=_str(billing, "email"),
        billing_phone=_str(billing, "phone"),
        billing_address=_str(billing, "billing_address"),
        ap_email=_str(billing, "ap_email"),
        po_required=_bool(billing, "po_required"),
        payment_terms=_str(billing, "payment_terms", "Net 30"),
        total_sites=_int(portfolio, "total_sites"),
        total_capacity_mw=_float(portfolio, "total_capacity_mw"),
        recurring_inspections=_bool(portfolio, "recurring_inspections"),
        inspection_cadence=_str(portfolio, "inspection_cadence", "annual"),
        storm_response_oncall=_bool(portfolio, "storm_response_oncall"),
        delivery_method=_str(delivery, "method", "secure-link"),
        secure_link_ttl_days=_int(delivery, "secure_link_ttl_days", 30),
        customer_s3_bucket=_str(delivery, "customer_s3_bucket"),
        customer_s3_path=_str(delivery, "customer_s3_path"),
        delivery_sla_hours=_int(delivery, "delivery_sla_hours", 48),
        weekend_delivery_ok=_bool(delivery, "weekend_delivery_ok"),
    )


CADENCE_CHOICES: tuple[str, ...] = ("annual", "semi-annual", "quarterly", "ad-hoc")
DELIVERY_METHOD_CHOICES: tuple[str, ...] = ("secure-link", "customer-s3", "email", "usb")


# ---------------------------------------------------------------------------
# Actor + diff helpers for the audit-log emits
# ---------------------------------------------------------------------------


def _operator_actor(repo_root: Path) -> str:
    """Return ``operator:<git-user.email-or-USERNAME>``.

    Mirrors :func:`tnv.post_commit_hook._git_actor` so customer events
    name the same actor a git commit would, when available. Falls back
    to ``$env:USERNAME`` (or the POSIX ``USER``) and finally ``unknown``.
    """
    try:
        result = subprocess.run(
            ["git", "config", "user.email"],
            capture_output=True,
            text=True,
            cwd=str(repo_root),
            timeout=5,
        )
        if result.returncode == 0 and result.stdout.strip():
            return f"operator:{result.stdout.strip()}"
    except (OSError, subprocess.SubprocessError):
        pass
    username = os.environ.get("USERNAME") or os.environ.get("USER") or "unknown"
    return f"operator:{username}"


_CUSTOMER_AUDIT_PATHS: tuple[tuple[str, ...], ...] = (
    ("identity", "legal_name"),
    ("identity", "trade_name"),
    ("identity", "naics"),
    ("identity", "master_agreement"),
    ("identity", "nda_on_file"),
    ("identity", "date_onboarded"),
    ("contacts", "primary", "name"),
    ("contacts", "primary", "title"),
    ("contacts", "primary", "email"),
    ("contacts", "primary", "phone"),
    ("contacts", "technical", "name"),
    ("contacts", "technical", "title"),
    ("contacts", "technical", "email"),
    ("contacts", "technical", "phone"),
    ("contacts", "billing", "name"),
    ("contacts", "billing", "email"),
    ("contacts", "billing", "phone"),
    ("contacts", "billing", "billing_address"),
    ("contacts", "billing", "ap_email"),
    ("contacts", "billing", "po_required"),
    ("contacts", "billing", "payment_terms"),
    ("portfolio", "total_sites"),
    ("portfolio", "total_capacity_mw"),
    ("portfolio", "recurring_inspections"),
    ("portfolio", "inspection_cadence"),
    ("portfolio", "storm_response_oncall"),
    ("delivery", "method"),
    ("delivery", "secure_link_ttl_days"),
    ("delivery", "customer_s3_bucket"),
    ("delivery", "customer_s3_path"),
    ("delivery", "delivery_sla_hours"),
    ("delivery", "weekend_delivery_ok"),
)


def _get_nested(data: dict, path: tuple[str, ...]):
    cursor = data
    for key in path:
        if not isinstance(cursor, dict):
            return None
        cursor = cursor.get(key)
    return cursor


def _diff_customer_fields(before: dict, after: dict) -> list[str]:
    """Return dotted field paths whose value changed between ``before``
    and ``after``. Walks only the form-managed paths; ``[branding]`` /
    ``[notes]`` / other unknown sections preserved by ``_apply_payload``
    don't appear here because the form doesn't surface them."""
    changed: list[str] = []
    for path in _CUSTOMER_AUDIT_PATHS:
        if _get_nested(before, path) != _get_nested(after, path):
            changed.append(".".join(path))
    return changed


# ---------------------------------------------------------------------------
# Delete / archive
# ---------------------------------------------------------------------------


def can_delete_customer(repo_root: Path, slug: str) -> tuple[bool, str]:
    """Return ``(allowed, reason)``.

    Soft-cascade gate: the operator can archive a customer iff no site
    folders have ``[customer].slug == <slug>``. The block message
    enumerates the blocking sites so the operator sees what's tied
    to the customer without having to dig.
    """
    if not slug_exists(repo_root, slug):
        return False, f"No customer with slug {slug!r} on disk."
    bound = sites_for_customer(load_sites(repo_root), slug)
    if bound:
        names = ", ".join(s.short_id for s in bound[:5])
        more = "" if len(bound) <= 5 else f" (+{len(bound) - 5} more)"
        return (
            False,
            (
                f"{len(bound)} site folder(s) still point at this customer: "
                f"{names}{more}. Archive those sites first."
            ),
        )
    return True, ""


def archive_customer(repo_root: Path, slug: str) -> Path:
    """Rename ``customers/<slug>/`` to
    ``customers/.archived-<slug>-<YYYYMMDD-HHMMSS>/``.

    Hidden-prefix (``.``) means :func:`load_customers` skips it, so
    archived customers don't surface in the GUI. Operators recover by
    renaming the directory back from a file manager.

    Raises:
        FileNotFoundError if the customer directory doesn't exist.
        RuntimeError if :func:`can_delete_customer` returns False —
        callers must check first; this function is the write half of
        the gated action.
    """
    source = repo_root / CUSTOMERS_DIRNAME / slug
    if not source.is_dir():
        raise FileNotFoundError(f"Customer directory not found: {source}")

    allowed, reason = can_delete_customer(repo_root, slug)
    if not allowed:
        raise RuntimeError(reason)

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = repo_root / CUSTOMERS_DIRNAME / f".archived-{slug}-{stamp}"
    # Collision is exceptionally unlikely (same-second double archive),
    # but be deterministic just in case.
    suffix = 0
    while target.exists():
        suffix += 1
        target = repo_root / CUSTOMERS_DIRNAME / f".archived-{slug}-{stamp}-{suffix}"

    # Snapshot the legal/trade name for the event before the dir moves.
    existing = _existing_data(repo_root, slug)
    identity = existing.get("identity", {}) if isinstance(existing.get("identity"), dict) else {}
    legal_name = identity.get("legal_name", "") if isinstance(identity.get("legal_name"), str) else ""
    trade_name = identity.get("trade_name", "") if isinstance(identity.get("trade_name"), str) else ""

    source.rename(target)
    logger.info("customer_write: archived %s -> %s", slug, target)

    # Emit AFTER the rename so the audit log lands inside the archived
    # directory (which is the permanent home of the record). Best-effort.
    emit_customer_event(
        target,
        event_type="customer.archived",
        severity="notice",
        customer_slug=slug,
        actor=_operator_actor(repo_root),
        details={
            "slug": slug,
            "legal_name": legal_name,
            "trade_name": trade_name,
            "archived_to": target.name,
        },
    )
    return target
