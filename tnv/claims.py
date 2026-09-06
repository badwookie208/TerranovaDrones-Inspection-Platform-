"""Claims that can be re-checked, so a stale one FAILS instead of being quoted.

    python -m tnv.claims <site_dir>
    python -m tnv.claims <site_dir> --json

🔴 WHY THIS EXISTS. This platform does not have a recall problem. Every
expensive mistake of 2026-09-01/04 was a constraint that had been measured,
written down, and READ — then used past what it held:

* `+0.3 to +2.8 K` was quoted as a blocker for a day after the quantity it
  measured had changed (#769).
* `n_distinct_modules`' docstring names the exact 1–3 m GPS limit that later
  killed three separate offset fits; it was read three times first (#787).
* `reference-workbench` warned that the crop cache is keyed by `detection_id`
  and "a `tnv run` orphans it". A crop cache was built anyway, and the orphaning
  was found by running the trainer and getting `n=0` (#794).

More memory would have prevented none of them. **A recorded constraint has to be
able to fail something.** That is the whole of this module.

## The one rule

``UNKNOWN IS NOT ``HOLDS``. A claim whose evidence cannot be reached is
reported as unknown and exits non-zero, because "we could not check" and "we
checked and it is fine" are the same sentence to a reader and opposite facts.
Every failure this module exists to catch had the shape of a check that could
not run being read as a check that passed.

## What belongs here

A claim is checkable when its evidence is ON DISK and cheap to re-read. That is
a deliberately narrow bar: it excludes anything needing a flight, an operator,
or a retrain, and those belong in a memo where a human decides. It includes the
joins, thresholds and provenance that silently rot between runs — which is
exactly the population that rotted.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

HOLDS, REFUTED, UNKNOWN = "holds", "refuted", "unknown"


@dataclass
class ClaimResult:
    name: str
    status: str
    detail: str
    evidence: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        """⚠️ Only ``holds``. `unknown` is not ok — see the module docstring."""
        return self.status == HOLDS


_REGISTRY: "list[tuple[str, str, Callable]]" = []


def claim(name: str, says: str):
    """Register a check. ``says`` is the claim in one sentence, as a reader
    would quote it — the check exists to make that sentence falsifiable."""
    def deco(fn):
        _REGISTRY.append((name, says, fn))
        return fn
    return deco


# --------------------------------------------------------------------------- #
# the claims
# --------------------------------------------------------------------------- #

@claim("crop_cache_joins",
       "the rejector's celsius crop cache describes the CURRENT detections")
def _crop_cache_joins(site: Path, crop_dir: "Path | None") -> ClaimResult:
    """🔴 Measured 2026-09-04: the cache joined 0 of 9,131 live detections while
    still matching 1,275 of the pre-run corpus. `detection_id` is uuid4 and
    survives 0 of 102 re-runs, so a cache built before a re-detect describes
    detections that no longer exist — and the trainer reports `n=0`, a clean
    exit meaning "nothing to learn from"."""
    det = site / "analysis" / "solar_detections.json"
    if crop_dir is None:
        return ClaimResult("crop_cache_joins", UNKNOWN,
                           "no --crop-dir given; cache location is outside the "
                           "repo (ADR-0032) and cannot be discovered")
    if not det.is_file() or not Path(crop_dir).is_dir():
        return ClaimResult("crop_cache_joins", UNKNOWN,
                           "detections or crop dir not readable")
    live = {d["detection_id"] for d in json.loads(det.read_text(encoding="utf-8"))}
    crops = {os.path.basename(p)[:-4]
             for p in glob.glob(str(Path(crop_dir) / "*.npy"))}
    hit = len(live & crops)
    ev = {"live": len(live), "crops": len(crops), "joined": hit}
    if not crops:
        return ClaimResult("crop_cache_joins", UNKNOWN, "crop dir is empty", ev)
    # ⚠️ The mirror of the line above, and it was missing: with NO
    # detections the intersection is empty and the check read REFUTED --
    # "0 of 0 live detections have a crop". Nothing to check is not
    # checked-and-wrong, in either direction.
    if not live:
        return ClaimResult("crop_cache_joins", UNKNOWN,
                           "no detections on this site yet", ev)
    if hit == 0:
        return ClaimResult(
            "crop_cache_joins", REFUTED,
            f"0 of {len(live)} live detections have a crop. Regenerate: "
            "scripts/build_celsius_crop_cache.py", ev)
    frac = hit / len(live)
    ev["joined_fraction"] = round(frac, 4)
    # ⚠️ 0.95, not 0.5, and the number is not a taste call. The first cut
    # passed at half coverage, which is the exact state a MULTI-SORTIE site
    # lands in: block 087 exists as `2026-08-11`, `-seg2` and `-seg3`, so a
    # cache built before a re-detect that adds a sortie sits at 50-67% and read
    # `holds -- the crop cache describes the CURRENT detections`. The trainer
    # then learns from whichever half survived, and NOTHING checks whether the
    # missing half is correlated with the label -- which is precisely the
    # question `holdout_is_random` exists to ask, asked about the same corpus.
    #
    # Printed to 1 dp for a second reason: at `{:.0%}` the refusal at 49.6% and
    # the pass at 50.0% printed the SAME NUMBER, so a quoted percentage could
    # not be traced back to which branch produced it.
    if frac < 0.95:
        return ClaimResult(
            "crop_cache_joins", REFUTED,
            f"only {frac:.1%} ({hit} of {len(live)}) of live detections have a "
            "crop. Regenerate: scripts/build_celsius_crop_cache.py", ev)
    return ClaimResult("crop_cache_joins", HOLDS,
                       f"{hit} of {len(live)} live detections have a crop "
                       f"({frac:.1%})", ev)


@claim("holdout_is_random",
       "the evaluation holdout is still a random sample of the corpus")
def _holdout_is_random(site: Path, holdout: "Path | None") -> ClaimResult:
    """🔴 Measured 2026-09-04: after a re-detect the uniform-random 400 retained
    90.0% of confirmed against 72.4% of rejected — dropout CORRELATED WITH THE
    LABEL, base rate 69.4% -> 64.6%. A surviving sample is not a random one, and
    a threshold measured on it is measured on the wrong population. The model
    card already recorded the tell: "that base-rate mismatch is impossible in a
    genuine random sample"."""
    if holdout is None:
        return ClaimResult("holdout_is_random", UNKNOWN, "no --holdout given")
    adjp = site / "review_queue" / "adjudications.json"
    detp = site / "analysis" / "solar_detections.json"
    if not (holdout.is_file() and adjp.is_file() and detp.is_file()):
        return ClaimResult("holdout_is_random", UNKNOWN, "inputs not readable")
    raw = json.loads(holdout.read_text(encoding="utf-8"))
    ids = set(raw.get("ids", raw) if isinstance(raw, dict) else raw)
    # 🔴 THE MEMBERSHIP KEY IS `module_id`, NOT `detection_id`.
    # `detection_id` is uuid4 and survives 0 of 102 re-runs, so a holdout keyed
    # on it is guaranteed to stop matching -- which is the fault this claim
    # exists to catch, and the claim was committing it in its own join.
    # Measured 2026-09-04 on the redraw: `adj.get(i)` matched 0 of 600 members
    # while 114 of them carried a verdict reachable by `module_id`, and the
    # claim reported "no usable verdicts in the holdout".
    #
    # ⚠️ NOT tautological once the holdout is drawn in module_id space.
    # The question stays falsifiable: a member is RETAINED only if a uniquely
    # keyed detection exists at its module_id TODAY. Immediately after a draw
    # that is every member, because the sample was drawn from this corpus -- as
    # it should be. It starts failing the moment a re-detect stops firing at
    # those positions, which is exactly the event that killed the last one.
    adj = json.loads(adjp.read_text(encoding="utf-8"))["adjudications"]
    # 🔴 THE PREFIX, and the check that it IS one. A drawn holdout is
    # only a random sample while membership is decided by the DRAW. Taking
    # every member that happens to carry a verdict lets "already labelled"
    # decide instead -- and on this corpus that is the top-500 by |dT| plus the
    # top-400 by the model's own score. See `tnv/holdout.py` for the measured
    # instance: 112 scattered members at a 50.9% real rate against a population
    # measured at 29.6%.
    import tnv.holdout as _H
    _pre = _H.adjudicated_prefix(
        raw if isinstance(raw, dict) else {"ids": list(raw)},
        *_H.verdict_index(adj), ambiguous_mods=_H.ambiguous_modules(adj))
    hold_mods = set(_pre["module_ids"])
    if not _pre["legacy"]:
        # Only the prefix counts as the holdout, so the id join below must not
        # re-admit the scattered remainder through the other key.
        ids = set(_pre["ids"])
    by_mod: dict = {}
    for d in json.loads(detp.read_text(encoding="utf-8")):
        m = d.get("module_id")
        if m:
            by_mod.setdefault(m, []).append(d)
    uniq = {m: v[0] for m, v in by_mod.items() if len(v) == 1}
    # ⚠️ NOTHING TO JOIN ON IS NOT A WIPEOUT. `module_id` came from the
    # crop-to-module arc; a hotspot-only corpus legitimately has none, and then
    # every verdict fails to join for a reason that has nothing to do with the
    # holdout. Reporting that as REFUTED ("the holdout describes detections
    # that no longer exist") names the wrong cause and sends the owner to
    # re-draw a sample that is fine -- and the fix for #794's real wipeout,
    # written a few lines below, would have done exactly that. Found by
    # `tests/test_rejector_trainer_split.py`, whose synthetic corpus carries no
    # module_id at all, refusing to train.
    if not by_mod:
        return ClaimResult(
            "holdout_is_random", UNKNOWN,
            "no detection in this corpus carries a module_id, so there is no "
            "re-run-survivable key to test retention against")
    # The verdict for a member, reached from EITHER key. A pre-2026-09-04
    # holdout is a bare list of the ids that were current when it was
    # adjudicated, so `adj` is keyed by them; a drawn holdout carries
    # module_ids. Both are read, and neither format needs converting.
    adj_by_mod: dict = {}
    for _rec in adj.values():
        _m = _rec.get("module_id")
        if _m:
            adj_by_mod.setdefault(_m, []).append(_rec)
    # ⚠️ AMBIGUOUS VERDICTS ARE DROPPED, NOT PICKED. Two verdicts on one
    # module cannot be attributed, and choosing one would put a human's
    # judgement on glass they did not look at -- the same rule the trainer's
    # loader applies, and it has to be the same rule or the two disagree about
    # what the holdout contains.
    adj_by_mod = {m: v[0] for m, v in adj_by_mod.items() if len(v) == 1}

    members: list = []
    for m in hold_mods:
        r = adj_by_mod.get(m)
        if r:
            members.append((m, r))
    for i in ids:
        r = adj.get(i)
        # Skip one already reached by module_id, so a holdout carrying both
        # keys does not count a member twice.
        if r and r.get("module_id") in hold_mods:
            continue
        if r:
            members.append((r.get("module_id"), r))

    kept = {"confirmed": 0, "rejected": 0}
    orig = {"confirmed": 0, "rejected": 0}
    for mod, r in members:
        if r.get("verdict") not in orig:
            continue
        orig[r["verdict"]] += 1
        if mod is not None and uniq.get(mod) is not None:
            kept[r["verdict"]] += 1
    ev0 = {k: v for k, v in _pre.items() if k not in ("members", "ids",
                                                     "module_ids")}
    # ⛔ A member that cannot be keyed or cannot be attributed is not a
    # holdout member, and reporting on the rest as though it were would be a
    # smaller audit passing for a complete one.
    _blocked = (_pre["n_ambiguous_in_prefix"] or 0) + (
        _pre["n_unkeyable_in_prefix"] or 0)
    if _blocked:
        return ClaimResult(
            "holdout_is_random", REFUTED,
            f"{_blocked} member(s) inside the prefix cannot be held out -- "
            f"{_pre['n_ambiguous_in_prefix']} carry more than one verdict on "
            f"the same module, {_pre['n_unkeyable_in_prefix']} carry no "
            "module_id. Those would be TRAINED ON while a run reported them "
            "excluded: " + ", ".join(str(m) for m in _pre["blocked_modules"][:5]),
            ev0)
    if not sum(orig.values()):
        n_out = _pre["n_outside_prefix"] or 0
        return ClaimResult(
            "holdout_is_random", UNKNOWN,
            "no usable verdicts at the TOP of the draw yet"
            + (f" ({n_out} adjudicated member(s) sit further down; those are "
               "training data, not holdout -- adjudicate from the top)"
               if n_out else "")
            + ". A freshly drawn holdout reads this way until it is worked; it "
              "is not evidence about randomness either way.", ev0)
    ret = {k: (kept[k] / orig[k] if orig[k] else None) for k in orig}
    ev = {"original": orig, "retained": kept, "retention": ret, **ev0}
    if any(v is None for v in ret.values()):
        return ClaimResult("holdout_is_random", UNKNOWN,
                           "a class is absent from the holdout", ev)
    # 🔴 THE WIPEOUT BRANCH, AND IT WAS MISSING. With no survivors at all
    # retention is 0.0 in BOTH classes, the gap is 0.0, and the first cut of
    # this check returned `holds -- retention within 0.0 points across classes`
    # on a holdout that had been 100% destroyed. That is #794's exact shape --
    # total orphaning by a re-detect -- and a total wipeout is PERFECTLY
    # uncorrelated with the label, so the class-balance test it is built on
    # cannot see it. The audit module reproducing, in its own arithmetic, the
    # generator it was written to break.
    if not sum(kept.values()):
        return ClaimResult(
            "holdout_is_random", REFUTED,
            f"NOTHING survived: 0 of {sum(orig.values())} holdout verdicts "
            "still join a uniquely-keyed detection. The holdout does not "
            "sample the current corpus at all -- it describes detections that "
            "no longer exist. Re-draw it from the current detections.", ev)
    gap = abs(ret["confirmed"] - ret["rejected"]) * 100
    # The sampling noise of a DIFFERENCE OF TWO RETENTION PROPORTIONS, at the
    # n this holdout actually has. The first cut used a flat 5.0 points and
    # justified it by the model card's 25.1-34.1 CI -- a non-sequitur: that CI
    # is on population PRECISION, a different quantity at a different n, and
    # says nothing about this difference. On the real holdout (278/122, ~80%
    # retention) the SE is 4.34 points, so a flat 5.0 is 1.15 sigma and a
    # genuinely random dropout exceeds it about a quarter of the time. The
    # measured incident was 17.6 points -- 4.1 sigma -- and any threshold from
    # 2 to 13 would have caught it. The constant was load-bearing only for the
    # NEXT, smaller case, which is the one it was not calibrated for.
    se = 100.0 * (sum(ret[k] * (1 - ret[k]) / orig[k] for k in orig)) ** 0.5
    z = gap / se if se > 0 else 0.0
    ev.update({"gap_points": round(gap, 2), "se_points": round(se, 2),
               "z": round(z, 2), "detectable_at_2sigma_points": round(2 * se, 2)})
    # No power at small n: 2 verdicts per class would otherwise ESTABLISH the
    # claim. Below the floor the honest answer is that the test cannot see a
    # correlation, which is unknown -- and unknown is not holds.
    _MIN_PER_CLASS = 30
    if min(orig.values()) < _MIN_PER_CLASS:
        return ClaimResult(
            "holdout_is_random", UNKNOWN,
            f"only {min(orig.values())} verdicts in the smaller class "
            f"(floor {_MIN_PER_CLASS}); the class-balance test has no power "
            "here, so a correlated dropout would not show up", ev)
    if z > 2.0:
        return ClaimResult(
            "holdout_is_random", REFUTED,
            f"retention differs by {gap:.1f} points between classes "
            f"(confirmed {ret['confirmed']:.1%}, rejected {ret['rejected']:.1%}; "
            f"{z:.1f} sigma) -- dropout is correlated with the label, so this "
            "is no longer a random sample. Re-draw it from the current "
            "detections.", ev)
    # ⚠️ FULL RETENTION IS ITS OWN SENTENCE. At 100% in both classes the
    # binomial variance is zero, so the line below would report "could have
    # detected a 0.0-point difference" -- literally true (nothing has dropped
    # out, so any dropout would be visible) and unreadable as anything but a
    # bug. A message a reader distrusts is a message that stops being read, and
    # this is the expected state right after a draw.
    if kept == orig:
        return ClaimResult(
            "holdout_is_random", HOLDS,
            f"all {sum(orig.values())} adjudicated members still join a "
            f"uniquely keyed detection ({orig['confirmed']} confirmed, "
            f"{orig['rejected']} rejected) -- nothing has dropped out, so "
            "there is no dropout to be correlated with anything", ev)
    # ⚠️ The pass states WHAT IT COVERS. "within 0.4 points" alone reads as a
    # tight result even when the sample could not have resolved 12.
    return ClaimResult(
        "holdout_is_random", HOLDS,
        f"retention differs by {gap:.1f} points ({z:.1f} sigma); this sample "
        f"could have detected a {2 * se:.1f}-point difference", ev)


@claim("gate_below_physics",
       "the same-frame gate sits below what a real outage produces here")
def _gate_below_physics(site: Path) -> ClaimResult:
    """🔴 `DEFAULT_SAME_FRAME_EXCESS_K` was derived at block 072 (wind 3.10 m/s)
    and applied globally. A real outage is `eta*G/U` with Faiman
    `U = 25.0 + 6.84*v`, so the signal SHRINKS as wind rises: above roughly
    5 m/s the flat constant EXCEEDS it and the gate rejects the faults it exists
    to protect. #769 made it derivable from the site and #814 made the pipeline
    actually use it; this checks the site supplies what that needs, and that the
    derivation still returns a gate below the physics."""
    import tomllib
    from ml.inference.solar.thermal.uniform_anomaly import (
        DEFAULT_SAME_FRAME_EXCESS_K, derated_efficiency,
        expected_outage_excess_k)
    p = site / "site.toml"
    if not p.is_file():
        return ClaimResult("gate_below_physics", UNKNOWN, "no site.toml")
    cfg = tomllib.load(open(p, "rb"))
    acq = cfg.get("acquisition", {}) or {}
    from tnv.irradiance import resolve_irradiance_w_per_m2
    G = resolve_irradiance_w_per_m2(acq)[0]
    v = acq.get("wind_avg_m_per_s")
    # 🔴 THROUGH THE SAME RESOLVERS DETECT USES. The first cut of this
    # check read `[array].module_w_dc`, `module_long_m` and `module_short_m` --
    # names that appear in ZERO of 26 site.toml files. The real keys are
    # `[loss_model].module_w_dc` and `[array].module_width_m` /
    # `module_length_m`, and dims resolve through a module DATASHEET when
    # `module_model` is declared.
    #
    # So the claim could never return anything but `unknown`, while printing
    # "site does not supply irradiance, wind and module geometry" about block
    # 087 -- the best-documented site here, which supplies all three. A check
    # that cannot PASS reads exactly like a site with missing data, which is
    # this platform's own failure generator running in the one module written
    # to end it. Found by review, not by the check.
    from tnv.detect import _module_dims_from_cfg
    dims = _module_dims_from_cfg(cfg, site)
    w = ((cfg.get("loss_model", {}) or {}).get("module_w_dc")
         or (cfg.get("array", {}) or {}).get("module_w_dc"))
    # 🔴 A WIND OF EXACTLY 0.0 IS THE UNFILLED DEFAULT, NOT A MEASUREMENT.
    # `0.0 is not None`, so it sailed through the guard below -- and it is the
    # single most FAVOURABLE input this arithmetic takes, because U = 25 + 6.84v
    # is minimised at v=0 and the expected excess is therefore maximised. Six
    # site.toml files carry it under a comment reading "FILL THESE AT THE SITE".
    # Rebuilding #612 (`0 m/s -- PASS` printed for a measurement IEC REQUIRES)
    # inside the module written to prevent #612 is not a risk worth carrying for
    # the rare genuinely dead-calm flight; that flight can say so by recording
    # any nonzero value, and until it does the honest status is unknown.
    if v is not None and float(v) == 0.0:
        v = None
    if None in (G, v) or not dims or not w:
        return ClaimResult(
            "gate_below_physics", UNKNOWN,
            "site does not supply irradiance, a nonzero measured wind and "
            "module geometry, so the gate falls back to the flat constant "
            "derived at another site",
            {"G": G, "wind": v, "module_w_dc": w, "module_dims": dims})
    S, L = dims                      # (width_m, length_m)
    # ⭐ The gate itself comes from the SAME helper the pipeline uses.
    # A claim that computed it separately could certify a number the detector
    # does not apply -- precisely what this module exists to prevent.
    # ⚠️ DERATED, and the choice is stated because it decides the answer.
    # nameplate/area is the STC efficiency, ~13% high; at G=982 it says the
    # 3.0 K constant sits below physics right across the 5.0-5.9 m/s band while
    # the derated figure says it sits ABOVE. Erring high here would print
    # `holds` at exactly the wind `uniform_anomaly`'s own docstring names as
    # the point where a real outage starts falling under the constant.
    eta_stc = float(w) / (float(L) * float(S) * 1000.0)
    eta = derated_efficiency(eta_stc)
    exp = expected_outage_excess_k(float(G), float(v), eta)
    # 🔴 THIS CLAIM'S QUESTION CHANGED WHEN #814 WIRED THE GATE, and
    # leaving it as it was would have made it UNFALSIFIABLE.
    #
    # Before, the pipeline applied the flat constant and this asked "does that
    # constant sit below what a real outage produces here" -- a question that
    # could fail, and did at 5 m/s. Now the pipeline derives the gate as
    # `min(flat, 0.77 * expected)`, which is below `expected` BY CONSTRUCTION,
    # so that sentence can no longer be false. The previous version of this
    # comment predicted exactly that and refused to report the derived value
    # for the reason; the fix removed the hazard it was guarding and created
    # this one.
    #
    # ⇒ The question moves to what CAN still be wrong:
    #
    #   * the site cannot supply its physics -> the flat constant is in force
    #     and NOTHING here can tell whether it exceeds a real outage at this
    #     site. That is UNKNOWN, it is non-ok, and it is the state most sites
    #     are in.
    #   * the site can -> the derived gate must actually come out below
    #     `expected`. It will, unless `same_frame_gate_for` or the eta/derate
    #     path regresses -- which is a real defect this can catch.
    from tnv.detect import _same_frame_gate_from_cfg
    gate, fallback = _same_frame_gate_from_cfg(cfg, site)
    ev = {"expected_outage_k": round(exp, 2), "gate_k": round(gate, 3),
          "gate_source": ("flat DEFAULT_SAME_FRAME_EXCESS_K (site physics "
                          "unavailable)" if fallback
                          else "derived from this site's irradiance, wind and "
                               "derated eta"),
          "eta_stc": round(eta_stc, 4), "eta_derated": round(eta, 4),
          "wind_m_s": v, "irradiance": G}
    # ⚠️ NO `if fallback:` BRANCH HERE, and its absence is deliberate.
    # An earlier cut had one, and mutation testing showed it was UNREACHABLE:
    # the guard above already returns UNKNOWN whenever the site cannot supply
    # irradiance, a nonzero wind and module geometry, which is exactly when the
    # helper would report a fallback. Dead code in an audit module is worse than
    # dead code elsewhere -- it reads as a handled case that has never run.
    if gate > exp:
        return ClaimResult(
            "gate_below_physics", REFUTED,
            f"the derived gate {gate:.2f} K EXCEEDS the {exp:.2f} K a full "
            f"outage produces here (G={float(G):.0f} W/m2, "
            f"wind={float(v):.2f} m/s, eta {eta:.4f} derated). A real outage "
            "is rejected. The derivation in `_same_frame_gate_from_cfg` has "
            "regressed -- it is supposed to return min(flat, 0.77*expected).",
            ev)
    from ml.inference.solar.thermal.uniform_anomaly import (
        DEFAULT_SAME_FRAME_EXCESS_K as _FLAT)
    would_have = _FLAT > exp
    return ClaimResult(
        "gate_below_physics", HOLDS,
        f"the derived gate {gate:.2f} K is below the {exp:.2f} K a full outage "
        "produces here"
        + (f" -- and the derivation is LOAD-BEARING at this site: the flat "
           f"{_FLAT} K would have EXCEEDED it" if would_have
           else f" (the flat {_FLAT} K would also have been below it)"), ev)


@claim("labels_carry_their_grid",
       "every adjudication records the crop grid its module_id belongs to")
def _labels_carry_grid(site: Path) -> ClaimResult:
    """🔴 `module_id` is a POSITION IN A GRID and means nothing without it.

    An unstamped verdict has one of TWO fates and they are opposites:

    * the current run is **also** unstamped ⇒ the join is admitted **UNGATED**,
      the guard cannot run, and "no verdicts refused" reads as "the grids agree"
      when it means "nobody asked". Measured 2026-09-01: 622 of 1,277.
    * the current run **is** stamped ⇒ the join is **REFUSED**, and the label is
      absent from the deliverable rather than silently wrong. Measured
      2026-09-06 after a re-detect: 22 of 1,529, of which 5 resolve to a module
      and are refused.

    ⚠️ The detail this claim emits must say WHICH, because they have opposite
    consequences and opposite remedies. Stating the dangerous one while the safe
    one is happening sends the reader to fix a problem they do not have.
    """
    import tomllib
    p = site / "review_queue" / "adjudications.json"
    if not p.is_file():
        return ClaimResult("labels_carry_their_grid", UNKNOWN,
                           "no adjudications on this site")
    adj = json.loads(p.read_text(encoding="utf-8"))["adjudications"]
    with_mod = [v for v in adj.values() if v.get("module_id")]
    bare = [v for v in with_mod if not v.get("crop_grid_version")]
    # 🔴 STAMPED IS NOT AGREED, AND THE CONSUMER CHECKS AGREEMENT. The first
    # cut asserted only that the field was PRESENT. But
    # `train_artifact_rejector.py` skips a verdict whose stamp does not equal
    # the CURRENT grid (`skipped["stale_crop_grid"]`), so a site whose 1,274
    # verdicts all carry the pre-correction `dims:1.130x2.280` while the site
    # now resolves `dims:1.002x2.008+gsd:...` reported `holds -- all 1274
    # stamped` while the trainer skipped 1,274 of 1,274 and returned `n=0`.
    # The stamp exists so the guard can RUN; a claim that never checks the
    # guard PASSES is the same check-that-cannot-fail this module exists for.
    # The current grid is computable from the same site.toml already open.
    current = None
    cfgp = site / "site.toml"
    if cfgp.is_file():
        try:
            from tnv.detect import (_gsd_calibration_from_cfg,
                                    _module_dims_from_cfg, _module_gap_from_cfg)
            from ml.inference.solar.thermal.module_crops import crop_grid_version
            cfg = tomllib.load(open(cfgp, "rb"))
            current = crop_grid_version(_module_dims_from_cfg(cfg, site),
                                        _gsd_calibration_from_cfg(cfg),
                                        _module_gap_from_cfg(cfg))
        except Exception:
            current = None
    stale = ([v for v in with_mod
              if v.get("crop_grid_version")
              and v["crop_grid_version"] != current] if current else [])
    ev = {"total": len(adj), "with_module_id": len(with_mod),
          "unstamped": len(bare), "current_grid": current,
          "stamped_stale": len(stale)}
    if not with_mod:
        return ClaimResult("labels_carry_their_grid", UNKNOWN,
                           "no verdict carries a module_id", ev)
    if bare:
        # 🔴 WHICH FAILURE IT IS DEPENDS ON THE *CURRENT* RUN, and the two are
        # opposites. `grid_join_decision` returns UNGATED only when NEITHER
        # side carries a version; once the run is stamped, an unstamped verdict
        # is STALE and REFUSED.
        #
        # ⛔ This message asserted "admitted UNGATED" unconditionally, and by
        # 2026-09-06 that was false on the only real corpus: block 087's
        # detections carry a stamp, so its 22 unstamped verdicts are REFUSED,
        # not admitted. The claim was naming the DANGEROUS failure (silent
        # wrong joins) while the SAFE one (lost labels) was happening --
        # opposite consequence, opposite remedy, and the reader is sent to fix
        # the wrong thing. Measured the same day: the grid those verdicts were
        # recorded against really had moved (median 7.8 px, p95 64 px), so the
        # refusal is correct and re-keying, not stamping, is the recovery.
        ungated = current is None
        ev["unstamped_consequence"] = "ungated_admitted" if ungated else "refused"
        return ClaimResult(
            "labels_carry_their_grid", REFUTED,
            f"{len(bare)} of {len(with_mod)} verdicts carry a module_id with no "
            "crop_grid_version, so the guard has nothing to compare. " + (
                "This run is ALSO unstamped, so those joins are admitted "
                "UNGATED -- silently, onto glass nobody checked. Re-run detect "
                "to stamp the run, then "
                if ungated else
                "This run IS stamped, so those joins are REFUSED and those "
                "labels are absent from the deliverable rather than wrong. "
                "Recover them by POSITION -- their frame-space polygons did "
                "not move even though the grid did: "
            ) + "scripts/rekey_adjudications_to_new_grid.py --apply", ev)
    if current is None:
        return ClaimResult(
            "labels_carry_their_grid", UNKNOWN,
            f"all {len(with_mod)} carry a stamp, but the site's CURRENT grid "
            "could not be resolved, so whether those stamps still match it is "
            "unchecked -- and a stamp nobody compares is not a guard", ev)
    if stale:
        return ClaimResult(
            "labels_carry_their_grid", REFUTED,
            f"{len(stale)} of {len(with_mod)} verdicts are stamped with a grid "
            f"the site no longer uses (current {current}). The trainer SKIPS "
            "every one of them, reporting a clean run over a corpus it never "
            "read. Run scripts/rekey_adjudications_to_new_grid.py --apply", ev)
    return ClaimResult("labels_carry_their_grid", HOLDS,
                       f"all {len(with_mod)} stamped, and all on the current "
                       f"grid ({current})", ev)


@claim("irradiance_is_traceable",
       "the irradiance reading names the instrument that produced it")
def _irradiance_traceable(site: Path) -> ClaimResult:
    """⚠️ A number is not a measurement without an instrument. Survivable while
    the report states a condition; not survivable the moment anyone signs an
    IEC TS 62446-3 conformance statement on it (#791)."""
    import tomllib
    from tnv.irradiance import (irradiance_traceability,
                                resolve_irradiance_w_per_m2)
    p = site / "site.toml"
    if not p.is_file():
        return ClaimResult("irradiance_is_traceable", UNKNOWN, "no site.toml")
    from tnv.irradiance import irradiance_cal_staleness
    cfg = tomllib.load(open(p, "rb"))
    acq = cfg.get("acquisition", {}) or {}
    G = resolve_irradiance_w_per_m2(acq)[0]
    # ⚠️ `is None` was the whole guard, so the unfilled 0.0 that four
    # acme-energy sites carry counted as "irradiance recorded" and this check
    # would certify the traceability of a 0 W/m2 reading.
    if G is None or float(G) <= 0.0:
        return ClaimResult("irradiance_is_traceable", UNKNOWN,
                           "no usable irradiance recorded at all",
                           {"irradiance_w_per_m2": G})
    flight_date = (cfg.get("flight", {}) or {}).get("date")
    prov, gaps = irradiance_traceability(acq, flight_date)
    if gaps:
        return ClaimResult("irradiance_is_traceable", REFUTED,
                           "missing " + ", ".join(gaps), {"gaps": gaps})
    # 🔴 `irradiance_traceability` returns `gaps == []` for a STALE and for an
    # UNPARSEABLE calibration date -- it encodes both in the provenance STRING,
    # because its consumers print that string. Branching on `gaps` alone
    # therefore reported `holds` on an instrument eight years past its 730-day
    # interval, and on a date reading "soon". This claim exists for the moment
    # someone signs an IEC TS 62446-3 conformance statement; `holds` there is a
    # signature on an uncalibrated measurement.
    stale = irradiance_cal_staleness(acq, flight_date)
    ev = {"provenance": prov, "calibration_stale": stale,
          "flight_date": flight_date}
    if stale is None:
        return ClaimResult(
            "irradiance_is_traceable", UNKNOWN,
            f"{prov} -- the calibration date cannot be read, so its age is "
            "unknown, and an unreadable date is not a fresh one", ev)
    if stale:
        return ClaimResult(
            "irradiance_is_traceable", REFUTED,
            f"{prov} -- past the calibration interval. The reading is not "
            "traceable to an in-date instrument and must not carry an IEC "
            "conformance claim.", ev)
    return ClaimResult("irradiance_is_traceable", HOLDS, prov, ev)


# --------------------------------------------------------------------------- #

#: Every claim this module is supposed to run. Asserted, not documented.
#:
#: 🔴 Without it a SHRINKING audit is silent. `check_all` iterates a registry
#: built by import-time decorators, so a refactor that splits the claims across
#: modules and fails to import one of them drops that claim, reports on the
#: rest, and exits 0 -- zero-of-zero reading as all-clear, in the module whose
#: one rule is that "we could not check" must never read as "we checked".
_EXPECTED_CLAIMS = frozenset({
    "crop_cache_joins", "holdout_is_random", "gate_below_physics",
    "labels_carry_their_grid", "irradiance_is_traceable",
})


def check_all(site: Path, crop_dir: "Path | None" = None,
              holdout: "Path | None" = None) -> "list[ClaimResult]":
    registered = {name for name, _, _ in _REGISTRY}
    missing = _EXPECTED_CLAIMS - registered
    if missing:
        raise RuntimeError(
            f"claims missing from the registry: {sorted(missing)}. A claim that "
            "does not run cannot fail, and a shorter report is not a better one.")
    # ⚠️ BOUND BY PARAMETER NAME, NOT BY CLAIM NAME. The first cut kept a
    # `{claim_name: (positional args)}` table, so renaming a claim dropped its
    # argument silently: `extra.get(name, ())` yields `()`, the check runs with
    # the default, and a user who passed `--holdout` is told "no --holdout
    # given" -- a real input discarded, reported as a missing one. Binding on
    # the signature makes the table impossible to desynchronise, and the
    # assertion below turns the remaining case (a claim asking for something
    # `main()` cannot supply, which would otherwise run at its default forever)
    # into an import-time-loud failure instead of a permanent quiet `unknown`.
    import inspect
    supplied = {"crop_dir": crop_dir, "holdout": holdout}
    out = []
    for name, says, fn in _REGISTRY:
        params = [p.name for p in inspect.signature(fn).parameters.values()
                  if p.name != "site"
                  and p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)]
        unknown_params = [p for p in params if p not in supplied]
        if unknown_params:
            raise RuntimeError(
                f"claim {name!r} asks for {unknown_params}, which check_all "
                "cannot supply -- it would run at its default and report a "
                "missing input that was never asked for.")
        try:
            out.append(fn(site, **{k: v for k, v in supplied.items()
                                   if k in params}))
        except Exception as exc:      # a broken check is UNKNOWN, never HOLDS
            out.append(ClaimResult(name, UNKNOWN,
                                   f"the check itself raised: {exc!r}"))
        out[-1].evidence.setdefault("says", says)
    return out


def as_dicts(res: "list[ClaimResult]") -> list:
    """JSON-safe rows. ``ok`` is INCLUDED: `r.__dict__` omits it because it is a
    property, and a consumer left to re-derive it writes `status != "refuted"`
    -- the exact inversion this module exists to prevent."""
    return [{**r.__dict__, "ok": r.ok} for r in res]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("site_dir", type=Path)
    ap.add_argument("--crop-dir", type=Path, default=None)
    ap.add_argument("--holdout", type=Path, default=None)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    res = check_all(a.site_dir.resolve(), a.crop_dir, a.holdout)
    bad = [r for r in res if not r.ok]
    if a.json:
        # ⚠️ NOTHING ELSE ON STDOUT. The summary line used to print outside this
        # branch, so `json.load(stdout)` raised "Extra data" and the
        # machine-readable path -- the one CI would take -- was unusable.
        print(json.dumps(as_dicts(res), indent=2, default=str))
        return 1 if bad else 0
    mark = {HOLDS: "  holds ", REFUTED: "REFUTED ", UNKNOWN: "unknown "}
    for r in res:
        print(f"{mark[r.status]} {r.name}")
        print(f"          {r.evidence.get('says','')}")
        print(f"          -> {r.detail}")
    if bad:
        print()
        print(f"{len(bad)} of {len(res)} claim(s) not established "
              "(unknown counts -- see the module docstring).")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
