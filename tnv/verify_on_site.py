"""One rule for the action a BELOW-FLOOR finding prints, everywhere.

A finding whose ΔT does not reach the floor its class is defined from —
an inspector's `bypass_diode` at 7.8 K against the 15 K the class begins
at, or the detector's own call — must not print a work order. #896 fixed
the screening bundle ("Verify on site; if confirmed: <the class's action>");
the full report, the customer portal, the CMMS and SaaS exports and the
punch list all print the anomaly record's own ``recommended_action``, which
``tnv.classify`` sets from the class config and ``tnv.verdicts`` overwrites
on an inspector re-class. This module is the one place both call, so every
surface prints the same words (platform review 2026-10-19, item 5).

The floor is ``delta_t_c_min`` in ``config/iec_thresholds.toml``, read once.
A monitor action ("Monitor; re-inspect next cycle … not a work order") is
left alone: it asks nothing of a crew. The first letter is lower-cased only
when the second is lower too, so "PID-mitigation device" keeps its case.
"""
from __future__ import annotations

import functools
from pathlib import Path
from typing import Optional

VERIFY_ON_SITE = "Verify on site"


@functools.lru_cache(maxsize=None)
def class_delta_t_floor(class_slug: Optional[str]) -> Optional[float]:
    """The ΔT at which ``class_slug`` is defined to begin, or ``None``.
    Cached: the config is static for the life of the process."""
    if not class_slug:
        return None
    try:
        import tomllib

        cfg = tomllib.loads(
            (Path(__file__).resolve().parents[1] / "config" / "iec_thresholds.toml")
            .read_text(encoding="utf-8")
        )
        entry = (cfg.get("anomaly_classes") or {}).get(str(class_slug)) or {}
        floor = entry.get("delta_t_c_min")
        return float(floor) if floor is not None else None
    except Exception:  # pragma: no cover - config unreadable
        return None


def below_floor(class_slug: Optional[str], delta_t_c: Optional[float], *,
                floor: Optional[float] = None) -> bool:
    """True when the ΔT is recorded, the class has a floor, and the ΔT sits
    below it. An unrecorded ΔT or an unknown class is NOT below the floor:
    nothing is known, so nothing is claimed.

    ``floor`` is the class's ``delta_t_c_min`` from the thresholds dict the
    caller already holds; given, the file is not consulted, so a classifier
    or verdict overlay handed one set of thresholds cannot judge the range
    by that set and the wording by another (code review 2026-10-22)."""
    if floor is None:
        floor = class_delta_t_floor(class_slug)
    if delta_t_c is None or floor is None:
        return False
    try:
        return float(delta_t_c) < floor
    except (TypeError, ValueError):
        return False


def verified_action(action: Optional[str], class_slug: Optional[str],
                    delta_t_c: Optional[float], *,
                    floor: Optional[float] = None) -> str:
    """The action to print: the class's own at or above its floor, or
    ``Verify on site; if confirmed: <the class's action>`` below it; a
    monitor action is returned unchanged; no action at all is ``inspect``.
    An action already carrying the wording is returned as it is, so a
    record's action fed back through the rule is not wrapped twice."""
    action = str(action or "inspect")
    if action.startswith(VERIFY_ON_SITE):
        return action
    if (not below_floor(class_slug, delta_t_c, floor=floor)
            or action.lower().startswith("monitor")):
        return action
    head = action[:1].lower() if action[1:2].islower() else action[:1]
    return f"{VERIFY_ON_SITE}; if confirmed: {head}{action[1:]}"
