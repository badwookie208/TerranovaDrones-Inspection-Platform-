"""Workflow-context-aware assistant snapshot (PR δ''.1 of the
adaptive-assistant arc).

The pure-Python boundary the operator HMI will pass through when
the assistant is asked a context-aware question ("explain what's
on this screen", "what does the last audit warning mean", "draft
an email about this finding"). Builds an :class:`AssistantContext`
from the current MainWindow state — screen identifier + selected
site + customer + finding + recent audit events + per-site rollup
metrics — that the future prompt-builder (PR δ''.2) and the
suggested-action surfaces (PR δ''.3) both consume.

Qt-free for the test surface. The Qt-side adapter that plucks
state out of :class:`terranova_operator.main_window.MainWindow`
+ passes a :class:`ContextSnapshot` here ships in PR δ''.3.

Best-effort everywhere — every IO failure (missing site.toml,
unreadable audit log, malformed JSON) falls through to a
defensible empty :class:`AssistantContext`. The future panel
renders a "no context" message rather than crashing the operator
workflow per the same Q8 posture PR β'' established for the
calibration narrator.
"""
from __future__ import annotations

import json
import logging
import tomllib
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from tnv.delivery.sensitivity import (
    DEFAULT_SENSITIVITY_CLASS,
    resolve_sensitivity_class_for_site,
)

logger = logging.getLogger(__name__)


#: Screen identifiers the assistant recognises. Mirrors the
#: ``screens_by_id`` keys in
#: :class:`terranova_operator.main_window.MainWindow`. Unknown
#: identifiers pass through as-is so a new screen added in a
#: future PR doesn't need to update this module — the assistant
#: just sees ``screen_id="my_new_screen"``.
KNOWN_SCREEN_IDS = frozenset({
    "customers", "sites", "wizard", "dashboard", "audit",
    # PR β'' AI assistant lives on the Process pipeline panel inside
    # the wizard screen; named separately so the prompt-builder can
    # tell the operator-on-Process apart from the operator-on-Intake.
    "process",
})


#: How many recent audit events to surface by default. The audit
#: log grows without bound (the platform retains 10 years per
#: ``compliance/audit_log_retention.md``); capping at this count
#: keeps the prompt size + assistant latency bounded. Callers can
#: override per-query.
_DEFAULT_MAX_RECENT_EVENTS = 12

#: How far back to look for recent events when the caller doesn't
#: supply a window. The Process screen's typical session is ~10–60
#: minutes; an hour catches the most-recent run plus any
#: troubleshooting events without dragging in a week of stale
#: signal.
_DEFAULT_RECENT_WINDOW_MINUTES = 60


@dataclass(frozen=True)
class SiteContext:
    """Snapshot of the currently-selected site's identity + rollup
    metrics. Built from ``site.toml`` + ``analysis/summary.json``."""

    short_id: str
    name: str
    location_id: str = ""
    vertical: str = ""
    capacity_mw: float | None = None
    location: str = ""
    customer_slug: str = ""

    # Per-run rollup metrics from summary.json (the same fields the
    # report cover-page + customer-portal CFO headline consume).
    anomaly_count: int | None = None
    high_severity_count: int | None = None
    affected_kw: float | None = None
    p1_recoverable_annual_usd: float | None = None


@dataclass(frozen=True)
class CustomerContext:
    """Snapshot of the currently-selected site's customer identity.
    Read from ``customers/<slug>/customer.toml`` when present."""

    slug: str
    legal_name: str = ""
    trade_name: str = ""


@dataclass(frozen=True)
class FindingContext:
    """The single selected anomaly's payload, when the operator is
    on a per-finding review surface (e.g. the Punchlist or the
    Anomaly Detail card). The whole :class:`ClassifiedAnomaly`
    dict round-trips here so the prompt-builder can surface
    whichever fields are relevant per Q5 redaction policy."""

    finding_id: str
    payload: dict


@dataclass(frozen=True)
class ContextSnapshot:
    """Caller-supplied state snapshot the pure-helper consumes.

    The Qt-side adapter constructs this from MainWindow state +
    passes it to :func:`build_assistant_context`. Kept as a
    dataclass (rather than kwargs) so future fields can land
    without breaking existing callers, and so tests have a single
    fixture shape to construct.

    Attributes
    ----------
    screen_id
        The operator's current screen ID. One of
        :data:`KNOWN_SCREEN_IDS` or a string the prompt-builder
        passes through as-is.
    site_dir
        ``<repo>/sites/<short_id>/`` or ``None`` when no site is
        selected.
    customer_dir
        ``<repo>/customers/<slug>/`` or ``None`` when no customer
        is selected (or the site's customer dir doesn't exist).
    repo_root
        Optional repo-root override. Resolved by walk-up from
        *site_dir* when omitted.
    selected_finding
        The anomaly dict the operator is currently inspecting, or
        ``None`` when no per-finding context applies.
    """

    screen_id: str = ""
    site_dir: Path | None = None
    customer_dir: Path | None = None
    repo_root: Path | None = None
    selected_finding: dict | None = None


@dataclass(frozen=True)
class AssistantContext:
    """The full context payload future prompt-builders consume.

    Returned by :func:`build_assistant_context`. Carries everything
    the assistant needs to answer "explain what's on this screen"
    + "what does this audit warning mean" + "draft an email about
    this finding" type questions without needing additional IO at
    prompt-build time.
    """

    screen_id: str
    site: SiteContext | None = None
    customer: CustomerContext | None = None
    selected_finding: FindingContext | None = None
    recent_audit_events: tuple[dict, ...] = field(default_factory=tuple)
    sensitivity_class: str = DEFAULT_SENSITIVITY_CLASS
    tenant_dir: Path | None = None
    tenant_id: str = ""

    @property
    def has_site(self) -> bool:
        return self.site is not None

    @property
    def has_finding(self) -> bool:
        return self.selected_finding is not None

    @property
    def event_count(self) -> int:
        return len(self.recent_audit_events)


def build_assistant_context(
    snapshot: ContextSnapshot,
    *,
    recent_window_minutes: int = _DEFAULT_RECENT_WINDOW_MINUTES,
    max_recent_events: int = _DEFAULT_MAX_RECENT_EVENTS,
) -> AssistantContext:
    """Build an :class:`AssistantContext` from a state snapshot.

    The function is fully best-effort — every IO failure falls
    through to a partial context with whatever could be resolved
    rather than raising. Callers (the future prompt-builder in
    PR δ''.2; the Qt panel in PR δ''.3) handle a partial context
    by rendering "no context" prompts / disabled buttons; they
    never see an exception from this layer.

    Parameters
    ----------
    snapshot
        Caller-supplied state. See :class:`ContextSnapshot`.
    recent_window_minutes
        How far back to look for recent audit events. The Process
        screen's session is typically 10–60 minutes; an hour
        catches the most-recent run plus any troubleshooting
        events without dragging in stale signal.
    max_recent_events
        Cap on the number of events returned. The audit log grows
        without bound (10-year retention); this cap keeps the
        prompt size bounded.
    """
    site_cfg = _read_site_cfg(snapshot.site_dir) if snapshot.site_dir is not None else {}
    site = _build_site_context(snapshot.site_dir, site_cfg) if snapshot.site_dir is not None else None

    customer_dir = _resolve_customer_dir(snapshot, site)
    customer = _build_customer_context(customer_dir, site)

    selected_finding = (
        _build_finding_context(snapshot.selected_finding)
        if snapshot.selected_finding is not None
        else None
    )

    recent_events = _read_recent_audit_events(
        snapshot.site_dir,
        recent_window_minutes=recent_window_minutes,
        max_recent_events=max_recent_events,
    )

    sensitivity_class = resolve_sensitivity_class_for_site(site_cfg)
    tenant_id = (customer.slug if customer is not None else (site.customer_slug if site else ""))

    return AssistantContext(
        screen_id=snapshot.screen_id or "",
        site=site,
        customer=customer,
        selected_finding=selected_finding,
        recent_audit_events=tuple(recent_events),
        sensitivity_class=sensitivity_class,
        tenant_dir=customer_dir,
        tenant_id=tenant_id,
    )


# ---------------------------------------------------------------------------
# Internals — small + composable so tests can exercise each path
# ---------------------------------------------------------------------------


def _read_site_cfg(site_dir: Path) -> dict:
    """Best-effort site.toml read. Empty dict on any failure."""
    site_toml = site_dir / "site.toml"
    if not site_toml.is_file():
        return {}
    try:
        with open(site_toml, "rb") as f:
            return tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        logger.debug("assistant_context: could not read %s: %s", site_toml, exc)
        return {}


def _build_site_context(site_dir: Path, site_cfg: dict) -> SiteContext | None:
    """Assemble a :class:`SiteContext` from site.toml + summary.json.

    Returns ``None`` when ``site_cfg`` doesn't carry a usable
    ``[site].short_id``; the panel renders the "no site" state in
    that case."""
    site_block = site_cfg.get("site") if isinstance(site_cfg.get("site"), dict) else {}
    short_id = site_block.get("short_id", "")
    if not isinstance(short_id, str) or not short_id.strip():
        return None

    identity_block = site_cfg.get("identity") if isinstance(site_cfg.get("identity"), dict) else {}
    customer_block = site_cfg.get("customer") if isinstance(site_cfg.get("customer"), dict) else {}

    summary = _read_summary_json(site_dir)
    capacity = site_block.get("capacity_mw")
    capacity_mw: float | None
    try:
        capacity_mw = float(capacity) if capacity is not None else None
    except (TypeError, ValueError):
        capacity_mw = None

    return SiteContext(
        short_id=short_id.strip(),
        name=_str_or_empty(site_block.get("name")),
        location_id=_str_or_empty(site_block.get("location_id")),
        vertical=_str_or_empty(identity_block.get("vertical")),
        capacity_mw=capacity_mw,
        location=_str_or_empty(site_block.get("location")),
        customer_slug=_str_or_empty(customer_block.get("slug")),
        anomaly_count=_int_or_none(summary.get("anomaly_count")),
        high_severity_count=_int_or_none(summary.get("high_severity_count")),
        affected_kw=_float_or_none(summary.get("affected_kw")),
        p1_recoverable_annual_usd=_float_or_none(
            summary.get("p1_recoverable_annual_usd")
        ),
    )


def _read_summary_json(site_dir: Path) -> dict:
    """Best-effort summary.json read. Empty dict on any failure."""
    path = site_dir / "analysis" / "summary.json"
    if not path.is_file():
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        logger.debug("assistant_context: could not read %s: %s", path, exc)
        return {}
    return data if isinstance(data, dict) else {}


def _resolve_customer_dir(
    snapshot: ContextSnapshot, site: SiteContext | None
) -> Path | None:
    """Resolve the customer directory from the snapshot + site.

    Precedence: explicit ``snapshot.customer_dir`` → repo_root /
    customers / site.customer_slug → ``None``. Returns ``None``
    when the resulting path doesn't exist on disk so downstream
    tenant-gate checks fall back to the headless ``ANTHROPIC_API_KEY``
    posture cleanly.
    """
    if snapshot.customer_dir is not None:
        candidate = Path(snapshot.customer_dir)
        return candidate if candidate.is_dir() else None
    if site is None or not site.customer_slug:
        return None
    repo_root = snapshot.repo_root or _find_repo_root(snapshot.site_dir)
    if repo_root is None:
        return None
    candidate = repo_root / "customers" / site.customer_slug
    return candidate if candidate.is_dir() else None


def _build_customer_context(
    customer_dir: Path | None, site: SiteContext | None
) -> CustomerContext | None:
    """Build a :class:`CustomerContext` from customer.toml when
    present; falls back to a minimal context carrying just the
    slug when no customer.toml exists."""
    if customer_dir is None:
        if site is not None and site.customer_slug:
            return CustomerContext(slug=site.customer_slug)
        return None
    cfg = _read_customer_toml(customer_dir)
    identity = cfg.get("identity") if isinstance(cfg.get("identity"), dict) else {}
    slug = _str_or_empty(identity.get("slug")) or (
        site.customer_slug if site is not None else customer_dir.name
    )
    return CustomerContext(
        slug=slug,
        legal_name=_str_or_empty(identity.get("legal_name")),
        trade_name=_str_or_empty(identity.get("trade_name")),
    )


def _read_customer_toml(customer_dir: Path) -> dict:
    """Best-effort customer.toml read. Empty dict on any failure."""
    path = customer_dir / "customer.toml"
    if not path.is_file():
        return {}
    try:
        with open(path, "rb") as f:
            return tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        logger.debug("assistant_context: could not read %s: %s", path, exc)
        return {}


def _build_finding_context(selected: dict) -> FindingContext | None:
    """Wrap the operator's currently-selected anomaly dict in a
    :class:`FindingContext`. Returns ``None`` for missing /
    malformed payloads."""
    if not isinstance(selected, dict):
        return None
    finding_id = selected.get("id") or selected.get("finding_id") or ""
    if not isinstance(finding_id, str) or not finding_id.strip():
        return None
    return FindingContext(finding_id=finding_id.strip(), payload=dict(selected))


def _read_recent_audit_events(
    site_dir: Path | None,
    *,
    recent_window_minutes: int,
    max_recent_events: int,
) -> list[dict]:
    """Read the most-recent audit events for *site_dir* within the
    window. Returns most-recent first."""
    if site_dir is None:
        return []
    try:
        from tnv.audit_log import read_events
    except ImportError:  # pragma: no cover — in-repo
        return []
    if recent_window_minutes <= 0:
        return []
    since = datetime.now(timezone.utc) - timedelta(minutes=recent_window_minutes)
    try:
        events = read_events(site_dir, since=since)
    except Exception:  # pragma: no cover — read_events is best-effort
        logger.exception(
            "assistant_context: read_events raised for %s", site_dir
        )
        return []
    events.reverse()
    return events[:max_recent_events]


def _find_repo_root(site_dir: Path | None) -> Path | None:
    """Walk up from *site_dir* until a ``sites/`` + ``customers/``
    sibling pair appears. Matches the lookup convention
    :func:`terranova_operator.services.calibration_narrator
    ._find_repo_root` uses.
    """
    if site_dir is None:
        return None
    for parent in [site_dir.parent, *site_dir.parents]:
        if (parent / "sites").is_dir() and (parent / "customers").is_dir():
            return parent
    return None


def _str_or_empty(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _int_or_none(value: object) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _float_or_none(value: object) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
