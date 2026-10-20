"""Site-bootstrap wizard (PR α of the operator-wizard site-arc).

Sibling of :mod:`tnv.wizard.preflight`. The preflight wizard fills
the acquisition + pre-flight gate values of an *existing* site; this
wizard *creates* the site directory + the canonical ``site.toml``
from scratch.

Question flow walks the operator through the same five blocks
``bin/tnv-new-site.ps1`` writes today plus three blocks it doesn't:
``[detect]`` (the audit-log dashboard tenant-isolation gate from
PR #116 keys on this), ``[detect.validated_ortho]`` /
``[detect.rjpeg_frame]`` (sub-table per source_type), and a seeded
``[pre_flight_gate]`` (empty for fresh sites; the bypass posture for
legacy fixtures via ``--legacy-fixture``).

Customer profile cascade reads ``customers/<slug>/customer.toml``
(see :mod:`bin/tnv-new-site.ps1` for the legacy reference). The
wizard inherits the same economic + branding defaults the PS1 does;
``--customer-name`` alone preserves the PS1's ad-hoc-site path for
demo / prospect scaffolds.

Two PR α load-bearing decisions resolved 2026-06-07 via
AskUserQuestion before code:

* **short_id collision posture** = refuse + suggest unique suffix.
* **[detect].source_type default** = ask the operator at bootstrap.
"""
from __future__ import annotations

import logging
import tomllib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from tnv.wizard.site_defaults import (
    AircraftDefaults,
    defaults_for_aircraft,
    derive_location_id,
    derive_mission_id,
    derive_short_id,
    known_aircraft,
    today_iso_date,
)

from tnv.errors import OperatorFacingError
from tnv.wizard._common import REQUIRED_ANSWER_ATTEMPTS

logger = logging.getLogger(__name__)


# Default economics for ad-hoc sites (no customer profile to inherit
# from). Match the PS1 fallbacks in bin/tnv-new-site.ps1. NO module_w_dc:
# the nameplate is REQUIRED and asked without a default when no profile
# supplies it — every MW and $ figure multiplies by it (2026-10-20).
_AD_HOC_DEFAULTS: dict[str, Any] = {
    "specific_yield_kwh_per_kw": 1800,
    "tariff_usd_per_kwh": 0.05,
    "performance_ratio": 0.83,
}

#: Subdirectories the wizard scaffolds inside the new site folder.
#: Matches bin/tnv-new-site.ps1:120-123 (raw/flight-photos, terra-
#: project, pix4d-project, analysis, analysis/anomaly-tiles,
#: deliverable, logs).
_SITE_SUBDIRS: tuple[str, ...] = (
    "raw/flight-photos",
    "terra-project",
    "pix4d-project",
    "analysis",
    "analysis/anomaly-tiles",
    "deliverable",
    "logs",
)


@dataclass(frozen=True)
class CustomerCascade:
    """Values inherited from ``customers/<slug>/customer.toml``.

    All fields are ``None`` for ad-hoc sites (no customer profile);
    the wizard falls back to :data:`_AD_HOC_DEFAULTS` in that case —
    except the module nameplate, which it asks for.
    """

    slug: str = ""
    name: str = ""
    logo_path: str = ""
    module_w_dc: float | None = None
    specific_yield_kwh_per_kw: float | None = None
    tariff_usd_per_kwh: float | None = None
    performance_ratio: float | None = None
    inspection_cadence: str = ""


@dataclass(frozen=True)
class SiteAnswers:
    """Captured operator responses, before TOML projection.

    Mirrors :class:`tnv.wizard.preflight.WizardAnswers` shape so the
    test suites stay symmetric. Each value is the post-prompt
    resolved input (with the customer cascade already merged in for
    the loss-model fields).
    """

    # [site] block
    site_name: str = ""
    location: str = ""
    crs_local: str = ""
    capacity_mw: float = 0.0
    # [customer] block (resolved from cascade or operator entry)
    customer_slug: str = ""
    customer_name: str = ""
    customer_logo_path: str = ""
    # [flight] block
    flight_date: str = ""
    pilot: str = ""
    pilot_credential: str = ""
    aircraft: str = ""
    altitude_m_agl: float = 40.0
    thermal_gsd_cm: float = 4.7
    overlap: str = "80 / 80"
    photogrammetry: str = "DJI Terra (radiometric, Scene=Field)"
    # [detect] block — the audit-dashboard tenant-isolation gate
    source_type: str = "validated_ortho"
    sensor_calibration_id: str = ""
    calibration_date_utc: str = ""
    detect_ortho_path: str = ""
    detect_frames_dir: str = ""
    # [loss_model] block (post-cascade merge)
    module_w_dc: float | None = None      # REQUIRED; inherited or asked
    specific_yield_kwh_per_kw: float = 1800.0
    tariff_usd_per_kwh: float = 0.05
    performance_ratio: float = 0.83
    # Computed identity values
    short_id: str = ""
    location_id: str = ""
    # Legacy-fixture posture seeds [pre_flight_gate] with bypass=true
    legacy_fixture: bool = False
    legacy_fixture_reason: str = ""


@dataclass(frozen=True)
class SiteWizardResult:
    """Outcome of one site-wizard run.

    ``written`` is the CLI surface's exit-code signal; the path
    fields tell the operator where the wizard landed; the aborted
    paths set ``aborted_reason`` so the CLI can distinguish them.
    """

    site_dir: Path
    site_toml_path: Path
    written: bool
    short_id: str
    location_id: str
    subdirs_created: tuple[str, ...] = ()
    answers: SiteAnswers = field(default_factory=SiteAnswers)
    aborted_reason: str = ""


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def run_wizard(
    *,
    repo_root: Path,
    customer_slug: str = "",
    customer_name: str = "",
    site_name: str = "",
    capacity_mw: float = 0.0,
    flight_date: str = "",
    legacy_fixture: bool = False,
    prompt: Callable[[str], str] | None = None,
    audit_emit: Callable[..., None] | None = None,
) -> SiteWizardResult:
    """Run the site-bootstrap wizard against *repo_root*.

    Parameters
    ----------
    repo_root
        Repo root (the directory containing ``sites/`` + ``customers/``).
        The wizard creates ``<repo_root>/sites/<short_id>/`` + writes
        the canonical ``site.toml``.
    customer_slug
        Customer slug under ``<repo_root>/customers/<slug>/``. When
        supplied, the wizard cascades technical + economic defaults
        from ``customer.toml``. Empty string triggers the ad-hoc path.
    customer_name
        Customer organization name. Used as the ad-hoc path's
        identity + as a display default when ``customer_slug`` is
        supplied (the cascade overrides this from ``[identity].
        legal_name``).
    site_name, capacity_mw, flight_date
        Pre-filled values mirroring ``bin/tnv-new-site.ps1``'s
        CLI parameters. Empty / 0 triggers an interactive prompt for
        that field; supplied values are used as the prompt default.
    legacy_fixture
        When ``True``, the wizard seeds the ``[pre_flight_gate]``
        block with ``bypass = true`` + a reason. Matches the
        legacy-fixture pattern at
        :file:`sites/permian-demo-block-a-2026-05-18/site.toml`
        — sites that pre-date the PR #105 gate.
    prompt
        Injection seam for tests. ``None`` uses :func:`input`.
    audit_emit
        Injection seam for the audit emit. ``None`` runs silently;
        production callers pass :func:`tnv.audit_log.emit`.

    Returns
    -------
    SiteWizardResult
        ``written=True`` on success + the path/short_id/location_id
        of the new site; ``written=False`` + ``aborted_reason`` on
        collision / confirm-decline paths.
    """
    if prompt is None:
        prompt = input
    repo_root = Path(repo_root)
    customer_dir = repo_root / "customers"

    cascade = _resolve_customer_cascade(
        customer_dir, customer_slug, customer_name,
    )

    answers = _collect_answers(
        prompt=prompt,
        cascade=cascade,
        site_name_hint=site_name,
        capacity_mw_hint=capacity_mw,
        flight_date_hint=flight_date,
        legacy_fixture=legacy_fixture,
    )

    short_id = derive_short_id(
        answers.customer_slug, answers.site_name, answers.flight_date,
    )
    location_id = derive_location_id(
        answers.customer_slug, answers.site_name,
    )
    answers = _attach_identity(answers, short_id, location_id)

    site_dir = repo_root / "sites" / short_id
    site_toml_path = site_dir / "site.toml"

    # Q1 resolution — refuse + suggest unique suffix. Cleaner than
    # the PS1's Y/N overwrite path; the audit-dashboard arc (#116)
    # now relies on per-site analysis/audit_log.jsonl persistence so
    # clobbering an existing site would lose compliance evidence too.
    if site_dir.exists():
        msg = (
            f"sites/{short_id}/ already exists. Re-run with a "
            f"different --flight-date, --site-name, or rename the "
            f"existing directory first. The site-bootstrap wizard "
            f"refuses to overwrite scaffolding to protect any "
            f"analysis/ outputs already on disk."
        )
        return SiteWizardResult(
            site_dir=site_dir,
            site_toml_path=site_toml_path,
            written=False,
            short_id=short_id,
            location_id=location_id,
            answers=answers,
            aborted_reason=f"short_id_collision: {msg}",
        )

    if not _confirm_write(prompt, answers, short_id, location_id):
        return SiteWizardResult(
            site_dir=site_dir,
            site_toml_path=site_toml_path,
            written=False,
            short_id=short_id,
            location_id=location_id,
            answers=answers,
            aborted_reason="confirm_declined",
        )

    doc = _project_to_toml(answers, cascade)
    created = _create_site_directory(site_dir, doc)

    result = SiteWizardResult(
        site_dir=site_dir,
        site_toml_path=site_toml_path,
        written=True,
        short_id=short_id,
        location_id=location_id,
        subdirs_created=tuple(created),
        answers=answers,
    )
    _emit_wizard_event(site_dir, result, audit_emit)
    return result


# ---------------------------------------------------------------------------
# Customer cascade
# ---------------------------------------------------------------------------


def _resolve_customer_cascade(
    customer_dir: Path, customer_slug: str, customer_name_fallback: str,
) -> CustomerCascade:
    """Read ``customers/<slug>/customer.toml`` + project the cascade.

    Empty slug → ad-hoc path; cascade carries only the operator-
    supplied ``customer_name`` for the ad-hoc identity. Missing
    customer profile raises ``FileNotFoundError`` so the CLI can
    surface a useful error.
    """
    if not customer_slug:
        return CustomerCascade(name=customer_name_fallback)
    profile_path = customer_dir / customer_slug / "customer.toml"
    if not profile_path.is_file():
        raise FileNotFoundError(
            f"customer profile not found: {profile_path}. Run "
            "bin/tnv-new-customer.ps1 first, or pass --customer-name "
            "alone for an ad-hoc site without a profile."
        )
    with open(profile_path, "rb") as f:
        cfg = tomllib.load(f)

    identity = cfg.get("identity") or {}
    branding = cfg.get("branding") or {}
    technical = cfg.get("technical_defaults") or {}
    econ = cfg.get("economics_defaults") or {}
    portfolio = cfg.get("portfolio") or {}

    logo_raw = str(branding.get("logo_path") or "").strip()
    if logo_raw:
        logo_path = str(customer_dir / customer_slug / logo_raw)
    else:
        candidate = customer_dir / customer_slug / "logo.png"
        logo_path = str(candidate) if candidate.is_file() else ""

    return CustomerCascade(
        slug=customer_slug,
        name=str(
            identity.get("legal_name") or customer_name_fallback or ""
        ),
        logo_path=logo_path,
        module_w_dc=_coerce_float(technical.get("module_w_dc")),
        specific_yield_kwh_per_kw=_coerce_float(
            econ.get("specific_yield_kwh_per_kw"),
        ),
        tariff_usd_per_kwh=_coerce_float(
            econ.get("tariff_usd_per_kwh"),
        ),
        performance_ratio=_coerce_float(
            econ.get("performance_ratio"),
        ),
        inspection_cadence=str(portfolio.get("inspection_cadence") or ""),
    )


# ---------------------------------------------------------------------------
# Question flow
# ---------------------------------------------------------------------------


_PROMPT_INTRO = (
    "Site-bootstrap wizard — scaffolds a new sites/<id>/ directory +\n"
    "writes the canonical site.toml. Press Enter to accept the\n"
    "[default in brackets]. Ctrl-C aborts; nothing is written until\n"
    "the final confirm prompt.\n"
)


def _collect_answers(
    *,
    prompt: Callable[[str], str],
    cascade: CustomerCascade,
    site_name_hint: str,
    capacity_mw_hint: float,
    flight_date_hint: str,
    legacy_fixture: bool,
) -> SiteAnswers:
    print(_PROMPT_INTRO)

    if cascade.slug:
        print(
            f"Customer profile: {cascade.slug} ({cascade.name})\n"
            f"  Inherited: module_w_dc="
            f"{(str(cascade.module_w_dc) + 'W') if (cascade.module_w_dc or 0) > 0 else '(not set — will ask)'}; "
            f"specific_yield={cascade.specific_yield_kwh_per_kw}; "
            f"tariff=${cascade.tariff_usd_per_kwh}/kWh; "
            f"PR={cascade.performance_ratio}\n"
            f"  Inspection cadence: {cascade.inspection_cadence}"
        )
    else:
        print(
            "Customer profile: (ad-hoc — no customer.toml). Loss-"
            "model fields fall back to platform defaults."
        )

    print()
    print("[site] block")
    site_name = _ask_string(
        prompt, "site name (e.g. Permian Block 3)",
        default=site_name_hint,
    )
    if not site_name:
        site_name = site_name_hint
    capacity_mw = _ask_float(
        prompt, "site DC capacity (MW)",
        default=capacity_mw_hint if capacity_mw_hint > 0 else None,
        min_value=0.001,
    )
    location = _ask_string(prompt, "site location (free-form)")
    crs_local = _ask_string(
        prompt, "local CRS (EPSG:#####; blank if unknown)",
    )

    print()
    print("[flight] block")
    flight_date = _ask_string(
        prompt, "flight date (YYYY-MM-DD)",
        default=flight_date_hint or today_iso_date(),
    )
    pilot = _ask_string(prompt, "pilot name")
    pilot_credential = _ask_string(
        prompt,
        "pilot credential (e.g. Part 107 + ITC Level II)",
    )
    aircraft = _ask_string(
        prompt,
        f"aircraft / camera ({'/'.join(known_aircraft())})",
        default="M3T",
    )
    aircraft_defaults = defaults_for_aircraft(aircraft)
    altitude_m_agl = _ask_float(
        prompt, "altitude (m AGL)",
        default=aircraft_defaults.altitude_m_agl,
        min_value=10.0, max_value=400.0,
    )
    thermal_gsd_cm = _ask_float(
        prompt, "thermal GSD (cm)",
        default=aircraft_defaults.thermal_gsd_cm,
        min_value=0.5, max_value=20.0,
    )
    overlap = _ask_string(
        prompt, "overlap (side / front pct)",
        default=aircraft_defaults.overlap,
    )
    photogrammetry = _ask_string(
        prompt, "photogrammetry tool",
        default=aircraft_defaults.photogrammetry,
    )

    print()
    print("[detect] block — audit-dashboard tenant-isolation gate")
    source_type = _ask_choice(
        prompt, "source_type",
        choices=("validated_ortho", "rjpeg_frame"),
        default="validated_ortho",
    )
    sensor_calibration_id = _ask_string(
        prompt, "sensor calibration ID",
        default=f"{aircraft}-SN00000-{flight_date[:7]}-cal",
    )
    calibration_date_utc = _ask_string(
        prompt, "calibration date (YYYY-MM-DDTHH:MM:SS+00:00)",
        default=f"{flight_date}T00:00:00+00:00",
    )
    if source_type == "validated_ortho":
        detect_ortho_path = _ask_string(
            prompt, "ortho path (relative to site dir)",
            default=f"terra-project/map/result.tif",
        )
        detect_frames_dir = ""
    else:
        detect_ortho_path = ""
        detect_frames_dir = _ask_string(
            prompt, "thermal-frames dir (relative to site dir)",
            default="raw/flight-photos",
        )

    print()
    print("[loss_model] block")
    inherited_w = cascade.module_w_dc if (cascade.module_w_dc or 0) > 0 else None
    module_w_dc = _ask_float(
        prompt, "module nameplate (W DC)",
        default=inherited_w, min_value=50.0, max_value=2000.0,
    )
    attempts = 1
    while module_w_dc is None:
        # No profile value and an empty answer: there is no default to
        # fall back to. Every MW and $ figure multiplies by this number.
        if attempts >= REQUIRED_ANSWER_ATTEMPTS:
            raise OperatorFacingError(
                "module nameplate (W DC) is required and was not given after "
                f"{REQUIRED_ANSWER_ATTEMPTS} prompts: no customer profile "
                "supplies it and there is no default — every MW and $ figure "
                "multiplies by it. Run the wizard again with the value from "
                "the module datasheet."
            )
        print("    required: no default — read it off the module datasheet")
        module_w_dc = _ask_float(
            prompt, "module nameplate (W DC)",
            min_value=50.0, max_value=2000.0,
        )
        attempts += 1
    specific_yield = _ask_float(
        prompt, "specific yield (kWh/kW)",
        default=(
            cascade.specific_yield_kwh_per_kw
            or _AD_HOC_DEFAULTS["specific_yield_kwh_per_kw"]
        ),
        min_value=500.0, max_value=4000.0,
    )
    tariff = _ask_float(
        prompt, "tariff ($/kWh)",
        default=(
            cascade.tariff_usd_per_kwh
            or _AD_HOC_DEFAULTS["tariff_usd_per_kwh"]
        ),
        min_value=0.001, max_value=1.0,
    )
    performance_ratio = _ask_float(
        prompt, "performance ratio (0-1)",
        default=(
            cascade.performance_ratio
            or _AD_HOC_DEFAULTS["performance_ratio"]
        ),
        min_value=0.1, max_value=1.0,
    )

    legacy_fixture_reason = ""
    if legacy_fixture:
        print()
        print("[pre_flight_gate] block — legacy-fixture bypass")
        legacy_fixture_reason = _ask_string(
            prompt,
            "bypass reason (e.g. 'site pre-dates the pre-flight gate')",
            default="site pre-dates the pre-flight gate (PR #105)",
        )

    return SiteAnswers(
        site_name=site_name,
        location=location,
        crs_local=crs_local,
        capacity_mw=capacity_mw or 0.0,
        customer_slug=cascade.slug,
        customer_name=cascade.name,
        customer_logo_path=cascade.logo_path,
        flight_date=flight_date,
        pilot=pilot,
        pilot_credential=pilot_credential,
        aircraft=aircraft,
        altitude_m_agl=altitude_m_agl or aircraft_defaults.altitude_m_agl,
        thermal_gsd_cm=thermal_gsd_cm or aircraft_defaults.thermal_gsd_cm,
        overlap=overlap,
        photogrammetry=photogrammetry,
        source_type=source_type,
        sensor_calibration_id=sensor_calibration_id,
        calibration_date_utc=calibration_date_utc,
        detect_ortho_path=detect_ortho_path,
        detect_frames_dir=detect_frames_dir,
        module_w_dc=module_w_dc,
        specific_yield_kwh_per_kw=(
            specific_yield
            or _AD_HOC_DEFAULTS["specific_yield_kwh_per_kw"]
        ),
        tariff_usd_per_kwh=(
            tariff or _AD_HOC_DEFAULTS["tariff_usd_per_kwh"]
        ),
        performance_ratio=(
            performance_ratio or _AD_HOC_DEFAULTS["performance_ratio"]
        ),
        legacy_fixture=legacy_fixture,
        legacy_fixture_reason=legacy_fixture_reason,
    )


def _confirm_write(
    prompt: Callable[[str], str],
    answers: SiteAnswers,
    short_id: str,
    location_id: str,
) -> bool:
    print()
    print("About to write:")
    print(f"  sites/{short_id}/site.toml")
    print(f"  location_id = {location_id!r} (YoY identity)")
    print(
        f"  customer = "
        f"{answers.customer_slug or '(ad-hoc)'} / {answers.customer_name!r}"
    )
    print(
        f"  flight = {answers.flight_date} / "
        f"{answers.aircraft} @ {answers.altitude_m_agl} m AGL"
    )
    print(f"  detect.source_type = {answers.source_type}")
    if answers.legacy_fixture:
        print(
            f"  pre_flight_gate = bypass=true "
            f"(reason: {answers.legacy_fixture_reason!r})"
        )
    raw = prompt("Write to disk? [Y/n] ").strip().lower()
    return raw in ("", "y", "yes")


def _attach_identity(
    answers: SiteAnswers, short_id: str, location_id: str,
) -> SiteAnswers:
    """Re-emit *answers* with ``short_id`` + ``location_id`` populated.

    Done as a separate post-collect step so the answers shape stays
    immutable through the question loop.
    """
    return SiteAnswers(
        **{
            **answers.__dict__,
            "short_id": short_id,
            "location_id": location_id,
        }
    )


# ---------------------------------------------------------------------------
# TOML projection + directory scaffold
# ---------------------------------------------------------------------------


def _project_to_toml(
    answers: SiteAnswers, cascade: CustomerCascade,
) -> dict:
    """Project the answers into the canonical site.toml dict.

    Mirrors the block ordering ``bin/tnv-new-site.ps1`` produces +
    adds the ``[detect]`` + ``[pre_flight_gate]`` blocks PR α
    introduces. Each block is built only when at least one value
    landed so empty optional blocks don't pollute the file.
    """
    doc: dict[str, Any] = {}

    doc["site"] = {
        "name": answers.site_name,
        "short_id": answers.short_id,
        "location_id": answers.location_id,
        "capacity_mw": float(answers.capacity_mw),
        "location": answers.location,
        "crs_local": answers.crs_local,
    }

    doc["customer"] = {
        "slug": answers.customer_slug,
        "name": answers.customer_name,
        "logo_path": answers.customer_logo_path,
    }

    doc["flight"] = {
        "date": answers.flight_date,
        "pilot": answers.pilot,
        "pilot_credential": answers.pilot_credential,
        "aircraft": answers.aircraft,
        "altitude_m_agl": float(answers.altitude_m_agl),
        "thermal_gsd_cm": float(answers.thermal_gsd_cm),
        "overlap": answers.overlap,
        "photogrammetry": answers.photogrammetry,
    }

    # Q1 resolution at the arc level (audit-dashboard PR #116 keys on
    # this) + Q2 resolution at PR α (operator asked at bootstrap).
    detect_block: dict[str, Any] = {
        "source_type": answers.source_type,
        "tenant_id": answers.customer_slug or "_ad_hoc",
        "site_id": answers.short_id,
        "mission_id": derive_mission_id(answers.flight_date),
        "sensor_calibration_id": answers.sensor_calibration_id,
        "calibration_date_utc": answers.calibration_date_utc,
        "ambient_override": False,
    }
    doc["detect"] = detect_block
    if answers.source_type == "validated_ortho":
        doc["detect"] = {**detect_block}
        doc["detect"]["validated_ortho"] = {
            "ortho_path": answers.detect_ortho_path,
        }
    else:
        doc["detect"]["rjpeg_frame"] = {
            "frames_dir": answers.detect_frames_dir,
        }

    doc["loss_model"] = {
        # Never a default, never 0: absent reads as "required" downstream
        # (`tnv analyze` refuses to run the loss model without it).
        **({"module_w_dc": float(answers.module_w_dc)}
           if answers.module_w_dc and answers.module_w_dc > 0 else {}),
        "specific_yield_kwh_per_kw": float(
            answers.specific_yield_kwh_per_kw,
        ),
        "tariff_usd_per_kwh": float(answers.tariff_usd_per_kwh),
        "performance_ratio": float(answers.performance_ratio),
    }

    if answers.legacy_fixture:
        doc["pre_flight_gate"] = {
            "bypass": True,
            "bypass_reason": answers.legacy_fixture_reason,
        }
    else:
        # Empty block keeps tnv.analyze's gate firing on the unset
        # checklist_completed default until the preflight wizard
        # fills it post-flight. Pre-populated empty block makes the
        # gate's error message specific (the block exists; the
        # value is False) rather than generic.
        doc["pre_flight_gate"] = {"checklist_completed": False}

    doc["acquisition"] = {
        "irradiance_w_per_m2": 0,
        "wind_avg_m_per_s": 0,
        "wind_gust_m_per_s": 0,
        "ambient_c_takeoff": 0,
        "ambient_c_landing": 0,
        "reflected_temp_c": 0,
        "notes": "",
    }

    return doc


def _create_site_directory(site_dir: Path, doc: dict) -> list[str]:
    """Create the site dir + subdirs + write site.toml.

    Returns the list of subdir paths actually created (relative to
    *site_dir*) so the wizard can surface them in the post-run
    output.
    """
    import tomli_w

    site_dir.mkdir(parents=True, exist_ok=True)
    created: list[str] = []
    for sub in _SITE_SUBDIRS:
        (site_dir / sub).mkdir(parents=True, exist_ok=True)
        created.append(sub)
    site_toml_path = site_dir / "site.toml"
    with open(site_toml_path, "wb") as f:
        tomli_w.dump(doc, f)
    return created


# ---------------------------------------------------------------------------
# Prompt helpers + audit emit
# ---------------------------------------------------------------------------


def _ask_string(
    prompt: Callable[[str], str], label: str, *, default: str = "",
) -> str:
    suffix = f" [{default}]" if default else ""
    raw = prompt(f"  {label}{suffix}: ").strip()
    return raw if raw else default


def _ask_float(
    prompt: Callable[[str], str],
    label: str,
    *,
    default: float | None = None,
    min_value: float = float("-inf"),
    max_value: float = float("inf"),
) -> float | None:
    suffix = f" [{default}]" if default is not None else ""
    while True:
        raw = prompt(f"  {label}{suffix}: ").strip()
        if not raw:
            return default
        try:
            value = float(raw)
        except ValueError:
            print(f"    not a number: {raw!r}; try again")
            continue
        if value < min_value or value > max_value:
            print(
                f"    out of range [{min_value}, {max_value}]; "
                "try again"
            )
            continue
        return value


def _ask_choice(
    prompt: Callable[[str], str],
    label: str,
    *,
    choices: tuple[str, ...],
    default: str,
) -> str:
    """Prompt + validate against a fixed set of allowed strings.

    Loops until the operator types a valid choice OR presses Enter
    to accept the default.
    """
    suffix = f" [{default}]"
    pretty = " / ".join(choices)
    while True:
        raw = prompt(f"  {label} ({pretty}){suffix}: ").strip()
        if not raw:
            return default
        if raw in choices:
            return raw
        print(f"    invalid; pick one of: {pretty}")


def _coerce_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _emit_wizard_event(
    site_dir: Path,
    result: SiteWizardResult,
    audit_emit: Callable[..., None] | None,
) -> None:
    """Best-effort ``operator.wizard_completed`` emit.

    ``wizard_kind=site`` is in the preflight arc's reserved-string
    list (per the PR β memo + the wizard arc's
    operator-wizard-arc-2026-06-06.md note), so no
    ``KNOWN_EVENT_TYPES`` update + no ``test_invariants`` narrative
    update needed.
    """
    if audit_emit is None:
        return
    try:
        audit_emit(
            site_dir=site_dir,
            tenant_id=result.answers.customer_slug or "_ad_hoc",
            site_id=result.short_id,
            mission_id=derive_mission_id(result.answers.flight_date),
            domain="solar",
            actor="tnv.wizard.site",
            event_type="operator.wizard_completed",
            severity="info",
            details={
                "wizard_kind": "site",
                "fields_written": _field_list(result.answers),
                "short_id": result.short_id,
                "location_id": result.location_id,
                "customer_slug": result.answers.customer_slug,
                "source_type": result.answers.source_type,
                "legacy_fixture": result.answers.legacy_fixture,
                "subdirs_created": list(result.subdirs_created),
            },
        )
    except Exception:  # pragma: no cover — best-effort
        logger.exception(
            "tnv.wizard.site: audit emit failed at %s", site_dir,
        )


def _field_list(answers: SiteAnswers) -> list[str]:
    """Dotted-path TOML field list for the audit emit payload."""
    base = [
        "site.name", "site.short_id", "site.location_id",
        "site.capacity_mw", "site.location", "site.crs_local",
        "customer.slug", "customer.name", "customer.logo_path",
        "flight.date", "flight.pilot", "flight.pilot_credential",
        "flight.aircraft", "flight.altitude_m_agl",
        "flight.thermal_gsd_cm", "flight.overlap", "flight.photogrammetry",
        "detect.source_type", "detect.tenant_id", "detect.site_id",
        "detect.mission_id", "detect.sensor_calibration_id",
        "detect.calibration_date_utc",
        "loss_model.module_w_dc", "loss_model.specific_yield_kwh_per_kw",
        "loss_model.tariff_usd_per_kwh", "loss_model.performance_ratio",
        "acquisition.notes",
    ]
    if answers.source_type == "validated_ortho":
        base.append("detect.validated_ortho.ortho_path")
    else:
        base.append("detect.rjpeg_frame.frames_dir")
    if answers.legacy_fixture:
        base.extend(["pre_flight_gate.bypass", "pre_flight_gate.bypass_reason"])
    else:
        base.append("pre_flight_gate.checklist_completed")
    return base


__all__ = [
    "CustomerCascade",
    "SiteAnswers",
    "SiteWizardResult",
    "run_wizard",
]
