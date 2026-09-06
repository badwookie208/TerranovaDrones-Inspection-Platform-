"""The crop grid is versioned, and a verdict does not cross grid versions.

``module_id`` is ``f"{frame_key}:r{row}m{index_in_row}"`` — a POSITION IN A GRID,
not a property of a module. It is also the only re-run-survivable join key the
platform has (``detection_id`` is uuid4; 0 of 102 survived a 60-frame re-run of
block 087 while 101 of 101 module ids did), so 1,425 adjudications and 1,274
D-BD3 verdict stamps ride on it.

Move the grid and the same string points at different glass, silently. These
tests are what makes that loud.

⚠️ Everything currently emits v1, so the guard changes no behaviour today. That
is exactly why every test here constructs the version MISMATCH EXPLICITLY —
a guard that only fires after some future bump is a guard nobody has run.
"""
import logging

import pytest

from tnv.classify import _load_thresholds, classify
from tnv.verdicts import apply_verdicts

V1 = "cropgrid-1.0.0+dims:1.130x2.280"
V2 = "cropgrid-2.0.0+dims:1.130x2.280"


def _anoms(*specs):
    """Classified anomalies built through the SHIPPED classifier."""
    from tnv.classify import RawAnomaly

    raws = [
        RawAnomaly(id=i, lat=31.9, lon=-102.1, delta_t_c=dt,
                   pattern_hints=list(h), module_id=mid)
        for i, dt, h, mid in specs
    ]
    return classify(raws)


def _one(module_id="fr01:r2m3", grid=V1):
    (a,) = _anoms(("d1", 21.0, ["single_cell"], module_id))
    a.crop_grid_version = grid
    return a


def _adj(detection_id="OTHER", module_id="fr01:r2m3", grid=V1, **extra):
    rec = {"verdict": "confirmed", "verdict_class": "bypass_diode",
           "module_id": module_id}
    if grid is not None:
        rec["crop_grid_version"] = grid
    rec.update(extra)
    return {detection_id: rec}


def _thresholds():
    return _load_thresholds()


# --------------------------------------------------------------------------
# 1. the whole point: a verdict recorded on a DIFFERENT grid must not join
# --------------------------------------------------------------------------
def test_stale_grid_version_blocks_the_module_id_fallback():
    anom = _one(grid=V2)
    overlay = apply_verdicts([anom], _adj(grid=V1), _thresholds())

    assert overlay.matched == 0, (
        "a verdict recorded on grid v1 was applied to a v2 crop — the same "
        "module_id points at different glass across a grid change"
    )
    assert overlay.matched_by_module_id == 0
    assert overlay.skipped_stale_grid == 1, (
        "the refusal must be COUNTED; a silent skip is indistinguishable from "
        "'there was nothing to match'"
    )
    assert getattr(anom, "verdict", None) is None


# --------------------------------------------------------------------------
# 2. ...and the guard is not simply off
# --------------------------------------------------------------------------
def test_matching_grid_version_still_joins_by_module_id():
    anom = _one(grid=V1)
    overlay = apply_verdicts([anom], _adj(grid=V1), _thresholds())

    assert overlay.matched == 1
    assert overlay.matched_by_module_id == 1
    assert overlay.skipped_stale_grid == 0
    assert anom.verdict == "confirmed"


# --------------------------------------------------------------------------
# 3. an EXACT detection_id match is grid-independent — that key is unambiguous
# --------------------------------------------------------------------------
def test_detection_id_match_joins_regardless_of_grid_version():
    anom = _one(grid=V2)
    overlay = apply_verdicts([anom], _adj(detection_id=anom.id, grid=V1),
                             _thresholds())

    assert overlay.matched == 1, (
        "detection_id is an exact identity, not a grid position; the version "
        "guard must not block it"
    )
    assert overlay.matched_by_module_id == 0
    assert overlay.skipped_stale_grid == 0


# --------------------------------------------------------------------------
# 4. back-compat: an UNSTAMPED adjudication is v1, and v1 is not a wildcard
# --------------------------------------------------------------------------
def test_unstamped_adjudication_is_treated_as_v1_not_as_a_wildcard():
    """Absent must mean 'the grid that was current when it was recorded', never
    'matches whatever is running'. Treating absent as a match is the failure
    path emitting the value that means fine — and it would let every
    pre-existing label survive the exact change this guard exists to catch."""
    on_v1 = _one(grid=V1)
    assert apply_verdicts([on_v1], _adj(grid=None), _thresholds()).matched == 1

    on_v2 = _one(grid=V2)
    overlay = apply_verdicts([on_v2], _adj(grid=None), _thresholds())
    assert overlay.matched == 0
    assert overlay.skipped_stale_grid == 1


# --------------------------------------------------------------------------
# 4b. THE ONE THAT MATTERS: pinned to the LIVE constant, not to a literal
# --------------------------------------------------------------------------
def test_an_unstamped_verdict_does_not_join_to_a_CURRENT_grid_detection():
    """`_PRE_VERSIONING_ALGORITHM` must name a grid that is NOT the running one.

    🔴 It did not, and the miss was live. #728 (2026-08-26) changed the pitch
    source in `derive_pitch_px` from row-depth to `short_m / gsd` — a +14.7% move
    — while arguing only the crop inset in its message. Every adjudication on
    block 087 was recorded against the OLD grid: `solar_detections.json` was
    written 2026-08-23, three days before #728, and its module boxes measure
    32.63 px short side against today's 37.42.

    With `CROP_GRID_VERSION` also at "1.0.0", an unstamped verdict resolved to
    the pre-versioning algorithm, compared equal to the CURRENT one, and would
    have been applied to different glass on the next detect run — measured at
    **3,885 of 5,834 module ids (66.6%)** re-keying, with 2,275 of 3,078 rows
    losing modules outright.

    Pinning to the live constant rather than a literal is the whole point: a
    test written against "cropgrid-1.0.0+..." passes no matter what the code is
    actually emitting.
    """
    from ml.inference.solar.thermal.module_crops import crop_grid_version

    live = crop_grid_version((1.13, 2.28))
    overlay = apply_verdicts([_one(grid=live)], _adj(grid=None), _thresholds())
    assert overlay.matched == 0, (
        f"an UNSTAMPED verdict joined to a detection on the running grid "
        f"({live}) — so every pre-#728 label re-points silently. Bump "
        "CROP_GRID_VERSION so the pre-versioning grid is not the current one."
    )
    assert overlay.skipped_stale_grid == 1


# --------------------------------------------------------------------------
# 5. an anomaly with no grid version of its own is v1 too, symmetrically
# --------------------------------------------------------------------------
def test_unstamped_anomaly_is_also_v1():
    (anom,) = _anoms(("d1", 21.0, ["single_cell"], "fr01:r2m3"))
    assert getattr(anom, "crop_grid_version", None) is None
    assert apply_verdicts([anom], _adj(grid=V1), _thresholds()).matched == 1
    assert apply_verdicts([anom], _adj(grid=V2), _thresholds()).matched == 0


# --------------------------------------------------------------------------
# 6. the version string is load-bearing in BOTH of its components
# --------------------------------------------------------------------------
def test_version_string_moves_with_the_algorithm_constant(monkeypatch):
    from ml.inference.solar.thermal import module_crops as mc

    before = mc.crop_grid_version((1.13, 2.28))
    monkeypatch.setattr(mc, "CROP_GRID_VERSION", "9.9.9")
    after = mc.crop_grid_version((1.13, 2.28))
    assert before != after, (
        "bumping CROP_GRID_VERSION did not change the emitted string — the "
        "algorithm half of the version is inert"
    )
    assert "9.9.9" in after


def test_version_string_moves_with_the_site_dimensions():
    from ml.inference.solar.thermal.module_crops import crop_grid_version

    assert crop_grid_version((1.13, 2.28)) != crop_grid_version((1.13, 2.278)), (
        "a 2 mm module-length change did not change the version — yet it "
        "re-indexed modules on 1 of 60 block-087 frames (measured 2026-08-18)"
    )


def test_version_falls_back_to_the_platform_constants_not_to_none():
    from ml.inference.solar.thermal.module_crops import (
        crop_grid_version, MODULE_SHORT_M, MODULE_LONG_M,
    )

    assert crop_grid_version(None) == crop_grid_version(
        (MODULE_SHORT_M, MODULE_LONG_M)), (
        "a site with no [array] section uses the platform constants, so it must "
        "report the version those constants produce — not a null that would "
        "compare equal to everything"
    )


# --------------------------------------------------------------------------
# 7. the stamp is carried onto adjudications alongside module_id
# --------------------------------------------------------------------------
def test_stamp_carries_the_grid_version_and_never_overwrites_it():
    from tnv.review_queue import stamp_module_ids

    adjs = {
        "new": {"verdict": "confirmed"},
        "already": {"verdict": "confirmed", "module_id": "old:r0m0",
                    "crop_grid_version": V1},
    }
    index = {"new": ("fr01:r2m3", V2), "already": ("fr09:r9m9", V2)}
    out = stamp_module_ids(adjs, index)

    assert out["new"]["crop_grid_version"] == V2
    assert out["new"]["module_id"] == "fr01:r2m3"
    # An existing stamp records which module the operator was LOOKING AT.
    assert out["already"]["crop_grid_version"] == V1
    assert out["already"]["module_id"] == "old:r0m0"


# --------------------------------------------------------------------------
# 8. a refusal that empties the deliverable must be impossible to miss
# --------------------------------------------------------------------------
def test_a_wholesale_stale_grid_refusal_is_loud(caplog):
    """`skipped_stale_grid` was written by one line and read by NOTHING.

    With CROP_GRID_VERSION at 1.1.0 and 0 of 1,425 adjudications stamped, the
    next detect+analyse refuses EVERY verdict — correctly, because #728 moved
    the grid. But `matched=0` then makes the deliverable indistinguishable from
    "nobody ever adjudicated this site", and the only trace is an integer inside
    summary["operator_verdicts"]. A correct refusal that reads as an empty
    review queue is the failure path emitting the value that means "fine".
    """
    with caplog.at_level(logging.WARNING, logger="tnv.verdicts"):
        overlay = apply_verdicts([_one(grid=V2)], _adj(grid=V1), _thresholds())

    assert overlay.skipped_stale_grid == 1
    assert overlay.stale_grid_wholesale is True, (
        "every loaded verdict was refused for a grid mismatch and nothing "
        "recorded that as a wholesale failure"
    )
    joined = " ".join(r.getMessage() for r in caplog.records).lower()
    assert "grid" in joined and "backfill" in joined, (
        f"no actionable warning was logged; got: {joined!r}"
    )


def test_a_partial_refusal_is_not_called_wholesale():
    """The escalation must distinguish 'some drifted' from 'the join is dead'."""
    ok, stale = _one(module_id="fr01:r2m3", grid=V1), _one(module_id="fr01:r9m9", grid=V2)
    adjs = {}
    adjs.update(_adj(detection_id="A", module_id="fr01:r2m3", grid=V1))
    adjs.update(_adj(detection_id="B", module_id="fr01:r9m9", grid=V1))
    overlay = apply_verdicts([ok, stale], adjs, _thresholds())
    assert overlay.matched == 1 and overlay.skipped_stale_grid == 1
    assert overlay.stale_grid_wholesale is False


# --------------------------------------------------------------------------
# 9. the GSD calibration is the THIRD thing that moves the grid
#
# `derive_pitch_px` prefers `short_m / gsd`, so scaling the GSD scales the
# pitch and re-keys every module_key exactly as changing short_m does. The
# calibration is per-SORTIE: measured 2026-08-30 against a datasheet module
# (Jinko JKM405M-72HL-V, 1002 mm), the 2026-08-11 block-087 sortie reads
# +10.3 to +11.2% across its three flights while the 2026-08-13 sortie over
# the same array reads -0.2 to +6.3%.
# --------------------------------------------------------------------------
def test_an_uncalibrated_site_emits_the_string_it_emitted_before_this_feature():
    """The no-op guarantee. This is what makes the feature safe to land.

    Pinned against the LIVE constant rather than a literal: a test written as
    `== "cropgrid-1.1.0+dims:..."` passes no matter what the code emits, which
    is precisely why the original six version tests missed that 1.0.0 had been
    taken (see CROP_GRID_VERSION's own docstring).
    """
    from ml.inference.solar.thermal.module_crops import (
        CROP_GRID_VERSION, crop_grid_version,
    )

    assert crop_grid_version((1.13, 2.28)) == (
        f"cropgrid-{CROP_GRID_VERSION}+dims:1.130x2.280"), (
        "adding the gsd component changed the string an UNCALIBRATED site "
        "emits — every existing adjudication would go stale for a feature "
        "that is not in use"
    )
    assert crop_grid_version((1.13, 2.28), None) == crop_grid_version((1.13, 2.28))


def test_the_gsd_component_is_load_bearing_on_its_own():
    from ml.inference.solar.thermal.module_crops import crop_grid_version

    dims = (1.002, 2.008)
    uncal = crop_grid_version(dims)
    assert crop_grid_version(dims, 0.903) != uncal, (
        "a calibrated grid reported the same identity as an uncalibrated one"
    )
    assert crop_grid_version(dims, 0.903) != crop_grid_version(dims, 0.950), (
        "two different calibrations produced the same grid identity"
    )


def test_calibrated_to_one_is_not_the_same_claim_as_uncalibrated():
    """`1.0` means "measured, and it needed no correction". Absent means nobody
    looked. Collapsing them is the failure path producing the value that means
    fine — the same distinction `_PRE_VERSIONING_ALGORITHM` exists to keep."""
    from ml.inference.solar.thermal.module_crops import crop_grid_version

    assert crop_grid_version((1.13, 2.28), 1.0) != crop_grid_version((1.13, 2.28))


@pytest.mark.parametrize("bad", [True, False, "0.9", None, float("nan"), 0.1, 5.0])
def test_an_unusable_calibration_is_ignored_rather_than_applied(bad):
    """Refusals land on UNCALIBRATED, which is honest: the value was not applied,
    so the grid really is uncalibrated. `True` is in here because TOML `true` is
    a Python int and would otherwise multiply the GSD by 1.0 and read as a
    deliberate no-correction calibration."""
    from ml.inference.solar.thermal.module_crops import crop_grid_version
    from thermography.extract.solar.contract import normalised_gsd_calibration

    assert normalised_gsd_calibration(bad) is None
    assert crop_grid_version((1.13, 2.28), bad) == crop_grid_version((1.13, 2.28))


def test_a_real_calibration_survives_normalisation():
    """The mirror of the test above: a validator that rejects everything would
    pass every refusal test while making the feature inert."""
    from thermography.extract.solar.contract import normalised_gsd_calibration

    assert normalised_gsd_calibration(0.903) == pytest.approx(0.903)
    assert normalised_gsd_calibration(1.0) == pytest.approx(1.0)
    assert normalised_gsd_calibration(1) == pytest.approx(1.0)


def test_the_calibration_actually_scales_the_gsd_and_says_so():
    from thermography.extract.solar.rjpeg import _compute_gsd_m_per_px

    exif = {"XMP drone-dji:RelativeAltitude": "+22.900"}
    base, base_flags = _compute_gsd_m_per_px(exif=exif, camera_model="M3T")
    cal, cal_flags = _compute_gsd_m_per_px(
        exif=exif, camera_model="M3T", gsd_calibration=0.903)

    assert base is not None
    assert cal == pytest.approx(base * 0.903), (
        "the calibration did not reach the one place the GSD is produced"
    )
    assert "gsd_calibrated" in cal_flags
    assert "gsd_calibrated" not in base_flags, (
        "an UNcalibrated frame claimed to be calibrated — absent must not "
        "read as fine"
    )


def test_the_site_config_reader_finds_it_and_refuses_the_boolean():
    from tnv.detect import _gsd_calibration_from_cfg

    assert _gsd_calibration_from_cfg({"array": {"gsd_calibration": 0.903}}) == \
        pytest.approx(0.903)
    assert _gsd_calibration_from_cfg({"array": {"gsd_calibration": True}}) is None
    assert _gsd_calibration_from_cfg({"array": {}}) is None
    assert _gsd_calibration_from_cfg({}) is None


# --------------------------------------------------------------------------
# 10. the inter-module GAP -- the fourth thing that moves the grid
#
# `derive_pitch_px` needs the module PITCH; `MODULE_SHORT_M` is the module
# WIDTH, and has been standing in for a pitch since the file was written
# (recorded 2026-08-28). While the width was ~13% too large it absorbed the
# gap and the grid happened to land. Correcting the width without restoring
# the gap makes the grid WORSE -- which is why the two must ship together.
# --------------------------------------------------------------------------
def test_an_undeclared_gap_changes_no_identity_and_no_pitch():
    from ml.inference.solar.thermal.module_crops import (
        crop_grid_version, derive_pitch_px,
    )

    assert crop_grid_version((1.13, 2.28), None, None) == crop_grid_version((1.13, 2.28))
    assert crop_grid_version((1.13, 2.28), None, 0.0) == crop_grid_version((1.13, 2.28))
    assert derive_pitch_px([], (1.13, 2.28), 0.03) == \
        derive_pitch_px([], (1.13, 2.28), 0.03, 0.0)


def test_the_gap_component_is_load_bearing_on_its_own():
    from ml.inference.solar.thermal.module_crops import crop_grid_version

    base = crop_grid_version((1.002, 2.008), 0.894)
    assert crop_grid_version((1.002, 2.008), 0.894, 0.010) != base
    assert crop_grid_version((1.002, 2.008), 0.894, 0.010) != \
        crop_grid_version((1.002, 2.008), 0.894, 0.020)


def test_the_gap_is_added_to_the_module_to_make_a_pitch():
    """Exactly one gap's worth of pixels, not some fraction of one."""
    from ml.inference.solar.thermal.module_crops import derive_pitch_px

    gsd = 0.027
    without = derive_pitch_px([], (1.002, 2.008), gsd)
    with_gap = derive_pitch_px([], (1.002, 2.008), gsd, 0.010)
    assert with_gap - without == pytest.approx(0.010 / gsd)


def test_correcting_the_dims_without_the_gap_would_make_the_grid_WORSE():
    """⭐ The reason PR B moves dims, GSD and gap in one commit.

    Measured on block 087 2026-08-30: the real along-row lattice pitch is
    37.63 px at 22.87 m (two independent estimators, 0.4% apart). The old
    config was wrong twice in opposite directions and nearly cancelled; a
    half-fix un-cancels it.
    """
    from ml.inference.solar.thermal.module_crops import derive_pitch_px

    MEASURED = 37.63
    shipped = 22.87 * 12.0 / (9.1 * 1000.0)      # the uncalibrated GSD
    calibrated = shipped * 0.894

    err = lambda p: abs(p / MEASURED - 1.0)
    today = err(derive_pitch_px([], (1.13, 2.28), shipped))
    half = err(derive_pitch_px([], (1.002, 2.008), calibrated))
    whole = err(derive_pitch_px([], (1.002, 2.008), calibrated, 0.010))

    assert half > today, (
        "the half-fix (datasheet dims + calibrated GSD, no gap) was expected to "
        "be worse than today's compensating pair -- if it is not, the argument "
        "for shipping them together needs re-deriving"
    )
    assert whole < today, (
        "the whole fix must beat today, or it is not worth re-keying 1,425 "
        "adjudications for"
    )


def test_the_gap_config_reader_finds_it_and_refuses_the_boolean():
    from tnv.detect import _module_gap_from_cfg

    assert _module_gap_from_cfg({"array": {"module_gap_m": 0.010}}) == pytest.approx(0.010)
    assert _module_gap_from_cfg({"array": {"module_gap_m": True}}) is None
    assert _module_gap_from_cfg({"array": {}}) is None


@pytest.mark.parametrize("bad", [-0.01, 0.9, float("nan")])
def test_an_implausible_gap_falls_back_to_the_constant(bad):
    from ml.inference.solar.thermal.module_crops import derive_pitch_px

    assert derive_pitch_px([], (1.002, 2.008), 0.027, bad) == \
        derive_pitch_px([], (1.002, 2.008), 0.027)


def test_the_wholesale_refusal_does_not_dead_end_the_operator():
    """⚠️ The message used to offer the backfill as the first remedy. That is
    right for an IDENTITY re-key, where the backfill fills verdicts carrying no
    version — and wrong for a CONTENT change like the 2026-08-30 inset move,
    where every verdict is already stamped and the backfill reports 0 and
    changes nothing. An operator following it would be stuck."""
    import inspect

    from tnv import verdicts

    src = inspect.getsource(verdicts)
    # ⚠️ Sharpened 2026-09-06. The message previously led with the backfill
    # and left the reader to infer it would not fire. Measured on block 087
    # after a re-detect: the common case is a verdict with NO recorded version
    # AND a module_id already present, where the backfill is idempotent and
    # reports 0 stamped. So the message now says that outright and names the
    # remedy that DOES work — re-keying by position, because the frame-space
    # polygon did not move even though the grid did.
    assert "will NOT help" in src, (
        "the message must say the backfill cannot fix the common case, not "
        "leave the operator to discover it by running it")
    assert "rekey_adjudications_to_new_grid.py" in src, (
        "it must name a remedy that can actually fire")
    assert "RE-ADJUDICATED" in src, (
        "and the one case that genuinely needs re-adjudication must survive")
    # 🔑 And it must say which DIRECTION the failure runs: a refused verdict is
    # absent, not wrong. Reading "REFUSED" as data corruption is what sends an
    # operator to re-adjudicate 1,500 labels that are fine.
    assert "SAFE DIRECTION" in src
