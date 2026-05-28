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


def render_portal(site_dir: Path) -> Path:
    """Render the portal HTML for a site. Returns the output path."""
    site_dir = site_dir.resolve()
    repo_root = _find_repo_root()

    with open(site_dir / "site.toml", "rb") as f:
        site_cfg = tomllib.load(f)
    with open(site_dir / "analysis" / "anomalies.json", encoding="utf-8") as f:
        raw_anomalies = json.load(f)
    with open(site_dir / "analysis" / "summary.json", encoding="utf-8") as f:
        summary = json.load(f)

    short_id = site_cfg["site"]["short_id"]
    anomalies = _prepare_anomalies_for_embed(raw_anomalies, site_dir=site_dir)

    env = Environment(
        loader=FileSystemLoader(str(repo_root / "templates")),
        autoescape=select_autoescape(["html", "xml"]),
    )
    template = env.get_template("customer_portal.html.j2")
    html = template.render(
        site=site_cfg.get("site", {}),
        customer=site_cfg.get("customer", {}),
        flight=site_cfg.get("flight", {}),
        loss_model=site_cfg.get("loss_model", {}),
        summary=summary,
        anomalies=anomalies,
        anomalies_json=json.dumps(anomalies, separators=(",", ":")),
        report={
            "id": short_id.upper(),
            "generated_on": datetime.now().strftime("%Y-%m-%d %H:%M"),
        },
    )

    deliverable = site_dir / "deliverable"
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
