"""Zone aggregation surfaces the dead LBDs — measured against confirmed truth.

A dead LBD is **588 modules**, and a frame is 21x17 m. `uniform_anomaly.py`
documents the consequence itself: a candidate filling every frame "gets no
opinion … because that shape is ALSO what a real outage larger than the frame
footprint looks like", and the baseline split then took one such location "from
55 distinct modules to 2". So block 072's two dead LBDs arrive as **20 separate
`module_outage` findings** of 11-70 modules each, all `(unaddressed)`.

⭐ AGGREGATING THOSE FINDINGS INTO THEIR AS-BUILT ZONES RECOVERS THE SIGNAL,
with no ortho and no new model — the zone polygons and module counts are
already on disk in `lbd_zones.json`, from the customer's own DC schedule.

Measured on block 072, scored against the two zones the owner confirmed dead:

```
 1. 12A072_LBD08   18.9%   <- confirmed
 2. 12A072_LBD06   18.5%   <- confirmed
 3. 12A072_LBD01    8.3%
 ...
10. 12A072_LBD04    2.7%
```

Both confirmed zones rank 1 and 2, with a **10.2-point gap** to third — a 2.2x
drop. Under a random-ranking null, P(both in the top 2 of 10) = 1/C(10,2) =
**0.022**.

⚠️ WHAT THIS DOES NOT ESTABLISH, and the number is too small to pretend
otherwise. **n = 2 positives on ONE site.** It cannot estimate recall (would a
third dead zone have been found?), it cannot estimate precision at any
threshold, and it cannot be used to SET a threshold. It says the signal is real;
it does not say where to cut.

⛔ AND THE MAGNITUDE IS STILL WRONG. A dead LBD is 100% dead and this finds
18.5% of one. The fix for that is not a better detector — it is the as-built
count, once a zone is *judged* dead. See
`docs/scoping/dead-lbd-detection-2026-09-10.md`.

⚠️ The ground truth lives in `site.toml`'s `[ground_truth]` block, which is
gitignored with the rest of the real customer sites. These tests SKIP wherever
that data is absent, which is every CI runner.
"""

import collections
import json
import math
import pathlib
import tomllib

import pytest

_SITE = pathlib.Path("sites/permian-block072-2026-07-31")
_SEGS = ("permian-block072-2026-07-31", "permian-block072-seg2-2026-07-31",
         "permian-block072-seg3-2026-07-31")

_needs_072 = pytest.mark.skipif(
    not (_SITE / "lbd_zones.json").is_file(),
    reason="block 072 as-built zones not present in this checkout")


def _zones() -> list:
    z = json.loads((_SITE / "lbd_zones.json").read_text(encoding="utf-8"))
    return z if isinstance(z, list) else z.get("zones", [])


def _truth() -> set:
    cfg = tomllib.loads((_SITE / "site.toml").read_text(encoding="utf-8"))
    return set(cfg.get("ground_truth", {}).get("confirmed_dead_zones", []))


def _ranked() -> list:
    """[(fraction_of_zone_flagged, zone_name)], descending."""
    zs = _zones()

    def zone_of(lat, lon):
        for z in zs:
            if (z["lat_south"] <= lat <= z["lat_north"]
                    and z["lon_west"] <= lon <= z["lon_east"]):
                return z["name"]
        return None

    mods: collections.Counter = collections.Counter()
    for seg in _SEGS:
        ap = pathlib.Path("sites") / seg / "analysis" / "anomalies.json"
        if not ap.is_file():
            continue
        for a in json.loads(ap.read_text(encoding="utf-8")):
            if a.get("class_slug") not in ("module_outage", "string_outage"):
                continue
            if a.get("withheld_from_deliverable"):
                continue
            zn = zone_of(a.get("lat") or 0.0, a.get("lon") or 0.0)
            if zn:
                mods[zn] += a.get("affected_module_count") or 0

    cap = {z["name"]: z.get("modules") or 0 for z in zs}
    return sorted(((mods[n] / cap[n], n)
                   for n in cap if cap[n] and mods[n]), reverse=True)


# --------------------------------------------------------------------------
# The ground truth is usable at all
# --------------------------------------------------------------------------

@_needs_072
def test_the_confirmed_zones_are_named_not_counted():
    """🔴 `site.toml` recorded "2 dead LBDs" in prose and named NEITHER, so the
    only electrical ground truth the platform had was unscoreable. A count is
    not a label."""
    t = _truth()
    assert t == {"12A072_LBD06", "12A072_LBD08"}, t


@_needs_072
def test_the_ground_truth_is_separate_from_the_as_built():
    """⛔ `lbd_zones.json` is the customer's DC schedule — what EXISTS. The
    confirmation is what was FOUND. Merging them would make a zone's module
    count and its condition indistinguishable in provenance."""
    raw = (_SITE / "lbd_zones.json").read_text(encoding="utf-8")
    assert "confirmed_dead" not in raw
    assert "ground_truth" not in raw


# --------------------------------------------------------------------------
# The signal
# --------------------------------------------------------------------------

@_needs_072
def test_both_dead_zones_rank_top_two():
    """⭐ THE RESULT. No ortho, no new model — the as-built zones plus findings
    already on disk."""
    ranked = _ranked()
    assert len(ranked) >= 5, "too few zones carry findings to rank meaningfully"
    top = {n for _, n in ranked[:2]}
    assert top == _truth(), (
        "ranked top-2 %s, confirmed dead %s" % (sorted(top), sorted(_truth())))


@_needs_072
def test_the_separation_is_not_marginal():
    """A 2.2x drop from the last confirmed zone to the first healthy one. If
    this narrows, the ranking is no longer doing the work and a threshold set
    from it would start admitting healthy circuits."""
    ranked = _ranked()
    assert ranked[1][0] >= 2.0 * ranked[2][0], (
        "gap collapsed: #2 %.3f vs #3 %.3f" % (ranked[1][0], ranked[2][0]))


@_needs_072
def test_the_result_would_be_unlikely_by_chance():
    """⛔ THE HONEST BOUND, kept as a test so it is not quoted as more. Under a
    random-ranking null P(both in top 2) = 1/C(k,2). With k = 10 that is 0.022 —
    real, and one site with TWO positives. It cannot estimate recall, cannot
    estimate precision, and must not be used to SET a threshold."""
    ranked = _ranked()
    p = 1.0 / math.comb(len(ranked), 2)
    assert p < 0.05, "only %d ranked zones; the result is not distinguishable from chance" % len(ranked)
    assert len(_truth()) == 2, (
        "the power statement above assumes exactly two positives")


@_needs_072
def test_the_magnitude_is_still_wrong_and_that_is_recorded():
    """⚠️ NOT AN ASPIRATION — A RECORD. A dead LBD is 100% dead; this finds
    ~18%. If detection ever closes that gap this fails, and the as-built-count
    recommendation in the memo should be revisited rather than kept out of
    habit."""
    ranked = _ranked()
    best = ranked[0][0]
    assert best < 0.5, (
        "a confirmed-dead zone now reads %.0f%% flagged — detection has "
        "improved and the memo's premise needs re-checking" % (100 * best))
