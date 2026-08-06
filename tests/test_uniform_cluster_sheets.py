from __future__ import annotations

"""The cluster contact sheet — the operator-facing view of a fault too big to fit in a
frame.

The load-bearing behaviour is what the sheet REFUSES to say. A dead LBD covers ~100 m
and a frame covers 21 m, so the sheet is the only place the outage is visible as one
thing — which makes it exactly the place where a topology claim would be believed. It
must not make one without the site's own numbers (#489: no run length justifies
"full_string" by itself), and it must not let a truncated tile grid read as the whole
outage.
"""

import importlib.util
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "render_uniform_cluster_sheets.py"


def _mod():
    spec = importlib.util.spec_from_file_location("cluster_sheets", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


MOD = _mod()


# --------------------------------------------------------------------------
# Topology: reported only when supplied
# --------------------------------------------------------------------------

def test_no_topology_means_no_string_or_lbd_claim():
    """🔴 THE LOAD-BEARING TEST. 70 modules is 70 modules until the site says
    otherwise — naming it a string or an LBD is the over-claim #489 removed.

    The invariant is that no NUMBER is attached to a string or an LBD. Banning the
    words outright fails on the disclaimer itself ("no string/LBD claim"), which is
    the sentence doing the work — so match a quantity instead.
    """
    import re

    text = MOD._interpret(70, {})

    assert "topology not supplied" in text
    quantified = re.search(r"[\d.]+\s*(string|LBD)", text, re.IGNORECASE)
    assert quantified is None, f"unsupported topology claim: {quantified!r}"


def test_modules_per_string_alone_gives_strings_not_lbds():
    text = MOD._interpret(70, {"modules_per_string": 28})

    assert "2.5 string(s)" in text
    assert "LBD" not in text          # strings_per_lbd was not supplied


def test_both_numbers_give_the_lbd_reading_and_show_the_arithmetic():
    text = MOD._interpret(280, {"modules_per_string": 28, "strings_per_lbd": 5})

    assert "10.0 string(s) at 28 modules/string" in text
    assert "2.00 LBD(s) at 5 strings/LBD" in text


@pytest.mark.parametrize("bad", [{"modules_per_string": 0},
                                 {"modules_per_string": -3},
                                 {"modules_per_string": "28"}])
def test_a_nonsense_topology_value_is_treated_as_absent(bad, tmp_path):
    """A zero or a string in site.toml must not divide by itself into a claim."""
    import json

    (tmp_path / "site.toml").write_text(
        "[site]\n" + "\n".join(
            f"{k} = {json.dumps(v)}" for k, v in bad.items()), encoding="utf-8")

    assert MOD._load_topology(tmp_path) == {}
    assert "topology not supplied" in MOD._interpret(70, MOD._load_topology(tmp_path))


def test_topology_is_read_from_site_toml_when_valid(tmp_path):
    (tmp_path / "site.toml").write_text(
        "[site]\nmodules_per_string = 28\nstrings_per_lbd = 5\n", encoding="utf-8")

    assert MOD._load_topology(tmp_path) == {"modules_per_string": 28,
                                            "strings_per_lbd": 5}


def test_missing_site_dir_is_absent_not_an_error():
    assert MOD._load_topology(None) == {}
    assert MOD._load_topology(Path("no/such/dir")) == {}


# --------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------

def test_a_warm_module_is_visibly_brighter_than_its_healthy_neighbour():
    """🔴 THE POINT OF THE SHEET.

    First version stretched p2-p98 over the WHOLE frame. West Texas ground runs
    15-25 K hotter than a module, so nearly the entire greyscale went to desert and
    every panel landed in a narrow grey band — a +6 K outage rendered identical to a
    healthy module, and the operator had no way to check the detector. Anchoring on
    the panel median is what fixes it, so the test is stated in those terms: a fault
    must be SEPARATED from healthy panel, not merely present.
    """
    import numpy as np

    panel_median = 60.0
    frame = np.full((64, 64), panel_median, dtype=np.float32)
    frame[:, :20] = panel_median + 6.0        # the outage
    frame[:, 40:] = panel_median + 22.0       # hot ground

    grey = MOD._frame_to_grey(frame, panel_median)
    healthy = int(grey[:, 25:35].mean())
    faulted = int(grey[:, :20].mean())

    assert faulted - healthy > 80, (
        f"a +6 K fault must be plainly brighter than healthy panel "
        f"(healthy {healthy}, faulted {faulted})")
    assert grey[:, 40:].mean() > 250          # ground clips white, off-scale hot

    # The whole-frame stretch it replaced could not do this.
    naive = MOD._frame_to_grey(frame, None)
    assert int(naive[:, :20].mean()) - int(naive[:, 25:35].mean()) < 80


def test_the_baseline_is_rolling_so_a_fault_cannot_cancel_itself():
    """🔴🔴 THE SECOND FIX, and the one the arc keeps re-learning.

    Anchoring the display on a frame's OWN panel median looks right and fails on
    exactly the frames that matter: when the outage fills most of the panel area it
    drags that median up to meet itself, and a 70-module fault renders flat grey. Any
    fault larger than the normalisation window is invisible to that normalisation.

    Here frames 4-6 are almost entirely faulted (+7 K). The rolling baseline over
    their neighbours must stay near the HEALTHY level, not follow them up.
    """
    from types import SimpleNamespace

    healthy, fault = 60.0, 67.0
    obs = []
    for frame in range(30):
        hot = 4 <= frame <= 6
        for _ in range(20):
            obs.append(SimpleNamespace(
                frame_order=frame, median_temp_c=fault if hot else healthy))

    baselines = MOD.rolling_panel_baseline(obs, 30)

    assert len(baselines) == 30
    for frame in (4, 5, 6):
        assert baselines[frame] < healthy + 1.0, (
            f"frame {frame}: baseline {baselines[frame]:.1f} followed the fault up; "
            f"the outage would render invisible")
    # And with that anchor the faulted modules are plainly bright.
    import numpy as np

    grey = MOD._frame_to_grey(np.full((16, 16), fault, dtype=np.float32),
                              baselines[5])
    assert grey.mean() > 180


def test_a_frame_with_no_modules_does_not_drag_the_baseline_down():
    """A bare-ground frame contributes no panel median. Filling it with 0.0 would
    pull the rolling median through the floor for its whole neighbourhood."""
    from types import SimpleNamespace

    obs = [SimpleNamespace(frame_order=f, median_temp_c=60.0)
           for f in range(30) if f != 10
           for _ in range(5)]

    baselines = MOD.rolling_panel_baseline(obs, 30)

    assert all(b > 50.0 for b in baselines), baselines[:12]


def test_stretch_falls_back_when_there_is_no_panel_median():
    """An all-ground frame has no panel population; use the frame's own range rather
    than dividing by a number that does not exist."""
    import numpy as np

    arr = np.linspace(20.0, 60.0, 64 * 64, dtype=np.float32).reshape(64, 64)
    grey = MOD._frame_to_grey(arr, None)

    assert grey.dtype == np.uint8
    assert grey.min() == 0 and grey.max() == 255
    assert grey.flatten()[0] < grey.flatten()[-1]     # monotonic in temperature


def test_a_flat_frame_does_not_divide_by_zero():
    import numpy as np

    grey = MOD._frame_to_grey(np.full((32, 32), 45.0, dtype=np.float32))

    assert grey.shape == (32, 32)
    assert np.isfinite(grey).all()
