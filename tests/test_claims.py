"""A claim must be able to FAIL, and 'unknown' must never read as 'holds'.

This platform does not have a recall problem. Every expensive mistake of
2026-09-01/04 was a constraint that had been measured, written down and READ —
then used past what it held. More memory would have prevented none of them.

So the load-bearing property here is not that the checks are clever. It is that
a check which CANNOT RUN reports `unknown` and exits non-zero, because "we could
not check" and "we checked and it is fine" are the same sentence to a reader and
opposite facts. Every failure this module exists to catch had exactly that shape.
"""
from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from tnv.claims import (HOLDS, REFUTED, UNKNOWN, ClaimResult, check_all)


def test_unknown_is_not_ok():
    """🔴 The whole point. A claim whose evidence cannot be reached is not
    established, and `ok` is the property callers branch on."""
    assert ClaimResult("x", HOLDS, "").ok is True
    assert ClaimResult("x", UNKNOWN, "").ok is False
    assert ClaimResult("x", REFUTED, "").ok is False


def test_every_registered_claim_reports_on_an_empty_site(tmp_path):
    """No claim may throw or silently vanish on a site with nothing in it —
    it must say `unknown` out loud."""
    res = check_all(tmp_path)
    assert res, "no claims registered"
    for r in res:
        assert r.status in (HOLDS, REFUTED, UNKNOWN)
        assert r.detail, f"{r.name} gave no reason"
    assert all(not r.ok for r in res), "an empty site established a claim"


def test_a_check_that_raises_becomes_unknown_not_holds(tmp_path, monkeypatch):
    """⚠️ A broken checker must not read as a passing one — the #770 lesson,
    where a crashed check would otherwise be indistinguishable from a clean
    result."""
    import tnv.claims as C
    boom = [(("boom", "a claim that explodes"),
             lambda site, *a: (_ for _ in ()).throw(RuntimeError("kaboom")))]
    monkeypatch.setattr(
        C, "_REGISTRY", [(n, s, f) for (n, s), f in boom])
    # The registry-completeness guard would otherwise refuse this fixture, which
    # is itself the guard working: a registry missing the real claims is exactly
    # what it exists to stop.
    monkeypatch.setattr(C, "_EXPECTED_CLAIMS", frozenset({"boom"}))
    r = check_all(tmp_path)[0]
    assert r.status == UNKNOWN and not r.ok
    assert "raised" in r.detail


def test_every_claim_states_what_it_says(tmp_path):
    """A check exists to make ONE sentence falsifiable. If the sentence is not
    recorded, a reader cannot tell what a pass means."""
    for r in check_all(tmp_path):
        assert r.evidence.get("says"), f"{r.name} has no claim text"


# --------------------------------------------------------------------------- #
# the individual claims, on constructed evidence
# --------------------------------------------------------------------------- #

#: A site.toml that resolves to a real crop grid. `labels_carry_their_grid` now
#: checks the stamps AGREE with the site's current grid, not merely that they
#: exist, so a fixture without a config can only reach `unknown`.
_SITE_TOML = """
[array]
module_width_m = 1.13
module_length_m = 2.28

[acquisition]
irradiance_w_per_m2 = 982.0
wind_avg_m_per_s = 3.58

[loss_model]
module_w_dc = 405.0
"""


def _current_grid(site: Path) -> str:
    """The grid string the claim will compare against, computed the same way."""
    import tomllib

    from ml.inference.solar.thermal.module_crops import crop_grid_version
    from tnv.detect import (_gsd_calibration_from_cfg, _module_dims_from_cfg,
                            _module_gap_from_cfg)
    cfg = tomllib.load(open(site / "site.toml", "rb"))
    return crop_grid_version(_module_dims_from_cfg(cfg, site),
                             _gsd_calibration_from_cfg(cfg),
                             _module_gap_from_cfg(cfg))


def _site(tmp_path, adjudications=None, detections=None, site_toml=False):
    (tmp_path / "analysis").mkdir(exist_ok=True)
    (tmp_path / "review_queue").mkdir(exist_ok=True)
    if site_toml:
        (tmp_path / "site.toml").write_text(_SITE_TOML, encoding="utf-8")
    if detections is not None:
        (tmp_path / "analysis" / "solar_detections.json").write_text(
            json.dumps(detections), encoding="utf-8")
    if adjudications is not None:
        (tmp_path / "review_queue" / "adjudications.json").write_text(
            json.dumps({"adjudications": adjudications}), encoding="utf-8")
    return tmp_path


def test_an_orphaned_crop_cache_is_REFUTED(tmp_path):
    """🔴 Measured: the cache joined 0 of 9,131 live detections after a
    re-detect while still matching 1,275 of the old corpus."""
    site = _site(tmp_path, detections=[{"detection_id": "new-%d" % i}
                                       for i in range(10)])
    crops = tmp_path / "crops"
    crops.mkdir()
    for i in range(10):
        (crops / f"old-{i}.npy").write_bytes(b"")
    r = {x.name: x for x in check_all(site, crop_dir=crops)}["crop_cache_joins"]
    assert r.status == REFUTED and "0 of 10" in r.detail


def test_a_joining_crop_cache_HOLDS(tmp_path):
    site = _site(tmp_path, detections=[{"detection_id": "d%d" % i}
                                       for i in range(10)])
    crops = tmp_path / "crops"
    crops.mkdir()
    for i in range(10):
        (crops / f"d{i}.npy").write_bytes(b"")
    r = {x.name: x for x in check_all(site, crop_dir=crops)}["crop_cache_joins"]
    assert r.status == HOLDS


def test_an_empty_crop_dir_is_UNKNOWN_not_refuted(tmp_path):
    """⚠️ Nothing to check is not the same as checked-and-wrong."""
    site = _site(tmp_path, detections=[{"detection_id": "d1"}])
    crops = tmp_path / "crops"
    crops.mkdir()
    r = {x.name: x for x in check_all(site, crop_dir=crops)}["crop_cache_joins"]
    assert r.status == UNKNOWN


def test_unstamped_labels_are_REFUTED(tmp_path):
    """A module_id with no grid is admitted UNGATED — the guard cannot run."""
    site = _site(tmp_path, adjudications={
        "a": {"module_id": "f:r1m1", "crop_grid_version": "g1"},
        "b": {"module_id": "f:r1m2"}})
    r = {x.name: x for x in check_all(site)}["labels_carry_their_grid"]
    assert r.status == REFUTED and "1 of 2" in r.detail


def test_fully_stamped_labels_HOLD(tmp_path):
    site = _site(tmp_path, site_toml=True, adjudications={})
    g = _current_grid(site)
    site = _site(tmp_path, site_toml=True, adjudications={
        "a": {"module_id": "f:r1m1", "crop_grid_version": g},
        "b": {"module_id": "f:r1m2", "crop_grid_version": g}})
    r = {x.name: x for x in check_all(site)}["labels_carry_their_grid"]
    assert r.status == HOLDS, r.detail


def test_labels_stamped_with_a_grid_THE_SITE_NO_LONGER_USES_are_REFUTED(tmp_path):
    """🔴 STAMPED IS NOT AGREED, and the consumer checks agreement.

    The first cut asserted only that `crop_grid_version` was PRESENT. But
    `train_artifact_rejector.py` skips any verdict whose stamp differs from the
    current grid, so a site whose every verdict carries the pre-correction
    dimensions reported `holds -- all N stamped` while the trainer skipped N of
    N and returned `n=0`. The stamp exists so the guard can RUN; a claim that
    never checks the guard PASSES is a check that cannot fail.
    """
    site = _site(tmp_path, site_toml=True, adjudications={
        "a": {"module_id": "f:r1m1",
              "crop_grid_version": "cropgrid-1.0.0+dims:9.999x9.999"},
        "b": {"module_id": "f:r1m2",
              "crop_grid_version": "cropgrid-1.0.0+dims:9.999x9.999"}})
    r = {x.name: x for x in check_all(site)}["labels_carry_their_grid"]
    assert r.status == REFUTED, r.detail
    assert "no longer uses" in r.detail
    assert r.evidence["stamped_stale"] == 2


def test_stamped_labels_with_no_resolvable_grid_are_UNKNOWN_not_HOLDS(tmp_path):
    """⚠️ Every verdict stamped, nothing to compare them to. That is not a
    passing guard, it is an unrun one — and unknown is not holds."""
    site = _site(tmp_path, adjudications={
        "a": {"module_id": "f:r1m1", "crop_grid_version": "g1"}})
    r = {x.name: x for x in check_all(site)}["labels_carry_their_grid"]
    assert r.status == UNKNOWN, r.detail


def _holdout_site(tmp_path, n_conf_kept, n_conf, n_rej_kept, n_rej,
                  n_decoys=25):
    """A holdout where a stated number of each class still joins a detection.

    ``n_decoys`` are detections carrying module_ids NO verdict points at. They
    are what makes a wipeout distinguishable from a corpus with no join key at
    all: without them, "nothing survived" and "nothing to survive on" are the
    same fixture, and the claim must call those two different things.
    """
    dets, adj = [], {}
    for i in range(n_decoys):
        dets.append({"detection_id": "dx%d" % i, "module_id": "xm%d" % i})
    for i in range(n_conf):
        mod = "cm%d" % i
        adj["c%d" % i] = {"verdict": "confirmed", "module_id": mod}
        if i < n_conf_kept:
            dets.append({"detection_id": "dc%d" % i, "module_id": mod})
    for i in range(n_rej):
        mod = "rm%d" % i
        adj["r%d" % i] = {"verdict": "rejected", "module_id": mod}
        if i < n_rej_kept:
            dets.append({"detection_id": "dr%d" % i, "module_id": mod})
    site = _site(tmp_path, adjudications=adj, detections=dets)
    h = tmp_path / "h.json"
    h.write_text(json.dumps(sorted(adj)), encoding="utf-8")
    return site, h


def test_a_label_correlated_holdout_is_REFUTED(tmp_path):
    """🔴 The 2026-09-04 case: 90.0% of confirmed retained against 72.4% of
    rejected, base rate 69.4% -> 64.6%. Sized like the real holdout so the
    difference is resolvable rather than assumed."""
    site, h = _holdout_site(tmp_path, 250, 278, 88, 122)
    r = {x.name: x for x in check_all(site, holdout=h)}["holdout_is_random"]
    assert r.status == REFUTED, r.detail
    assert "correlated with the label" in r.detail
    assert r.evidence["z"] > 2.0


def test_a_TOTALLY_orphaned_holdout_is_REFUTED_not_HOLDS(tmp_path):
    """🔴🔴 THE MOST DANGEROUS PATH, and the first cut passed it.

    With NO survivors, retention is 0.0 in both classes, the gap is 0.0, and
    the class-balance test returned `holds -- retention within 0.0 points
    across classes` on a holdout that had been 100% destroyed. That is #794's
    exact shape, and a total wipeout is PERFECTLY uncorrelated with the label,
    so the balance test cannot see it: the audit module reproducing, in its own
    arithmetic, the generator it was written to break.
    """
    site, h = _holdout_site(tmp_path, 0, 278, 0, 122)
    r = {x.name: x for x in check_all(site, holdout=h)}["holdout_is_random"]
    assert r.status == REFUTED, r.detail
    assert "NOTHING survived" in r.detail


def test_a_corpus_with_NO_module_id_AT_ALL_is_UNKNOWN_not_a_wipeout(tmp_path):
    """⚠️ The refinement the wipeout branch needed, and the fix above would
    have got wrong on its own.

    `module_id` came from the crop-to-module arc; a hotspot-only corpus
    legitimately carries none, and then every verdict fails to join for a
    reason that has nothing to do with the holdout. Calling that "the holdout
    describes detections that no longer exist" names the wrong cause and sends
    the owner to re-draw a sample that is fine. Found by
    `tests/test_rejector_trainer_split.py` refusing to train on a synthetic
    corpus that carries no module_id.
    """
    site, h = _holdout_site(tmp_path, 0, 278, 0, 122, n_decoys=0)
    r = {x.name: x for x in check_all(site, holdout=h)}["holdout_is_random"]
    assert r.status == UNKNOWN, r.detail
    assert "no re-run-survivable key" in r.detail or "module_id" in r.detail


def test_a_holdout_too_small_to_resolve_anything_is_UNKNOWN(tmp_path):
    """⚠️ Two verdicts per class would otherwise ESTABLISH the claim. A test
    with no power reports that it has none — it does not report a pass."""
    site, h = _holdout_site(tmp_path, 1, 1, 1, 1)
    r = {x.name: x for x in check_all(site, holdout=h)}["holdout_is_random"]
    assert r.status == UNKNOWN, r.detail
    assert "no power" in r.detail


def test_a_gap_INSIDE_this_sample_s_noise_is_not_a_refutation(tmp_path):
    """The half of the threshold change nothing else pins.

    At n=40 per class the SE of a difference of two retention proportions is
    7.5 points, so a 6-point gap is 0.8 sigma -- ordinary sampling noise. The
    flat 5.0-point rule the first cut used calls it a refutation and sends the
    owner to re-draw a holdout that is fine. Its justification was a
    non-sequitur too: the model card CI it cited is on population PRECISION, a
    different quantity at a different n.
    """
    site, h = _holdout_site(tmp_path, 36, 40, 34, 40)   # 90.0% vs 85.0%
    r = {x.name: x for x in check_all(site, holdout=h)}["holdout_is_random"]
    assert r.evidence["gap_points"] > 4.0, r.evidence
    assert r.evidence["z"] < 2.0, r.evidence
    assert r.status == HOLDS, r.detail


def test_an_evenly_surviving_holdout_HOLDS(tmp_path):
    # 90% retention in BOTH classes: real dropout, uncorrelated with the label.
    # Not 100/100 -- at perfect retention the binomial variance is zero, which
    # is a degenerate case that would let this pass without exercising the test
    # the claim actually performs.
    site, h = _holdout_site(tmp_path, 250, 278, 110, 122)
    r = {x.name: x for x in check_all(site, holdout=h)}["holdout_is_random"]
    # 🔴 ASSERTS HOLDS, NOT "HOLDS or UNKNOWN". The first cut accepted
    # either, which under this module's own doctrine is a test that cannot fail
    # in the direction that matters: the HOLDS path could rot to permanent
    # UNKNOWN and stay green. That is the #770 shape the docstring cites.
    assert r.status == HOLDS, r.detail
    # And the pass states what it COVERS: "within 0.4 points" alone reads as a
    # tight result even from a sample that could not have resolved 12.
    assert "could have detected" in r.detail
    assert r.evidence["detectable_at_2sigma_points"] > 0


# --------------------------------------------------------------------------- #
# the claims must be able to PASS, not only to fail
# --------------------------------------------------------------------------- #

def test_gate_below_physics_can_actually_HOLD_on_a_real_site():
    """🔴 The claim read `[array].module_w_dc` / `module_long_m` /
    `module_short_m` -- names in ZERO of 26 site.toml files -- so it could
    NEVER return anything but `unknown`, while printing "site does not supply
    irradiance, wind and module geometry" about the best-documented site here.

    A check that cannot PASS reads exactly like a site with missing data. This
    test exists so that stays falsifiable: if the resolvers drift again, a claim
    silently becoming permanently-unknown fails here instead of shipping."""
    site = Path("sites/permian-block087-2026-08-11")
    if not (site / "site.toml").is_file():
        pytest.skip("site config not on this machine (sites/ is gitignored)")
    r = {x.name: x for x in check_all(site)}["gate_below_physics"]
    assert r.status == HOLDS, r.detail
    assert r.evidence["expected_outage_k"] > 0


def test_no_detections_is_UNKNOWN_not_a_refuted_crop_cache(tmp_path):
    """⚠️ The mirror of the empty-crop-dir case, and it was missing: with no
    detections the intersection is empty and the check read REFUTED,
    '0 of 0 live detections have a crop'."""
    site = _site(tmp_path, detections=[])
    crops = tmp_path / "crops"
    crops.mkdir()
    (crops / "x.npy").write_bytes(b"")
    r = {x.name: x for x in check_all(site, crop_dir=crops)}["crop_cache_joins"]
    assert r.status == UNKNOWN


# --------------------------------------------------------------------------- #
# the traceability claim: gaps == [] is not the same as in-date                #
# --------------------------------------------------------------------------- #

_TRACEABLE_ACQ = """
[acquisition]
irradiance_w_per_m2 = 982.0
irradiance_instrument = "Apogee MP-100"
irradiance_cal_cert_id = "MP100-88213"
irradiance_cal_date = "{cal}"

[flight]
date = "2026-08-11"
"""


def _irr_site(tmp_path, cal="2025-06-01", extra=""):
    (tmp_path / "site.toml").write_text(
        _TRACEABLE_ACQ.format(cal=cal) + extra, encoding="utf-8")
    return {x.name: x for x in check_all(tmp_path)}["irradiance_is_traceable"]


def test_a_fully_recorded_in_date_instrument_HOLDS(tmp_path):
    r = _irr_site(tmp_path)
    assert r.status == HOLDS, r.detail
    assert "Apogee MP-100" in r.detail


def test_an_EXPIRED_calibration_is_REFUTED_not_HOLDS(tmp_path):
    """🔴 `irradiance_traceability` returns `gaps == []` for a stale
    calibration, encoding the age in its provenance STRING because its
    consumers print that string. Branching on `gaps` alone reported `holds` on
    an instrument eight years past its 730-day interval.

    This claim exists for the moment someone signs an IEC TS 62446-3
    conformance statement. `holds` there is a signature on an uncalibrated
    measurement.
    """
    r = _irr_site(tmp_path, cal="2018-01-01")
    assert r.status == REFUTED, r.detail
    assert r.evidence["calibration_stale"] is True


def test_an_UNPARSEABLE_calibration_date_is_UNKNOWN_not_HOLDS(tmp_path):
    """⚠️ `_cal_is_stale` returns None DELIBERATELY, and its docstring says
    "None is NOT False ... the caller must say so rather than omit the
    qualifier". This module is that caller, and it said `holds`.
    """
    r = _irr_site(tmp_path, cal="soon")
    assert r.status == UNKNOWN, r.detail
    assert r.evidence["calibration_stale"] is None


def test_a_zero_irradiance_reading_is_UNKNOWN_not_traceable(tmp_path):
    """⚠️ The guard was `is None`, so the unfilled 0.0 that four acme-energy
    sites carry counted as "irradiance recorded", and this check would certify
    the traceability of a 0 W/m2 reading.
    """
    (tmp_path / "site.toml").write_text(
        _TRACEABLE_ACQ.format(cal="2025-06-01").replace(
            "irradiance_w_per_m2 = 982.0", "irradiance_w_per_m2 = 0.0"),
        encoding="utf-8")
    r = {x.name: x for x in check_all(tmp_path)}["irradiance_is_traceable"]
    assert r.status == UNKNOWN, r.detail


# --------------------------------------------------------------------------- #
# the physics claim: what it reads, and which eta it reads it at               #
# --------------------------------------------------------------------------- #

# Block 087's own geometry and module: 405 W over 2.008 x 1.002 m gives the
# eta_STC = 0.2013 / eta@62.8C = 0.1747 pair the memo derives. Getting this
# pair CONSISTENT matters -- 405 W over 2.28 x 1.13 m is a 15.7%-efficient
# module that does not exist, and it flips this claim's verdict.
def _read_cfg(tmp_path):
    """The (cfg, site_dir) pair `_same_frame_gate_from_cfg` takes."""
    import tomllib
    return tomllib.load(open(tmp_path / "site.toml", "rb")), tmp_path


def _physics_site(tmp_path, wind, short_m=1.002, long_m=2.008):
    (tmp_path / "site.toml").write_text(
        "[array]\n"
        f"module_width_m = {short_m}\n"
        f"module_length_m = {long_m}\n"
        "[acquisition]\n"
        "irradiance_w_per_m2 = 982.0\n"
        f"wind_avg_m_per_s = {wind}\n"
        "[loss_model]\n"
        "module_w_dc = 405.0\n",
        encoding="utf-8")
    return {x.name: x for x in check_all(tmp_path)}["gate_below_physics"]


def test_an_UNFILLED_zero_wind_is_UNKNOWN_not_the_most_favourable_input(tmp_path):
    """🔴 `0.0 is not None`, so the placeholder wind six site.toml files carry
    under "FILL THESE AT THE SITE" sailed through the guard — and it is the
    single most FAVOURABLE input this arithmetic takes, because U = 25 + 6.84v
    is minimised at v = 0 and the expected excess is therefore maximised. That
    is #612 (`0 m/s -- PASS` printed for a measurement IEC REQUIRES) rebuilt
    inside the module written to prevent #612.
    """
    r = _physics_site(tmp_path, 0.0)
    assert r.status == UNKNOWN, r.detail
    assert r.evidence["wind"] is None


def test_at_5_m_s_the_DERIVATION_is_what_saves_the_finding(tmp_path):
    """🔴 `uniform_anomaly` states "above roughly 5 m/s a genuine 100%
    outage falls UNDER this constant and is rejected". This test used to assert
    the claim REFUTES there -- and that was right while the pipeline applied the
    flat constant.

    #814 wired the derived gate, so at 5 m/s the pipeline now applies
    0.77 x 2.90 = 2.23 K and the finding survives. The claim correctly HOLDS.
    What is worth pinning is no longer the refusal but the fact that the
    derivation is LOAD-BEARING here: the flat 3.0 K would have exceeded the
    2.90 K a real outage produces, and did, until it was wired.
    """
    from ml.inference.solar.thermal.uniform_anomaly import (
        DEFAULT_SAME_FRAME_EXCESS_K)

    r = _physics_site(tmp_path, 5.0)
    assert r.status == HOLDS, r.detail
    assert r.evidence["expected_outage_k"] < DEFAULT_SAME_FRAME_EXCESS_K, (
        "at 5 m/s the flat constant must exceed the physics, or this test has "
        "stopped exercising the case it names")
    assert r.evidence["gate_k"] < r.evidence["expected_outage_k"]
    assert "LOAD-BEARING" in r.detail


def test_the_physics_claim_reports_the_gate_the_PIPELINE_APPLIES(tmp_path):
    """⭐ Still the point, with the answer inverted by #814.

    It used to assert the claim reports the FLAT constant, because
    `same_frame_gate_for` had no production caller and reporting the derived
    value would have asserted a mitigation that never ran. The mitigation now
    runs, so reporting the flat value would be the same lie in the other
    direction. The claim and the pipeline take the gate from ONE helper.
    """
    from tnv.detect import _same_frame_gate_from_cfg

    r = _physics_site(tmp_path, 3.58)
    gate, _ = _same_frame_gate_from_cfg(*_read_cfg(tmp_path))
    # evidence rounds to 3 dp; compare at that precision, not tighter
    assert r.evidence["gate_k"] == pytest.approx(gate, abs=1e-3)
    assert "derived from this site" in r.evidence["gate_source"]


def test_a_site_with_no_physics_is_UNKNOWN_not_a_pass(tmp_path):
    """⚠️ The state most sites are in, and the one this claim is
    now FOR. The flat constant is in force and nothing here can tell whether it
    exceeds a real outage at that site -- which is "we could not check", not
    "we checked and it is fine".
    """
    (tmp_path / "site.toml").write_text("[array]\n", encoding="utf-8")
    r = {x.name: x for x in check_all(tmp_path)}["gate_below_physics"]
    assert r.status == UNKNOWN and not r.ok
    assert "flat constant" in r.detail


def test_a_REGRESSED_derivation_is_REFUTED(tmp_path, monkeypatch):
    """☠️ What this claim can still catch. The derived gate is
    below `expected` by construction, so a claim that only asserted that would
    be unfalsifiable -- the trap the previous version of this code named and
    that #814 walked into. It fails when the DERIVATION regresses.
    """
    import tnv.claims as C

    monkeypatch.setattr("tnv.detect._same_frame_gate_from_cfg",
                        lambda cfg, site: (99.0, None))
    r = _physics_site(tmp_path, 3.58)
    assert r.status == REFUTED, r.detail
    assert "regressed" in r.detail


# --------------------------------------------------------------------------- #
# the runner itself                                                            #
# --------------------------------------------------------------------------- #

def test_a_partially_joining_crop_cache_is_REFUTED(tmp_path):
    """⚠️ The floor was 0.5, which is the state a MULTI-SORTIE site lands in:
    block 087 exists as three segment dirs, so a cache built before a re-detect
    that adds a sortie sits at 50-67% and read `holds`. The trainer then learns
    from whichever half survived, and nothing checks whether the missing half
    is correlated with the label.
    """
    site = _site(tmp_path, detections=[{"detection_id": "d%d" % i}
                                       for i in range(100)])
    crops = tmp_path / "crops"
    crops.mkdir()
    for i in range(60):
        (crops / f"d{i}.npy").write_bytes(b"")
    r = {x.name: x for x in check_all(site, crop_dir=crops)}["crop_cache_joins"]
    assert r.status == REFUTED, r.detail
    # 1 dp, not 0: at `{:.0%}` the refusal at 49.6% and the pass at 50.0%
    # printed the SAME number, so a quoted percentage could not be traced back
    # to the branch that produced it.
    assert "60.0%" in r.detail


def test_a_shrinking_registry_RAISES_rather_than_reporting_a_shorter_list(
        tmp_path, monkeypatch):
    """🔴 Zero-of-zero reads as all-clear. `check_all` iterates a registry built
    by import-time decorators, so a refactor that splits the claims across
    modules and fails to import one of them drops that claim, reports on the
    rest, and exits 0 — in the module whose one rule is that "we could not
    check" must never read as "we checked".
    """
    import tnv.claims as C
    monkeypatch.setattr(C, "_REGISTRY", C._REGISTRY[:2])
    with pytest.raises(RuntimeError, match="missing from the registry"):
        check_all(tmp_path)


def test_a_claim_asking_for_an_input_check_all_cannot_supply_RAISES(
        tmp_path, monkeypatch):
    """⚠️ The quiet version of the same fault. A claim written
    `def _x(site, holdout=None)` and never wired runs at its default forever
    and prints "no --holdout given" to a user who gave one — a real input
    discarded, reported as a missing one.
    """
    import tnv.claims as C

    def _needs_something(site, gold_set=None):
        return C.ClaimResult("boom", HOLDS, "")

    monkeypatch.setattr(C, "_REGISTRY", [("boom", "says", _needs_something)])
    monkeypatch.setattr(C, "_EXPECTED_CLAIMS", frozenset({"boom"}))
    with pytest.raises(RuntimeError, match="cannot supply"):
        check_all(tmp_path)


def test_json_output_is_JSON_and_carries_ok(tmp_path, capsys, monkeypatch):
    """⚠️ The summary line printed OUTSIDE the `--json` branch, so
    `json.load(stdout)` raised "Extra data" and the machine-readable path — the
    one CI would take — was unusable. And `ok` is a property, so `r.__dict__`
    omitted it: a consumer left to re-derive it writes `status != "refuted"`,
    the exact inversion this module exists to prevent.
    """
    import sys

    import tnv.claims as C
    monkeypatch.setattr(sys, "argv", ["tnv.claims", str(tmp_path), "--json"])
    C.main()
    rows = json.loads(capsys.readouterr().out)
    assert {r["name"] for r in rows} == set(C._EXPECTED_CLAIMS)
    for r in rows:
        assert r["ok"] is (r["status"] == HOLDS)


def test_the_unstamped_claim_says_WHICH_failure_it_is(tmp_path):
    """🔴 The two fates of an unstamped verdict are OPPOSITES, and this
    message used to assert the wrong one.

    `grid_join_decision` returns UNGATED only when NEITHER side carries a
    version. Once the run is stamped, an unstamped verdict is STALE and
    REFUSED. The claim said "admitted UNGATED" unconditionally — naming the
    DANGEROUS failure (a silent join onto glass nobody checked) while the SAFE
    one (the label is simply absent) was what actually happened.

    Opposite consequence, opposite remedy: an ungated join needs the run
    stamped; a refused one needs the verdict re-keyed by position. A reader
    following the wrong branch fixes a problem they do not have.
    """
    site = tmp_path / "s"
    (site / "review_queue").mkdir(parents=True)
    (site / "review_queue" / "adjudications.json").write_text(json.dumps(
        {"adjudications": {"k": {"verdict": "confirmed", "module_id": "f:r0m0"}}}),
        encoding="utf-8")

    # No site.toml ⇒ the current grid cannot be resolved ⇒ UNGATED, admitted.
    r = {x.name: x for x in check_all(site)}["labels_carry_their_grid"]
    assert r.status == REFUTED
    assert r.evidence["unstamped_consequence"] == "ungated_admitted"
    assert "UNGATED" in r.detail

    # A resolvable current grid ⇒ the join is REFUSED, not admitted.
    (site / "site.toml").write_text(
        "[array]\nmodule_width_m = 1.002\nmodule_length_m = 2.008\n",
        encoding="utf-8")
    r2 = {x.name: x for x in check_all(site)}["labels_carry_their_grid"]
    assert r2.status == REFUTED
    assert r2.evidence["unstamped_consequence"] == "refused", (
        "a stamped run REFUSES an unstamped verdict; it does not admit it")
    assert "REFUSED" in r2.detail
    assert "UNGATED" not in r2.detail, (
        "naming the dangerous failure while the safe one is happening sends "
        "the reader to fix the wrong thing")
