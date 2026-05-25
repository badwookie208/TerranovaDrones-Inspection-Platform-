"""
Report generator: Jinja2 -> HTML -> Edge headless -> PDF.

Inputs:
    site_dir : path to a sites/<id>/ folder containing:
                 - site.toml                (filled in by tnv-new-site.ps1 + operator)
                 - analysis/anomalies.json  (output of tnv.analyze)
                 - analysis/summary.json    (output of tnv.analyze)
Outputs:
    deliverable/<site-id>_inspection-report.pdf
    deliverable/<site-id>_inspection-report.html  (kept for debugging / archive)

Run as module:
    python -m tnv.report <site_dir>
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional
import tomllib  # Python 3.11+

from jinja2 import Environment, FileSystemLoader, select_autoescape


# Standard Edge paths on Windows
EDGE_PATHS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]


def find_edge() -> Path:
    for p in EDGE_PATHS:
        if Path(p).exists():
            return Path(p)
    raise FileNotFoundError(
        "Microsoft Edge not found at standard paths. "
        "Edge ships with Windows 10/11 — verify installation."
    )


def find_repo_root() -> Path:
    """Walk up from this file until we find the repo root (DESIGN.md + templates/)."""
    here = Path(__file__).resolve()
    for parent in [here.parent, *here.parents]:
        if (parent / "DESIGN.md").exists() and (parent / "templates").is_dir():
            return parent
    raise RuntimeError("Could not locate repo root from " + str(here))


@dataclass
class ReportContext:
    """The full context passed to the Jinja2 template."""
    branding: dict
    customer: dict
    site: dict
    flight: dict
    equipment: dict
    conditions: list
    summary: dict
    punchlist: list
    loss_model: dict
    report: dict


def _load_toml(path: Path) -> dict:
    with open(path, "rb") as f:
        return tomllib.load(f)


def _read_json(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _terranova_branding(repo_root: Path) -> dict:
    """Resolve the Terranova brand logo if present, otherwise return empty."""
    assets = repo_root / "assets"
    for name in ("terranova_logo.png", "logo.png"):
        candidate = assets / name
        if candidate.exists():
            return {"logo_path": str(candidate)}
    return {"logo_path": ""}


def _load_customer_profile(repo_root: Path, slug: str) -> Optional[dict]:
    """Load customers/<slug>/customer.toml if it exists."""
    if not slug:
        return None
    path = repo_root / "customers" / slug / "customer.toml"
    if not path.exists():
        return None
    return _load_toml(path)


def _resolve_customer_logo(repo_root: Path, slug: str, customer_cfg: Optional[dict]) -> str:
    """
    Resolve customer logo with priority:
      1. site.toml [customer] logo_path (operator override)
      2. customer.toml [branding] logo_path (relative to customer folder)
      3. customers/<slug>/logo.png (convention)
    """
    if customer_cfg is None or not slug:
        return ""
    customer_dir = repo_root / "customers" / slug
    branding_path = customer_cfg.get("branding", {}).get("logo_path", "")
    if branding_path:
        candidate = customer_dir / branding_path
        if candidate.exists():
            return str(candidate)
    convention = customer_dir / "logo.png"
    if convention.exists():
        return str(convention)
    return ""


def _build_conditions_table(site_cfg: dict) -> list:
    """Materialize the IEC TS 62446-3 acquisition conditions table."""
    acq = site_cfg.get("acquisition", {})
    irr = acq.get("irradiance_w_per_m2", 0)
    wind_avg = acq.get("wind_avg_m_per_s", 0)
    wind_gust = acq.get("wind_gust_m_per_s", 0)
    refl = acq.get("reflected_temp_c", 0)
    return [
        {
            "parameter": "Irradiance (plane of array)",
            "required": ">= 600 W/m^2",
            "measured": f"{irr} W/m^2",
            "passed": irr >= 600,
        },
        {
            "parameter": "Wind speed (average)",
            "required": "<= 4 m/s",
            "measured": f"{wind_avg} m/s",
            "passed": wind_avg <= 4,
        },
        {
            "parameter": "Wind gust",
            "required": "<= 8 m/s",
            "measured": f"{wind_gust} m/s",
            "passed": wind_gust <= 8,
        },
        {
            "parameter": "Reflected apparent temperature",
            "required": "Measured from sky (NOT 25 C default)",
            "measured": f"{refl} C",
            "passed": refl != 25 and refl != 0,
        },
        {
            "parameter": "Module thermal stabilization",
            "required": ">= 15 min energized at MPP",
            "measured": "Confirmed by operator",
            "passed": True,
        },
        {
            "parameter": "Emissivity (PV glass)",
            "required": "0.85 - 0.90",
            "measured": "0.88",
            "passed": True,
        },
    ]


def render_html(site_dir: Path) -> Path:
    """Render the Jinja2 template to HTML in deliverable/."""
    site_dir = site_dir.resolve()
    repo_root = find_repo_root()

    site_cfg = _load_toml(site_dir / "site.toml")
    analysis_dir = site_dir / "analysis"
    anomalies = _read_json(analysis_dir / "anomalies.json")
    summary = _read_json(analysis_dir / "summary.json")

    short_id = site_cfg["site"]["short_id"]
    flight = site_cfg["flight"]
    loss_model = site_cfg["loss_model"]
    customer = dict(site_cfg["customer"])

    # Load customer profile if site references a slug. Cascades branding +
    # report preferences from the customer level into the report context.
    customer_slug = customer.get("slug", "")
    customer_profile = _load_customer_profile(repo_root, customer_slug)
    if customer_profile is not None:
        # Customer logo: site-level override wins; fall back to customer profile or convention.
        if not customer.get("logo_path"):
            customer["logo_path"] = _resolve_customer_logo(repo_root, customer_slug, customer_profile)
        # Custom footer text from customer profile (rendered in template if present)
        customer.setdefault(
            "custom_footer_text",
            customer_profile.get("branding", {}).get("custom_footer_text", ""),
        )

    aircraft = flight.get("aircraft", "")
    if aircraft.upper().startswith("M3T"):
        payload = "DJI M3T integrated (Wide + Infrared 640x512)"
        thermal_sensor = "Uncooled microbolometer"
        thermal_resolution = "640 x 512"
    elif "M400" in aircraft.upper():
        payload = "DJI H30T (RGB + Telephoto + Infrared)"
        thermal_sensor = "Uncooled microbolometer (H30T)"
        thermal_resolution = "1280 x 1024"
    else:
        payload = aircraft or "Not specified"
        thermal_sensor = "Not specified"
        thermal_resolution = "Not specified"

    equipment = {
        "aircraft": aircraft or "Not specified",
        "payload": payload,
        "thermal_sensor": thermal_sensor,
        "thermal_resolution": thermal_resolution,
        "emissivity": "0.88 (PV glass)",
        "reflected_temp_c": site_cfg["acquisition"].get("reflected_temp_c", "N/A"),
        "altitude_m": flight.get("altitude_m_agl", "Not specified"),
        "thermal_gsd_cm": flight.get("thermal_gsd_cm", "Not specified"),
        "overlap": flight.get("overlap", "80 / 80"),
        "photogrammetry": flight.get("photogrammetry", "DJI Terra (radiometric)"),
    }

    context = ReportContext(
        branding=_terranova_branding(repo_root),
        customer=customer,
        site=dict(site_cfg["site"]),
        flight=flight,
        equipment=equipment,
        conditions=_build_conditions_table(site_cfg),
        summary=summary,
        punchlist=anomalies,
        loss_model=loss_model,
        report={
            "id": short_id.upper(),
            "generated_on": datetime.now().strftime("%Y-%m-%d %H:%M"),
        },
    )

    env = Environment(
        loader=FileSystemLoader(str(repo_root / "templates")),
        autoescape=select_autoescape(["html", "xml"]),
    )
    template = env.get_template("report.html.j2")
    html = template.render(**context.__dict__)

    deliverable = site_dir / "deliverable"
    deliverable.mkdir(parents=True, exist_ok=True)
    html_path = deliverable / f"{short_id}-inspection-report.html"
    html_path.write_text(html, encoding="utf-8")

    # Copy CSS alongside so the <link> in the HTML resolves
    shutil.copy2(repo_root / "templates" / "report.css", deliverable / "report.css")

    return html_path


def html_to_pdf(html_path: Path) -> Path:
    edge = find_edge()
    pdf_path = html_path.with_suffix(".pdf")
    if pdf_path.exists():
        pdf_path.unlink()
    html_url = "file:///" + str(html_path).replace("\\", "/")
    subprocess.run(
        [
            str(edge),
            "--headless",
            "--disable-gpu",
            "--no-pdf-header-footer",
            f"--print-to-pdf={pdf_path}",
            html_url,
        ],
        check=True,
        capture_output=True,
        timeout=120,
    )
    if not pdf_path.exists():
        raise RuntimeError("Edge did not produce a PDF")
    return pdf_path


def generate(site_dir: Path) -> Path:
    """Full render path: site_dir -> deliverable/<id>-inspection-report.pdf"""
    html_path = render_html(site_dir)
    pdf_path = html_to_pdf(html_path)
    return pdf_path


def cli() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    if len(sys.argv) != 2:
        print("usage: python -m tnv.report <site_dir>", file=sys.stderr)
        return 2
    site_dir = Path(sys.argv[1])
    if not site_dir.is_dir():
        print(f"Not a directory: {site_dir}", file=sys.stderr)
        return 2
    pdf = generate(site_dir)
    print(f"Report generated: {pdf}")
    return 0


if __name__ == "__main__":
    raise SystemExit(cli())
