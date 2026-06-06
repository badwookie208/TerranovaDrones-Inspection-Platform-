"""DLP sensitivity-class resolution helpers.

The platform's canonical sensitivity-class vocabulary is defined by
:mod:`tnv.delivery.ship` (default ``"farmer_confidential"``; the
operator overrides at egress time via the ``--sensitivity`` CLI
arg). When code outside the delivery path needs a *default*
sensitivity class for a site — without an operator decision in the
loop — it derives one from the site's flight vertical.

Solar / agriculture default to ``farmer_confidential``; substation
to ``BCSI`` (NERC CIP); methane to ``CEII``. Extracted here so the
mapping is the single source of truth across:

* :mod:`terranova_operator.services.calibration_narrator` (PR β'')
* :mod:`terranova_operator.services.assistant_context` (PR δ''.1)
* Future surfaces that need a per-site default without going
  through :mod:`tnv.delivery.cli`'s operator-pick path.

The mapping itself is small + stable; the extraction is about
preventing drift more than about reuse.
"""
from __future__ import annotations

#: Vertical → default sensitivity class mapping. Mirrors the DLP
#: framework documents: substation under NERC CIP is BCSI; methane
#: pipeline is CEII; solar / agriculture default to
#: ``farmer_confidential``.
VERTICAL_SENSITIVITY_DEFAULT: dict[str, str] = {
    "solar": "farmer_confidential",
    "agriculture": "farmer_confidential",
    "substation": "BCSI",
    "methane": "CEII",
}

#: The canonical default when no vertical-based default applies +
#: no operator override is in scope. Matches :func:`tnv.delivery.ship.ship`'s
#: default kwarg.
DEFAULT_SENSITIVITY_CLASS = "farmer_confidential"


def resolve_sensitivity_class_for_site(site_cfg: dict) -> str:
    """Resolve sensitivity_class from parsed `site.toml` data.

    Precedence:
    1. Explicit ``[security].sensitivity_class`` field — forward-
       compat for a per-site override.
    2. Vertical-based default from
       :data:`VERTICAL_SENSITIVITY_DEFAULT` (read from
       ``[identity].vertical``).
    3. :data:`DEFAULT_SENSITIVITY_CLASS`.

    Pure function; no IO. Best-effort on garbage input — non-dict
    sections fall through to the default rather than raising.
    """
    security = site_cfg.get("security") if isinstance(site_cfg, dict) else None
    if isinstance(security, dict):
        explicit = security.get("sensitivity_class")
        if isinstance(explicit, str) and explicit.strip():
            return explicit.strip()
    identity = site_cfg.get("identity") if isinstance(site_cfg, dict) else None
    if isinstance(identity, dict):
        vertical = identity.get("vertical")
        if isinstance(vertical, str):
            mapped = VERTICAL_SENSITIVITY_DEFAULT.get(vertical.strip().lower())
            if mapped:
                return mapped
    return DEFAULT_SENSITIVITY_CLASS
