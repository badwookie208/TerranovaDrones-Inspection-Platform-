from __future__ import annotations

"""Pure-Python tests for the intake draft service."""

import tomllib

import pytest

from terranova_operator.services.intake_draft import (
    DRAFT_FILENAME,
    IntakeDraft,
    IrradianceReading,
    delete_draft,
    draft_path,
    has_draft,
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
