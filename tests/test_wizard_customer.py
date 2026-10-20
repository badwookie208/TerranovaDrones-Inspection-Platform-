"""Tests for ``tnv.wizard.customer`` (PR α of the operator-wizard
customer-arc).

Covers:
- customer_defaults constants + the PROMPT_CONTEXT / TRANSCRIPT_SECTIONS
  drift guards.
- :func:`tnv.wizard.customer.run_wizard` end-to-end:
  - Happy path: auto-derived slug accepted; customer.toml + transcript
    written; subdirs created.
  - Slug-override at confirm (Q1 two-step).
  - Slug confirm-cancel path.
  - Confirm-decline path.
  - Existing customer dir refused (Q3 — no clobber).
  - --force flag is ineffective per Q3.
  - --slug-override bypasses the confirm + accepts valid slugs.
  - --slug-override rejects invalid slugs.
  - Missing customer template → FileNotFoundError.
  - Empty / invalid customer_name → ValueError on derivation.
- TOML projection:
  - All 14 blocks present + correctly populated.
  - report_preferences.formats split as a list.
  - additional_standards split as a list.
  - [substation_defaults] only present when nerc_cip_default is set.
  - Invalid nerc_cip_default falls back to '' + skips the block.
- Transcript projection (Q2):
  - One section per intake-form section, Q/A table.
  - Paper-only callout rows surface for relevant sections.
  - Boolean values render as 'yes'/'no'; empty strings as '_(blank)_'.
- Audit emit:
  - wizard_kind=customer, domain=platform, payload shape.
- CLI surface validation.
"""
from __future__ import annotations

import logging
import shutil
import tomllib
from pathlib import Path

import pytest

from tnv.wizard.cli import cli
from tnv.wizard.customer import (
    CustomerAnswers,
    CustomerWizardResult,
    _project_to_toml,
    _project_to_transcript,
    run_wizard,
)
from tnv.wizard.customer_defaults import (
    DEFAULTS,
    INSPECTION_CADENCES,
    NERC_CIP_CLASSIFICATIONS,
    PAPER_ONLY_FIELDS,
    PROMPT_CONTEXT,
    SLUG_PATTERN,
    TRANSCRIPT_SECTIONS,
)


# --------------------------------------------------------------------------- #
# customer_defaults constants + drift guards                                   #
# --------------------------------------------------------------------------- #


def test_inspection_cadences_match_customer_toml_template():
    """Drift-guard against customers/_template/customer.toml's
    documented cadence options. Adding a cadence to the schema must
    update INSPECTION_CADENCES so the wizard's enum prompt offers
    the new choice."""
    assert set(INSPECTION_CADENCES) == {
        "annual", "semi-annual", "quarterly", "ad-hoc",
    }


def test_nerc_cip_classifications_match_substation_orchestrator():
    """Same enum as tnv.substation._VALID_NERC_CIP_CLASSIFICATIONS.
    customer.toml's [substation_defaults].nerc_cip_default has to
    pass the substation wizard's validation when surfaced."""
    from tnv.substation import _VALID_NERC_CIP_CLASSIFICATIONS
    assert set(NERC_CIP_CLASSIFICATIONS) == _VALID_NERC_CIP_CLASSIFICATIONS


def test_prompt_context_covers_every_customer_answers_field():
    """Drift-guard: every CustomerAnswers field that maps to a TOML
    write should have an entry in PROMPT_CONTEXT so the wizard's
    inline framing surfaces correctly. A handful of identity fields
    (slug, date_onboarded) are derived not asked + are exempt."""
    derived_fields = {"slug", "date_onboarded"}
    answer_fields = set(CustomerAnswers.__dataclass_fields__) - derived_fields
    missing = answer_fields - set(PROMPT_CONTEXT)
    assert not missing, (
        f"PROMPT_CONTEXT missing entries for: {sorted(missing)}"
    )


def test_transcript_sections_cover_every_asked_field():
    """Every PROMPT_CONTEXT field should also appear in the
    transcript so reviewers can see the answer. Drift-guard against
    adding a field + forgetting to thread it through."""
    transcript_keys: set[str] = set()
    for _section, keys in TRANSCRIPT_SECTIONS:
        transcript_keys.update(keys)
    missing = set(PROMPT_CONTEXT) - transcript_keys
    assert not missing, (
        f"TRANSCRIPT_SECTIONS missing entries for: {sorted(missing)}"
    )


def test_slug_pattern_matches_ps1_validation():
    """PS1 validates `^[a-z0-9-]+$`. The wizard inherits the same
    pattern so slugs produced by either tool round-trip cleanly."""
    assert SLUG_PATTERN == r"^[a-z0-9-]+$"


# --------------------------------------------------------------------------- #
# Fixtures + helpers                                                           #
# --------------------------------------------------------------------------- #


def _make_repo(tmp_path: Path) -> Path:
    """Build a minimal repo layout with customers/_template/ copied
    from the live template (so the wizard's shutil.copytree finds a
    real template structure)."""
    (tmp_path / "customers").mkdir()
    real_template = (
        Path(__file__).resolve().parent.parent / "customers" / "_template"
    )
    shutil.copytree(
        real_template, tmp_path / "customers" / "_template",
    )
    return tmp_path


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


def _happy_path_script(
    *,
    slug_response: str = "",  # blank = accept derived slug
    confirm_decline: bool = False,
) -> tuple[str, ...]:
    """Default happy-path responses — accept every default."""
    # Slug confirm (two-step). Empty = accept derived.
    slug_responses: tuple[str, ...]
    if slug_response == "cancel":
        slug_responses = ("c",)
    elif slug_response:
        slug_responses = ("n", slug_response)
    else:
        slug_responses = ("",)

    # Sections 1-10: accept every default.
    section_defaults = (
        # §1 Identity (5 prompts: legal_name accept, trade_name,
        # naics, master_agreement, nda_on_file)
        "",   # legal_name (defaults to customer_name)
        "",   # trade_name
        "",   # naics (defaults to 221114)
        "",   # master_agreement
        "",   # nda_on_file (defaults to n)
        # §2 primary (4)
        "",   # primary_name
        "",   # primary_title
        "",   # primary_email
        "",   # primary_phone
        # §2 technical (4)
        "",
        "",
        "",
        "",
        # §2 billing (7)
        "",   # billing_name
        "",   # billing_email
        "",   # billing_phone
        "",   # billing_address
        "",   # ap_email
        "",   # po_required (n default)
        "",   # payment_terms (Net 30 default)
        # §3 (5)
        "",   # total_sites (0)
        "",   # total_capacity_mw (0.0)
        "",   # recurring_inspections (n)
        "",   # inspection_cadence (annual)
        "",   # storm_response_oncall (n)
        # §4 (8)
        "",   # module_technology
        "405",   # module_w_dc — REQUIRED, no default to accept
        "",   # mounting
        "",   # dc_architecture
        "",   # module_level_monitoring
        "",   # mlpe_vendor
        "",   # scada_platform
        "",   # string_addressing_convention
        # §5 (4)
        "",   # tariff_usd_per_kwh
        "",   # specific_yield
        "",   # performance_ratio
        "",   # currency
        # §6 (13)
        "",   # logo_path
        "",   # co_brand_on_cover (y)
        "",   # report_color_accent
        "",   # custom_footer_text
        "",   # report_formats
        "",   # include_executive_summary (y)
        "",   # include_compliance_section (y)
        "",   # include_methodology_section (y)
        "",   # include_per_inverter_heatmap (y)
        "",   # anonymize_for_marketing (n)
        "",   # custom_sections
        "",   # naming_convention
        "",   # override_iec_defaults (n)
        # §7 (6)
        "",   # delivery_method
        "",   # secure_link_ttl_days
        "",   # customer_s3_bucket
        "",   # customer_s3_path
        "",   # delivery_sla_hours
        "",   # weekend_delivery_ok (n)
        # §8 (7)
        "",   # site_access_notes
        "",   # preflight_notification_to
        "",   # notification_lead_time_h
        "",   # airspace_coordination
        "",   # loto_required (n)
        "",   # insurance_certificate_required (y)
        "",   # additional_insured
        # §9 (7)
        "",   # require_iec_62446_3 (y)
        "",   # require_iea_pvps_t13_10 (y)
        "",   # additional_standards
        "",   # jurisdiction
        "",   # data_residency_required
        "",   # retention_period_years
        "",   # nerc_cip_default (blank — skip the block)
        # §10 (3)
        "",   # onboarding_summary
        "",   # known_pain_points
        "",   # buying_decision_driver
    )

    confirm = ("n",) if confirm_decline else ("y",)
    return slug_responses + section_defaults + confirm


# --------------------------------------------------------------------------- #
# run_wizard happy path                                                        #
# --------------------------------------------------------------------------- #


def test_wizard_happy_path_writes_customer_toml_and_transcript(tmp_path):
    repo = _make_repo(tmp_path)
    result = run_wizard(
        repo_root=repo,
        customer_name="Acme Energy Holdings",
        prompt=_scripted_prompt(*_happy_path_script()),
    )
    assert result.written is True
    assert result.slug == "acme-energy-holdings"
    assert result.customer_toml_path.is_file()
    assert result.transcript_path.is_file()
    assert result.transcript_path.name.startswith("onboarding-transcript-")

    doc = tomllib.loads(
        result.customer_toml_path.read_text(encoding="utf-8"),
    )
    assert doc["identity"]["legal_name"] == "Acme Energy Holdings"
    assert doc["identity"]["slug"] == "acme-energy-holdings"
    assert doc["identity"]["naics"] == "221114"
    assert doc["contacts"]["billing"]["payment_terms"] == "Net 30"
    assert doc["portfolio"]["inspection_cadence"] == "annual"
    assert doc["technical_defaults"]["module_w_dc"] == 405.0
    assert doc["economics_defaults"]["tariff_usd_per_kwh"] == 0.052
    assert doc["delivery"]["method"] == "secure-link"
    assert doc["compliance"]["jurisdiction"] == "USA"
    # No [substation_defaults] when nerc_cip_default is blank.
    assert "substation_defaults" not in doc


def test_wizard_creates_notes_and_contracts_subdirs(tmp_path):
    repo = _make_repo(tmp_path)
    result = run_wizard(
        repo_root=repo,
        customer_name="Acme",
        prompt=_scripted_prompt(*_happy_path_script()),
    )
    assert set(result.subdirs_created) == {"notes", "contracts"}
    assert (result.customer_dir / "notes").is_dir()
    assert (result.customer_dir / "contracts").is_dir()
    assert (result.customer_dir / "contracts" / ".gitignore").is_file()


def test_wizard_writes_report_formats_as_list(tmp_path):
    """[report_preferences].formats is a TOML array (the template
    declares it as one). The wizard splits the operator-typed
    csv into a list to match."""
    repo = _make_repo(tmp_path)
    result = run_wizard(
        repo_root=repo,
        customer_name="Acme",
        prompt=_scripted_prompt(*_happy_path_script()),
    )
    doc = tomllib.loads(
        result.customer_toml_path.read_text(encoding="utf-8"),
    )
    assert doc["report_preferences"]["formats"] == [
        "pdf", "kml", "geojson", "xlsx",
    ]


# --------------------------------------------------------------------------- #
# Q1 — slug-override two-step                                                  #
# --------------------------------------------------------------------------- #


def test_wizard_slug_override_at_confirm(tmp_path):
    repo = _make_repo(tmp_path)
    result = run_wizard(
        repo_root=repo,
        customer_name="Acme Energy Holdings",
        prompt=_scripted_prompt(*_happy_path_script(slug_response="acme")),
    )
    assert result.written is True
    assert result.slug == "acme"
    assert (repo / "customers" / "acme" / "customer.toml").is_file()


def test_wizard_slug_confirm_cancel_aborts(tmp_path):
    repo = _make_repo(tmp_path)
    result = run_wizard(
        repo_root=repo,
        customer_name="Acme",
        prompt=_scripted_prompt(*_happy_path_script(slug_response="cancel")),
    )
    assert result.written is False
    assert result.aborted_reason == "slug_confirm_cancelled"
    assert not (repo / "customers" / "acme").exists()


def test_wizard_slug_override_loops_on_invalid(tmp_path):
    """The two-step prompt re-asks when the operator types an
    invalid slug (chars outside [a-z0-9-])."""
    repo = _make_repo(tmp_path)
    # First override attempt has underscore → invalid → loop back
    # to the Accept? prompt. Second time accept the derived slug.
    script = (
        "n", "acme_wrong",  # first override attempt (underscore)
        "",                 # back to Accept? — accept derived
    ) + _happy_path_script()[1:]  # rest of the happy-path
    result = run_wizard(
        repo_root=repo,
        customer_name="Acme",
        prompt=_scripted_prompt(*script),
    )
    assert result.written is True
    assert result.slug == "acme"


# --------------------------------------------------------------------------- #
# Q3 — refuse-to-overwrite                                                     #
# --------------------------------------------------------------------------- #


def test_wizard_refuses_to_overwrite_existing_customer_dir(tmp_path):
    repo = _make_repo(tmp_path)
    existing = repo / "customers" / "acme"
    existing.mkdir()
    (existing / "marker.txt").write_text("real notes", encoding="utf-8")

    result = run_wizard(
        repo_root=repo,
        customer_name="Acme",
        prompt=_scripted_prompt(*_happy_path_script()),
    )
    assert result.written is False
    assert result.aborted_reason.startswith("customer_dir_exists")
    assert (existing / "marker.txt").read_text(encoding="utf-8") == "real notes"


def test_wizard_force_flag_ineffective_per_q3(tmp_path):
    """The --force flag is accepted for PS1 parity but the wizard
    refuses to overwrite regardless. Q3 of PR α: 'archive manually
    first'."""
    repo = _make_repo(tmp_path)
    existing = repo / "customers" / "acme"
    existing.mkdir()

    result = run_wizard(
        repo_root=repo,
        customer_name="Acme",
        force=True,
        prompt=_scripted_prompt(*_happy_path_script()),
    )
    assert result.written is False
    assert "intentionally ineffective" in result.aborted_reason


# --------------------------------------------------------------------------- #
# --slug-override bypass                                                       #
# --------------------------------------------------------------------------- #


def test_wizard_slug_override_param_bypasses_confirm(tmp_path):
    repo = _make_repo(tmp_path)
    # No slug-confirm prompts in the script — operator passed
    # --slug-override directly.
    script = _happy_path_script()[1:]  # drop the slug-confirm step
    result = run_wizard(
        repo_root=repo,
        customer_name="Acme Energy",
        slug_override="acme",
        prompt=_scripted_prompt(*script),
    )
    assert result.written is True
    assert result.slug == "acme"


def test_wizard_slug_override_rejects_invalid_slug(tmp_path):
    repo = _make_repo(tmp_path)
    with pytest.raises(ValueError, match="must match"):
        run_wizard(
            repo_root=repo,
            customer_name="Acme",
            slug_override="ACME_WRONG",
            prompt=_scripted_prompt(),
        )


# --------------------------------------------------------------------------- #
# Error paths                                                                  #
# --------------------------------------------------------------------------- #


def test_wizard_missing_template_dir_raises(tmp_path):
    """No customers/_template/ → FileNotFoundError. The wizard
    can't scaffold without the template to copy from."""
    (tmp_path / "customers").mkdir()
    with pytest.raises(FileNotFoundError, match="customer template not found"):
        run_wizard(
            repo_root=tmp_path,
            customer_name="Acme",
            prompt=_scripted_prompt(),
        )


def test_wizard_unslugifiable_customer_name_raises(tmp_path):
    repo = _make_repo(tmp_path)
    with pytest.raises(ValueError, match="could not derive a valid slug"):
        run_wizard(
            repo_root=repo,
            customer_name="!!!",
            prompt=_scripted_prompt(),
        )


def test_wizard_confirm_decline_aborts(tmp_path):
    repo = _make_repo(tmp_path)
    result = run_wizard(
        repo_root=repo,
        customer_name="Acme",
        prompt=_scripted_prompt(*_happy_path_script(confirm_decline=True)),
    )
    assert result.written is False
    assert result.aborted_reason == "confirm_declined"
    # No customer dir created.
    assert not (repo / "customers" / "acme").exists()


# --------------------------------------------------------------------------- #
# _project_to_toml unit tests                                                  #
# --------------------------------------------------------------------------- #


def test_project_to_toml_writes_all_14_blocks_when_no_substation():
    answers = CustomerAnswers(
        legal_name="Acme", slug="acme", date_onboarded="2026-06-08",
    )
    doc = _project_to_toml(answers)
    expected_blocks = {
        "identity", "contacts", "portfolio", "technical_defaults",
        "economics_defaults", "branding", "report_preferences",
        "severity_thresholds", "delivery", "operations",
        "compliance", "notes",
    }
    assert expected_blocks.issubset(doc.keys())
    # [substation_defaults] only when nerc_cip_default is set.
    assert "substation_defaults" not in doc


def test_project_to_toml_writes_substation_defaults_when_set():
    answers = CustomerAnswers(
        legal_name="Utility Co", slug="utility", nerc_cip_default="BCSI",
    )
    doc = _project_to_toml(answers)
    assert doc["substation_defaults"]["nerc_cip_default"] == "BCSI"


def test_project_to_toml_writes_g4_substation_subfields_when_set():
    """G4 (#189): the three new optional sub-fields land in
    [substation_defaults] only when both nerc_cip_default is set
    AND the sub-field itself is non-blank."""
    answers = CustomerAnswers(
        legal_name="Utility Co", slug="utility",
        nerc_cip_default="BCSI",
        bay_id_convention="Bay {bay:02d} / {voltage}kV",
        voltage_levels_kv="69, 138, 230, 345",
        neta_inspection_class="MTS",
    )
    doc = _project_to_toml(answers)
    block = doc["substation_defaults"]
    assert block["nerc_cip_default"] == "BCSI"
    assert block["bay_id_convention"] == "Bay {bay:02d} / {voltage}kV"
    assert block["voltage_levels_kv"] == [69, 138, 230, 345]
    assert block["neta_inspection_class"] == "MTS"


def test_project_to_toml_g4_subfields_skipped_when_blank():
    """G4 sub-fields are individually optional: nerc_cip_default
    being set doesn't force the other three to be written."""
    answers = CustomerAnswers(
        legal_name="Utility Co", slug="utility",
        nerc_cip_default="public",
        # bay_id_convention / voltage_levels_kv / neta_inspection_class
        # left at defaults (blank strings)
    )
    doc = _project_to_toml(answers)
    block = doc["substation_defaults"]
    assert block == {"nerc_cip_default": "public"}


def test_project_to_toml_g4_voltage_levels_drops_unparseable_entries():
    """Voltages CSV with non-numeric entries → silently drop the bad
    ones (operator can re-run if they typo'd); valid ints land in
    the TOML list."""
    answers = CustomerAnswers(
        legal_name="Utility Co", slug="utility",
        nerc_cip_default="BCSI",
        voltage_levels_kv="69, oops, 138, , 345",
    )
    doc = _project_to_toml(answers)
    assert doc["substation_defaults"]["voltage_levels_kv"] == [69, 138, 345]


def test_project_to_toml_g4_no_substation_block_when_nerc_cip_blank():
    """G4 sub-fields are gated by nerc_cip_default — if it's blank
    the whole block is skipped even when the sub-fields are set
    (defensive: operator clearing NERC CIP shouldn't leave orphan
    bay/voltage/NETA values in the TOML)."""
    answers = CustomerAnswers(
        legal_name="Acme", slug="acme",
        nerc_cip_default="",
        bay_id_convention="Bay 4",  # ignored
        voltage_levels_kv="138",  # ignored
        neta_inspection_class="MTS",  # ignored
    )
    doc = _project_to_toml(answers)
    assert "substation_defaults" not in doc


def test_project_to_toml_split_csv_for_array_fields():
    answers = CustomerAnswers(
        legal_name="Acme",
        report_formats="pdf, csv,xlsx ,kml",
        additional_standards="UL 1703,  NEC 690",
        custom_sections="",
    )
    doc = _project_to_toml(answers)
    assert doc["report_preferences"]["formats"] == ["pdf", "csv", "xlsx", "kml"]
    assert doc["compliance"]["additional_standards"] == ["UL 1703", "NEC 690"]
    # Empty string → empty list (TOML array with no entries).
    assert doc["report_preferences"]["custom_sections"] == []


# --------------------------------------------------------------------------- #
# _project_to_transcript unit tests (Q2 — form-section Q/A tables)             #
# --------------------------------------------------------------------------- #


def test_transcript_carries_header_and_metadata():
    answers = CustomerAnswers(legal_name="Acme Energy", slug="acme")
    transcript = _project_to_transcript(answers, "acme")
    assert "# Customer onboarding transcript — Acme Energy" in transcript
    assert "Customer slug**: `acme`" in transcript
    assert "Counterpart paper form" in transcript


def test_transcript_has_section_per_intake_form_section():
    answers = CustomerAnswers(legal_name="Acme", slug="acme")
    transcript = _project_to_transcript(answers, "acme")
    for section_title, _ in TRANSCRIPT_SECTIONS:
        assert f"## §{section_title}" in transcript
    # §11 sign-off always paper-only.
    assert "## §11. Sign-off" in transcript


def test_transcript_renders_booleans_as_yes_no():
    answers = CustomerAnswers(
        legal_name="Acme", slug="acme",
        nda_on_file=True, po_required=False,
    )
    transcript = _project_to_transcript(answers, "acme")
    assert "| yes |" in transcript
    assert "| no |" in transcript


def test_transcript_marks_empty_strings_blank():
    answers = CustomerAnswers(legal_name="Acme", slug="acme")
    transcript = _project_to_transcript(answers, "acme")
    assert "_(blank)_" in transcript


def test_transcript_carries_paper_only_callouts():
    answers = CustomerAnswers(legal_name="Acme", slug="acme")
    transcript = _project_to_transcript(answers, "acme")
    for section_number, paper_note in PAPER_ONLY_FIELDS.items():
        # Section 0 is intake meta — wizard never asks; transcript
        # doesn't have a §0 anchor.
        if section_number.startswith("0."):
            continue
        if section_number.startswith("11."):
            continue
        assert paper_note in transcript, (
            f"paper-only callout {paper_note!r} missing from transcript"
        )


# --------------------------------------------------------------------------- #
# Audit emit                                                                   #
# --------------------------------------------------------------------------- #


def test_wizard_emits_audit_event_with_customer_kind(tmp_path):
    """wizard_kind=customer reserved in the preflight arc's
    KNOWN_EVENT_TYPES narrative; no schema update required.
    domain=platform because customer creation is platform-level
    (no per-site context)."""
    repo = _make_repo(tmp_path)
    captured: list[dict] = []

    def _capture(**kwargs):
        captured.append(kwargs)

    result = run_wizard(
        repo_root=repo,
        customer_name="Acme Energy",
        prompt=_scripted_prompt(*_happy_path_script()),
        audit_emit=_capture,
    )
    assert result.written is True
    assert len(captured) == 1
    event = captured[0]
    assert event["event_type"] == "operator.wizard_completed"
    assert event["domain"] == "platform"
    assert event["details"]["wizard_kind"] == "customer"
    assert event["details"]["slug"] == "acme-energy"
    assert event["details"]["legal_name"] == "Acme Energy"
    assert event["tenant_id"] == "acme-energy"
    assert "transcript_path" in event["details"]


def test_wizard_nerc_cip_default_invalid_value_reprompts(tmp_path, capsys):
    """Operator types an invalid NERC CIP default → wizard re-prompts
    (consistent with the rest of the wizard's invalid-input handling)
    instead of silently warning + falling back. Updated 2026-06-15
    CLI Tier 3 polish: pre-polish, the silent fallback was inconsistent
    with the wizard's behavior for every other field. Now the wizard
    re-prompts until the operator types blank (skip) or a valid value
    verbatim."""
    repo = _make_repo(tmp_path)
    script = list(_happy_path_script())
    # Replace the §9 nerc_cip_default response with TWO answers:
    # first an invalid value (should re-prompt), then a blank (skip
    # the [substation_defaults] block).
    nerc_idx = -1 - 3 - 1  # confirm + §10 (3) + nerc_cip_default
    # Insert the invalid value before the blank; the blank already
    # at nerc_idx becomes the second answer the operator gives.
    script.insert(nerc_idx, "not-a-valid-class")

    result = run_wizard(
        repo_root=repo,
        customer_name="Acme",
        prompt=_scripted_prompt(*script),
    )
    captured = capsys.readouterr().out
    assert result.written is True
    doc = tomllib.loads(
        result.customer_toml_path.read_text(encoding="utf-8"),
    )
    # Final answer was blank → substation_defaults omitted.
    assert "substation_defaults" not in doc
    # Wizard surfaced the "invalid" re-prompt for the bad value.
    assert "invalid" in captured.lower()
    assert "not-a-valid-class" in captured


def test_wizard_nerc_cip_default_invalid_then_valid_writes_block(
    tmp_path,
):
    """Operator types an invalid NERC CIP default, then a valid one
    on retry → wizard accepts the retry + writes the
    [substation_defaults] block (CLI Tier 3 polish 2026-06-15).

    Updated G4 (#189): when nerc_cip_default is set to a valid value,
    the wizard now prompts for 3 more substation-block sub-fields
    (bay_id_convention / voltage_levels_kv / neta_inspection_class).
    The script supplies blanks for all three to skip those keys; the
    block still lands with just `nerc_cip_default` set."""
    repo = _make_repo(tmp_path)
    script = list(_happy_path_script())
    nerc_idx = -1 - 3 - 1
    # Replace the blank with TWO answers: invalid then BCSI; insert
    # 3 blanks AFTER BCSI for the G4 sub-fields (bay_id_convention,
    # voltage_levels_kv, neta_inspection_class).
    script[nerc_idx] = "BCSI"
    script.insert(nerc_idx, "bogus")
    # Inserts shift positions; nerc_idx is the new "BCSI" position.
    # The G4 sub-fields come immediately after it.
    bcsi_pos = script.index("BCSI")
    for blank in ("", "", ""):
        script.insert(bcsi_pos + 1, blank)
        bcsi_pos += 1  # keep inserting after the previous blank

    result = run_wizard(
        repo_root=repo,
        customer_name="Acme",
        prompt=_scripted_prompt(*script),
    )
    assert result.written is True
    doc = tomllib.loads(
        result.customer_toml_path.read_text(encoding="utf-8"),
    )
    assert doc["substation_defaults"]["nerc_cip_default"] == "BCSI"
    # G4 sub-fields blank → only the nerc_cip_default key in the block.
    assert doc["substation_defaults"] == {"nerc_cip_default": "BCSI"}


# --------------------------------------------------------------------------- #
# Stewardship-mode NAICS callout (PR α of stewardship arc)                     #
# --------------------------------------------------------------------------- #


def _happy_path_with_naics(naics: str) -> tuple[str, ...]:
    """Variant of _happy_path_script() that overrides the naics
    response. The naics field is the 3rd entry of section_defaults
    (§1 prompts in order: legal_name, trade_name, naics,
    master_agreement, nda_on_file)."""
    base = list(_happy_path_script())
    # base layout: 1 slug response + section_defaults (75 entries) + 1 confirm.
    # naics is at index 1 (slug) + 2 (legal_name, trade_name) = 3.
    base[3] = naics
    return tuple(base)


def test_wizard_naics_prompt_shows_stewardship_callout_for_oilgas(
    tmp_path, capsys,
):
    """Operator types an O&G NAICS (211120 = Crude Petroleum
    Extraction); wizard surfaces the inline info callout citing
    ADR-0025 + the operator docs landing page (PR β)."""
    repo = _make_repo(tmp_path)
    run_wizard(
        repo_root=repo,
        customer_name="Permian Producer LLC",
        prompt=_scripted_prompt(*_happy_path_with_naics("211120")),
    )
    out = capsys.readouterr().out
    assert "stewardship mode" in out
    assert "ADR-0025" in out
    assert "docs/operator/stewardship-mode.md" in out


def test_wizard_naics_prompt_shows_stewardship_callout_for_agriculture(
    tmp_path, capsys,
):
    """Operator types an agriculture NAICS (111110 = Soybean
    Farming); same callout fires."""
    repo = _make_repo(tmp_path)
    run_wizard(
        repo_root=repo,
        customer_name="Plains Farm Co",
        prompt=_scripted_prompt(*_happy_path_with_naics("111110")),
    )
    out = capsys.readouterr().out
    assert "stewardship mode" in out
    assert "ADR-0025" in out


def test_wizard_naics_prompt_silent_for_solar_default(
    tmp_path, capsys,
):
    """Default NAICS (221114 = Solar Electric Power Generation)
    is the wizard's hard-coded default for the solar focus
    modality. The callout must NOT fire."""
    repo = _make_repo(tmp_path)
    run_wizard(
        repo_root=repo,
        customer_name="Acme Solar",
        prompt=_scripted_prompt(*_happy_path_script()),
    )
    out = capsys.readouterr().out
    assert "stewardship mode" not in out


def test_wizard_naics_prompt_silent_for_substation_naics(
    tmp_path, capsys,
):
    """NAICS 221121 (Electric Bulk Power Transmission and Control)
    is the in-focus substation modality. Callout silent."""
    repo = _make_repo(tmp_path)
    run_wizard(
        repo_root=repo,
        customer_name="Grid Utility Co",
        prompt=_scripted_prompt(*_happy_path_with_naics("221121")),
    )
    out = capsys.readouterr().out
    assert "stewardship mode" not in out


def test_wizard_naics_callout_does_not_change_customer_toml(
    tmp_path, capsys,
):
    """The callout is print-only: writing a stewardship NAICS
    still lands the value verbatim in customer.toml. The wizard
    doesn't loop, block, or rewrite the NAICS."""
    repo = _make_repo(tmp_path)
    result = run_wizard(
        repo_root=repo,
        customer_name="Permian Producer LLC",
        prompt=_scripted_prompt(*_happy_path_with_naics("211120")),
    )
    assert result.written is True
    doc = tomllib.loads(
        result.customer_toml_path.read_text(encoding="utf-8"),
    )
    assert doc["identity"]["naics"] == "211120"


# --------------------------------------------------------------------------- #
# CLI surface                                                                  #
# --------------------------------------------------------------------------- #


def test_cli_requires_customer_name(tmp_path, capsys):
    """argparse rejects missing --customer-name with exit 2 (it's
    declared required=True)."""
    with pytest.raises(SystemExit) as exc_info:
        cli(["customer", "--repo-root", str(tmp_path)])
    assert exc_info.value.code == 2


def test_cli_rejects_blank_customer_name(tmp_path, capsys):
    repo = _make_repo(tmp_path)
    rc = cli([
        "customer", "--repo-root", str(repo),
        "--customer-name", "   ",
    ])
    assert rc == 2


def test_cli_rejects_nonexistent_repo_root(tmp_path, capsys):
    bogus = tmp_path / "missing"
    rc = cli([
        "customer", "--repo-root", str(bogus),
        "--customer-name", "Acme",
    ])
    assert rc == 2
    err = capsys.readouterr().err
    assert "repo-root is not a directory" in err


# --------------------------------------------------------------------------- #
# The module nameplate is required: no default anywhere                         #
# --------------------------------------------------------------------------- #

def test_the_nameplate_has_no_default_and_an_empty_answer_is_asked_again(tmp_path):
    """🔴 550 W sat behind Permian's 405 W modules. Every MW and $ figure
    multiplies by it, so there is nothing to accept with Enter: the wizard
    asks until a number is typed, and the template carries none."""
    from tnv.wizard.customer_defaults import DEFAULTS

    assert "module_w_dc" not in DEFAULTS
    script = list(_happy_path_script())
    i = script.index("405")
    script[i:i + 1] = ["", "", "405"]            # two empty answers, then the value
    repo = _make_repo(tmp_path)
    result = run_wizard(repo_root=repo, customer_name="Acme Energy Holdings",
                        prompt=_scripted_prompt(*script))
    assert result.written is True
    doc = tomllib.loads(result.customer_toml_path.read_text(encoding="utf-8"))
    assert doc["technical_defaults"]["module_w_dc"] == 405.0


def test_project_to_toml_omits_the_nameplate_rather_than_writing_a_default_or_zero():
    answers = CustomerAnswers(legal_name="Acme", slug="acme", date_onboarded="2026-06-08")
    assert "module_w_dc" not in _project_to_toml(answers)["technical_defaults"]
    answers = CustomerAnswers(legal_name="Acme", slug="acme", date_onboarded="2026-06-08",
                              module_w_dc=405.0)
    assert _project_to_toml(answers)["technical_defaults"]["module_w_dc"] == 405.0


def test_a_prompt_that_never_answers_the_nameplate_fails_loudly_instead_of_spinning(tmp_path):
    """A scripted prompt or a closed stdin answering "" forever: three asks,
    then an operator-facing error naming the field — never a hang, never
    an invented number."""
    from tnv.errors import OperatorFacingError
    from tnv.wizard._common import REQUIRED_ANSWER_ATTEMPTS

    script = list(_happy_path_script())
    i = script.index("405")
    asked: list[str] = []

    def _prompt(msg: str) -> str:
        asked.append(msg)
        if "module_w_dc" in msg:
            # Without the cap this would spin: fail the test instead of hanging.
            assert sum(1 for m in asked if "module_w_dc" in m) <= 10, "the wizard kept asking"
            return ""
        return script.pop(0) if script else ""
    del script[i]
    repo = _make_repo(tmp_path)
    with pytest.raises(OperatorFacingError) as exc:
        run_wizard(repo_root=repo, customer_name="Acme Energy Holdings", prompt=_prompt)
    assert "module_w_dc is required" in str(exc.value)
    assert sum(1 for m in asked if "module_w_dc" in m) == REQUIRED_ANSWER_ATTEMPTS == 3
    assert not (repo / "customers" / "acme-energy-holdings" / "customer.toml").exists()
