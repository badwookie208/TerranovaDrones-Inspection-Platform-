from __future__ import annotations

"""Pure-Python tests for the intake draft service."""

import tomllib

import pytest

from terranova_operator.services.intake_draft import (
    DEFAULT_EMISSIVITY_PV_GLASS,
    DRAFT_FILENAME,
    IntakeDraft,
    IrradianceReading,
    delete_draft,
    draft_path,
    has_draft,
    list_drafts,
    load_draft,
    promote_to_site_toml,
    save_draft,
)


def _make_draft(**overrides) -> IntakeDraft:
    defaults = dict(
        short_id="acme-permian-2026-05-31",
        vertical="solar",
        customer_slug="acme",
        customer_name="Acme Energy",
        site_name="Permian Block A",
        capacity_mw=95.0,
        location="Permian Basin, TX",
        pilot="J. Martinez",
        pilot_credential="Part 107, ITC II",
        aircraft="DJI M3T",
        flight_date="2026-05-31",
        radiometric_tif_path=r"C:\Terra\result.tif",
        rgb_tif_path=r"C:\Terra\rgb.tif",
        at_report_pdf_path=r"C:\Terra\at.pdf",
        irradiance_readings=[
            IrradianceReading(time="09:30", w_per_m2=720),
            IrradianceReading(time="10:00", w_per_m2=880),
            IrradianceReading(time="10:30", w_per_m2=940),
        ],
        ambient_c_takeoff=22.0,
        ambient_c_landing=24.0,
        wind_avg_m_per_s=2.1,
        wind_gust_m_per_s=4.8,
        reflected_temp_c=-28.0,
        acquisition_notes="clear sky",
    )
    defaults.update(overrides)
    return IntakeDraft(**defaults)


def test_draft_path_uses_dot_prefix(tmp_path):
    assert draft_path(tmp_path, "site-x").name == DRAFT_FILENAME
    assert draft_path(tmp_path, "site-x").name.startswith(".")


def test_save_then_load_round_trip(tmp_path):
    draft = _make_draft()
    save_draft(tmp_path, draft)
    assert has_draft(tmp_path, draft.short_id)

    loaded = load_draft(tmp_path, draft.short_id)
    assert loaded is not None
    assert loaded.customer_slug == "acme"
    assert loaded.pilot == "J. Martinez"
    assert loaded.location == "Permian Basin, TX"
    assert loaded.radiometric_tif_path == r"C:\Terra\result.tif"
    assert len(loaded.irradiance_readings) == 3
    assert loaded.irradiance_readings[0] == IrradianceReading(time="09:30", w_per_m2=720)
    assert loaded.ambient_c_takeoff == 22.0
    assert loaded.last_saved_utc != ""


def test_save_without_short_id_raises(tmp_path):
    draft = IntakeDraft(short_id="")
    with pytest.raises(ValueError):
        save_draft(tmp_path, draft)


def test_load_missing_draft_returns_none(tmp_path):
    assert load_draft(tmp_path, "ghost") is None


def test_delete_draft_removes_file(tmp_path):
    draft = _make_draft()
    save_draft(tmp_path, draft)
    assert delete_draft(tmp_path, draft.short_id) is True
    assert not has_draft(tmp_path, draft.short_id)
    assert delete_draft(tmp_path, draft.short_id) is False


def test_load_draft_handles_malformed_toml(tmp_path):
    short_id = "broken"
    p = draft_path(tmp_path, short_id)
    p.parent.mkdir(parents=True)
    p.write_text("not toml at all", encoding="utf-8")
    assert load_draft(tmp_path, short_id) is None


def test_promote_to_site_toml_creates_site_file(tmp_path):
    draft = _make_draft()
    save_draft(tmp_path, draft)
    site_toml = promote_to_site_toml(tmp_path, draft)
    assert site_toml.is_file()
    with open(site_toml, "rb") as f:
        data = tomllib.load(f)
    assert data["site"]["name"] == "Permian Block A"
    assert data["flight"]["pilot"] == "J. Martinez"
    assert data["flight"]["aircraft"] == "DJI M3T"
    assert data["terra_exports"]["radiometric_tif"] == r"C:\Terra\result.tif"
    assert len(data["acquisition"]["irradiance_readings"]) == 3
    # Draft file is removed after promotion.
    assert not has_draft(tmp_path, draft.short_id)


def test_promote_preserves_unknown_site_toml_sections(tmp_path):
    """Operator may have hand-edited [notes] or [branding] into
    site.toml; promote_to_site_toml must not drop them."""
    draft = _make_draft()
    site_dir = tmp_path / "sites" / draft.short_id
    site_dir.mkdir(parents=True)
    (site_dir / "site.toml").write_text(
        '[notes]\nonboarding_summary = "hand-written"\n'
        '[branding]\nlogo_path = "logo.png"\n',
        encoding="utf-8",
    )
    promote_to_site_toml(tmp_path, draft, delete_after=False)
    with open(site_dir / "site.toml", "rb") as f:
        data = tomllib.load(f)
    assert data["notes"]["onboarding_summary"] == "hand-written"
    assert data["branding"]["logo_path"] == "logo.png"
    # And the new sections landed:
    assert data["site"]["name"] == "Permian Block A"


def test_promote_without_short_id_raises(tmp_path):
    with pytest.raises(ValueError):
        promote_to_site_toml(tmp_path, IntakeDraft(short_id=""))


def test_intake_draft_defaults_emissivity_to_iec_pv_glass():
    """The IEC PV-glass default (0.88) is what new drafts start at, so
    detect-side downstream consumers can rely on the value being a
    defensible IEC-traceable number rather than 0."""
    draft = IntakeDraft()
    assert draft.emissivity == DEFAULT_EMISSIVITY_PV_GLASS == 0.88
    # Other calibration fields default to "not entered" sentinels.
    assert draft.rh_percent == 0.0
    assert draft.pressure_hpa == 0.0
    assert draft.sensor_calibration_id == ""
    assert draft.calibration_date_utc == ""
    assert draft.nuc_last_done_utc == ""
    assert draft.distance_to_target_m == 0.0


def test_calibration_fields_round_trip_through_draft_toml(tmp_path):
    draft = _make_draft(
        emissivity=0.91,
        rh_percent=42.0,
        pressure_hpa=1013.0,
        sensor_calibration_id="FLIR-ITC-2025-1138",
        calibration_date_utc="2025-11-04",
        nuc_last_done_utc="2026-05-31",
        distance_to_target_m=38.5,
    )
    save_draft(tmp_path, draft)
    loaded = load_draft(tmp_path, draft.short_id)
    assert loaded is not None
    assert loaded.emissivity == 0.91
    assert loaded.rh_percent == 42.0
    assert loaded.pressure_hpa == 1013.0
    assert loaded.sensor_calibration_id == "FLIR-ITC-2025-1138"
    assert loaded.calibration_date_utc == "2025-11-04"
    assert loaded.nuc_last_done_utc == "2026-05-31"
    assert loaded.distance_to_target_m == 38.5


def test_load_draft_treats_missing_calibration_keys_as_defaults(tmp_path):
    """Backward-compat — pre-arc draft TOML files have no [acquisition]
    calibration keys at all; loading them must default emissivity to the
    IEC PV-glass value and the rest to the 'not entered' sentinels,
    same pattern PR #79 used for review_state."""
    short_id = "pre-arc-site"
    p = draft_path(tmp_path, short_id)
    p.parent.mkdir(parents=True)
    import tomli_w

    with open(p, "wb") as f:
        tomli_w.dump(
            {
                "identity": {"short_id": short_id, "vertical": "solar"},
                "acquisition": {
                    "ambient_c_takeoff": 20.0,
                    "ambient_c_landing": 22.0,
                    "wind_avg_m_per_s": 1.5,
                    "wind_gust_m_per_s": 3.0,
                    "reflected_temp_c": -25.0,
                    "notes": "from before the arc",
                    "irradiance_readings": [],
                },
            },
            f,
        )
    loaded = load_draft(tmp_path, short_id)
    assert loaded is not None
    # Old fields preserved verbatim.
    assert loaded.ambient_c_takeoff == 20.0
    assert loaded.acquisition_notes == "from before the arc"
    # New fields filled with backward-compat defaults.
    assert loaded.emissivity == DEFAULT_EMISSIVITY_PV_GLASS
    assert loaded.rh_percent == 0.0
    assert loaded.pressure_hpa == 0.0
    assert loaded.sensor_calibration_id == ""
    assert loaded.calibration_date_utc == ""
    assert loaded.nuc_last_done_utc == ""
    assert loaded.distance_to_target_m == 0.0


def test_promote_to_site_toml_writes_calibration_fields(tmp_path):
    draft = _make_draft(
        emissivity=0.91,
        rh_percent=42.0,
        pressure_hpa=1013.0,
        sensor_calibration_id="FLIR-ITC-2025-1138",
        calibration_date_utc="2025-11-04",
        nuc_last_done_utc="2026-05-31",
        distance_to_target_m=38.5,
    )
    save_draft(tmp_path, draft)
    site_toml = promote_to_site_toml(tmp_path, draft)
    with open(site_toml, "rb") as f:
        data = tomllib.load(f)
    acq = data["acquisition"]
    assert acq["emissivity"] == 0.91
    assert acq["rh_percent"] == 42.0
    assert acq["pressure_hpa"] == 1013.0
    assert acq["sensor_calibration_id"] == "FLIR-ITC-2025-1138"
    assert acq["calibration_date_utc"] == "2025-11-04"
    assert acq["nuc_last_done_utc"] == "2026-05-31"
    assert acq["distance_to_target_m"] == 38.5


def test_promote_to_site_toml_omits_empty_calibration_strings(tmp_path):
    """When a string-typed calibration field is empty we'd rather not
    write the key at all — keeps site.toml diffs clean and signals to
    downstream readers that the value is genuinely absent (vs an
    empty string the operator typed)."""
    draft = _make_draft(
        sensor_calibration_id="",
        calibration_date_utc="",
        nuc_last_done_utc="",
    )
    save_draft(tmp_path, draft)
    site_toml = promote_to_site_toml(tmp_path, draft)
    with open(site_toml, "rb") as f:
        data = tomllib.load(f)
    acq = data["acquisition"]
    assert "sensor_calibration_id" not in acq
    assert "calibration_date_utc" not in acq
    assert "nuc_last_done_utc" not in acq
    # Numeric calibration fields are always written (the 0.0 sentinel is
    # legitimate site.toml content that PR β reads to gate warnings).
    assert acq["emissivity"] == DEFAULT_EMISSIVITY_PV_GLASS
    assert acq["rh_percent"] == 0.0
    assert acq["distance_to_target_m"] == 0.0


def test_load_draft_skips_malformed_irradiance_entries(tmp_path):
    """Defensive: a draft with a malformed reading entry must drop the
    entry, not raise."""
    short_id = "partial"
    p = draft_path(tmp_path, short_id)
    p.parent.mkdir(parents=True)
    import tomli_w

    with open(p, "wb") as f:
        tomli_w.dump(
            {
                "identity": {"short_id": short_id, "vertical": "solar"},
                "acquisition": {
                    "irradiance_readings": [
                        {"time": "09:30", "w_per_m2": 720},
                        {"time": "", "w_per_m2": 500},          # empty time -> skip
                        {"w_per_m2": 500},                      # missing time -> skip
                        {"time": "10:30", "w_per_m2": "oops"},  # bad value  -> skip
                        {"time": "11:00", "w_per_m2": 940},
                    ],
                },
            },
            f,
        )
    loaded = load_draft(tmp_path, short_id)
    assert loaded is not None
    times = [r.time for r in loaded.irradiance_readings]
    assert times == ["09:30", "11:00"]


# ---------------------------------------------------------------------------
# list_drafts — the "Continue a draft" backing query
# ---------------------------------------------------------------------------


def test_list_drafts_empty_repo(tmp_path):
    assert list_drafts(tmp_path) == []


def test_list_drafts_finds_saved_drafts_newest_first(tmp_path):
    save_draft(tmp_path, _make_draft(short_id="acme-a-2026-05-31", site_name="Block A"))
    save_draft(tmp_path, _make_draft(short_id="acme-b-2026-06-01", site_name="Block B"))

    drafts = list_drafts(tmp_path)
    assert {d.short_id for d in drafts} == {"acme-a-2026-05-31", "acme-b-2026-06-01"}
    # Carries identity fields for the list row.
    by_id = {d.short_id: d for d in drafts}
    assert by_id["acme-a-2026-05-31"].site_name == "Block A"
    assert by_id["acme-a-2026-05-31"].customer_name == "Acme Energy"
    # Sorted newest-saved first (invariant, independent of the actual stamps).
    stamps = [d.last_saved_utc for d in drafts]
    assert stamps == sorted(stamps, reverse=True)


def test_list_drafts_skips_submitted_inspection(tmp_path):
    draft = _make_draft(short_id="acme-submitted-2026-05-31")
    save_draft(tmp_path, draft)
    assert len(list_drafts(tmp_path)) == 1
    # Submitting promotes to site.toml and deletes the draft file.
    promote_to_site_toml(tmp_path, draft)
    assert list_drafts(tmp_path) == []


def test_list_drafts_skips_malformed_draft(tmp_path):
    save_draft(tmp_path, _make_draft(short_id="good-2026-05-31"))
    bad_dir = tmp_path / "sites" / "bad-2026-05-31"
    bad_dir.mkdir(parents=True)
    (bad_dir / DRAFT_FILENAME).write_text("this is not valid toml {{{", encoding="utf-8")
    drafts = list_drafts(tmp_path)
    assert [d.short_id for d in drafts] == ["good-2026-05-31"]  # bad one skipped, no crash


# ---------------------------------------------------------------------------
# Terra exports are bridged to the key detect actually reads (2026-08-03)
# ---------------------------------------------------------------------------


def _draft_with_tif(**kw):
    from terranova_operator.services.intake_draft import IntakeDraft
    return IntakeDraft(short_id="s1", radiometric_tif_path=r"C:\Terra\result.tif", **kw)


def test_radiometric_tif_reaches_detect_validated_ortho():
    """The panel used to write only [terra_exports], which detect never reads."""
    from terranova_operator.services.intake_draft import _apply_draft_to_site_dict
    out = _apply_draft_to_site_dict({}, _draft_with_tif())
    assert out["detect"]["validated_ortho"]["ortho_path"] == r"C:\Terra\result.tif"
    # The original block is still written — it is the operator-facing record.
    assert out["terra_exports"]["radiometric_tif"] == r"C:\Terra\result.tif"


def test_source_type_is_set_when_the_operator_has_not_chosen_one():
    from terranova_operator.services.intake_draft import _apply_draft_to_site_dict
    out = _apply_draft_to_site_dict({}, _draft_with_tif())
    assert out["detect"]["source_type"] == "validated_ortho"


def test_an_explicit_source_type_is_never_overwritten():
    """A stale TIF path must not silently redirect a configured R-JPEG run."""
    from terranova_operator.services.intake_draft import _apply_draft_to_site_dict
    existing = {"detect": {"source_type": "rjpeg_frame",
                           "rjpeg_frame": {"frames_dir": "D:/DCIM/flight"}}}
    out = _apply_draft_to_site_dict(existing, _draft_with_tif())
    assert out["detect"]["source_type"] == "rjpeg_frame"
    assert out["detect"]["rjpeg_frame"]["frames_dir"] == "D:/DCIM/flight"
    # ortho_path is still mirrored; it is inert while source_type says rjpeg_frame.
    assert out["detect"]["validated_ortho"]["ortho_path"] == r"C:\Terra\result.tif"


def test_no_tif_leaves_the_detect_block_untouched():
    from terranova_operator.services.intake_draft import (
        IntakeDraft, _apply_draft_to_site_dict)
    out = _apply_draft_to_site_dict({}, IntakeDraft(short_id="s1"))
    assert "detect" not in out


def test_existing_detect_keys_survive_the_merge():
    from terranova_operator.services.intake_draft import _apply_draft_to_site_dict
    existing = {"detect": {"tenant_id": "abc-123"}}
    out = _apply_draft_to_site_dict(existing, _draft_with_tif())
    assert out["detect"]["tenant_id"] == "abc-123"
    assert out["detect"]["validated_ortho"]["ortho_path"] == r"C:\Terra\result.tif"
