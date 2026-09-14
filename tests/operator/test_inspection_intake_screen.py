from __future__ import annotations

"""Tests for the InspectionIntakeScreen shell + auto-save coordinator."""

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from terranova_operator.screens.inspection_intake import InspectionIntakeScreen
from terranova_operator.services.intake_draft import (
    IntakeDraft,
    IrradianceReading,
    draft_path,
    load_draft,
)


def test_screen_builds_with_intake_and_pipeline_sections(qtbot, synthetic_repo):
    screen = InspectionIntakeScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    titles = [
        screen._sub_nav.item(i).text() for i in range(screen._sub_nav.count())
    ]
    assert titles == [
        # intake (top half)
        "Customer & Site",
        "Operator",
        # Flight data sits BEFORE the Terra exports: photos off the card
        # is the ordinary case, a Terra reconstruction the exception.
        "Flight data",
        "DJI Terra exports",
        "Acquisition conditions",
        "Field tablet",
        "Review & Submit",
        # pipeline (gated until Submit fires)
        "Run inspection",
        "Process",
        "Punchlist",
        "Review queue",
        "Deliver",
    ]
    assert screen.current_section_index() == 0


def test_switching_sections_updates_stack(qtbot, synthetic_repo):
    screen = InspectionIntakeScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    # Found by title rather than by row number: this test asserts that
    # SWITCHING works, and hardcoding a row made it break whenever a
    # section was inserted anywhere before it.
    titles = [
        screen._sub_nav.item(i).text() for i in range(screen._sub_nav.count())
    ]
    row = titles.index("Acquisition conditions")
    screen._sub_nav.setCurrentRow(row)
    assert screen.current_section_title() == "Acquisition conditions"
    # The stack tracks the nav, whatever the row happens to be.
    assert screen._stack.currentIndex() == row


def test_draft_pulls_field_values_via_apply(qtbot, synthetic_repo):
    screen = InspectionIntakeScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    operator_panel = screen._panels[1]
    operator_panel._pilot_edit.setText("Smith, A.")
    operator_panel._credential_edit.setText("Part 107")
    operator_panel._flight_date_edit.setText("2026-05-31")
    draft = screen.draft()
    assert draft.pilot == "Smith, A."
    assert draft.pilot_credential == "Part 107"
    assert draft.flight_date == "2026-05-31"


def test_autosave_writes_draft_when_short_id_set(
    qtbot, synthetic_repo
):
    screen = InspectionIntakeScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)

    # Type a short id on the Customer & Site panel.
    cs_panel = screen._panels[0]
    cs_panel._site_picker.setEditText("acme-perm-2026-05-31")
    cs_panel._site_name_edit.setText("Perm Test")
    cs_panel.apply_to_draft(screen._draft)

    # Trigger the debounced autosave directly so the test doesn't have
    # to wait on the QTimer (timing tests are flaky on CI Windows).
    screen._perform_autosave()
    assert draft_path(synthetic_repo, "acme-perm-2026-05-31").is_file()

    loaded = load_draft(synthetic_repo, "acme-perm-2026-05-31")
    assert loaded is not None
    assert loaded.site_name == "Perm Test"


def test_autosave_skipped_until_short_id(qtbot, synthetic_repo):
    screen = InspectionIntakeScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    screen._perform_autosave()
    # No draft file should exist for an empty short id.
    files = list((synthetic_repo / "sites").rglob(".intake-draft.toml"))
    assert files == []


def test_populate_from_draft_round_trips_into_panels(
    qtbot, synthetic_repo
):
    screen = InspectionIntakeScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)

    seeded = IntakeDraft(
        short_id="acme-x-2026-05-31",
        vertical="methane",
        customer_slug="acme",
        customer_name="Acme Energy",
        site_name="Methane Site X",
        capacity_mw=10.0,
        location="TX",
        pilot="Brown, K.",
        pilot_credential="Part 107",
        aircraft="DJI M30T",
        flight_date="2026-05-31",
        radiometric_tif_path="r.tif",
        rgb_tif_path="rgb.tif",
        at_report_pdf_path="at.pdf",
        irradiance_readings=[IrradianceReading("09:30", 700)],
        ambient_c_takeoff=18.0,
    )
    screen.populate_from_draft(seeded)

    # Pull state back via apply_to_draft on every panel.
    draft = screen.draft()
    assert draft.pilot == "Brown, K."
    assert draft.aircraft == "DJI M30T"
    assert draft.radiometric_tif_path == "r.tif"
    assert len(draft.irradiance_readings) == 1
    assert draft.vertical == "methane"


def test_set_initial_customer_selects_picker(qtbot, synthetic_repo):
    screen = InspectionIntakeScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    # synthetic_repo defines customer "acme"
    screen.set_initial_customer("acme")
    cs_panel = screen._intake_panels[0]
    assert cs_panel._customer_picker.currentData() == "acme"
    # Nav-jumps focus to Customer & Site panel (index 0)
    assert screen.current_section_index() == 0


def test_set_initial_customer_does_not_touch_other_fields(
    qtbot, synthetic_repo
):
    screen = InspectionIntakeScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    # Operator types into the Operator panel BEFORE clicking
    # "New inspection..." in the Sites tab.
    op_panel = screen._intake_panels[1]
    op_panel._pilot_edit.setText("Smith, A.")
    op_panel._flight_date_edit.setText("2026-06-01")

    screen.set_initial_customer("acme")

    # Operator panel fields survive the pre-fill.
    assert op_panel._pilot_edit.text() == "Smith, A."
    assert op_panel._flight_date_edit.text() == "2026-06-01"


def test_set_initial_customer_no_op_on_unknown_slug(qtbot, synthetic_repo):
    screen = InspectionIntakeScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    screen.set_initial_customer("not-a-real-customer")
    cs_panel = screen._intake_panels[0]
    # Picker stays on the "(select a customer)" sentinel.
    assert cs_panel._customer_picker.currentData() == ""


def test_set_initial_customer_no_op_on_empty_slug(qtbot, synthetic_repo):
    screen = InspectionIntakeScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    cs_panel = screen._intake_panels[0]
    cs_panel._customer_picker.setCurrentIndex(0)
    screen.set_initial_customer("")
    # No exception, no nav switch beyond the index 0 default.
    assert cs_panel._customer_picker.currentData() == ""


def test_submit_promotes_draft_to_site_toml(
    qtbot, synthetic_repo, monkeypatch
):
    from terranova_operator.screens.intake_panels.review_submit import ReviewSubmitPanel

    # Suppress QMessageBox so the test doesn't need a display.
    monkeypatch.setattr(
        "terranova_operator.screens.intake_panels.review_submit.QMessageBox.warning",
        lambda *a, **kw: None,
    )
    monkeypatch.setattr(
        "terranova_operator.screens.intake_panels.review_submit.QMessageBox.critical",
        lambda *a, **kw: None,
    )
    # Submit now runs the [acquisition] plausibility check first, and this seeded
    # draft carries exactly the zeroed defaults that check is built to catch. Accept
    # both dialogs so this test keeps testing the SUBMIT path; the check's own
    # behaviour is covered in test_intake_acquisition_check.py.
    from PySide6.QtWidgets import QMessageBox as _QMB
    monkeypatch.setattr(
        "terranova_operator.screens.intake_panels.review_submit.QMessageBox.question",
        lambda *a, **kw: _QMB.StandardButton.Yes,
    )
    monkeypatch.setattr(
        "terranova_operator.screens.intake_panels.review_submit.QMessageBox.information",
        lambda *a, **kw: None,
    )

    screen = InspectionIntakeScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)

    seeded = IntakeDraft(
        short_id="submit-test-2026-05-31",
        customer_slug="acme",
        site_name="Submit Site",
        capacity_mw=50.0,
        pilot="O. Operator",
        flight_date="2026-05-31",
    )
    screen.populate_from_draft(seeded)

    received: list[str] = []
    screen.inspectionSubmitted.connect(received.append)

    review = screen._panels[-1]
    assert isinstance(review, ReviewSubmitPanel)
    review.populate_from_draft(seeded)
    review._on_submit()

    site_toml = synthetic_repo / "sites" / "submit-test-2026-05-31" / "site.toml"
    assert site_toml.is_file()
    assert received == ["submit-test-2026-05-31"]


def test_load_existing_draft_repopulates_panels(qtbot, synthetic_repo):
    from terranova_operator.services.intake_draft import save_draft

    save_draft(synthetic_repo, IntakeDraft(
        short_id="acme-resume-2026-05-31", customer_slug="acme",
        customer_name="Acme Energy", site_name="Resume Block", pilot="J. Doe",
    ))
    screen = InspectionIntakeScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)

    assert screen.load_existing_draft("acme-resume-2026-05-31") is True
    d = screen.draft()  # pulls current values back off the panels
    assert d.short_id == "acme-resume-2026-05-31"
    assert d.site_name == "Resume Block"
    assert d.pilot == "J. Doe"

    # A vanished/unknown draft is a no-op that reports failure (so the caller
    # can refresh instead of showing a blank form).
    assert screen.load_existing_draft("ghost") is False
