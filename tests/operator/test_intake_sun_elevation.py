from __future__ import annotations

"""The GUI intake can capture — and derive — sun elevation.

🔴 THE GAP THIS CLOSES. `sun_elevation_deg` is an IEC §6.2 gate value and the gate
fails CLOSED on it. #514 built the derivation (`tnv.solar_position`, from the frames'
own GPS + UTCAtExposure) and wired it into the **CLI wizard only** — the GUI had no
field at all. So a site created through the canonical operator path could not clear the
pre-flight gate, and nothing in the GUI said why.

Third instance of the same GUI/CLI parity gap in this codebase: the stranded pyranometer
reading (#555), the unvalidated acquisition block (#563), and now this.

⚠️ **0.0 is a REAL sun elevation** (horizon), so the 0.0-sentinel convention the other
acquisition fields use would be a false measurement here — and one that fails the 30°
IEC floor for a reason unrelated to the flight. The field means "not captured" via a
below-range special value, and is written to `site.toml` only when set.
"""

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from terranova_operator.screens.intake_panels.acquisition import (
    SUN_ELEVATION_UNSET,
    AcquisitionPanel,
)
from terranova_operator.services.intake_draft import (
    IntakeDraft,
    _apply_draft_to_site_dict,
    _draft_to_toml_dict,
    _toml_dict_to_draft,
)


def _panel(qtbot) -> AcquisitionPanel:
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    return panel


# --------------------------------------------------------------------------- #
# "not captured" must survive, and must not become 0.0                        #
# --------------------------------------------------------------------------- #


def test_an_uncaptured_elevation_is_absent_not_zero(qtbot):
    """🔴 THE TRAP. 0° is a real elevation, and the IEC floor is 30° — a 0.0 default
    would fail every GUI-created site for a reason that has nothing to do with the
    flight, while also claiming the sun was on the horizon."""
    draft = IntakeDraft(short_id="s-2026-08-08")
    panel = _panel(qtbot)
    panel.populate_from_draft(draft)

    panel.apply_to_draft(draft)

    assert draft.sun_elevation_deg is None
    assert "sun_elevation_deg" not in _draft_to_toml_dict(draft).get("acquisition", {})
    assert "sun_elevation_deg" not in _apply_draft_to_site_dict({}, draft)["acquisition"]


def test_a_captured_elevation_reaches_site_toml(qtbot):
    draft = IntakeDraft(short_id="s-2026-08-08")
    panel = _panel(qtbot)
    panel.populate_from_draft(draft)
    panel._sun_elevation.setValue(67.0)

    panel.apply_to_draft(draft)

    assert draft.sun_elevation_deg == 67.0
    # 🔑 BOTH surfaces. The draft file and the site.toml projection are separate
    # functions — the first version wired only the projection, so a saved draft would
    # have silently lost the value on reload.
    assert _draft_to_toml_dict(draft)["acquisition"]["sun_elevation_deg"] == 67.0
    assert _apply_draft_to_site_dict({}, draft)["acquisition"]["sun_elevation_deg"] == 67.0


def test_the_provenance_flag_is_not_written_to_site_toml(qtbot):
    """⚠️ Deliberate asymmetry with the value itself. The CLI wizard carries
    `sun_elevation_from_frames` to its confirm echo and audit event and does NOT
    persist it, and nothing in `tnv/` reads it back — so writing it to site.toml would
    invent a key with no consumer. That is the stranded-key bug #555 fixed, and the
    guard in test_site_toml_keys_are_consumed.py caught this on the first attempt.

    The flag still lives in the DRAFT, so the panel restores it across save/reload.
    """
    draft = IntakeDraft(short_id="s-2026-08-08",
                        sun_elevation_deg=67.0, sun_elevation_from_frames=True)

    site = _apply_draft_to_site_dict({}, draft)["acquisition"]
    drafted = _draft_to_toml_dict(draft)["acquisition"]

    assert site["sun_elevation_deg"] == 67.0
    assert "sun_elevation_from_frames" not in site
    assert drafted["sun_elevation_from_frames"] is True


def test_it_round_trips_through_site_toml(qtbot):
    """🔴 A load-edit-save cycle must not invent a value. `_float` would coerce a
    missing key to 0.0; absent has to stay absent."""
    absent = _toml_dict_to_draft({"acquisition": {}}, "s-2026-08-08")
    present = _toml_dict_to_draft(
        {"acquisition": {"sun_elevation_deg": 67.0,
                         "sun_elevation_from_frames": True}}, "s-2026-08-08")

    assert absent.sun_elevation_deg is None
    assert absent.sun_elevation_from_frames is False
    assert present.sun_elevation_deg == 67.0
    assert present.sun_elevation_from_frames is True


# --------------------------------------------------------------------------- #
# Provenance: derived vs typed                                                 #
# --------------------------------------------------------------------------- #


def test_typing_over_a_derived_value_clears_the_provenance(qtbot):
    """🔴 The flag must not outlive the number it describes. Otherwise the audit
    claims a hand-typed elevation was computed from the flight."""
    draft = IntakeDraft(short_id="s-2026-08-08",
                        sun_elevation_deg=67.0, sun_elevation_from_frames=True)
    panel = _panel(qtbot)
    panel.populate_from_draft(draft)
    assert panel._sun_from_frames is True

    panel._sun_elevation.setValue(45.0)          # operator overrides by hand
    panel.apply_to_draft(draft)

    assert draft.sun_elevation_deg == 45.0
    assert draft.sun_elevation_from_frames is False
    assert "sun_elevation_from_frames" not in _draft_to_toml_dict(draft)["acquisition"]


def test_populate_does_not_clear_provenance_it_just_restored(qtbot):
    """Loading a draft must not look like an operator edit — `_suspend_signals`
    guards that, and this pins it."""
    draft = IntakeDraft(short_id="s-2026-08-08",
                        sun_elevation_deg=67.0, sun_elevation_from_frames=True)
    panel = _panel(qtbot)

    panel.populate_from_draft(draft)
    panel.apply_to_draft(draft)

    assert draft.sun_elevation_from_frames is True


# --------------------------------------------------------------------------- #
# Derivation is best-effort and must never break intake                        #
# --------------------------------------------------------------------------- #


def test_deriving_without_a_configured_site_explains_itself(qtbot):
    """No site, no frames_dir, folder gone — all must inform rather than raise. The
    operator can always measure the sun angle themselves."""
    panel = _panel(qtbot)
    panel.populate_from_draft(IntakeDraft(short_id=""))

    panel._derive_sun_elevation()          # must not raise

    assert panel._sun_elevation.value() == SUN_ELEVATION_UNSET
    assert "frames folder" in panel._sun_note.text().lower()


def test_a_raising_derivation_is_reported_not_propagated(qtbot, monkeypatch, tmp_path):
    import tnv.solar_position as sp

    monkeypatch.setattr(
        sp, "derive_flight_sun_elevation",
        lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("synthetic")))
    panel = _panel(qtbot)
    panel.populate_from_draft(IntakeDraft(short_id="s-2026-08-08"))
    monkeypatch.setattr(panel, "_configured_frames_dir", lambda: tmp_path)

    panel._derive_sun_elevation()          # must not raise

    assert "could not derive" in panel._sun_note.text().lower()
    assert panel._sun_elevation.value() == SUN_ELEVATION_UNSET


def test_a_successful_derivation_records_the_minimum(qtbot, monkeypatch, tmp_path):
    """🔴 The MINIMUM, not the median — the IEC criterion is a floor, and the CLI
    wizard uses `gate_value_deg` for the same reason."""
    from datetime import datetime, timezone

    import tnv.solar_position as sp

    result = sp.FlightSunElevation(
        min_deg=63.2, median_deg=67.0, max_deg=71.6, n_frames_used=120,
        first_utc=datetime(2026, 8, 8, 18, 5, tzinfo=timezone.utc),
        last_utc=datetime(2026, 8, 8, 19, 5, tzinfo=timezone.utc),
        lat_deg=32.1, lon_deg=-102.5,
    )
    monkeypatch.setattr(sp, "derive_flight_sun_elevation", lambda *a, **kw: result)
    panel = _panel(qtbot)
    draft = IntakeDraft(short_id="s-2026-08-08")
    panel.populate_from_draft(draft)
    monkeypatch.setattr(panel, "_configured_frames_dir", lambda: tmp_path)

    panel._derive_sun_elevation()
    panel.apply_to_draft(draft)

    assert draft.sun_elevation_deg == pytest.approx(63.2)
    assert draft.sun_elevation_from_frames is True
    assert "minimum" in panel._sun_note.text().lower()
