"""The RTK setup a flight actually used — read from ``[rtk_setup]`` in site.toml.

G8 PR β3a. Memo: ``docs/scoping/equipment-catalog-arc-2026-08-09.md``.

⚠️ THIS IS NOT ``[rtk_gate]``, AND THE TWO MUST NOT BE MERGED.

``[rtk_gate]`` (``tnv.detect._resolve_rtk_gate``) records the ABSENCE of RTK:
*this aircraft has no RTK module, here is why ~1-3 m GPS is acceptable anyway.*
It is a bypass with a reason, read by an auditor asking why a non-RTK flight was
published.

``[rtk_setup]`` records the PRESENCE of it: *this flight used RTK, and here is
the provenance.* Which base station, how high its antenna actually sat, where
the corrections came from. Nothing captured that before — the no-RTK gate
blocks publishability, so an RTK claim was load-bearing and unevidenced.

🔑 THE ANTENNA HEIGHT IS THE WHOLE POINT OF THE CARE HERE.

It is measured at the tripod on every setup. The base-station catalog
(``tnv.basestation_profiles``) carries a ``typical_antenna_height_m`` PREFILL so
the operator does not retype a familiar number — and that prefill must never
become this flight's recorded measurement by default. So:

* an absent or unparseable height is ``None``, **never 0.0**. 0.0 metres is a
  real height, and inventing it would put a fabricated measurement into the
  deliverable — the exact defect removed from the report in #571 (a fabricated
  sun elevation), #590 and #591 (a config constant printed as measured);
* ``antenna_height_confirmed`` records that a human affirmed the number for THIS
  setup. It mirrors ``reflected_temp_from_ambient``'s provenance flag: a value
  that was ASSUMED must never read as one that was MEASURED;
* :attr:`RtkSetup.is_traceable` is False unless the claim is actually backed.
  Unknown provenance fails closed.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

#: Corrections from a base station the operator set up on site. The antenna
#: height is a real, per-setup measurement in this mode.
SOURCE_LOCAL_BASE = "local_base"

#: Corrections from a network (NTRIP / CORS / VRS). There is no local antenna,
#: so an antenna height is not applicable rather than merely unrecorded.
SOURCE_NTRIP = "ntrip"

#: (value, operator-facing label). Pairing them here means the intake GUI cannot
#: drift from what this module accepts — the same reason
#: :data:`tnv.ground_truth.METHODS` lives beside its loader.
CORRECTION_SOURCES: tuple[tuple[str, str], ...] = (
    (SOURCE_LOCAL_BASE, "Local base station set up on site"),
    (SOURCE_NTRIP, "NTRIP / network RTK (no local base)"),
)

#: Sources for which a local antenna height is a meaningful measurement.
SOURCES_WITH_LOCAL_ANTENNA = frozenset({SOURCE_LOCAL_BASE})


@dataclass(frozen=True)
class RtkSetup:
    """What produced this flight's corrections."""

    #: Serial of the base station used, referencing the operator's catalog.
    #: Empty when NTRIP was used or nothing was recorded.
    basestation_serial: str = ""

    #: Antenna height MEASURED at the tripod for this setup, in metres.
    #: ``None`` means not recorded — never 0.0. See the module docstring.
    antenna_height_m: Optional[float] = None

    #: True only when a human affirmed the height for THIS setup. A catalog
    #: prefill that was merely displayed does not set this.
    antenna_height_confirmed: bool = False

    #: One of :data:`CORRECTION_SOURCES`, or "" when not recorded.
    correction_source: str = ""

    #: How the base position was established (free text: "known monument",
    #: "2h static observation", an NTRIP mountpoint, ...).
    survey_method: str = ""

    @property
    def uses_local_antenna(self) -> bool:
        """True when an antenna height is a meaningful thing to ask for."""
        return self.correction_source in SOURCES_WITH_LOCAL_ANTENNA

    @property
    def is_traceable(self) -> bool:
        """True when the RTK claim is actually backed by recorded provenance.

        🔑 FAILS CLOSED. An unrecorded correction source is not traceable, and
        an unknown source is not either — "we do not know where the corrections
        came from" must not read as "they came from somewhere fine".

        For a local base: the station must be identified AND the antenna height
        must be both present and CONFIRMED. A prefill nobody affirmed is not a
        measurement, so it does not make a claim traceable.

        ⚠️ For NTRIP this currently requires only that a survey method /
        mountpoint was recorded. That is weaker than the local-base case and is
        a KNOWN LIMIT, not an oversight: the platform has no dedicated field for
        a mountpoint or network identity yet. See the memo's open questions.
        """
        if self.correction_source == SOURCE_LOCAL_BASE:
            return bool(
                self.basestation_serial
                and self.antenna_height_m is not None
                and self.antenna_height_confirmed
            )
        if self.correction_source == SOURCE_NTRIP:
            return bool(self.survey_method)
        return False

    def describe(self) -> str:
        """One line for a human — what was used, and how much it is worth.

        Written here rather than at each call site so every surface says the
        same thing instead of each re-deciding what to show.
        """
        if not self.correction_source:
            return "RTK setup not recorded"

        label = dict(CORRECTION_SOURCES).get(
            self.correction_source, self.correction_source,
        )
        parts = [label]
        if self.basestation_serial:
            parts.append(f"s/n {self.basestation_serial}")
        if self.uses_local_antenna:
            if self.antenna_height_m is None:
                parts.append("antenna height NOT RECORDED")
            else:
                height = f"antenna {self.antenna_height_m:g} m"
                if not self.antenna_height_confirmed:
                    # Say it on the line itself. A caveat that lives elsewhere
                    # is a caveat that will be separated from the number it
                    # qualifies.
                    height += " (prefill, NOT confirmed for this setup)"
                parts.append(height)
        if self.survey_method:
            parts.append(f"base position: {self.survey_method}")
        return " — ".join(parts)


def load_rtk_setup(cfg: Any) -> Optional[RtkSetup]:
    """Return the flight's RTK setup, or ``None`` when none was recorded.

    Takes the parsed site.toml mapping so the CLI, the report and the GUI all
    read it through one function — the divergence that strands a key is two
    surfaces each doing their own ``.get()``. That is not hypothetical: the
    pyranometer reading was stranded exactly that way (#555), written under one
    key and read under another.

    Absent is a normal state, not an error: a non-RTK flight declares itself
    through ``[rtk_gate]`` instead.
    """
    if not isinstance(cfg, dict):
        return None
    block = cfg.get("rtk_setup")
    if not isinstance(block, dict) or not block:
        return None
    return RtkSetup(
        basestation_serial=_str(block.get("basestation_serial")),
        antenna_height_m=_height(block.get("antenna_height_m")),
        antenna_height_confirmed=block.get("antenna_height_confirmed") is True,
        correction_source=_str(block.get("correction_source")),
        survey_method=_str(block.get("survey_method")),
    )


def _height(value: Any) -> Optional[float]:
    """Metres, or ``None``.

    ⚠️ A bool is rejected explicitly: ``float(True)`` is 1.0, which is a
    plausible-looking antenna height conjured from a typo. Zero and negatives
    are rejected too — an antenna cannot sit at or below its own ground point,
    so those are data-entry errors, and treating them as "not recorded" is
    honest where treating them as a measurement is not.
    """
    if value is None or isinstance(value, bool):
        return None
    try:
        height = float(value)
    except (TypeError, ValueError):
        return None
    return height if height > 0 else None


def _str(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


__all__ = [
    "CORRECTION_SOURCES",
    "SOURCES_WITH_LOCAL_ANTENNA",
    "SOURCE_LOCAL_BASE",
    "SOURCE_NTRIP",
    "RtkSetup",
    "load_rtk_setup",
]
