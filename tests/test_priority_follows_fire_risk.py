"""Priority is a FIRE-RISK tier. It stopped being a production one.

P0 has always been labelled *"safety / fire risk"* — in `tnv/classify.py`'s own
comment and in the report's CSS (`.priority-P0 { ... } /* red — safety / fire
risk */`). And it was assigned from `severity`, which is a **production**
quantity. So the two ran together only by luck, and came apart at the bottom:

| class | owner's fire rank | derate | old tier | new tier |
|---|---|---|---|---|
| multi_cell_hotspot | 2 | 0.10 | P2 | **P1** |
| single_cell_hotspot | 3 | 0.05 | P1 | **P2** |
| bypass_diode | 4 | 0.333 | **P0** | **P3** |
| module_outage | **5** | **1.0** | **P0** | **P3** |

⭐ `module_outage` was the platform's most urgent tier while being, per the
owner, the *least* dangerous fault there is: a dead module carries no current,
so there is nothing to overheat. It is also the largest production loss. One
field cannot mean both.

🔑 THE RULING THAT SETTLED IT, from the owner: **a fire does not stay in one
module.** If a live hotspot ignites, the damage spreads to its neighbours, so
the expected cost of the danger exceeds the certain cost of the outage. Danger
first *is* the profit-protecting order once propagation is counted.

⛔ THE PRODUCTION ARGUMENT DID NOT GO AWAY — it moved to the axis that carries
it. `production_derate` × `affected_module_count` is untouched, per-finding
loss is still printed, and the by-class table is still ordered by annual loss.

⛔⛔ AND A CLASS WITH NO FIRE RANK IS NEVER GIVEN ONE. Fire risk is domain
knowledge; nothing here can infer it from a temperature or a derate. Unranked
classes keep the old severity fallback and say so, loudly, once each.
"""

import logging
import pathlib
import tomllib

import pytest

from tnv.classify import (
    DANGER_RANK_TO_PRIORITY,
    priority_for_class,
    severity_to_priority,
)


def _classes() -> dict:
    with open("config/iec_thresholds.toml", "rb") as fh:
        return tomllib.load(fh)["anomaly_classes"]


# --------------------------------------------------------------------------
# The two axes are separate, and they disagree
# --------------------------------------------------------------------------

@pytest.mark.parametrize("slug,rank", [
    ("multi_cell_hotspot", 2),
    ("single_cell_hotspot", 3),
    ("bypass_diode", 4),
    ("module_outage", 5),
    ("string_outage", 5),
])
def test_the_owners_ranks_are_recorded(slug, rank):
    assert _classes()[slug]["danger_rank"] == rank


def test_the_axes_run_opposite_at_the_bottom():
    """🔴 THE WHOLE REASON FOR TWO FIELDS. The least dangerous fault is the
    most expensive one. If this ever stops being true the split is still
    correct, but the example that motivated it is gone and someone should
    notice."""
    c = _classes()
    assert c["module_outage"]["danger_rank"] == 5          # least dangerous
    assert c["module_outage"]["production_derate"] == 1.0  # most expensive
    assert c["multi_cell_hotspot"]["danger_rank"] == 2     # nearly the worst
    assert c["multi_cell_hotspot"]["production_derate"] == 0.1


def test_priority_comes_from_the_fire_rank():
    c = _classes()
    assert priority_for_class(c["multi_cell_hotspot"], "multi_cell_hotspot") == "P1"
    assert priority_for_class(c["single_cell_hotspot"], "single_cell_hotspot") == "P2"
    assert priority_for_class(c["bypass_diode"], "bypass_diode") == "P3"
    assert priority_for_class(c["module_outage"], "module_outage") == "P3"


def test_a_dead_module_is_no_longer_the_most_urgent_thing_on_site():
    """🔴 THE CHANGE, in one line. It was P0 — the fire tier — for a fault that
    cannot catch fire."""
    c = _classes()
    assert severity_to_priority(c["module_outage"]["severity"]) == "P0"
    assert priority_for_class(c["module_outage"], "module_outage") == "P3"


def test_severity_and_derate_are_untouched():
    """⛔ THE AXES WERE SPLIT, NOT SWAPPED. Every dollar figure in every
    delivered report must be byte-identical after this change."""
    c = _classes()
    assert c["module_outage"]["severity"] == "High"
    assert c["module_outage"]["production_derate"] == 1.0
    assert c["bypass_diode"]["severity"] == "High"
    assert c["bypass_diode"]["production_derate"] == 0.333


# --------------------------------------------------------------------------
# The tier vocabulary
# --------------------------------------------------------------------------

def test_rank_five_shares_p3_rather_than_inventing_a_tier():
    """⛔ P0-P3 IS THE WHOLE VOCABULARY. `tnv/production_loss.py` records that
    emitting "P4" is "not a tier at all" — a bug it already had once. Ranks 4
    and 5 are the two least dangerous either way."""
    assert set(DANGER_RANK_TO_PRIORITY.values()) == {"P0", "P1", "P2", "P3"}
    assert DANGER_RANK_TO_PRIORITY[5] == "P3"
    assert "P4" not in set(DANGER_RANK_TO_PRIORITY.values())


def test_rank_one_is_the_fire_tier():
    assert DANGER_RANK_TO_PRIORITY[1] == "P0"


# --------------------------------------------------------------------------
# An unranked class is never given a fire risk
# --------------------------------------------------------------------------

def test_the_two_outage_classes_agree():
    """🔴 THE INCOHERENCE THAT HELD THIS BACK. `string_outage` was unranked, so
    it kept severity's P0 while `module_outage` — the same physics, an open
    circuit carrying no current — sat at P3. Two classes describing "dead" at
    opposite ends of a fire scale is not a scale.

    Ranked 5 by the owner 2026-09-11. They are the joint-smallest fire risk and
    the two LARGEST production losses, which is the clearest statement of why
    the axes had to split.
    """
    c = _classes()
    assert c["string_outage"]["danger_rank"] == c["module_outage"]["danger_rank"] == 5
    assert (priority_for_class(c["string_outage"], "string_outage")
            == priority_for_class(c["module_outage"], "module_outage") == "P3")
    assert (c["string_outage"]["production_derate"]
            == c["module_outage"]["production_derate"] == 1.0)


def test_an_unranked_class_falls_back_to_severity():
    """⛔ AND MUST. Nothing here can infer a fire risk from a derate or a
    temperature, and a quiet default would put a fabricated safety judgement on
    a work order."""
    cfg = {"severity": "Medium-High"}
    assert priority_for_class(cfg, "junction_box") == "P1"


def test_the_fallback_is_announced(caplog):
    """A class silently priced for fire risk it was never assessed for is the
    failure this warning exists to prevent."""
    import tnv.classify as cl

    cl._DANGER_FALLBACK_WARNED.discard("some_unranked_class")
    with caplog.at_level(logging.WARNING, logger="tnv.classify"):
        priority_for_class({"severity": "Low"}, "some_unranked_class")
    assert "no danger_rank" in caplog.text
    assert "some_unranked_class" in caplog.text


def test_the_warning_is_once_per_class_not_once_per_finding(caplog):
    """A site has thousands of findings. A per-finding warning is noise, and
    noise is how a real warning stops being read."""
    import tnv.classify as cl

    cl._DANGER_FALLBACK_WARNED.discard("noisy_class")
    with caplog.at_level(logging.WARNING, logger="tnv.classify"):
        for _ in range(50):
            priority_for_class({"severity": "Low"}, "noisy_class")
    assert caplog.text.count("noisy_class") == 1


def test_a_bogus_rank_is_not_trusted():
    """⛔ THE CONTROL. A typo'd rank must fall back, not index into nothing or
    silently become P0."""
    assert priority_for_class({"danger_rank": 9, "severity": "Low"}, "x") == "P3"
    assert priority_for_class({"danger_rank": "2", "severity": "Low"}, "y") == "P3"


# --------------------------------------------------------------------------
# It reaches a finding
# --------------------------------------------------------------------------

def test_a_classified_finding_carries_the_fire_tier():
    """Source-level correctness is not the deliverable — `_classify_one` has to
    be what calls it."""
    import inspect

    from tnv import classify

    src = inspect.getsource(classify._classify_one)
    assert "priority_for_class(cfg, slug)" in src
    assert 'severity_to_priority(cfg["severity"])' not in src


# --------------------------------------------------------------------------
# The most dangerous class, and the producer it does not have
# --------------------------------------------------------------------------

def test_junction_box_is_the_single_p0():
    """🔥 Ranked 1 by the owner 2026-09-11: a junction box is a sealed
    enclosure around a live joint, and a hot one means a bad connection under
    load — how a PV array starts a fire.

    It is also the SECOND-CHEAPEST class on site (derate 0.05, 20x less than an
    outage). Most dangerous, nearly least expensive: the sharpest example in
    the taxonomy of why the two axes had to separate. Under the old mapping it
    sat at P1 — one tier BELOW a dead module that cannot catch fire.
    """
    c = _classes()
    assert c["junction_box"]["danger_rank"] == 1
    assert priority_for_class(c["junction_box"], "junction_box") == "P0"
    assert severity_to_priority(c["junction_box"]["severity"]) == "P1"
    p0 = {k for k, v in c.items() if priority_for_class(v, k) == "P0"}
    assert p0 == {"junction_box"}, (
        "the fire tier should hold exactly the class the owner ranked most "
        "dangerous, not %s" % sorted(p0))


def test_the_two_axes_do_not_agree():
    """⭐ THE CASE FOR TWO FIELDS.

    ⚠️ REWRITTEN once the full ranking landed, because the first version
    overclaimed. It asserted the axes were "inverted" by comparing the first
    and last entries of a rank-sorted list — and with every class ranked, **rank
    5 spans derates from 0.0 (reflection_artifact) to 1.0 (the outages)**. The
    relationship is NOT monotone and saying so was wrong; the old assertion only
    passed while six classes were still unranked.

    What is true, and is the whole argument for splitting the field:

    * the MOST dangerous class is among the CHEAPEST (junction_box: rank 1,
      derate 0.05 — 20x less than an outage), and
    * every LARGEST loss sits at the LEAST dangerous rank (both 1.0 derates
      are rank 5).

    A single field ordering by either one gets the other badly wrong.
    """
    c = _classes()
    assert c["junction_box"]["danger_rank"] == 1
    assert c["junction_box"]["production_derate"] == 0.05

    biggest = {k for k, v in c.items() if v["production_derate"] >= 1.0}
    assert biggest == {"string_outage", "module_outage"}
    assert all(c[k]["danger_rank"] == 5 for k in biggest), (
        "the largest production losses are no longer the least dangerous — the "
        "argument for two axes has weakened and should be re-examined")

    # ...and the relationship is deliberately NOT asserted to be monotone.
    rank5 = [v["production_derate"] for v in c.values() if v["danger_rank"] == 5]
    assert min(rank5) == 0.0 and max(rank5) == 1.0, (
        "rank 5 no longer spans the full derate range; the non-monotonicity "
        "this test documents has changed")


def test_junction_box_currently_has_NO_PRODUCER():
    """🔴 A RECORD, NOT A WISH — and the reason this P0 is inert today.

    The fallback cannot reach it: `junction_box`'s dT range is EXACTLY
    `multi_cell_hotspot`'s (10-25 K) and multi_cell sits earlier in
    `fallback_order`, so every dT it could win on is already taken. The same
    unreachability `tnv/classify.py` documents for the outage classes — except
    those arrive via the uniform head's `full_module` hint, and this has no
    hint either: zero `junction_box` hints in 51,187 emitted across every site.

    ⛔ DO NOT FIX THIS BY REORDERING `fallback_order`. `classify.py` warns that
    doing so changes what EVERY hint-less detection in the 3-25 K band costs —
    a pricing decision. If a producer is added and this test fails, that is the
    signal to check the pricing, not to delete the test.
    """
    c = _classes()
    jb, mc = c["junction_box"], c["multi_cell_hotspot"]
    assert (jb["delta_t_c_min"], jb["delta_t_c_max"]) == \
           (mc["delta_t_c_min"], mc["delta_t_c_max"]), (
        "junction_box's range no longer shadows multi_cell's — it may now be "
        "reachable, and the fire tier would start firing for the first time")

    from tnv.classify import PATTERN_TO_CLASS
    assert PATTERN_TO_CLASS.get("junction_box") == "junction_box", (
        "the hint route is the ONLY one that can reach this class")


# --------------------------------------------------------------------------
# The set is complete
# --------------------------------------------------------------------------

def test_every_class_carries_a_fire_rank():
    """⭐ COMPLETED 2026-09-11. Every class in the taxonomy now has an explicit
    fire rank, so the severity fallback is unreachable on real data — it stays
    only as a defence against a class added later without one.

    ⛔ A NEW CLASS MUST NOT SILENTLY INHERIT A FIRE RISK. If this fails, the
    answer is to ask the owner for a rank, never to let the fallback cover it.
    """
    missing = sorted(k for k, v in _classes().items() if "danger_rank" not in v)
    assert not missing, (
        "class(es) with no fire rank: %s — these fall back to `severity`, a "
        "PRODUCTION quantity, for a tier labelled safety/fire risk" % missing)


@pytest.mark.parametrize("slug,rank", [
    ("junction_box", 1),
    ("multi_cell_hotspot", 2),
    ("single_cell_hotspot", 3),
    ("bypass_diode", 4), ("glass_crack", 4), ("warm_cell_monitor", 4),
    ("string_outage", 5), ("module_outage", 5), ("pid", 5),
    ("vegetation_shading", 5), ("soiling", 5), ("reflection_artifact", 5),
])
def test_the_owners_complete_ranking(slug, rank):
    assert _classes()[slug]["danger_rank"] == rank


def test_a_monitor_class_outranks_pid_and_the_reason_is_recorded():
    """⚠️ THE ONE THAT LOOKS LIKE A TYPO AND IS NOT.

    `warm_cell_monitor` carries ZERO production derate and an action that says
    monitor rather than dispatch — yet the owner ranked it 4, ABOVE `pid` at 5.

    A sub-threshold warm cell is a LIVE cell that has not crossed the reporting
    line yet: the early stage of the classes ranked 2 and 3. PID is a loss of
    output, not a heat source. So this is the sharpest illustration of the two
    axes pointing opposite ways — costs nothing today, can become something
    that does.

    The reasoning is pinned here AND in the config, because a rank without it
    reads as a mistake and the next person to touch the file would 'fix' it.
    """
    c = _classes()
    assert c["warm_cell_monitor"]["danger_rank"] == 4
    assert c["pid"]["danger_rank"] == 5
    assert c["warm_cell_monitor"]["production_derate"] == 0.0
    assert c["pid"]["production_derate"] > 0.0

    raw = pathlib.Path("config/iec_thresholds.toml").read_text(encoding="utf-8")
    block = raw.split("[anomaly_classes.warm_cell_monitor]")[1].split("[anomaly_classes.")[0]
    assert "not crossed" in block or "early stage" in block, (
        "the reason warm_cell_monitor outranks pid is not written beside it")


def test_the_severity_fallback_is_now_defensive_only():
    """It must still WORK — a class added tomorrow without a rank has to land
    somewhere and warn — but nothing in the shipped taxonomy reaches it."""
    from tnv.classify import priority_for_class as pfc

    assert pfc({"severity": "High"}, "brand_new_class") == "P0"
    for slug, cfg in _classes().items():
        assert "danger_rank" in cfg, slug
