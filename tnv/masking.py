from __future__ import annotations

"""
tnv.masking — ISO/IEC 27001:2022 A.8.11 Data Masking module
=============================================================

Audit-log export masking (added 2026-05-22)
-------------------------------------------
``mask_audit_log_event()`` applies masking to a single parsed audit-log
event dict. ``mask_audit_log_file()`` reads a source JSONL, applies
``mask_audit_log_event`` to each line, and atomic-writes the output JSONL.
Neither function ever modifies the source ``audit_log.jsonl``.

Additional ``MaskingPolicy`` fields:

- ``pseudonymise_audit_actor`` — pseudonymise every event's ``actor`` field.
- ``redact_audit_notes`` — replace every event's ``details.notes`` with
  ``"<redacted>"``.

=============================================================

This module is the platform's single masking surface. It implements
coordinate-precision reduction, identifier pseudonymisation, and
top-level metadata redaction for all four inspection domains.

Design principles
-----------------
- **Masking is applied at EXPORT time only.** Raw analysis files
  (``analysis/*_detections.json``, ``analysis/audit_log.jsonl``) are never
  touched. The masking transformation produces a NEW dict for export.
- **Opt-in via ``site.toml [masking]``** — default behaviour is unchanged.
  An operator must explicitly add a ``[masking]`` block to enable masking.
- **One-way only.** There is no ``unmask()`` function. A masked export
  cannot be reversed — this matches the A.8.11 control objective.
- **Per-site, per-export config.** Operators configure masking once per
  delivery context (e.g. "XLSX to sub-contractor → mask; HTML to asset
  owner → no mask").
- **Best-effort per record.** A failure inside ``apply_to`` for any single
  record is logged at ``logger.error`` with the detection_id but does NOT
  crash the export. The unmasked record is omitted from the export entirely
  (better to omit than to leak).

site.toml [masking] block (all keys optional)
---------------------------------------------

::

    [masking]
    # Round lat/lon to ~100 m precision on the ground.
    coordinate_precision_m = 100

    # Replace tenant_id with a px-hash in the export.
    pseudonymise_tenant_id = false

    # Replace reviewer in review-state sidecar copies with a px-hash.
    pseudonymise_reviewer = true

    # Top-level keys to replace with "<redacted>" in every record.
    # Domain-specific examples:
    #   methane:     ["sensor_calibration_id"]
    #   solar:       ["module_id", "inverter_id", "string_id"]
    #   substation:  ["bay_id", "bay_name"]
    #   agriculture: ["field_name"]
    redact_metadata_keys = ["bay_id", "bay_name"]

    # Salt is cycled per delivery for unlinkability.
    # The clear-text salt is NEVER logged — only a witness hash is emitted
    # in the data.masked audit event.
    salt = "delivery-2026-05-22-acme-sub"

Coordinate-precision math (constant-degrees-per-metre approximation)
---------------------------------------------------------------------

The module uses a fixed-degree-per-metre approximation rather than
``pyproj`` to satisfy the "no new runtime dependencies" hard constraint.

    Latitude:  1 degree ≈ 111,320 m  (Earth polar circumference / 360)
    Longitude: 1 degree ≈ 111,320 × cos(lat) m  (parallel length)

So:
    deg_per_m_lat = 1 / 111_320
    deg_per_m_lon = 1 / (111_320 × cos(lat_rad))

For a precision of N metres:
    step_lat = N / 111_320
    step_lon = N / (111_320 × cos(lat_rad))

Rounding:
    rounded_lat = round(lat / step_lat) × step_lat
    rounded_lon = round(lon / step_lon) × step_lon

Accuracy note: at the latitudes the platform operates (roughly ±60°),
the approximation introduces at most a ~0.3 % error in the longitude
step compared to a WGS-84 ellipsoid computation. At 100 m precision
this is ~0.3 m, which is well within the precision tolerance. The
approximation degrades near the poles (cos → 0), but the platform does
not inspect sites within ±5° of the poles; a guard clamps cos(lat) to a
minimum of 1e-6 to avoid division-by-zero.

No ``pyproj`` required.
"""

import copy
import hashlib
import json
import logging
import math
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

#: Metres per degree of latitude (constant for the WGS-84 approximation).
_M_PER_DEG_LAT: float = 111_320.0

#: Minimum cos(lat) guard to avoid division by zero near the poles.
_COS_LAT_MIN: float = 1e-6


# ---------------------------------------------------------------------------
# MaskingPolicy dataclass
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class MaskingPolicy:
    """Per-export masking configuration loaded from site.toml ``[masking]``.

    All fields default to their "no-op" values so that a ``MaskingPolicy()``
    with no arguments is a guaranteed no-op (``is_noop`` returns ``True``).

    Parameters
    ----------
    coordinate_precision_m:
        When set, round ``centroid_lat`` / ``centroid_lon`` and every vertex
        in the ``geometry`` GeoJSON polygon to approximately this many metres
        of positional precision on the ground.  ``None`` = no rounding.
    pseudonymise_tenant_id:
        When ``True``, replace the ``tenant_id`` field in the export record
        with a ``px-<12-hex-char>`` hash (stable under the same ``salt``).
    pseudonymise_reviewer:
        When ``True``, the reviewer pseudonymisation flag flows through to the
        review-state sidecar masker (``frontend/app.py``).  Detection records
        themselves have no ``reviewer`` field; this flag applies only to the
        ``<domain>_review.json`` copy written to the deliverable directory.
    redact_metadata_keys:
        A tuple of top-level key names to replace with the literal string
        ``"<redacted>"`` in every export record.  Only top-level keys are
        walked — operators who need deeper redaction list those keys
        explicitly.
    salt:
        HMAC/hash salt used by ``pseudonymise()``.  Should be rotated per
        delivery for unlinkability.  **Never logged in clear text** — the
        ``data.masked`` audit event records only a witness hash
        (``pseudonymise(salt, salt="audit-witness")[:8]``).
    """

    coordinate_precision_m: float | None = None
    pseudonymise_tenant_id: bool = False
    pseudonymise_reviewer: bool = False
    redact_metadata_keys: tuple[str, ...] = ()
    salt: str = "tnv-default-salt"

    # ------------------------------------------------------------------
    # Deep-walk extensions (added 2026-05-22 — masking-module gap closure)
    # ------------------------------------------------------------------

    redact_extraction_provenance_keys: tuple[str, ...] = ()
    """Keys to redact inside the ``extraction_provenance`` sub-dict.

    Walks one level deep: ``extraction_provenance.<key>``. String-valued
    matches are replaced with ``"<redacted>"``. List-of-strings matches have
    every element replaced with ``"<redacted>"``. Other value types are left
    unchanged (conservative no-op for forward compatibility).
    """

    redact_path_segments: tuple[str, ...] = ()
    """Literal substrings to find-and-replace with ``<redacted>`` in any
    string-valued field across the record, including inside lists of strings.

    Typical use: redact a tenant slug that is embedded in
    ``extraction_provenance.raw_paths`` file-system path segments (e.g.
    ``"acme-energy"`` in ``customers/acme-energy/raw/IR_0001.JPG``).

    Replacement is one-directional and lossy by design — operators choose
    to lose the segment in exported deliverables.
    """

    redact_review_history_reviewer: bool = False
    """When ``True``, ``apply_to_sidecar()`` pseudonymises
    ``history[*].reviewer`` for every history entry in addition to the
    active reviewer field. Off by default."""

    redact_review_history_notes: bool = False
    """When ``True``, ``apply_to_sidecar()`` replaces every
    ``history[*].notes`` entry with the literal string ``"<redacted>"``.
    Off by default — notes can carry forensic value."""

    # ------------------------------------------------------------------
    # Audit-log export masking (added 2026-05-22)
    # ------------------------------------------------------------------

    pseudonymise_audit_actor: bool = False
    """When ``True``, the audit-log export masker pseudonymises every
    event's ``actor`` field (which defaults from ``$env:USERNAME``).
    Active reviewer pseudonymisation already covers ``details.reviewer``
    via ``pseudonymise_reviewer``; this flag adds the ``actor`` field at
    the top of every event."""

    redact_audit_notes: bool = False
    """When ``True``, the audit-log export masker replaces every event's
    ``details.notes`` field (if present) with ``"<redacted>"``. Notes can
    carry arbitrary operator free text including incident-investigation
    breadcrumbs."""

    # ------------------------------------------------------------------
    # Alternate constructors
    # ------------------------------------------------------------------

    @classmethod
    def from_toml(cls, masking_cfg: dict) -> "MaskingPolicy":
        """Build a ``MaskingPolicy`` from a parsed ``[masking]`` TOML dict.

        Unknown keys are silently ignored for forward compatibility.
        """
        keys_raw = masking_cfg.get("redact_metadata_keys", ())
        if isinstance(keys_raw, (list, tuple)):
            redact_keys: tuple[str, ...] = tuple(str(k) for k in keys_raw)
        else:
            redact_keys = ()

        prec = masking_cfg.get("coordinate_precision_m", None)
        if prec is not None:
            prec = float(prec)

        def _str_tuple(raw: Any) -> tuple[str, ...]:
            if isinstance(raw, (list, tuple)):
                return tuple(str(k) for k in raw)
            return ()

        return cls(
            coordinate_precision_m=prec,
            pseudonymise_tenant_id=bool(masking_cfg.get("pseudonymise_tenant_id", False)),
            pseudonymise_reviewer=bool(masking_cfg.get("pseudonymise_reviewer", False)),
            redact_metadata_keys=redact_keys,
            salt=str(masking_cfg.get("salt", "tnv-default-salt")),
            redact_extraction_provenance_keys=_str_tuple(
                masking_cfg.get("redact_extraction_provenance_keys", ())
            ),
            redact_path_segments=_str_tuple(
                masking_cfg.get("redact_path_segments", ())
            ),
            redact_review_history_reviewer=bool(
                masking_cfg.get("redact_review_history_reviewer", False)
            ),
            redact_review_history_notes=bool(
                masking_cfg.get("redact_review_history_notes", False)
            ),
        )

    @classmethod
    def from_site_toml(cls, site_toml_dict: dict) -> "MaskingPolicy":
        """Read the ``[masking]`` sub-block from a parsed site.toml dict.

        Returns an empty (no-op) policy if the ``[masking]`` block is absent.
        This is the primary entry point for all punchlist and report modules.

        Parameters
        ----------
        site_toml_dict:
            The full parsed site.toml dict (as returned by ``tomllib.loads``).
            If the dict is empty or has no ``[masking]`` key, returns a no-op
            ``MaskingPolicy``.
        """
        masking_cfg = site_toml_dict.get("masking", {})
        if not masking_cfg:
            return cls()
        return cls.from_toml(masking_cfg)

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def is_noop(self) -> bool:
        """``True`` if every field is at its default value.

        When ``is_noop`` is ``True``, ``apply_to`` short-circuits and returns
        a shallow copy of the input dict without touching any values.
        Callers who check ``is_noop`` before calling ``apply_to`` can avoid
        all masking overhead when no masking is configured.
        """
        return (
            self.coordinate_precision_m is None
            and not self.pseudonymise_tenant_id
            and not self.pseudonymise_reviewer
            and len(self.redact_metadata_keys) == 0
            and self.salt == "tnv-default-salt"
            and len(self.redact_extraction_provenance_keys) == 0
            and len(self.redact_path_segments) == 0
            and not self.redact_review_history_reviewer
            and not self.redact_review_history_notes
            and not self.pseudonymise_audit_actor
            and not self.redact_audit_notes
        )


# ---------------------------------------------------------------------------
# Coordinate masking
# ---------------------------------------------------------------------------

def mask_coordinates(lat: float, lon: float, precision_m: float) -> tuple[float, float]:
    """Round ``(lat, lon)`` to approximately ``precision_m`` metres of
    positional precision.

    Uses the constant-degrees-per-metre approximation:

    - Latitude:  1° ≈ 111,320 m  (constant; Earth's polar circumference / 360)
    - Longitude: 1° ≈ 111,320 × cos(lat) m  (parallel shrinks toward poles)

    The step size in degrees is::

        step_lat = precision_m / 111_320
        step_lon = precision_m / (111_320 × max(cos(lat_rad), 1e-6))

    Rounding is performed by dividing by the step, rounding to the nearest
    integer, then multiplying back. This is equivalent to "snap to grid".

    Parameters
    ----------
    lat, lon:
        WGS-84 decimal degrees.
    precision_m:
        Target positional precision in metres. Must be > 0.

    Returns
    -------
    tuple[float, float]
        ``(masked_lat, masked_lon)`` rounded to the grid.
    """
    if precision_m <= 0:
        raise ValueError(f"precision_m must be > 0, got {precision_m!r}")

    lat_rad = math.radians(lat)
    cos_lat = max(math.cos(lat_rad), _COS_LAT_MIN)

    step_lat = precision_m / _M_PER_DEG_LAT
    step_lon = precision_m / (_M_PER_DEG_LAT * cos_lat)

    masked_lat = round(lat / step_lat) * step_lat
    masked_lon = round(lon / step_lon) * step_lon

    return masked_lat, masked_lon


# ---------------------------------------------------------------------------
# Pseudonymisation
# ---------------------------------------------------------------------------

def pseudonymise(value: str, *, salt: str) -> str:
    """SHA-256 prefix hash with a salt.

    Returns the first 12 hex characters of SHA-256(``salt + ":" + value``),
    prefixed with ``"px-"`` so masked values are visibly distinguishable in
    exports.

    The function is stable: the same ``(value, salt)`` always produces the
    same output. Different salts for the same value produce different outputs.

    Parameters
    ----------
    value:
        The plaintext string to pseudonymise (e.g. a ``tenant_id`` slug).
    salt:
        A per-delivery salt string. Rotate per delivery for unlinkability.
        The salt is incorporated into the hash but is never stored or logged
        in the audit event — only a witness hash of the salt is logged.

    Returns
    -------
    str
        ``"px-" + first_12_hex_chars`` (15 characters total).

    Example
    -------
    >>> pseudonymise("acme-energy", salt="s1")
    'px-8f3a2c...'  # (12 hex chars; exact value is deterministic)
    """
    digest = hashlib.sha256(f"{salt}:{value}".encode("utf-8")).hexdigest()
    return "px-" + digest[:12]


# ---------------------------------------------------------------------------
# GeoJSON geometry vertex masking helpers
# ---------------------------------------------------------------------------

def _mask_geojson_geometry(geom: dict, precision_m: float) -> dict:
    """Return a NEW GeoJSON geometry dict with all coordinates rounded.

    Only ``Polygon``, ``MultiPolygon``, ``Point``, and ``MultiPoint``
    are handled. For other geometry types the dict is returned unchanged
    (shallow-copied) — we prefer a conservative no-op over an error.
    """
    if not isinstance(geom, dict):
        return geom

    geom_type = geom.get("type", "")
    coords = geom.get("coordinates")

    if geom_type == "Point" and isinstance(coords, (list, tuple)) and len(coords) >= 2:
        lon_v, lat_v = float(coords[0]), float(coords[1])
        m_lat, m_lon = mask_coordinates(lat_v, lon_v, precision_m)
        new_coords = [m_lon, m_lat] + list(coords[2:])
        return {**geom, "coordinates": new_coords}

    elif geom_type == "MultiPoint" and isinstance(coords, (list, tuple)):
        new_pts = []
        for pt in coords:
            if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                lon_v, lat_v = float(pt[0]), float(pt[1])
                m_lat, m_lon = mask_coordinates(lat_v, lon_v, precision_m)
                new_pts.append([m_lon, m_lat] + list(pt[2:]))
            else:
                new_pts.append(pt)
        return {**geom, "coordinates": new_pts}

    elif geom_type == "Polygon" and isinstance(coords, (list, tuple)):
        new_rings = []
        for ring in coords:
            new_ring = []
            for vertex in ring:
                if isinstance(vertex, (list, tuple)) and len(vertex) >= 2:
                    lon_v, lat_v = float(vertex[0]), float(vertex[1])
                    m_lat, m_lon = mask_coordinates(lat_v, lon_v, precision_m)
                    new_ring.append([m_lon, m_lat] + list(vertex[2:]))
                else:
                    new_ring.append(vertex)
            new_rings.append(new_ring)
        return {**geom, "coordinates": new_rings}

    elif geom_type == "MultiPolygon" and isinstance(coords, (list, tuple)):
        new_polys = []
        for poly in coords:
            new_rings = []
            for ring in poly:
                new_ring = []
                for vertex in ring:
                    if isinstance(vertex, (list, tuple)) and len(vertex) >= 2:
                        lon_v, lat_v = float(vertex[0]), float(vertex[1])
                        m_lat, m_lon = mask_coordinates(lat_v, lon_v, precision_m)
                        new_ring.append([m_lon, m_lat] + list(vertex[2:]))
                    else:
                        new_ring.append(vertex)
                new_rings.append(new_ring)
            new_polys.append(new_rings)
        return {**geom, "coordinates": new_polys}

    else:
        # Unknown geometry type — return a shallow copy, leave coordinates unchanged.
        return dict(geom)


# ---------------------------------------------------------------------------
# Core masking function
# ---------------------------------------------------------------------------

def apply_to(
    record: dict,
    policy: MaskingPolicy,
    *,
    domain: Literal["methane", "solar", "substation", "agriculture"],
) -> dict:
    """Return a NEW dict with masking applied per ``policy``.

    The input dict is NEVER mutated. A full shallow copy is made first;
    nested dicts / lists that are replaced are replaced wholesale (not
    mutated in place).

    Per-policy actions
    ------------------
    ``coordinate_precision_m``
        Round ``centroid_lat`` / ``centroid_lon`` to the grid implied by the
        precision. Also rounds every vertex in the ``geometry`` GeoJSON dict
        (top-level key ``"geometry"``). For methane records that have no
        explicit ``centroid_lat``, a centroid is computed from the ``geometry``
        and masked; the masked values are written back as ``centroid_lat`` /
        ``centroid_lon`` keys.

    ``pseudonymise_tenant_id``
        Replace the ``tenant_id`` value with ``pseudonymise(tenant_id, salt=…)``.

    ``pseudonymise_reviewer``
        No-op at the detection-record level (detection records have no
        ``reviewer`` field). This flag flows through to the review-state
        sidecar masker in ``frontend/app.py``.

    ``redact_metadata_keys``
        For each key in the tuple, replace its value in the output dict with
        the literal string ``"<redacted>"`` if the key is present at the top
        level. Nested dicts (e.g. ``extraction_provenance``) are NOT
        deep-walked unless the key is listed explicitly.

    Best-effort contract
    --------------------
    A failure for any individual record is logged at ``logger.error`` with
    the ``detection_id`` (if available) but does NOT propagate. The caller
    receives the exception as a re-raise only if it chooses to; the function
    itself returns the error to the caller by raising. The callers in
    ``*_punchlist.py`` catch exceptions per-record and skip the failed record.

    Parameters
    ----------
    record:
        A detection dict (typically the output of ``Detection.to_dict()`` or
        a loaded JSON object from ``analysis/*_detections.json``).
    policy:
        The ``MaskingPolicy`` to apply. If ``policy.is_noop`` is ``True``,
        returns a shallow copy of the input dict immediately.
    domain:
        One of ``"methane"``, ``"solar"``, ``"substation"``,
        ``"agriculture"``. Used for domain-specific logic (currently unused
        in the field-level logic but required for future extensions and for
        the audit log).

    Returns
    -------
    dict
        A new dict with masking applied.
    """
    if policy.is_noop:
        return dict(record)

    # Shallow copy — we replace values at the top level but do not mutate
    # nested objects unless we explicitly replace them.
    out: dict = dict(record)

    # ------------------------------------------------------------------
    # 1. Coordinate masking
    # ------------------------------------------------------------------
    if policy.coordinate_precision_m is not None:
        prec = policy.coordinate_precision_m

        # Mask centroid_lat / centroid_lon if present.
        lat = out.get("centroid_lat")
        lon = out.get("centroid_lon")

        if lat is None or lon is None:
            # Try to derive centroid from geometry (methane / polygon domains).
            geom = out.get("geometry")
            if isinstance(geom, dict):
                geom_type = geom.get("type", "")
                coords = geom.get("coordinates")
                if geom_type == "Point" and coords and len(coords) >= 2:
                    lon, lat = float(coords[0]), float(coords[1])
                elif geom_type == "Polygon" and coords and coords[0]:
                    # Compute simple ring centroid.
                    ring = coords[0]
                    if ring:
                        avg_lon = sum(float(v[0]) for v in ring) / len(ring)
                        avg_lat = sum(float(v[1]) for v in ring) / len(ring)
                        lat, lon = avg_lat, avg_lon

        if lat is not None and lon is not None:
            m_lat, m_lon = mask_coordinates(float(lat), float(lon), prec)
            out["centroid_lat"] = m_lat
            out["centroid_lon"] = m_lon

        # Mask geometry vertices.
        geom = out.get("geometry")
        if isinstance(geom, dict):
            out["geometry"] = _mask_geojson_geometry(geom, prec)

    # ------------------------------------------------------------------
    # 2. Tenant-ID pseudonymisation
    # ------------------------------------------------------------------
    if policy.pseudonymise_tenant_id:
        tid = out.get("tenant_id")
        if tid is not None:
            out["tenant_id"] = pseudonymise(str(tid), salt=policy.salt)

    # ------------------------------------------------------------------
    # 3. Metadata key redaction
    # ------------------------------------------------------------------
    for key in policy.redact_metadata_keys:
        if key in out:
            out[key] = "<redacted>"

    # ------------------------------------------------------------------
    # 4. Deep-walk: extraction_provenance key redaction
    # ------------------------------------------------------------------
    if policy.redact_extraction_provenance_keys:
        ep = out.get("extraction_provenance")
        if isinstance(ep, dict):
            new_ep = dict(ep)
            for key in policy.redact_extraction_provenance_keys:
                if key in new_ep:
                    val = new_ep[key]
                    if isinstance(val, list):
                        # Replace every string element; leave non-string types unchanged.
                        new_ep[key] = [
                            "<redacted>" if isinstance(elem, str) else elem
                            for elem in val
                        ]
                    elif isinstance(val, str):
                        new_ep[key] = "<redacted>"
                    # Other value types: conservative no-op (forward compatible).
            out["extraction_provenance"] = new_ep

    # ------------------------------------------------------------------
    # 5. Path-segment find-and-replace across ALL string fields
    # ------------------------------------------------------------------
    if policy.redact_path_segments:
        out = _apply_path_segments(out, policy.redact_path_segments)

    return out


def _apply_path_segments(record: dict, segments: tuple[str, ...]) -> dict:
    """Return a new dict with all *segments* replaced by ``"<redacted>"``
    in every string-valued field (including strings inside lists).

    Operates recursively on nested dicts and lists.
    """
    out: dict = {}
    for k, v in record.items():
        out[k] = _redact_segments_value(v, segments)
    return out


def _redact_segments_value(value: Any, segments: tuple[str, ...]) -> Any:
    """Recursively apply segment replacement to a value."""
    if isinstance(value, str):
        for seg in segments:
            value = value.replace(seg, "<redacted>")
        return value
    elif isinstance(value, list):
        return [_redact_segments_value(elem, segments) for elem in value]
    elif isinstance(value, dict):
        return {k: _redact_segments_value(v, segments) for k, v in value.items()}
    else:
        return value


# ---------------------------------------------------------------------------
# Review-sidecar masking function
# ---------------------------------------------------------------------------


def apply_to_sidecar(
    sidecar: dict,
    policy: MaskingPolicy,
) -> dict:
    """Apply masking to a review-state sidecar dict (shape from ``update_review_state``).

    Returns a NEW dict; the input is NEVER mutated.

    Per-policy actions
    ------------------
    ``pseudonymise_reviewer``
        Pseudonymise the active ``reviewer`` field of every state entry.
    ``redact_review_history_reviewer``
        Pseudonymise ``history[*].reviewer`` for every history entry.
    ``redact_review_history_notes``
        Replace ``history[*].notes`` with ``"<redacted>"``.

    Parameters
    ----------
    sidecar:
        A review-state sidecar dict as produced by
        ``frontend.review_data.update_review_state``. Expected shape::

            {
                "schema_version": 1,
                "tenant_id": "...",
                "site_id": "...",
                "mission_id": "...",
                "states": {
                    "<detection_id>": {
                        "status": "approved|rejected|pending",
                        "reviewer": "<name>",
                        "reviewed_at_utc": "<ISO 8601>",
                        "notes": "<free text>",
                        "history": [
                            {
                                "status": "...",
                                "reviewer": "<name>",
                                "reviewed_at_utc": "...",
                                "notes": "...",
                            },
                            ...
                        ],
                    },
                    ...
                },
            }

    policy:
        The ``MaskingPolicy`` to apply.

    Returns
    -------
    dict
        A new dict with masking applied.
    """
    if policy.is_noop:
        return copy.deepcopy(sidecar)

    # Deep-copy the entire sidecar so nested dicts/lists are independent.
    out: dict = copy.deepcopy(sidecar)

    states = out.get("states")
    if not isinstance(states, dict):
        return out

    for _det_id, entry in states.items():
        if not isinstance(entry, dict):
            continue

        # -- Active reviewer pseudonymisation.
        if policy.pseudonymise_reviewer:
            reviewer = entry.get("reviewer")
            if reviewer:
                entry["reviewer"] = pseudonymise(str(reviewer), salt=policy.salt)

        # -- History list processing.
        history = entry.get("history")
        if isinstance(history, list):
            new_history: list[dict] = []
            for hist_entry in history:
                if not isinstance(hist_entry, dict):
                    new_history.append(hist_entry)
                    continue
                h = dict(hist_entry)
                if policy.redact_review_history_reviewer:
                    h_reviewer = h.get("reviewer")
                    if h_reviewer:
                        h["reviewer"] = pseudonymise(str(h_reviewer), salt=policy.salt)
                if policy.redact_review_history_notes:
                    if "notes" in h:
                        h["notes"] = "<redacted>"
                new_history.append(h)
            entry["history"] = new_history

    return out


# ---------------------------------------------------------------------------
# Audit-log export masking functions (added 2026-05-22)
# ---------------------------------------------------------------------------


def mask_audit_log_event(event: dict, policy: MaskingPolicy) -> dict:
    """Apply masking to a single parsed audit-log event dict.

    Per-policy actions on the top-level event:
      - ``pseudonymise_tenant_id`` → ``tenant_id`` field
      - ``pseudonymise_audit_actor`` → ``actor`` field

    Per-policy actions on the ``details`` sub-dict:
      - ``pseudonymise_reviewer`` → ``details.reviewer`` (when present)
      - ``redact_audit_notes`` → ``details.notes`` (when present)
      - ``redact_path_segments`` → any string-valued field, including
        ``details.deliverable_path``

    Returns a NEW dict; never mutates input.
    """
    # Fast path: no-op policy → return a deep copy so callers cannot
    # accidentally modify the source through the returned reference.
    if policy.is_noop:
        return copy.deepcopy(event)

    # Shallow-copy the top level first; replace nested objects wholesale.
    out: dict = dict(event)

    # ------------------------------------------------------------------
    # 1. tenant_id pseudonymisation
    # ------------------------------------------------------------------
    if policy.pseudonymise_tenant_id:
        tid = out.get("tenant_id")
        if tid is not None:
            out["tenant_id"] = pseudonymise(str(tid), salt=policy.salt)

    # ------------------------------------------------------------------
    # 2. actor pseudonymisation
    # ------------------------------------------------------------------
    if policy.pseudonymise_audit_actor:
        actor = out.get("actor")
        if actor is not None:
            out["actor"] = pseudonymise(str(actor), salt=policy.salt)

    # ------------------------------------------------------------------
    # 3. details sub-dict processing
    # ------------------------------------------------------------------
    details = out.get("details")
    if isinstance(details, dict):
        new_details: dict = dict(details)

        # 3a. Reviewer pseudonymisation inside details
        if policy.pseudonymise_reviewer:
            reviewer = new_details.get("reviewer")
            if reviewer:
                new_details["reviewer"] = pseudonymise(str(reviewer), salt=policy.salt)

        # 3b. Notes redaction inside details
        if policy.redact_audit_notes:
            if "notes" in new_details:
                new_details["notes"] = "<redacted>"

        out["details"] = new_details

    # ------------------------------------------------------------------
    # 4. Path-segment find-and-replace across ALL string fields
    # ------------------------------------------------------------------
    if policy.redact_path_segments:
        out = _apply_path_segments(out, policy.redact_path_segments)

    return out


def mask_audit_log_file(
    source_path: Path,
    output_path: Path,
    policy: MaskingPolicy,
) -> dict:
    """Read source JSONL, apply ``mask_audit_log_event`` to each line,
    atomic-write output JSONL.

    Behaviour
    ---------
    - One JSON object per line, terminated by ``\\n``.
    - Lines that fail to parse as JSON are skipped with ``logger.warning``;
      does NOT abort the export.
    - Source file is NEVER modified.
    - Output file written via ``.tmp`` + ``os.replace`` (atomic).
    - If ``policy.is_noop``, the function STILL produces an output file
      (an identical copy of source) so the call is idempotent and the
      deliverable always contains an ``audit_log.jsonl`` alongside other
      artifacts. The summary records ``lines_masked=0`` in that case.

    Parameters
    ----------
    source_path:
        Path to the source ``audit_log.jsonl``. Never modified.
    output_path:
        Path for the masked output JSONL. Written atomically.
    policy:
        The ``MaskingPolicy`` to apply.

    Returns
    -------
    dict
        Summary dict::

            {
                "source_path": <str>,
                "output_path": <str>,
                "total_lines_read": <int>,
                "lines_masked": <int>,
                "lines_skipped_malformed": <int>,
                "policy_summary": <dict>,
            }
    """
    source_path = Path(source_path)
    output_path = Path(output_path)

    total_lines_read: int = 0
    lines_masked: int = 0
    lines_skipped_malformed: int = 0

    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_suffix(output_path.suffix + ".tmp")

    try:
        with (
            open(source_path, encoding="utf-8") as src_f,
            open(tmp_path, "w", encoding="utf-8") as dst_f,
        ):
            for raw_line in src_f:
                # Strip the trailing newline for parsing; re-add on write.
                stripped = raw_line.rstrip("\n")
                if not stripped:
                    continue

                total_lines_read += 1

                try:
                    event = json.loads(stripped)
                except json.JSONDecodeError as exc:
                    logger.warning(
                        "mask_audit_log_file: skipping malformed line %d in %s: %s",
                        total_lines_read,
                        source_path,
                        exc,
                    )
                    lines_skipped_malformed += 1
                    continue

                if policy.is_noop:
                    # Noop: write the line back verbatim (re-serialise for
                    # normalised output regardless).
                    dst_f.write(json.dumps(event, default=str) + "\n")
                else:
                    masked_event = mask_audit_log_event(event, policy)
                    dst_f.write(json.dumps(masked_event, default=str) + "\n")
                    lines_masked += 1

            dst_f.flush()

        # Atomic rename.
        os.replace(tmp_path, output_path)

    except Exception:
        # Clean up .tmp if something went wrong before the atomic rename.
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        raise

    policy_summary: dict = {
        "pseudonymise_tenant_id": policy.pseudonymise_tenant_id,
        "pseudonymise_audit_actor": policy.pseudonymise_audit_actor,
        "pseudonymise_reviewer": policy.pseudonymise_reviewer,
        "redact_audit_notes": policy.redact_audit_notes,
        "redact_path_segments": list(policy.redact_path_segments),
        # Salt witness hash only — never the salt in clear text.
        "salt_witness": pseudonymise(policy.salt, salt="audit-witness")[:8],
    }

    return {
        "source_path": str(source_path),
        "output_path": str(output_path),
        "total_lines_read": total_lines_read,
        "lines_masked": lines_masked if not policy.is_noop else 0,
        "lines_skipped_malformed": lines_skipped_malformed,
        "policy_summary": policy_summary,
    }
