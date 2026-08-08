from __future__ import annotations

"""Reopening an inspection that has already been submitted.

🔴 THE DEFECT. `_on_submitted` was the only caller of `set_site`, so the five
pipeline panels — Run inspection, Process, Punchlist, Review queue, Deliver —
were reachable only in the same sitting as the intake, and only by pressing
Submit. Submit then deletes the draft, so the site also disappears from
"Continue a draft". Close the app and there was no route back in at all.

That is not an edge case. Adjudicating a review queue is BY DEFINITION a later
sitting than the flight that produced it, and the review queue feeds the
detector's `-prod` critical path. The only workaround was to retype the whole
intake and submit it back over the site's own `site.toml`.

🔴 AND THE FIX EXPOSES A SECOND ONE. Panels keep operator-entered widget state
across a rebind. Verified by driving the widgets before writing any of this:
tick Deliver's DLP checklist on site A, rebind to site B, and Ship is enabled
on B — carrying an attestation made for A, possibly a different customer, into
B's delivery record. Run's status line likewise still read
"Complete — delivered to the customer." over a site that had never been run.
Reachable before only by submitting twice in one session; making the pipeline
openable would have made it a single click, so it is fixed here too.
"""

from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtCore import Qt

from tests.operator.conftest import (
    attach_deliverable_pdf,
    make_synthetic_customer,
    make_synthetic_site,
)

from terranova_operator.screens.inspection_intake import InspectionIntakeScreen
from terranova_operator.screens.pipeline_panels.deliver import DeliverPanel
from terranova_operator.screens.pipeline_panels.run_inspection import (
    RunInspectionPanel,
)
from terranova_operator.services.intake_draft import (
    UnreadableSiteToml,
    load_submitted_site,
)


def _repo(tmp_path: Path) -> Path:
    make_synthetic_customer(tmp_path, "acme", trade_name="Acme Energy")
    make_synthetic_site(
        tmp_path, "acme-east-2026-03-15", name="Acme East", customer_slug="acme",
        flight_date="2026-03-15", capacity_mw=61.5, aircraft="M3T",
    )
    return tmp_path


def _pipeline_enabled(screen: InspectionIntakeScreen) -> list[bool]:
    start = screen._intake_panel_count
    return [
        bool(screen._sub_nav.item(start + offset).flags() & Qt.ItemFlag.ItemIsEnabled)
        for offset in range(len(screen.pipeline_panels()))
    ]


# --------------------------------------------------------------------------- #
# The route back in                                                            #
# --------------------------------------------------------------------------- #


def test_opening_a_submitted_site_enables_the_pipeline(qtbot, tmp_path):
    """🔴 THE DEFECT ITSELF, on a freshly-launched screen that has never seen a
    Submit — which is the state the app is in every morning after a flight."""
    repo = _repo(tmp_path)
    screen = InspectionIntakeScreen(repo_root=repo)
    qtbot.addWidget(screen)
    assert _pipeline_enabled(screen) == [False] * 5, "pre-condition: gated"

    problem = screen.open_submitted_inspection("acme-east-2026-03-15")

    assert problem == "", problem
    assert _pipeline_enabled(screen) == [True] * 5
    for panel in screen.pipeline_panels():
        assert panel.short_id() == "acme-east-2026-03-15"


def test_it_lands_on_the_first_pipeline_section(qtbot, tmp_path):
    """An operator opening a submitted site came for the pipeline, not to page
    through five intake sections to reach it."""
    screen = InspectionIntakeScreen(repo_root=_repo(tmp_path))
    qtbot.addWidget(screen)

    screen.open_submitted_inspection("acme-east-2026-03-15")

    assert screen.current_section_index() == screen._intake_panel_count
    assert screen.current_section_title() == screen.pipeline_panels()[0].section_title


def test_the_intake_panels_show_the_site_that_was_opened(qtbot, tmp_path):
    """Otherwise the pipeline points at site B while Customer & Site still
    describes site A — and Review/Submit would write A's values over B."""
    screen = InspectionIntakeScreen(repo_root=_repo(tmp_path))
    qtbot.addWidget(screen)

    screen.open_submitted_inspection("acme-east-2026-03-15")

    draft = screen.draft()
    assert draft.short_id == "acme-east-2026-03-15"
    assert draft.customer_slug == "acme"
    assert draft.site_name == "Acme East"


def test_opening_does_not_resurrect_a_draft(qtbot, tmp_path):
    """A submitted site must not reappear under "Continue a draft" just for
    having been looked at. `populate_from_draft` does not emit `fieldChanged`,
    so nothing arms the autosave — this pins that, because if it ever did, every
    open would litter the drafts list with sites that are already finished."""
    repo = _repo(tmp_path)
    screen = InspectionIntakeScreen(repo_root=repo)
    qtbot.addWidget(screen)

    screen.open_submitted_inspection("acme-east-2026-03-15")

    assert not screen._save_timer.isActive()
    assert not (repo / "sites" / "acme-east-2026-03-15" / ".intake-draft.toml").exists()


# --------------------------------------------------------------------------- #
# Refusals — each says which of the failure modes happened                     #
# --------------------------------------------------------------------------- #


def test_a_site_with_no_site_toml_is_refused(qtbot, tmp_path):
    repo = _repo(tmp_path)
    (repo / "sites" / "never-submitted").mkdir(parents=True)
    screen = InspectionIntakeScreen(repo_root=repo)
    qtbot.addWidget(screen)

    problem = screen.open_submitted_inspection("never-submitted")

    assert "never submitted" in problem
    assert _pipeline_enabled(screen) == [False] * 5, "gated on a refusal"


def test_an_unparseable_site_toml_is_refused_and_left_alone(qtbot, tmp_path):
    """🔑 Distinct from "no such site" ON PURPOSE. Opening it would rehydrate
    empty defaults, and the next Submit would write those over the file —
    losing [detect], [notes], [branding] and the acquisition block. A BOM-led
    TOML is a real way to land here (`reference-powershell-bom-breaks-toml`)."""
    repo = _repo(tmp_path)
    broken = repo / "sites" / "broken-2026-01-01"
    broken.mkdir(parents=True)
    original = '[site]\nname = "unterminated\n'
    (broken / "site.toml").write_text(original, encoding="utf-8")
    screen = InspectionIntakeScreen(repo_root=repo)
    qtbot.addWidget(screen)

    problem = screen.open_submitted_inspection("broken-2026-01-01")

    assert "can't be parsed" in problem
    assert _pipeline_enabled(screen) == [False] * 5
    assert (broken / "site.toml").read_text(encoding="utf-8") == original


def test_an_unsafe_short_id_is_refused(qtbot, tmp_path):
    """The short_id reaches a path join. `draft_path` is the boundary and it
    raises; this pins that the screen turns that into a refusal rather than an
    exception Qt swallows into a dead-looking button."""
    screen = InspectionIntakeScreen(repo_root=_repo(tmp_path))
    qtbot.addWidget(screen)

    assert screen.open_submitted_inspection("../../../../Windows/Temp") != ""
    assert screen.open_submitted_inspection("") != ""
    assert _pipeline_enabled(screen) == [False] * 5


def test_it_refuses_while_a_run_is_in_flight(qtbot, tmp_path):
    """Rebinding mid-run leaves the stage list, log and status line describing
    the newly-opened site while the worker keeps writing into the old one — the
    operator would watch site B report site A's progress."""
    screen = InspectionIntakeScreen(repo_root=_repo(tmp_path))
    qtbot.addWidget(screen)
    run_panel = screen.pipeline_panels()[0]
    assert isinstance(run_panel, RunInspectionPanel)
    run_panel._busy = True

    problem = screen.open_submitted_inspection("acme-east-2026-03-15")

    assert run_panel.section_title in problem
    assert _pipeline_enabled(screen) == [False] * 5


# --------------------------------------------------------------------------- #
# site.toml is not draft-shaped                                                #
# --------------------------------------------------------------------------- #


def test_the_crew_survives_the_round_trip(tmp_path):
    """🔴 `promote_to_site_toml` writes the crew under [flight] with `date`;
    the draft reader looks under [operator] for `flight_date`. Everything else
    shares key names, so reading site.toml with the draft parser mostly works
    and silently drops exactly these four fields."""
    repo = _repo(tmp_path)
    site = repo / "sites" / "acme-east-2026-03-15" / "site.toml"
    site.write_text(
        site.read_text(encoding="utf-8")
        + '\npilot = "O. Operator"\npilot_credential = "107-12345"\n',
        encoding="utf-8",
    )

    draft = load_submitted_site(repo, "acme-east-2026-03-15")

    assert draft is not None
    assert draft.pilot == "O. Operator"
    assert draft.pilot_credential == "107-12345"
    assert draft.aircraft == "M3T"
    assert draft.flight_date == "2026-03-15"


def test_measured_acquisition_survives_the_round_trip(tmp_path):
    """The values #565 was about. A reopen that zeroed them would re-create the
    wipe it fixed, from the other direction."""
    repo = _repo(tmp_path)
    site = repo / "sites" / "acme-east-2026-03-15" / "site.toml"
    site.write_text(
        site.read_text(encoding="utf-8")
        + "\n[acquisition]\nambient_c_takeoff = 33.9\nreflected_temp_c = 33.9\n"
          "rh_percent = 25.0\npressure_hpa = 1010.0\n"
          'irradiance_readings = [{ time = "11:40", w_per_m2 = 1012 }]\n',
        encoding="utf-8",
    )

    draft = load_submitted_site(repo, "acme-east-2026-03-15")

    assert draft.ambient_c_takeoff == 33.9
    assert draft.reflected_temp_c == 33.9
    assert draft.rh_percent == 25.0
    assert draft.pressure_hpa == 1010.0
    assert [(r.time, r.w_per_m2) for r in draft.irradiance_readings] == [("11:40", 1012)]


def test_an_uncaptured_sun_elevation_stays_absent(tmp_path):
    """Optional-with-None, not 0.0 — reopening must not invent a horizon."""
    repo = _repo(tmp_path)

    draft = load_submitted_site(repo, "acme-east-2026-03-15")

    assert draft.sun_elevation_deg is None


def test_a_site_never_submitted_returns_none_not_an_error(tmp_path):
    repo = _repo(tmp_path)
    (repo / "sites" / "no-toml").mkdir(parents=True)

    assert load_submitted_site(repo, "no-toml") is None


def test_a_corrupt_site_toml_raises_rather_than_returning_defaults(tmp_path):
    repo = _repo(tmp_path)
    bad = repo / "sites" / "bad"
    bad.mkdir(parents=True)
    (bad / "site.toml").write_text("[site\n", encoding="utf-8")

    with pytest.raises(UnreadableSiteToml):
        load_submitted_site(repo, "bad")


# --------------------------------------------------------------------------- #
# Per-site widget state                                                        #
# --------------------------------------------------------------------------- #


@pytest.fixture
def ready_credentials(monkeypatch):
    """The owner's machine has delivery credentials configured (the C2 arc), so
    `readiness.ready` is True there. Without this the Ship gate is held shut by
    an unrelated condition and the leak below cannot be observed at all — the
    first run of this check passed for the wrong reason."""
    from tnv.delivery import credentials as creds

    monkeypatch.setattr(
        creds, "delivery_readiness",
        lambda ch: creds.ChannelReadiness(channel=ch, ready=True, missing=(),
                                          summary=""),
    )


def _two_sites(tmp_path: Path) -> Path:
    make_synthetic_customer(tmp_path, "acme", trade_name="Acme Energy")
    make_synthetic_customer(tmp_path, "permian", trade_name="Permian Co")
    a = make_synthetic_site(tmp_path, "acme-a-2026-03-15", name="A",
                            customer_slug="acme")
    b = make_synthetic_site(tmp_path, "permian-b-2026-04-20", name="B",
                            customer_slug="permian")
    attach_deliverable_pdf(a)
    attach_deliverable_pdf(b)
    return tmp_path


def test_the_dlp_tick_does_not_follow_the_operator_to_another_site(
    qtbot, tmp_path, ready_credentials
):
    """🔴 THE CROSS-CUSTOMER ATTESTATION. Ticked for Acme, still ticked for
    Permian, and Ship enabled — `pre_flight_checklist_completed=True` would go
    onto Permian's delivery record for a checklist completed against Acme."""
    repo = _two_sites(tmp_path)
    panel = DeliverPanel(repo)
    qtbot.addWidget(panel)

    panel.set_site("acme-a-2026-03-15", "solar")
    panel._checklist_check.setChecked(True)
    assert panel._ship_btn.isEnabled(), "pre-condition: shippable on site A"

    panel.set_site("permian-b-2026-04-20", "solar")

    assert panel._checklist_check.isChecked() is False
    assert panel._ship_btn.isEnabled() is False


def test_re_binding_the_same_site_keeps_the_tick(qtbot, tmp_path, ready_credentials):
    """Guards the guard. Clearing on every `set_site` would wipe the tick on a
    plain re-submit of the site already open, and the operator would re-tick it
    without reading it — which is how an attestation becomes a reflex."""
    repo = _two_sites(tmp_path)
    panel = DeliverPanel(repo)
    qtbot.addWidget(panel)
    panel.set_site("acme-a-2026-03-15", "solar")
    panel._checklist_check.setChecked(True)

    panel.set_site("acme-a-2026-03-15", "solar")

    assert panel._checklist_check.isChecked() is True


def test_the_run_panel_does_not_report_the_previous_sites_outcome(qtbot, tmp_path):
    """🔴 "Complete — delivered to the customer." over a site that has never
    been run. The stage list was already reset; the status line and log were
    not, and they are the two things an operator actually reads."""
    repo = _two_sites(tmp_path)
    panel = RunInspectionPanel(repo)
    qtbot.addWidget(panel)
    panel.set_site("acme-a-2026-03-15", "solar")
    panel._status_label.setText("Complete — delivered to the customer.")
    panel._append_log("acme-a: shipped 14 findings")

    panel.set_site("permian-b-2026-04-20", "solar")

    assert panel.status_text() == "Idle."
    assert "acme-a" not in panel._log.toPlainText()
    assert panel.result() is None


# --------------------------------------------------------------------------- #
# The affordance — a fix nobody can reach is not a fix                         #
# --------------------------------------------------------------------------- #


def test_the_sites_screen_offers_a_way_in(qtbot, tmp_path):
    """The Sites table listed every submitted inspection and did nothing when
    you picked one. Selecting a row is what makes the pipeline openable."""
    from terranova_operator.screens.sites import SitesScreen

    screen = SitesScreen(repo_root=_repo(tmp_path))
    qtbot.addWidget(screen)
    assert screen._open_inspection_btn.isEnabled() is False, "nothing selected yet"

    screen._table.selectRow(0)

    assert screen.selected_short_id() == "acme-east-2026-03-15"
    assert screen._open_inspection_btn.isEnabled() is True

    seen: list[str] = []
    screen.openInspectionRequested.connect(seen.append)
    screen._open_inspection_btn.click()

    assert seen == ["acme-east-2026-03-15"]


def test_double_clicking_a_row_opens_it(qtbot, tmp_path):
    """Matches the drafts list directly above it, which has always opened on
    double-click — the table looked like it should and did not."""
    from terranova_operator.screens.sites import SitesScreen

    screen = SitesScreen(repo_root=_repo(tmp_path))
    qtbot.addWidget(screen)
    seen: list[str] = []
    screen.openInspectionRequested.connect(seen.append)

    screen._on_site_double_clicked(screen._model.index(0, 0))

    assert seen == ["acme-east-2026-03-15"]


def test_the_button_re_gates_when_the_rows_change(qtbot, tmp_path):
    """Switching customer replaces the rows under the selection. A stale
    enabled button would emit a short_id that is no longer on screen."""
    from terranova_operator.screens.sites import SitesScreen

    repo = _repo(tmp_path)
    make_synthetic_customer(repo, "permian", trade_name="Permian Co")
    screen = SitesScreen(repo_root=repo)
    qtbot.addWidget(screen)
    screen._table.selectRow(0)
    assert screen._open_inspection_btn.isEnabled() is True

    screen.select_customer("permian")          # no sites for this customer

    assert screen.selected_short_id() is None
    assert screen._open_inspection_btn.isEnabled() is False


def test_main_window_routes_the_signal_to_the_wizard(qtbot, monkeypatch):
    """The wire itself: emitting on the Sites screen must reach the intake
    screen and put the wizard on screen. `MainWindow` builds against the real
    repo, so the site lookup is stubbed — what is under test here is the
    connection and the navigation, both of which were absent entirely."""
    from terranova_operator.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    asked: list[str] = []
    monkeypatch.setattr(window.wizard_screen, "open_submitted_inspection",
                        lambda sid: (asked.append(sid), "")[1])

    window.sites_screen.openInspectionRequested.emit("acme-east-2026-03-15")

    assert asked == ["acme-east-2026-03-15"], "the signal is not connected"
    assert window._current_screen_id() == "wizard"


def test_a_refusal_surfaces_to_the_operator_and_stays_put(qtbot, monkeypatch):
    """Qt swallows exceptions in slots and the app runs under pythonw with no
    stderr, so a refusal that only logs is a button that does nothing. The
    operator must be told, and must not be dropped into a wizard bound to a
    site that failed to open."""
    from terranova_operator import main_window as mw

    warned: list[tuple] = []
    monkeypatch.setattr(mw.QMessageBox, "warning", lambda *a, **kw: warned.append(a))

    window = mw.MainWindow()
    qtbot.addWidget(window)
    monkeypatch.setattr(window.wizard_screen, "open_submitted_inspection",
                        lambda sid: "its intake was never submitted")
    window._nav.setCurrentRow(window._stack_index_by_id["sites"])

    window.sites_screen.openInspectionRequested.emit("never-submitted")

    assert warned, "the operator was told nothing"
    assert "never submitted" in warned[0][2]
    assert window._current_screen_id() == "sites"
