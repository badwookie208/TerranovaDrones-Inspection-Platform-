"""
Unit tests for tnv.detect.

Coverage:
  - Publishability gate functions (_is_publishable_model_version,
    _is_publishable_extractor_version) — pure, exhaustively tested.
  - Unpublishable-reasons builder for every branch (no issues, non-prod
    model, non-prod extractor, blocking quality flags, zero extractions,
    and combinations).
  - site.toml [detect] validation: every missing-key error path + happy.
  - Path resolution against site_dir.
  - Tenant/site/mission cross-check.
  - Ambient + calibration builders: override vs default paths.
  - CLI argument parsing (--force, usage error, non-directory arg).

Skipped: the full `run()` end-to-end. That requires real extractors and
the ML inference path; the publishability unit tests above cover the
load-bearing logic that gates whether the run is publishable. Adding a
mocked run() test would be all scaffolding and little signal.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from tnv import detect as detect_mod
from tnv.detect import (
    FRACTION_GATED_FLAGS,
    PUBLISHABLE_EXTRACTOR_SUFFIXES,
    PUBLISHABLE_STAGE_SUFFIXES,
    _build_ambient,
    _build_calibration,
    _build_unpublishable_reasons,
    _cross_check,
    _is_publishable_extractor_version,
    _is_publishable_model_version,
    _peek_exif_nuc,
    _require_detect_cfg,
    _resolve_calibration_sources,
    _resolve_distance,
    _resolve_path,
    _should_emit_iec_validity_warning,
    _should_warn_missing_distance,
    _should_warn_missing_sdk_binding,
    _summarize_rtk,
    cli,
)


# --------------------------------------------------------------------------- #
# Suffix constants                                                             #
# --------------------------------------------------------------------------- #


def test_publishable_stage_suffixes_is_prod_only() -> None:
    """Drift guard: a future relaxation to include -shadow or -candidate
    is a publishability-policy change that needs explicit sign-off."""
    assert PUBLISHABLE_STAGE_SUFFIXES == ("-prod",)


def test_publishable_extractor_suffixes_is_prod_only() -> None:
    assert PUBLISHABLE_EXTRACTOR_SUFFIXES == ("-prod",)


# --------------------------------------------------------------------------- #
# _is_publishable_model_version                                                #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "model_version,expected",
    [
        # Plain originating-head, prod-stage.
        ("hotspot_unet-0.1.0-prod", True),
        # Plain originating-head, non-prod stage.
        ("hotspot_unet-0.1.0-scaffold", False),
        ("hotspot_unet-0.1.0-candidate", False),
        ("hotspot_unet-0.1.0-shadow", False),
        # Refined: both prod.
        ("hotspot_unet-0.1.0-prod+refine:pattern_classifier-0.1.0-prod", True),
        # Refined: head prod, refiner scaffold.
        ("hotspot_unet-0.1.0-prod+refine:pattern_classifier-0.1.0-scaffold", False),
        # Refined: head scaffold, refiner prod.
        ("hotspot_unet-0.1.0-scaffold+refine:pattern_classifier-0.1.0-prod", False),
        # Refined: both scaffold.
        ("hotspot_unet-0.1.0-scaffold+refine:pattern_classifier-0.1.0-scaffold", False),
    ],
)
def test_is_publishable_model_version_matrix(model_version: str, expected: bool) -> None:
    assert _is_publishable_model_version(model_version) is expected


def test_model_version_with_extra_refine_components_all_prod() -> None:
    """Forward-compat: a chain of three refiners all prod -> still publishable."""
    mv = "hotspot_unet-0.1.0-prod+refine:a-0.1.0-prod+refine:b-0.1.0-prod"
    assert _is_publishable_model_version(mv) is True


def test_model_version_with_extra_refine_components_one_non_prod() -> None:
    """Forward-compat: any non-prod component in the chain fails the gate."""
    mv = "hotspot_unet-0.1.0-prod+refine:a-0.1.0-prod+refine:b-0.1.0-scaffold"
    assert _is_publishable_model_version(mv) is False


# --------------------------------------------------------------------------- #
# _is_publishable_extractor_version                                            #
# --------------------------------------------------------------------------- #


def test_is_publishable_extractor_version_prod() -> None:
    assert _is_publishable_extractor_version("solar-0.1.0-prod") is True


def test_is_publishable_extractor_version_scaffold() -> None:
    assert _is_publishable_extractor_version("solar-0.1.0-scaffold") is False


def test_is_publishable_extractor_version_empty() -> None:
    assert _is_publishable_extractor_version("") is False


# --------------------------------------------------------------------------- #
# _build_unpublishable_reasons                                                 #
# --------------------------------------------------------------------------- #


def _fake_detection(model_version: str = "hotspot_unet-0.1.0-prod"):
    """Minimal duck-typed object for the reasons-builder — it only reads
    .model_version on each element. Avoids importing the real
    SolarDetection class which requires shapely geometry construction."""
    class _D:
        pass
    d = _D()
    d.model_version = model_version
    return d


def test_unpublishable_reasons_empty_when_all_clean() -> None:
    reasons = _build_unpublishable_reasons(
        rich_records=[_fake_detection("hotspot_unet-0.1.0-prod")],
        seen_extractor_versions={"solar-0.1.0-prod"},
        union_quality_flags=set(),
        total_extractions=1,
        # Named because the -prod scope check (2026-08-06) fails CLOSED without a
        # site: those detectors are validated for ONE site only. This test asserts
        # that no OTHER reason fires, so it names the validated site.
        location_id="2w-permian-block-072",
    )
    assert reasons == []


def test_a_mixed_run_is_not_blocked_because_the_deliverable_is_split() -> None:
    """CHANGED 2026-08-06, deliberately, and this is the reasoning.

    This test used to assert that ANY non-prod record blocked the whole run. That
    was right while every component shared one stage. It stopped being right when
    `uniform_anomaly` reached -prod while `hotspot_unet` stayed -candidate: the
    blanket rule then blocked validated dead-string findings because an unvalidated
    head also ran.

    The protection did not go away, it moved: `tnv.analyze` splits delivered from
    withheld per finding, the export contains only the proven ones, and the report
    names the withheld classes (`tests/test_delivered_withheld_split.py`). What the
    gate still refuses is a run with nothing publishable in it — see below.
    """
    reasons = _build_unpublishable_reasons(
        rich_records=[
            _fake_detection("hotspot_unet-0.1.0-scaffold"),
            _fake_detection("hotspot_unet-0.1.0-prod"),
        ],
        seen_extractor_versions={"solar-0.1.0-prod"},
        union_quality_flags=set(),
        total_extractions=2,
        location_id="2w-permian-block-072",
    )
    assert reasons == []


def test_a_run_with_nothing_publishable_is_still_blocked() -> None:
    """🔴 The floor under the change above. An empty deliverable that calls itself
    publishable is the failure the blanket rule was protecting against."""
    reasons = _build_unpublishable_reasons(
        rich_records=[
            _fake_detection("hotspot_unet-0.1.0-scaffold"),
            _fake_detection("hotspot_unet-0.4.0-candidate"),
        ],
        seen_extractor_versions={"solar-0.1.0-prod"},
        union_quality_flags=set(),
        total_extractions=2,
        location_id="2w-permian-block-072",
    )
    assert any("No detections from a production model" in r for r in reasons)
    assert any("scaffold" in r for r in reasons)
    assert any("candidate" in r for r in reasons)


def test_unpublishable_reasons_flags_non_prod_extractor() -> None:
    reasons = _build_unpublishable_reasons(
        rich_records=[_fake_detection("hotspot_unet-0.1.0-prod")],
        seen_extractor_versions={"solar-0.1.0-scaffold", "solar-0.1.0-prod"},
        union_quality_flags=set(),
        total_extractions=2,
    )
    assert any("Non-production extractor version" in r for r in reasons)
    assert any("scaffold" in r for r in reasons)


def _a_presence_blocking_flag() -> str:
    """A blocking flag whose mere PRESENCE blocks publication.

    🔴 These two tests used to sample with ``next(iter(BLOCKING_FLAGS))``, and a
    frozenset of strings iterates in PYTHONHASHSEED order — so the flag under
    test was drawn fresh on every CI run. Roughly one run in eight drew
    ``scene_temps_implausible``, which #562 changed to gate on RUN FRACTION
    rather than presence (Trefl is a per-run constant: a real fault flags 100%
    of frames, a framing artefact 2.5-19.3%). Presence alone stopped being a
    reason, and these tests failed red on whatever unrelated PR was open.

    Excluding the fraction-gated flags makes the sample both deterministic and
    actually about the behaviour named in the test. The fraction gate has its
    own coverage in ``test_scene_check_gates_on_run_fraction.py``, which passes
    the frame counts these tests deliberately do not.
    """
    from thermography.extract.solar import BLOCKING_FLAGS

    candidates = sorted(set(BLOCKING_FLAGS) - set(FRACTION_GATED_FLAGS))
    assert candidates, (
        "every blocking flag is now fraction-gated, so presence alone blocks "
        "nothing and these tests no longer assert anything — rewrite them "
        "against quality_flag_frame_counts rather than deleting this guard"
    )
    return candidates[0]


def test_unpublishable_reasons_flags_blocking_quality_flag() -> None:
    a_blocking = _a_presence_blocking_flag()
    reasons = _build_unpublishable_reasons(
        rich_records=[_fake_detection("hotspot_unet-0.1.0-prod")],
        seen_extractor_versions={"solar-0.1.0-prod"},
        union_quality_flags={a_blocking, "non_blocking_advisory"},
        total_extractions=1,
    )
    assert any("Blocking quality flag" in r for r in reasons)
    assert any(a_blocking in r for r in reasons)


def test_a_fraction_gated_flag_does_not_block_on_presence_alone() -> None:
    """The inverse of the flake above, stated on purpose.

    ``scene_temps_implausible`` in the union set is NOT a reason by itself —
    #562 made it depend on the share of frames carrying it, because framing
    artefacts raise it on a minority of frames while a genuine fault raises it
    on all of them. Sampling that flag into a presence test asserted the
    opposite of the shipped behaviour, and only intermittently. Pinning it here
    means the next person to add a fraction-gated flag sees why the helper
    excludes them, in the file where the mistake was made.
    """
    for flag in FRACTION_GATED_FLAGS:
        reasons = _build_unpublishable_reasons(
            rich_records=[_fake_detection("hotspot_unet-0.1.0-prod")],
            seen_extractor_versions={"solar-0.1.0-prod"},
            union_quality_flags={flag},
            total_extractions=1,
        )
        assert not any(flag in r for r in reasons), (
            f"{flag} blocked on presence alone; it is fraction-gated"
        )


def test_unpublishable_reasons_flags_zero_extractions() -> None:
    reasons = _build_unpublishable_reasons(
        rich_records=[],
        seen_extractor_versions=set(),
        union_quality_flags=set(),
        total_extractions=0,
    )
    assert any("zero extractions" in r for r in reasons)


def test_unpublishable_reasons_multiple_issues_accumulate() -> None:
    a_blocking = _a_presence_blocking_flag()
    reasons = _build_unpublishable_reasons(
        rich_records=[_fake_detection("hotspot_unet-0.1.0-scaffold")],
        seen_extractor_versions={"solar-0.1.0-scaffold"},
        union_quality_flags={a_blocking},
        total_extractions=1,
    )
    # All three issues should be present.
    assert any("model version" in r for r in reasons)
    assert any("extractor version" in r for r in reasons)
    assert any("Blocking quality flag" in r for r in reasons)


def test_unpublishable_reasons_flags_no_rtk_run() -> None:
    """Gap-review C5: rtk_absent_acknowledged ([rtk_gate] bypass=true
    downgrade of the blocking rtk_lost flag) makes the run unpublishable
    even though it is NOT a BLOCKING_FLAGS member — the point of the
    bypass is that it still analyzes; it must not still deliver."""
    reasons = _build_unpublishable_reasons(
        rich_records=[_fake_detection("hotspot_unet-0.1.0-prod")],
        seen_extractor_versions={"solar-0.1.0-prod"},
        union_quality_flags={"rtk_absent_acknowledged"},
        total_extractions=1,
    )
    assert any("rtk_absent_acknowledged" in r for r in reasons)
    assert any("tolerance-dependent" in r for r in reasons)


def test_unpublishable_reasons_rtk_absent_not_confused_with_blocking() -> None:
    """rtk_absent_acknowledged is deliberately NOT in BLOCKING_FLAGS (that
    would defeat the bypass's entire purpose of letting a no-RTK flight
    analyze) — confirm the reason fires from the dedicated C5 check, not
    a drifted BLOCKING_FLAGS membership."""
    from thermography.extract.solar import BLOCKING_FLAGS
    assert "rtk_absent_acknowledged" not in BLOCKING_FLAGS
    reasons = _build_unpublishable_reasons(
        rich_records=[_fake_detection("hotspot_unet-0.1.0-prod")],
        seen_extractor_versions={"solar-0.1.0-prod"},
        union_quality_flags={"rtk_absent_acknowledged"},
        total_extractions=1,
    )
    assert not any("Blocking quality flag" in r for r in reasons)
    assert any("rtk_absent_acknowledged" in r for r in reasons)


def test_unpublishable_reasons_no_rtk_flag_stays_clean() -> None:
    """An RTK-fixed (or Terra/ortho, no rtk flag at all) run is not
    penalised by the C5 check."""
    reasons = _build_unpublishable_reasons(
        rich_records=[_fake_detection("hotspot_unet-0.1.0-prod")],
        seen_extractor_versions={"solar-0.1.0-prod"},
        union_quality_flags={"ambient_too_cold"},
        total_extractions=1,
        location_id="2w-permian-block-072",     # see the -prod scope check above
    )
    assert reasons == []


# --------------------------------------------------------------------------- #
# _summarize_rtk (gap-review C5)                                              #
# --------------------------------------------------------------------------- #


def test_summarize_rtk_no_poses_is_unknown() -> None:
    """validated_ortho path (capture_pose always None) or an empty run —
    no signal to read, so status is 'unknown', not a fabricated claim."""
    rtk = _summarize_rtk(
        rtk_fix_count=0, rtk_no_fix_count=0, horizontal_accuracy_samples=[],
    )
    assert rtk["status"] == "unknown"
    assert rtk["pose_count"] == 0
    assert rtk["aggregate_horizontal_accuracy_m"] is None


def test_summarize_rtk_all_fixed_is_rtk() -> None:
    rtk = _summarize_rtk(
        rtk_fix_count=5, rtk_no_fix_count=0,
        horizontal_accuracy_samples=[0.02, 0.03, 0.025],
    )
    assert rtk["status"] == "rtk"
    assert rtk["pose_count"] == 5
    assert rtk["accuracy_sample_count"] == 3
    assert rtk["aggregate_horizontal_accuracy_m"] == pytest.approx(0.025)


def test_summarize_rtk_all_no_fix_is_no_rtk() -> None:
    rtk = _summarize_rtk(
        rtk_fix_count=0, rtk_no_fix_count=1973, horizontal_accuracy_samples=[],
    )
    assert rtk["status"] == "no_rtk"
    assert rtk["pose_count"] == 1973
    assert rtk["no_fix_count"] == 1973


def test_summarize_rtk_mixed_fix_and_no_fix_is_mixed() -> None:
    rtk = _summarize_rtk(
        rtk_fix_count=3, rtk_no_fix_count=2, horizontal_accuracy_samples=[0.05],
    )
    assert rtk["status"] == "mixed"
    assert rtk["rtk_fix_count"] == 3
    assert rtk["no_fix_count"] == 2


def test_summarize_rtk_accuracy_samples_independent_of_fix_status() -> None:
    """Accuracy samples aggregate across all posed frames regardless of
    fix status (a receiver can report an accuracy estimate in RTK float,
    not just RTK fixed)."""
    rtk = _summarize_rtk(
        rtk_fix_count=1, rtk_no_fix_count=1,
        horizontal_accuracy_samples=[0.1, 0.3],
    )
    assert rtk["accuracy_sample_count"] == 2
    assert rtk["aggregate_horizontal_accuracy_m"] == pytest.approx(0.2)


# --------------------------------------------------------------------------- #
# _require_detect_cfg                                                          #
# --------------------------------------------------------------------------- #


def _valid_detect_cfg() -> dict:
    return {
        "source_type": "validated_ortho",
        "tenant_id": "tenant-x",
        "site_id": "site-x",
        "mission_id": "mis-1",
        "validated_ortho": {"ortho_path": "ortho/x.tif"},
    }


def test_require_detect_cfg_happy_path_validated_ortho() -> None:
    dcfg = _require_detect_cfg({"detect": _valid_detect_cfg()})
    assert dcfg["source_type"] == "validated_ortho"


def test_require_detect_cfg_happy_path_rjpeg_frame() -> None:
    cfg = {
        "detect": {
            "source_type": "rjpeg_frame",
            "tenant_id": "t", "site_id": "s", "mission_id": "m",
            "rjpeg_frame": {"frames_dir": "raw/"},
        }
    }
    dcfg = _require_detect_cfg(cfg)
    assert dcfg["source_type"] == "rjpeg_frame"


def test_require_detect_cfg_missing_detect_block() -> None:
    # OperatorFacingError, not KeyError — the same conversion the missing-key
    # test below documents, for the same reason: as a KeyError this reached the
    # operator app as "This step didn't finish. Try again.", advice to retry
    # something that can never succeed. The message now names the panel that
    # fixes it, and that panel now exists.
    from tnv.errors import OperatorFacingError

    with pytest.raises(OperatorFacingError, match="Flight data"):
        _require_detect_cfg({})


@pytest.mark.parametrize("missing_key", ["source_type", "tenant_id", "site_id", "mission_id"])
def test_require_detect_cfg_missing_required_key(missing_key: str) -> None:
    cfg = {"detect": _valid_detect_cfg()}
    del cfg["detect"][missing_key]
    # OperatorFacingError since 2026-09-06, not KeyError: this is the most
    # common failure in the product (every GUI-created site hits it) and as a
    # KeyError the operator app could only say "This step didn't finish. Try
    # again." -- advice to retry something that can never succeed.
    from tnv.errors import OperatorFacingError

    with pytest.raises(OperatorFacingError, match=missing_key) as ei:
        _require_detect_cfg(cfg)
    assert "Submit" in str(ei.value) or "Flight data" in str(ei.value), (
        "the message must name the next action, not just the missing key")


def test_require_detect_cfg_rejects_unknown_source_type() -> None:
    cfg = {"detect": _valid_detect_cfg()}
    cfg["detect"]["source_type"] = "fancy_new_format"
    with pytest.raises(KeyError, match="not valid"):
        _require_detect_cfg(cfg)


def test_require_detect_cfg_missing_validated_ortho_sub_table() -> None:
    cfg = {"detect": _valid_detect_cfg()}
    del cfg["detect"]["validated_ortho"]
    with pytest.raises(KeyError, match=r"\[detect\.validated_ortho\]"):
        _require_detect_cfg(cfg)


def test_require_detect_cfg_missing_validated_ortho_path() -> None:
    cfg = {"detect": _valid_detect_cfg()}
    del cfg["detect"]["validated_ortho"]["ortho_path"]
    with pytest.raises(KeyError, match="ortho_path"):
        _require_detect_cfg(cfg)


def test_require_detect_cfg_missing_rjpeg_sub_table() -> None:
    cfg = {
        "detect": {
            "source_type": "rjpeg_frame",
            "tenant_id": "t", "site_id": "s", "mission_id": "m",
        }
    }
    # Both rjpeg failures mean one thing to the operator — the photo folder is
    # not recorded — so both now say so and point at the Flight data panel.
    from tnv.errors import OperatorFacingError

    with pytest.raises(OperatorFacingError, match="Flight data"):
        _require_detect_cfg(cfg)


def test_require_detect_cfg_missing_rjpeg_frames_dir() -> None:
    cfg = {
        "detect": {
            "source_type": "rjpeg_frame",
            "tenant_id": "t", "site_id": "s", "mission_id": "m",
            "rjpeg_frame": {},
        }
    }
    from tnv.errors import OperatorFacingError

    with pytest.raises(OperatorFacingError, match="Flight data"):
        _require_detect_cfg(cfg)


# --------------------------------------------------------------------------- #
# _resolve_path                                                                #
# --------------------------------------------------------------------------- #


def test_resolve_path_absolute_stays_absolute(tmp_path) -> None:
    abs_path = tmp_path / "absolute"
    assert _resolve_path(abs_path, tmp_path / "other-site") == abs_path


def test_resolve_path_relative_joined_to_site_dir(tmp_path) -> None:
    site_dir = tmp_path / "site-1"
    assert _resolve_path("raw/IR_0001.JPG", site_dir) == site_dir / "raw" / "IR_0001.JPG"


# --------------------------------------------------------------------------- #
# _cross_check (tenant isolation)                                              #
# --------------------------------------------------------------------------- #


def test_cross_check_equal_values_pass() -> None:
    _cross_check("tenant_id", "tenant-x", "tenant-x")  # no raise


def test_cross_check_unequal_values_raise() -> None:
    with pytest.raises(ValueError, match="Tenant isolation violation"):
        _cross_check("tenant_id", "tenant-x", "tenant-y")


def test_cross_check_coerces_to_string() -> None:
    """Int and str representations of the same value should match."""
    _cross_check("site_id", 42, "42")  # no raise


# --------------------------------------------------------------------------- #
# _build_ambient                                                               #
# --------------------------------------------------------------------------- #


def test_build_ambient_no_override_reads_acquisition() -> None:
    cfg = {
        "acquisition": {
            "ambient_c_takeoff": 28.0,
            "irradiance_w_per_m2": 750,
            "wind_avg_m_per_s": 3.0,
            "wind_gust_m_per_s": 6.0,
            "rh_percent": 45,
            "pressure_hpa": 1013,
        }
    }
    dcfg = {}
    amb = _build_ambient(cfg, dcfg)
    assert amb.air_temp_c == 28.0
    assert amb.irradiance_w_per_m2 == 750.0
    assert amb.wind_avg_m_per_s == 3.0
    assert amb.wind_gust_m_per_s == 6.0
    assert amb.rh_percent == 45.0
    assert amb.pressure_hpa == 1013.0


def test_build_ambient_override_reads_detect() -> None:
    cfg = {"acquisition": {"ambient_c_takeoff": 99.0, "irradiance_w_per_m2": 999}}
    dcfg = {
        "ambient_override": True,
        "air_temp_c": 28.0,
        "irradiance_w_per_m2": 750,
        "wind_avg_m_per_s": 3.0,
    }
    amb = _build_ambient(cfg, dcfg)
    # Detect-side values win; acquisition values are ignored.
    assert amb.air_temp_c == 28.0
    assert amb.irradiance_w_per_m2 == 750.0


def test_build_ambient_missing_acquisition_yields_none() -> None:
    """Missing optional ambient fields stay None so quality_flags can fire."""
    amb = _build_ambient({"acquisition": {}}, {})
    assert amb.irradiance_w_per_m2 is None
    assert amb.wind_avg_m_per_s is None
    assert amb.rh_percent is None


# --------------------------------------------------------------------------- #
# _build_calibration                                                           #
# --------------------------------------------------------------------------- #


def test_build_calibration_defaults_emissivity_to_iec_pv_glass(tmp_path) -> None:
    """With no [acquisition].emissivity and no [detect].emissivity,
    _build_calibration reads emissivity_pv_glass from iec_thresholds.toml.
    The repo's config/iec_thresholds.toml ships 0.88 (AR-coated PV glass,
    IEC TS 62446-3) — this is the post-arc default that supersedes the old
    0.85 literal."""
    cal = _build_calibration({"acquisition": {}}, {}, tmp_path)
    assert cal.emissivity == 0.88


def test_build_calibration_acquisition_emissivity_wins_over_detect(tmp_path) -> None:
    """[acquisition].emissivity has top precedence — operators capturing
    on the new intake panel should never be overridden by a legacy
    [detect].emissivity value left in site.toml from before the arc."""
    cal = _build_calibration(
        {"acquisition": {"emissivity": 0.91}},
        {"emissivity": 0.85},
        tmp_path,
    )
    assert cal.emissivity == 0.91


def test_build_calibration_detect_emissivity_wins_when_acquisition_missing(
    tmp_path,
) -> None:
    """Legacy [detect].emissivity still works for pre-arc sites that
    haven't been re-intaked through the new panel."""
    cal = _build_calibration({"acquisition": {}}, {"emissivity": 0.92}, tmp_path)
    assert cal.emissivity == 0.92


def test_build_calibration_parses_iso_calibration_date_from_acquisition(
    tmp_path,
) -> None:
    cal = _build_calibration(
        {"acquisition": {"calibration_date_utc": "2026-03-15T00:00:00+00:00"}},
        {},
        tmp_path,
    )
    assert cal.calibration_date_utc == dt.datetime(
        2026, 3, 15, tzinfo=dt.timezone.utc
    )


def test_build_calibration_acquisition_date_only_string_is_accepted(tmp_path) -> None:
    """PR α's intake writes 'YYYY-MM-DD' strings (not full ISO timestamps).
    fromisoformat must accept the date-only form."""
    cal = _build_calibration(
        {"acquisition": {"calibration_date_utc": "2025-11-04"}}, {}, tmp_path
    )
    assert cal.calibration_date_utc == dt.datetime(
        2025, 11, 4, tzinfo=dt.timezone.utc
    )


def test_build_calibration_missing_date_warns_and_uses_placeholder(
    tmp_path, caplog
) -> None:
    import logging
    with caplog.at_level(logging.WARNING, logger="tnv.detect"):
        cal = _build_calibration({"acquisition": {}}, {}, tmp_path)
    assert cal.calibration_date_utc == dt.datetime(2000, 1, 1, tzinfo=dt.timezone.utc)
    assert any("calibration_date_utc" in rec.message for rec in caplog.records)


def test_build_calibration_naive_datetime_is_made_utc(tmp_path) -> None:
    """Naive datetime in TOML should be coerced to UTC, not raise."""
    cal = _build_calibration(
        {"acquisition": {}},
        {"calibration_date_utc": dt.datetime(2026, 3, 15)},  # naive
        tmp_path,
    )
    assert cal.calibration_date_utc.tzinfo == dt.timezone.utc


def test_build_calibration_passes_nuc_from_acquisition(tmp_path) -> None:
    """PR α captures nuc_last_done_utc on intake; _build_calibration
    must plumb it through to SolarCalibration.nuc_last_done_utc.
    EXIF-preference is a deferred follow-up — intake is the only
    source path that lights up in PR β."""
    cal = _build_calibration(
        {"acquisition": {"nuc_last_done_utc": "2026-05-31"}}, {}, tmp_path
    )
    assert cal.nuc_last_done_utc == dt.datetime(
        2026, 5, 31, tzinfo=dt.timezone.utc
    )


def test_build_calibration_nuc_missing_when_no_acquisition_value(tmp_path) -> None:
    cal = _build_calibration({"acquisition": {}}, {}, tmp_path)
    assert cal.nuc_last_done_utc is None


def test_build_calibration_sensor_calibration_id_acquisition_wins(tmp_path) -> None:
    cal = _build_calibration(
        {"acquisition": {"sensor_calibration_id": "FLIR-2025-01"}},
        {"sensor_calibration_id": "FLIR-2020-OLD"},
        tmp_path,
    )
    assert cal.sensor_calibration_id == "FLIR-2025-01"


def test_build_calibration_sensor_calibration_id_falls_to_unknown(tmp_path) -> None:
    cal = _build_calibration({"acquisition": {}}, {}, tmp_path)
    assert cal.sensor_calibration_id == "unknown"


# --------------------------------------------------------------------------- #
# _resolve_calibration_sources                                                 #
# --------------------------------------------------------------------------- #


def test_sources_emissivity_acquisition_when_present(tmp_path) -> None:
    src = _resolve_calibration_sources(
        {"acquisition": {"emissivity": 0.88}}, {}, tmp_path
    )
    assert src["emissivity_source"] == "acquisition"
    assert src["emissivity_value"] == 0.88


def test_sources_emissivity_detect_legacy_when_acquisition_missing(tmp_path) -> None:
    src = _resolve_calibration_sources(
        {"acquisition": {}}, {"emissivity": 0.92}, tmp_path
    )
    assert src["emissivity_source"] == "detect_legacy"
    assert src["emissivity_value"] == 0.92


def test_sources_emissivity_iec_default_when_neither_set(tmp_path) -> None:
    """No emissivity anywhere → falls back to the IEC PV-glass threshold
    (config/iec_thresholds.toml ships 0.88). This is the source PR β's
    soft IEC validity gate fires on for R-JPEG runs."""
    src = _resolve_calibration_sources({"acquisition": {}}, {}, tmp_path)
    assert src["emissivity_source"] == "iec_default"
    assert src["emissivity_value"] == 0.88


def test_sources_sensor_calibration_id_precedence(tmp_path) -> None:
    """acquisition wins; detect_legacy fills in; missing when neither set.
    Empty string in [acquisition] is treated as 'not entered' and falls
    through — that's PR α's promote-merge contract for empty strings."""
    assert _resolve_calibration_sources(
        {"acquisition": {"sensor_calibration_id": "ID-A"}},
        {"sensor_calibration_id": "ID-B"},
        tmp_path,
    )["sensor_calibration_id_source"] == "acquisition"
    assert _resolve_calibration_sources(
        {"acquisition": {}}, {"sensor_calibration_id": "ID-B"}, tmp_path
    )["sensor_calibration_id_source"] == "detect_legacy"
    assert _resolve_calibration_sources(
        {"acquisition": {"sensor_calibration_id": ""}}, {}, tmp_path
    )["sensor_calibration_id_source"] == "missing"
    assert _resolve_calibration_sources(
        {"acquisition": {}}, {}, tmp_path
    )["sensor_calibration_id_source"] == "missing"


def test_sources_calibration_date_precedence(tmp_path) -> None:
    assert _resolve_calibration_sources(
        {"acquisition": {"calibration_date_utc": "2025-11-04"}},
        {"calibration_date_utc": "2020-01-01T00:00:00+00:00"},
        tmp_path,
    )["calibration_date_source"] == "acquisition"
    assert _resolve_calibration_sources(
        {"acquisition": {}},
        {"calibration_date_utc": "2020-01-01T00:00:00+00:00"},
        tmp_path,
    )["calibration_date_source"] == "detect_legacy"
    assert _resolve_calibration_sources(
        {"acquisition": {}}, {}, tmp_path
    )["calibration_date_source"] == "missing"


def test_sources_nuc_precedence_exif_wins_over_intake(tmp_path) -> None:
    """PR γ wires the EXIF-prefers-intake precedence: when the caller
    passes ``exif_nuc_value`` (resolved from a representative R-JPEG),
    it overrides the intake-supplied value. Compliance can tell EXIF-
    sourced NUC from intake-sourced via the recorded source name."""
    exif_value = dt.datetime(2026, 5, 31, tzinfo=dt.timezone.utc)
    src = _resolve_calibration_sources(
        {"acquisition": {"nuc_last_done_utc": "2020-01-01"}},
        {},
        tmp_path,
        exif_nuc_value=exif_value,
    )
    assert src["nuc_last_done_source"] == "exif"
    assert src["nuc_last_done_value"] == exif_value.isoformat()


def test_sources_nuc_falls_to_acquisition_when_exif_missing(tmp_path) -> None:
    """No EXIF NUC available (spike didn't fire / no R-JPEG) — the
    intake-supplied value takes over and the source records 'acquisition'."""
    src = _resolve_calibration_sources(
        {"acquisition": {"nuc_last_done_utc": "2026-05-31"}},
        {},
        tmp_path,
        exif_nuc_value=None,
    )
    assert src["nuc_last_done_source"] == "acquisition"
    assert src["nuc_last_done_value"] == "2026-05-31T00:00:00+00:00"


def test_sources_nuc_missing_when_no_exif_and_no_intake(tmp_path) -> None:
    src = _resolve_calibration_sources({"acquisition": {}}, {}, tmp_path)
    assert src["nuc_last_done_source"] == "missing"
    assert src["nuc_last_done_value"] is None


def test_build_calibration_exif_nuc_wins_over_acquisition(tmp_path) -> None:
    """_build_calibration mirrors the same precedence — the EXIF value
    flows into SolarCalibration.nuc_last_done_utc when supplied."""
    exif_value = dt.datetime(2026, 5, 31, tzinfo=dt.timezone.utc)
    cal = _build_calibration(
        {"acquisition": {"nuc_last_done_utc": "2020-01-01"}},
        {},
        tmp_path,
        exif_nuc_value=exif_value,
    )
    assert cal.nuc_last_done_utc == exif_value


# --------------------------------------------------------------------------- #
# _resolve_distance                                                            #
# --------------------------------------------------------------------------- #


def test_resolve_distance_acquisition_when_positive() -> None:
    value, source = _resolve_distance({"acquisition": {"distance_to_target_m": 35.0}})
    assert value == 35.0
    assert source == "acquisition"


def test_resolve_distance_zero_sentinel_is_missing() -> None:
    """PR α's promote-merge always writes the numeric (the 0.0 sentinel
    is real content). PR γ documents that 0.0 means 'operator didn't
    enter a value' and falls back to missing — no atmospheric correction
    can be applied with a zero distance."""
    value, source = _resolve_distance({"acquisition": {"distance_to_target_m": 0.0}})
    assert value is None
    assert source == "missing"


def test_resolve_distance_negative_is_missing() -> None:
    """Defensive: a hand-edited site.toml with a negative number is
    treated as missing rather than passed through to the formula."""
    value, source = _resolve_distance({"acquisition": {"distance_to_target_m": -1.0}})
    assert value is None
    assert source == "missing"


def test_resolve_distance_no_acquisition_section_is_missing() -> None:
    value, source = _resolve_distance({})
    assert value is None
    assert source == "missing"


def test_resolve_distance_non_numeric_is_missing() -> None:
    """Garbage in site.toml shouldn't crash detect — treat as missing."""
    value, source = _resolve_distance(
        {"acquisition": {"distance_to_target_m": "thirty meters"}}
    )
    assert value is None
    assert source == "missing"


# --------------------------------------------------------------------------- #
# _should_emit_iec_validity_warning — soft IEC validity gate                   #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "source,source_type,expected",
    [
        # Only this combination trips the gate: default emissivity + R-JPEG path.
        ("iec_default", "rjpeg_frame", True),
        # Ortho path never trips — Terra / Pix4D bakes radiometrics in.
        ("iec_default", "validated_ortho", False),
        # Acquisition or detect_legacy sources never trip the gate even on R-JPEG.
        ("acquisition", "rjpeg_frame", False),
        ("detect_legacy", "rjpeg_frame", False),
        ("acquisition", "validated_ortho", False),
        ("detect_legacy", "validated_ortho", False),
    ],
)
def test_iec_validity_gate_matrix(source, source_type, expected) -> None:
    assert (
        _should_emit_iec_validity_warning(
            {"emissivity_source": source}, source_type
        )
        is expected
    )


def test_iec_validity_gate_handles_missing_source_key() -> None:
    """Defensive: a sources dict that's missing the key (shouldn't happen in
    real code, but the helper shouldn't KeyError if it does) returns False
    rather than raising — same posture as the audit-emit best-effort path."""
    assert _should_emit_iec_validity_warning({}, "rjpeg_frame") is False


# --------------------------------------------------------------------------- #
# Drift guards on new audit event types                                        #
# --------------------------------------------------------------------------- #


def test_new_calibration_event_types_are_registered() -> None:
    """PR β added the first two calibration event types; PR γ adds the
    third. KNOWN_EVENT_TYPES validation in audit_log.emit will warn (and
    skip the audit log write) if any name drifts. Drift guard here so a
    rename is caught at review time, not from a missed audit event in
    prod."""
    from tnv.audit_log import KNOWN_EVENT_TYPES
    assert "calibration.source_resolved" in KNOWN_EVENT_TYPES
    assert "calibration.iec_validity_warning" in KNOWN_EVENT_TYPES
    assert "calibration.atmospheric_transmittance_resolved" in KNOWN_EVENT_TYPES


# --------------------------------------------------------------------------- #
# _should_warn_missing_distance — PR γ generalisation of the IEC gate          #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "distance_source,source_type,expected",
    [
        # Only this combination trips the gate: missing intake distance on
        # the R-JPEG path. Ortho never trips because Terra / Pix4D bake
        # atmospheric correction in regardless.
        ("missing", "rjpeg_frame", True),
        ("missing", "validated_ortho", False),
        ("acquisition", "rjpeg_frame", False),
        ("acquisition", "validated_ortho", False),
    ],
)
def test_distance_warning_gate_matrix(distance_source, source_type, expected) -> None:
    assert (
        _should_warn_missing_distance(distance_source, source_type) is expected
    )


# --------------------------------------------------------------------------- #
# _should_warn_missing_sdk_binding — split-off from PR ε' of the SDK-shim arc  #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "source_type,sdk_present,expected",
    [
        # Only this combination trips the gate: DJI SDK binding absent on
        # the R-JPEG path. Ortho path never trips because Terra / Pix4D
        # bake the inversion in regardless. SDK present on R-JPEG path
        # also doesn't trip — the run is shipped per PR γ.5.
        ("rjpeg_frame", False, True),
        ("rjpeg_frame", True, False),
        ("validated_ortho", False, False),
        ("validated_ortho", True, False),
    ],
)
def test_sdk_binding_warning_gate_matrix(
    monkeypatch, source_type, sdk_present, expected,
) -> None:
    """Mirrors the emissivity + distance gates' matrix tests. Patches
    `check_sdk_available` so the test doesn't depend on whether the
    operator's venv happens to have `dji_thermal_sdk` installed."""
    from thermography.extract import _sdk_availability

    def _fake_check(vendor: str) -> bool:
        assert vendor == "dji", (
            "the solar detect gate must check `dji` per PR γ.5's "
            f"DJI-only solar R-JPEG path; got {vendor!r}"
        )
        return sdk_present

    monkeypatch.setattr(
        _sdk_availability, "check_sdk_available", _fake_check,
    )
    assert _should_warn_missing_sdk_binding(source_type) is expected


def test_sdk_binding_gate_skips_ortho_without_probing_sdk(monkeypatch) -> None:
    """Defensive: the ortho-path short-circuit should fire before the
    SDK availability probe runs. Otherwise an ortho run on a misconfigured
    venv would still trigger the lazy import of the availability helper.
    The early `source_type != "rjpeg_frame"` return covers this."""
    from thermography.extract import _sdk_availability

    probe_called = {"yes": False}

    def _spy(vendor: str) -> bool:
        probe_called["yes"] = True
        return True

    monkeypatch.setattr(
        _sdk_availability, "check_sdk_available", _spy,
    )
    assert _should_warn_missing_sdk_binding("validated_ortho") is False
    assert probe_called["yes"] is False, (
        "ortho path should short-circuit before probing the SDK"
    )


def test_sdk_binding_gate_reuses_existing_event_type():
    """The split-off ε' SDK-absent gate reuses
    `calibration.iec_validity_warning` rather than introducing a new
    event type. Drift guard: a future rename of the event must also
    update this assertion."""
    from tnv.audit_log import KNOWN_EVENT_TYPES
    assert "calibration.iec_validity_warning" in KNOWN_EVENT_TYPES


# --------------------------------------------------------------------------- #
# _peek_exif_nuc — mission-level representative R-JPEG read                    #
# --------------------------------------------------------------------------- #


def test_peek_exif_nuc_returns_none_for_ortho_path(tmp_path) -> None:
    """The ortho source_type has no R-JPEGs to consult — SolarCalibration's
    nuc_last_done_utc docstring is explicit: R-JPEG only. PR γ wires
    that contract by returning None for validated_ortho regardless of
    cfg / dcfg contents."""
    out = _peek_exif_nuc(
        cfg={}, dcfg={}, site_dir=tmp_path, source_type="validated_ortho"
    )
    assert out is None


def test_peek_exif_nuc_returns_none_when_frames_dir_missing(tmp_path) -> None:
    """Unconfigured frames_dir on an R-JPEG run shouldn't raise — the
    rest of detect's validation handles that hard-fail; the EXIF peek
    just returns None and the precedence walk falls through."""
    out = _peek_exif_nuc(
        cfg={},
        dcfg={"rjpeg_frame": {}},
        site_dir=tmp_path,
        source_type="rjpeg_frame",
    )
    assert out is None


def test_peek_exif_nuc_returns_none_when_no_jpegs(tmp_path) -> None:
    """Empty frames_dir — no representative R-JPEG to read from."""
    frames_dir = tmp_path / "frames"
    frames_dir.mkdir()
    out = _peek_exif_nuc(
        cfg={},
        dcfg={"rjpeg_frame": {"frames_dir": str(frames_dir)}},
        site_dir=tmp_path,
        source_type="rjpeg_frame",
    )
    assert out is None


def test_peek_exif_nuc_delegates_to_exif_nuc_module(tmp_path, monkeypatch) -> None:
    """When a representative R-JPEG exists, _peek_exif_nuc delegates to
    tnv.exif_nuc.read_nuc_last_done_utc. Mock the latter and confirm
    the wiring."""
    frames_dir = tmp_path / "frames"
    frames_dir.mkdir()
    (frames_dir / "DJI_0001_T.JPG").write_bytes(b"\xff\xd8placeholder")

    expected = dt.datetime(2026, 5, 31, tzinfo=dt.timezone.utc)
    from tnv import exif_nuc

    monkeypatch.setattr(exif_nuc, "read_nuc_last_done_utc", lambda _p: expected)

    out = _peek_exif_nuc(
        cfg={},
        dcfg={"rjpeg_frame": {"frames_dir": str(frames_dir)}},
        site_dir=tmp_path,
        source_type="rjpeg_frame",
    )
    assert out == expected


def test_build_calibration_camera_model_from_detect(tmp_path) -> None:
    cal = _build_calibration(
        {"acquisition": {}, "flight": {"aircraft": "M3T"}},
        {"camera_model": "H30T-Custom"},
        tmp_path,
    )
    assert cal.camera_model == "H30T-Custom"


def test_build_calibration_camera_model_fallback_to_aircraft(tmp_path) -> None:
    cal = _build_calibration(
        {"acquisition": {}, "flight": {"aircraft": "M3T"}}, {}, tmp_path
    )
    assert cal.camera_model == "M3T"


def test_build_calibration_camera_model_fallback_to_unknown(tmp_path) -> None:
    cal = _build_calibration({"acquisition": {}}, {}, tmp_path)
    assert cal.camera_model == "unknown"


# --------------------------------------------------------------------------- #
# CLI                                                                          #
# --------------------------------------------------------------------------- #


def test_cli_returns_2_on_wrong_arg_count(monkeypatch, capsys) -> None:
    monkeypatch.setattr("sys.argv", ["prog"])
    assert cli() == 2
    assert "usage:" in capsys.readouterr().err


def test_cli_returns_2_when_arg_is_not_directory(monkeypatch, capsys, tmp_path) -> None:
    not_a_dir = tmp_path / "iam-a-file"
    not_a_dir.write_text("x")
    monkeypatch.setattr("sys.argv", ["prog", str(not_a_dir)])
    assert cli() == 2
    assert "Not a directory" in capsys.readouterr().err


def test_cli_strips_force_flag_before_arg_count_check(
    monkeypatch, tmp_path
) -> None:
    """--force is removed from argv before counting positional args; the run()
    body is mocked so the test only validates the CLI parser."""
    site_dir = tmp_path / "site"
    site_dir.mkdir()

    call_log: dict = {}

    def fake_run(d, *, force):
        call_log["site_dir"] = d
        call_log["force"] = force
        return {"detection_count": 0, "raw_anomaly_count": 0, "unpublishable": False,
                "raw_anomalies_json": "x", "solar_detections_json": "y", "summary_json": "z"}

    monkeypatch.setattr(detect_mod, "run", fake_run)
    monkeypatch.setattr("sys.argv", ["prog", "--force", str(site_dir)])
    rc = cli()
    assert rc == 0
    assert call_log["force"] is True
    assert call_log["site_dir"] == Path(str(site_dir))


def test_cli_default_force_false(monkeypatch, tmp_path) -> None:
    site_dir = tmp_path / "site"
    site_dir.mkdir()
    call_log: dict = {}

    def fake_run(d, *, force):
        call_log["force"] = force
        return {"detection_count": 0, "raw_anomaly_count": 0, "unpublishable": False,
                "raw_anomalies_json": "x", "solar_detections_json": "y", "summary_json": "z"}

    monkeypatch.setattr(detect_mod, "run", fake_run)
    monkeypatch.setattr("sys.argv", ["prog", str(site_dir)])
    assert cli() == 0
    assert call_log["force"] is False


# --------------------------------------------------------------------------- #
# The gate must see UPSTREAM components (crop-to-module arc)                    #
# --------------------------------------------------------------------------- #
#
# WHY THESE EXIST: the crop-to-module architecture
# (docs/scoping/crop-to-module-arc-2026-07-15.md) puts a module segmenter
# UPSTREAM of the detection heads. An upstream component emits no
# SolarDetection, so `_build_unpublishable_reasons` — which iterates emitted
# records — is structurally blind to it. The agreed answer is to STAMP the
# segmenter version into model_version as a `segment:` component so the existing
# gate catches it.
#
# The gate already handles that correctly, because its suffix test is
# prefix-agnostic. That property is LOAD-BEARING and was ACCIDENTAL — nothing
# tested or documented it, and a plausible future "tighten the parser to known
# role prefixes" refactor would silently re-blind the gate for any unrecognised
# role. These tests turn the accident into a guarantee.


@pytest.mark.parametrize(
    "mv, expected, why",
    [
        # A scaffold segmenter must block a prod head — it decides which pixels
        # the head ever sees.
        ("hotspot_unet-0.1.0-prod+segment:module_unet-0.1.0-scaffold", False,
         "scaffold segmenter upstream of a prod head"),
        ("hotspot_unet-0.1.0-prod+segment:module_unet-0.1.0-candidate", False,
         "candidate segmenter upstream of a prod head"),
        # All-prod is the only publishable combination.
        ("hotspot_unet-0.1.0-prod+segment:module_unet-0.1.0-prod", True,
         "head and segmenter both prod"),
        # A non-prod head is still blocked regardless of the segmenter.
        ("hotspot_unet-0.1.0-candidate+segment:module_unet-0.1.0-prod", False,
         "candidate head, prod segmenter"),
        # All three roles at once — the shape crop-to-module + refine produces.
        ("hotspot_unet-0.1.0-prod+refine:pattern_classifier-0.1.0-prod"
         "+segment:module_unet-0.1.0-prod", True,
         "head + refiner + segmenter, all prod"),
        ("hotspot_unet-0.1.0-prod+refine:pattern_classifier-0.1.0-prod"
         "+segment:module_unet-0.1.0-scaffold", False,
         "head + refiner prod, segmenter scaffold"),
    ],
)
def test_gate_sees_upstream_segmenter_components(mv, expected, why):
    assert _is_publishable_model_version(mv) is expected, why


def test_gate_is_role_prefix_agnostic_by_construction():
    """An UNKNOWN role prefix must still be gated, not skipped.

    This is the anti-regression that matters. If someone "tightens" the parser
    into an allow-list of known roles (`refine:`, `segment:`), any future or
    misspelled role would fall through UNCHECKED — and a skipped component is an
    ungated one. The gate must fail closed on roles it has never heard of.
    """
    # A role nobody has implemented yet, at a non-prod stage: must NOT publish.
    assert _is_publishable_model_version(
        "hotspot_unet-0.1.0-prod+calibrate:some_future_thing-0.1.0-scaffold"
    ) is False
    # Same role at prod: must publish. (Fails closed, not closed-forever.)
    assert _is_publishable_model_version(
        "hotspot_unet-0.1.0-prod+calibrate:some_future_thing-0.1.0-prod"
    ) is True


def test_gate_unprefixed_components_still_work():
    """rpartition(':') returns ('', '', s) with no colon — an unprefixed
    component must fall through unchanged, not become empty."""
    assert _is_publishable_model_version("hotspot_unet-0.1.0-prod") is True
    assert _is_publishable_model_version("hotspot_unet-0.1.0-scaffold") is False


def test_unpublishable_reason_names_the_scaffold_segmenter() -> None:
    """The operator must be told WHICH component blocked publication — "something
    upstream was scaffold" is not actionable at 2am."""
    mv = "hotspot_unet-0.1.0-prod+segment:module_unet-0.1.0-scaffold"
    reasons = _build_unpublishable_reasons(
        rich_records=[_fake_detection(mv)],
        seen_extractor_versions={"solar-0.1.0-prod"},
        union_quality_flags=set(),
        total_extractions=1,
    )
    assert any("module_unet-0.1.0-scaffold" in r for r in reasons), reasons


def test_all_prod_with_segmenter_is_publishable() -> None:
    """The positive case: a fully-prod chain including the segmenter publishes.
    Without this, a gate that blocks everything would look like it works."""
    reasons = _build_unpublishable_reasons(
        rich_records=[_fake_detection(
            "hotspot_unet-0.1.0-prod+segment:module_unet-0.1.0-prod"
        )],
        seen_extractor_versions={"solar-0.1.0-prod"},
        union_quality_flags=set(),
        total_extractions=1,
        location_id="2w-permian-block-072",     # see the -prod scope check above
    )
    assert reasons == []


# --------------------------------------------------------------------------- #
# A head that cannot load weights MUST NOT run untrained                       #
# --------------------------------------------------------------------------- #
#
# WHY: `PatternClassifier` is an nn.Module whose own docstring says "Untrained"
# and whose from_pretrained raises — yet `_construct_head` returned
# `PatternClassifier()`, i.e. RANDOM weights, and ran it on every frame.
#
# Measured on the real 2026-07-14 Permian flight (24,462 detections): the random
# refiner overwrote HotspotUNet's genuine area-based hint with "unknown" on
# 12,430 of 12,432 hotspot detections (100.0%), leaked 2 random "linear" hints
# into a customer-facing field, and stamped
# "+refine:pattern_classifier-0.1.0-scaffold" onto every record — which would
# keep the chain unpublishable even after hotspot reached -prod.
#
# Random inference that reaches a customer-facing field is worse than no
# inference: it is indistinguishable from a result. These lock the rule.


def _clear_head_cache():
    import importlib
    sdetect = importlib.import_module("ml.inference.solar.thermal.detect")
    sdetect._HEADS.clear()


def test_head_without_weights_is_unavailable_not_random(monkeypatch):
    """from_pretrained raising 'weights not yet trained' => head is skipped."""
    import importlib
    sdetect = importlib.import_module("ml.inference.solar.thermal.detect")

    _clear_head_cache()
    monkeypatch.setattr(
        sdetect, "_construct_head",
        lambda k: (_ for _ in ()).throw(NotImplementedError("weights not yet trained")),
    )
    assert sdetect._get_head("pattern") is None
    _clear_head_cache()


def test_missing_checkpoint_is_unavailable_not_random(monkeypatch):
    """A checkpoint missing from disk is the same fact as untrained weights:
    there are no real weights. It must NOT fall back to random init — that
    fallback existed on hotspot until 2026-07-15 and was the same bug it had
    been written to fix, deferred to the day the .pt went missing."""
    import importlib
    sdetect = importlib.import_module("ml.inference.solar.thermal.detect")

    _clear_head_cache()
    monkeypatch.setattr(
        sdetect, "_construct_head",
        lambda k: (_ for _ in ()).throw(FileNotFoundError("no checkpoint")),
    )
    assert sdetect._get_head("hotspot") is None
    _clear_head_cache()


def test_unavailability_is_decided_once_not_per_frame(monkeypatch):
    """A real flight is ~2,000 frames. Construction must not re-raise on each
    one: the decision (and its warning) is cached."""
    import importlib
    sdetect = importlib.import_module("ml.inference.solar.thermal.detect")

    _clear_head_cache()
    calls = {"n": 0}

    def _boom(_k):
        calls["n"] += 1
        raise NotImplementedError("weights not yet trained")

    monkeypatch.setattr(sdetect, "_construct_head", _boom)
    for _ in range(50):
        assert sdetect._get_head("pattern") is None
    assert calls["n"] == 1, f"constructed {calls['n']} times; must be memoised"
    _clear_head_cache()


def test_unknown_head_key_still_raises(monkeypatch):
    """An unknown head_key is a PROGRAMMING error and must not be swallowed as
    'unavailable' — otherwise a typo silently disables a head forever."""
    import importlib
    sdetect = importlib.import_module("ml.inference.solar.thermal.detect")

    _clear_head_cache()
    with pytest.raises(ValueError, match="unsupported head_key"):
        sdetect._get_head("nonexistent_head")
    _clear_head_cache()


def test_pattern_classifier_really_has_no_weights():
    """Ground truth for the rule above: PatternClassifier.from_pretrained still
    raises. If someone trains it, this fails and the refiner should be re-enabled
    deliberately rather than by accident."""
    pytest.importorskip("torch")
    from ml.inference.solar.thermal.models.pattern_classifier import PatternClassifier

    with pytest.raises(NotImplementedError, match="weights not yet trained"):
        PatternClassifier.from_pretrained()


def test_construct_head_never_returns_a_bare_nn_module(monkeypatch):
    """DRIFT GUARD, source-level: every nn.Module head must be built via
    from_pretrained.

    The original bug was one line — `return PatternClassifier()` sitting beside
    `return HotspotUNet.from_pretrained()`. Nothing flagged the difference. This
    reads _construct_head's source and fails if any head class is instantiated
    directly, so the next untrained head can't quietly start doing random
    inference in production.

    Rule-based heads (SoilingDetector — no weights BY DESIGN) are exempt by
    explicit name, so exempting a new one is a deliberate act.
    """
    import ast
    import inspect
    import importlib
    sdetect = importlib.import_module("ml.inference.solar.thermal.detect")
    from ml.inference.solar.thermal._version import HEAD_KEYS

    RULE_BASED_EXEMPT = {"SoilingDetector"}

    src = inspect.getsource(sdetect._construct_head)
    tree = ast.parse(src.lstrip())

    # Constructing an exception is not constructing a head — `raise
    # ValueError(...)` must not read as an offender.
    raised_calls = {
        id(node.exc)
        for node in ast.walk(tree)
        if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call)
    }

    def _callee_name(func) -> str:
        if isinstance(func, ast.Name):
            return func.id
        if isinstance(func, ast.Attribute):
            return func.attr  # `models.PatternClassifier()` -> "PatternClassifier"
        return ""

    offenders: list[str] = []
    from_pretrained_calls = 0
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = _callee_name(node.func)
        if name == "from_pretrained":
            from_pretrained_calls += 1
            continue
        if id(node) in raised_calls:
            continue
        # A Capitalized callee is a class being instantiated. Checked ANYWHERE
        # in the function, not just in a `return` — `head = PatternClassifier()`
        # followed by `return head` is the same bug with an extra line.
        if name[:1].isupper() and name not in RULE_BASED_EXEMPT:
            offenders.append(name)

    assert not offenders, (
        f"{offenders} are instantiated directly in _construct_head. An nn.Module "
        "built without from_pretrained runs on RANDOM weights. Use "
        "`X.from_pretrained()` (it may raise; _get_head marks the head "
        "unavailable), or add a genuinely rule-based head to RULE_BASED_EXEMPT."
    )

    # --- positive control -------------------------------------------------
    # The check above is a SUBTRACTION: it can only fail on a pattern it
    # recognises, so a refactor that stops matching the pattern disarms it
    # silently. That is not hypothetical — the multi-tenant isolation
    # drift-guard died exactly that way (#462). Two refactors that reintroduce
    # the #409 bug while producing ZERO offenders above: a dict dispatch
    # (`cls = _HEADS[key]; return cls()`) and a helper
    # (`return _build_pattern()`) — the callee is lowercase in both, and
    # `inspect.getsource` only sees this one function, so the helper's body is
    # invisible.
    #
    # So assert the thing that MUST remain true: every non-rule-based head is
    # still built through from_pretrained, right here. If that stops being
    # visible in this function, this guard no longer guards and must be
    # rewritten rather than quietly kept green.
    expected_from_pretrained = len(HEAD_KEYS) - len(RULE_BASED_EXEMPT)
    assert from_pretrained_calls >= expected_from_pretrained, (
        f"_construct_head makes {from_pretrained_calls} from_pretrained() call(s) "
        f"but there are {expected_from_pretrained} non-rule-based head(s) in "
        f"HEAD_KEYS ({sorted(HEAD_KEYS)}, minus {sorted(RULE_BASED_EXEMPT)}).\n"
        "Either a head stopped loading real weights, or head construction moved "
        "out of this function (a dispatch table / helper) — in which case the "
        "offender scan above is now BLIND and this test is a false sense of "
        "security. Point the guard at wherever heads are really built."
    )


# --------------------------------------------------------------------------- #
# Phase 0 obligations: HEAD_KEYS, the segment registry entry, forced stamping  #
# --------------------------------------------------------------------------- #
#
# The crop-to-module arc (Phase 0(b)) decided the segmenter is a PEER component,
# not a head, and made two obligations non-optional:
#   1. an explicit HEAD_KEYS as the single source of truth for head-ness, and
#   2. a drift guard, so adding a model forces a DELIBERATE head-or-not choice.
# The trap being defused: tnv/agriculture.py iterates ITS registry as
# `{head: ... for head in REGISTRY}` commented "all heads". Copy that idiom into
# solar now that a non-head key exists, and the segmenter is silently relabelled.


def test_head_keys_and_non_head_keys_partition_the_registry():
    """Every registry key must be classified as head or non-head — a new model
    cannot be forgotten into one or the other by default."""
    from ml.inference.solar.thermal._version import (
        HEAD_KEYS,
        MODEL_VERSION_REGISTRY,
        NON_HEAD_KEYS,
    )

    assert HEAD_KEYS | NON_HEAD_KEYS == set(MODEL_VERSION_REGISTRY), (
        "every MODEL_VERSION_REGISTRY key must be in exactly one of HEAD_KEYS / "
        "NON_HEAD_KEYS. A new model must be CLASSIFIED, not inherit head-ness."
    )
    assert not (HEAD_KEYS & NON_HEAD_KEYS), "a key cannot be both"


def test_segmenter_is_registered_but_is_not_a_head():
    """The whole Phase 0(b) decision in one assertion: pinned like a model,
    classified as not-a-head. A module is not a defect."""
    from ml.inference.solar.thermal._version import (
        HEAD_KEYS,
        MODEL_VERSION_REGISTRY,
    )

    assert "segment" in MODEL_VERSION_REGISTRY
    assert "segment" not in HEAD_KEYS
    assert str(MODEL_VERSION_REGISTRY["segment"]).startswith("module_segmenter-")


def test_construct_head_refuses_the_segmenter_key():
    """_construct_head builds HEADS. Asking it for the segmenter is a category
    error and must raise, not quietly return something."""
    import importlib

    sdetect = importlib.import_module("ml.inference.solar.thermal.detect")
    with pytest.raises(ValueError, match="unsupported head_key"):
        sdetect._construct_head("segment")


def test_stamping_the_segmenter_version_is_MANDATORY():
    """THE open half of Phase 0(a). The gate can only see a component whose
    version is stamped into model_version; a segmenter emits no records. So
    omitting `segmenting=` must be a TypeError at the boundary — the same
    discipline working-agreement #2 applies to tenant_id — and NOT a silent
    default that leaves an upstream model ungated forever.

    `segmenting=None` must mean "no segmenter ran", never "I forgot".
    """
    import importlib

    sdetect = importlib.import_module("ml.inference.solar.thermal.detect")
    with pytest.raises(TypeError):
        sdetect._combine_model_versions("hotspot_unet-0.1.0-prod")  # no segmenting=

    # Explicit None is fine and means something.
    assert sdetect._combine_model_versions(
        "hotspot_unet-0.1.0-prod", segmenting=None
    ) == "hotspot_unet-0.1.0-prod"


def test_stamped_segmenter_reaches_the_gate():
    """End-to-end on the property that matters: a candidate segmenter stamped
    into model_version makes the run unpublishable, which is the entire reason
    the stamping exists."""
    import importlib

    sdetect = importlib.import_module("ml.inference.solar.thermal.detect")
    mv = sdetect._combine_model_versions(
        "hotspot_unet-0.1.0-prod", segmenting="module_segmenter-0.1.0-candidate"
    )
    assert mv == "hotspot_unet-0.1.0-prod+segment:module_segmenter-0.1.0-candidate"
    assert _is_publishable_model_version(mv) is False


def test_get_segmenter_returns_none_without_weights(monkeypatch):
    """Same no-weights-no-run contract as the heads (#409). A random segmenter
    would decide which pixels every head sees while emitting nothing to notice."""
    import importlib

    sdetect = importlib.import_module("ml.inference.solar.thermal.detect")
    sdetect._SEGMENTER.clear()
    import ml.inference.solar.thermal.models.module_segmenter as ms

    monkeypatch.setattr(
        ms.ModuleSegmenter, "from_pretrained",
        classmethod(lambda cls, weights_path=None: (_ for _ in ()).throw(
            FileNotFoundError("no checkpoint")
        )),
    )
    assert sdetect._get_segmenter() is None
    sdetect._SEGMENTER.clear()
