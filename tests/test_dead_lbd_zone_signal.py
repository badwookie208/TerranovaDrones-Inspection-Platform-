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


def _zone_of_factory():
    zs = _zones()

    def zone_of(lat, lon):
        for z in zs:
            if (z["lat_south"] <= lat <= z["lat_north"]
                    and z["lon_west"] <= lon <= z["lon_east"]):
                return z["name"]
        return None
    return zone_of


def _anomalies():
    for seg in _SEGS:
        ap = pathlib.Path("sites") / seg / "analysis" / "anomalies.json"
        if not ap.is_file():
            continue
        yield from json.loads(ap.read_text(encoding="utf-8"))


def _zone_modules_flagged() -> collections.Counter:
    """Outage modules per as-built zone, from the deliverable outage findings."""
    zone_of = _zone_of_factory()
    mods: collections.Counter = collections.Counter()
    for a in _anomalies():
        if a.get("class_slug") not in ("module_outage", "string_outage"):
            continue
        if a.get("withheld_from_deliverable"):
            continue
        zn = zone_of(a.get("lat") or 0.0, a.get("lon") or 0.0)
        if zn:
            mods[zn] += a.get("affected_module_count") or 0
    return mods


def _cap() -> dict:
    return {z["name"]: z.get("modules") or 0 for z in _zones()}


def _imaged_zones() -> set:
    """As-built zones the sorties actually flew: at least one anomaly of ANY
    class inside the zone.

    ⛔ NOT the zones that carry an outage finding. That set shrinks when the
    detector stops emitting FALSE POSITIVES, so a null of 1/C(len(ranked), 2)
    gets WORSE as the detector gets BETTER. Measured 2026-09-16: the re-detect
    deleted nine off-plan outage records, the ranked-zone count fell 10 -> 6,
    and that P rose 0.022 -> 0.067 while the #2-to-#3 separation IMPROVED from
    2.22x to 2.78x. At `lbd_zones.assign`'s own `inside` bar the new run ranks
    ONLY the two confirmed zones, k = 2, and the old formula returned P = 1.00
    on a flawless result.

    Every zone that was imaged was at risk of ranking. That is the denominator.
    """
    zone_of = _zone_of_factory()
    seen = set()
    for a in _anomalies():
        zn = zone_of(a.get("lat") or 0.0, a.get("lon") or 0.0)
        if zn:
            seen.add(zn)
    return seen


def _fractions() -> dict:
    """{zone: outage modules / as-built modules} over the IMAGED zones; a
    zone with no outage finding scores 0.0 and counts."""
    mods, cap = _zone_modules_flagged(), _cap()
    return {n: (mods.get(n, 0) / cap[n]) for n in sorted(_imaged_zones()) if cap.get(n)}


def _ranked() -> list:
    """[(fraction_of_zone_flagged, zone_name)], descending, zones with a finding."""
    return sorted(((f, n) for n, f in _fractions().items() if f > 0), reverse=True)


def _p_zone_identity_uninformative() -> float:
    """P(both confirmed circuits score at least the LOWER of the two) under the
    null that zone identity carries no information — the two dead circuits are
    a uniformly random PAIR of the imaged as-built zones. Exact over all
    C(k, 2) pairs. Monotone in the right direction: deleting a false positive
    can only remove a qualifying pair, never add one."""
    import itertools
    frac = _fractions()
    obs = min(frac[n] for n in _truth())
    pairs = list(itertools.combinations(sorted(frac), 2))
    return sum(1 for a, b in pairs if min(frac[a], frac[b]) >= obs) / len(pairs)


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
    assert len(_imaged_zones()) >= 10, (
        "only %d as-built zones were imaged; the sorties do not cover enough "
        "of the block to rank" % len(_imaged_zones()))
    top = {n for _, n in ranked[:2]}
    assert top == _truth(), (
        "ranked top-2 %s, confirmed dead %s" % (sorted(top), sorted(_truth())))


@_needs_072
def test_the_separation_is_not_marginal():
    """A 2.2x drop (2.78x on the 2026-09-16 re-detect) from the lower confirmed
    zone to the best HEALTHY one. If this narrows, the ranking is no longer
    doing the work and a threshold set from it would start admitting healthy
    circuits. Compared against the best non-confirmed zone, not `ranked[2]`:
    a third genuinely dead circuit must not fail this for the wrong reason."""
    frac = _fractions()
    lower_confirmed = min(frac[n] for n in _truth())
    best_healthy = max(f for n, f in frac.items() if n not in _truth())
    assert lower_confirmed >= 2.0 * best_healthy, (
        "gap collapsed: lower confirmed %.3f vs best healthy %.3f"
        % (lower_confirmed, best_healthy))


@_needs_072
def test_the_result_would_be_unlikely_by_chance():
    """⛔ THE HONEST BOUND, kept as a test so it is not quoted as more.

    Under the null that zone identity is uninformative — the two dead
    circuits are a random pair of the 15 imaged as-built zones — the exact
    permutation P is 1/C(15,2) = 0.0095 on BOTH the August analysis and the
    2026-09-16 re-detect (measured; the old 1/C(k_ranked, 2) statistic gave
    0.022 then 0.067 because its denominator was the detector's false-positive
    count). It fails the moment two healthy circuits become as conspicuous as
    the weaker confirmed one: 0 such zones -> 0.0095, 1 -> 0.029, 2 -> 0.057.

    Still one site with TWO positives. It cannot estimate recall, cannot
    estimate precision, and must not be used to SET a threshold."""
    p = _p_zone_identity_uninformative()
    frac = _fractions()
    obs = min(frac[n] for n in _truth())
    n_reach = sum(1 for n, f in frac.items() if n not in _truth() and f >= obs)
    assert p < 0.05, (
        "P = %.4f: %d of the %d imaged as-built zones reach the lower confirmed "
        "circuit's flagged fraction" % (p, n_reach, len(frac)))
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
