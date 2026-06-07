"""Cross-site audit-log walker — the wedge of PR α.

``tnv.audit_log.read_events`` is single-site by design; the dashboard
generalises it to fleet-wide. The walker resolves each site's
``[detect].tenant_id`` from ``site.toml`` + applies the tenant-isolation
gate (working-agreement #2) before reading the per-site audit log.

When ``--cross-tenant`` is false (the v1 default), sites whose
``[detect].tenant_id`` doesn't match the supplied ``tenant`` are
skipped silently + counted in the :class:`WalkResult.tenant_mismatch_skipped`
counter so the operator can see the gate in action.

Per the memo's Q2 resolution (operator self-serve, single-tenant by
default), the CLI requires either ``--tenant <slug>`` OR
``--cross-tenant`` explicitly — there is no auto-discovery fallback.
The walker enforces this by taking ``tenant`` as a required argument
when ``cross_tenant=False``; the CLI layer fails fast before calling
the walker.
"""
from __future__ import annotations

import logging
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

from tnv.audit_log import read_events

logger = logging.getLogger(__name__)


@dataclass
class WalkResult:
    """Per-site walk outcome.

    Yielded by :func:`walk_sites` so the caller can aggregate events
    + report the metadata counters at the same time.
    """

    site_dir: Path
    tenant_id: str
    events: list[dict] = field(default_factory=list)


@dataclass
class WalkMetadata:
    """Aggregate counters surfaced in the output's metadata block.

    Distinct from :class:`WalkResult` because :func:`walk_sites` is a
    generator + the caller wants the counters after iteration
    completes. PR δ's meta-audit emit will record these on the
    ``audit_dashboard.query_run`` event payload.
    """

    sites_walked: int = 0
    sites_with_audit_log: int = 0
    tenant_mismatch_skipped: int = 0
    site_toml_missing: int = 0
    site_toml_unreadable: int = 0


def walk_sites(
    repo_root: Path,
    *,
    tenant: str | None,
    cross_tenant: bool,
    metadata: WalkMetadata | None = None,
) -> Iterator[WalkResult]:
    """Walk ``<repo_root>/sites/*/`` yielding one :class:`WalkResult` per
    site whose audit log passes the tenant-isolation gate.

    Parameters
    ----------
    repo_root:
        Repository root containing the ``sites/`` directory. Must be a
        real directory; missing ``sites/`` yields nothing + does not raise.
    tenant:
        Tenant slug to match against each site's
        ``[detect].tenant_id``. Required when ``cross_tenant`` is False;
        ignored when ``cross_tenant`` is True.
    cross_tenant:
        When True, every site is walked regardless of tenant. The CLI
        layer enforces that ``--operator <slug>`` is required with
        ``--cross-tenant`` so the (PR δ) meta-audit can attribute the
        query — that's not the walker's job.
    metadata:
        Optional :class:`WalkMetadata` instance the walker mutates in
        place with the aggregate counters. The caller passes one if it
        wants the post-walk counters; ``None`` skips the bookkeeping.

    Yields
    ------
    WalkResult
        One per site that passed the gate + had a readable audit log
        (audit logs containing 0 events still yield with
        ``events=[]`` so the caller can distinguish "site touched the
        log infrastructure but has no events" from "no audit log on
        file").
    """
    if not cross_tenant and not tenant:
        raise ValueError(
            "walk_sites: tenant is required when cross_tenant is False. "
            "The CLI layer should have caught this; this guard is "
            "defence-in-depth."
        )

    if metadata is None:
        metadata = WalkMetadata()

    sites_dir = Path(repo_root) / "sites"
    if not sites_dir.is_dir():
        return

    for site_dir in sorted(sites_dir.iterdir()):
        if not site_dir.is_dir():
            continue
        metadata.sites_walked += 1

        site_tenant_id = _resolve_site_tenant_id(site_dir, metadata)
        if not cross_tenant and site_tenant_id != tenant:
            metadata.tenant_mismatch_skipped += 1
            continue

        audit_log_path = site_dir / "analysis" / "audit_log.jsonl"
        if not audit_log_path.exists():
            continue
        metadata.sites_with_audit_log += 1

        events = read_events(site_dir)
        yield WalkResult(
            site_dir=site_dir,
            tenant_id=site_tenant_id,
            events=events,
        )


def _resolve_site_tenant_id(site_dir: Path, metadata: WalkMetadata) -> str:
    """Read ``[detect].tenant_id`` from ``<site_dir>/site.toml``.

    Best-effort: missing ``site.toml`` or missing ``[detect].tenant_id``
    surfaces as the sentinel ``"__unknown__"`` so cross-tenant queries
    still surface the site (the caller can spot the gap) while
    single-tenant queries skip it (the gate fails on the sentinel).
    """
    site_toml = site_dir / "site.toml"
    if not site_toml.is_file():
        metadata.site_toml_missing += 1
        return "__unknown__"

    try:
        with open(site_toml, "rb") as f:
            cfg = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        metadata.site_toml_unreadable += 1
        logger.warning(
            "audit_dashboard.walker: could not parse %s: %s",
            site_toml, exc,
        )
        return "__unknown__"

    detect_block = cfg.get("detect")
    if not isinstance(detect_block, dict):
        return "__unknown__"
    tenant_id = detect_block.get("tenant_id")
    if not isinstance(tenant_id, str) or not tenant_id.strip():
        return "__unknown__"
    return tenant_id
