from __future__ import annotations

"""The Flight data panel — where this flight's photos came from.

⛔ There was no photo-folder field anywhere in the GUI. The intake draft carried
three DJI Terra export paths and nothing for an SD card, so
`[detect.rjpeg_frame].frames_dir` could only ever be hand-written into
site.toml — an SD-card inspection could not be created through the app at all.

Meanwhile `tnv/detect.py` told the operator to "go to Flight data", naming a
panel that did not exist. The one instruction the operator was given could not
be followed.
"""

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from terranova_operator.screens.intake_panels.flight_data import (
    FlightDataPanel,
    describe_frames_folder,
)
from terranova_operator.services.intake_draft import (
    IntakeDraft,
    preview_site_toml,
)


# ---------------------------------------------------------------------------
# The echo — every failure is NAMED, never rendered as an empty count
# ---------------------------------------------------------------------------

def test_nothing_chosen_says_so(tmp_path):
    assert describe_frames_folder("") == "No folder chosen yet."
    assert describe_frames_folder("   ") == "No folder chosen yet."


def test_a_missing_folder_is_not_reported_as_zero_photos(tmp_path):
    """"0 photos" would look identical for a wrong drive letter, an unreadable
    card and a genuinely empty folder — three problems, three different fixes."""
    msg = describe_frames_folder(str(tmp_path / "nope"))
    assert "does not exist" in msg


def test_a_file_is_not_a_folder(tmp_path):
    f = tmp_path / "DJI_0001.JPG"
    f.write_bytes(b"x")
    assert "not a folder" in describe_frames_folder(str(f))


def test_an_empty_folder_points_at_DCIM(tmp_path):
    d = tmp_path / "empty"
    d.mkdir()
    msg = describe_frames_folder(str(d))
    assert "No photos" in msg and "DCIM" in msg


def test_a_real_pair_is_counted(tmp_path):
    d = tmp_path / "100MEDIA"
    d.mkdir()
    for i in range(3):
        (d / f"DJI_{i:04d}.JPG").write_bytes(b"x")
        (d / f"DJI_{i:04d}_T.JPG").write_bytes(b"x")
    msg = describe_frames_folder(str(d))
    assert "6 photos" in msg
    assert "3 thermal" in msg and "3 visible" in msg


def test_a_visible_only_flight_is_called_out(tmp_path):
    """⭐ The failure that has already cost a real sortie: flown with the
    thermal payload off. The operator must learn that here, at intake, not
    after an hour of Detect."""
    d = tmp_path / "100MEDIA"
    d.mkdir()
    for i in range(4):
        (d / f"DJI_{i:04d}.JPG").write_bytes(b"x")
    msg = describe_frames_folder(str(d))
    assert "none are thermal" in msg
    assert "payload off" in msg


# ---------------------------------------------------------------------------
# The panel round-trips the draft
# ---------------------------------------------------------------------------

def test_the_panel_round_trips_the_folder(qtbot, tmp_path):
    panel = FlightDataPanel()
    qtbot.addWidget(panel)

    draft = IntakeDraft(frames_dir=str(tmp_path / "100MEDIA"))
    panel.populate_from_draft(draft)
    assert panel._frames_edit.text() == str(tmp_path / "100MEDIA")

    panel._frames_edit.setText(r"D:\DCIM\101MEDIA")
    out = IntakeDraft()
    panel.apply_to_draft(out)
    assert out.frames_dir == r"D:\DCIM\101MEDIA"


def test_the_echo_updates_with_the_text(qtbot, tmp_path):
    d = tmp_path / "100MEDIA"
    d.mkdir()
    (d / "DJI_0001.JPG").write_bytes(b"x")
    (d / "DJI_0001_T.JPG").write_bytes(b"x")

    panel = FlightDataPanel()
    qtbot.addWidget(panel)
    assert "No folder chosen" in panel._echo_label.text()
    panel._frames_edit.setText(str(d))
    assert "2 photos" in panel._echo_label.text()


# ---------------------------------------------------------------------------
# It reaches site.toml — the whole point
# ---------------------------------------------------------------------------

def test_the_folder_promotes_into_the_block_detect_reads(tmp_path):
    """An SD-card inspection created entirely in the GUI must produce a
    site.toml detect can run. This is the assertion that says the panel is
    wired to something, not just rendering."""
    draft = IntakeDraft(
        customer_slug="acme",
        short_id="s1",
        flight_date="2026-09-14",
        frames_dir=r"D:\DCIM\100MEDIA",
    )
    out = preview_site_toml(tmp_path, draft)
    detect = out["detect"]
    assert detect["source_type"] == "rjpeg_frame"
    assert detect["rjpeg_frame"]["frames_dir"] == r"D:\DCIM\100MEDIA"


def test_a_terra_site_is_unaffected(tmp_path):
    """A Terra ortho still wins source_type — the frames field is additive,
    not a behaviour change for ortho-sourced sites."""
    draft = IntakeDraft(
        customer_slug="acme",
        short_id="s1",
        radiometric_tif_path=r"C:\terra\result.tif",
    )
    out = preview_site_toml(tmp_path, draft)
    assert out["detect"]["source_type"] == "validated_ortho"


def test_neither_source_still_writes_no_source_type(tmp_path):
    """source_type is never GUESSED: with no ortho and no folder the block is
    written without one, so detect's error names the missing piece instead of
    this code inventing a path."""
    draft = IntakeDraft(customer_slug="acme", short_id="s1")
    out = preview_site_toml(tmp_path, draft)
    assert "source_type" not in (out.get("detect") or {})


def test_the_folder_survives_a_save_and_reload(tmp_path):
    from terranova_operator.services.intake_draft import load_draft, save_draft

    draft = IntakeDraft(
        customer_slug="acme", short_id="s1", frames_dir=r"D:\DCIM\100MEDIA"
    )
    save_draft(tmp_path, draft)
    assert load_draft(tmp_path, "s1").frames_dir == r"D:\DCIM\100MEDIA"


# ---------------------------------------------------------------------------
# The message and the panel cannot drift apart
# ---------------------------------------------------------------------------

def test_detect_sends_the_operator_to_a_panel_that_exists():
    """🔴 `tnv/detect.py` names this panel in the error an operator actually
    sees. For years it named a screen that did not exist, so the instruction
    could not be followed. Renaming the panel must break this test."""
    from terranova_operator.screens.inspection_intake import InspectionIntakeScreen  # noqa: F401
    import tnv.detect as detect_mod
    import inspect

    source = inspect.getsource(detect_mod)
    assert FlightDataPanel.section_title in source, (
        f"detect.py no longer names {FlightDataPanel.section_title!r}"
    )
