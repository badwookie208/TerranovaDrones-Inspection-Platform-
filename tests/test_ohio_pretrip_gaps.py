"""Three things that bite on the Ohio substation trip, not at the desk.

Each one is invisible until an operator is standing in a de-energized yard
with no way to fix it.

**1. A telemetry CSV saved from Excel crashes with a misleading error.**
`thermal.py::_read_telemetry` opened the file as plain ``utf-8``. Excel's
"CSV UTF-8 (Comma delimited)" — its default when you choose UTF-8 — writes a
byte-order mark, and under ``utf-8`` that BOM lands inside the first header
NAME. `DictReader`'s first key becomes ``'\\ufefft_utc'`` and ``raw["t_utc"]``
raises ``KeyError`` on line 2.

⛔ The surfaced message is *"line 2 is not a valid telemetry row ('t_utc').
Required columns: t_utc, lat, lon, ..."* — and the BOM is invisible in Notepad
and in Excel. The operator compares their header against the printed
requirement, sees an exact match, and has no next move. On the file the
substation checklist itself calls the trip-killer.

⚠️ `tnv/pair_check.py` and `tnv/terra_ingest.py` already read ``utf-8-sig``.
The two readers that had it read MACHINE-written files; the two that did not
read OPERATOR-written ones — the encoding was right everywhere it mattered
least.

**2. The wizard offered two modalities that cannot run.** `uv_corona` and
`visual_rgb` are wholly unimplemented at the image reader, so a flight flown
for either produces nothing at all.

**3. The one tool built to rehearse the trip-killer was not named anywhere in
the checklist**, which told the operator to eyeball the CSV by hand instead.
"""

import csv
import io
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


# --------------------------------------------------------------------------
# 1. The BOM
# --------------------------------------------------------------------------

#: ⛔ THE REAL SCHEMA, copied from `_read_telemetry`'s own error message rather
#: than from memory. The first draft of this fixture invented `yaw_deg` /
#: `pitch_deg` / `roll_deg`, and the test then failed with `KeyError: 'yaw'` —
#: which looks EXACTLY like the BOM bug it was written to catch. A fixture that
#: fails the same way as the defect cannot tell you whether the fix worked.
_HEADER = ("t_utc,lat,lon,alt_m_wgs84,yaw,pitch,roll,rtk_fix\n"
           "2026-09-01T12:00:00Z,40.10,-83.00,300.0,0,0,0,1\n"
           "2026-09-01T12:00:01Z,40.10,-83.00,300.0,0,0,0,1\n")


def test_the_bom_really_does_break_dictreader():
    """⛔ THE CONTROL. Everything below assumes this failure mode is real; if
    Python's csv module ever strips the BOM itself, the fixes become
    unnecessary and these tests would otherwise pass for the wrong reason."""
    text = _HEADER.encode("utf-8-sig").decode("utf-8")
    first = next(iter(csv.DictReader(io.StringIO(text))))
    assert list(first)[0] != "t_utc", (
        "a BOM no longer corrupts the first header name")
    with pytest.raises(KeyError):
        first["t_utc"]


def test_a_telemetry_csv_saved_from_excel_parses(tmp_path):
    """🔴 THE TRIP-KILLER. Same bytes Excel writes for "CSV UTF-8"."""
    from thermography.extract.substation.thermal import _read_telemetry

    p = tmp_path / "telemetry.csv"
    p.write_bytes(_HEADER.encode("utf-8-sig"))
    rows = _read_telemetry(p)
    assert len(rows) == 2


def test_a_plain_utf8_telemetry_csv_still_parses(tmp_path):
    """⛔ `utf-8-sig` must not have broken the file that was already working."""
    from thermography.extract.substation.thermal import _read_telemetry

    p = tmp_path / "telemetry.csv"
    p.write_bytes(_HEADER.encode("utf-8"))
    assert len(_read_telemetry(p)) == 2


def test_both_encodings_produce_identical_rows(tmp_path):
    """The BOM is a file-format artefact, not data. It must leave no trace in
    the parsed result — a first timestamp that differs by one character would
    propagate into every pose interpolation."""
    from thermography.extract.substation.thermal import _read_telemetry

    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    a.write_bytes(_HEADER.encode("utf-8"))
    b.write_bytes(_HEADER.encode("utf-8-sig"))
    assert _read_telemetry(a) == _read_telemetry(b)


@pytest.mark.parametrize("module_path,symbol", [
    ("thermography/extract/substation/thermal.py", "_read_telemetry"),
    ("tnv/customer_pdf/flight_log.py", "from_csv"),
])
def test_every_operator_written_csv_reader_tolerates_a_bom(module_path, symbol):
    """⛔ THE DRIFT GUARD, over the READERS rather than one call site. A new
    reader of an operator-supplied CSV added with plain `utf-8` reintroduces
    this in a place nobody looks."""
    src = (REPO / module_path).read_text(encoding="utf-8")
    assert 'encoding="utf-8-sig"' in src, (
        "%s reads an operator-supplied CSV without BOM tolerance" % module_path)


# --------------------------------------------------------------------------
# 2. The wizard offered flights that cannot produce anything
# --------------------------------------------------------------------------

def test_only_implemented_modalities_are_offered():
    from tnv.wizard.substation_defaults import (
        IMPLEMENTED_SUBSTATION_MODALITIES,
        SUBSTATION_MODALITIES,
    )

    assert IMPLEMENTED_SUBSTATION_MODALITIES == ("thermal_radiometric",)
    # The vocabulary is unchanged: gating the PROMPT is not removing the
    # modality. A hand-authored site.toml may still name either.
    assert set(IMPLEMENTED_SUBSTATION_MODALITIES) < set(SUBSTATION_MODALITIES)


@pytest.mark.parametrize("modality,module,symbol", [
    ("visual_rgb", "thermography.extract.substation.visual_rgb",
     "_read_visual_image"),
    ("uv_corona", "thermography.extract.substation.uv_corona", "_read_uv_video"),
])
def test_the_unavailable_list_matches_the_actual_stubs(modality, module,
                                                       symbol):
    """⭐ THE ANTI-DRIFT MECHANISM, and the reason the list can be data rather
    than a runtime probe. If somebody implements one of these and forgets to
    add it to `IMPLEMENTED_SUBSTATION_MODALITIES`, this fails and says so —
    the list cannot quietly under-report what the platform can do.
    """
    import importlib
    import inspect

    from tnv.wizard.substation_defaults import IMPLEMENTED_SUBSTATION_MODALITIES

    fn = getattr(importlib.import_module(module), symbol)
    still_a_stub = "raise NotImplementedError" in inspect.getsource(fn)

    if not still_a_stub:
        assert modality in IMPLEMENTED_SUBSTATION_MODALITIES, (
            "%s.%s is implemented now — add %r to "
            "IMPLEMENTED_SUBSTATION_MODALITIES so the wizard offers it"
            % (module, symbol, modality))
    else:
        assert modality not in IMPLEMENTED_SUBSTATION_MODALITIES, (
            "the wizard offers %r but %s.%s raises NotImplementedError on the "
            "first file" % (modality, module, symbol))


def test_the_unavailable_ones_are_named_not_hidden():
    """An operator who came to fly corona must learn WHY it is unavailable.
    A missing option reads as a version problem."""
    from tnv.wizard.substation_defaults import UNIMPLEMENTED_MODALITY_NOTE

    assert "uv_corona" in UNIMPLEMENTED_MODALITY_NOTE
    assert "visual_rgb" in UNIMPLEMENTED_MODALITY_NOTE
    assert "thermal_radiometric" in UNIMPLEMENTED_MODALITY_NOTE, (
        "the note says what is broken but not what to fly instead")


def test_the_prompt_reads_the_implemented_list():
    import inspect

    from tnv.wizard import substation

    src = inspect.getsource(substation._collect_answers)
    assert "choices=IMPLEMENTED_SUBSTATION_MODALITIES" in src


# --------------------------------------------------------------------------
# 3. The checklist did not name the tool built for its own trip-killer
# --------------------------------------------------------------------------

_CHECKLIST = REPO / "docs" / "operator" / "substation-first-flight-checklist.md"


@pytest.mark.skipif(not _CHECKLIST.is_file(), reason="checklist not present")
def test_the_checklist_names_the_rehearsal_command():
    """🔴 `tnv substation-telemetry-check` runs the REAL parser and the REAL
    pose interpolation against a candidate CSV — it exists precisely to catch
    this at the desk, and it found the #798 double-extraction bug on its first
    real run. The checklist described the failure in prose and told the
    operator to eyeball "frame one and frame N against the CSV's first and
    last t_utc" by hand.
    """
    body = _CHECKLIST.read_text(encoding="utf-8")
    assert "substation-telemetry-check" in body, (
        "the checklist rehearses the trip-killer by hand while the command "
        "built for it goes unmentioned")


@pytest.mark.skipif(not _CHECKLIST.is_file(), reason="checklist not present")
def test_the_checklist_warns_about_the_encoding():
    """The fix makes the platform tolerant; the checklist still has to tell an
    operator what to save, because the next tool to read a CSV may not be."""
    body = _CHECKLIST.read_text(encoding="utf-8").lower()
    assert "utf-8" in body and ("bom" in body or "byte-order" in body)


def test_the_rehearsal_command_actually_exists():
    """⛔ A checklist naming a command that does not run is worse than one
    that names none."""
    r = subprocess.run(
        [sys.executable, "-m", "tnv", "substation-telemetry-check", "--help"],
        cwd=REPO, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, (r.stdout + r.stderr)[-800:]
