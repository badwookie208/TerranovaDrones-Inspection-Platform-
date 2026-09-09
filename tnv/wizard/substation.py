"""Substation site-bootstrap wizard (PR α of the operator-wizard
substation-arc).

Sibling of :mod:`tnv.wizard.site` (the solar wizard at #118).
Substation has a materially richer ``site.toml`` schema than solar:
the ``[substation]`` block with three sub-tables (``ambient`` /
``load_context`` / ``calibration``) + per-modality dispatch
(``thermal_radiometric`` / ``uv_corona`` / ``visual_rgb``) + the
NERC CIP classification compliance gate. The arc memo's Q1 resolution
ships substation as its own subcommand rather than extending
``tnv.wizard site`` so the per-vertical orchestrator pattern stays
clean.

Two PR α load-bearing decisions resolved 2026-06-07 via
AskUserQuestion before code:

* **NERC CIP safety-prompt verbosity** = two-stage prompt. The
  operator picks modality + bay first; a separate confirmation step
  shows the full safety text + requires typing the four-letter
  classification verbatim (no Enter-to-accept-default for this
  field). Friction at the safety gate is the right tradeoff for
  the platform-owner's "never silently classify" intent.
* **Modality default** = always ask with ``thermal_radiometric`` as
  the prompt default. One keystroke accepts the production case.

  ⚠️ AMENDED 2026-09-09: ``uv_corona`` and ``visual_rgb`` are no longer
  offered as choices. Both are wholly unimplemented — the image reader
  raises ``NotImplementedError`` on the first file — so the prompt was
  offering a flight that cannot produce anything. They are NAMED as
  unavailable rather than hidden, so an operator who came to fly corona
  learns why instead of assuming a version problem. See
  ``IMPLEMENTED_SUBSTATION_MODALITIES``.
"""
from __future__ import annotations

import logging
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from tnv.wizard._common import (
    ask_choice,
    ask_exact,
    ask_float,
    ask_string,
    coerce_float,
    derive_location_id,
    derive_mission_id,
    derive_short_id,
    today_iso_date,
)
from tnv.wizard.substation_defaults import (
    IMPLEMENTED_SUBSTATION_MODALITIES,
    INSPECTION_LOAD_CLASSES,
    MODALITY_DEFAULT,
    NERC_CIP_CLASSIFICATIONS,
    NERC_CIP_DEFAULT,
    NERC_CIP_SAFETY_TEXT,
    UNIMPLEMENTED_MODALITY_NOTE,
    canonical_defaults,
    default_sensor_calibration_id,
)

logger = logging.getLogger(__name__)


#: Subdirectories the wizard scaffolds. Mirrors solar's set but
#: replaces ``analysis/anomaly-tiles`` with the substation analogues
#: (the same `analysis/` collects the substation orchestrator's
#: outputs; no anomaly-tiles convention exists for substation yet).
_SITE_SUBDIRS: tuple[str, ...] = (
    "raw/thermal", "raw/telemetry", "terra-project", "analysis",
    "deliverable", "logs",
)


@dataclass(frozen=True)
class SubstationCustomerCascade:
    """Values inherited from ``customers/<slug>/customer.toml``.

    Mirrors :class:`tnv.wizard.site.CustomerCascade` for the solar
    arc. Carries the optional ``[substation_defaults]`` block per
    Q2 of the arc memo — ``nerc_cip_default`` surfaces as the
    bracketed default text for the NERC CIP prompt; today only
    this one field is recognised.
    """

    slug: str = ""
    name: str = ""
    logo_path: str = ""
    nerc_cip_default: str = ""


@dataclass(frozen=True)
class SubstationAnswers:
    """Captured operator responses, before TOML projection."""

    # [site]
    site_name: str = ""
    location: str = ""
    crs_local: str = ""
    # [customer]
    customer_slug: str = ""
    customer_name: str = ""
    customer_logo_path: str = ""
    # [flight]
    flight_date: str = ""
    pilot: str = ""
    pilot_credential: str = ""
    aircraft: str = ""
    # [substation] top-level
    voltage_level_kv: float = 138.0
    bay_id: str = ""
    modality: str = "thermal_radiometric"
    nerc_cip_classification: str = "unknown"
    # [substation.ambient]
    air_temp_c: float = 25.0
    rh_percent: float = 50.0
    pressure_hpa: float = 1013.0
    wind_avg_m_per_s: float = 2.0
    wind_gust_m_per_s: float = 3.5
    solar_irradiance_w_per_m2: float = 700.0
    # [substation.load_context]
    load_percent: float = 65.0
    phase_a_current_a: float = 450.0
    phase_b_current_a: float = 450.0
    phase_c_current_a: float = 450.0
    inspection_load_class: str = "full_load"
    # [substation.calibration]
    sensor_calibration_id: str = ""
    calibration_date_utc: str = ""
    camera_model: str = ""
    assumed_emissivity_value: float = 0.85
    nuc_last_done_utc: str = ""
    assumed_emissivity_table_id: str = "mixed_conservative"
    # [substation.<modality>] paths
    image_paths: tuple[str, ...] = ()
    video_path: str = ""
    telemetry_path: str = ""
    # Identity (post-derive)
    short_id: str = ""
    location_id: str = ""
    # Legacy-fixture posture
    legacy_fixture: bool = False
    legacy_fixture_reason: str = ""


@dataclass(frozen=True)
class SubstationWizardResult:
    """Outcome of one substation-wizard run."""

    site_dir: Path
    site_toml_path: Path
    written: bool
    short_id: str
    location_id: str
    subdirs_created: tuple[str, ...] = ()
    answers: SubstationAnswers = field(default_factory=SubstationAnswers)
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
    bay_id: str = "",
    voltage_level_kv: float = 0.0,
    modality: str = "",
    flight_date: str = "",
    legacy_fixture: bool = False,
    prompt: Callable[[str], str] | None = None,
    audit_emit: Callable[..., None] | None = None,
) -> SubstationWizardResult:
    """Run the substation site-bootstrap wizard.

    Parameters mirror :func:`tnv.wizard.site.run_wizard` where the
    semantic overlaps (repo_root / customer identity / site_name /
    flight_date / legacy_fixture) and add substation-specific CLI
    hints (``bay_id`` / ``voltage_level_kv`` / ``modality``) that
    pre-fill the prompts when supplied.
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
        bay_id_hint=bay_id,
        voltage_level_kv_hint=voltage_level_kv,
        modality_hint=modality,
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

    # Same collision posture as the solar arc — refuse + suggest a
    # unique re-run rather than clobber an existing site's audit
    # evidence.
    if site_dir.exists():
        msg = (
            f"sites/{short_id}/ already exists. Re-run with a "
            f"different --flight-date, --site-name, or --bay-id, "
            f"or rename the existing directory first. The substation "
            f"wizard refuses to overwrite scaffolding to protect any "
            f"analysis/ outputs already on disk."
        )
        return SubstationWizardResult(
            site_dir=site_dir,
            site_toml_path=site_toml_path,
            written=False,
            short_id=short_id,
            location_id=location_id,
            answers=answers,
            aborted_reason=f"short_id_collision: {msg}",
        )

    if not _confirm_write(prompt, answers, short_id, location_id):
        return SubstationWizardResult(
            site_dir=site_dir,
            site_toml_path=site_toml_path,
            written=False,
            short_id=short_id,
            location_id=location_id,
            answers=answers,
            aborted_reason="confirm_declined",
        )

    doc = _project_to_toml(answers)
    created = _create_site_directory(site_dir, doc)

    result = SubstationWizardResult(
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
# Customer cascade (with optional [substation_defaults] extension)
# ---------------------------------------------------------------------------


def _resolve_customer_cascade(
    customer_dir: Path, customer_slug: str, customer_name_fallback: str,
) -> SubstationCustomerCascade:
    """Read ``customers/<slug>/customer.toml`` + project the cascade.

    Adds the optional ``[substation_defaults].nerc_cip_default`` field
    introduced by this arc — utility customers with a fleet-wide
    convention surface that value as the bracketed default for the
    NERC CIP prompt. Missing block / missing field → empty string;
    the wizard falls back to "unknown" with the full safety prompt.
    """
    if not customer_slug:
        return SubstationCustomerCascade(name=customer_name_fallback)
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
    sub_defaults = cfg.get("substation_defaults") or {}

    logo_raw = str(branding.get("logo_path") or "").strip()
    if logo_raw:
        logo_path = str(customer_dir / customer_slug / logo_raw)
    else:
        candidate = customer_dir / customer_slug / "logo.png"
        logo_path = str(candidate) if candidate.is_file() else ""

    nerc_default_raw = str(
        sub_defaults.get("nerc_cip_default") or "",
    ).strip()
    if nerc_default_raw and nerc_default_raw not in NERC_CIP_CLASSIFICATIONS:
        # Invalid value in customer.toml — log + ignore. The wizard's
        # validation at prompt time would reject it anyway.
        logger.warning(
            "tnv.wizard.substation: customer.toml carries "
            "[substation_defaults].nerc_cip_default=%r which is not "
            "in %s; ignoring + falling back to the wizard's safety "
            "prompt.", nerc_default_raw, sorted(NERC_CIP_CLASSIFICATIONS),
        )
        nerc_default_raw = ""

    return SubstationCustomerCascade(
        slug=customer_slug,
        name=str(
            identity.get("legal_name") or customer_name_fallback or ""
        ),
        logo_path=logo_path,
        nerc_cip_default=nerc_default_raw,
    )


# ---------------------------------------------------------------------------
# Question flow
# ---------------------------------------------------------------------------


_PROMPT_INTRO = (
    "Substation site-bootstrap wizard — scaffolds a new sites/<id>/\n"
    "directory + writes the canonical substation site.toml. Press\n"
    "Enter to accept the [default in brackets]. Ctrl-C aborts;\n"
    "nothing is written until the final confirm prompt.\n"
    "\n"
    "NOTE: the NERC CIP classification field has NO default —\n"
    "operators must type the four-letter classification verbatim.\n"
)


def _collect_answers(
    *,
    prompt: Callable[[str], str],
    cascade: SubstationCustomerCascade,
    site_name_hint: str,
    bay_id_hint: str,
    voltage_level_kv_hint: float,
    modality_hint: str,
    flight_date_hint: str,
    legacy_fixture: bool,
) -> SubstationAnswers:
    print(_PROMPT_INTRO)

    if cascade.slug:
        print(
            f"Customer profile: {cascade.slug} ({cascade.name})"
        )
        if cascade.nerc_cip_default:
            print(
                f"  Inherited NERC CIP default: "
                f"{cascade.nerc_cip_default!r} (still confirmed "
                "explicitly below)"
            )
    else:
        print(
            "Customer profile: (ad-hoc — no customer.toml)."
        )

    canon = canonical_defaults()

    print()
    print("[site] block")
    site_name = ask_string(
        prompt, "site name (e.g. 'Acme Substation Bay 4')",
        default=site_name_hint,
    )
    if not site_name:
        site_name = site_name_hint
    location = ask_string(prompt, "site location (free-form)")
    crs_local = ask_string(
        prompt, "local CRS (EPSG:#####; blank if unknown)",
    )

    print()
    print("[flight] block")
    flight_date = ask_string(
        prompt, "flight date (YYYY-MM-DD)",
        default=flight_date_hint or today_iso_date(),
    )
    pilot = ask_string(prompt, "pilot name")
    pilot_credential = ask_string(
        prompt,
        "pilot credential (e.g. Part 107 + ITC Level II)",
    )
    aircraft = ask_string(
        prompt, "aircraft / camera (e.g. 'FLIR T-865', 'DJI M30T')",
        default="DJI M30T",
    )

    print()
    print("[substation] block")
    voltage_level_kv = ask_float(
        prompt, "voltage level (kV)",
        default=voltage_level_kv_hint if voltage_level_kv_hint > 0
        else canon.voltage_level_kv,
        min_value=0.1, max_value=2000.0,
    )
    bay_id = ask_string(
        prompt,
        "bay id (e.g. 'Bay 4 / 138kV / Breaker 4-3')",
        default=bay_id_hint,
    )
    if not bay_id:
        bay_id = bay_id_hint
    # ⛔ OFFER ONLY WHAT CAN RUN. This listed all three of
    # `SUBSTATION_MODALITIES`, two of which have no decoder at all — the image
    # reader raises `NotImplementedError` on the first file. The unavailable
    # ones are NAMED rather than hidden, so an operator who came here to fly
    # corona learns why they cannot instead of finding the option missing and
    # assuming a version problem.
    print(UNIMPLEMENTED_MODALITY_NOTE)
    modality = ask_choice(
        prompt, "modality",
        choices=IMPLEMENTED_SUBSTATION_MODALITIES,
        default=modality_hint if modality_hint in IMPLEMENTED_SUBSTATION_MODALITIES
        else MODALITY_DEFAULT,
    )

    # NERC CIP — two-stage prompt per Q1 of PR α's resolution. The
    # full safety text shows above; the input is strict (no
    # Enter-to-accept-default) so operators have to type the
    # four-letter classification verbatim. customer.toml's
    # nerc_cip_default surfaces in the prompt context but is NOT a
    # default the operator can accept silently.
    print()
    print("[substation] block — NERC CIP classification gate")
    print(NERC_CIP_SAFETY_TEXT)
    if cascade.nerc_cip_default:
        print(
            f"\n  customer.toml default: "
            f"{cascade.nerc_cip_default!r} (type explicitly below "
            "to confirm)"
        )
    nerc_cip_classification = ask_exact(
        prompt, "type the NERC CIP classification",
        choices=NERC_CIP_CLASSIFICATIONS,
    )

    print()
    print("[substation.ambient] block — on-site measurements at inspection time")
    air_temp_c = ask_float(
        prompt, "air temperature (C)", default=canon.air_temp_c,
        min_value=-50.0, max_value=60.0,
    )
    rh_percent = ask_float(
        prompt, "relative humidity (%)", default=canon.rh_percent,
        min_value=0.0, max_value=100.0,
    )
    pressure_hpa = ask_float(
        prompt, "atmospheric pressure (hPa)",
        default=canon.pressure_hpa,
        min_value=500.0, max_value=1100.0,
    )
    wind_avg_m_per_s = ask_float(
        prompt, "mean wind speed (m/s)",
        default=canon.wind_avg_m_per_s,
        min_value=0.0, max_value=30.0,
    )
    wind_gust_m_per_s = ask_float(
        prompt, "peak wind gust (m/s; ISO 18434-1 ceiling 5)",
        default=canon.wind_gust_m_per_s,
        min_value=0.0, max_value=50.0,
    )
    solar_irradiance_w_per_m2 = ask_float(
        prompt, "solar irradiance (W/m^2, for ASTM E1934 check)",
        default=canon.solar_irradiance_w_per_m2,
        min_value=0.0, max_value=1400.0,
    )

    print()
    print("[substation.load_context] block — SCADA readings at inspection time")
    load_percent = ask_float(
        prompt, "load percent (% of nameplate; NETA wants >= 30)",
        default=canon.load_percent,
        min_value=0.0, max_value=200.0,
    )
    phase_a_current_a = ask_float(
        prompt, "phase A current (A)",
        default=canon.phase_current_a,
        min_value=0.0, max_value=10000.0,
    )
    phase_b_current_a = ask_float(
        prompt, "phase B current (A)",
        default=canon.phase_current_a,
        min_value=0.0, max_value=10000.0,
    )
    phase_c_current_a = ask_float(
        prompt, "phase C current (A)",
        default=canon.phase_current_a,
        min_value=0.0, max_value=10000.0,
    )
    inspection_load_class = ask_choice(
        prompt, "inspection load class",
        choices=INSPECTION_LOAD_CLASSES,
        default=canon.inspection_load_class,
    )

    print()
    print("[substation.calibration] block")
    sensor_calibration_id = ask_string(
        prompt, "sensor calibration ID",
        default=default_sensor_calibration_id(aircraft, flight_date),
    )
    calibration_date_utc = ask_string(
        prompt,
        "calibration date (ISO 8601, e.g. 2026-04-15T00:00:00Z)",
        default=f"{flight_date[:7]}-01T00:00:00Z"
        if len(flight_date) >= 7 else "",
    )
    camera_model = ask_string(
        prompt, "camera model (defaults to aircraft string)",
        default=aircraft,
    )
    assumed_emissivity_value = ask_float(
        prompt, "assumed emissivity (mission-wide)",
        default=canon.assumed_emissivity_value,
        min_value=0.1, max_value=1.0,
    )

    # Thermal-only sub-fields
    nuc_last_done_utc = ""
    assumed_emissivity_table_id = canon.assumed_emissivity_table_id
    if modality == "thermal_radiometric":
        nuc_last_done_utc = ask_string(
            prompt, "NUC last-done UTC (ISO 8601)",
            default=f"{flight_date}T08:00:00Z" if flight_date else "",
        )
        assumed_emissivity_table_id = ask_string(
            prompt, "assumed emissivity table id",
            default=canon.assumed_emissivity_table_id,
        )

    # Per-modality paths
    print()
    print(f"[substation.{modality}] block — input paths")
    if modality == "uv_corona":
        video_path = ask_string(
            prompt, "video path (relative to site dir)",
            default="raw/uv_corona/inspection.mp4",
        )
        image_paths_str = ""
    else:
        # thermal_radiometric or visual_rgb both want image_paths
        image_paths_str = ask_string(
            prompt,
            "image path(s) — comma-separated, relative to site dir",
            default="raw/thermal/" if modality == "thermal_radiometric"
            else "raw/visual/",
        )
        video_path = ""
    telemetry_path = ask_string(
        prompt, "telemetry path (relative to site dir)",
        default="raw/telemetry/flight_log.csv",
    )

    legacy_fixture_reason = ""
    if legacy_fixture:
        print()
        print("Legacy-fixture posture: site pre-dates a gate")
        legacy_fixture_reason = ask_string(
            prompt, "bypass reason",
            default="substation site pre-dates the pre-flight gate (PR #105)",
        )

    image_paths_tuple: tuple[str, ...] = tuple(
        p.strip() for p in image_paths_str.split(",") if p.strip()
    ) if image_paths_str else ()

    return SubstationAnswers(
        site_name=site_name,
        location=location,
        crs_local=crs_local,
        customer_slug=cascade.slug,
        customer_name=cascade.name,
        customer_logo_path=cascade.logo_path,
        flight_date=flight_date,
        pilot=pilot,
        pilot_credential=pilot_credential,
        aircraft=aircraft,
        voltage_level_kv=voltage_level_kv or canon.voltage_level_kv,
        bay_id=bay_id,
        modality=modality,
        nerc_cip_classification=nerc_cip_classification,
        air_temp_c=air_temp_c or canon.air_temp_c,
        rh_percent=rh_percent or canon.rh_percent,
        pressure_hpa=pressure_hpa or canon.pressure_hpa,
        wind_avg_m_per_s=wind_avg_m_per_s or canon.wind_avg_m_per_s,
        wind_gust_m_per_s=wind_gust_m_per_s or canon.wind_gust_m_per_s,
        solar_irradiance_w_per_m2=(
            solar_irradiance_w_per_m2 or canon.solar_irradiance_w_per_m2
        ),
        load_percent=load_percent or canon.load_percent,
        phase_a_current_a=phase_a_current_a or canon.phase_current_a,
        phase_b_current_a=phase_b_current_a or canon.phase_current_a,
        phase_c_current_a=phase_c_current_a or canon.phase_current_a,
        inspection_load_class=inspection_load_class,
        sensor_calibration_id=sensor_calibration_id,
        calibration_date_utc=calibration_date_utc,
        camera_model=camera_model,
        assumed_emissivity_value=(
            assumed_emissivity_value or canon.assumed_emissivity_value
        ),
        nuc_last_done_utc=nuc_last_done_utc,
        assumed_emissivity_table_id=assumed_emissivity_table_id,
        image_paths=image_paths_tuple,
        video_path=video_path,
        telemetry_path=telemetry_path,
        legacy_fixture=legacy_fixture,
        legacy_fixture_reason=legacy_fixture_reason,
    )


def _confirm_write(
    prompt: Callable[[str], str],
    answers: SubstationAnswers,
    short_id: str,
    location_id: str,
) -> bool:
    print()
    print("About to write:")
    print(f"  sites/{short_id}/site.toml")
    print(f"  location_id   = {location_id!r}")
    print(
        f"  customer      = "
        f"{answers.customer_slug or '(ad-hoc)'} / {answers.customer_name!r}"
    )
    print(f"  flight        = {answers.flight_date} / {answers.aircraft}")
    print(
        f"  substation    = {answers.voltage_level_kv:.0f} kV bay "
        f"{answers.bay_id!r}"
    )
    print(f"  modality      = {answers.modality}")
    print(f"  NERC CIP      = {answers.nerc_cip_classification}")
    if answers.legacy_fixture:
        print(f"  legacy bypass = {answers.legacy_fixture_reason!r}")
    raw = prompt("Write to disk? [Y/n] ").strip().lower()
    return raw in ("", "y", "yes")


def _attach_identity(
    answers: SubstationAnswers, short_id: str, location_id: str,
) -> SubstationAnswers:
    return SubstationAnswers(
        **{
            **answers.__dict__,
            "short_id": short_id,
            "location_id": location_id,
        }
    )


# ---------------------------------------------------------------------------
# TOML projection + directory scaffold
# ---------------------------------------------------------------------------


def _project_to_toml(answers: SubstationAnswers) -> dict:
    """Project the answers into the canonical substation site.toml.

    Mirrors :file:`sites/example-substation-2026-05-22/site.toml`'s
    block ordering exactly so the wizard's output diffs cleanly
    against the canonical reference (modulo per-mission values).
    """
    doc: dict[str, Any] = {}

    doc["site"] = {
        "name": answers.site_name,
        "short_id": answers.short_id,
        "location_id": answers.location_id,
        "capacity_mw": 0,  # not applicable for substations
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
    }

    sub_block: dict[str, Any] = {
        "modality": answers.modality,
        "tenant_id": answers.customer_slug or "_ad_hoc",
        "site_id": answers.short_id,
        "mission_id": derive_mission_id(answers.flight_date),
        "voltage_level_kv": float(answers.voltage_level_kv),
        "bay_id": answers.bay_id,
        "nerc_cip_classification": answers.nerc_cip_classification,
        "ambient": {
            "air_temp_c": float(answers.air_temp_c),
            "rh_percent": float(answers.rh_percent),
            "pressure_hpa": float(answers.pressure_hpa),
            "wind_avg_m_per_s": float(answers.wind_avg_m_per_s),
            "wind_gust_m_per_s": float(answers.wind_gust_m_per_s),
            "solar_irradiance_w_per_m2": float(
                answers.solar_irradiance_w_per_m2,
            ),
        },
        "load_context": {
            "load_percent": float(answers.load_percent),
            "phase_a_current_a": float(answers.phase_a_current_a),
            "phase_b_current_a": float(answers.phase_b_current_a),
            "phase_c_current_a": float(answers.phase_c_current_a),
            "inspection_load_class": answers.inspection_load_class,
        },
        "calibration": {
            "sensor_calibration_id": answers.sensor_calibration_id,
            "calibration_date_utc": answers.calibration_date_utc,
            "camera_model": answers.camera_model,
            "assumed_emissivity_value": float(
                answers.assumed_emissivity_value,
            ),
        },
    }
    if answers.modality == "thermal_radiometric":
        sub_block["calibration"]["nuc_last_done_utc"] = (
            answers.nuc_last_done_utc
        )
        sub_block["calibration"]["assumed_emissivity_table_id"] = (
            answers.assumed_emissivity_table_id
        )

    # Per-modality paths sub-table.
    if answers.modality == "uv_corona":
        sub_block[answers.modality] = {
            "video_path": answers.video_path,
            "telemetry_path": answers.telemetry_path,
        }
    else:
        sub_block[answers.modality] = {
            "image_paths": list(answers.image_paths),
            "telemetry_path": answers.telemetry_path,
        }

    doc["substation"] = sub_block

    if answers.legacy_fixture:
        doc["pre_flight_gate"] = {
            "bypass": True,
            "bypass_reason": answers.legacy_fixture_reason,
        }
    else:
        doc["pre_flight_gate"] = {"checklist_completed": False}

    return doc


def _create_site_directory(site_dir: Path, doc: dict) -> list[str]:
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
# Audit emit
# ---------------------------------------------------------------------------


def _emit_wizard_event(
    site_dir: Path,
    result: SubstationWizardResult,
    audit_emit: Callable[..., None] | None,
) -> None:
    """Best-effort ``operator.wizard_completed`` emit with
    ``wizard_kind="substation"``.

    Mirrors the solar arc's emit shape. ``wizard_kind="substation"``
    is in the preflight arc's reserved-string list — no
    ``KNOWN_EVENT_TYPES`` update required.
    """
    if audit_emit is None:
        return
    try:
        audit_emit(
            site_dir=site_dir,
            tenant_id=result.answers.customer_slug or "_ad_hoc",
            site_id=result.short_id,
            mission_id=derive_mission_id(result.answers.flight_date),
            domain="substation",
            actor="tnv.wizard.substation",
            event_type="operator.wizard_completed",
            severity="info",
            details={
                "wizard_kind": "substation",
                "fields_written": _field_list(result.answers),
                "short_id": result.short_id,
                "location_id": result.location_id,
                "customer_slug": result.answers.customer_slug,
                "modality": result.answers.modality,
                "nerc_cip_classification": (
                    result.answers.nerc_cip_classification
                ),
                "voltage_level_kv": float(
                    result.answers.voltage_level_kv,
                ),
                "legacy_fixture": result.answers.legacy_fixture,
                "subdirs_created": list(result.subdirs_created),
            },
        )
    except Exception:  # pragma: no cover — best-effort
        logger.exception(
            "tnv.wizard.substation: audit emit failed at %s", site_dir,
        )


def _field_list(answers: SubstationAnswers) -> list[str]:
    base = [
        "site.name", "site.short_id", "site.location_id",
        "site.capacity_mw", "site.location", "site.crs_local",
        "customer.slug", "customer.name", "customer.logo_path",
        "flight.date", "flight.pilot", "flight.pilot_credential",
        "flight.aircraft",
        "substation.modality", "substation.tenant_id",
        "substation.site_id", "substation.mission_id",
        "substation.voltage_level_kv", "substation.bay_id",
        "substation.nerc_cip_classification",
        "substation.ambient.air_temp_c",
        "substation.ambient.rh_percent",
        "substation.ambient.pressure_hpa",
        "substation.ambient.wind_avg_m_per_s",
        "substation.ambient.wind_gust_m_per_s",
        "substation.ambient.solar_irradiance_w_per_m2",
        "substation.load_context.load_percent",
        "substation.load_context.phase_a_current_a",
        "substation.load_context.phase_b_current_a",
        "substation.load_context.phase_c_current_a",
        "substation.load_context.inspection_load_class",
        "substation.calibration.sensor_calibration_id",
        "substation.calibration.calibration_date_utc",
        "substation.calibration.camera_model",
        "substation.calibration.assumed_emissivity_value",
    ]
    if answers.modality == "thermal_radiometric":
        base.extend([
            "substation.calibration.nuc_last_done_utc",
            "substation.calibration.assumed_emissivity_table_id",
        ])
    if answers.modality == "uv_corona":
        base.extend([
            f"substation.{answers.modality}.video_path",
            f"substation.{answers.modality}.telemetry_path",
        ])
    else:
        base.extend([
            f"substation.{answers.modality}.image_paths",
            f"substation.{answers.modality}.telemetry_path",
        ])
    if answers.legacy_fixture:
        base.extend(
            ["pre_flight_gate.bypass", "pre_flight_gate.bypass_reason"],
        )
    else:
        base.append("pre_flight_gate.checklist_completed")
    return base


__all__ = [
    "SubstationAnswers",
    "SubstationCustomerCascade",
    "SubstationWizardResult",
    "run_wizard",
]
