"""Canonical defaults + NERC CIP safety text for the substation
site-bootstrap wizard (PR α of the operator-wizard substation-arc).

Q3 of the arc memo locks single canonical defaults for v1; the
``[substation_defaults]`` customer.toml extension is deferred to a
follow-up PR if operator feedback justifies it. The defaults below
are the "press Enter to accept" baselines that match the example
fixture at :file:`sites/example-substation-2026-05-22/site.toml`
plus the ranges :mod:`tnv.substation` accepts.

Q2 of the arc memo locks the "always ask + customer.toml default
in brackets" posture for the NERC CIP classification field. The
safety-prompt narrative below is the platform-owner's "never
silently classify" text — verbatim from the example fixture's
inline comment so the doc surface stays drift-aligned.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Final


#: Allowed NERC CIP classifications. Mirrors
#: :data:`tnv.substation._VALID_NERC_CIP_CLASSIFICATIONS` exactly so
#: the wizard's enum validation matches what the substation
#: orchestrator accepts at analyze time. **DO NOT** edit this set
#: without simultaneously updating the orchestrator's frozenset.
NERC_CIP_CLASSIFICATIONS: Final[tuple[str, ...]] = (
    "BCSI", "CEII", "public", "unknown",
)

#: Default NERC CIP classification when neither operator nor
#: customer-profile carries a value. The fixture comment is
#: explicit: "DEFAULT IS 'unknown' SO THE PUBLISHABILITY GATE
#: FORCES AN EXPLICIT DECISION".
NERC_CIP_DEFAULT: Final[str] = "unknown"

#: Allowed substation modalities. Mirrors
#: :data:`tnv.substation._VALID_MODALITIES` exactly.
SUBSTATION_MODALITIES: Final[tuple[str, ...]] = (
    "thermal_radiometric", "uv_corona", "visual_rgb",
)

#: Wizard's default modality. Per Q2 of PR α's resolution
#: (recommended option): always ask, but surface
#: ``thermal_radiometric`` as the prompt default — it's the only
#: production-shippable modality today + matches the majority
#: case.
MODALITY_DEFAULT: Final[str] = "thermal_radiometric"


#: Safety-prompt narrative for the NERC CIP question. Verbatim from
#: :file:`sites/example-substation-2026-05-22/site.toml:27-32` so a
#: drift between the wizard's prompt and the platform's example
#: fixture is impossible.
NERC_CIP_SAFETY_TEXT: Final[str] = """\
NERC CIP CLASSIFICATION — operator MUST set this explicitly.
  - "public":  the only classification that produces a customer-
               deliverable run. Filming a public-facing bay only.
  - "BCSI":    blocks delivery by design. Utility imagery must
               be cleared before any export.
  - "CEII":    blocks delivery by design. Same as BCSI.
  - "unknown": the platform default. The publishability gate
               forces an explicit decision before delivery.

!!! DO NOT TYPE "public" WITHOUT CONFIRMING THE BAY IS NOT
!!! A BES CYBER ASSET. Type the four-letter classification
!!! verbatim (no Enter-to-accept-default for this field).\
"""


@dataclass(frozen=True)
class SubstationCanonicalDefaults:
    """Single canonical defaults per field per Q3 of the arc memo.

    These are the "press Enter to accept" baselines surfaced inline
    in the wizard's prompts. Operators override at the prompt for
    per-mission values.
    """

    voltage_level_kv: float = 138.0
    air_temp_c: float = 25.0
    rh_percent: float = 50.0
    pressure_hpa: float = 1013.0
    wind_avg_m_per_s: float = 2.0
    wind_gust_m_per_s: float = 3.5
    solar_irradiance_w_per_m2: float = 700.0
    load_percent: float = 65.0
    phase_current_a: float = 450.0
    inspection_load_class: str = "full_load"
    assumed_emissivity_value: float = 0.85
    assumed_emissivity_table_id: str = "mixed_conservative"


#: Allowed inspection load-class values. Mirrors what
#: :mod:`tnv.substation`'s `[substation.load_context]` validation
#: accepts.
INSPECTION_LOAD_CLASSES: Final[tuple[str, ...]] = (
    "full_load", "reduced_load", "light_load", "unknown",
)


#: Allowed NETA inspection-class values for the customer-level
#: `[substation_defaults].neta_inspection_class` field (added in G4,
#: #189). Mirrors NETA's two inspection-procedure families:
#:   - MTS: Maintenance Testing Specifications (in-service equipment)
#:   - ATS: Acceptance Testing Specifications (newly-installed)
#: "both" + "none" + "" round out the set so customers without a
#: NETA-aligned program can skip.
NETA_INSPECTION_CLASSES: Final[tuple[str, ...]] = (
    "MTS", "ATS", "both", "none",
)


def canonical_defaults() -> SubstationCanonicalDefaults:
    """Return the v1 canonical defaults.

    Exposed as a function rather than a module-level constant so
    future per-customer extensions (the deferred `[substation_defaults]`
    customer.toml block from Q3) can override here without breaking
    callers.
    """
    return SubstationCanonicalDefaults()


def default_sensor_calibration_id(aircraft: str, flight_date: str) -> str:
    """Compose a placeholder ``sensor_calibration_id`` from the
    aircraft + flight date. Matches the convention from
    :file:`sites/example-substation-2026-05-22/site.toml`'s
    `FLIR-T865-CAL-2026-04` pattern.

    Operators override at the prompt with the real calibration
    certificate ID for production runs.
    """
    cam = (aircraft or "FLIR-Tcam").strip().upper().replace(" ", "-")
    year_month = flight_date[:7] if len(flight_date) >= 7 else flight_date
    return f"{cam}-CAL-{year_month}"
