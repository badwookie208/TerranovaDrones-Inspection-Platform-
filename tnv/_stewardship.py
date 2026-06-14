"""Stewardship-mode helpers for ADR-0025 enforcement.

ADR-0025 (2026-06-21 strategic-focus pivot) places **methane**
and **agriculture** into stewardship mode and keeps **solar** +
**substation** as the in-focus inspection modalities. The ADR
explicitly says it "Does NOT change any code" — this module is
the minimal platform-engineering surface that closes the
enforcement gap so future agent work can't silently invest in
stewarded domains without going through an ADR-0025 supersession.

Three things live here:

1. ``STEWARDSHIP_DOMAINS`` — the canonical set of stewarded
   domain strings, matched against the ``domain`` argument used
   by every :func:`tnv.audit_log.emit` caller (and the
   ``_VALID_DOMAINS`` frozenset in :mod:`tnv.audit_log`).

2. ``STEWARDSHIP_NAICS_PREFIXES`` — NAICS-2022 prefix codes for
   industries that map onto stewarded modalities. Used by the
   customer-onboarding wizard's ``naics`` prompt to surface an
   inline info callout when an operator types a NAICS in a
   stewarded industry.

3. :func:`emit_stewardship_mode_run` — thin wrapper around
   :func:`tnv.audit_log.emit` that records one
   ``pipeline.stewardship_mode_run`` event per orchestrator
   ``run()`` call. The methane + agriculture orchestrators
   call it immediately after their existing
   ``pipeline.run_started`` emit.

The wrapper is a no-op for non-stewardship domains so a
defensive caller from a solar / substation orchestrator stays
silent (cheap defence-in-depth — the orchestrator hard-codes
its own domain, so this guard fires only if a future refactor
calls the wrapper from the wrong place).

This module is internal: the leading underscore mirrors the
existing ``tnv/_audit_actor.py`` convention and matches the
"don't expose a stewardship API surface for new feature
investment to depend on" intent of ADR-0025.

Cross-references:

- ``docs/adr/ADR-0025-platform-focus-solar-substation.md`` — the
  strategic-focus ADR this module enforces.
- ``docs/scoping/stewardship-mode-arc-2026-06-08.md`` — the arc
  scoping memo (#130) that locked the four arc-level decisions.
- ``tnv/audit_log.py`` — the ``pipeline.stewardship_mode_run``
  event registered in ``KNOWN_EVENT_TYPES``.
- ``tests/test_stewardship.py`` — coverage for this module.
"""
from __future__ import annotations

from pathlib import Path

from .audit_log import emit as _audit_emit


STEWARDSHIP_DOMAINS: frozenset[str] = frozenset({"methane", "agriculture"})
"""Canonical set of stewarded domain strings.

Matched against the ``domain`` argument of :func:`tnv.audit_log.emit`.
Must remain a strict subset of ``tnv.audit_log._VALID_DOMAINS``;
the invariant test in :mod:`tests.test_stewardship` enforces this.
"""


STEWARDSHIP_NAICS_PREFIXES: frozenset[str] = frozenset(
    {
        "111",  # Crop Production
        "112",  # Animal Production + Aquaculture
        "211",  # Oil + Gas Extraction
        "213",  # Support Activities for Mining (incl. O&G drilling support)
    }
)
"""NAICS-2022 prefix codes for industries that map onto stewarded
modalities.

Prefix match is intentional: every sub-code under the prefix
counts as stewardship for the customer-wizard callout. A small
false-positive risk for non-O&G sub-codes under ``213``
(e.g. ``213113`` Support Activities for Coal Mining,
``213114`` Support Activities for Metal Mining) is acceptable —
the callout is informational, not a block.
"""


STEWARDSHIP_CALLOUT_TEXT: str = (
    "Note: methane / agriculture inspection workflows are in "
    "stewardship mode per ADR-0025 — pipelines work but aren't "
    "actively advancing. See docs/operator/stewardship-mode.md."
)
"""Canonical advisory text shown when an operator enters a NAICS
code matching :data:`STEWARDSHIP_NAICS_PREFIXES`.

Single source of truth for both the CLI customer-wizard (printed
inline at the NAICS prompt) and the GUI customer form (surfaced
via :class:`terranova_operator.screens._hint_widget.ValidationHintWidget`).
Pinned by ``test_stewardship_callout_text_parity`` and
``test_gui_naics_hint_uses_canonical_text`` so the CLI + GUI
surfaces can't drift.
"""


def is_stewardship_domain(domain: str) -> bool:
    """Return ``True`` if ``domain`` is in :data:`STEWARDSHIP_DOMAINS`."""
    return domain in STEWARDSHIP_DOMAINS


def is_stewardship_naics(naics: str) -> bool:
    """Return ``True`` if ``naics`` starts with any
    :data:`STEWARDSHIP_NAICS_PREFIXES` entry.

    Empty / whitespace strings return ``False`` so the wizard's
    NAICS-prompt callout stays silent when the operator leaves
    the field blank.
    """
    if not naics:
        return False
    code = naics.strip()
    if not code:
        return False
    return any(code.startswith(prefix) for prefix in STEWARDSHIP_NAICS_PREFIXES)


def emit_stewardship_mode_run(
    *,
    site_dir: Path,
    tenant_id: str,
    site_id: str,
    mission_id: str,
    domain: str,
    actor: str,
    details: dict | None = None,
) -> None:
    """Emit one ``pipeline.stewardship_mode_run`` audit event.

    No-op when ``domain`` is not in :data:`STEWARDSHIP_DOMAINS`
    (defensive — the methane + agriculture orchestrators hard-
    code their domain, so this guard catches only mis-wiring).

    The payload carries the canonical stewardship-mode reference
    so audit-dashboard consumers can cite ADR-0025 directly when
    reviewing fleet usage of stewarded pipelines.
    """
    if not is_stewardship_domain(domain):
        return

    payload: dict = {
        "adr_reference": "ADR-0025",
        "stewardship_mode_since": "2026-06-21",
    }
    if details:
        payload.update(details)

    _audit_emit(
        site_dir=site_dir,
        event_type="pipeline.stewardship_mode_run",
        severity="info",
        tenant_id=tenant_id,
        site_id=site_id,
        mission_id=mission_id,
        domain=domain,
        actor=actor,
        details=payload,
    )
