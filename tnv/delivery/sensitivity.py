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

#: Top-level ``site.toml`` blocks that identify a vertical STRUCTURALLY, for
#: files written before ``[identity].vertical`` was persisted.
#:
#: ⚠️ ``solar`` IS STILL NOT LISTED, deliberately. The job here is to stop a
#: BCSI/CEII site being mistaken for a cloud-eligible one; it is NOT to guess
#: "solar", which is already the default and needs no help. A ``solar`` marker
#: would widen the blast radius of a wrong inference in the one direction that
#: matters.
#:
#: ⭐ ``agriculture`` was added 2026-09-08, and the argument for it is narrow:
#: its entry in :data:`VERTICAL_SENSITIVITY_DEFAULT` is ``farmer_confidential``,
#: which IS :data:`DEFAULT_SENSITIVITY_CLASS`. So this marker **cannot change
#: any site's sensitivity class** — provably — and a test pins those two values
#: equal, so the day they diverge this reasoning fails loudly instead of
#: silently becoming wrong.
#:
#: What it fixes is the OTHER label on the same audit record.
#: :func:`tnv.delivery.ship.ship` derives ``domain`` from this inference, so an
#: agriculture egress was stamped ``domain: solar`` — the #810 defect one
#: vertical over, minus the regulatory consequence.
#:
#: 🔴 ORDER MATTERS, AND THE SENSITIVE VERTICALS COME FIRST. Iteration follows
#: insertion order, so a site carrying BOTH an ``[agriculture]`` and a
#: ``[substation]`` block still resolves to ``substation``. Appending is safe;
#: inserting ``agriculture`` above them would not be.
_STRUCTURAL_VERTICAL_MARKERS: dict[str, str] = {
    "substation": "substation",
    "methane": "methane",
    "agriculture": "agriculture",
}


def infer_vertical_from_structure(site_cfg: dict) -> str | None:
    """Infer the vertical from a vertical-specific ``site.toml`` block.

    Returns ``None`` when nothing identifies the site, so the caller keeps its
    own default rather than this function inventing one.
    """
    if not isinstance(site_cfg, dict):
        return None
    for block, vertical in _STRUCTURAL_VERTICAL_MARKERS.items():
        if isinstance(site_cfg.get(block), dict):
            return vertical
    return None


#: The domains an audit record may name. Anything else is `"platform"`.
AUDIT_DOMAINS: frozenset = frozenset(
    {"solar", "substation", "methane", "agriculture"})


def resolve_domain_for_site(site_cfg: dict) -> str:
    """The `domain` label for an audit record about this site.

    Precedence, identical to what :func:`tnv.delivery.ship.ship` has always
    done: an explicit ``[identity].vertical``, then structural inference, then
    ``"solar"`` — the platform's overwhelming majority case and the one
    :data:`_STRUCTURAL_VERTICAL_MARKERS` deliberately declines to infer,
    because a solar marker would widen the blast radius of a wrong inference
    in the direction that matters.

    🔴 EXTRACTED 2026-09-10 BECAUSE A SECOND EGRESS PATH GREW ITS OWN COPY.
    `tnv screening --package` originally hardcoded ``domain="solar"`` (#810's
    defect, on a path #810 did not touch). Replacing that with a fresh
    inference produced ``domain: "platform"`` on a solar site — *less* accurate
    than the hardcode it replaced — because the inference alone returns None
    for solar by design, and the new code lacked the ``or "solar"`` tail that
    `ship()` has always had.

    ⛔ Two components naming one concept differently, with nothing checking
    they agree — the same shape as the delivery-method mapping (#825) and the
    class-slug vocabulary (#816). One function now, used by both.
    """
    identity = site_cfg.get("identity") if isinstance(site_cfg, dict) else None
    vertical = ""
    if isinstance(identity, dict):
        vertical = str(identity.get("vertical") or "").strip()
    vertical = vertical or infer_vertical_from_structure(site_cfg) or "solar"
    return vertical if vertical in AUDIT_DOMAINS else "platform"


def resolve_sensitivity_class_for_site(site_cfg: dict) -> str:
    """Resolve sensitivity_class from parsed `site.toml` data.

    Precedence:
    1. Explicit ``[security].sensitivity_class`` field — forward-
       compat for a per-site override.
    2. Vertical-based default from
       :data:`VERTICAL_SENSITIVITY_DEFAULT` (read from
       ``[identity].vertical``).
    3. **Structural inference** from a vertical-specific block — see
       :data:`_STRUCTURAL_VERTICAL_MARKERS`.
    4. :data:`DEFAULT_SENSITIVITY_CLASS`.

    Pure function; no IO. Best-effort on garbage input — non-dict
    sections fall through to the default rather than raising.

    🔴 WHY STEP 3 EXISTS. Until 2026-08-10 the operator app captured the
    vertical at intake and dropped it on promote, so **every site.toml ever
    written by the GUI lacks** ``[identity].vertical`` — checked: all 20 in
    ``sites/``, including ``example-substation``. Those files fell to step 4,
    ``farmer_confidential``, which is inside
    ``tnv.ai.client._CLOUD_ALLOWED_CLASSES`` — so a SUBSTATION site was
    classified non-BCSI and its context was eligible to route to the cloud API.
    Substation imagery is BCSI under NERC CIP; methane is CEII.

    Writing the key fixes new sites; it does nothing for the ones already on
    disk. Step 3 does, and it is inference from a RECORDED FACT rather than a
    guess: a substation site carries a ``[substation]`` block because the
    substation pipeline needs it. Verified against all 20 site.toml files —
    exactly the two non-solar examples match, zero false positives.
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
    structural = infer_vertical_from_structure(site_cfg)
    if structural:
        mapped = VERTICAL_SENSITIVITY_DEFAULT.get(structural)
        if mapped:
            return mapped
    return DEFAULT_SENSITIVITY_CLASS
