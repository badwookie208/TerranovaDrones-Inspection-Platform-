"""Stable site identity + multi-run indexing.

PR α of the YoY trend arc scoped in
`docs/scoping/yoy-trend-arc-2026-06-05.md`. The platform's existing
``[site].short_id`` convention embeds the inspection date
(``acme-permian-block-a-2026-09-22``), so two inspections of the
same physical site get two unrelated ``short_id`` values. This
module introduces a separate ``[site].location_id`` field — a
kebab-case slug without a date suffix that persists across
inspections — and provides an indexer that groups runs by
location.

Per the memo's resolved Q1 (Option A), ``location_id`` is the
canonical site identity going forward. Backward-compat for sites
created before this PR is via :func:`derive_location_id_from_short_id`
which strips a trailing ``-YYYY-MM-DD`` from the ``short_id``
when the field is absent.

PR β / γ / δ of the arc consume this module: β computes the
YoY deltas across runs, γ tags repeat anomalies, δ renders the
trend panel in the report PDF + customer portal.
"""
from __future__ import annotations

import logging
import re
import tomllib
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Iterable

logger = logging.getLogger(__name__)

# Trailing ``-YYYY-MM-DD`` pattern used by :func:`derive_location_id_from
# _short_id` when ``[site].location_id`` is absent (pre-arc sites). The
# anchor ``$`` and the explicit four-digit year guard against false matches
# on slugs that happen to contain hyphen-separated numerics elsewhere.
_TRAILING_DATE_RE = re.compile(r"-(\d{4})-(\d{2})-(\d{2})$")


@dataclass(frozen=True)
class SiteRun:
    """One inspection of a physical site.

    Distinct from the site itself — a single ``location_id`` may have
    multiple :class:`SiteRun` entries, one per inspection date.

    Attributes
    ----------
    location_id
        Stable identity for the physical site; persists across
        inspections. Kebab-case slug without date suffix.
    short_id
        Per-inspection identifier (typically ``<location_id>-<date>``).
        Maps to the ``sites/<short_id>/`` directory on disk.
    site_dir
        Absolute path to the per-inspection directory.
    flight_date
        UTC date the inspection flew. Read from
        ``[flight].date`` in ``site.toml``.
    customer_slug
        Customer the site belongs to. Read from
        ``[customer].slug`` in ``site.toml`` when present.
    site_name
        Human-readable site name (``[site].name``); display-only.
    """

    location_id: str
    short_id: str
    site_dir: Path
    flight_date: date | None
    customer_slug: str
    site_name: str


def derive_location_id_from_short_id(short_id: str) -> str:
    """Strip a trailing ``-YYYY-MM-DD`` from a ``short_id`` to derive a
    location identity.

    Backward-compat for sites created before this PR (when ``[site]
    .location_id`` was absent). Pre-arc convention was
    ``<location>-<inspection-date>`` so trimming the date suffix
    recovers the implicit location.

    Returns the input unchanged when no date suffix is present —
    operator may have used a short_id without a date, in which case
    the short_id itself IS the location identity.

    Pure function; no IO.
    """
    return _TRAILING_DATE_RE.sub("", short_id)


def location_id_from_site_toml(
    site_toml_path: Path, *, short_id: str | None = None
) -> str | None:
    """Return the ``[site].location_id`` from a site.toml, or derive it.

    Reads the file and returns ``[site].location_id`` when present.
    When absent, falls back to :func:`derive_location_id_from_short_id`
    applied to ``[site].short_id`` (or the ``short_id`` keyword
    override, useful when the caller already has it loaded).

    Returns ``None`` when:
    * the file doesn't exist
    * the file is not parseable TOML
    * ``[site]`` is missing entirely
    * ``[site].location_id`` is absent AND no ``short_id`` is available
      (neither as a kwarg nor in the file's ``[site]`` block)

    Never raises — best-effort posture matches PR γ-of-camera-cal's
    :func:`tnv.exif_nuc.read_nuc_last_done_utc` lineage.
    """
    try:
        with open(site_toml_path, "rb") as f:
            data = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        logger.debug(
            "site_history: could not read %s: %s", site_toml_path, exc
        )
        return None
    site = data.get("site") if isinstance(data.get("site"), dict) else None
    if site is None:
        return None
    explicit = site.get("location_id")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()
    short = short_id or site.get("short_id")
    if not isinstance(short, str) or not short.strip():
        return None
    return derive_location_id_from_short_id(short.strip())


def list_runs_for_location(
    repo_root: Path,
    location_id: str,
    *,
    audit_site_dir: Path | None = None,
) -> list[SiteRun]:
    """Return every :class:`SiteRun` that resolves to *location_id*.

    Walks ``<repo_root>/sites/*/site.toml`` and groups by
    ``location_id``. Returns runs sorted by ``flight_date`` ascending
    (oldest first). Runs whose flight_date can't be parsed sort to
    the end with a ``None`` date.

    ``audit_site_dir`` — when set, emits a ``site.run_indexed`` audit
    event to that site's audit log recording the indexer call (which
    location was queried, how many runs were found, the short_id list
    of returned runs). Pass the current inspection's ``site_dir`` so
    the trail lands in the right audit log when YoY trend computation
    fires from PR β onward. ``None`` (default) skips the audit emit
    — useful for ad-hoc indexer queries from CLI tools that don't
    have a single site context.
    """
    sites_dir = Path(repo_root) / "sites"
    if not sites_dir.is_dir():
        return []

    matches: list[SiteRun] = []
    for site_dir in sites_dir.iterdir():
        if not site_dir.is_dir():
            continue
        site_toml = site_dir / "site.toml"
        if not site_toml.is_file():
            continue
        resolved = location_id_from_site_toml(site_toml)
        if resolved != location_id:
            continue
        run = _build_site_run(site_dir, site_toml, location_id)
        if run is not None:
            matches.append(run)

    matches.sort(
        key=lambda r: (r.flight_date is None, r.flight_date or date.min)
    )

    if audit_site_dir is not None:
        _emit_run_indexed(
            audit_site_dir=audit_site_dir,
            location_id=location_id,
            runs=matches,
        )

    return matches


def _build_site_run(
    site_dir: Path, site_toml: Path, location_id: str
) -> SiteRun | None:
    """Construct a :class:`SiteRun` from a site.toml.

    Returns ``None`` if the file can't be read or doesn't carry a
    usable ``[site].short_id``. Never raises.
    """
    try:
        with open(site_toml, "rb") as f:
            data = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        logger.debug("site_history: could not read %s: %s", site_toml, exc)
        return None
    site = data.get("site") if isinstance(data.get("site"), dict) else {}
    short_id = site.get("short_id")
    if not isinstance(short_id, str) or not short_id.strip():
        return None
    return SiteRun(
        location_id=location_id,
        short_id=short_id.strip(),
        site_dir=site_dir.resolve(),
        flight_date=_parse_flight_date(data),
        customer_slug=_str_or_empty(data.get("customer"), "slug"),
        site_name=_str_or_empty(site, "name"),
    )


def _parse_flight_date(data: dict) -> date | None:
    """Read ``[flight].date`` from a site.toml data dict; ``None`` when
    absent or unparseable. Accepts TOML date literals + ISO strings."""
    flight = data.get("flight")
    if not isinstance(flight, dict):
        return None
    raw = flight.get("date")
    if isinstance(raw, date) and not isinstance(raw, datetime):
        return raw
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, str):
        try:
            return date.fromisoformat(raw.strip())
        except ValueError:
            return None
    return None


def _str_or_empty(parent: object, key: str) -> str:
    if not isinstance(parent, dict):
        return ""
    value = parent.get(key)
    return value.strip() if isinstance(value, str) else ""


def _emit_run_indexed(
    *,
    audit_site_dir: Path,
    location_id: str,
    runs: Iterable[SiteRun],
) -> None:
    """Best-effort audit emit for ``site.run_indexed``. Never raises.

    Lazy-imports :func:`tnv.audit_log.emit` to keep this module
    importable from a thin worker without the audit-log dep loaded —
    matches the lineage of PR γ-of-camera-cal's `_read_tags` /
    `tnv.exif_nuc._read_tags` swap-point pattern.
    """
    try:
        from tnv.audit_log import emit as _audit_emit
    except ImportError:  # pragma: no cover — audit_log is in-repo
        logger.debug("site_history: tnv.audit_log not importable")
        return
    runs_list = list(runs)
    try:
        _audit_emit(
            site_dir=audit_site_dir,
            tenant_id=(runs_list[0].customer_slug if runs_list else ""),
            site_id=location_id,
            mission_id="",
            domain="platform",
            actor="tnv.site_history.list_runs_for_location",
            event_type="site.run_indexed",
            severity="info",
            details={
                "location_id": location_id,
                "run_count": len(runs_list),
                "short_ids": [r.short_id for r in runs_list],
            },
        )
    except Exception:  # pragma: no cover — best-effort contract
        logger.exception(
            "site_history: site.run_indexed emit failed for %s", location_id
        )
