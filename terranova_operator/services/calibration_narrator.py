"""Calibration warning narrator pure-helper (PR β'' of the
adaptive-assistant arc).

The pure-Python boundary the Qt :class:`AIAssistantPanel` calls
into. Reads the most-recent ``calibration.iec_validity_warning`` +
``calibration.source_resolved`` events from a site's audit log,
plus the per-site sensitivity_class, and assembles a
:class:`tnv.ai.AskRequest` the panel sends through
:func:`tnv.ai.get_client_for`'s routed client.

PR β-of-camera-cal established the pattern: keep the boundary
Qt-free so unit tests can exercise the prompt-assembly logic
without `pytest-qt`. The Qt panel (under
``terranova_operator/screens/``) does only widget wiring on top of
this layer.

This module never raises — every IO failure (missing site.toml,
unreadable audit log, malformed TOML) falls through to a
:class:`NarratorContext` with empty events / default
sensitivity_class so the panel still renders a defensible "no
calibration warnings to explain" message instead of crashing the
Process screen.
"""
from __future__ import annotations

import logging
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from tnv.ai import AskRequest, ChatMessage, build_system_prompt

logger = logging.getLogger(__name__)


#: The default sensitivity_class used when site metadata doesn't
#: surface a value. Matches :mod:`tnv.delivery.ship`'s default.
DEFAULT_SENSITIVITY_CLASS = "farmer_confidential"

#: Mapping from a site's flight vertical (``[identity].vertical`` in
#: ``site.toml``) to its default sensitivity class. Mirrors the
#: defaults the platform's DLP framework documents — substation is
#: BCSI under NERC CIP; methane is CEII; solar/agriculture default
#: to farmer_confidential. The operator can override at egress time
#: per :mod:`tnv.delivery.cli`'s ``--sensitivity`` arg; the narrator
#: uses these defaults only for the *AI-call routing decision*
#: (cloud-eligible vs not).
_VERTICAL_SENSITIVITY_DEFAULT = {
    "solar": "farmer_confidential",
    "agriculture": "farmer_confidential",
    "substation": "BCSI",
    "methane": "CEII",
}

#: Audit events the narrator reads. ``iec_validity_warning`` carries
#: the actual fallback signal the operator wants explained;
#: ``source_resolved`` carries the per-field per-source provenance
#: that contextualizes the warning. Both registered in
#: :data:`tnv.audit_log.KNOWN_EVENT_TYPES` since PR β of camera-cal.
_RELEVANT_EVENT_TYPES = (
    "calibration.iec_validity_warning",
    "calibration.source_resolved",
)

#: How many of each event type to surface. Audit logs grow without
#: bound; this caps the prompt size + keeps the panel snappy on a
#: site that's been re-processed many times.
_MAX_EVENTS_PER_TYPE = 8


@dataclass(frozen=True)
class NarratorContext:
    """Everything the panel needs to render a calibration-warning
    explanation.

    Built by :func:`build_narrator_context`. The Qt panel passes
    *request* through :func:`tnv.ai.get_client_for`'s routed client;
    *iec_warnings* + *source_resolved_events* are surfaced as a
    diagnostic-link fallback when the AI backend is unavailable so
    the operator can still read the raw events themselves.

    Attributes
    ----------
    request
        The :class:`tnv.ai.AskRequest` ready to send to a client.
        ``None`` when there are no calibration warnings to explain —
        the panel renders "No calibration warnings on this run" in
        that case rather than calling an AI backend.
    iec_warnings
        The raw ``calibration.iec_validity_warning`` event dicts,
        most-recent first. Surfaced as diagnostic JSON in the panel.
    source_resolved_events
        The raw ``calibration.source_resolved`` event dicts,
        most-recent first.
    sensitivity_class
        The resolved sensitivity_class used for routing — drives
        the cloud-vs-unavailable client choice in
        :func:`tnv.ai.get_client_for`.
    site_dir
        Pass-through for the panel's audit emits.
    tenant_dir
        Customer directory used by :func:`tnv.ai.get_client_for` to
        check the tenant's cloud opt-in via the
        ``cloud_service.enabled`` event. ``None`` when the site has
        no customer slug — the panel falls back to the headless
        ``ANTHROPIC_API_KEY`` gate (PR #67 posture).
    tenant_id
        The customer slug; flows through the audit emit.
    """

    request: AskRequest | None
    iec_warnings: tuple[dict, ...] = field(default_factory=tuple)
    source_resolved_events: tuple[dict, ...] = field(default_factory=tuple)
    sensitivity_class: str = DEFAULT_SENSITIVITY_CLASS
    site_dir: Path | None = None
    tenant_dir: Path | None = None
    tenant_id: str = ""

    @property
    def has_warnings(self) -> bool:
        """True when there's at least one calibration audit event to
        narrate. The panel uses this to decide between "Explain
        calibration warnings" (call the backend) vs "No calibration
        warnings on this run" (skip the call entirely)."""
        return bool(self.iec_warnings) or bool(self.source_resolved_events)


def build_narrator_context(
    site_dir: Path,
    *,
    repo_root: Path | None = None,
    history: Iterable[ChatMessage] | None = None,
    user_question: str = "Explain the calibration warnings for this run in plain language.",
) -> NarratorContext:
    """Assemble the :class:`NarratorContext` for *site_dir*.

    Reads the audit log + the site's `site.toml` (for vertical →
    sensitivity_class + customer slug). Best-effort throughout — a
    missing audit log / malformed TOML / unreadable site falls
    through to a context with empty events + default
    sensitivity_class.

    Parameters
    ----------
    site_dir
        Path to the inspection site (``<repo>/sites/<short_id>/``).
    repo_root
        Optional repo root used to resolve the tenant directory
        (``<repo>/customers/<slug>/``) for the per-tenant cloud
        opt-in check. ``None`` (default) → the helper walks up
        from *site_dir* looking for a ``customers/`` sibling. When
        no repo root is locatable the tenant_dir is left ``None``
        and the cloud client falls back to ``ANTHROPIC_API_KEY``
        presence per PR #67's headless posture.
    history
        Prior conversation turns the panel has accumulated this
        session. Capped at the client level — pass as-is.
    user_question
        The actual question the request asks. Customisable so PR
        γ''+ can reuse this helper with different prompts; default
        matches the canonical "explain the warnings" use case PR
        β'' ships.
    """
    site_dir = Path(site_dir)
    cfg = _read_site_cfg(site_dir)
    iec_warnings = _read_calibration_events(
        site_dir, event_type="calibration.iec_validity_warning"
    )
    source_resolved_events = _read_calibration_events(
        site_dir, event_type="calibration.source_resolved"
    )

    sensitivity_class = _resolve_sensitivity_class(cfg)
    tenant_id, tenant_dir = _resolve_tenant(cfg, site_dir, repo_root)

    if not iec_warnings and not source_resolved_events:
        return NarratorContext(
            request=None,
            sensitivity_class=sensitivity_class,
            site_dir=site_dir,
            tenant_dir=tenant_dir,
            tenant_id=tenant_id,
        )

    structured_context = {
        "site_short_id": (cfg.get("site", {}) or {}).get("short_id", ""),
        "site_vertical": (cfg.get("identity", {}) or {}).get("vertical", ""),
        "iec_validity_warnings": _summarise_events(iec_warnings),
        "source_resolved_events": _summarise_events(source_resolved_events),
    }
    system_prompt = build_system_prompt(
        role="operator",
        sensitivity_class=sensitivity_class,
        surface="operator_calibration_narrator",
        structured_context=structured_context,
        context_label="Calibration audit events",
    )
    request = AskRequest(
        user_question=user_question,
        system_prompt=system_prompt,
        history=list(history or []),
        sensitivity_class=sensitivity_class,
        role="operator",
        surface="operator_calibration_narrator",
        tenant_id=tenant_id,
        structured_context_token_count=_estimate_token_count(structured_context),
    )
    return NarratorContext(
        request=request,
        iec_warnings=tuple(iec_warnings),
        source_resolved_events=tuple(source_resolved_events),
        sensitivity_class=sensitivity_class,
        site_dir=site_dir,
        tenant_dir=tenant_dir,
        tenant_id=tenant_id,
    )


def _read_site_cfg(site_dir: Path) -> dict:
    """Best-effort site.toml read. Returns an empty dict on any
    failure so callers can still produce a defensible context."""
    site_toml = site_dir / "site.toml"
    if not site_toml.is_file():
        return {}
    try:
        with open(site_toml, "rb") as f:
            return tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        logger.debug("calibration_narrator: could not read %s: %s", site_toml, exc)
        return {}


def _read_calibration_events(site_dir: Path, *, event_type: str) -> list[dict]:
    """Read recent audit events of *event_type* from *site_dir*.

    Best-effort — :func:`tnv.audit_log.read_events` already returns
    ``[]`` on missing / unreadable audit logs. Caps the returned
    list at :data:`_MAX_EVENTS_PER_TYPE` (most recent first).
    """
    try:
        from tnv.audit_log import read_events
    except ImportError:  # pragma: no cover — in-repo
        return []
    if event_type not in _RELEVANT_EVENT_TYPES:
        return []
    events = read_events(site_dir, event_type=event_type)
    # read_events returns events in file order (oldest first); reverse
    # so the panel + the prompt see the most recent first.
    events.reverse()
    return events[:_MAX_EVENTS_PER_TYPE]


def _resolve_sensitivity_class(cfg: dict) -> str:
    """Resolve sensitivity_class from site metadata.

    Precedence: explicit ``[security].sensitivity_class`` field if
    present (forward-compat for a future site-level override) →
    vertical-based default → :data:`DEFAULT_SENSITIVITY_CLASS`.

    Solar / agriculture default to ``farmer_confidential``;
    substation to ``BCSI``; methane to ``CEII``. The substation /
    methane case routes the AI call to :class:`UnavailableClient`
    per Q1 — the panel renders "AI assistance unavailable: BCSI
    content not yet supported by the local backend" + the
    diagnostic link, which is the correct posture until the local
    LLM seam ships.
    """
    security = cfg.get("security")
    if isinstance(security, dict):
        explicit = security.get("sensitivity_class")
        if isinstance(explicit, str) and explicit.strip():
            return explicit.strip()
    identity = cfg.get("identity")
    if isinstance(identity, dict):
        vertical = identity.get("vertical")
        if isinstance(vertical, str):
            mapped = _VERTICAL_SENSITIVITY_DEFAULT.get(vertical.strip().lower())
            if mapped:
                return mapped
    return DEFAULT_SENSITIVITY_CLASS


def _resolve_tenant(
    cfg: dict, site_dir: Path, repo_root: Path | None
) -> tuple[str, Path | None]:
    """Resolve (tenant_id, tenant_dir) from site metadata + repo
    layout.

    *tenant_id* is the customer slug from `site.toml`'s `[customer]`
    block (matches the convention :mod:`tnv.audit_log` uses).
    *tenant_dir* is `<repo_root>/customers/<slug>/` — used by
    :func:`tnv.ai.get_client_for` to check the per-tenant
    `cloud_service.enabled` opt-in. Returns ``(tenant_id, None)``
    when no repo_root is locatable; routing falls back to the
    headless ``ANTHROPIC_API_KEY`` gate in that case.
    """
    customer_slug = ""
    customer = cfg.get("customer")
    if isinstance(customer, dict):
        slug = customer.get("slug")
        if isinstance(slug, str):
            customer_slug = slug.strip()

    root = repo_root if repo_root is not None else _find_repo_root(site_dir)
    if root is None or not customer_slug:
        return customer_slug, None
    candidate = root / "customers" / customer_slug
    if not candidate.is_dir():
        return customer_slug, None
    return customer_slug, candidate


def _find_repo_root(site_dir: Path) -> Path | None:
    """Walk up from *site_dir* until a ``sites/`` sibling appears.

    Matches the lookup convention :func:`tnv.analyze._find_repo_root`
    + :func:`tnv.yoy.panel._find_repo_root` both use.
    """
    for parent in [site_dir.parent, *site_dir.parents]:
        if (parent / "sites").is_dir() and (parent / "customers").is_dir():
            return parent
    return None


def _summarise_events(events: list[dict]) -> list[dict]:
    """Project audit events down to the fields the prompt needs.

    The audit-log contract for ai_assistance.query is metadata-only,
    but the LLM-facing structured_context can include the events'
    details verbatim — the redaction layer
    (:mod:`tnv.ai.redact`, future per-surface policy) is the gate
    for surface-specific egress. For now we surface the same fields
    the operator would see in the audit log to keep the explanation
    tight + auditable against the canonical record.
    """
    out: list[dict] = []
    for ev in events:
        out.append({
            "timestamp_utc": ev.get("timestamp_utc", ""),
            "event_type": ev.get("event_type", ""),
            "severity": ev.get("severity", ""),
            "domain": ev.get("domain", ""),
            "details": ev.get("details", {}),
        })
    return out


def _estimate_token_count(structured_context: dict) -> int:
    """Rough heuristic — used as a fallback for the audit emit when
    the SDK doesn't return a usage block. ~4 chars per token is the
    canonical Anthropic estimate."""
    import json as _json
    try:
        rendered = _json.dumps(structured_context, default=str)
    except Exception:
        return 0
    return max(1, len(rendered) // 4)
