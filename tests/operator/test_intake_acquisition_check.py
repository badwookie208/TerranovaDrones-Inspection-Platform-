from __future__ import annotations

"""The GUI intake runs the `[acquisition]` plausibility check before writing.

🔴 THE GAP THIS CLOSES. `tnv.acquisition_check` was built (#515) to catch placeholder
values in `[acquisition]`, and it was wired into the CLI wizard ONLY — while the GUI is
the canonical operator path per the platform's own strategic direction. So an operator
could submit intake with `reflected_temp_c` sitting at its `0.0` DEFAULT and nothing
said a word.

`0.0` is not a neutral placeholder. It is the value that made **100% of block 85's
frames** read implausible, and since the run-fraction gate it costs the entire run at
detect time — i.e. after the drive home from the site.

Same GUI/CLI parity gap that stranded the pyranometer reading (#555): the GUI writes,
the CLI validates, and nobody checked that the two surfaces agreed.

⚠️ ADVISORY, not a gate. `acquisition_check` says outright that it "cannot tell a
plausible wrong number from a right one", and the operator may have measured something
genuinely unusual. Errors get a Yes/No defaulting to **No**; warnings inform and pass.
"""

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtWidgets import QMessageBox

from terranova_operator.screens.intake_panels.review_submit import ReviewSubmitPanel
from terranova_operator.services.intake_draft import (
    IntakeDraft,
    IrradianceReading,
    preview_site_toml,
)


def _draft(**over) -> IntakeDraft:
    base = dict(
        short_id="acq-check-2026-08-08",
        customer_slug="acme",
        site_name="Acq Check Site",
        capacity_mw=50.0,
        pilot="O. Operator",
        flight_date="2026-08-08",
    )
    base.update(over)
    return IntakeDraft(**base)


def _panel(qtbot, tmp_path, draft) -> ReviewSubmitPanel:
    panel = ReviewSubmitPanel(repo_root=tmp_path)
    qtbot.addWidget(panel)
    panel.populate_from_draft(draft)
    return panel


# --------------------------------------------------------------------------- #
# The default draft is exactly the dangerous case                             #
# --------------------------------------------------------------------------- #


def test_a_default_draft_trips_the_check(qtbot, tmp_path):
    """🔴 A fresh IntakeDraft is all zeros. If submitting that were silent, the
    operator learns about it at detect time — after the drive home.

    ⚠️ Note `reflected_temp_c=0.0` was NOT caught until this change. The existing Trefl
    check only looked for values far ABOVE ambient (the 77 °C incident); 0.0 sits inside
    every plausible range because a cold clear sky genuinely reads near 0 °C. The
    unfilled-default case had no lower side at all.
    """
    findings = _findings_for(tmp_path, _draft())
    fields = [f.field for f in findings]

    assert findings, "the zeroed default draft produced NO findings at all"
    # The pre-existing catches: zeros that are physically impossible.
    assert "rh_percent" in fields and "pressure_hpa" in fields
    # The one this change adds — and the one that costs the flight.
    assert "reflected_temp_c" in fields, (
        f"Trefl=0.0 (the unfilled default) was not flagged; got {fields}")


def _findings_for(tmp_path, draft):
    from tnv.acquisition_check import check_acquisition
    return check_acquisition(preview_site_toml(tmp_path, draft))


# --------------------------------------------------------------------------- #
# What the operator sees, and what it costs them                              #
# --------------------------------------------------------------------------- #


def test_declining_the_confirmation_does_not_write(qtbot, tmp_path, monkeypatch):
    """🔴 The whole point: "No" must actually stop the write."""
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda *a, **kw: QMessageBox.StandardButton.No))
    panel = _panel(qtbot, tmp_path, _draft())

    panel._on_submit()

    assert not (tmp_path / "sites" / "acq-check-2026-08-08" / "site.toml").exists(), (
        "site.toml was written even though the operator declined")


def test_accepting_the_confirmation_writes_as_before(qtbot, tmp_path, monkeypatch):
    """Advisory, not a gate — the operator may have measured something unusual, and
    must be able to proceed."""
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda *a, **kw: QMessageBox.StandardButton.Yes))
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **kw: None))
    panel = _panel(qtbot, tmp_path, _draft())

    panel._on_submit()

    assert (tmp_path / "sites" / "acq-check-2026-08-08" / "site.toml").is_file()


def test_the_confirmation_defaults_to_no(qtbot, tmp_path, monkeypatch):
    """Clicking through should be a decision, not a reflex — so the default button on
    an ERROR-severity finding is No."""
    captured: dict = {}

    def _spy(*args, **kwargs):
        captured["default"] = args[-1] if args else kwargs.get("defaultButton")
        return QMessageBox.StandardButton.No

    monkeypatch.setattr(QMessageBox, "question", staticmethod(_spy))
    panel = _panel(qtbot, tmp_path, _draft())

    panel._on_submit()

    assert captured.get("default") == QMessageBox.StandardButton.No


# --------------------------------------------------------------------------- #
# It must not obstruct a good draft, or break on its own failure               #
# --------------------------------------------------------------------------- #


def test_a_failing_check_never_blocks_submission(qtbot, tmp_path, monkeypatch):
    """A validation aid must not become the reason intake cannot be submitted."""
    monkeypatch.setattr(
        "terranova_operator.screens.intake_panels.review_submit.check_acquisition",
        lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("synthetic")),
    )
    panel = _panel(qtbot, tmp_path, _draft())

    panel._on_submit()

    assert (tmp_path / "sites" / "acq-check-2026-08-08" / "site.toml").is_file()


# --------------------------------------------------------------------------- #
# The document checked must be the document written                            #
# --------------------------------------------------------------------------- #


def test_preview_matches_what_promote_writes(tmp_path):
    """🔴 If preview and promote built the document separately they would drift, and
    the check would be validating an artifact that never reaches disk."""
    import tomllib

    from terranova_operator.services.intake_draft import promote_to_site_toml

    draft = _draft()
    previewed = preview_site_toml(tmp_path, draft)
    written = tomllib.loads(
        promote_to_site_toml(tmp_path, draft).read_text(encoding="utf-8"))

    assert previewed["acquisition"] == written["acquisition"]


def test_sun_elevation_is_now_warned_about_because_the_gui_can_capture_it(
        qtbot, tmp_path, monkeypatch):
    """🔁 REVERSED 2026-08-07, deliberately. This test previously asserted the panel
    stayed SILENT about `sun_elevation_deg`, because the GUI had no field for it — a
    warning nobody could act on would have been trained away.

    The acquisition panel now has the field and a "Derive from frames" button, so the
    justification expired. The IEC gate fails CLOSED on this value: hearing about it at
    intake beats discovering it at pre-flight.
    """
    asked = []
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda *a, **kw: asked.append(1) or
                                     QMessageBox.StandardButton.Yes))
    monkeypatch.setattr(QMessageBox, "information",
                        staticmethod(lambda *a, **kw: asked.append(1)))

    good = _draft(
        ambient_c_takeoff=33.9, ambient_c_landing=34.5, reflected_temp_c=33.9,
        emissivity=0.88, wind_avg_m_per_s=3.1, wind_gust_m_per_s=5.0,
        rh_percent=25.0, pressure_hpa=1010.0, distance_to_target_m=22.9,
        irradiance_readings=[IrradianceReading(time="13:05", w_per_m2=1012)],
    )  # note: NO sun_elevation_deg
    _panel(qtbot, tmp_path, good)._on_submit()

    assert asked, "sun elevation is now capturable, so its absence must be surfaced"


def test_a_fully_filled_draft_including_sun_elevation_is_silent(
        qtbot, tmp_path, monkeypatch):
    """🔴 Guards the guard. With every field captured the operator must not be
    prompted at all, or the check becomes noise and gets clicked through."""
    asked = []
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda *a, **kw: asked.append(1) or
                                     QMessageBox.StandardButton.Yes))
    monkeypatch.setattr(QMessageBox, "information",
                        staticmethod(lambda *a, **kw: asked.append(1)))

    good = _draft(
        ambient_c_takeoff=33.9, ambient_c_landing=34.5, reflected_temp_c=33.9,
        emissivity=0.88, wind_avg_m_per_s=3.1, wind_gust_m_per_s=5.0,
        rh_percent=25.0, pressure_hpa=1010.0, distance_to_target_m=22.9,
        irradiance_readings=[IrradianceReading(time="13:05", w_per_m2=1012)],
        sun_elevation_deg=67.0, sun_elevation_from_frames=True,
        # 🔴 "FULLY FILLED" MOVED, and this fixture kept the old definition.
        # #791 taught `check_acquisition` to report an irradiance reading with
        # no instrument behind it -- correctly, because a signed IEC TS 62446-3
        # conformance claim rests on a calibrated instrument, not on a number.
        # So this test asserted that an INCOMPLETE draft is silent and had been
        # red ever since, in a suite run separately from the main one. The GUI
        # had no box for these three until now, which is why it stayed red:
        # nobody could make the draft complete.
        irradiance_instrument="Apogee MP-100",
        irradiance_cal_cert_id="MP100-88213",
        irradiance_cal_date="2025-06-01",
    )
    _panel(qtbot, tmp_path, good)._on_submit()

    assert not asked, "a fully filled draft still prompted the operator"
    assert (tmp_path / "sites" / "acq-check-2026-08-08" / "site.toml").is_file()


def test_submit_says_when_the_written_site_has_no_nameplate(qtbot, tmp_path, monkeypatch):
    """Said at Submit, not after an hour of Detect: the customer "acme" has
    no record under this repo root, so the cascade writes no nameplate and
    the worker will refuse the site."""
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda *a, **kw: QMessageBox.StandardButton.Yes))
    panel = _panel(qtbot, tmp_path, _draft())
    panel._on_submit()
    assert (tmp_path / "sites" / "acq-check-2026-08-08" / "site.toml").exists()
    text = panel._status_label.text()
    assert text.startswith("Submitted to") and "no module nameplate: Run will stop before Detect" in text
