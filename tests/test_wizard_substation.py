"""Tests for ``tnv.wizard.substation`` (PR α of the operator-wizard
substation-arc).

Covers:
- Substation defaults pure helpers
  (``canonical_defaults`` / ``default_sensor_calibration_id`` /
  enum constants).
- :func:`tnv.wizard.substation.run_wizard` end-to-end:
  - Cascade-from-customer-profile happy path.
  - Customer profile with ``[substation_defaults].nerc_cip_default``
    surfaces the value but still requires explicit typing.
  - Ad-hoc (no customer slug) happy path.
  - NERC CIP enum validation (all 4 values + invalid rejection).
  - Modality dispatch: thermal_radiometric / uv_corona / visual_rgb.
  - thermal_radiometric writes NUC + emissivity-table fields;
    uv_corona / visual_rgb omit them.
  - short_id collision → refuse + suggest unique suffix.
  - Confirm-decline path.
  - Legacy-fixture posture seeds bypass=true.
  - Audit-event emit fires with ``wizard_kind="substation"`` +
    ``domain="substation"``.
  - Customer profile missing → FileNotFoundError.
  - [substation].tenant_id populated from customer slug (closes
    the audit-dashboard #116 gap for substation).
- CLI surface validation.
- Common-helpers drift-guard: solar wizard's existing helpers
  resolve through `_common.py`.
"""
from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from tnv.wizard._common import (
    ask_exact,
    derive_location_id,
    derive_short_id,
    slugify,
    today_iso_date,
)
from tnv.wizard.cli import cli
from tnv.wizard.substation import (
    SubstationAnswers,
    SubstationCustomerCascade,
    SubstationWizardResult,
    run_wizard,
)
from tnv.wizard.substation_defaults import (
    INSPECTION_LOAD_CLASSES,
    MODALITY_DEFAULT,
    NERC_CIP_CLASSIFICATIONS,
    NERC_CIP_DEFAULT,
    NERC_CIP_SAFETY_TEXT,
    SUBSTATION_MODALITIES,
    canonical_defaults,
    default_sensor_calibration_id,
)


# --------------------------------------------------------------------------- #
# substation_defaults pure helpers + constants                                 #
# --------------------------------------------------------------------------- #


def test_nerc_cip_classifications_match_orchestrator():
    """Drift-guard: the wizard's enum has to match
    :data:`tnv.substation._VALID_NERC_CIP_CLASSIFICATIONS` exactly
    so the values the wizard writes pass the orchestrator's
    validation at analyze time."""
    from tnv.substation import _VALID_NERC_CIP_CLASSIFICATIONS
    assert set(NERC_CIP_CLASSIFICATIONS) == _VALID_NERC_CIP_CLASSIFICATIONS


def test_substation_modalities_match_orchestrator():
    """Same drift-guard for the modality enum."""
    from tnv.substation import _VALID_MODALITIES
    assert set(SUBSTATION_MODALITIES) == _VALID_MODALITIES


def test_modality_default_is_thermal_radiometric():
    """Q2 of PR α: thermal_radiometric is the wizard's prompt
    default because it's the only production-shippable modality
    today."""
    assert MODALITY_DEFAULT == "thermal_radiometric"


def test_nerc_cip_default_is_unknown():
    """The "never silently classify" intent: when no value is
    supplied anywhere, the wizard's fallback is "unknown" which the
    publishability gate rejects."""
    assert NERC_CIP_DEFAULT == "unknown"


def test_nerc_cip_safety_text_carries_load_bearing_warning():
    """Drift-guard: the platform owner's explicit safety warning
    text MUST appear in the wizard's prompt narrative."""
    assert "BES CYBER ASSET" in NERC_CIP_SAFETY_TEXT
    assert "public" in NERC_CIP_SAFETY_TEXT
    assert "BCSI" in NERC_CIP_SAFETY_TEXT
    assert "CEII" in NERC_CIP_SAFETY_TEXT


def test_canonical_defaults_within_orchestrator_accepted_ranges():
    """Sanity: the v1 canonical defaults must parse cleanly through
    the substation orchestrator's range validation (NETA load >=
    30, emissivity in [0.1, 1.0], etc.)."""
    canon = canonical_defaults()
    assert 30.0 <= canon.load_percent <= 200.0
    assert 0.1 <= canon.assumed_emissivity_value <= 1.0
    assert 0.0 <= canon.wind_avg_m_per_s <= 30.0
    assert canon.inspection_load_class in INSPECTION_LOAD_CLASSES


def test_default_sensor_calibration_id_composition():
    """Mirrors the example fixture's FLIR-T865-CAL-2026-04 pattern."""
    assert (
        default_sensor_calibration_id("FLIR T-865", "2026-04-15")
        == "FLIR-T-865-CAL-2026-04"
    )
    assert (
        default_sensor_calibration_id("DJI M30T", "2026-06-15")
        == "DJI-M30T-CAL-2026-06"
    )


# --------------------------------------------------------------------------- #
# _common.py drift-guard (solar wizard's helpers resolve from _common)         #
# --------------------------------------------------------------------------- #


def test_common_helpers_match_site_defaults_re_exports():
    """PR α extracted derive_short_id / derive_location_id / slugify
    / today_iso_date to _common.py; site_defaults re-exports them.
    Drift-guard: both surfaces must resolve to the same function
    object."""
    from tnv.wizard import site_defaults
    from tnv.wizard import _common
    assert site_defaults.derive_short_id is _common.derive_short_id
    assert site_defaults.derive_location_id is _common.derive_location_id
    assert site_defaults.derive_mission_id is _common.derive_mission_id
    assert site_defaults.today_iso_date is _common.today_iso_date


def test_slugify_via_short_id_matches_solar_convention():
    """Same slug logic as solar — both wizards land at the same
    directory shape for the customer-prefix-plus-name-plus-date
    pattern."""
    assert (
        derive_short_id("utility-co", "Bay 4 / 138kV", "2026-06-15")
        == "utility-co-bay-4-138kv-2026-06-15"
    )


# --------------------------------------------------------------------------- #
# ask_exact (the strict no-default helper)                                     #
# --------------------------------------------------------------------------- #


def _scripted_prompt(*lines: str):
    queue = list(lines)

    def _prompt(_text: str) -> str:
        if not queue:
            raise AssertionError(
                "prompt() called more times than the script provides; "
                f"last asked: {_text!r}"
            )
        return queue.pop(0)
    return _prompt


def test_ask_exact_rejects_empty():
    """ask_exact has NO default; empty input loops until a valid
    value is typed."""
    p = _scripted_prompt("", "public")
    assert ask_exact(p, "label", choices=NERC_CIP_CLASSIFICATIONS) == "public"


def test_ask_exact_rejects_invalid():
    p = _scripted_prompt("PUBLIC", "wrong", "BCSI")
    assert ask_exact(p, "label", choices=NERC_CIP_CLASSIFICATIONS) == "BCSI"


def test_ask_exact_accepts_each_valid_value():
    for value in NERC_CIP_CLASSIFICATIONS:
        p = _scripted_prompt(value)
        assert ask_exact(p, "x", choices=NERC_CIP_CLASSIFICATIONS) == value


# --------------------------------------------------------------------------- #
# Fixtures + helpers                                                           #
# --------------------------------------------------------------------------- #


def _make_repo(tmp_path: Path) -> Path:
    (tmp_path / "sites").mkdir(parents=True, exist_ok=True)
    (tmp_path / "customers").mkdir(parents=True, exist_ok=True)
    return tmp_path


def _write_customer_profile(
    repo_root: Path, slug: str, *,
    legal_name: str = "Acme Utility Co",
    nerc_cip_default: str = "",
) -> Path:
    customer_dir = repo_root / "customers" / slug
    customer_dir.mkdir(parents=True, exist_ok=True)
    body = f"""
[identity]
legal_name = "{legal_name}"
slug = "{slug}"
"""
    if nerc_cip_default:
        body += f"""
[substation_defaults]
nerc_cip_default = "{nerc_cip_default}"
"""
    (customer_dir / "customer.toml").write_text(
        body.strip() + "\n", encoding="utf-8",
    )
    return customer_dir


def _happy_thermal_script(
    *,
    bay_id: str = "Bay 4 / 138kV / Breaker 4-3",
    nerc_cip: str = "BCSI",
    legacy_fixture: bool = False,
) -> tuple[str, ...]:
    """Happy-path responses for thermal_radiometric modality."""
    base = (
        "Acme Substation",                     # site name
        "Reeves County, TX",                   # location
        "EPSG:32613",                          # crs_local
        "2026-06-15",                          # flight_date
        "J. Martinez",                         # pilot
        "Part 107 + ITC II",                   # pilot_credential
        "FLIR T-865",                          # aircraft
        "",                                    # voltage_level_kv default
        bay_id,                                # bay_id
        "thermal_radiometric",                 # modality
        nerc_cip,                              # NERC CIP (strict typed)
        "",                                    # air_temp_c default
        "",                                    # rh_percent default
        "",                                    # pressure_hpa default
        "",                                    # wind_avg_m_per_s default
        "",                                    # wind_gust_m_per_s default
        "",                                    # solar_irradiance default
        "",                                    # load_percent default
        "",                                    # phase_a_current_a default
        "",                                    # phase_b_current_a default
        "",                                    # phase_c_current_a default
        "",                                    # inspection_load_class default
        "",                                    # sensor_calibration_id default
        "",                                    # calibration_date_utc default
        "",                                    # camera_model default
        "",                                    # assumed_emissivity default
        "2026-06-15T08:00:00Z",                # nuc_last_done_utc
        "",                                    # assumed_emissivity_table default
        "",                                    # image_paths default
        "",                                    # telemetry_path default
    )
    if legacy_fixture:
        base = base + ("",)  # legacy_fixture_reason default
    return base + ("y",)                       # confirm-write


def _happy_uv_corona_script() -> tuple[str, ...]:
    """uv_corona path — no NUC fields; video_path instead of
    image_paths."""
    return (
        "Acme Substation",                     # site name
        "Reeves County, TX",                   # location
        "EPSG:32613",                          # crs_local
        "2026-06-15",                          # flight_date
        "J. Martinez",                         # pilot
        "Part 107",                            # pilot_credential
        "FLIR Si124",                          # aircraft
        "",                                    # voltage_level_kv default
        "Bay 4",                               # bay_id
        "uv_corona",                           # modality
        "BCSI",                                # NERC CIP
        "", "", "", "", "", "",                # ambient defaults
        "", "", "", "", "",                    # load_context defaults
        "", "", "",                            # calibration: sensor_id, cal_date, camera
        "",                                    # assumed_emissivity default
        # NUC + emissivity_table NOT asked for uv_corona
        "",                                    # video_path default
        "",                                    # telemetry_path default
        "y",                                   # confirm-write
    )


# --------------------------------------------------------------------------- #
# run_wizard happy paths                                                       #
# --------------------------------------------------------------------------- #


def test_wizard_happy_path_thermal_cascade_writes_canonical_substation(tmp_path):
    repo = _make_repo(tmp_path)
    _write_customer_profile(repo, "acme-utility")

    result = run_wizard(
        repo_root=repo,
        customer_slug="acme-utility",
        prompt=_scripted_prompt(*_happy_thermal_script()),
    )
    assert result.written is True
    assert result.short_id == "acme-utility-acme-substation-2026-06-15"
    assert result.location_id == "acme-utility-acme-substation"
    assert result.site_toml_path.is_file()

    doc = tomllib.loads(
        result.site_toml_path.read_text(encoding="utf-8"),
    )
    # [site] block — capacity_mw forced to 0 for substations
    assert doc["site"]["capacity_mw"] == 0
    assert doc["site"]["short_id"] == result.short_id
    assert doc["site"]["location_id"] == result.location_id
    # [customer] block
    assert doc["customer"]["slug"] == "acme-utility"
    assert doc["customer"]["name"] == "Acme Utility Co"
    # [flight] block — minimal, no altitude/GSD/overlap
    assert doc["flight"]["date"] == "2026-06-15"
    assert doc["flight"]["aircraft"] == "FLIR T-865"
    assert "altitude_m_agl" not in doc["flight"]
    # [substation] block — the audit-dashboard tenant-isolation
    # gate keys on this
    assert doc["substation"]["tenant_id"] == "acme-utility"
    assert doc["substation"]["site_id"] == result.short_id
    assert doc["substation"]["modality"] == "thermal_radiometric"
    assert doc["substation"]["nerc_cip_classification"] == "BCSI"
    assert doc["substation"]["voltage_level_kv"] == 138.0


def test_wizard_writes_substation_sub_tables(tmp_path):
    repo = _make_repo(tmp_path)
    _write_customer_profile(repo, "acme-utility")
    result = run_wizard(
        repo_root=repo,
        customer_slug="acme-utility",
        prompt=_scripted_prompt(*_happy_thermal_script()),
    )
    doc = tomllib.loads(
        result.site_toml_path.read_text(encoding="utf-8"),
    )
    # All three required sub-tables present
    assert "ambient" in doc["substation"]
    assert "load_context" in doc["substation"]
    assert "calibration" in doc["substation"]
    # Per-modality sub-table for thermal_radiometric
    assert "thermal_radiometric" in doc["substation"]
    assert "uv_corona" not in doc["substation"]
    assert "visual_rgb" not in doc["substation"]


def test_wizard_thermal_calibration_includes_nuc_fields(tmp_path):
    """thermal_radiometric requires nuc_last_done_utc +
    assumed_emissivity_table_id; uv_corona / visual_rgb omit them."""
    repo = _make_repo(tmp_path)
    _write_customer_profile(repo, "acme-utility")
    result = run_wizard(
        repo_root=repo,
        customer_slug="acme-utility",
        prompt=_scripted_prompt(*_happy_thermal_script()),
    )
    doc = tomllib.loads(
        result.site_toml_path.read_text(encoding="utf-8"),
    )
    cal = doc["substation"]["calibration"]
    assert "nuc_last_done_utc" in cal
    assert "assumed_emissivity_table_id" in cal
    assert cal["nuc_last_done_utc"] == "2026-06-15T08:00:00Z"


def test_uv_corona_projection_still_writes_video_path():
    """uv_corona requires video_path + telemetry_path; no image_paths; no NUC
    fields on calibration.

    ⚠️ REWRITTEN 2026-09-09. This used to drive `run_wizard` with a scripted
    operator typing "uv_corona" — and the wizard no longer OFFERS that choice,
    because the modality has no decoder: `uv_corona._decode_uv` raises
    `NotImplementedError` on the first file, so a flight flown for it produces
    nothing.

    ⛔ THE SCHEMA STILL SUPPORTS IT AND THAT MUST STAY TESTED. Gating the
    PROMPT is not the same as removing the modality: `site.toml` may legally
    name `uv_corona`, hand-authored configs and fixtures do, and
    `_project_to_toml` has to keep laying it out correctly. So this now
    exercises the projection directly, which is the layer the assertions were
    always really about.
    """
    from tnv.wizard.substation import SubstationAnswers, _project_to_toml

    doc = _project_to_toml(SubstationAnswers(
        site_name="Bay 4", customer_slug="acme-utility",
        flight_date="2026-06-20", modality="uv_corona",
        nerc_cip_classification="public",
        video_path="raw/uv/pass1.mp4",
        telemetry_path="raw/telemetry/flight.csv",
        short_id="acme-utility-bay-4-2026-06-20",
        location_id="acme-utility-bay-4",
    ))
    assert doc["substation"]["modality"] == "uv_corona"
    assert "uv_corona" in doc["substation"]
    assert "video_path" in doc["substation"]["uv_corona"]
    assert "telemetry_path" in doc["substation"]["uv_corona"]
    assert "image_paths" not in doc["substation"]["uv_corona"]
    # Calibration block omits the thermal-only NUC fields.
    cal = doc["substation"]["calibration"]
    assert "nuc_last_done_utc" not in cal
    assert "assumed_emissivity_table_id" not in cal


def test_wizard_ad_hoc_uses_ad_hoc_tenant_sentinel(tmp_path):
    """Ad-hoc substation sites get the _ad_hoc tenant_id sentinel
    so the audit-dashboard's single-tenant queries don't silently
    sweep them up."""
    repo = _make_repo(tmp_path)
    result = run_wizard(
        repo_root=repo,
        customer_name="Prospect Utility",
        prompt=_scripted_prompt(*_happy_thermal_script()),
    )
    assert result.written is True
    doc = tomllib.loads(
        result.site_toml_path.read_text(encoding="utf-8"),
    )
    assert doc["customer"]["slug"] == ""
    assert doc["substation"]["tenant_id"] == "_ad_hoc"


# --------------------------------------------------------------------------- #
# NERC CIP safety prompt                                                       #
# --------------------------------------------------------------------------- #


def test_wizard_rejects_invalid_nerc_cip_input(tmp_path, capsys):
    """ask_exact loops on invalid input until the operator types a
    valid four-letter classification. Drift-guard for the safety
    gate."""
    repo = _make_repo(tmp_path)
    _write_customer_profile(repo, "acme-utility")
    script = list(_happy_thermal_script())
    # NERC CIP is the 11th script position (0-indexed); replace
    # 'BCSI' with two invalids + a valid.
    nerc_idx = script.index("BCSI")
    script[nerc_idx:nerc_idx + 1] = ["PUBLIC", "wrong", "public"]
    result = run_wizard(
        repo_root=repo,
        customer_slug="acme-utility",
        prompt=_scripted_prompt(*script),
    )
    assert result.written is True
    doc = tomllib.loads(
        result.site_toml_path.read_text(encoding="utf-8"),
    )
    assert doc["substation"]["nerc_cip_classification"] == "public"


def test_wizard_accepts_all_four_nerc_cip_values(tmp_path):
    """Each of the four valid classifications round-trips through
    the wizard + lands in site.toml unchanged."""
    repo = _make_repo(tmp_path)
    for value in NERC_CIP_CLASSIFICATIONS:
        slug = f"customer-{value.lower()}"
        _write_customer_profile(repo, slug)
        script = list(_happy_thermal_script(nerc_cip=value))
        # Use a unique site name per iteration so short_ids don't
        # collide.
        script[0] = f"Acme Substation {value}"
        result = run_wizard(
            repo_root=repo,
            customer_slug=slug,
            prompt=_scripted_prompt(*script),
        )
        assert result.written is True, f"failed on {value}"
        doc = tomllib.loads(
            result.site_toml_path.read_text(encoding="utf-8"),
        )
        assert doc["substation"]["nerc_cip_classification"] == value


def test_customer_nerc_default_loads_but_still_requires_typing(tmp_path):
    """Q2 of arc memo: customer.toml's nerc_cip_default surfaces
    in the prompt context but is NOT an Enter-to-accept default.
    The wizard's strict ask_exact behaviour catches this."""
    repo = _make_repo(tmp_path)
    _write_customer_profile(
        repo, "utility-co", nerc_cip_default="BCSI",
    )
    # Operator types 'public' explicitly — overrides the
    # customer.toml default + makes the override auditable.
    script = list(_happy_thermal_script(nerc_cip="public"))
    result = run_wizard(
        repo_root=repo,
        customer_slug="utility-co",
        prompt=_scripted_prompt(*script),
    )
    assert result.written is True
    doc = tomllib.loads(
        result.site_toml_path.read_text(encoding="utf-8"),
    )
    assert doc["substation"]["nerc_cip_classification"] == "public"


def test_customer_nerc_default_invalid_value_logs_warning(tmp_path, caplog):
    """Invalid value in customer.toml logs a warning + the wizard
    ignores it (falls back to the safety prompt with no
    customer-context line)."""
    import logging
    repo = _make_repo(tmp_path)
    _write_customer_profile(
        repo, "utility-co", nerc_cip_default="not-a-valid-class",
    )
    with caplog.at_level(logging.WARNING):
        result = run_wizard(
            repo_root=repo,
            customer_slug="utility-co",
            prompt=_scripted_prompt(*_happy_thermal_script()),
        )
    assert result.written is True
    assert any(
        "nerc_cip_default" in r.message for r in caplog.records
    )


# --------------------------------------------------------------------------- #
# Collision + confirm-decline + legacy paths                                   #
# --------------------------------------------------------------------------- #


def test_wizard_short_id_collision_refuses(tmp_path):
    repo = _make_repo(tmp_path)
    _write_customer_profile(repo, "acme-utility")
    existing = (
        repo / "sites" / "acme-utility-acme-substation-2026-06-15"
    )
    existing.mkdir(parents=True)
    (existing / "marker.txt").write_text("real site", encoding="utf-8")

    result = run_wizard(
        repo_root=repo,
        customer_slug="acme-utility",
        prompt=_scripted_prompt(*_happy_thermal_script()),
    )
    assert result.written is False
    assert result.aborted_reason.startswith("short_id_collision")
    assert (existing / "marker.txt").is_file()


def test_wizard_confirm_decline_aborts_cleanly(tmp_path):
    repo = _make_repo(tmp_path)
    _write_customer_profile(repo, "acme-utility")
    script = list(_happy_thermal_script())
    script[-1] = "n"
    result = run_wizard(
        repo_root=repo,
        customer_slug="acme-utility",
        prompt=_scripted_prompt(*script),
    )
    assert result.written is False
    assert result.aborted_reason == "confirm_declined"
    assert not (
        repo / "sites" / "acme-utility-acme-substation-2026-06-15"
    ).exists()


def test_wizard_legacy_fixture_seeds_bypass_block(tmp_path):
    repo = _make_repo(tmp_path)
    _write_customer_profile(repo, "acme-utility")
    result = run_wizard(
        repo_root=repo,
        customer_slug="acme-utility",
        legacy_fixture=True,
        prompt=_scripted_prompt(
            *_happy_thermal_script(legacy_fixture=True),
        ),
    )
    assert result.written is True
    doc = tomllib.loads(
        result.site_toml_path.read_text(encoding="utf-8"),
    )
    assert doc["pre_flight_gate"]["bypass"] is True
    assert "PR #105" in doc["pre_flight_gate"]["bypass_reason"]


def test_wizard_fresh_site_seeds_empty_preflight_gate(tmp_path):
    repo = _make_repo(tmp_path)
    _write_customer_profile(repo, "acme-utility")
    result = run_wizard(
        repo_root=repo,
        customer_slug="acme-utility",
        prompt=_scripted_prompt(*_happy_thermal_script()),
    )
    doc = tomllib.loads(
        result.site_toml_path.read_text(encoding="utf-8"),
    )
    assert doc["pre_flight_gate"]["checklist_completed"] is False
    assert "bypass" not in doc["pre_flight_gate"]


# --------------------------------------------------------------------------- #
# Subdirs + missing profile + audit emit                                       #
# --------------------------------------------------------------------------- #


def test_wizard_creates_canonical_substation_subdirs(tmp_path):
    repo = _make_repo(tmp_path)
    _write_customer_profile(repo, "acme-utility")
    result = run_wizard(
        repo_root=repo,
        customer_slug="acme-utility",
        prompt=_scripted_prompt(*_happy_thermal_script()),
    )
    expected = {
        "raw/thermal", "raw/telemetry", "terra-project",
        "analysis", "deliverable", "logs",
    }
    assert set(result.subdirs_created) == expected
    for sub in expected:
        assert (result.site_dir / sub).is_dir()


def test_wizard_missing_customer_profile_raises(tmp_path):
    repo = _make_repo(tmp_path)
    with pytest.raises(FileNotFoundError, match="customer profile not found"):
        run_wizard(
            repo_root=repo,
            customer_slug="nonexistent",
            prompt=_scripted_prompt(*_happy_thermal_script()),
        )


def test_wizard_emits_audit_event_with_substation_kind(tmp_path):
    """wizard_kind="substation" reserved in the preflight arc's
    KNOWN_EVENT_TYPES list — no schema update needed."""
    repo = _make_repo(tmp_path)
    _write_customer_profile(repo, "acme-utility")
    captured: list[dict] = []

    def _capture_emit(**kwargs):
        captured.append(kwargs)

    result = run_wizard(
        repo_root=repo,
        customer_slug="acme-utility",
        prompt=_scripted_prompt(*_happy_thermal_script()),
        audit_emit=_capture_emit,
    )
    assert result.written is True
    assert len(captured) == 1
    assert captured[0]["event_type"] == "operator.wizard_completed"
    assert captured[0]["domain"] == "substation"
    assert captured[0]["details"]["wizard_kind"] == "substation"
    assert captured[0]["details"]["modality"] == "thermal_radiometric"
    assert captured[0]["details"]["nerc_cip_classification"] == "BCSI"
    assert captured[0]["tenant_id"] == "acme-utility"


# --------------------------------------------------------------------------- #
# CLI surface                                                                  #
# --------------------------------------------------------------------------- #


def test_cli_requires_customer_slug_or_name(tmp_path, capsys):
    repo = _make_repo(tmp_path)
    rc = cli(["substation", "--repo-root", str(repo)])
    assert rc == 2
    err = capsys.readouterr().err
    assert "--customer-slug" in err
    assert "--customer-name" in err


def test_cli_rejects_nonexistent_repo_root(tmp_path, capsys):
    bogus = tmp_path / "missing"
    rc = cli([
        "substation", "--repo-root", str(bogus),
        "--customer-name", "Prospect Utility",
    ])
    assert rc == 2
    assert "repo-root is not a directory" in capsys.readouterr().err
