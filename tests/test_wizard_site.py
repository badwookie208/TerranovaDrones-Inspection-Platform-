"""Tests for ``tnv.wizard.site`` (PR α of the operator-wizard
site-arc).

Covers:
- :func:`tnv.wizard.site_defaults.derive_short_id` /
  ``derive_location_id`` / ``_slugify`` / ``defaults_for_aircraft``.
- :func:`tnv.wizard.site.run_wizard` end-to-end via a stdin-
  replacement ``prompt`` callable + a ``tmp_path``-rooted repo
  fixture:
  - Cascade-from-customer-profile happy path.
  - Ad-hoc (no customer slug) happy path.
  - short_id collision → refuse + unique-suffix suggestion (Q1).
  - Confirm-decline path → aborted_reason="confirm_declined".
  - Legacy-fixture posture seeds [pre_flight_gate].bypass=true.
  - source_type=rjpeg_frame writes the rjpeg sub-table (Q2).
  - source_type=validated_ortho writes the ortho sub-table (Q2).
  - Customer profile missing → FileNotFoundError.
  - [detect].tenant_id populated from customer slug (closes the
    audit-dashboard #116 correctness gap).
- CLI surface via ``tnv.wizard.cli.cli``:
  - --customer-slug + --customer-name validation.
  - --repo-root must exist.
  - --legacy-fixture flag end-to-end.
"""
from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from tnv.audit_log import emit as audit_emit
from tnv.wizard.cli import cli
from tnv.wizard.site import (
    CustomerCascade, SiteAnswers, SiteWizardResult, run_wizard,
)
from tnv.wizard.site_defaults import (
    AircraftDefaults, defaults_for_aircraft, derive_location_id,
    derive_mission_id, derive_short_id, known_aircraft, today_iso_date,
)


# --------------------------------------------------------------------------- #
# site_defaults pure helpers                                                   #
# --------------------------------------------------------------------------- #


def test_slugify_via_short_id_matches_ps1_convention():
    """PS1's slug logic at bin/tnv-new-site.ps1:106 lowercases +
    replaces non-alphanumeric runs with single hyphens + strips
    leading/trailing hyphens. The Python wizard has to match exactly
    so both surfaces land at the same directory."""
    assert derive_short_id(
        "acme-energy", "Permian Block 3", "2026-06-15",
    ) == "acme-energy-permian-block-3-2026-06-15"


def test_short_id_drops_customer_prefix_for_ad_hoc():
    assert derive_short_id(
        "", "Demo Site", "2026-06-07",
    ) == "demo-site-2026-06-07"


def test_short_id_handles_punctuation_in_site_name():
    assert derive_short_id(
        "acme", "Block 3 (north) — east-side", "2026-06-07",
    ) == "acme-block-3-north-east-side-2026-06-07"


def test_location_id_drops_flight_date_for_yoy_stability():
    """PR α of the YoY trend arc keys re-flight tracking on
    location_id; the field must NOT carry the flight date."""
    assert derive_location_id(
        "acme", "Permian Block 3",
    ) == "acme-permian-block-3"


def test_defaults_for_aircraft_lookup_case_insensitive():
    assert defaults_for_aircraft("m3t").altitude_m_agl == 40.0
    assert defaults_for_aircraft("M3T").altitude_m_agl == 40.0
    assert defaults_for_aircraft("h30t").altitude_m_agl == 60.0


def test_defaults_for_aircraft_unknown_returns_fallback():
    """Operators typing a camera the platform hasn't profiled yet
    get the M3T-ish fallback rather than a crash."""
    d = defaults_for_aircraft("FutureCam-X")
    assert d.altitude_m_agl == 40.0
    assert d.overlap == "80 / 80"


def test_defaults_for_aircraft_empty_returns_fallback():
    assert defaults_for_aircraft("").altitude_m_agl == 40.0


def test_known_aircraft_excludes_unknown_sentinel():
    """The hint list shown to the operator shouldn't include the
    `unknown` fallback key — operators shouldn't pick it explicitly."""
    assert "unknown" not in known_aircraft()
    assert "M3T" in known_aircraft()


def test_derive_mission_id_matches_existing_convention():
    """Existing sites use `<date>-am-01` for the first leg of a
    morning sortie. The wizard preserves that convention so the
    audit-dashboard's mission_id filtering Just Works."""
    assert derive_mission_id("2026-06-15") == "2026-06-15-am-01"


def test_today_iso_date_format_is_yyyy_mm_dd():
    """The wizard surfaces this as the --flight-date default; format
    has to match the PS1 + the existing site.toml convention."""
    assert len(today_iso_date()) == 10
    assert today_iso_date()[4] == "-" and today_iso_date()[7] == "-"


# --------------------------------------------------------------------------- #
# Fixtures + helpers                                                           #
# --------------------------------------------------------------------------- #


def _make_repo(tmp_path: Path) -> Path:
    """Build a minimal repo layout with sites/ + customers/."""
    (tmp_path / "sites").mkdir(parents=True, exist_ok=True)
    (tmp_path / "customers").mkdir(parents=True, exist_ok=True)
    return tmp_path


def _write_customer_profile(
    repo_root: Path, slug: str, *, legal_name: str = "Acme Energy",
) -> Path:
    customer_dir = repo_root / "customers" / slug
    customer_dir.mkdir(parents=True, exist_ok=True)
    (customer_dir / "customer.toml").write_text(
        f"""
[identity]
legal_name = "{legal_name}"
slug = "{slug}"

[technical_defaults]
module_w_dc = 600

[economics_defaults]
specific_yield_kwh_per_kw = 1900
tariff_usd_per_kwh = 0.055
performance_ratio = 0.85

[portfolio]
inspection_cadence = "annual"
""".strip() + "\n",
        encoding="utf-8",
    )
    return customer_dir


def _scripted_prompt(*lines: str):
    queue = list(lines)

    def _prompt(_text: str) -> str:
        if not queue:
            raise AssertionError(
                "wizard called prompt() more times than the script "
                f"provides; last asked: {_text!r}"
            )
        return queue.pop(0)
    return _prompt


def _happy_path_script(
    *,
    capacity_mw: str = "75",
    source_type: str = "validated_ortho",
    legacy_fixture: bool = False,
    module_w_dc: str = "",
) -> tuple[str, ...]:
    """Standard happy-path answers for a customer-profile cascade."""
    base = (
        "Permian Block 3",        # site name
        capacity_mw,              # capacity_mw
        "Permian Basin, TX",      # location
        "EPSG:32613",             # crs_local
        "2026-06-15",             # flight_date
        "J. Martinez",            # pilot
        "Part 107 + ITC II",      # pilot_credential
        "M3T",                    # aircraft
        "",                       # altitude (accept default)
        "",                       # GSD (accept default)
        "",                       # overlap (accept default)
        "",                       # photogrammetry (accept default)
        source_type,              # source_type
        "",                       # sensor_calibration_id (default)
        "",                       # calibration_date_utc (default)
        "",                       # ortho_path or frames_dir (default)
        module_w_dc,              # module_w_dc (cascade default; REQUIRED ad hoc)
        "",                       # specific_yield (cascade default)
        "",                       # tariff (cascade default)
        "",                       # PR (cascade default)
    )
    if legacy_fixture:
        base = base + ("",)  # bypass reason (default)
    return base + ("y",)        # confirm-write prompt


# --------------------------------------------------------------------------- #
# run_wizard end-to-end                                                        #
# --------------------------------------------------------------------------- #


def test_wizard_happy_path_cascade_writes_canonical_site_toml(tmp_path):
    repo = _make_repo(tmp_path)
    _write_customer_profile(repo, "acme-energy")

    result = run_wizard(
        repo_root=repo,
        customer_slug="acme-energy",
        prompt=_scripted_prompt(*_happy_path_script()),
        audit_emit=None,
    )
    assert result.written is True
    assert result.short_id == "acme-energy-permian-block-3-2026-06-15"
    assert result.location_id == "acme-energy-permian-block-3"
    assert result.site_toml_path.is_file()

    doc = tomllib.loads(
        result.site_toml_path.read_text(encoding="utf-8"),
    )
    # [site] block populated, identity fields written explicitly.
    assert doc["site"]["name"] == "Permian Block 3"
    assert doc["site"]["short_id"] == result.short_id
    assert doc["site"]["location_id"] == result.location_id
    assert doc["site"]["capacity_mw"] == 75.0
    # [customer] block cascaded from customer.toml.
    assert doc["customer"]["slug"] == "acme-energy"
    assert doc["customer"]["name"] == "Acme Energy"
    # [loss_model] block inherits from cascade.
    assert doc["loss_model"]["module_w_dc"] == 600.0
    assert doc["loss_model"]["specific_yield_kwh_per_kw"] == 1900.0
    assert doc["loss_model"]["tariff_usd_per_kwh"] == 0.055
    assert doc["loss_model"]["performance_ratio"] == 0.85


def test_wizard_writes_detect_block_with_customer_tenant_id(tmp_path):
    """The audit-dashboard arc's #116 correctness gap closes here:
    [detect].tenant_id has to match the customer slug so single-
    tenant queries find the site."""
    repo = _make_repo(tmp_path)
    _write_customer_profile(repo, "acme-energy")

    result = run_wizard(
        repo_root=repo,
        customer_slug="acme-energy",
        prompt=_scripted_prompt(*_happy_path_script()),
    )
    doc = tomllib.loads(
        result.site_toml_path.read_text(encoding="utf-8"),
    )
    assert doc["detect"]["tenant_id"] == "acme-energy"
    assert doc["detect"]["site_id"] == result.short_id
    assert doc["detect"]["source_type"] == "validated_ortho"
    assert doc["detect"]["mission_id"] == "2026-06-15-am-01"
    # Sub-table written for the chosen source_type.
    assert "validated_ortho" in doc["detect"]
    assert "rjpeg_frame" not in doc["detect"]


def test_wizard_ad_hoc_no_customer_slug_uses_ad_hoc_tenant(tmp_path):
    """Ad-hoc sites (no customer profile) still get a [detect]
    block; tenant_id falls back to the "_ad_hoc" sentinel so the
    audit-dashboard's single-tenant filter doesn't silently include
    them."""
    repo = _make_repo(tmp_path)

    result = run_wizard(
        repo_root=repo,
        customer_name="Prospect Co",
        prompt=_scripted_prompt(*_happy_path_script(module_w_dc="405")),
    )
    assert result.written is True
    assert result.short_id == "permian-block-3-2026-06-15"
    doc = tomllib.loads(
        result.site_toml_path.read_text(encoding="utf-8"),
    )
    assert doc["customer"]["slug"] == ""
    assert doc["customer"]["name"] == "Prospect Co"
    assert doc["detect"]["tenant_id"] == "_ad_hoc"


def test_wizard_short_id_collision_refuses(tmp_path):
    """Q1 resolution: refuse + suggest unique suffix. Lower risk
    than overwriting an existing site's analysis/ outputs."""
    repo = _make_repo(tmp_path)
    _write_customer_profile(repo, "acme-energy")
    # Pre-create the target site directory.
    existing = (
        repo / "sites" / "acme-energy-permian-block-3-2026-06-15"
    )
    existing.mkdir(parents=True)
    (existing / "marker.txt").write_text(
        "real site; do not clobber", encoding="utf-8",
    )

    result = run_wizard(
        repo_root=repo,
        customer_slug="acme-energy",
        prompt=_scripted_prompt(*_happy_path_script()),
    )
    assert result.written is False
    assert result.aborted_reason.startswith("short_id_collision")
    # Existing site directory is untouched.
    assert (existing / "marker.txt").is_file()


def test_wizard_confirm_decline_aborts_cleanly(tmp_path):
    """Operator answers 'n' at the final confirm prompt; nothing
    lands on disk."""
    repo = _make_repo(tmp_path)
    _write_customer_profile(repo, "acme-energy")

    script = list(_happy_path_script())
    script[-1] = "n"  # decline the confirm-write prompt
    result = run_wizard(
        repo_root=repo,
        customer_slug="acme-energy",
        prompt=_scripted_prompt(*script),
    )
    assert result.written is False
    assert result.aborted_reason == "confirm_declined"
    # No site directory created.
    assert not (
        repo / "sites" / "acme-energy-permian-block-3-2026-06-15"
    ).exists()


def test_wizard_legacy_fixture_seeds_bypass_block(tmp_path):
    repo = _make_repo(tmp_path)
    _write_customer_profile(repo, "acme-energy")

    result = run_wizard(
        repo_root=repo,
        customer_slug="acme-energy",
        legacy_fixture=True,
        prompt=_scripted_prompt(
            *_happy_path_script(legacy_fixture=True),
        ),
    )
    assert result.written is True
    doc = tomllib.loads(
        result.site_toml_path.read_text(encoding="utf-8"),
    )
    assert doc["pre_flight_gate"]["bypass"] is True
    assert "PR #105" in doc["pre_flight_gate"]["bypass_reason"]
    assert "checklist_completed" not in doc["pre_flight_gate"]


def test_wizard_fresh_site_seeds_empty_preflight_gate(tmp_path):
    """A non-legacy site seeds [pre_flight_gate] with
    checklist_completed=False so tnv.analyze's gate has a specific
    error to surface (the block exists; the value is False) rather
    than a generic 'no [pre_flight_gate] block' error."""
    repo = _make_repo(tmp_path)
    _write_customer_profile(repo, "acme-energy")
    result = run_wizard(
        repo_root=repo,
        customer_slug="acme-energy",
        prompt=_scripted_prompt(*_happy_path_script()),
    )
    doc = tomllib.loads(
        result.site_toml_path.read_text(encoding="utf-8"),
    )
    assert doc["pre_flight_gate"]["checklist_completed"] is False
    assert "bypass" not in doc["pre_flight_gate"]


def test_wizard_source_type_rjpeg_frame_writes_rjpeg_subtable(tmp_path):
    """Q2 resolution: operator asked at bootstrap; the wizard writes
    the matching [detect.rjpeg_frame] sub-table for the rjpeg path."""
    repo = _make_repo(tmp_path)
    _write_customer_profile(repo, "acme-energy")

    result = run_wizard(
        repo_root=repo,
        customer_slug="acme-energy",
        prompt=_scripted_prompt(
            *_happy_path_script(source_type="rjpeg_frame"),
        ),
    )
    doc = tomllib.loads(
        result.site_toml_path.read_text(encoding="utf-8"),
    )
    assert doc["detect"]["source_type"] == "rjpeg_frame"
    assert "rjpeg_frame" in doc["detect"]
    assert "validated_ortho" not in doc["detect"]
    assert doc["detect"]["rjpeg_frame"]["frames_dir"] == "raw/flight-photos"


def test_wizard_creates_canonical_subdirs(tmp_path):
    repo = _make_repo(tmp_path)
    _write_customer_profile(repo, "acme-energy")

    result = run_wizard(
        repo_root=repo,
        customer_slug="acme-energy",
        prompt=_scripted_prompt(*_happy_path_script()),
    )
    expected_subdirs = {
        "raw/flight-photos", "terra-project", "pix4d-project",
        "analysis", "analysis/anomaly-tiles", "deliverable", "logs",
    }
    assert set(result.subdirs_created) == expected_subdirs
    for sub in expected_subdirs:
        assert (result.site_dir / sub).is_dir()


def test_wizard_missing_customer_profile_raises_FileNotFoundError(tmp_path):
    repo = _make_repo(tmp_path)
    # No customer profile on disk.
    with pytest.raises(FileNotFoundError, match="customer profile not found"):
        run_wizard(
            repo_root=repo,
            customer_slug="nonexistent",
            prompt=_scripted_prompt(*_happy_path_script()),
        )


def test_wizard_emits_audit_event_on_success(tmp_path):
    """`wizard_kind=site` reserved in the preflight arc's KNOWN_EVENT_TYPES;
    no schema update needed. Best-effort emit posture matches preflight."""
    repo = _make_repo(tmp_path)
    _write_customer_profile(repo, "acme-energy")
    captured: list[dict] = []

    def _capture_emit(**kwargs):
        captured.append(kwargs)

    result = run_wizard(
        repo_root=repo,
        customer_slug="acme-energy",
        prompt=_scripted_prompt(*_happy_path_script()),
        audit_emit=_capture_emit,
    )
    assert result.written is True
    assert len(captured) == 1
    assert captured[0]["event_type"] == "operator.wizard_completed"
    assert captured[0]["details"]["wizard_kind"] == "site"
    assert captured[0]["details"]["short_id"] == result.short_id
    assert captured[0]["details"]["customer_slug"] == "acme-energy"
    assert captured[0]["details"]["legacy_fixture"] is False
    assert captured[0]["tenant_id"] == "acme-energy"


# --------------------------------------------------------------------------- #
# CLI surface                                                                  #
# --------------------------------------------------------------------------- #


def test_cli_requires_customer_slug_or_name(tmp_path, capsys):
    repo = _make_repo(tmp_path)
    rc = cli(["site", "--repo-root", str(repo)])
    assert rc == 2
    err = capsys.readouterr().err
    assert "--customer-slug" in err
    assert "--customer-name" in err


def test_cli_rejects_blank_customer_name(tmp_path, capsys):
    repo = _make_repo(tmp_path)
    rc = cli([
        "site", "--repo-root", str(repo), "--customer-name", "   ",
    ])
    assert rc == 2


def test_cli_rejects_nonexistent_repo_root(tmp_path, capsys):
    """--repo-root must be a real directory; argparse can't enforce
    this so the CLI does."""
    bogus = tmp_path / "does-not-exist"
    rc = cli([
        "site", "--repo-root", str(bogus),
        "--customer-name", "Prospect",
    ])
    assert rc == 2
    err = capsys.readouterr().err
    assert "repo-root is not a directory" in err


# --------------------------------------------------------------------------- #
# The module nameplate is required: inherited from a profile, else asked      #
# --------------------------------------------------------------------------- #

def test_an_ad_hoc_site_asks_for_the_nameplate_until_it_is_typed(tmp_path):
    """No profile, no default: an empty answer is asked again. 550 W used to
    be accepted with Enter and multiplied into every $ figure."""
    from tnv.wizard.site import _AD_HOC_DEFAULTS

    assert "module_w_dc" not in _AD_HOC_DEFAULTS
    script = list(_happy_path_script(module_w_dc="405"))
    i = script.index("405")
    script[i:i + 1] = ["", "", "405"]
    repo = _make_repo(tmp_path)
    result = run_wizard(repo_root=repo, customer_name="Prospect Co",
                        prompt=_scripted_prompt(*script))
    assert result.written is True
    doc = tomllib.loads(result.site_toml_path.read_text(encoding="utf-8"))
    assert doc["loss_model"]["module_w_dc"] == 405.0


@pytest.mark.parametrize("technical", ['[technical_defaults]\nmodule_w_dc = 0\n', ''])
def test_a_profile_without_a_nameplate_does_not_supply_one(tmp_path, technical):
    """A customer.toml that omits the field, or carries 0, inherits
    nothing for it: the site wizard asks."""
    repo = _make_repo(tmp_path)
    customer_dir = repo / "customers" / "bare"
    customer_dir.mkdir(parents=True)
    (customer_dir / "customer.toml").write_text(
        '[identity]\nlegal_name = "Bare"\nslug = "bare"\n' + technical, encoding="utf-8")
    script = list(_happy_path_script(module_w_dc="405"))
    i = script.index("405")
    script[i:i + 1] = ["", "405"]
    result = run_wizard(repo_root=repo, customer_slug="bare",
                        prompt=_scripted_prompt(*script))
    assert result.written is True
    doc = tomllib.loads(result.site_toml_path.read_text(encoding="utf-8"))
    assert doc["loss_model"]["module_w_dc"] == 405.0


def test_an_ad_hoc_prompt_that_never_answers_the_nameplate_fails_loudly(tmp_path):
    from tnv.errors import OperatorFacingError

    from tnv.wizard._common import REQUIRED_ANSWER_ATTEMPTS

    script = list(_happy_path_script(module_w_dc="405"))
    i = script.index("405")
    script[i:i + 1] = ["", "", ""]                   # three empty answers
    inner = _scripted_prompt(*script)
    asked: list[str] = []

    def _prompt(msg: str) -> str:
        asked.append(msg)
        return inner(msg)
    repo = _make_repo(tmp_path)
    with pytest.raises(OperatorFacingError) as exc:
        run_wizard(repo_root=repo, customer_name="Prospect Co", prompt=_prompt)
    assert "module nameplate (W DC) is required" in str(exc.value)
    assert sum(1 for m in asked if "module nameplate" in m) == REQUIRED_ANSWER_ATTEMPTS == 3


def test_the_banner_says_the_nameplate_will_be_asked_when_the_profile_has_none(tmp_path, capsys):
    repo = _make_repo(tmp_path)
    customer_dir = repo / "customers" / "bare"
    customer_dir.mkdir(parents=True)
    (customer_dir / "customer.toml").write_text('[identity]\nlegal_name = "Bare"\nslug = "bare"\n',
                                                encoding="utf-8")
    script = list(_happy_path_script(module_w_dc="405"))
    run_wizard(repo_root=repo, customer_slug="bare", prompt=_scripted_prompt(*script))
    out = capsys.readouterr().out
    assert "module_w_dc=(not set — will ask)" in out and "NoneW" not in out
