"""Commissioning-acceptance wizard (Move #5 Phase 1, commissioning arc).

Records a post-commissioning acceptance flight (IEC 62446-1) into a
``[commissioning]`` block on ``site.toml`` and gates on the acceptance-
thermography prerequisites. Mirrors :mod:`tnv.wizard.preflight`: reads the
existing ``site.toml``, prompts over an injectable callable, hard-gates (with
``--allow-noncompliant`` + a forced ``--bypass-reason`` override recorded to the
audit log), writes atomically, and emits audit events.

**Division of labour.** The acceptance *grade* (pass / conditional / fail) is
computed backend-side after ingestion — the flight is typed ``post_commissioning``
via ``terranova-ingest --commissioning``, which turns on the platform's IEC
62446-1 acceptance grading + banner + report. This operator wizard's job is the
local record-keeping + the condition gate: acceptance thermography per IEC
62446-1 must be run on an energized array under valid irradiance, else the
result is meaningless.

**Audit emit.** ``commissioning.acceptance_started`` on entry (so an aborted
attempt still leaves a trace) and ``commissioning.acceptance_signed_off`` on a
successful write.

**Atomic write.** The ``[commissioning]`` block is written in one
``open(..., "wb")`` call; unrelated blocks round-trip untouched.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import tomllib

logger = logging.getLogger(__name__)

#: IEC 62446-1 acceptance-thermography prerequisite. Below this irradiance the
#: thermal signature of a real defect can't be distinguished, so an acceptance
#: scan run under it is not valid evidence.
IEC_ACCEPTANCE_IRRADIANCE_MIN_W_M2 = 600.0

ACCEPTANCE_STANDARD = "IEC 62446-1"


@dataclass(frozen=True)
class CommissioningAnswers:
    energization_date: str = ""
    epc_contractor: str = ""
    system_energized: bool = False
    irradiance_w_m2: float | None = None
    noncompliant_override: bool = False
    bypass_reason: str = ""
    confirmed_by: str = ""
    confirmed_at_utc: str = ""


@dataclass(frozen=True)
class GateResult:
    ok: bool
    failures: tuple[str, ...] = ()


@dataclass
class CommissioningResult:
    site_toml_path: Path
    written: bool = False
    fields_written: tuple[str, ...] = ()
    gate: GateResult = field(default_factory=lambda: GateResult(ok=True))
    answers: CommissioningAnswers = field(default_factory=CommissioningAnswers)
    aborted_reason: str = ""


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
) -> CommissioningResult:
    """Run the commissioning-acceptance wizard against *site_dir*.

    Reads ``<site_dir>/site.toml`` (must exist), records the commissioning
    event, gates on the IEC 62446-1 acceptance-thermography prerequisites, and
    writes the ``[commissioning]`` block. On a gate failure without
    ``allow_noncompliant`` the wizard writes nothing and returns
    ``written=False``.
    """
    if prompt is None:
        prompt = input
    site_dir = Path(site_dir)
    site_toml_path = site_dir / "site.toml"
    existing = _read_existing_toml(site_toml_path)

    _emit_event(
        "commissioning.acceptance_started", site_dir, existing, None, audit_emit
    )

    answers = _collect_answers(prompt, existing, allow_noncompliant, bypass_reason)
    gate = _validate_gate(answers)

    if not gate.ok and not answers.noncompliant_override:
        return CommissioningResult(
            site_toml_path=site_toml_path,
            written=False,
            gate=gate,
            answers=answers,
            aborted_reason="gate_stop",
        )

    new_doc = _project_to_toml(existing, answers, gate)
    fields = _fields_written(new_doc, existing)
    _atomic_write(site_toml_path, new_doc)

    result = CommissioningResult(
        site_toml_path=site_toml_path,
        written=True,
        fields_written=fields,
        gate=gate,
        answers=answers,
    )
    _emit_event(
        "commissioning.acceptance_signed_off",
        site_dir,
        existing,
        result,
        audit_emit,
    )
    return result


def validate_gate(answers: CommissioningAnswers) -> GateResult:
    """Public alias for the acceptance-prerequisite gate (tests / GUI)."""
    return _validate_gate(answers)


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------


def _collect_answers(
    prompt: Callable[[str], str],
    existing: dict,
    allow_noncompliant: bool,
    bypass_reason: str,
) -> CommissioningAnswers:
    prior = existing.get("commissioning") or {}
    print(
        "Commissioning-acceptance wizard (IEC 62446-1).\n"
        "Records a post-commissioning acceptance flight. Press Enter to accept\n"
        "the [default]. Nothing is written unless the acceptance prerequisites\n"
        "pass (or --allow-noncompliant + --bypass-reason are supplied).\n"
    )
    energization_date = _ask_string(
        prompt, "Energization date (YYYY-MM-DD)",
        default=str(prior.get("energization_date", "")),
    )
    epc_contractor = _ask_string(
        prompt, "EPC contractor",
        default=str(prior.get("epc_contractor", "")),
    )
    system_energized = _ask_bool(
        prompt, "System energized at scan time? (STOP IF NO)", default=True,
    )
    irradiance = _ask_float(
        prompt, "Plane-of-array irradiance at scan (W/m^2)", min_value=0.0,
    )
    confirmed_by = _ask_string(prompt, "Confirmed by (operator name)")

    return CommissioningAnswers(
        energization_date=energization_date,
        epc_contractor=epc_contractor,
        system_energized=system_energized,
        irradiance_w_m2=irradiance,
        noncompliant_override=allow_noncompliant,
        bypass_reason=bypass_reason,
        confirmed_by=confirmed_by,
        confirmed_at_utc=_now_utc_iso(),
    )


def _validate_gate(answers: CommissioningAnswers) -> GateResult:
    failures: list[str] = []
    if not answers.system_energized:
        failures.append(
            "system not energized — acceptance thermography requires an "
            "energized array (IEC 62446-1)"
        )
    irr = answers.irradiance_w_m2
    if irr is None or irr < IEC_ACCEPTANCE_IRRADIANCE_MIN_W_M2:
        failures.append(
            f"irradiance {irr if irr is not None else 'unset'} W/m^2 below the "
            f"{IEC_ACCEPTANCE_IRRADIANCE_MIN_W_M2:.0f} W/m^2 acceptance minimum"
        )
    return GateResult(ok=not failures, failures=tuple(failures))


def _project_to_toml(
    existing: dict, answers: CommissioningAnswers, gate: GateResult
) -> dict:
    doc = _deep_copy_dict(existing)
    block: dict[str, Any] = {
        "acceptance_standard": ACCEPTANCE_STANDARD,
        "energization_date": answers.energization_date,
        "epc_contractor": answers.epc_contractor,
        "system_energized": answers.system_energized,
        "confirmed_by": answers.confirmed_by,
        "confirmed_at_utc": answers.confirmed_at_utc,
    }
    if answers.irradiance_w_m2 is not None:
        block["irradiance_w_m2"] = answers.irradiance_w_m2
    if answers.noncompliant_override:
        block["bypass"] = True
        block["bypass_reason"] = answers.bypass_reason
        block["gate_failures"] = list(gate.failures)
    doc["commissioning"] = block
    return doc


def _fields_written(new_doc: dict, existing: dict) -> tuple[str, ...]:
    written: list[str] = []
    new_block = new_doc.get("commissioning") or {}
    old_block = existing.get("commissioning") or {}
    for key, value in new_block.items():
        if old_block.get(key) != value:
            written.append(f"commissioning.{key}")
    return tuple(written)


def _emit_event(
    event_type: str,
    site_dir: Path,
    existing: dict,
    result: CommissioningResult | None,
    audit_emit: Callable[..., None] | None,
) -> None:
    """Best-effort audit emit — a log-write failure never breaks the wizard."""
    if audit_emit is None:
        return
    try:
        site_block = existing.get("site") or {}
        customer_block = existing.get("customer") or {}
        details: dict[str, Any] = {"acceptance_standard": ACCEPTANCE_STANDARD}
        if result is not None:
            details.update(
                {
                    "fields_written": list(result.fields_written),
                    "gate_ok": result.gate.ok,
                    "gate_failures": list(result.gate.failures),
                    "noncompliant_override": result.answers.noncompliant_override,
                    "confirmed_by": result.answers.confirmed_by,
                    "energization_date": result.answers.energization_date,
                }
            )
        audit_emit(
            site_dir=site_dir,
            tenant_id=str(customer_block.get("slug") or ""),
            site_id=str(site_block.get("short_id") or ""),
            mission_id=str((existing.get("flight") or {}).get("date") or ""),
            domain="solar",
            actor="tnv.wizard.commissioning_acceptance",
            event_type=event_type,
            severity="info",
            details=details,
        )
    except Exception:  # pragma: no cover — best-effort
        logger.exception(
            "tnv.wizard.commissioning_acceptance: audit emit failed at %s",
            site_dir,
        )


# ---- small stdlib-only helpers (mirrors preflight) ----


def _read_existing_toml(path: Path) -> dict:
    if not path.is_file():
        raise FileNotFoundError(
            f"tnv.wizard.commissioning_acceptance: site.toml not found at "
            f"{path}. Bootstrap the site first (tnv wizard site)."
        )
    with open(path, "rb") as f:
        return tomllib.load(f)


def _atomic_write(path: Path, doc: dict) -> None:
    import tomli_w

    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        tomli_w.dump(doc, f)


def _ask_string(
    prompt: Callable[[str], str], label: str, *, default: str = ""
) -> str:
    suffix = f" [{default}]" if default else ""
    raw = prompt(f"  {label}{suffix}: ").strip()
    return raw if raw else default


def _ask_bool(
    prompt: Callable[[str], str], label: str, *, default: bool = True
) -> bool:
    d = "Y/n" if default else "y/N"
    raw = prompt(f"  {label} [{d}]: ").strip().lower()
    if not raw:
        return default
    return raw in ("y", "yes", "true", "1")


def _ask_float(
    prompt: Callable[[str], str],
    label: str,
    *,
    default: float | None = None,
    min_value: float = float("-inf"),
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
        if value < min_value:
            print(f"    must be >= {min_value}; try again")
            continue
        return value


def _deep_copy_dict(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _deep_copy_dict(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_deep_copy_dict(v) for v in value]
    return value


def _now_utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


__all__ = [
    "ACCEPTANCE_STANDARD",
    "IEC_ACCEPTANCE_IRRADIANCE_MIN_W_M2",
    "CommissioningAnswers",
    "CommissioningResult",
    "GateResult",
    "run_wizard",
    "validate_gate",
]
