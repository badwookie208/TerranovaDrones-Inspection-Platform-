"""
Substation component emissivity table.

Consumed at two stages:

1. **Extraction** (this package): the operator picks a single
   ``assumed_emissivity_table_id`` for the mission. The extractor applies a
   uniform per-pixel ε at radiometric inversion time. The ID is recorded on
   every ``SubstationExtraction`` so the per-pixel temperature is reproducible.

2. **cv-ml severity** (``ml/inference/substation`` -> ``thermography/classify/
   substation.py``, not yet written): once cv-ml has segmented the frame
   into component classes, it RE-derives the temperature per pixel using
   the actual component's ε from this table. The original assumption is
   reversed and the correct ε applied. See README.md "Emissivity two-pass".

Why a uniform extraction-time ε and a downstream re-derivation
--------------------------------------------------------------
At extraction time we don't yet know which pixels are which component. The
classical industry workaround is to pick a "common-case" ε (0.92 for
porcelain-dominated bays, 0.95 for transformer-tank dominated bays) and
record the choice. Downstream cv-ml then segments by component class and
applies the *correct* ε per component. This costs one extra radiometric
pass but is far more honest than emitting a "calibrated" °C that secretly
uses the wrong ε on half the pixels.

Values
------
Drawn from a synthesis of:
- ASTM E1933 (Standard Practices for Measuring and Compensating for
  Emissivity Using Infrared Imaging Radiometers)
- FLIR Reporter material tables
- ITC Level III training materials
- EPRI Substation Thermography Field Guide (2014)

These are reference values, not measurements at your site. For high-stakes
work (immediate-repair findings, insurance claims) the operator should
field-measure ε using a contact thermocouple or boilerplate tape method.
"""
from __future__ import annotations


# Emissivity table — keyed by component class name. Values are dimensionless,
# in [0, 1], representing total LWIR (8-14 µm) emissivity for typical field
# surface condition.
SUBSTATION_EMISSIVITY: dict[str, float] = {
    # --- Insulators & bushings ---
    "porcelain_insulator":           0.92,
    "polymer_insulator":             0.88,
    "porcelain_bushing":             0.92,

    # --- Conductors ---
    "copper_oxidized":               0.85,
    "copper_polished":               0.03,   # WARN — cannot trust thermal
    "aluminum_oxidized":             0.30,   # marginal
    "aluminum_polished":             0.05,   # WARN — cannot trust thermal

    # --- Hardware ---
    "galvanized_steel":              0.28,   # marginal
    "painted_steel":                 0.95,
    "stainless_steel_dull":          0.30,   # marginal

    # --- Specific components ---
    "transformer_tank_painted":      0.95,
    "transformer_radiator":          0.95,
    "ct_pt_housing":                 0.92,
    "circuit_breaker_porcelain":     0.92,
    "circuit_breaker_polymer":       0.88,
    "disconnect_switch_hardware":    0.85,   # mix; conservative
}

# Materials below this ε threshold cannot be trusted for an *absolute*
# temperature reading. The radiometric inversion divides by ε; very small
# ε amplifies any error in reflected apparent temperature (Trefl), turns
# specular reflections into apparent hotspots, and inflates the
# distance-to-target sensitivity. Downstream cv-ml MUST emit a quality flag
# if a detection lands on one of these materials, and severity classifiers
# should refuse to issue a "monitor closely" or "immediate repair" tier
# without a confirming second-angle capture per the agent guide.
EMISSIVITY_UNRELIABLE_THRESHOLD: float = 0.40

UNRELIABLE_MATERIALS: frozenset[str] = frozenset(
    k for k, v in SUBSTATION_EMISSIVITY.items()
    if v < EMISSIVITY_UNRELIABLE_THRESHOLD
)


# Reasonable mission-default uniform ε for the extraction-time pass. Two
# named choices, picked to match the dominant component class of the bay:
#
# - "porcelain_dominant_bay" : insulator strings, porcelain bushings,
#   porcelain circuit breakers. Pick when the inspection target is a
#   high-voltage transmission bay with predominantly porcelain hardware.
#
# - "transformer_dominant_bay" : painted transformer tank + radiator stack
#   + painted steel structure. Pick when the inspection target is a
#   transformer or its immediate switchyard.
#
# These are *table IDs* (strings), not ε values — the actual ε used at
# inversion time is looked up in DEFAULT_UNIFORM_EMISSIVITY below. The ID
# is what is recorded on the extraction so the downstream classifier knows
# which assumption to reverse.
DEFAULT_UNIFORM_EMISSIVITY: dict[str, float] = {
    "porcelain_dominant_bay":     0.92,
    "transformer_dominant_bay":   0.95,
    "mixed_conservative":         0.90,  # safe-ish all-rounder
}


def lookup_emissivity(material: str) -> float:
    """Return the emissivity for a known material class.

    Raises ``KeyError`` if the material is not in the table — cv-ml should
    catch and emit ``target_emissivity_unknown`` rather than guessing a
    value.
    """
    return SUBSTATION_EMISSIVITY[material]


def is_unreliable(material: str) -> bool:
    """True if ``material`` is in ``UNRELIABLE_MATERIALS``."""
    return material in UNRELIABLE_MATERIALS


__all__ = [
    "SUBSTATION_EMISSIVITY",
    "EMISSIVITY_UNRELIABLE_THRESHOLD",
    "UNRELIABLE_MATERIALS",
    "DEFAULT_UNIFORM_EMISSIVITY",
    "lookup_emissivity",
    "is_unreliable",
]
