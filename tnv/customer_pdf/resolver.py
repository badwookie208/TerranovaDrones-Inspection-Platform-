from __future__ import annotations

"""Coordinate-resolution fallback chain.

Given a :class:`Finding` whose location is unknown (or only loosely
known), walk a four-tier fallback chain to place it against the
orthomosaic in pixel space. The first tier that succeeds wins; the
:class:`ConfidenceTier` it returns is recorded on the finding so the
operator UI can flag low-tier resolutions for manual review.

Tiers (most-precise → least-precise):

1. **Existing coordinates** — a coordinate already on the finding
   (e.g. extracted from a PDF table or supplied by upstream).
   Reprojected into the ortho CRS; rejected when the resulting
   point lies outside the ortho footprint.
2. **Source-image EXIF GPS** — via
   :func:`tnv.customer_pdf.exif_reader.read_exif_gps` on
   ``finding.source_image`` resolved against an ``image_root``
   directory.
3. **Flight-log telemetry** — nearest-neighbour lookup in a
   :class:`tnv.customer_pdf.flight_log.FlightLog` by
   ``finding.timestamp``.
4. **Asset-DB lookup** — site-asset-database centroid for
   ``finding.component_id`` via an injected
   :class:`AssetDB` protocol.

When all four tiers fail the finding stays at
:attr:`ConfidenceTier.UNRESOLVED`; the rendering layer flags it for
operator manual-placement.

Provenance is honored end-to-end — the resolver never modifies
``finding.source``.
"""

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

from tnv.customer_pdf.exif_reader import read_exif_gps
from tnv.customer_pdf.flight_log import FlightLog
from tnv.customer_pdf.schema import (
    ConfidenceTier,
    Coordinates,
    Finding,
)
from tnv.ortho_io import OrthoContext, reproject_coordinates

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Asset-DB protocol
# ---------------------------------------------------------------------------


@runtime_checkable
class AssetDB(Protocol):
    """Anything that can map a component_id to a centroid coordinate.

    Concrete asset DBs (Solis, Trace, in-house CSVs) implement this
    protocol; the resolver depends only on the lookup. Returns
    ``None`` for unknown components.
    """

    def lookup(self, component_id: str) -> Coordinates | None: ...


class DictAssetDB:
    """In-memory asset-DB for tests and small deployments.

    Wraps a ``{component_id: Coordinates}`` dict in the
    :class:`AssetDB` protocol shape.
    """

    def __init__(self, mapping: dict[str, Coordinates]):
        self._mapping = dict(mapping)

    def lookup(self, component_id: str) -> Coordinates | None:
        return self._mapping.get(component_id)


# ---------------------------------------------------------------------------
# Inputs container
# ---------------------------------------------------------------------------


@dataclass
class ResolverInputs:
    """Optional context passed to :func:`resolve_finding`.

    ``ortho`` is required (the resolver has nothing to anchor against
    without it); every other input is optional. Pass only what the
    operator has for this job; tiers without inputs are silently
    skipped.
    """

    ortho: OrthoContext
    image_root: Path | None = None
    flight_log: FlightLog | None = None
    asset_db: AssetDB | None = None


# ---------------------------------------------------------------------------
# Tier implementations — each returns True on success.
# Each tier mutates ``finding.coordinates`` and ``finding.pixel_position``
# and sets ``finding.confidence_tier``; tier ordering is enforced by
# resolve_finding(), not by the tiers themselves.
# ---------------------------------------------------------------------------


def _place_against_ortho(
    finding: Finding,
    coords: Coordinates,
    ortho: OrthoContext,
) -> bool:
    """Common tail: reproject ``coords`` into the ortho CRS, verify it
    falls inside the footprint, and write ``coordinates`` +
    ``pixel_position`` onto the finding. Returns False (and leaves the
    finding unmodified) when the point is outside the ortho."""
    if not ortho.crs:
        return False
    try:
        in_ortho_crs = reproject_coordinates(coords, ortho.crs)
    except Exception as exc:
        logger.warning(
            "resolver: reproject failed for finding %s (%s -> %s): %s",
            finding.finding_id,
            coords.crs,
            ortho.crs,
            exc,
        )
        return False
    if not ortho.contains_xy(in_ortho_crs.x, in_ortho_crs.y):
        return False
    finding.coordinates = in_ortho_crs
    finding.pixel_position = ortho.world_to_pixel(in_ortho_crs.x, in_ortho_crs.y)
    return True


def _resolve_tier_existing(finding: Finding, inputs: ResolverInputs) -> bool:
    """Tier 1: a coordinate already on the finding (extracted from PDF
    table or upstream). Confidence tier defaults to ``STANDARD_GPS_M``
    unless the upstream layer set a more specific tier."""
    if finding.coordinates is None:
        return False
    if not _place_against_ortho(finding, finding.coordinates, inputs.ortho):
        # Outside the ortho footprint — drop the coordinate and let
        # the next tier try (EXIF / flight log may resolve to a
        # different, in-footprint point).
        finding.coordinates = None
        finding.pixel_position = None
        return False
    if finding.confidence_tier in (ConfidenceTier.UNRESOLVED,):
        finding.confidence_tier = ConfidenceTier.STANDARD_GPS_M
    return True


def _resolve_tier_exif(finding: Finding, inputs: ResolverInputs) -> bool:
    """Tier 2: EXIF GPS from ``finding.source_image`` resolved against
    ``inputs.image_root``."""
    if inputs.image_root is None or not finding.source_image:
        return False
    image_path = inputs.image_root / finding.source_image
    coords = read_exif_gps(image_path)
    if coords is None:
        return False
    if not _place_against_ortho(finding, coords, inputs.ortho):
        return False
    finding.confidence_tier = ConfidenceTier.STANDARD_GPS_M
    return True


def _resolve_tier_flight_log(finding: Finding, inputs: ResolverInputs) -> bool:
    """Tier 3: nearest-neighbour telemetry lookup by timestamp."""
    if inputs.flight_log is None or not finding.timestamp:
        return False
    entry = inputs.flight_log.at(finding.timestamp)
    if entry is None:
        return False
    coords = Coordinates(
        x=entry.lon,
        y=entry.lat,
        crs="EPSG:4326",
        elevation_m=entry.elevation_m,
    )
    if not _place_against_ortho(finding, coords, inputs.ortho):
        return False
    finding.confidence_tier = ConfidenceTier.FLIGHT_LOG_M
    return True


def _resolve_tier_asset_db(finding: Finding, inputs: ResolverInputs) -> bool:
    """Tier 4: asset-DB centroid for ``finding.component_id``."""
    if inputs.asset_db is None or not finding.component_id:
        return False
    coords = inputs.asset_db.lookup(finding.component_id)
    if coords is None:
        return False
    if not _place_against_ortho(finding, coords, inputs.ortho):
        return False
    finding.confidence_tier = ConfidenceTier.DB_APPROX
    return True


# ---------------------------------------------------------------------------
# Public fallback-chain entry points
# ---------------------------------------------------------------------------


_TIER_CHAIN = (
    _resolve_tier_existing,
    _resolve_tier_exif,
    _resolve_tier_flight_log,
    _resolve_tier_asset_db,
)


def resolve_finding(finding: Finding, inputs: ResolverInputs) -> ConfidenceTier:
    """Walk the fallback chain on a single finding.

    Mutates the finding in place: on success, sets ``coordinates``
    (in ortho CRS), ``pixel_position``, and ``confidence_tier``.
    Returns the tier that resolved it, or
    :attr:`ConfidenceTier.UNRESOLVED` when nothing did. Never raises.

    The finding's ``source`` is intentionally untouched — the resolver
    does not change provenance under any circumstance.
    """
    source_before = finding.source
    for tier in _TIER_CHAIN:
        try:
            if tier(finding, inputs):
                assert finding.source == source_before, (
                    "resolver violated provenance contract"
                )
                return finding.confidence_tier
        except Exception:  # pragma: no cover — defensive
            logger.exception(
                "resolver: tier %s raised for finding %s — falling through",
                tier.__name__,
                finding.finding_id,
            )
            continue
    finding.confidence_tier = ConfidenceTier.UNRESOLVED
    assert finding.source == source_before
    return ConfidenceTier.UNRESOLVED


def resolve_findings(
    findings: list[Finding], inputs: ResolverInputs
) -> dict[ConfidenceTier, int]:
    """Resolve a batch of findings; returns a tally of how many landed
    in each tier (useful for the operator-facing summary). Same in-
    place mutation contract as :func:`resolve_finding`."""
    counts: dict[ConfidenceTier, int] = {}
    for finding in findings:
        tier = resolve_finding(finding, inputs)
        counts[tier] = counts.get(tier, 0) + 1
    return counts


# ---------------------------------------------------------------------------
# Manual-placement snap (PR #71)
# ---------------------------------------------------------------------------


def snap_manual_finding(finding: Finding, inputs: ResolverInputs) -> bool:
    """Compute and set ``finding.pixel_position`` for a Finding the
    operator has already MANUAL-placed (via the PR #70 map-click
    flow). Differs from :func:`_resolve_tier_existing` in two ways:

    1. The confidence tier is **not** touched — a MANUAL placement
       stays MANUAL even after snapping. The regular Tier-1 path
       upgrades UNRESOLVED → STANDARD_GPS_M; that would be wrong
       for an operator placement.
    2. Coordinates are **not** cleared on out-of-footprint. If the
       operator deliberately placed the pin outside the ortho (e.g.
       because the ortho is a partial mosaic), keep the WGS84 coord
       intact so the deliverable still records the placement; just
       leave ``pixel_position`` unset.

    Returns ``True`` when a pixel position was set, ``False`` when
    the finding lacked coordinates or fell outside the ortho.
    Mutates the finding in place. Never raises.
    """
    if finding.coordinates is None or not inputs.ortho.crs:
        return False
    try:
        in_ortho_crs = reproject_coordinates(finding.coordinates, inputs.ortho.crs)
    except Exception as exc:
        logger.warning(
            "snap_manual_finding: reproject failed for %s (%s -> %s): %s",
            finding.finding_id,
            finding.coordinates.crs,
            inputs.ortho.crs,
            exc,
        )
        return False
    if not inputs.ortho.contains_xy(in_ortho_crs.x, in_ortho_crs.y):
        return False
    finding.coordinates = in_ortho_crs
    finding.pixel_position = inputs.ortho.world_to_pixel(
        in_ortho_crs.x, in_ortho_crs.y
    )
    return True
