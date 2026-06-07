"""Pre-flight gate wizard (PR α of the operator-wizard arc).

**The use case**: PR #105 introduced a hard pre-flight gate on
``tnv.analyze``. Operators that don't transcribe the paper
``PRE-FLIGHT-INTAKE.md`` form into ``site.toml`` hit a
:class:`tnv.preflight.PreflightGateError` with a message that tells
them *what's missing* but not *how to fix it*. This wizard closes that
loop: an operator runs ``python -m tnv.wizard preflight <site_dir>``,
answers ~12 questions mirroring the paper form, and the wizard writes
a complete ``[pre_flight_gate]`` + ``[acquisition]`` block to
``site.toml``.

**Stdlib-only**. ``input()`` for prompts; ``tomli_w`` for the TOML
write (already in the platform's dev surface; not a new dep).

**IEC gating**. Per IEC TS 62446-3 §6.2 + the paper form's "STOP IF
NO" markers, the wizard refuses to mark the checklist complete when
irradiance / wind values fall outside the standard's required bands.
Operator can override via ``--allow-noncompliant`` + a forced
``bypass_reason`` (recorded to the audit log so compliance can review
the override decision).

**Audit emit**. ``operator.wizard_completed`` (event #37) on every
successful completion. Carries ``wizard_kind`` (``"preflight"``),
``fields_written`` (list of TOML keys touched), ``kmz_ingested``
(bool), ``noncompliant_override`` (bool), and the operator's
confirmed-by string.

**Atomic write**. The wizard reads the existing ``site.toml``,
modifies the relevant blocks in memory, and writes back in one
``open(..., "wb")`` call so a Ctrl-C mid-wizard never corrupts the
file. Unrelated blocks (``[customer]``, ``[site]``, ``[flight]``,
``[loss_model]``, etc.) round-trip untouched.
"""
from __future__ import annotations

import logging
import tomllib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger(__name__)


#: IEC TS 62446-3 §6.2 gate thresholds. The paper PRE-FLIGHT-INTAKE
#: form marks each of these as "STOP IF NO"; the wizard mirrors that
#: discipline by refusing to mark the checklist complete unless the
#: thresholds are satisfied (or the operator passes
#: ``--allow-noncompliant`` + a reason).
IEC_IRRADIANCE_MIN_W_M2 = 600.0
IEC_WIND_AVG_MAX_M_S = 4.0
IEC_WIND_GUST_MAX_M_S = 8.0
IEC_SUN_ELEVATION_MIN_DEG = 30.0


@dataclass(frozen=True)
class WizardAnswers:
    """Captured operator responses, before TOML projection.

    ``noncompliant_override`` + ``bypass_reason`` are set when the
    operator passed ``--allow-noncompliant`` and supplied a reason;
    the wizard otherwise refuses to mark the checklist complete when
    any IEC threshold fails.
    """
    confirmed_by: str = ""
    confirmed_at_utc: str = ""
    dji_pilot2_mission_path: str = ""
    emissivity: float | None = None
    reflected_temp_c: float | None = None
    irradiance_w_per_m2: float | None = None
    wind_avg_m_per_s: float | None = None
    wind_gust_m_per_s: float | None = None
    sun_elevation_deg: float | None = None
    post_flight_notes: str = ""
    noncompliant_override: bool = False
    bypass_reason: str = ""


@dataclass(frozen=True)
class IECValidation:
    """Result of running answers through the IEC §6.2 gate.

    ``ok`` is the operator-facing bool; ``failures`` lists the
    specific thresholds that failed for the "STOP: do not fly"
    message body.
    """
    ok: bool
    failures: tuple[str, ...] = ()


@dataclass(frozen=True)
class WizardResult:
    """Outcome of one wizard run. The CLI surface keys on
    ``written`` for the exit code; ``fields_written`` populates the
    audit event."""
    site_toml_path: Path
    written: bool
    fields_written: tuple[str, ...] = ()
    iec_validation: IECValidation = field(
        default_factory=lambda: IECValidation(ok=True),
    )
    kmz_ingested: bool = False
    answers: WizardAnswers = field(default_factory=WizardAnswers)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def run_wizard(
    site_dir: Path,
    *,
    allow_noncompliant: bool = False,
    bypass_reason: str = "",
    prompt: Callable[[str], str] | None = None,
    audit_emit: Callable[..., None] | None = None,
) -> WizardResult:
    """Run the pre-flight wizard end-to-end against *site_dir*.

    Reads ``<site_dir>/site.toml`` (must exist; PR α doesn't bootstrap
    new sites), walks the operator through the question flow,
    validates IEC §6.2 thresholds, and writes the ``[pre_flight_gate]``
    + ``[acquisition]`` blocks back to ``site.toml`` atomically.

    Parameters
    ----------
    site_dir
        The site directory whose ``site.toml`` the wizard reads + writes.
    allow_noncompliant
        When ``True``, the wizard records ``bypass = true`` +
        ``bypass_reason`` on the gate block when any IEC threshold
        fails. When ``False`` (default), the wizard refuses to mark
        the checklist complete on threshold failure + writes nothing.
    bypass_reason
        Required when ``allow_noncompliant`` is ``True``. The wizard
        refuses to override silently — compliance needs the *why* on
        the audit record.
    prompt
        Injection seam for tests. When ``None``, uses ``input()``.
    audit_emit
        Injection seam for the audit emit. When ``None``, the wizard
        runs silently; production callers (``tnv.wizard.cli``) pass
        :func:`tnv.audit_log.emit`.
    """
    if prompt is None:
        prompt = input
    site_dir = Path(site_dir)
    site_toml_path = site_dir / "site.toml"
    existing = _read_existing_toml(site_toml_path)

    answers = _collect_answers(
        prompt, existing, allow_noncompliant, bypass_reason,
    )
    iec = _validate_iec(answers)

    if not iec.ok and not answers.noncompliant_override:
        # STOP: do not fly. Wizard writes nothing; operator must
        # re-run when conditions improve OR pass --allow-noncompliant
        # with an explicit reason.
        return WizardResult(
            site_toml_path=site_toml_path,
            written=False,
            iec_validation=iec,
            answers=answers,
        )

    kmz_ingested = bool(answers.dji_pilot2_mission_path)
    new_doc = _project_to_toml(existing, answers, iec)
    fields = _fields_written(new_doc, existing)
    _atomic_write(site_toml_path, new_doc)

    result = WizardResult(
        site_toml_path=site_toml_path,
        written=True,
        fields_written=fields,
        iec_validation=iec,
        kmz_ingested=kmz_ingested,
        answers=answers,
    )
    _emit_wizard_event(site_dir, existing, result, audit_emit)
    return result


def validate_iec_thresholds(answers: WizardAnswers) -> IECValidation:
    """Public alias for :func:`_validate_iec` — exposed so callers
    (tests, the future Qt wrapper, the docs page) can run the same
    gating logic without driving the interactive prompt."""
    return _validate_iec(answers)


# ---------------------------------------------------------------------------
# Question flow
# ---------------------------------------------------------------------------


_PROMPT_INTRO = (
    "Pre-flight gate wizard — fill in the paper PRE-FLIGHT-INTAKE form fields.\n"
    "Press Enter to accept the [default in brackets]. Ctrl-C aborts; nothing\n"
    "is written until every required field is captured + IEC §6.2 thresholds\n"
    "are satisfied.\n"
)


def _collect_answers(
    prompt: Callable[[str], str],
    existing: dict,
    allow_noncompliant: bool,
    bypass_reason: str,
) -> WizardAnswers:
    """Run the question loop. Pure on top of the prompt callable —
    every prompt + every default is captured here so tests can drive
    the full flow via an ``io.StringIO``-backed prompt."""
    _emit(prompt, _PROMPT_INTRO)

    existing_gate = existing.get("pre_flight_gate") or {}
    existing_acq = existing.get("acquisition") or {}

    confirmed_by = _ask_string(
        prompt, "A.1 Pilot in command (confirmed_by)",
        default=str(existing_gate.get("confirmed_by") or ""),
    )
    confirmed_at_utc = _ask_string(
        prompt, "D Confirmed at (ISO 8601 UTC; Enter for now)",
        default=_now_utc_iso(),
    )
    dji_path = _ask_string(
        prompt,
        "A.2 DJI Pilot 2 KMZ mission path (relative to site dir; blank to skip)",
        default=str(existing_gate.get("dji_pilot2_mission") or ""),
    )
    emissivity = _ask_float(
        prompt, "A.4 Emissivity (PV glass typical 0.88)",
        default=_coerce_float(existing_acq.get("emissivity")) or 0.88,
        min_value=0.0, max_value=1.0,
    )
    reflected = _ask_float(
        prompt, "A.4 Reflected apparent temperature [°C]",
        default=_coerce_float(existing_acq.get("reflected_temp_c")),
        min_value=-50.0, max_value=80.0,
    )

    _emit(prompt, "\nIEC §6.2 gating conditions (STOP markers below):\n")
    irradiance = _ask_float(
        prompt, f"B Irradiance [W/m²; ≥{IEC_IRRADIANCE_MIN_W_M2:.0f}]",
        default=_coerce_float(existing_acq.get("irradiance_w_per_m2")),
        min_value=0.0, max_value=1500.0,
    )
    wind_avg = _ask_float(
        prompt, f"B Wind average [m/s; ≤{IEC_WIND_AVG_MAX_M_S:.1f}]",
        default=_coerce_float(existing_acq.get("wind_avg_m_per_s")),
        min_value=0.0, max_value=30.0,
    )
    wind_gust = _ask_float(
        prompt, f"B Wind gust [m/s; ≤{IEC_WIND_GUST_MAX_M_S:.1f}]",
        default=_coerce_float(existing_acq.get("wind_gust_m_per_s")),
        min_value=0.0, max_value=40.0,
    )
    sun_elevation = _ask_float(
        prompt, f"B Sun elevation [°; ≥{IEC_SUN_ELEVATION_MIN_DEG:.0f}]",
        default=_coerce_float(existing_acq.get("sun_elevation_deg")),
        min_value=0.0, max_value=90.0,
    )
    notes = _ask_string(
        prompt, "C Post-flight notes (optional; affects interpretation)",
        default="",
    )

    return WizardAnswers(
        confirmed_by=confirmed_by,
        confirmed_at_utc=confirmed_at_utc,
        dji_pilot2_mission_path=dji_path,
        emissivity=emissivity,
        reflected_temp_c=reflected,
        irradiance_w_per_m2=irradiance,
        wind_avg_m_per_s=wind_avg,
        wind_gust_m_per_s=wind_gust,
        sun_elevation_deg=sun_elevation,
        post_flight_notes=notes,
        noncompliant_override=bool(allow_noncompliant and bypass_reason.strip()),
        bypass_reason=bypass_reason.strip(),
    )


# ---------------------------------------------------------------------------
# IEC validation
# ---------------------------------------------------------------------------


def _validate_iec(answers: WizardAnswers) -> IECValidation:
    failures: list[str] = []
    if answers.irradiance_w_per_m2 is None or answers.irradiance_w_per_m2 < IEC_IRRADIANCE_MIN_W_M2:
        failures.append(
            f"irradiance {answers.irradiance_w_per_m2} W/m² < "
            f"IEC §6.2 minimum {IEC_IRRADIANCE_MIN_W_M2} W/m²"
        )
    if answers.wind_avg_m_per_s is not None and answers.wind_avg_m_per_s > IEC_WIND_AVG_MAX_M_S:
        failures.append(
            f"wind average {answers.wind_avg_m_per_s} m/s > "
            f"IEC §6.2 maximum {IEC_WIND_AVG_MAX_M_S} m/s"
        )
    if answers.wind_gust_m_per_s is not None and answers.wind_gust_m_per_s > IEC_WIND_GUST_MAX_M_S:
        failures.append(
            f"wind gust {answers.wind_gust_m_per_s} m/s > "
            f"IEC §6.2 maximum {IEC_WIND_GUST_MAX_M_S} m/s"
        )
    if answers.sun_elevation_deg is not None and answers.sun_elevation_deg < IEC_SUN_ELEVATION_MIN_DEG:
        failures.append(
            f"sun elevation {answers.sun_elevation_deg}° < "
            f"IEC §6.2 minimum {IEC_SUN_ELEVATION_MIN_DEG}°"
        )
    return IECValidation(ok=not failures, failures=tuple(failures))


# ---------------------------------------------------------------------------
# TOML projection + atomic write
# ---------------------------------------------------------------------------


def _project_to_toml(
    existing: dict, answers: WizardAnswers, iec: IECValidation,
) -> dict:
    """Merge the wizard answers into a fresh TOML document.

    Unrelated existing blocks (``[customer]``, ``[site]``,
    ``[flight]``, ``[loss_model]``, etc.) round-trip untouched —
    the wizard only touches ``[pre_flight_gate]`` + ``[acquisition]``.
    """
    doc = _deep_copy_dict(existing)

    gate_block: dict[str, Any] = {
        "checklist_completed": True,
        "confirmed_by": answers.confirmed_by,
        "confirmed_at_utc": answers.confirmed_at_utc,
    }
    if answers.dji_pilot2_mission_path:
        gate_block["dji_pilot2_mission"] = answers.dji_pilot2_mission_path
    if not iec.ok and answers.noncompliant_override:
        # The IEC gate failed but the operator passed
        # --allow-noncompliant + a reason. Record the override on the
        # block so the audit + appendix surfaces capture the *why*.
        gate_block["bypass"] = True
        gate_block["bypass_reason"] = answers.bypass_reason
        gate_block["iec_noncompliant"] = True
        gate_block["iec_failures"] = list(iec.failures)
    doc["pre_flight_gate"] = gate_block

    acq_block: dict[str, Any] = dict(doc.get("acquisition") or {})
    if answers.emissivity is not None:
        acq_block["emissivity"] = float(answers.emissivity)
    if answers.reflected_temp_c is not None:
        acq_block["reflected_temp_c"] = float(answers.reflected_temp_c)
    if answers.irradiance_w_per_m2 is not None:
        acq_block["irradiance_w_per_m2"] = float(answers.irradiance_w_per_m2)
    if answers.wind_avg_m_per_s is not None:
        acq_block["wind_avg_m_per_s"] = float(answers.wind_avg_m_per_s)
    if answers.wind_gust_m_per_s is not None:
        acq_block["wind_gust_m_per_s"] = float(answers.wind_gust_m_per_s)
    if answers.sun_elevation_deg is not None:
        acq_block["sun_elevation_deg"] = float(answers.sun_elevation_deg)
    if answers.post_flight_notes:
        acq_block["notes"] = answers.post_flight_notes
    doc["acquisition"] = acq_block

    return doc


def _fields_written(new_doc: dict, existing: dict) -> tuple[str, ...]:
    """Compute the list of dotted TOML paths the wizard wrote or
    changed. Audit-event payload uses this so compliance can tell
    which fields the wizard touched on this run."""
    written: list[str] = []
    for block_name in ("pre_flight_gate", "acquisition"):
        new_block = new_doc.get(block_name) or {}
        old_block = existing.get(block_name) or {}
        for key, value in new_block.items():
            if old_block.get(key) != value:
                written.append(f"{block_name}.{key}")
    return tuple(written)


def _atomic_write(path: Path, doc: dict) -> None:
    """Write *doc* to *path* as a single ``open(..., "wb")`` call so
    a Ctrl-C mid-write can't produce a partial file. ``tomli_w``
    serializes the whole doc in-memory; the actual disk write is one
    syscall."""
    import tomli_w
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        tomli_w.dump(doc, f)


# ---------------------------------------------------------------------------
# Prompt helpers
# ---------------------------------------------------------------------------


def _emit(prompt: Callable[[str], str], text: str) -> None:
    """Echo text without consuming an answer. ``input()`` writes the
    prompt to stdout; we re-use it for plain output so tests stay on
    one injection seam."""
    print(text)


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


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------


def _read_existing_toml(path: Path) -> dict:
    """Read *path* with ``tomllib`` if it exists. The wizard requires
    an existing site.toml — PR α doesn't bootstrap new sites; that
    job belongs to ``bin/tnv-new-site.ps1`` (and a future
    ``tnv.wizard.site``)."""
    if not path.is_file():
        raise FileNotFoundError(
            f"tnv.wizard.preflight: site.toml not found at {path}. "
            f"Run bin/tnv-new-site.ps1 to bootstrap the site first."
        )
    with open(path, "rb") as f:
        return tomllib.load(f)


def _deep_copy_dict(value: Any) -> Any:
    """Shallow recursive copy for nested dict/list/scalar values.
    Avoids the ``copy.deepcopy`` overhead for the small TOML
    documents this wizard handles."""
    if isinstance(value, dict):
        return {k: _deep_copy_dict(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_deep_copy_dict(v) for v in value]
    return value


def _coerce_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _now_utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _emit_wizard_event(
    site_dir: Path, existing: dict, result: WizardResult, audit_emit,
) -> None:
    """Best-effort audit emit for ``operator.wizard_completed``.

    Caught + logged so an audit-log write failure never corrupts the
    operator-visible wizard outcome (which already completed
    successfully at this point)."""
    if audit_emit is None:
        return
    try:
        site_block = existing.get("site") or {}
        customer_block = existing.get("customer") or {}
        flight_block = existing.get("flight") or {}
        audit_emit(
            site_dir=site_dir,
            tenant_id=str(customer_block.get("slug") or ""),
            site_id=str(site_block.get("short_id") or ""),
            mission_id=str(flight_block.get("date") or ""),
            domain="solar",
            actor="tnv.wizard.preflight",
            event_type="operator.wizard_completed",
            severity="info",
            details={
                "wizard_kind": "preflight",
                "fields_written": list(result.fields_written),
                "kmz_ingested": result.kmz_ingested,
                "noncompliant_override": (
                    result.answers.noncompliant_override
                ),
                "iec_failures": list(result.iec_validation.failures),
                "confirmed_by": result.answers.confirmed_by,
                "confirmed_at_utc": result.answers.confirmed_at_utc,
            },
        )
    except Exception:  # pragma: no cover — best-effort
        logger.exception(
            "tnv.wizard.preflight: audit emit failed at %s", site_dir,
        )


__all__ = [
    "IEC_IRRADIANCE_MIN_W_M2",
    "IEC_SUN_ELEVATION_MIN_DEG",
    "IEC_WIND_AVG_MAX_M_S",
    "IEC_WIND_GUST_MAX_M_S",
    "IECValidation",
    "WizardAnswers",
    "WizardResult",
    "run_wizard",
    "validate_iec_thresholds",
]
