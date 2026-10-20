"""Shared helpers for the site-bootstrap wizards (solar + substation).

PR α of the operator-wizard substation-arc extracts these from
:mod:`tnv.wizard.site_defaults` + :mod:`tnv.wizard.site` so the
substation wizard at :mod:`tnv.wizard.substation` can reuse them
without runtime dispatch overhead. Solar wizard's existing imports
re-export through ``site_defaults`` so the public surface stays
backward-compatible — see the trailing aliases in that module.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable


# ---------------------------------------------------------------------------
# Identity derivation (shared by solar + substation)
# ---------------------------------------------------------------------------


def slugify(value: str) -> str:
    """Slug-shape a free-form string for short_id / location_id use.

    Lowercases, replaces non-alphanumeric runs with single hyphens,
    strips leading + trailing hyphens. Matches the PowerShell
    ``-replace`` chain at :file:`bin/tnv-new-site.ps1:106`.
    """
    out_chars: list[str] = []
    last_was_sep = True
    for ch in value:
        if ch.isalnum():
            out_chars.append(ch.lower())
            last_was_sep = False
        elif not last_was_sep:
            out_chars.append("-")
            last_was_sep = True
    return "".join(out_chars).strip("-")


def derive_short_id(
    customer_slug: str, site_name: str, flight_date: str,
) -> str:
    """Derive the canonical short_id from the wizard inputs.

    Mirrors :file:`bin/tnv-new-site.ps1`'s slug logic exactly so a
    site bootstrapped via either path lands at the same directory.
    Ad-hoc sites (no customer slug) drop the customer prefix.
    """
    site_slug = slugify(site_name)
    if customer_slug:
        return f"{customer_slug}-{site_slug}-{flight_date}"
    return f"{site_slug}-{flight_date}"


def derive_location_id(customer_slug: str, site_name: str) -> str:
    """Derive the YoY-stable ``location_id`` (no date suffix).

    PR α of the YoY trend arc (#89) introduced ``location_id`` as the
    stable cross-inspection identity field; both wizards write it
    directly at bootstrap so re-flights work by design rather than
    via the trailing-date regex fallback in
    :func:`tnv.site_history.derive_location_id_from_short_id`.
    """
    site_slug = slugify(site_name)
    if customer_slug:
        return f"{customer_slug}-{site_slug}"
    return site_slug


def derive_mission_id(flight_date: str) -> str:
    """Generate a placeholder mission_id for the ``[detect]`` /
    ``[substation]`` block.

    Both wizards write ``<flight-date>-am-01`` to mirror the existing
    convention from
    :file:`sites/acme-energy-bighorn-2-2026-05-15/site.toml` + similar
    fixtures.
    """
    return f"{flight_date}-am-01"


def today_iso_date() -> str:
    """UTC ``YYYY-MM-DD`` for the ``--flight-date`` default."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


# ---------------------------------------------------------------------------
# Prompt helpers (shared by solar + substation)
# ---------------------------------------------------------------------------


def ask_string(
    prompt: Callable[[str], str], label: str, *, default: str = "",
) -> str:
    suffix = f" [{default}]" if default else ""
    raw = prompt(f"  {label}{suffix}: ").strip()
    return raw if raw else default


def ask_float(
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


def ask_choice(
    prompt: Callable[[str], str],
    label: str,
    *,
    choices: tuple[str, ...],
    default: str,
) -> str:
    """Prompt + validate against a fixed set of allowed strings.

    Loops until the operator types a valid choice OR presses Enter
    to accept the default.

    Case-insensitive: ``Y``, ``y``, ``Yes``, ``yes`` all match a
    ``y`` choice. Resolved 2026-06-14 newcomer-onboarding polish
    pass — the slug-confirm path already accepted uppercase
    (``[Y/n/c]``), but the boolean / enum prompts here rejected
    uppercase as "invalid", which was an inconsistency a first-
    time operator would hit immediately. Return value is the
    canonical lowercase form so downstream code stays consistent.
    See :func:`ask_exact` for the strict-input variant used by
    safety-gate fields where verbatim typing is intentional.
    """
    suffix = f" [{default}]"
    pretty = " / ".join(choices)
    lower_choices = tuple(c.lower() for c in choices)
    while True:
        raw = prompt(f"  {label} ({pretty}){suffix}: ").strip()
        if not raw:
            return default
        raw_lower = raw.lower()
        if raw_lower in lower_choices:
            return raw_lower
        print(f"    invalid; pick one of: {pretty}")


def ask_exact(
    prompt: Callable[[str], str],
    label: str,
    *,
    choices: tuple[str, ...],
) -> str:
    """Strict variant of :func:`ask_choice` with **no default**.

    Used for safety-gate fields (e.g. NERC CIP classification) where
    the platform owner's "never silently classify" intent demands
    explicit typed input — accepting a default with Enter would
    violate the substation arc's Q2 resolution. Loops until the
    operator types one of the allowed values verbatim.
    """
    pretty = " / ".join(choices)
    while True:
        raw = prompt(f"  {label} ({pretty}): ").strip()
        if raw in choices:
            return raw
        if not raw:
            print(
                "    this field has no default; type one of the "
                f"allowed values: {pretty}"
            )
            continue
        print(f"    invalid; type one of: {pretty}")


# ---------------------------------------------------------------------------
# Misc helpers
# ---------------------------------------------------------------------------


def coerce_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


#: How many empty answers a REQUIRED prompt takes before it fails loudly
#: instead of spinning (a scripted prompt, a closed stdin) or inventing a
#: value. The module nameplate is the first such prompt (2026-10-20).
REQUIRED_ANSWER_ATTEMPTS = 3
