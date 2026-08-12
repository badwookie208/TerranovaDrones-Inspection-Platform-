"""The flight's independent temperature reference, and what it is worth.

WHY THIS EXISTS. The rjpeg extractor is pinned at ``-candidate`` and the reason
written into the code is specific: the reflected-apparent-temperature input
shifts every absolute °C in a run, so absolute temperatures are "not something
to stand behind" until the scene check has run against real flights beyond the
two it was derived from (``thermography/extract/solar/rjpeg.py:87-90``). ΔT — and
therefore every severity call the platform makes — is near-independent of that
input, which is why the product ships while this stays open.

What has been missing is a reference to check absolute temperature AGAINST.
There is no independent absolute-temperature measurement anywhere in this repo:
the scene-plausibility check compares the extracted scene against **ambient air
temperature**, which is a sanity bound, not ground truth. A reading taken on a
named module with a contact probe is the first thing that could actually falsify
an absolute temperature.

🔑 THE METHOD MATTERS MORE THAN THE NUMBER. An IR spot thermometer applies the
same emissivity and reflected-temperature assumptions the extractor applies. Two
instruments making the same assumption about the same surface will agree even
when the assumption is wrong — so an IR-gun reading that matches the extractor
is not evidence, it is the same measurement taken twice, and treating it as
confirmation would manufacture confidence in precisely the number under
suspicion. A contact probe reads the module, not its radiance, and carries no
emissivity assumption at all.

That distinction has to travel with the reading or it will be lost by the time
anyone uses it, so :func:`load_ground_truth` refuses to report independence it
cannot establish: an unrecognised or missing method is NOT independent.

⚠️ SCOPE. This module captures and carries the reading; it does not compare it to
anything. The comparison needs per-frame absolute temperatures that the run
record does not currently retain (``detect_summary.json`` keeps ``delta_t_c``,
not absolute °C — itself a consequence of the extractor being ``-candidate``).
Building the comparison before a reading exists would be building against an
imagined input; the reading comes first.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

#: Read the module's own temperature by touching it. Carries no emissivity or
#: reflected-temperature assumption, so it is INDEPENDENT of the extractor.
METHOD_CONTACT = "contact"

#: An IR spot thermometer. Radiometric, and therefore shares the extractor's
#: assumptions — useful as a field sanity check, worthless as ground truth for
#: the absolute-temperature question.
METHOD_IR_THERMOMETER = "ir_thermometer"

#: (value, operator-facing label). The label is what the intake shows; keeping
#: the pair here means the GUI cannot drift from what this module accepts.
METHODS: tuple[tuple[str, str], ...] = (
    (METHOD_CONTACT, "Contact probe (independent)"),
    (METHOD_IR_THERMOMETER, "IR spot thermometer (shares the camera's assumptions)"),
)

#: Only a contact reading is independent evidence about absolute temperature.
INDEPENDENT_METHODS = frozenset({METHOD_CONTACT})

#: The sunlit face the camera actually images from nadir.
SURFACE_FRONT_GLASS = "front_glass"

#: The backsheet. ⭐ This is the STANDARD place to measure module temperature —
#: IEC specifies a back-mounted sensor for T_mod — so a backsheet reading is a
#: perfectly good module temperature. It is simply not what a nadir camera sees.
SURFACE_BACKSHEET = "backsheet"

#: Frame, rail, junction box — module hardware, not the laminate.
SURFACE_FRAME = "frame"

#: (value, operator-facing label), same pairing discipline as METHODS.
SURFACES: tuple[tuple[str, str], ...] = (
    (SURFACE_FRONT_GLASS, "Front glass (the face the camera images)"),
    (SURFACE_BACKSHEET, "Backsheet / rear (standard T_mod, but NOT what the camera sees)"),
    (SURFACE_FRAME, "Frame / rail / junction box"),
)

#: 🔴 Surfaces a nadir thermal camera's absolute output can be CHECKED against.
#:
#: Measured 2026-08-12 and this is why the distinction exists: a Fluke 1587FC on
#: the BACK of a module read 49.44 C (679 readings, 0.89 K spread — impeccably
#: equilibrated) while the front faces the camera imaged in the same seconds sat
#: at 62.76 C. **+13.3 K apart, from one instrument on one module.** The back sits
#: in the panel's own shade with convective coupling to 37.9 C air; the front is
#: under full solar load. Neither number is wrong — they are different surfaces.
#:
#: Without this field that reading stores as a valid, independent, contact reading
#: on a named module, and the next person to compare it against front-face imagery
#: finds a 13 K "extractor error" that does not exist.
CAMERA_FACING_SURFACES = frozenset({SURFACE_FRONT_GLASS})


@dataclass(frozen=True)
class GroundTruthReading:
    """One reference measurement taken during the flight."""

    temp_c: float
    target: str = ""
    time_local: str = ""
    instrument: str = ""
    method: str = ""
    surface: str = ""

    @property
    def is_independent(self) -> bool:
        """True only when the method carries no radiometric assumption.

        Defaults to False for an unknown or absent method — a reading whose
        provenance nobody recorded must not be promoted to ground truth by
        omission. This is the same fail-closed shape as the reflected-temp
        provenance flag: a value that was ASSUMED must never read as MEASURED.
        """
        return self.method in INDEPENDENT_METHODS

    @property
    def is_camera_comparable(self) -> bool:
        """True only when this reading can check the camera's ABSOLUTE output.

        Needs BOTH: an independent method (a contact probe, not an IR gun) AND
        the surface the camera actually images (the front glass). Either alone is
        insufficient, and 2026-08-12 is the proof of the second half — an
        impeccable contact reading on the BACKSHEET disagreed with the front faces
        by 13.3 K, because the two are different surfaces, not because either
        instrument was wrong.

        Fail-closed on an unrecorded surface, for the same reason as
        :attr:`is_independent`: a reading nobody characterised must not be
        promoted to camera ground truth by omission.
        """
        return self.is_independent and self.surface in CAMERA_FACING_SURFACES

    def describe(self) -> str:
        """One line for a human — the number, where, when, how, and how much it
        is worth. Written as a single string so every surface says the same
        thing rather than each re-deciding what to show."""
        parts = [f"{self.temp_c:g} C"]
        if self.target:
            parts.append(f"on {self.target}")
        if self.surface:
            parts.append(f"({dict(SURFACES).get(self.surface, self.surface)})")
        if self.time_local:
            parts.append(f"at {self.time_local}")
        if self.instrument:
            parts.append(f"({self.instrument})")
        if not self.is_independent:
            # Say it on the line itself. A caveat that lives somewhere else is a
            # caveat that will be separated from the number it qualifies.
            parts.append(
                "— IR spot reading: shares the camera's emissivity assumption, "
                "so it is NOT an independent check"
                if self.method == METHOD_IR_THERMOMETER
                else "— method not recorded, so independence is unproven"
            )
        elif not self.is_camera_comparable:
            # An INDEPENDENT reading that still cannot check the camera. The
            # caveat has to ride on the number, or the number travels alone and
            # gets compared to front-face imagery by someone who cannot tell.
            parts.append(
                "— taken on the BACK, which the camera does not see: a valid "
                "module temperature, NOT a check on the camera's absolute output "
                "(measured 2026-08-12: back vs front differed by 13.3 K)"
                if self.surface == SURFACE_BACKSHEET
                else f"— surface {self.surface or 'not recorded'}: not the face the "
                     "camera images, so it cannot check absolute output"
            )
        return " ".join(parts)


def load_ground_truth(acq: Any) -> Optional[GroundTruthReading]:
    """Return the flight's reference reading, or ``None`` when none was taken.

    Takes the ``[acquisition]`` mapping rather than a site dir so the CLI, the
    report and the GUI all read it through one function — the divergence that
    strands a key is two surfaces each doing their own ``.get()``.

    Absent is the normal case and is not an error: the reading is optional, and
    IEC TS 62446-3 does not require it. A present-but-unparseable temperature is
    treated as absent rather than as 0 °C, because 0 °C is a real temperature and
    inventing it would put a fabricated measurement into the deliverable.
    """
    if not isinstance(acq, dict):
        return None
    raw = acq.get("ground_truth_temp_c")
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    return GroundTruthReading(
        temp_c=float(raw),
        target=_str(acq.get("ground_truth_target")),
        time_local=_str(acq.get("ground_truth_time_local")),
        instrument=_str(acq.get("ground_truth_instrument")),
        method=_str(acq.get("ground_truth_method")),
        # Absent stays "" and fails is_camera_comparable closed. Readings taken
        # before this key existed therefore stop short of claiming to check the
        # camera, which is the correct reading of them: nobody recorded where the
        # probe was, so nobody can say.
        surface=_str(acq.get("ground_truth_surface")),
    )


def _str(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""
