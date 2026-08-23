"""Tests for tnv.pair_check — the CLI that turns an SD card into a verdict.

The judgment is tested in test_probe_pairing; these cover the plumbing that
feeds it, which is where the silent-wrong-answer risks live: parsing a probe
log, picking the module under the optical axis, and refusing to invent the
probe's timezone.

Synthetic throughout — CI cannot see an SD card.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from tnv.pair_check import _module_temp_at_centre, cli, read_probe_csv


# --------------------------------------------------------------------------- #
# probe log parsing
# --------------------------------------------------------------------------- #

def _csv(tmp_path, text, name="probe.csv"):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def test_reads_epoch_seconds_rows(tmp_path):
    s = read_probe_csv(_csv(tmp_path, "0,50.0\n8,51.0\n"), utc_offset_s=0.0)
    assert [(x.t_s, x.temp_c) for x in s] == [(0.0, 50.0), (8.0, 51.0)]


def test_reads_iso_timestamps(tmp_path):
    s = read_probe_csv(
        _csv(tmp_path, "2026-08-25T18:40:00,50.0\n2026-08-25T18:40:08,51.0\n"),
        utc_offset_s=0.0,
    )
    expected = datetime(2026, 8, 25, 18, 40, tzinfo=timezone.utc).timestamp()
    assert s[0].t_s == pytest.approx(expected)
    assert s[1].t_s == pytest.approx(expected + 8)


def test_the_offset_shifts_every_sample(tmp_path):
    """This is the argument that stops the wrong frames being compared, so it
    has to actually move the trace."""
    s = read_probe_csv(_csv(tmp_path, "0,50.0\n8,51.0\n"), utc_offset_s=3600.0)
    assert [x.t_s for x in s] == [3600.0, 3608.0]


def test_a_header_row_is_skipped_not_parsed_as_data(tmp_path):
    s = read_probe_csv(_csv(tmp_path, "time,temp_c\n0,50.0\n"), utc_offset_s=0.0)
    assert len(s) == 1 and s[0].temp_c == 50.0


def test_unparseable_rows_are_dropped_rather_than_poisoning_the_trace(tmp_path):
    s = read_probe_csv(
        _csv(tmp_path, "0,50.0\nnonsense,also-nonsense\n\n8,51.0\n"),
        utc_offset_s=0.0,
    )
    assert len(s) == 2


def test_a_bom_does_not_break_the_first_row(tmp_path):
    """Excel writes UTF-8 with a BOM, and an operator will export from Excel."""
    p = tmp_path / "bom.csv"
    p.write_bytes(b"\xef\xbb\xbftime,temp_c\r\n0,50.0\r\n")
    assert len(read_probe_csv(p, utc_offset_s=0.0)) == 1


# --------------------------------------------------------------------------- #
# picking the module under the optical axis
# --------------------------------------------------------------------------- #

class _Crop:
    def __init__(self, cx, cy):
        self.cx, self.cy = cx, cy


def test_picks_the_module_nearest_the_frame_centre(monkeypatch):
    import numpy as np

    import tnv.pair_check as pc

    picked = {}

    def fake_crop_to_array(arr, crop, **kw):
        picked["crop"] = crop
        return np.full((4, 4), 42.0, dtype=np.float32)

    monkeypatch.setattr(
        "ml.inference.solar.thermal.module_crops.crop_to_array", fake_crop_to_array
    )
    temp = pc._module_temp_at_centre(
        np.zeros((512, 640), dtype=np.float32),
        [_Crop(320, 256), _Crop(60, 60)],
    )
    assert temp == pytest.approx(42.0)
    assert (picked["crop"].cx, picked["crop"].cy) == (320, 256)


def test_returns_None_when_nothing_sits_under_the_axis():
    """🔴 A real outcome — the hover drifted off the marked module, or the
    segmenter found nothing there. Must not silently fall back to a module
    several rows away, which would compare the probe against a different panel.
    """
    import numpy as np

    assert _module_temp_at_centre(
        np.zeros((512, 640), dtype=np.float32), [_Crop(5, 5), _Crop(635, 507)]
    ) is None


def test_returns_None_when_the_segmenter_found_no_modules():
    import numpy as np

    assert _module_temp_at_centre(np.zeros((512, 640), dtype=np.float32), []) is None


# --------------------------------------------------------------------------- #
# CLI guards
# --------------------------------------------------------------------------- #

def test_missing_site_toml_is_an_error_not_a_traceback(tmp_path, capsys):
    (tmp_path / "frames").mkdir()
    rc = cli([str(tmp_path), "--frames", str(tmp_path / "frames")])
    assert rc == 2
    assert "site.toml" in capsys.readouterr().err


def test_no_frames_in_window_is_an_error(tmp_path, capsys):
    (tmp_path / "site.toml").write_text('[site]\nshort_id = "s"\n', encoding="utf-8")
    frames = tmp_path / "frames"
    frames.mkdir()
    rc = cli([str(tmp_path), "--frames", str(frames)])
    assert rc == 2
    assert "no frames" in capsys.readouterr().err


@pytest.mark.parametrize("csv_path,offset,expected", [
    ("probe.csv", 0.0, True),
    ("probe.csv", -18000.0, True),
    ("probe.csv", None, False),   # ⛔ a log with no stated zone is NOT "assume UTC"
    (None, 0.0, False),
    (None, None, False),
])
def test_the_probe_trace_needs_BOTH_a_log_and_a_stated_zone(csv_path, offset, expected):
    """⛔ The offset has no default on purpose. Supplying a probe log without
    saying what timezone it is in must not be treated as 'assume UTC' — that
    would compare the wrong frames while the run still looked complete.

    Note 0.0 is a REAL offset and must be honoured; only None means unstated.
    """
    from tnv.pair_check import use_probe_trace

    assert use_probe_trace(csv_path, offset) is expected
