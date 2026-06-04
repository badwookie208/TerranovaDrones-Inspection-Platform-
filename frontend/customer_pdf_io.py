from __future__ import annotations

"""Pure-Python persistence + projection helpers for the customer-PDF
review UI (PR E of the customer_pdf arc).

Streamlit-free on purpose — the helpers are unit-testable against
``tmp_path`` without spinning a Streamlit AppTest. The Streamlit-
specific glue lives in :mod:`frontend.customer_pdf_review`.

Layout under a site directory
-----------------------------

::

    sites/<short_id>/customer_pdf/
        uploads/                  ← raw customer PDFs the operator drops
            customer-report.pdf
            ...
        extracted.json            ← list[Finding] from tnv.customer_pdf.extractors
        resolved.json             ← list[Finding] after the PR B resolver
        rendered/                 ← outputs of PR D's render_labels_on_ortho
            <ortho-stem>-labeled.png
            <ortho-stem>-labeled.tif

All paths are derivable from the site_dir so the UI never has to
reason about layout.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from tnv.customer_pdf.resolver import ResolverInputs, snap_manual_finding
from tnv.customer_pdf.schema import (
    ConfidenceTier,
    Coordinates,
    Finding,
    FindingSource,
    ReviewState,
)
from tnv.ortho_io import OrthoContext


CUSTOMER_PDF_DIRNAME = "customer_pdf"
UPLOADS_DIRNAME = "uploads"
RENDERED_DIRNAME = "rendered"

EXTRACTED_FILENAME = "extracted.json"
RESOLVED_FILENAME = "resolved.json"


# ---------------------------------------------------------------------------
# Path helpers
# ---------------------------------------------------------------------------


def customer_pdf_dir(site_dir: Path) -> Path:
    return Path(site_dir) / CUSTOMER_PDF_DIRNAME


def uploads_dir(site_dir: Path) -> Path:
    return customer_pdf_dir(site_dir) / UPLOADS_DIRNAME


def rendered_dir(site_dir: Path) -> Path:
    return customer_pdf_dir(site_dir) / RENDERED_DIRNAME


def extracted_findings_path(site_dir: Path) -> Path:
    return customer_pdf_dir(site_dir) / EXTRACTED_FILENAME


def resolved_findings_path(site_dir: Path) -> Path:
    return customer_pdf_dir(site_dir) / RESOLVED_FILENAME


# ---------------------------------------------------------------------------
# Upload persistence
# ---------------------------------------------------------------------------


def persist_uploaded_pdf(site_dir: Path, filename: str, content: bytes) -> Path:
    """Save an uploaded PDF to ``<site>/customer_pdf/uploads/<filename>``.

    Sanitises the filename to its basename (drops any path components the
    browser may have leaked) and refuses non-PDF extensions. Returns the
    written path.

    Raises:
        ValueError if ``filename`` doesn't end in ``.pdf`` or sanitises
        to empty.
    """
    safe = Path(filename).name
    if not safe.lower().endswith(".pdf") or not safe.strip():
        raise ValueError(f"persist_uploaded_pdf: refusing non-PDF filename {filename!r}")
    target_dir = uploads_dir(site_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    out = target_dir / safe
    out.write_bytes(content)
    return out


def list_uploaded_pdfs(site_dir: Path) -> list[Path]:
    """Return all PDFs currently sitting in the uploads dir, sorted by
    name. Empty list when the directory doesn't exist yet."""
    folder = uploads_dir(site_dir)
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir() if p.suffix.lower() == ".pdf")


# ---------------------------------------------------------------------------
# Findings → DataFrame projection
# ---------------------------------------------------------------------------


_DATAFRAME_COLUMNS: tuple[str, ...] = (
    "finding_id",
    "source",
    "component_id",
    "component_type",
    "defect_type",
    "severity",
    "confidence_tier",
    "review_state",
    "latitude",
    "longitude",
    "pixel_col",
    "pixel_row",
    "timestamp",
    "notes",
)

REVIEW_STATE_CHOICES: tuple[str, ...] = tuple(s.value for s in ReviewState)
"""Drop-down options for the review_state column in the Streamlit
data editor. Keep in declaration order — pending / confirmed /
dismissed — so the editor's dropdown lists them top-to-bottom in the
order the operator typically walks through them."""


def findings_to_dataframe(findings: list[Finding]) -> pd.DataFrame:
    """Project a list of Findings into a DataFrame for ``st.dataframe``.

    Columns are stable across calls so the UI can rely on column order
    when wiring conditional formatting.
    """
    rows: list[dict] = []
    for f in findings:
        rows.append({
            "finding_id": f.finding_id,
            "source": f.source.value,
            "component_id": f.component_id,
            "component_type": f.component_type,
            "defect_type": f.defect_type,
            "severity": f.severity,
            "confidence_tier": f.confidence_tier.value,
            "review_state": f.review_state.value,
            "latitude": f.coordinates.y if f.coordinates else None,
            "longitude": f.coordinates.x if f.coordinates else None,
            "pixel_col": f.pixel_position.col if f.pixel_position else None,
            "pixel_row": f.pixel_position.row if f.pixel_position else None,
            "timestamp": f.timestamp,
            "notes": f.notes,
        })
    df = pd.DataFrame(rows, columns=list(_DATAFRAME_COLUMNS))
    return df


def apply_review_state_edits(
    findings: list[Finding],
    edits: dict[str, str],
) -> int:
    """Apply ``{finding_id: new_state}`` updates to ``findings`` in
    place. Returns the count of findings whose state actually changed
    (so the UI can show "saved N updates").

    Invalid review-state strings are skipped silently — the dataframe
    editor's selectbox column constrains to legal values, but a
    defensive parse keeps us safe against future widget changes.
    """
    by_id = {f.finding_id: f for f in findings}
    changed = 0
    for finding_id, raw in (edits or {}).items():
        target = by_id.get(finding_id)
        if target is None:
            continue
        try:
            new_state = ReviewState(raw)
        except ValueError:
            continue
        if target.review_state != new_state:
            target.review_state = new_state
            changed += 1
    return changed


def split_unplaced(findings: list[Finding]) -> tuple[list[Finding], list[Finding]]:
    """Partition findings into ``(placed, unplaced)`` where unplaced is
    "no resolver tier succeeded OR no pixel_position".

    Used by the review UI to flag the rows that need operator manual
    placement.
    """
    placed: list[Finding] = []
    unplaced: list[Finding] = []
    for f in findings:
        if (
            f.pixel_position is None
            or f.confidence_tier == ConfidenceTier.UNRESOLVED
        ):
            unplaced.append(f)
        else:
            placed.append(f)
    return placed, unplaced


# ---------------------------------------------------------------------------
# Manual placement
# ---------------------------------------------------------------------------


def apply_manual_coords(
    finding: Finding,
    latitude: float,
    longitude: float,
) -> Finding:
    """Mutate ``finding`` in place with manually-supplied WGS84
    coordinates and stamp it as :attr:`ConfidenceTier.MANUAL`.

    Pixel_position is NOT set here — callers that want the snap
    should use :func:`apply_and_snap_placement` instead.
    """
    finding.coordinates = Coordinates(
        x=float(longitude),
        y=float(latitude),
        crs="EPSG:4326",
    )
    finding.confidence_tier = ConfidenceTier.MANUAL
    return finding


@dataclass(frozen=True)
class PlacementResult:
    """What :func:`apply_and_snap_placement` did. Used by the
    Streamlit panel to render the right success / warning copy."""

    snapped: bool
    """``True`` when ``pixel_position`` was set on the finding."""
    ortho_found: bool
    """``True`` when an ortho was actually on disk for the site."""
    out_of_footprint: bool
    """``True`` when the snap failed because the manual coord lay
    outside the ortho footprint — coords + tier are preserved."""
    error: str | None = None
    """Populated when the ortho was on disk but couldn't be opened
    (corrupt GeoTIFF, missing CRS, etc.)."""


def apply_and_snap_placement(
    finding: Finding,
    latitude: float,
    longitude: float,
    ortho_path: Path | None,
) -> PlacementResult:
    """Operator-facing one-call: stamp the manual coords, then snap
    against the ortho if one is available.

    ``finding.confidence_tier`` stays :attr:`ConfidenceTier.MANUAL`
    even on a successful snap — see :func:`snap_manual_finding`. Out-
    of-footprint placements keep the WGS84 coord intact so the
    deliverable still records the placement (only ``pixel_position``
    stays None).
    """
    apply_manual_coords(finding, latitude, longitude)
    if ortho_path is None or not Path(ortho_path).is_file():
        return PlacementResult(
            snapped=False, ortho_found=False, out_of_footprint=False
        )
    try:
        ortho = OrthoContext.from_geotiff(ortho_path)
    except Exception as exc:
        return PlacementResult(
            snapped=False,
            ortho_found=True,
            out_of_footprint=False,
            error=str(exc),
        )
    snapped = snap_manual_finding(finding, ResolverInputs(ortho=ortho))
    return PlacementResult(
        snapped=snapped,
        ortho_found=True,
        out_of_footprint=not snapped,
    )


def placement_map_center(
    target: Finding, placed: list[Finding]
) -> tuple[float, float]:
    """Best ``(lat, lon)`` to centre the placement map on.

    Priority:

    1. ``target.coordinates`` if it has any — even an UNRESOLVED finding
       that has rough coords (e.g. extracted from a PDF table that
       didn't land in the ortho footprint) gives the operator a useful
       anchor.
    2. Centroid of the placed findings — operator sees the rest of the
       site as context.
    3. ``(0, 0)`` — last-resort. The operator zooms / pans from there.

    Pure-function so the map-click panel can stay thin.
    """
    if target.coordinates is not None:
        return (target.coordinates.y, target.coordinates.x)
    lats: list[float] = []
    lons: list[float] = []
    for finding in placed:
        if finding.coordinates is not None:
            lats.append(finding.coordinates.y)
            lons.append(finding.coordinates.x)
    if lats and lons:
        return (sum(lats) / len(lats), sum(lons) / len(lons))
    return (0.0, 0.0)


def coord_label(lat: float | None, lon: float | None) -> str:
    """Render a ``(lat, lon)`` pair as a human-readable string. Used
    by the placement panel's "Captured" display."""
    if lat is None or lon is None:
        return "—"
    return f"{lat:.6f}, {lon:.6f}"


# ---------------------------------------------------------------------------
# Site discovery
# ---------------------------------------------------------------------------


def list_site_dirs(repo_root: Path) -> list[Path]:
    """Return every immediate subdirectory of ``<repo_root>/sites/``
    that isn't archived (no leading dot).

    The customer-PDF flow needs to surface every site, not just ones
    with existing detections — the operator may be onboarding a fresh
    site from the customer's report.
    """
    sites = Path(repo_root) / "sites"
    if not sites.is_dir():
        return []
    return sorted(
        p for p in sites.iterdir()
        if p.is_dir() and not p.name.startswith(".")
    )


def find_ortho(site_dir: Path) -> Path | None:
    """Best-effort: look in the canonical export locations for a
    ``*.tif`` orthomosaic. Returns the first match or ``None``."""
    candidates = [
        Path(site_dir) / "exports" / "ortho.tif",
        Path(site_dir) / "exports" / "orthomosaic.tif",
        Path(site_dir) / "ortho.tif",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    # Fallback: any *.tif under exports/.
    exports = Path(site_dir) / "exports"
    if exports.is_dir():
        tifs = sorted(p for p in exports.iterdir() if p.suffix.lower() == ".tif")
        if tifs:
            return tifs[0]
    return None


# ---------------------------------------------------------------------------
# Touch-stamp helpers (for the UI's "last extracted/resolved" display)
# ---------------------------------------------------------------------------


def file_mtime_utc(path: Path) -> str:
    """Return the file's mtime as an ISO 8601 UTC string, or ``""``
    when the file doesn't exist."""
    if not Path(path).is_file():
        return ""
    return datetime.fromtimestamp(
        Path(path).stat().st_mtime, tz=timezone.utc
    ).strftime("%Y-%m-%dT%H:%M:%SZ")
