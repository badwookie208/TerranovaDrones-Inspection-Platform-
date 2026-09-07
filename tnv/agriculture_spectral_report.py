from __future__ import annotations

"""Spectral field report — the one agriculture artefact that can be honest today.

``tnv agriculture-spectral <site_dir>``

**What this is.** A ranked map of *relative* spectral variation across a field:
which zones sit furthest below the field's own median vegetation index, ordered
so a scout knows where to walk first. Every number in it is arithmetic on
measured reflectance — NDVI, NDRE, GNDVI, SAVI, MCARI from
:mod:`thermography.extract.agriculture.vi` — and nothing in it comes from a
model.

**Why that matters here.** The agriculture ML heads cannot support a customer
claim: `plant_counter-0.2.0-candidate` is wheat-only, undercounts ~30%
systematically, and on cross-team held-out data shows no advantage over a
constant predictor that a domain-clustered bootstrap can distinguish from zero.
`crop_stress_segmenter-0.1.0-candidate` is synthetic-only and its own card
forbids customer use.

⭐ **A spectral report needs neither.** Vegetation indices are deterministic
band arithmetic with a forty-year agronomic literature behind them. The claim
"this zone's NDVI is 0.21 below your field median" is a measurement, not a
prediction — which is why this can ship while the heads cannot.

⛔ **What it must never say**, enforced by :func:`assert_no_forbidden_claims`:

* a plant count or population per acre — that is the heads' territory, and
  they cannot support it;
* a yield figure or a dollar figure — nothing here measures either;
* a prescription (replant, fertilise, irrigate) — an index deficit has many
  causes and distinguishing them is agronomy, done on the ground;
* a health verdict. Low NDVI is a *question*, not a diagnosis. Bare soil,
  standing water, a harvested strip and a dying crop all read low.

The gate raises rather than filters, per the platform's hard-gate rule: a
report that silently dropped a forbidden field would still have been built by
code that thought it should be there.
"""

import argparse
import json
import statistics
import sys
import tomllib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional


#: Fields a spectral report may never carry, whatever the caller passes.
FORBIDDEN_KEYS: frozenset[str] = frozenset({
    "plant_count", "population_per_acre", "plant_count_confidence_lower",
    "plant_count_confidence_upper", "yield_estimate", "yield_bu_per_acre",
    "revenue_loss_usd", "dollar_loss", "prescription", "replant_recommendation",
    "health_verdict", "total_plant_count",
})

#: Indices this report will summarise, in the order a scout reads them.
REPORT_INDICES: tuple[str, ...] = ("ndvi", "ndre", "gndvi", "savi", "mcari")


class ForbiddenClaimError(RuntimeError):
    """Raised when a report row carries a claim this product cannot support."""


def assert_no_forbidden_claims(rows: "Iterable[dict]") -> None:
    """Refuse to render if any row carries a forbidden field.

    ⛔ Raises rather than filtering. Dropping the key quietly would leave the
    document correct and the CODE still wrong — the next change would put it
    back. This mirrors ``tnv.substation_screening.assert_cip_public``.
    """
    for i, row in enumerate(rows):
        bad = sorted(FORBIDDEN_KEYS & set(row))
        if bad:
            raise ForbiddenClaimError(
                "spectral report row %d carries claim(s) this product cannot "
                "support: %s. A spectral report states measured index values "
                "and their spread. Counts, yields, dollars, prescriptions and "
                "health verdicts require evidence the platform does not have "
                "— see ml/cards/agriculture/plant_counter.md." % (i, bad)
            )


@dataclass
class ZoneStat:
    """One tile's spectral summary, relative to the field."""

    zone_id: str
    bounds: tuple
    n_pixels: int
    index_means: dict = field(default_factory=dict)
    index_p10: dict = field(default_factory=dict)
    deficit_vs_field_median: dict = field(default_factory=dict)

    def as_row(self) -> dict:
        row = {"zone_id": self.zone_id, "n_pixels": self.n_pixels}
        for k, v in self.index_means.items():
            row[f"mean_{k}"] = v
        for k, v in self.deficit_vs_field_median.items():
            row[f"deficit_{k}"] = v
        return row


def summarise_zones(extractions: "Iterable[Any]") -> "list[ZoneStat]":
    """Per-tile index means, and each tile's deficit against the FIELD median.

    ⚠️ The reference is the field's own median, not an external norm. A crop's
    absolute NDVI depends on species, growth stage, row spacing and sun angle,
    so an absolute threshold would be wrong differently on every field. A
    within-field comparison is the claim the data actually supports, and it is
    also the one a scout can act on: "this acre is unlike the rest of your
    field" needs no calibration to be useful.
    """
    import numpy as np

    zones: list[ZoneStat] = []
    per_index_all: dict[str, list[float]] = {}

    for n, ex in enumerate(extractions, start=1):
        means: dict[str, float] = {}
        p10s: dict[str, float] = {}
        n_px = 0
        for name in REPORT_INDICES:
            arr = ex.data.get(name)
            if arr is None:
                continue
            a = np.asarray(arr, dtype="float64")
            finite = a[np.isfinite(a)]
            if finite.size == 0:
                continue
            n_px = max(n_px, int(finite.size))
            means[name] = float(finite.mean())
            p10s[name] = float(np.percentile(finite, 10))
            per_index_all.setdefault(name, []).append(means[name])
        if not means:
            continue
        zones.append(ZoneStat(
            zone_id="Z%03d" % n,
            bounds=tuple(ex.tile_bounds) if ex.tile_bounds else (),
            n_pixels=n_px, index_means=means, index_p10=p10s,
        ))

    field_median = {
        k: statistics.median(v) for k, v in per_index_all.items() if v
    }
    for z in zones:
        z.deficit_vs_field_median = {
            k: round(z.index_means[k] - field_median[k], 4)
            for k in z.index_means if k in field_median
        }
    return zones


def rank_zones(zones: "list[ZoneStat]", index: str = "ndvi") -> "list[ZoneStat]":
    """Most-below-median first. Ties broken by zone id so runs are stable."""
    return sorted(
        zones,
        key=lambda z: (z.deficit_vs_field_median.get(index, 0.0), z.zone_id),
    )


def render_report(
    zones: "list[ZoneStat]",
    *,
    site_name: str,
    crop_type: str,
    flight_date: str,
    gsd_m_per_px: Optional[float],
    quality_flags: "list[str]",
    rank_index: str = "ndvi",
) -> str:
    """The farmer-facing document."""
    ranked = rank_zones(zones, rank_index)
    assert_no_forbidden_claims([z.as_row() for z in ranked])

    present = [k for k in REPORT_INDICES if any(k in z.index_means for z in zones)]
    out: list[str] = [
        f"# Spectral field report — {site_name}",
        "",
        f"Crop: {crop_type}    Flight date: {flight_date}",
        (f"Ground resolution: {gsd_m_per_px*100:.1f} cm per pixel"
         if gsd_m_per_px else "Ground resolution: not recorded"),
        "",
        "## What this is",
        "",
        "A map of how the vegetation signal **varies across your field**, and",
        "which areas differ most from the rest of it. Zones are listed worst",
        "first, so it tells you where to walk.",
        "",
        "Every number here is measured from reflectance. Nothing is predicted.",
        "",
        "## What this is NOT",
        "",
        "* **Not a plant count** and not a population per acre.",
        "* **Not a yield or dollar figure.** Nothing here measures either.",
        "* **Not a recommendation** to replant, fertilise or irrigate.",
        "* **Not a diagnosis.** A low reading is a *question*. Bare soil,",
        "  standing water, a harvested strip, wheel tracks and a genuinely",
        "  struggling crop all read low. **Ground-truth before acting.**",
        "",
        "## How to read it",
        "",
        "Each zone is compared to **your own field's median** — not to an",
        "outside standard. Absolute index values shift with crop, growth stage",
        "and sun angle, so a within-field comparison is the honest one, and it",
        "is the one that tells you something actionable.",
        "",
        f"A deficit of −0.10 in {rank_index.upper()} means that zone reads 0.10",
        "below the middle of your field.",
        "",
    ]

    if quality_flags:
        out += ["## Conditions recorded on this flight", ""]
        out += [f"* `{f}`" for f in sorted(quality_flags)]
        out += [""]

    out += [f"## Zones, {rank_index.upper()}-deficit first", ""]
    header = "| Zone | pixels | " + " | ".join(
        f"mean {k.upper()}" for k in present)
    header += f" | {rank_index.upper()} vs field median |"
    out += [header, "|---" * (len(present) + 3) + "|"]
    for z in ranked:
        cells = " | ".join(
            (f"{z.index_means[k]:+.3f}" if k in z.index_means else "—")
            for k in present)
        out.append(
            f"| {z.zone_id} | {z.n_pixels} | {cells} | "
            f"{z.deficit_vs_field_median.get(rank_index, float('nan')):+.3f} |"
        )

    out += [
        "",
        "## Indices in this report",
        "",
        "* **NDVI** — overall vegetation vigour. The general-purpose one.",
        "* **NDRE** — uses the red-edge band; often more sensitive than NDVI",
        "  once a canopy has closed and NDVI saturates.",
        "* **GNDVI** — green-based; responds to chlorophyll.",
        "* **SAVI** — NDVI adjusted for visible soil, useful early in a season.",
        "* **MCARI** — chlorophyll absorption; sensitive to leaf pigment.",
        "",
        "---",
        "",
        f"Generated {datetime.now(timezone.utc).isoformat(timespec='seconds')}.",
        "Indices computed by `thermography/extract/agriculture/vi.py`.",
    ]
    return "\n".join(out) + "\n"


def zones_geojson(zones: "list[ZoneStat]", crs: Optional[str]) -> dict:
    """Zone polygons, so the report can be opened on a map."""
    feats = []
    for z in zones:
        if not z.bounds or len(z.bounds) != 4:
            continue
        w, s, e, n = z.bounds
        props = {"zone_id": z.zone_id, "n_pixels": z.n_pixels}
        props.update({f"mean_{k}": v for k, v in z.index_means.items()})
        props.update({f"deficit_{k}": v
                      for k, v in z.deficit_vs_field_median.items()})
        feats.append({
            "type": "Feature",
            "properties": props,
            "geometry": {"type": "Polygon", "coordinates": [[
                [w, s], [e, s], [e, n], [w, n], [w, s]]]},
        })
    assert_no_forbidden_claims([f["properties"] for f in feats])
    out = {"type": "FeatureCollection", "features": feats}
    if crs:
        out["crs"] = {"type": "name", "properties": {"name": crs}}
    return out


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _load_extractions(site_dir: Path):
    """Run the multispectral extractor over the site's ortho."""
    from thermography.extract.agriculture.contract import AgAmbient, AgFieldContext
    from thermography.extract.agriculture.multispectral import (
        extract_multispectral_ortho,
    )

    cfg = tomllib.loads((site_dir / "site.toml").read_text(encoding="utf-8"))
    ag = cfg["agriculture"]
    ms = ag.get("multispectral") or {}
    cal = dict(ag.get("calibration") or {})
    # Same fold-in the pipeline does, so the contract's required keys resolve.
    for key in ("panel_reflectance_image_path", "panel_reflectance_values",
                "panel_capture_timestamp_utc",
                "dls_irradiance_w_per_m2_per_band"):
        cal.setdefault(key, ms.get(key))

    amb_raw = ag.get("ambient") or {}
    ambient = AgAmbient(
        air_temp_c=float(amb_raw.get("air_temp_c", 0.0)),
        rh_percent=float(amb_raw.get("rh_percent", 0.0)),
        pressure_hpa=float(amb_raw.get("pressure_hpa", 0.0)),
        wind_avg_m_per_s=float(amb_raw.get("wind_avg_m_per_s", 0.0)),
        solar_irradiance_w_per_m2=amb_raw.get("solar_irradiance_w_per_m2"),
    )
    fld_raw = ag.get("field") or ag.get("field_context") or {}
    field_context = AgFieldContext(
        crop_type=str(fld_raw.get("crop_type", "unknown")),
        growth_stage_bbch=fld_raw.get("growth_stage_bbch"),
        field_acres=fld_raw.get("field_acres"),
    )

    def _p(rel):
        p = Path(rel)
        return p if p.is_absolute() else site_dir / p

    return list(extract_multispectral_ortho(
        ortho_path=_p(ms["ortho_path"]),
        panel_reflectance_image_path=(
            _p(ms["panel_reflectance_image_path"])
            if ms.get("panel_reflectance_image_path") else None),
        ambient=ambient, field_context=field_context, calibration=cal,
        tenant_id=str(cfg.get("customer", {}).get("slug", "unknown")),
        site_id=str(cfg.get("site", {}).get("short_id", site_dir.name)),
        mission_id=str(ag.get("mission_id", site_dir.name)),
        data_classification=ag.get("data_classification"),
    )), cfg


def cli(argv: "list[str] | None" = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tnv agriculture-spectral",
        description=(
            "Spectral field report — ranked within-field index variation. "
            "Measured reflectance arithmetic only; no model output, no count, "
            "no yield, no prescription."
        ),
    )
    parser.add_argument("site_dir", type=Path)
    parser.add_argument("--index", default="ndvi", choices=list(REPORT_INDICES),
                        help="index to rank zones by (default: ndvi)")
    args = parser.parse_args(argv)

    site_dir = args.site_dir.resolve()
    if not (site_dir / "site.toml").is_file():
        print(f"no site.toml in {site_dir}", file=sys.stderr)
        return 2

    extractions, cfg = _load_extractions(site_dir)
    if not extractions:
        print("extractor yielded no tiles — nothing to report", file=sys.stderr)
        return 1

    zones = summarise_zones(extractions)
    if not zones:
        print("no vegetation indices could be computed from this ortho; "
              "check the camera's band order carries NIR", file=sys.stderr)
        return 1

    first = extractions[0]
    flags = sorted({f for ex in extractions for f in (ex.quality_flags or [])})
    report = render_report(
        zones,
        site_name=str(cfg.get("site", {}).get("name", site_dir.name)),
        crop_type=str((cfg.get("agriculture", {}).get("field") or {})
                      .get("crop_type", "unknown")),
        flight_date=str(cfg.get("flight", {}).get("date", "not recorded")),
        gsd_m_per_px=first.gsd_m_per_px,
        quality_flags=flags,
        rank_index=args.index,
    )

    # Spectral reports are index arithmetic, not model output — but the run
    # still inherits the site's publishability verdict, so it lands beside the
    # other deliverables rather than claiming a clearance of its own.
    out_dir = site_dir / "deliverable_unpublishable" / "spectral"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "spectral-report.md").write_text(report, encoding="utf-8")
    (out_dir / "zones.geojson").write_text(
        json.dumps(zones_geojson(zones, first.crs), indent=2), encoding="utf-8")

    print("tnv agriculture-spectral: wrote %s (%d zone(s))"
          % (out_dir, len(zones)))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(cli())
