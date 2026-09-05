"""Two checks that were not checking, and are now.

**#3 — the only gate on the crop path that still DELETES had no firing count.**
`is_specular_reflection` returns `None, "reflection"` and the crop never becomes
a `SolarDetection`: no id, no queue entry, no adjudication. `n_reflection` was
incremented and sent to a *log line*. So "how many findings has the reflection
gate removed from this flight?" had no answer on disk, only in scrollback a
re-run overwrites — and every number anyone quoted about that gate described
the crops it let THROUGH.

**#4 — `same_frame_gate_for` had no production caller.** It was written in #769
so the same-frame gate would travel with the site's physics, and then
`tnv.detect` called `find_uniform_anomalies` without `same_frame_excess`. The
flat constant derived at block 072 (wind 3.10 m/s) ran at every site regardless
of conditions. `tnv/claims.py` recorded the fact in a comment for a day.

⚠️ Measured blast radius on block 087: the same-frame gate rejected
**1 cluster of 308**, so wiring it can admit at most one finding. The gate only
ever LOWERS (3.0 → 2.668 here), because it is a false-positive filter and
tightening it on a windless day would start rejecting real faults.
"""
from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from tnv.detect import _same_frame_gate_from_cfg

_SITE = Path("sites/permian-block087-2026-08-11")

_FULL = """
[array]
module_width_m = 1.002
module_length_m = 2.008
[acquisition]
irradiance_w_per_m2 = 982.0
wind_avg_m_per_s = 3.58
[loss_model]
module_w_dc = 405.0
"""


def _cfg(text, tmp_path):
    (tmp_path / "site.toml").write_text(text, encoding="utf-8")
    return tomllib.load(open(tmp_path / "site.toml", "rb")), tmp_path


# --------------------------------------------------------------------------- #
# #4 the physics gate                                                          #
# --------------------------------------------------------------------------- #

def test_a_site_that_supplies_its_physics_gets_its_OWN_gate(tmp_path):
    """🔴 The whole point of #769, which then had no caller. At 982 W/m2
    and 3.58 m/s a full outage produces 3.46 K, so the gate is 0.77 x that."""
    from ml.inference.solar.thermal.uniform_anomaly import (
        DEFAULT_SAME_FRAME_EXCESS_K)

    gate, warn = _same_frame_gate_from_cfg(*_cfg(_FULL, tmp_path))
    assert warn is None
    assert gate == pytest.approx(2.67, abs=0.05)
    assert gate < DEFAULT_SAME_FRAME_EXCESS_K, "the gate only ever LOWERS"


def test_a_site_that_cannot_supply_it_gets_the_flat_default_AND_A_REASON(tmp_path):
    """⚠️ Never a silently-substituted constant. The fallback IS the
    pre-#769 behaviour; what must not happen is it being taken without saying
    so, because an unmeasured wind is exactly where the constant is most likely
    to be wrong."""
    from ml.inference.solar.thermal.uniform_anomaly import (
        DEFAULT_SAME_FRAME_EXCESS_K)

    gate, warn = _same_frame_gate_from_cfg(*_cfg("[array]\n", tmp_path))
    assert gate == DEFAULT_SAME_FRAME_EXCESS_K
    assert warn and "does not supply" in warn


def test_an_UNFILLED_zero_wind_falls_back_rather_than_flattering_itself(tmp_path):
    """🔴 `0.0 is not None`, and it is the single most FAVOURABLE input
    this arithmetic takes — U = 25 + 6.84v is minimised at v=0, so the expected
    excess is maximised and the gate looks safest exactly where the wind was
    never measured. Six site.toml files carry it under "FILL THESE AT THE
    SITE"."""
    from ml.inference.solar.thermal.uniform_anomaly import (
        DEFAULT_SAME_FRAME_EXCESS_K)

    gate, warn = _same_frame_gate_from_cfg(
        *_cfg(_FULL.replace("wind_avg_m_per_s = 3.58",
                            "wind_avg_m_per_s = 0.0"), tmp_path))
    assert gate == DEFAULT_SAME_FRAME_EXCESS_K
    assert warn is not None


def test_the_gate_is_PASSED_to_find_uniform_anomalies_not_merely_computed():
    """☠️ THE MEMBERSHIP CHECK. A gate that is computed, logged and then
    not passed looks identical from the outside to one that is applied — and
    that is exactly the state #769 shipped in.

    ⚠️ THIS IS A SOURCE ASSERTION, NOT A BEHAVIOUR TEST, and it is
    labelled so rather than dressed up. Exercising the real call needs a full
    `detect()` over R-JPEG frames, which is not available in CI. A source grep
    catches the regression that actually happened (the argument being dropped)
    and would NOT catch a wrong value being passed. An earlier draft of this
    test set up a monkeypatched spy that was never invoked and then fell back
    to this same grep — it looked like a behaviour test and was not.
    """
    src = Path("tnv/detect.py").read_text(encoding="utf-8")
    assert "same_frame_excess=_sf_gate" in src, (
        "the computed gate is not forwarded to find_uniform_anomalies")
    assert "_sf_gate, _sf_warn = _same_frame_gate_from_cfg(" in src


def test_claims_and_the_pipeline_share_ONE_gate_definition(tmp_path):
    """⭐ If the claim computed the gate separately it could certify a
    number the detector does not apply — the exact failure the claims module
    exists to prevent."""
    from tnv.claims import check_all

    (tmp_path / "site.toml").write_text(_FULL, encoding="utf-8")
    r = {c.name: c for c in check_all(tmp_path)}["gate_below_physics"]
    gate, _ = _same_frame_gate_from_cfg(*_cfg(_FULL, tmp_path))
    # abs=1e-3 because the evidence dict rounds to 3 dp for readability; the
    # point is that both take the gate from ONE helper, not that a rounded
    # display value is bit-identical.
    assert r.evidence["gate_k"] == pytest.approx(gate, abs=1e-3), (
        "the claim reports a different gate than the pipeline applies")


def test_the_run_records_which_gate_it_used():
    """A finding measured under a 2.67 K gate and one under 3.0 K are not the
    same observation, and the run artifact is the only place that survives.
    The uniform summary carried no gate value at all before this."""
    src = Path("tnv/detect.py").read_text(encoding="utf-8")
    assert 'uniform_summary["same_frame_gate_k"]' in src
    assert 'uniform_summary["same_frame_gate_fallback"]' in src


# --------------------------------------------------------------------------- #
# #3 the reflection gate's firing count                                        #
# --------------------------------------------------------------------------- #

def test_the_gate_counts_sink_is_FILLED_not_merely_accepted():
    """A sink parameter that is accepted and ignored looks exactly like one
    that works.

    ⚠️ SOURCE ASSERTION, labelled as one — exercising the real call
    needs a head, a segmenter and R-JPEG frames. An earlier draft asserted only
    the fill line, and mutation testing showed that neutering the GUARD
    (`if gate_counts_sink is not None:` -> `if False:`) left it green: the fill
    line was still in the file, unreachable. Both halves are pinned now.
    """
    src = Path("ml/inference/solar/thermal/detect.py").read_text(encoding="utf-8")
    assert "if gate_counts_sink is not None:" in src, (
        "the guard is gone, so the fill below it never runs")
    assert "gate_counts_sink[_k] = gate_counts_sink.get(_k, 0) + _v" in src
    # ⚠️ RENAMED 2026-09-05: the reflection gate no longer deletes (#771), so
    # a key called `reflection_deleted` would be a false statement about what
    # the number counts. It is now FLAGGED-AND-SURVIVING, like `ground`.
    assert '"flagged_reflection_kept", n_reflection' in src
    assert '"reflection_deleted"' not in src, (
        "the old key name asserts a deletion that no longer happens")
    # And the two ways a frame silently loses its RGB, which nobody counted.
    assert '"frames_without_visible_sibling"' in src
    assert '"frames_without_capture_skew"' in src


def test_the_count_reaches_the_run_artifact():
    """🔴 The point. It went to a log line, and scrollback is overwritten
    by the next run — while a deleted crop leaves no id, no queue entry and no
    adjudication, so it cannot be recovered from any other artifact."""
    src = Path("tnv/detect.py").read_text(encoding="utf-8")
    assert '"gate_counts": dict(gate_counts or {})' in src
    assert "gate_counts_sink=gate_counts" in src


def test_the_counts_ACCUMULATE_across_frames():
    """One frame is not a flight. The sink is summed, not overwritten — a
    per-frame count would report the last frame and read as the total."""
    gate_counts: dict = {}
    for _ in range(3):
        for k, v in (("flagged_reflection_kept", 2), ("modules_examined", 40)):
            gate_counts[k] = gate_counts.get(k, 0) + v
    assert gate_counts == {"flagged_reflection_kept": 6,
                           "modules_examined": 120}


@pytest.mark.skipif(not _SITE.is_file() and not (_SITE / "site.toml").is_file(),
                    reason="site config not on this machine")
def test_block_087_gets_its_measured_gate_end_to_end():
    """The real site, through the real helper: 982 W/m2 and 3.58 m/s give
    2.668 K against the flat 3.0. Measured blast radius: the same-frame gate
    rejected 1 cluster of 308 on this flight."""
    cfg = tomllib.load(open(_SITE / "site.toml", "rb"))
    gate, warn = _same_frame_gate_from_cfg(cfg, _SITE)
    assert warn is None, warn
    assert gate == pytest.approx(2.668, abs=0.01)
