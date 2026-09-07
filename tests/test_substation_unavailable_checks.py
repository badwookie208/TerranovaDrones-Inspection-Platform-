""""The check did not run" is a third state, and it was collapsed into "passed".

`check_saturation`, `check_motion_blur` and `check_solar_reflection` are
unimplemented stubs that raise `NotImplementedError`. `collect_frame_flags`
caught that and `pass`ed — so on every real substation frame the checks raised,
were swallowed, and the run reported no flag from them.

⛔ `saturated` is a **BLOCKING** flag. So `any_blocking_gate_fired: false` on a
substation run was a **false assurance written into a durable artifact**: it
read as "the blocking gates were evaluated and none fired" when the truth was
"one of them cannot fire at all". A check that cannot fail reads exactly like
one that passed.

The flag is deliberately **soft**. An unavailable check is not evidence of a
bad frame, and blocking on it would stop every substation run until three stubs
are implemented. What it must not do is stay silent.

⚠️ Open decision for the owner, deliberately NOT taken here: whether
`quality_checks_unavailable` should also become an unpublishable reason. It is
arguable that a report must not claim clean frames when a blocking check never
ran — but that would refuse every substation delivery until the stubs land,
which is a business call rather than a code one.
"""

from types import SimpleNamespace

import numpy as np
import pytest

from thermography.extract.substation.quality import (
    BLOCKING_FLAGS,
    QUALITY_FLAGS,
    check_motion_blur,
    check_saturation,
    check_solar_reflection,
    collect_frame_flags,
)


FLAG = "quality_checks_unavailable"


def _common(**over):
    base = dict(
        pose=SimpleNamespace(rtk_fix=True, bay_name="Bay 4"),
        ambient=SimpleNamespace(air_temp_c=25.0, rh_percent=44.0,
                                wind_avg_m_per_s=3.0, wind_gust_m_per_s=4.0,
                                solar_irradiance_w_per_m2=900.0),
        load_context=SimpleNamespace(inspection_load_class="full_load",
                                     load_percent=65.0, bay_id="Bay 4"),
        provenance={"nerc_cip_classification": "public"},
        modality="thermal_radiometric",
        nuc_age_seconds_at_capture=60.0,
        assumed_emissivity=0.9,
        solar_elevation_deg=45.0,
    )
    base.update(over)
    return base


# --------------------------------------------------------------------------
# The premise
# --------------------------------------------------------------------------

def test_the_stubs_still_raise_and_saturated_is_still_blocking():
    """If either half of this changes, the flag below may be obsolete.

    Pinned so that implementing a stub fails here and the person doing it is
    told to revisit the flag, rather than leaving it firing forever on a check
    that now works.
    """
    frame = np.zeros((8, 8), dtype="float32")
    with pytest.raises(NotImplementedError):
        check_saturation(frame)
    with pytest.raises(NotImplementedError):
        check_motion_blur(frame)
    with pytest.raises(NotImplementedError):
        check_solar_reflection(frame, solar_elevation_deg=45.0,
                               solar_irradiance_w_per_m2=900.0)
    assert "saturated" in BLOCKING_FLAGS


def test_the_flag_is_registered_and_is_not_blocking():
    assert FLAG in QUALITY_FLAGS
    assert FLAG not in BLOCKING_FLAGS


# --------------------------------------------------------------------------
# It fires when the checks were attempted...
# --------------------------------------------------------------------------

def test_a_thermal_frame_reports_that_its_checks_could_not_run():
    flags = collect_frame_flags(raw_frame=np.zeros((8, 8), dtype="float32"),
                                **_common())
    assert FLAG in flags


def test_an_rgb_frame_reports_it_too():
    flags = collect_frame_flags(raw_frame=np.zeros((8, 8, 3), dtype="uint8"),
                                **_common(modality="visual_rgb"))
    assert FLAG in flags


def test_the_log_names_which_checks_were_lost(caplog):
    """The flag says "some check did not run"; the operator needs to know
    which, and that its absence is not evidence of a clean frame."""
    import logging
    with caplog.at_level(logging.WARNING):
        collect_frame_flags(raw_frame=np.zeros((8, 8), dtype="float32"),
                            **_common())
    text = caplog.text
    assert "saturation" in text
    assert "motion_blur" in text
    assert "BLOCKING" in text


# --------------------------------------------------------------------------
# ...and stays quiet when they were not
# --------------------------------------------------------------------------

def test_no_raw_frame_means_no_flag():
    """The negative control, and a real distinction.

    With no frame the checks are never attempted, so nothing was lost. Firing
    here would make the flag meaningless — it would appear on every extraction
    regardless — and a flag that always fires gets tuned out within one survey.
    """
    flags = collect_frame_flags(raw_frame=None, **_common())
    assert FLAG not in flags


def test_the_flag_does_not_displace_real_flags():
    """A frame with a genuine problem must still report it.

    The unavailability flag is additive: it says something about our ability
    to judge the frame, not about the frame.
    """
    flags = collect_frame_flags(
        raw_frame=np.zeros((8, 8), dtype="float32"),
        **_common(pose=SimpleNamespace(rtk_fix=False, bay_name="Bay 4")),
    )
    assert "rtk_lost" in flags
    assert FLAG in flags


def test_flags_stay_sorted_and_deduplicated():
    """Two checks fail on a thermal frame and two on RGB; the flag is emitted
    once either way, because the operator-facing fact is singular."""
    flags = collect_frame_flags(raw_frame=np.zeros((8, 8), dtype="float32"),
                                **_common())
    assert flags == sorted(flags)
    assert flags.count(FLAG) == 1
