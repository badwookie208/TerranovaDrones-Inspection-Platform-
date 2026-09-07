"""The desk rehearsal must catch the failures it exists for.

A checker that only ever says "fine" is worse than no checker: it spends the
operator's trust before the flight rather than after. So every test here
constructs a specific failure and asserts the checker refuses — and there is a
control asserting a good file passes, without which "always refuses" would look
identical to "works".

The three failure modes are the ones that actually block a substation run, and
all three are properties of the real reader rather than guesses about it:

* ``_pose_at`` refuses to extrapolate outside the telemetry window;
* ``_read_telemetry`` raises on one malformed row rather than skipping it;
* ``rtk_fix`` is per-sample and anything unrecognised counts as NOT fixed,
  while ``rtk_lost`` is a BLOCKING flag.

⚠️ The checker calls the real parser and the real pose interpolation. A
reimplementation would drift, and a checker that passes while the pipeline
fails is the exact failure it is meant to prevent.
"""

import shutil
from pathlib import Path

import pytest

from tnv.substation_telemetry_check import check_site, render


REPO_ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = REPO_ROOT / "sites" / "example-substation-2026-05-22"

HEADER = ("t_utc,lat,lon,alt_m_wgs84,yaw,pitch,roll,rtk_fix,bay_name,"
          "horizontal_accuracy_m,vertical_accuracy_m")


def _rows(start_s: int, count: int, rtk: str = "1") -> str:
    """1 Hz telemetry from 2026-05-22T08:00:00Z + start_s."""
    out = [HEADER]
    for i in range(count):
        t = f"2026-05-22T08:00:{start_s + i:02d}Z"
        out.append(f"{t},31.95,-102.13,20.0,12.0,-90.0,0.0,{rtk},Bay 4,0.02,0.03")
    return "\n".join(out) + "\n"


def _plant_frame(site_dir: Path, when: str = "2026:05:22 08:00:02") -> None:
    """Replace the fixture's 0-byte placeholder with a frame that has EXIF.

    🔴 Without this the rtk tests below passed for the WRONG REASON. The
    shipped example's thermal image is an empty file, so every frame was
    blocked at "no readable capture time" and never reached the rtk check at
    all — mutation testing caught it: deleting the entire rtk branch left all
    22 tests green.

    A test that cannot reach the code it names is not testing it.
    """
    from PIL import Image
    target = site_dir / "raw" / "thermal" / "IR_0001.JPG"
    im = Image.new("RGB", (8, 8), (10, 10, 10))
    exif = im.getexif()
    exif[306] = when                                    # Image DateTime
    exif.get_ifd(0x8769)[36867] = when                  # EXIF DateTimeOriginal
    im.save(target, exif=exif)


@pytest.fixture
def site(tmp_path):
    dest = tmp_path / "substation-site"
    shutil.copytree(EXAMPLE, dest)
    return dest


@pytest.fixture
def site_with_frame(tmp_path):
    """A site whose single frame has a capture time inside the 1 Hz window."""
    dest = tmp_path / "substation-site-real"
    shutil.copytree(EXAMPLE, dest)
    _plant_frame(dest)
    return dest


def _write_telemetry(site_dir: Path, text: str) -> None:
    (site_dir / "raw" / "telemetry" / "flight_log.csv").write_text(
        text, encoding="utf-8")


# --------------------------------------------------------------------------
# The parse layer
# --------------------------------------------------------------------------

def test_a_missing_telemetry_file_is_reported_not_ignored(site):
    (site / "raw" / "telemetry" / "flight_log.csv").unlink()
    report = check_site(site)
    assert not report.would_run
    assert "not found" in report.parse_error


def test_a_malformed_row_is_reported_with_the_parser_s_own_message(site):
    """`_read_telemetry` raises rather than skipping, deliberately: a dropped
    row silently widens the interpolation gap either side of it."""
    _write_telemetry(site, _rows(0, 4).replace("31.95", "not-a-number", 1))
    report = check_site(site)
    assert not report.would_run
    assert "ValueError" in report.parse_error


def test_an_empty_telemetry_file_is_refused(site):
    _write_telemetry(site, HEADER + "\n")
    report = check_site(site)
    assert not report.would_run


def test_the_required_columns_are_named_in_the_refusal(site):
    """The person reading this has to build the file. Naming the schema is
    the difference between an error and an instruction."""
    (site / "raw" / "telemetry" / "flight_log.csv").unlink()
    text = render(check_site(site))
    for column in ("t_utc", "lat", "lon", "alt_m_wgs84", "yaw", "pitch",
                   "roll", "rtk_fix"):
        assert column in text


# --------------------------------------------------------------------------
# The rtk_fix trap — the likeliest way a real flight yields nothing
# --------------------------------------------------------------------------

@pytest.mark.parametrize("token", ["", "0", "no", "float", "RTK_FLOAT", "n/a"])
def test_an_unrecognised_rtk_token_blocks_a_frame_that_otherwise_resolves(
    site_with_frame, token
):
    """The likeliest way a real substation flight yields nothing.

    `rtk_lost` is BLOCKING and the parser defaults anything it does not
    recognise to NOT fixed. A CSV whose fix column says "float", or is simply
    blank, produces zero detections from a flight that went perfectly.

    The frame here has a real capture time inside the window, so it reaches
    the rtk check instead of failing earlier — see `_plant_frame`.
    """
    _write_telemetry(site_with_frame, _rows(0, 5, rtk=token))
    report = check_site(site_with_frame)
    assert report.rtk_fixed_samples == 0
    assert not report.would_run
    assert report.frames, "the frame must resolve far enough to be judged"
    assert any("RTK" in f.reason for f in report.blocked_frames), (
        [f.reason for f in report.frames]
    )


@pytest.mark.parametrize("token", ["1", "true", "yes", "fixed", "rtk_fixed"])
def test_an_accepted_rtk_token_lets_the_frame_through(site_with_frame, token):
    """The control. Without it, "blocks everything" and "works correctly" are
    the same observation."""
    _write_telemetry(site_with_frame, _rows(0, 5, rtk=token))
    report = check_site(site_with_frame)
    assert report.rtk_fixed_samples == 5
    assert report.would_run
    assert all(f.ok for f in report.frames), [f.reason for f in report.frames]


def test_a_frame_outside_the_window_is_blocked_by_the_window(site_with_frame):
    """`_pose_at` refuses to extrapolate, so one uncovered frame stops the
    run. The frame is at 08:00:02; this window starts at 08:00:30."""
    _write_telemetry(site_with_frame, _rows(30, 5))
    report = check_site(site_with_frame)
    assert not report.would_run
    assert any("outside" in f.reason or "telemetry window" in f.reason
               for f in report.blocked_frames), (
        [f.reason for f in report.frames]
    )


def test_the_refusal_lists_the_accepted_tokens(site):
    (site / "raw" / "telemetry" / "flight_log.csv").unlink()
    text = render(check_site(site))
    assert "rtk_fixed" in text and "fixed" in text


# --------------------------------------------------------------------------
# The window
# --------------------------------------------------------------------------

def test_the_reported_window_matches_the_file(site):
    _write_telemetry(site, _rows(10, 5))
    report = check_site(site)
    assert report.sample_count == 5
    assert report.window_start.startswith("2026-05-22T08:00:10")
    assert report.window_end.startswith("2026-05-22T08:00:14")


def test_a_frame_outside_the_window_is_named_as_blocked(site):
    """`_pose_at` refuses to extrapolate — correctly, since a clamped pose is
    well-formed and wrong, and findings are reported against a named bay. The
    cost is that one uncovered frame stops the whole run, which is exactly the
    thing worth discovering at a desk."""
    _write_telemetry(site, _rows(0, 4))
    report = check_site(site)
    # The fixture's thermal image is a 0-byte placeholder with no EXIF, so it
    # cannot resolve a capture time — a different refusal, and still a refusal.
    assert not report.would_run
    assert report.blocked_frames


# --------------------------------------------------------------------------
# The rendering
# --------------------------------------------------------------------------

def test_the_output_says_what_to_do_not_only_what_is_wrong(site):
    (site / "raw" / "telemetry" / "flight_log.csv").unlink()
    text = render(check_site(site))
    assert "REFUSED" in text
    assert "must carry these columns" in text


def test_blocked_frames_are_grouped_by_reason(site):
    """1,400 frames failing the same way is one problem. Listing it 1,400
    times hides the second problem underneath it."""
    _write_telemetry(site, _rows(0, 4, rtk="0"))
    text = render(check_site(site))
    assert "BLOCKED:" in text
    # One grouped line, not one line per frame.
    assert text.count("frame(s):") <= 3


def test_the_exit_code_distinguishes_usable_from_useless(site, capsys):
    """Usable as a pre-travel gate in a script, not only by eye."""
    from tnv.substation_telemetry_check import cli
    (site / "raw" / "telemetry" / "flight_log.csv").unlink()
    assert cli([str(site)]) == 1
    capsys.readouterr()


def test_a_site_without_a_toml_exits_two_rather_than_crashing(tmp_path, capsys):
    from tnv.substation_telemetry_check import cli
    assert cli([str(tmp_path)]) == 2
    capsys.readouterr()
