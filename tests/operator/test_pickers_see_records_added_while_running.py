from __future__ import annotations

"""A record added on one screen is visible on the next, without a restart.

🔴 THE DEFECT. Every screen is constructed once at startup and `MainWindow` never
rebuilt any of them, so anything that read a list at construction time showed a
snapshot of the moment the application launched. Driven before the fix:

    1: picker before            : ['(select a customer)', 'Acme Energy']
    1: picker after adding one  : ['(select a customer)', 'Acme Energy']
    1: new customer visible     : False
    1: panel exposes a refresh  : False

Add a customer on the Customers screen, switch to intake, and it was not in the
picker — with no indication why, and no fix short of restarting. Same for an
aircraft profile added on the Aircraft screen.

⚠️ THE RISK IN THE FIX IS BIGGER THAN THE BUG. This runs on every entry to a
screen, so a reload that reset a picker would silently drop the customer, the
site short_id or the aircraft an operator had already chosen mid-intake —
trading a stale list for lost work. Half these tests exist to pin that the
reload preserves what is already selected, including a short_id being TYPED for
a site that does not exist yet.
"""

from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from tests.operator.conftest import make_synthetic_customer, make_synthetic_site
from terranova_operator.screens.intake_panels.customer_site import CustomerSitePanel


def _labels(picker) -> list[str]:
    return [picker.itemText(i) for i in range(picker.count())]


# --------------------------------------------------------------------------- #
# The customer picker                                                          #
# --------------------------------------------------------------------------- #


def test_a_customer_added_while_running_appears(qtbot, tmp_path):
    """🔴 THE DEFECT ITSELF."""
    make_synthetic_customer(tmp_path, "acme", trade_name="Acme Energy")
    panel = CustomerSitePanel(repo_root=tmp_path)
    qtbot.addWidget(panel)
    assert "Permian Co" not in _labels(panel._customer_picker)

    make_synthetic_customer(tmp_path, "permian", trade_name="Permian Co")
    panel.reload_reference_data()

    assert "Permian Co" in _labels(panel._customer_picker)


def test_the_chosen_customer_survives_the_reload(qtbot, tmp_path):
    """⚠️ The reload runs on every screen entry. Resetting the picker would drop
    a choice made mid-intake — a stale list traded for lost work."""
    make_synthetic_customer(tmp_path, "acme", trade_name="Acme Energy")
    panel = CustomerSitePanel(repo_root=tmp_path)
    qtbot.addWidget(panel)
    panel.set_customer_slug("acme")

    make_synthetic_customer(tmp_path, "permian", trade_name="Permian Co")
    panel.reload_reference_data()

    assert panel._customer_picker.currentData() == "acme"


def test_a_short_id_being_TYPED_survives(qtbot, tmp_path):
    """🔑 The site picker is EDITABLE — the operator types a short_id for a site
    that does not exist yet, which is every new inspection. Capturing its
    `currentData` instead of its text would discard exactly that."""
    make_synthetic_customer(tmp_path, "acme", trade_name="Acme Energy")
    panel = CustomerSitePanel(repo_root=tmp_path)
    qtbot.addWidget(panel)
    panel.set_customer_slug("acme")
    panel._site_picker.setEditText("acme-block086-2026-08-09")

    panel.reload_reference_data()

    assert panel._site_picker.currentText() == "acme-block086-2026-08-09"


def test_a_new_site_for_the_current_customer_appears(qtbot, tmp_path):
    make_synthetic_customer(tmp_path, "acme", trade_name="Acme Energy")
    panel = CustomerSitePanel(repo_root=tmp_path)
    qtbot.addWidget(panel)
    panel.set_customer_slug("acme")

    make_synthetic_site(tmp_path, "acme-new-2026-08-09", name="New",
                        customer_slug="acme")
    panel.reload_reference_data()

    assert "acme-new-2026-08-09" in _labels(panel._site_picker)


def test_the_reload_does_not_report_a_field_change(qtbot, tmp_path):
    """Reference data is not operator input. Emitting `fieldChanged` here would
    arm the intake autosave on every screen switch and, for a submitted site,
    recreate a draft nobody edited (#574)."""
    make_synthetic_customer(tmp_path, "acme", trade_name="Acme Energy")
    panel = CustomerSitePanel(repo_root=tmp_path)
    qtbot.addWidget(panel)
    panel.set_customer_slug("acme")
    seen: list[int] = []
    panel.fieldChanged.connect(lambda: seen.append(1))

    make_synthetic_customer(tmp_path, "permian", trade_name="Permian Co")
    panel.reload_reference_data()

    assert seen == [], "the reload emitted fieldChanged"


# --------------------------------------------------------------------------- #
# The aircraft picker                                                          #
# --------------------------------------------------------------------------- #


@pytest.fixture
def isolated_user_home(tmp_path, monkeypatch):
    """`~` in test scope, so the last-used-aircraft cache lives there too."""
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    return tmp_path


@pytest.fixture
def isolated_repo_root(tmp_path, monkeypatch):
    """The aircraft picker reads profiles via `locate_repo_root()`, not the
    panel's repo_root, so both bindings have to point at test scope."""
    repo = tmp_path / "_isolated_repo"
    repo.mkdir()
    monkeypatch.setattr(
        "terranova_operator.services.config.locate_repo_root", lambda: repo)
    monkeypatch.setattr(
        "terranova_operator.screens.intake_panels.acquisition.locate_repo_root",
        lambda: repo, raising=False)
    return repo


def test_the_aircraft_selection_survives_a_reload(
    qtbot, isolated_user_home, isolated_repo_root, monkeypatch,
):
    """⚠️ The old code re-applied the LAST-USED serial from a cache on every
    populate. Now that this runs on every screen entry, that would silently swap
    the aircraft mid-intake to whichever was used last — and the picker's change
    handler autofills emissivity and distance_to_target_m, which is the wipe
    #565 fixed."""
    from tnv.aircraft_profiles import AircraftProfile, save_profiles
    from terranova_operator.screens.intake_panels.acquisition import AcquisitionPanel

    save_profiles(
        [AircraftProfile(serial="SN-CHOSEN", model="M3T"),
         AircraftProfile(serial="SN-OTHER", model="H20T")],
        isolated_repo_root,
    )
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    panel._aircraft_picker.setCurrentIndex(
        panel._aircraft_picker.findData("SN-CHOSEN"))

    # A reload that finds the cache pointing at a DIFFERENT aircraft.
    monkeypatch.setattr(
        "tnv.last_aircraft_cache.load_last_aircraft_serial",
        lambda: "SN-OTHER", raising=False)
    panel.reload_aircraft_profiles()

    assert panel._aircraft_picker.currentData() == "SN-CHOSEN", (
        "the reload swapped the operator's aircraft")


def test_a_profile_added_while_running_appears(
    qtbot, isolated_user_home, isolated_repo_root,
):
    """The other half of the finding: a profile created on the Aircraft screen
    was invisible to intake until a restart."""
    from tnv.aircraft_profiles import AircraftProfile, save_profiles
    from terranova_operator.screens.intake_panels.acquisition import AcquisitionPanel

    save_profiles([AircraftProfile(serial="SN1", model="M3T")], isolated_repo_root)
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    assert panel._aircraft_picker.findData("SN2") < 0

    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T"),
         AircraftProfile(serial="SN2", model="H20T")],
        isolated_repo_root,
    )
    panel.reload_aircraft_profiles()

    assert panel._aircraft_picker.findData("SN2") >= 0


def test_reloading_does_not_autofill_over_typed_values(qtbot):
    """The change handler overwrites emissivity + distance. Signals stay blocked
    across the rebuild, so a reload must leave hand-entered radiometry alone."""
    from terranova_operator.screens.intake_panels.acquisition import AcquisitionPanel

    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    panel._emissivity_spin.setValue(0.93)
    panel._distance_spin.setValue(17.5)

    panel.reload_aircraft_profiles()

    assert panel._emissivity_spin.value() == pytest.approx(0.93)
    assert panel._distance_spin.value() == pytest.approx(17.5)


# --------------------------------------------------------------------------- #
# The shell actually calls it                                                  #
# --------------------------------------------------------------------------- #


def test_the_intake_screen_forwards_to_its_panels(qtbot, tmp_path):
    from terranova_operator.screens.inspection_intake import InspectionIntakeScreen

    make_synthetic_customer(tmp_path, "acme", trade_name="Acme Energy")
    screen = InspectionIntakeScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)

    make_synthetic_customer(tmp_path, "permian", trade_name="Permian Co")
    screen.reload_reference_data()

    picker = screen._intake_panels[0]._customer_picker
    assert "Permian Co" in _labels(picker)


def test_one_failing_panel_does_not_break_the_others(qtbot, tmp_path, monkeypatch):
    """Best-effort: a stale list beats a screen that cannot be entered."""
    from terranova_operator.screens.inspection_intake import InspectionIntakeScreen

    make_synthetic_customer(tmp_path, "acme")
    screen = InspectionIntakeScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    monkeypatch.setattr(
        screen._intake_panels[0], "reload_reference_data",
        lambda: (_ for _ in ()).throw(RuntimeError("synthetic")))

    screen.reload_reference_data()          # must not raise


def test_navigating_to_a_screen_refreshes_it(qtbot, monkeypatch):
    """🔑 THE WIRING. Every method above is dead code if nothing calls it on the
    gesture that matters — switching to the screen."""
    from terranova_operator.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    called: list[str] = []
    monkeypatch.setattr(window.wizard_screen, "reload_reference_data",
                        lambda: called.append("wizard"))

    window._nav.setCurrentRow(window._stack_index_by_id["wizard"])

    assert called == ["wizard"]
    assert window._current_screen_id() == "wizard"


def test_a_screen_that_cannot_refresh_is_still_reachable(qtbot, monkeypatch):
    """Navigation must never be blockable by a refresh failure — being unable to
    leave a screen is worse than any stale list."""
    from terranova_operator.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    monkeypatch.setattr(
        window.sites_screen, "refresh",
        lambda: (_ for _ in ()).throw(RuntimeError("synthetic")))

    window._nav.setCurrentRow(window._stack_index_by_id["sites"])

    assert window._current_screen_id() == "sites"
