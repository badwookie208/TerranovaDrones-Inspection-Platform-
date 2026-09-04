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
    if hit == 0:
        return ClaimResult(
            "crop_cache_joins", REFUTED,
            f"0 of {len(live)} live detections have a crop. Regenerate: "
            "scripts/build_celsius_crop_cache.py", ev)
    frac = hit / len(live)
    if frac < 0.5:
        return ClaimResult("crop_cache_joins", REFUTED,
                           f"only {frac:.0%} of live detections have a crop", ev)
    return ClaimResult("crop_cache_joins", HOLDS,
                       f"{hit} of {len(live)} live detections have a crop", ev)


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
    adj = json.loads(adjp.read_text(encoding="utf-8"))["adjudications"]
    by_mod: dict = {}
    for d in json.loads(detp.read_text(encoding="utf-8")):
        m = d.get("module_id")
        if m:
            by_mod.setdefault(m, []).append(d)
    uniq = {m: v[0] for m, v in by_mod.items() if len(v) == 1}
    kept = {"confirmed": 0, "rejected": 0}
    orig = {"confirmed": 0, "rejected": 0}
    for i in ids:
        r = adj.get(i)
        if not r or r.get("verdict") not in orig:
            continue
        orig[r["verdict"]] += 1
        if uniq.get(r.get("module_id")) is not None:
            kept[r["verdict"]] += 1
    if not sum(orig.values()):
        return ClaimResult("holdout_is_random", UNKNOWN,
                           "no usable verdicts in the holdout")
    ret = {k: (kept[k] / orig[k] if orig[k] else None) for k in orig}
    ev = {"original": orig, "retained": kept, "retention": ret}
    if any(v is None for v in ret.values()):
        return ClaimResult("holdout_is_random", UNKNOWN,
                           "a class is absent from the holdout", ev)
    # ⚠️ 5 points is not a tuned number: it is well inside the +/-5% band the
    # card's own 95% CI on population precision (25.1-34.1) already spans, so a
    # gap larger than this cannot be dismissed as sampling noise.
    gap = abs(ret["confirmed"] - ret["rejected"]) * 100
    if gap > 5.0:
        return ClaimResult(
            "holdout_is_random", REFUTED,
            f"retention differs by {gap:.1f} points between classes "
            f"(confirmed {ret['confirmed']:.1%}, rejected {ret['rejected']:.1%}) "
            "-- dropout is correlated with the label, so this is no longer a "
            "random sample. Re-draw it from the current detections.", ev)
    return ClaimResult("holdout_is_random", HOLDS,
                       f"retention within {gap:.1f} points across classes", ev)


@claim("gate_below_physics",
       "the same-frame gate sits below what a real outage produces here")
def _gate_below_physics(site: Path) -> ClaimResult:
    """🔴 `DEFAULT_SAME_FRAME_EXCESS_K` was derived at block 072 (wind 3.10 m/s)
    and applied globally. A real outage is `eta*G/U` with Faiman
    `U = 25.0 + 6.84*v`, so the signal SHRINKS as wind rises: above roughly
    5 m/s the flat constant EXCEEDS it and the gate rejects the faults it exists
    to protect. #769 made it derive from the site; this checks the site actually
    supplies what that needs."""
    import tomllib
    from ml.inference.solar.thermal.uniform_anomaly import (
        expected_outage_excess_k, same_frame_gate_for)
    p = site / "site.toml"
    if not p.is_file():
        return ClaimResult("gate_below_physics", UNKNOWN, "no site.toml")
    cfg = tomllib.load(open(p, "rb"))
    acq, arr = cfg.get("acquisition", {}) or {}, cfg.get("array", {}) or {}
    from tnv.irradiance import resolve_irradiance_w_per_m2
    G = resolve_irradiance_w_per_m2(acq)[0]
    v = acq.get("wind_avg_m_per_s")
    w, L, S = (arr.get("module_w_dc"), arr.get("module_long_m"),
               arr.get("module_short_m"))
    if None in (G, v) or not (w and L and S):
        return ClaimResult(
            "gate_below_physics", UNKNOWN,
            "site does not supply irradiance, wind and module geometry, so the "
            "gate falls back to the flat constant derived at another site",
            {"G": G, "wind": v, "module_w_dc": w})
    eta = float(w) / (float(L) * float(S) * 1000.0)
    exp = expected_outage_excess_k(float(G), float(v), eta)
    gate, warn = same_frame_gate_for(float(G), float(v), eta)
    ev = {"expected_outage_k": round(exp, 2), "gate_k": round(gate, 2),
          "wind_m_s": v, "irradiance": G}
    if warn:
        return ClaimResult("gate_below_physics", REFUTED, warn, ev)
    return ClaimResult("gate_below_physics", HOLDS,
                       f"gate {gate:.2f} K below the {exp:.2f} K a full outage "
                       "produces here", ev)


@claim("labels_carry_their_grid",
       "every adjudication records the crop grid its module_id belongs to")
def _labels_carry_grid(site: Path) -> ClaimResult:
    """🔴 `module_id` is a POSITION IN A GRID and means nothing without it. An
    unstamped verdict is admitted UNGATED — the guard cannot run, and "no
    verdicts refused" reads as "the grids agree" when it means "nobody asked".
    Measured 2026-09-01: 622 of 1,277 in exactly that state."""
    p = site / "review_queue" / "adjudications.json"
    if not p.is_file():
        return ClaimResult("labels_carry_their_grid", UNKNOWN,
                           "no adjudications on this site")
    adj = json.loads(p.read_text(encoding="utf-8"))["adjudications"]
    with_mod = [v for v in adj.values() if v.get("module_id")]
    bare = [v for v in with_mod if not v.get("crop_grid_version")]
    ev = {"total": len(adj), "with_module_id": len(with_mod),
          "unstamped": len(bare)}
    if not with_mod:
        return ClaimResult("labels_carry_their_grid", UNKNOWN,
                           "no verdict carries a module_id", ev)
    if bare:
        return ClaimResult(
            "labels_carry_their_grid", REFUTED,
            f"{len(bare)} of {len(with_mod)} verdicts carry a module_id with no "
            "crop_grid_version -- those joins are admitted UNGATED. Run "
            "scripts/rekey_adjudications_to_new_grid.py --apply", ev)
    return ClaimResult("labels_carry_their_grid", HOLDS,
                       f"all {len(with_mod)} stamped", ev)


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
    cfg = tomllib.load(open(p, "rb"))
    acq = cfg.get("acquisition", {}) or {}
    if resolve_irradiance_w_per_m2(acq)[0] is None:
        return ClaimResult("irradiance_is_traceable", UNKNOWN,
                           "no irradiance recorded at all")
    prov, gaps = irradiance_traceability(
        acq, (cfg.get("flight", {}) or {}).get("date"))
    if gaps:
        return ClaimResult("irradiance_is_traceable", REFUTED,
                           "missing " + ", ".join(gaps), {"gaps": gaps})
    return ClaimResult("irradiance_is_traceable", HOLDS, prov)


# --------------------------------------------------------------------------- #

def check_all(site: Path, crop_dir: "Path | None" = None,
              holdout: "Path | None" = None) -> "list[ClaimResult]":
    extra = {"crop_cache_joins": (crop_dir,), "holdout_is_random": (holdout,)}
    out = []
    for name, says, fn in _REGISTRY:
        try:
            out.append(fn(site, *extra.get(name, ())))
        except Exception as exc:      # a broken check is UNKNOWN, never HOLDS
            out.append(ClaimResult(name, UNKNOWN,
                                   f"the check itself raised: {exc!r}"))
        out[-1].evidence.setdefault("says", says)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("site_dir", type=Path)
    ap.add_argument("--crop-dir", type=Path, default=None)
    ap.add_argument("--holdout", type=Path, default=None)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    res = check_all(a.site_dir.resolve(), a.crop_dir, a.holdout)
    if a.json:
        print(json.dumps([r.__dict__ for r in res], indent=2, default=str))
    else:
        mark = {HOLDS: "  holds ", REFUTED: "REFUTED ", UNKNOWN: "unknown "}
        for r in res:
            print(f"{mark[r.status]} {r.name}")
            print(f"          {r.evidence.get('says','')}")
            print(f"          -> {r.detail}")
    bad = [r for r in res if not r.ok]
    if bad:
        print(f"\n{len(bad)} of {len(res)} claim(s) not established "
              "(unknown counts -- see the module docstring).")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
