"""
Customer portal HTML generator.

Produces a single-file standalone .html artifact (no CDN deps; no external
file refs; double-clickable) for a given site directory. Thumbnails are
base64-embedded so the HTML is fully self-contained — emailable +
USB-distributable. Per ADR-0031 forward-work entry + the 2026-05-26
HelioSight salvage decision (single-file offline portal shape).

Inputs:
    site_dir : sites/<id>/ — same shape as tnv.report expects:
                 - site.toml                (filled in by tnv-new-site.ps1)
                 - analysis/anomalies.json  (output of tnv.analyze)
                 - analysis/summary.json    (output of tnv.analyze)

Output:
    site_dir/deliverable/<short_id>-customer-portal.html
    (sibling to the existing *-inspection-report.pdf)

Run:
    python -m tnv.customer_portal <site_dir>
"""
from __future__ import annotations

import base64
import json
import re
import sys
import tomllib
from datetime import datetime
from pathlib import Path
from typing import Optional

from jinja2 import Environment, FileSystemLoader, select_autoescape

from tnv.production_loss import backfill_loss_estimates
from tnv.report import build_report_env


def _find_repo_root() -> Path:
    """Walk up from this file until DESIGN.md + templates/ are present."""
    here = Path(__file__).resolve()
    for parent in [here.parent, *here.parents]:
        if (parent / "DESIGN.md").exists() and (parent / "templates").is_dir():
            return parent
    raise RuntimeError("Could not locate repo root from " + str(here))


def _embed_image_as_data_uri(
    path: Optional[str],
    site_dir: Optional[Path] = None,
) -> Optional[str]:
    """Read a local image file + return a base64 data: URI. Returns None if path is
    None or the file can't be located (so the portal renders without broken refs).

    Resolution order:
      1. The path as given (stripping any leading file:/// prefix).
      2. If `site_dir` is provided and step 1 didn't resolve, look for a
         file with the same name under ``site_dir/analysis/thumbnails/``.

    The fallback exists because `anomalies.json` historically stores absolute
    `file:///C:/...` paths from the machine that produced it. When the repo
    is checked out somewhere else (CI runners at `D:\\a\\...`, another dev's
    laptop, …) those absolute paths don't exist. Resolving by basename inside
    the site dir keeps the portal portable.
    """
    if not path:
        return None
    # Strip file:// prefix if present (anomalies.json stores file:/// URLs).
    cleaned = re.sub(r"^file:///?", "", path)
    p = Path(cleaned)
    if not p.exists() and site_dir is not None:
        fallback = site_dir / "analysis" / "thumbnails" / p.name
        if fallback.exists():
            p = fallback
    if not p.exists():
        return None
    mime = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(p.read_bytes()).decode('ascii')}"


def _prepare_anomalies_for_embed(
    anomalies: list[dict],
    site_dir: Optional[Path] = None,
) -> list[dict]:
    """Return a JSON-embedable copy of anomalies with thumbnails inlined as data URIs."""
    out = []
    for a in anomalies:
        b = dict(a)
        b["thermal_thumbnail"] = _embed_image_as_data_uri(
            a.get("thermal_thumbnail"), site_dir=site_dir
        )
        b["rgb_thumbnail"] = _embed_image_as_data_uri(
            a.get("rgb_thumbnail"), site_dir=site_dir
        )
        out.append(b)
    return out


def render_portal(site_dir: Path, *, generated_at: Optional[str] = None) -> Path:
    """Render the portal HTML for a site. Returns the output path.

    Parameters
    ----------
    site_dir:
        Site directory; the rendered HTML is written to
        ``<site_dir>/deliverable/<short_id>-customer-portal.html``.
    generated_at:
        Timestamp string embedded in the portal header as
        ``Report <generated_at>``. When ``None`` (the default), uses
        ``datetime.now()`` formatted as ``YYYY-MM-DD HH:MM`` — the
        prior behaviour, preserved for CLI / wizard callers. Pass an
        explicit value to make :func:`render_portal` deterministic for
        a given input — useful for tests, for the demo-bundle
        fixture under ``sites/permian-demo-block-a-2026-05-18/``, and
        for any operator workflow that regenerates a portal without
        wanting the timestamp to drift.
    """
    site_dir = site_dir.resolve()
    repo_root = _find_repo_root()

    with open(site_dir / "site.toml", "rb") as f:
        site_cfg = tomllib.load(f)
    with open(site_dir / "analysis" / "anomalies.json", encoding="utf-8") as f:
        raw_anomalies = json.load(f)

    # 🔴 WITHHELD FINDINGS DO NOT GO IN THE PORTAL, for the same reason they do
    # not go in the PDF (`tnv.report`) or the punch-list exports or the YoY
    # panel. This was the FOURTH consumer of anomalies.json and the only one
    # without the filter: on block 087 it would have embedded all 5,837 records
    # -- 4,286 of them monitor-tier -- inside a page whose own headline card,
    # read from the same summary.json, says "3 anomalies identified".
    #
    # ⚠️ It is also the artefact that matters most. `tnv/delivery/ship.py`
    # REQUIRES the portal HTML and treats the PDF as best-effort, so the fix that
    # `tnv.report` already carries had been applied to the optional file and not
    # the mandatory one.
    #
    # `.get(...)` so an anomalies.json written before the flag existed renders
    # unchanged.
    raw_anomalies = [a for a in raw_anomalies
                     if isinstance(a, dict)
                     and not a.get("withheld_from_deliverable")]
    with open(site_dir / "analysis" / "summary.json", encoding="utf-8") as f:
        summary = json.load(f)

    # 🔴 Both files are written once and rendered many times, and the midpoint
    # estimate landed after every one of them. Without this, the portal's
    # "Total annual $ loss" card renders `~$0` for any site analysed before
    # 2026-09-08 -- which is all of them. See `backfill_loss_estimates`.
    backfill_loss_estimates(summary, raw_anomalies)

    short_id = site_cfg["site"]["short_id"]
    anomalies = _prepare_anomalies_for_embed(raw_anomalies, site_dir=site_dir)

    # PR δ of the YoY trend arc: mirror the PDF report's YoY panel
    # in the standalone portal. Reuses the same `panel` helper module
    # so the structure / payload / audit-emit semantics stay in
    # lockstep with `tnv.report` — single source of truth.
    from tnv.yoy import (
        attach_repeat_from_iso,
        build_yoy_report_for_render,
        emit_panel_rendered,
        yoy_template_payload,
    )

    yoy_report = build_yoy_report_for_render(
        site_dir, site_cfg, audit_site_dir=site_dir
    )
    yoy_dict, sparkline_svg = yoy_template_payload(yoy_report)
    anomalies_with_repeat = attach_repeat_from_iso(anomalies)
    # Radiometric provenance appendix — mirrors the PDF surface so the
    # regulator-replayable compliance record is identical across both
    # deliverable formats (same data source = analysis/audit_log.jsonl).
    from tnv.provenance import (
        build_provenance_report,
        provenance_template_payload,
    )
    provenance_dict = provenance_template_payload(
        build_provenance_report(site_dir)
    )

    # 🔴 THIS BUILT ITS OWN ENVIRONMENT. `build_report_env` was extracted
    # precisely because four test modules were each constructing a renderer
    # that was not production's -- and the same drift was sitting in
    # production, in the artefact `ship()` treats as MANDATORY while the PDF is
    # best-effort. The portal env carried no `round_sig` filter, so the moment
    # this template needed one the page would have failed to render at all.
    #
    # One environment, one filter set, both artefacts.
    env = build_report_env(repo_root)
    template = env.get_template("customer_portal.html.j2")
    timestamp = (
        generated_at
        if generated_at is not None
        else datetime.now().strftime("%Y-%m-%d %H:%M")
    )
    html = template.render(
        site=site_cfg.get("site", {}),
        customer=site_cfg.get("customer", {}),
        flight=site_cfg.get("flight", {}),
        loss_model=site_cfg.get("loss_model", {}),
        summary=summary,
        anomalies=anomalies_with_repeat,
        # sort_keys forces a stable JSON serialisation even when the
        # input list of dicts has inconsistent insertion order, so the
        # inline <script> block is byte-identical for byte-identical
        # input data — the other half of the determinism story.
        anomalies_json=json.dumps(
            anomalies_with_repeat, separators=(",", ":"), sort_keys=True
        ),
        report={
            "id": short_id.upper(),
            "generated_on": timestamp,
        },
        yoy=yoy_dict,
        sparkline_svg=sparkline_svg,
        provenance=provenance_dict,
    )

    if yoy_report is not None:
        emit_panel_rendered(
            site_dir, site_cfg, yoy_report, panel_kind="customer_portal"
        )

    # 🔴 The portal goes wherever the GATE says, exactly as the PDF and the
    # punch-list exports do. Writing to deliverable/ unconditionally put the one
    # artefact `ship.py` REQUIRES into the send-ready directory for a run two
    # gates had classified as undeliverable -- while the optional PDF beside it
    # was correctly quarantined.
    #
    # Imported from tnv.analyze rather than re-read here, on the same reasoning
    # tnv.report gives: two code paths deciding this independently is what
    # produced the split, and a second reader would drift the same way.
    from tnv.analyze import _read_publishability

    unpublishable, _reasons = _read_publishability(site_dir)
    deliverable = site_dir / (
        "deliverable_unpublishable" if unpublishable else "deliverable"
    )
    deliverable.mkdir(parents=True, exist_ok=True)
    out_path = deliverable / f"{short_id}-customer-portal.html"
    out_path.write_text(html, encoding="utf-8")
    return out_path


def cli() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    if len(sys.argv) != 2:
        print("usage: python -m tnv.customer_portal <site_dir>", file=sys.stderr)
        return 2
    site_dir = Path(sys.argv[1])
    if not site_dir.is_dir():
        print(f"Not a directory: {site_dir}", file=sys.stderr)
        return 2
    portal = render_portal(site_dir)
    print(f"Portal generated: {portal}")
    return 0


if __name__ == "__main__":
    raise SystemExit(cli())
