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
import logging
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional
import tomllib  # Python 3.11+

from jinja2 import Environment, FileSystemLoader, select_autoescape

from tnv.production_loss import backfill_loss_estimates
from tnv.ground_truth import load_ground_truth
from tnv.irradiance import resolve_irradiance_w_per_m2

logger = logging.getLogger(__name__)


# Standard Edge paths on Windows
EDGE_PATHS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]



def build_report_env(repo_root: "Path") -> Environment:
    """The ONE Jinja environment the report template is rendered in.

    🔴 EXTRACTED BECAUSE FOUR TEST MODULES WERE BUILDING THEIR OWN. Adding a
    filter for production immediately broke five tests with "No filter named
    'round_sig'" — which was the harmless direction. The dangerous direction is
    the reverse: a test env that carries something production's does not, so
    the suite renders a template production cannot, and stays green.

    A test that constructs its own renderer is not testing the renderer.
    """
    env = Environment(
        loader=FileSystemLoader(str(repo_root / "templates")),
        autoescape=select_autoescape(["html", "xml"]),
    )
    # ⚠️ A dollar figure printed to the dollar claims a precision this model
    # does not have: every loss number is the product of an assumed module
    # wattage, performance ratio and kWh price, a class derate, and a module
    # count that is itself a bracket. Rounding is applied HERE, at the point of
    # display, so the unrounded values stay in the summary dict and no
    # downstream consumer inherits the decision.
    from tnv.production_loss import round_significant

    env.filters["round_sig"] = round_significant
    return env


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
    punchlist_composition: dict
    loss_model: dict
    report: dict
    yoy: dict | None
    sparkline_svg: str
    provenance: dict
    location_accuracy: dict | None = None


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


#: Filenames the logos are copied to inside the deliverable. Fixed and distinct
#: so the Terranova mark and a customer's own logo cannot overwrite each other.
_BRAND_LOGO_FILENAME = "terranova-logo.png"
_CUSTOMER_LOGO_FILENAME = "customer-logo.png"


def _localize_logo_paths(branding: dict, customer: dict) -> list[tuple[Path, str]]:
    """Rewrite absolute logo paths to filenames beside the HTML.

    Mutates *branding* and *customer* in place and returns the
    ``(source, filename)`` pairs the caller must copy into the deliverable.

    🔴 THE DEFECT THIS FIXES. Both logos were rendered as raw absolute paths, so
    a delivered report contained
    ``src="C:\\Users\\<operator>\\...\\assets\\terranova_logo.png"``. The image
    therefore failed to load for the CUSTOMER -- Terranova's own mark and the
    customer's own logo, both broken -- and the operator's local username and
    directory layout travelled with the deliverable. It stayed invisible because
    the PDF is produced by Edge from the same HTML on the same machine, where
    the path still resolves; only the HTML deliverable was affected.

    ⚠️ A path is rewritten only when it is a real file on disk. Values that are
    already portable -- ``""``, a bare filename, a ``data:`` URI, an ``http(s)``
    URL -- are left exactly as they are, so a site that configures its logo some
    other way is not broken by this.
    """
    copies: list[tuple[Path, str]] = []
    for holder, filename in ((branding, _BRAND_LOGO_FILENAME),
                             (customer, _CUSTOMER_LOGO_FILENAME)):
        raw = holder.get("logo_path") or ""
        if not isinstance(raw, str) or not raw:
            continue
        if raw.startswith(("data:", "http://", "https://")):
            continue
        source = Path(raw)
        if not source.is_absolute() or not source.is_file():
            continue
        # Keep the real extension: a .svg copied to a .png name still renders,
        # but the mismatch is the kind of thing that confuses the next reader.
        target = f"{Path(filename).stem}{source.suffix.lower() or '.png'}"
        holder["logo_path"] = target
        copies.append((source, target))
    return copies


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


def _load_aircraft_models(repo_root: Path) -> dict:
    """Read ``config/aircraft_models.toml`` -> ``{model: {payload, ...}}``.

    Empty dict if the file is missing, so running outside a checked-out repo
    degrades to "Not specified" rather than raising.
    """
    cfg_path = repo_root / "config" / "aircraft_models.toml"
    if not cfg_path.exists():
        return {}
    return _load_toml(cfg_path).get("models", {})


def resolve_aircraft_specs(
    aircraft: str, models: dict
) -> tuple[str, str, str]:
    """``(payload, thermal_sensor, thermal_resolution)`` for an aircraft string.

    🔴 THIS WAS A HARDCODED if/elif LADDER in `render_html`. Two problems: adding
    a drone meant editing Python — even though the operator can already add an
    airframe from the GUI (the G7 catalog) — and only M3T and M400 were handled,
    so M30T / XT2 / H20T rendered "Not specified" in all three cells despite
    being supported models.

    🔑 MATCHING IS TOLERANT ON PURPOSE. `[flight].aircraft` is free text written
    by an operator, not a validated enum: existing sites carry "M3T", and the old
    ladder matched with `startswith` / `in`. An exact-key lookup alone would
    silently REGRESS any site whose string is "DJI M3T" or "M400 + H30T" —
    turning a correct equipment table into three blank cells. So: exact match
    first, then the same loose match the ladder used.

    ⚠️ Unknown or empty stays "Not specified" for the sensor fields. A model this
    file does not describe must not be described anyway — that is the invented-
    specification failure this arc exists to remove, not to relocate.
    """
    if not aircraft:
        return "Not specified", "Not specified", "Not specified"

    def _specs(entry: dict) -> tuple[str, str, str]:
        return (
            entry.get("payload") or aircraft,
            entry.get("thermal_sensor") or "Not specified",
            entry.get("thermal_resolution") or "Not specified",
        )

    needle = aircraft.upper()
    for key, entry in models.items():
        if key.upper() == needle:
            return _specs(entry)
    # Loose pass, preserving the old ladder's behaviour for free-text strings.
    #
    # ⚠️ COMPOUND KEYS ARE MATCHED COMPONENT-WISE. "M400+H30T" names two things,
    # and the old ladder matched it on `"M400" in ...` — so an operator who typed
    # "M400 + H30T" (with spaces) or "DJI M400" was described correctly. Testing
    # the whole compound key as one substring is STRICTER than the ladder and
    # would have blanked exactly those strings. Caught by a test, not by review.
    for key, entry in models.items():
        for part in key.upper().split("+"):
            part = part.strip()
            if part and (needle.startswith(part) or part in needle):
                return _specs(entry)

    # Unknown: echo what the operator wrote as the payload (the old `else`
    # branch did this) but claim nothing about the sensor.
    return aircraft, "Not specified", "Not specified"


def _load_iec_thresholds(repo_root: Path) -> dict:
    """Read config/iec_thresholds.toml so the report's conditions table
    stays in lockstep with the platform's canonical IEC thresholds.

    Returns the parsed ``[acquisition]`` sub-dict, or an empty dict if the
    file is missing — defensive against running outside a checked-out repo.
    """
    cfg_path = repo_root / "config" / "iec_thresholds.toml"
    if not cfg_path.exists():
        return {}
    return _load_toml(cfg_path).get("acquisition", {})


def _punchlist_composition(punchlist: list[dict]) -> dict:
    """What the punch-list table actually contains, counted in PYTHON.

    🔴 WHY. The findings-section header read ``{{ punchlist|length }} anomalies``
    — a render-time count of the table's ROWS — while page 1's KPI reads
    ``summary.anomaly_count``. They are different sets, and both were labelled
    "anomalies", so the shipped demo report says **16** in the KPI and **17** in
    the header. The row causing it is a ``Reject`` — class "Reflection artifact
    (FALSE POSITIVE)" — which `summarize` excludes from every total but which is
    still listed (correctly: it tells the tech we looked and dismissed it).

    ⚠️ THE HEADER DELIBERATELY DOES NOT RECONCILE TO THE KPI. It is tempting to
    print "16 reportable + 1 rejected = 17 listed", but that arithmetic holds
    ONLY where nothing clusters. ``summary.anomaly_count`` is computed at
    ``analyze.run`` line ~198, BEFORE the cluster pass at ~219, so it counts
    pre-dedup observations while these rows are cluster primaries — on a real
    flight (block085) that is 4,127 vs 1,292. A reconciling sentence would be
    arithmetic that is false on exactly the sites that matter most. So the
    header describes its OWN table and stops competing for the word "anomalies";
    which of the two counts is *right* is a separate, open question.

    Counted here rather than in the template on purpose: template-side counting
    is what made this invisible to every Python test in the first place.
    """
    from .classify import MONITOR_CLASS_SLUG

    return {
        "listed": len(punchlist),
        "rejected": sum(1 for a in punchlist if a.get("severity") == "Reject"),
        "monitor": sum(
            1 for a in punchlist if a.get("class_slug") == MONITOR_CLASS_SLUG),
    }


def _build_location_accuracy(analysis_dir: Path, summary: dict) -> Optional[dict]:
    """What the coordinates are worth, and how far the count moves inside that.

    🔴 WHY THIS EXISTS (decision D-CS1, 2026-08-10). The report stated NEITHER,
    while telling field techs to "walk to the GPS coordinate" — an implied
    precision claim it never backed. On a non-RTK flight those coordinates are
    metre-grade, and the anomaly count moves materially across that uncertainty
    band: block 072 clusters to 1,184 at 2.0 m but 2,257 at 1.0 m and 653 at
    3.0 m.

    Quoting 1,184 alone is the same shape as every fabrication this report has
    already been cleaned of — a number presented with more confidence than the
    measurement supports. `tnv/customer_pdf/schema.py` has always had
    `STANDARD_GPS_M` as a first-class customer-facing tier; the report simply
    never said which tier applied.

    Returns ``None`` when neither fact was recorded, so a site that predates the
    measurement omits the section rather than asserting a default.
    """
    rtk = (_read_json(analysis_dir / "detect_summary.json").get("rtk")
           if (analysis_dir / "detect_summary.json").exists() else None)
    stability = summary.get("count_stability")
    if not isinstance(rtk, dict) and not isinstance(stability, dict):
        return None

    out: dict = {}
    if isinstance(rtk, dict):
        status = str(rtk.get("status") or "")
        acc = rtk.get("aggregate_horizontal_accuracy_m")
        poses = rtk.get("pose_count")
        fixes = rtk.get("rtk_fix_count")
        if status == "no_rtk":
            out["tier"] = "Standard GPS — metre-grade"
            out["basis"] = (
                f"No RTK fix on any of {poses:,} camera poses."
                if isinstance(poses, int) else "No RTK fix recorded."
            )
        elif status:
            out["tier"] = "RTK — centimetre-grade"
            out["basis"] = (
                f"{fixes:,} of {poses:,} poses carried an RTK fix"
                + (f"; aggregate horizontal accuracy {acc} m." if acc else ".")
                if isinstance(poses, int) and isinstance(fixes, int)
                else "RTK fix recorded."
            )

    if isinstance(stability, dict):
        # ⚠️ Report the SPREAD, never a single clustered count. The spread IS the
        # uncertainty the accuracy tier implies, made concrete.
        out["count_at_tolerance"] = stability.get("count_at_tolerance")
        out["count_tight"] = stability.get("count_tight")
        out["count_loose"] = stability.get("count_loose")
        out["tolerance_m"] = stability.get("tolerance_m")
        out["band_low_m"] = stability.get("band_low_m")
        out["band_high_m"] = stability.get("band_high_m")

    return out or None


def _build_conditions_table(site_cfg: dict, repo_root: Path) -> list:
    """Materialize the IEC TS 62446-3 acquisition conditions table.

    Threshold values are sourced from ``config/iec_thresholds.toml`` so any
    audit-driven bump (see ``docs/compliance/regulatory-threshold-audit-
    2026-05-22.md``) flows through automatically without touching this file.
    """
    acq = site_cfg.get("acquisition", {})
    iec = _load_iec_thresholds(repo_root)

    # Resolved rather than read directly: the intake GUI writes the operator's
    # pyranometer log to `irradiance_readings` and never writes this scalar, so the
    # IEC conditions table printed "0 W/m^2 - failed" for flights whose irradiance had
    # in fact been measured. See tnv/irradiance.py. The `or 0` preserves the
    # nothing-recorded rendering exactly as it was: 0, and a failed row.
    irr = resolve_irradiance_w_per_m2(acq)[0] or 0
    from tnv.irradiance import irradiance_traceability
    _irr_prov, _irr_gaps = irradiance_traceability(
        acq, (site_cfg.get("flight", {}) or {}).get("date"))
    # NB: no `wind_* = acq.get(..., 0)` here any more — `.get(key, 0)` is what
    # made an absent reading indistinguishable from a measured dead calm, and
    # then passed it. `_wind_row` reads the key itself. See its docstring.
    refl = acq.get("reflected_temp_c", 0)

    irr_min = iec.get("irradiance_min_w_per_m2", 600)
    wind_avg_max = iec.get("wind_avg_max_m_per_s", 4.0)
    wind_gust_max = iec.get("wind_gust_max_m_per_s", 8.0)
    stab_min = iec.get("module_stabilization_min_minutes", 15)

    return [
        {
            "parameter": "Irradiance (plane of array)",
            "required": f">= {irr_min} W/m^2",
            # 🔑 STATES THE INSTRUMENT, NOT ONLY THE NUMBER -- the same rule
            # the reflected-temperature row below already follows. A reading
            # with no recorded device is not traceable, and a conditions table
            # that prints it identically to a traceable one is the difference
            # between a condition and a CLAIM. IEC TS 62446-3 requires the
            # irradiance sensor calibrated to +/-5%; we cannot assert that
            # about an instrument we never recorded.
            "measured": (
                f"{irr} W/m^2 ({_irr_prov})" if _irr_prov
                else f"{irr} W/m^2 (instrument not recorded)"
            ),
            "passed": irr >= irr_min,
        },
        _wind_row("Wind speed (average)", acq, "wind_avg_m_per_s", wind_avg_max),
        _wind_row("Wind gust", acq, "wind_gust_m_per_s", wind_gust_max),
        {
            "parameter": "Reflected apparent temperature",
            "required": "Measured from sky (NOT 25 C default)",
            # 🔑 States WHERE the value came from, not only what it was. When the
            # operator accepted ambient instead of measuring the sky, the wizard
            # records `reflected_temp_from_ambient` and the report says so — a
            # radiometric input that was ASSUMED must not read as one that was
            # MEASURED. Absolute temperatures depend on it; ΔT, and therefore every
            # severity call, is near-independent of it.
            "measured": (
                f"{refl} C (assumed = ambient; sky not measured)"
                if acq.get("reflected_temp_from_ambient") else f"{refl} C"
            ),
            "passed": refl != 25 and refl != 0,
        },
        _stabilization_row(site_cfg, stab_min),
        _emissivity_row(acq, iec),
        *_ground_truth_rows(acq),
    ]


def _wind_row(parameter: str, acq: dict, key: str, maximum) -> dict:
    """A wind row of the IEC conditions table.

    🔴 THIS ROW USED TO FAIL OPEN, and the reason generalises. It read::

        wind_avg = acq.get("wind_avg_m_per_s", 0)
        "measured": f"{wind_avg} m/s",
        "passed": wind_avg <= wind_avg_max,

    An absent reading became ``0``, was printed under a column headed *measured*,
    and ``0 <= 4.0`` PASSED. A value nobody measured, reported as measured,
    passing an IEC conformance check.

    ⭐ **THE SIGN OF THE COMPARISON DECIDES THE FAILURE DIRECTION.** Irradiance
    (``>= 600``) and reflected temp (``!= 0``) are both built to fail closed, and
    both are MINIMUM thresholds — missing-as-zero fails them naturally. Wind is a
    MAXIMUM threshold, so the same missing-as-zero is the best possible score.
    **A "must be below X" check treats absent data as a perfect result.** Worth
    checking any other maximum-threshold gate in the codebase for the same shape.

    ⚠️ Stricter than emissivity ON PURPOSE. IEC TS 62446-3 only requires the
    camera to SUPPORT an emissivity setting, so an unrecorded emissivity still
    passes (#590). It REQUIRES wind to be measured, so an unrecorded wind is a
    real non-conformance and must read as one.

    🔑 **0 m/s is a legitimate measurement** — dead calm — so absent and zero
    must stay distinguishable. That is why this reads ``acq.get(key)`` and tests
    for ``None`` rather than using the old ``.get(key, 0)``, which conflated
    them. Junk is treated as not-recorded rather than coerced, matching
    ``resolve_emissivity``: a string cannot masquerade as a measurement.
    """
    raw = acq.get(key)
    try:
        value = None if raw is None or isinstance(raw, bool) else float(raw)
    except (TypeError, ValueError):
        value = None

    if value is None:
        return {
            "parameter": parameter,
            "required": f"<= {maximum} m/s",
            "measured": "Not recorded",
            "passed": False,
        }
    return {
        "parameter": parameter,
        "required": f"<= {maximum} m/s",
        "measured": f"{value} m/s",
        "passed": value <= maximum,
    }


def _stabilization_row(site_cfg: dict, stab_min) -> dict:
    """The module-thermal-stabilization row of the IEC conditions table.

    🔴 WHY THIS IS A FUNCTION NOW. It used to be a literal::

        "measured": "Confirmed by operator",
        "passed": True,

    — asserted unconditionally, so **every report ever generated claimed this
    IEC conformance item had been confirmed and PASSED**, whether or not any
    operator confirmed anything. On the demo site it was demonstrably false:
    that flight's ``[pre_flight_gate]`` records ``bypass = true`` with the
    reason "site pre-dates the pre-flight gate", and the deliverable said
    "Confirmed by operator" three rows below a row that gets provenance right.

    Third instance of the same shape in a week (#571 fabricated sun elevation,
    #590/#591 a config constant printed under a column headed *measured*), so
    the fix follows the reflected-temperature row above: **say where the value
    came from, and never let "not known" render as "confirmed".**

    Three states, because the record genuinely has three:

    * **confirmed** — an operator name, plus the UTC stamp when present. PASS.
    * **bypassed** — the gate was explicitly waived WITH a recorded reason.
      Neither pass nor fail: a bypass is a reasoned, attributable decision, not
      a silent gap, and printing DEVIATION for it would be as misleading in the
      other direction. Rendered as an em dash, with the reason stated.
    * **neither** — nothing recorded at all. ``False``, i.e. FAIL CLOSED. This
      is the case that used to read PASS.

    ⚠️ ``bypass`` is tested with ``is True`` rather than for truthiness: a
    hand-edited ``site.toml`` can carry ``bypass = "false"``, and the string
    ``"false"`` is truthy. An unrecorded attestation must not be launderable
    into a neutral row by a typo.
    """
    gate = site_cfg.get("pre_flight_gate") or {}
    confirmed_by = str(gate.get("confirmed_by") or "").strip()
    confirmed_at = str(gate.get("confirmed_at_utc") or "").strip()
    bypass_reason = str(gate.get("bypass_reason") or "").strip()

    if confirmed_by:
        measured = f"Confirmed by {confirmed_by}"
        if confirmed_at:
            measured += f" ({confirmed_at})"
        passed = True
    elif gate.get("bypass") is True:
        measured = "Pre-flight gate bypassed"
        if bypass_reason:
            measured += f" — {bypass_reason}"
        passed = None
    else:
        measured = "Not recorded"
        passed = False

    return {
        "parameter": "Module thermal stabilization",
        "required": f">= {stab_min} min energized at MPP",
        "measured": measured,
        "passed": passed,
    }


def _emissivity_row(acq: dict, iec: dict) -> dict:
    """The emissivity row of the IEC conditions table.

    🔴 THREE THINGS WERE WRONG WITH THIS ROW, and the customer-facing one was
    the worst: it printed `iec["emissivity_pv_glass"]` — a REFERENCE CONSTANT
    from config/iec_thresholds.toml — in the column headed *measured*. The
    camera's actual setting lives at `[acquisition].emissivity`, which the
    standard site.toml template does not even contain. So every report ever
    generated showed `0.88 / PASSED` regardless of what the camera was set to.
    Emissivity scales absolute temperature directly in the DJI inversion, so
    that row misstated the radiometric basis of every absolute temperature in
    the deliverable.

    It also asserted `passed: True` unconditionally, against a `required` string
    of "0.85 - 0.90" that no code compared anything to — so 0.95 (the DJI
    factory default, per the refuted `dirp_get_measurement_params` finding)
    would have rendered as `0.95 … Required 0.85 - 0.90 … PASSED`, a visible
    self-contradiction on a compliance document.

    🔑 The shape of the fix is the one the reflected-temperature row two entries
    up already uses: SAY WHERE THE VALUE CAME FROM. An assumed radiometric input
    must not read as a measured one.

    ⚠️ Not recorded still PASSES, deliberately. IEC TS 62446-3 requires the
    camera/software to SUPPORT an emissivity setting; it does not require the
    value to be measured per flight, and a typical AR-coated-glass value is
    accepted practice (IEC TS 62446-3 gives 0.85-0.90 for perpendicular
    measurement; see config/iec_thresholds.toml).
    Failing every historical report would assert a non-conformance that does not
    exist. What was wrong was the CLAIM, not the conformance.
    """
    lo = iec.get("emissivity_pv_min", 0.85)
    hi = iec.get("emissivity_pv_max", 0.90)
    value, is_reference = resolve_emissivity(acq, iec)

    if is_reference:
        return {
            "parameter": "Emissivity (PV glass)",
            "required": f"{lo:.2f} - {hi:.2f}",
            "measured": f"{value} (reference value; camera setting not recorded)",
            "passed": True,
        }
    return {
        "parameter": "Emissivity (PV glass)",
        "required": f"{lo:.2f} - {hi:.2f}",
        "measured": f"{value}",
        "passed": lo <= value <= hi,
    }


def resolve_emissivity(acq: dict, iec: dict) -> tuple[float, bool]:
    """``(value, is_reference)`` — the emissivity to report, and whether it is
    the reference constant rather than what the camera was actually set to.

    🔑 ONE RESOLVER FOR BOTH TABLES. The report states emissivity twice: in the
    IEC conditions table and in the equipment table. They used to be independent,
    and the equipment one was a FLAT LITERAL — `"0.88 (PV glass)"`, hardcoded in
    `render_html`, printed unconditionally regardless of the site. A shipped
    deliverable carries it for a site that recorded no emissivity at all.

    Once the conditions table started reading the real value (#590), the two
    could actively CONTRADICT each other: a camera set to 0.95 rendered
    `0.95 … FAIL` in one table and `0.88 (PV glass)` in the other, on the same
    page. Two statements of one fact must come from one place.

    Unparseable values are treated as not-recorded rather than coerced to 0.0,
    so junk cannot masquerade as a measurement.
    """
    raw = acq.get("emissivity")
    try:
        actual = None if raw is None or isinstance(raw, bool) else float(raw)
    except (TypeError, ValueError):
        actual = None
    if actual is None:
        return float(iec.get("emissivity_pv_glass", 0.88)), True
    return actual, False


def _ground_truth_rows(acq: dict) -> list:
    """The flight's independent temperature reference, when one was taken.

    Rendered only when captured — IEC TS 62446-3 does not require it, so an
    absent reading is not a failure and must not print a row that reads like
    one. (Contrast the rows above, which the standard DOES require and which
    therefore print a failure when unmeasured.)

    ``passed`` follows INDEPENDENCE, not agreement: this table records what was
    measured, and nothing here has compared the reading to the imagery yet. An
    IR-gun reading applies the same emissivity assumption as the camera, so it
    is marked not-passed with the reason on the row — otherwise a reader sees a
    tick next to "reference reading" and concludes absolute temperatures were
    verified, which is exactly the claim this platform is not yet entitled to
    make.
    """
    reading = load_ground_truth(acq)
    if reading is None:
        return []
    return [{
        "parameter": "Independent temperature reference",
        "required": "Contact reading on a named module (optional; not required by IEC)",
        "measured": reading.describe(),
        "passed": reading.is_independent,
    }]


def render_html(site_dir: Path, *, generated_at: str | None = None) -> Path:
    """Render the Jinja2 template to HTML in deliverable/.

    Parameters
    ----------
    site_dir:
        Site directory; the rendered HTML is written to
        ``<site_dir>/deliverable/<short_id>-inspection-report.html``.
    generated_at:
        Timestamp string embedded in the report header as
        ``Generated <generated_at>``. When ``None`` (the default),
        uses ``datetime.now()`` formatted as ``YYYY-MM-DD HH:MM`` —
        the prior behaviour, preserved for CLI / wizard callers.
        Pass an explicit value to make the rendered HTML deterministic
        for a given input (useful for tests, for the demo-bundle
        fixture under ``sites/permian-demo-block-a-2026-05-18/``, and
        for any operator workflow that regenerates without wanting
        the timestamp to drift).
    """
    site_dir = site_dir.resolve()
    repo_root = find_repo_root()

    site_cfg = _load_toml(site_dir / "site.toml")
    analysis_dir = site_dir / "analysis"
    anomalies = _read_json(analysis_dir / "anomalies.json")
    summary = _read_json(analysis_dir / "summary.json")

    # 🔴 WITHHELD findings never reach a customer-facing page. analysis/anomalies.json
    # deliberately holds BOTH sets — adjudication needs the withheld ones — so the
    # report must filter, exactly as the punch-list exports do.
    #
    # Filtering in only one of the two paths is not a partial fix, it is a worse
    # bug: a rendered report stated "It does not report single cell hotspot" three
    # paragraphs above a table listing single-cell hotspots. Found by reading the
    # page; both halves individually looked correct in code.
    #
    # `.get(...)` so an anomalies.json written before this flag existed renders
    # unchanged.
    anomalies = [a for a in anomalies if not a.get("withheld_from_deliverable")]

    # 🔴 THE COVER KPI READS `annual_revenue_loss_usd_mid`, AND NO FILE ON DISK
    # HAD ONE. Both JSONs are written at analyse time and re-read on every
    # regeneration, so the field that landed on 2026-09-08 was absent from all
    # 11 summaries and all 20 bracketed findings in this repo -- and
    # `round_significant` turned that absence into `~$0`, printed above the
    # range that excludes it. See `backfill_loss_estimates`.
    backfill_loss_estimates(summary, anomalies)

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
    payload, thermal_sensor, thermal_resolution = resolve_aircraft_specs(
        aircraft, _load_aircraft_models(repo_root)
    )

    equipment = {
        "aircraft": aircraft or "Not specified",
        "payload": payload,
        "thermal_sensor": thermal_sensor,
        "thermal_resolution": thermal_resolution,
        # 🔴 WAS A FLAT LITERAL, "0.88 (PV glass)", printed regardless of the
        # site — including for sites that recorded no emissivity at all (a
        # shipped deliverable carries exactly that). Emissivity scales absolute
        # temperature in the DJI inversion, so it is a radiometric claim, not
        # decoration. Resolved through the SAME helper as the IEC conditions
        # table so the report cannot state one fact two ways.
        "emissivity": _emissivity_display(
            site_cfg.get("acquisition", {}), _load_iec_thresholds(repo_root)
        ),
        "reflected_temp_c": site_cfg["acquisition"].get("reflected_temp_c", "N/A"),
        "altitude_m": flight.get("altitude_m_agl", "Not specified"),
        "thermal_gsd_cm": flight.get("thermal_gsd_cm", "Not specified"),
        "overlap": flight.get("overlap", "80 / 80"),
        "photogrammetry": flight.get("photogrammetry", "DJI Terra (radiometric)"),
    }

    # PR δ of the YoY trend arc: build the YoY report (if a prior
    # inspection exists at the same location_id) + decorate anomalies
    # with the "(Repeat from YYYY-MM-DD)" date string the punchlist
    # + anomaly-detail sections suffix the Action with. Best-effort
    # throughout: a YoY computation failure falls back to "no panel"
    # without breaking report generation.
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
    # Radiometric provenance appendix — reads the three calibration /
    # extraction events out of analysis/audit_log.jsonl and surfaces
    # them as a regulator-replayable appendix. Best-effort: an absent
    # audit log produces an "available=False" payload + the template
    # renders the "not on file" sentinel rather than a partial section.
    from tnv.provenance import (
        build_provenance_report,
        provenance_template_payload,
    )
    provenance_dict = provenance_template_payload(
        build_provenance_report(site_dir)
    )
    # Anomaly-clustering item — de-dup the PDF punchlist + anomaly-
    # detail sections to one row per cluster (the primary). Pre-cluster
    # anomalies.json files have `cluster_id` absent → treated as
    # primary by `is_cluster_primary_dict` so existing reports stay
    # unchanged. The XLSX export is filtered upstream in
    # ``tnv.analyze.run``; this filter keeps the PDF surface aligned.
    from tnv.cluster import is_cluster_primary_dict
    from tnv.qr import generate_qr_data_uri_for_anomaly
    primary_anomalies = [a for a in anomalies if is_cluster_primary_dict(a)]
    decorated_punchlist = attach_repeat_from_iso(primary_anomalies)
    # Per-anomaly QR codes — embed a `geo:` URI data URI per
    # anomaly so the PDF report's anomaly-detail block can render
    # a scannable QR next to the thermal/RGB pair. Field crews
    # scan with a phone camera; system maps app opens with the
    # location pinned. Empty data URI when QR generation fails
    # (template guards with `{% if a.qr_data_uri %}`).
    for a in decorated_punchlist:
        a["qr_data_uri"] = generate_qr_data_uri_for_anomaly(a)

    # 🔴 LOGOS WERE EMBEDDED AS ABSOLUTE FILESYSTEM PATHS, so every delivered
    # HTML report carried `src="C:\Users\<operator>\...\logo.png"`. Two
    # consequences, both customer-facing: the logos were BROKEN on every machine
    # except the one that rendered the report (the PDF is fine -- Edge inlines at
    # render time -- so this was invisible unless someone opened the HTML), and
    # the operator's local username and directory layout shipped to the customer.
    #
    # Rewritten to filenames beside the HTML, matching how the 34 anomaly
    # thumbnails and report.css already work: this deliverable is a FOLDER, not a
    # single file. (The customer portal, which IS single-file, independently
    # solved the same problem with data URIs -- see
    # tnv.customer_portal._embed_image_as_data_uri.) Sources are copied in below,
    # where report.css is copied, because the destination directory is not known
    # until the publishability split has been decided.
    branding = _terranova_branding(repo_root)
    logo_copies = _localize_logo_paths(branding, customer)

    context = ReportContext(
        branding=branding,
        customer=customer,
        site=dict(site_cfg["site"]),
        flight=flight,
        equipment=equipment,
        conditions=_build_conditions_table(site_cfg, repo_root),
        summary=summary,
        punchlist=decorated_punchlist,
        punchlist_composition=_punchlist_composition(decorated_punchlist),
        loss_model=loss_model,
        report={
            "id": short_id.upper(),
            "generated_on": (
                generated_at
                if generated_at is not None
                else datetime.now().strftime("%Y-%m-%d %H:%M")
            ),
        },
        yoy=yoy_dict,
        sparkline_svg=sparkline_svg,
        provenance=provenance_dict,
        location_accuracy=_build_location_accuracy(analysis_dir, summary),
    )

    if yoy_report is not None:
        emit_panel_rendered(
            site_dir, site_cfg, yoy_report, panel_kind="pdf_report"
        )

    env = build_report_env(repo_root)
    template = env.get_template("report.html.j2")
    html = template.render(**context.__dict__)

    # 🔴 The report goes wherever the GATE says, exactly as the punch-list exports
    # do. It used to write to deliverable/ unconditionally, so an unpublishable run
    # scattered its outputs across two directories: the xlsx/geojson/kml correctly
    # quarantined in deliverable_unpublishable/ beside the README explaining why, and
    # the PDF sitting in deliverable/ looking ready to send. Of the two, the PDF is
    # the one someone emails.
    #
    # Imported from tnv.analyze rather than re-read here on purpose: two code paths
    # deciding the same thing independently is what produced the split, and a second
    # reader would drift the same way.
    from tnv.analyze import _read_publishability

    unpublishable, _reasons = _read_publishability(site_dir)
    deliverable = site_dir / (
        "deliverable_unpublishable" if unpublishable else "deliverable"
    )
    deliverable.mkdir(parents=True, exist_ok=True)
    html_path = deliverable / f"{short_id}-inspection-report.html"
    html_path.write_text(html, encoding="utf-8")

    # Copy CSS alongside so the <link> in the HTML resolves
    shutil.copy2(repo_root / "templates" / "report.css", deliverable / "report.css")

    # ...and the logos, for the same reason. A missing source is skipped rather
    # than raised: a brand asset that has moved must not take down a customer
    # deliverable, and the <img> degrades to its alt text.
    for source, filename in logo_copies:
        try:
            shutil.copy2(source, deliverable / filename)
        except OSError:
            logger.warning("could not copy logo %s into the deliverable", source,
                           exc_info=True)

    return html_path


def html_to_pdf(html_path: Path) -> Path:
    edge = find_edge()
    # 🔴 ABSOLUTE, OR EDGE SILENTLY WRITES NOTHING.
    #
    # Headless Edge resolves `--print-to-pdf` against ITS OWN working
    # directory, not the caller's. Given a relative path it logs
    # "Failed to write file ..." to stderr, EXITS 0, and produces no file —
    # so the only symptom reaching the caller is the existence check below
    # raising "Edge did not produce a PDF".
    #
    # It never bit the inspection report, whose caller happens to pass an
    # absolute path. It bit the screening bundle on its first render.
    #
    # ⚠️ I first diagnosed this as image-load timing and added
    # `--virtual-time-budget` / `--run-all-compositor-stages-before-draw`.
    # Measured against the real 300-image report: absolute path with NO extra
    # flags renders 30.3 MB in 3.9 s, and adding the flags changes nothing.
    # They are not here because they were not needed.
    html_path = Path(html_path).resolve()
    pdf_path = html_path.with_suffix(".pdf")
    if pdf_path.exists():
        pdf_path.unlink()
    # 🔴 `as_uri()`, NOT string concatenation. The hand-built form does no
    # percent-encoding, so a `#` in the path starts a URL FRAGMENT: Edge
    # requests a file that does not exist, renders its "File not found"
    # interstitial, prints THAT, and exits 0. The result is a well-formed PDF
    # of an error page returned as a successful render — measured at 59,762
    # bytes with the document's content entirely absent.
    #
    # Same success-shaped failure as the relative-path bug above, and
    # `.resolve()` does not help: a site directory named `block #7` is enough.
    html_url = html_path.as_uri()
    try:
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
            timeout=600,
        )
    except subprocess.TimeoutExpired as exc:
        # A partial PDF outlives the timeout and would be shipped as complete.
        if pdf_path.exists():
            pdf_path.unlink()
        raise RuntimeError(
            f"Edge headless PDF generation timed out after {exc.timeout}s. "
            "Any partial output has been removed."
        ) from exc
    except subprocess.CalledProcessError as exc:
        # Operator-facing error: surface Edge's stderr instead of swallowing it.
        # Default capture_output=True hides it inside the exception otherwise.
        stderr = (exc.stderr or b"").decode("utf-8", errors="replace").strip()
        raise RuntimeError(
            f"Edge headless PDF generation failed (exit {exc.returncode}). "
            f"stderr: {stderr or '(empty)'}"
        ) from exc
    if not pdf_path.exists():
        raise RuntimeError("Edge did not produce a PDF")
    return pdf_path


def generate(site_dir: Path, *, generated_at: str | None = None) -> Path:
    """Full render path: site_dir -> deliverable/<id>-inspection-report.pdf.

    See :func:`render_html` for the meaning of ``generated_at``.
    """
    html_path = render_html(site_dir, generated_at=generated_at)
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



def _emissivity_display(acq: dict, iec: dict) -> str:
    """The equipment table's emissivity cell.

    Same resolver as the conditions table, phrased for a specification table
    rather than a conformance one: it states the value and, when that value is
    the reference constant rather than the camera's setting, says so plainly in
    the same cell. A reader comparing the two tables must not find a number in
    one that the other contradicts.
    """
    value, is_reference = resolve_emissivity(acq, iec)
    if is_reference:
        return f"{value} (PV glass reference; camera setting not recorded)"
    return f"{value} (PV glass)"


# 🔴 THE `__main__` GUARD BELONGS AT THE END OF THE FILE, NOT THE MIDDLE.
# It used to sit above `_emissivity_display`, which `render_html` calls at
# module line ~714. Running `python -m tnv.report <site>` therefore executed
# `cli()` BEFORE the interpreter reached the def, and every site failed with
# `NameError: name '_emissivity_display' is not defined`.
#
# ⚠️ IT WORKED WHEN IMPORTED, WHICH IS WHY NOTHING CAUGHT IT. `tnv run`
# imports this module, so the whole body executes before anything is called
# and the name exists. `tests/test_report_emissivity_row.py` does
# `from tnv.report import _emissivity_display` — an import — so the test
# suite could never fail on it either. Found by a new-employee dry run
# following the per-site README, which is the only path that runs it as
# `__main__`.
if __name__ == "__main__":
    raise SystemExit(cli())
