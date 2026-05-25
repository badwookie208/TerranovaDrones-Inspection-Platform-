from __future__ import annotations

"""
Data-loading helpers for the detection review UI.

All functions are pure I/O — they read JSON from disk and return plain Python
dicts/lists.  No tnv/ or ml/ imports.  The UI and the demo-data generator are
the only callers.

discover_sites(repo_root)
    Walk <repo_root>/sites/*/  and return every site directory that contains at
    least one recognised summary file under analysis/.  Returns a sorted list of
    (display_label, site_dir_path) tuples sorted by directory name descending
    (most recent date-stamped site first).

load_summary(site_dir, domain)
    Load <site_dir>/analysis/<domain_summary_file> and return the parsed dict,
    or an empty dict if the file is absent / unreadable.

load_detections(site_dir, domain)
    Load <site_dir>/analysis/<domain_detections_file> and return the parsed list,
    or [] if the file is absent / unreadable / not a list.

load_review_states(site_dir, domain)
    Return the ``states`` sub-dict from the sidecar review JSON for this
    site+domain. Empty dict if the file is absent or unparseable. Never raises.

update_review_state(site_dir, domain, detection_id, *, status, reviewer, notes, summary_for_seed)
    Update the sidecar review JSON atomically. Push existing state onto history,
    overwrite with the new state. Creates the file if it does not exist yet.
    Returns the new state dict.

get_review_status(states, detection_id)
    Return the current status for a detection_id, defaulting to 'pending'
    when the detection is not in the states dict.
"""

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from frontend.domain_config import DOMAIN_CONFIGS, DOMAIN_ORDER
from tnv.audit_log import emit as _audit_emit

logger = logging.getLogger(__name__)

# Schema version for the sidecar review JSON.
_REVIEW_SCHEMA_VERSION = 1


# ---------------------------------------------------------------------------
# Site discovery
# ---------------------------------------------------------------------------

def discover_sites(repo_root: Path) -> list[tuple[str, Path]]:
    """
    Return a sorted list of (display_label, site_dir) tuples.

    Qualification rule: a site directory qualifies if its analysis/ sub-directory
    contains at least one of the four domain summary files.  This deliberately
    excludes site directories that have only raw data or no analysis at all.

    Sort order: reverse-alphabetical on the directory name.  Because the naming
    convention is <slug>-<YYYY-MM-DD>, reverse-alphabetical gives most-recent
    first, which matches operator expectations.
    """
    sites_root = repo_root / "sites"
    if not sites_root.is_dir():
        return []

    known_summary_files = {
        cfg.summary_file for cfg in DOMAIN_CONFIGS.values()
    }

    qualified: list[tuple[str, Path]] = []
    for candidate in sorted(sites_root.iterdir(), reverse=True):
        if not candidate.is_dir():
            continue
        analysis_dir = candidate / "analysis"
        if not analysis_dir.is_dir():
            continue
        has_summary = any(
            (analysis_dir / sf).exists() for sf in known_summary_files
        )
        if not has_summary:
            continue
        # Display label: directory name (human-readable, no path prefix).
        qualified.append((candidate.name, candidate))

    return qualified


# ---------------------------------------------------------------------------
# Summary loading
# ---------------------------------------------------------------------------

def load_summary(site_dir: Path, domain: str) -> dict[str, Any]:
    """
    Load and return the summary JSON for the given domain.

    Returns an empty dict when:
      - The domain is unknown.
      - The summary file does not exist.
      - The file is not valid JSON.
      - The file contains something other than a JSON object.
    """
    cfg = DOMAIN_CONFIGS.get(domain)
    if cfg is None:
        logger.warning("load_summary: unknown domain %r", domain)
        return {}

    summary_path = site_dir / "analysis" / cfg.summary_file
    if not summary_path.exists():
        return {}

    try:
        data = json.loads(summary_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("load_summary: could not read %s: %s", summary_path, exc)
        return {}

    if not isinstance(data, dict):
        logger.warning("load_summary: expected dict, got %s", type(data).__name__)
        return {}

    return data


# ---------------------------------------------------------------------------
# Detection loading
# ---------------------------------------------------------------------------

def load_detections(site_dir: Path, domain: str) -> list[dict[str, Any]]:
    """
    Load and return the detections list for the given domain.

    Returns [] when:
      - The domain is unknown.
      - The detections file does not exist.
      - The file is not valid JSON.
      - The file contains something other than a JSON array.
    """
    cfg = DOMAIN_CONFIGS.get(domain)
    if cfg is None:
        logger.warning("load_detections: unknown domain %r", domain)
        return []

    detections_path = site_dir / "analysis" / cfg.detections_file
    if not detections_path.exists():
        return []

    try:
        data = json.loads(detections_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("load_detections: could not read %s: %s", detections_path, exc)
        return []

    if not isinstance(data, list):
        logger.warning("load_detections: expected list, got %s", type(data).__name__)
        return []

    return data


# ---------------------------------------------------------------------------
# Cross-domain aggregation helpers
# ---------------------------------------------------------------------------

def load_all_detections(
    site_dir: Path,
    domains: list[str] | None = None,
) -> list[dict[str, Any]]:
    """
    Load detections for one or more domains and tag each record with a 'domain'
    key (the domain key string, e.g. 'methane').

    Also derives centroid_lat / centroid_lon for records that store geometry
    but don't have pre-computed centroid fields (methane is the only domain
    where centroid is NOT in to_dict() output — it must be derived from
    geometry.coordinates when the geometry is a Point).

    Returns a flat list, all domains merged.
    """
    if domains is None:
        domains = DOMAIN_ORDER

    result: list[dict[str, Any]] = []
    for domain in domains:
        records = load_detections(site_dir, domain)
        for rec in records:
            rec = dict(rec)  # shallow copy so we don't mutate the parsed JSON
            rec["domain"] = domain
            # Derive centroid for methane (Point geometry, no pre-computed field).
            if "centroid_lat" not in rec or rec.get("centroid_lat") is None:
                rec["centroid_lat"], rec["centroid_lon"] = _centroid_from_geometry(
                    rec.get("geometry")
                )
            result.append(rec)
    return result


def _centroid_from_geometry(geometry: Any) -> tuple[float | None, float | None]:
    """
    Extract (lat, lon) from a GeoJSON geometry dict.

    Handles Point (coordinates: [lon, lat]) and Polygon
    (coordinates: [[[lon, lat], ...]] — outer ring centroid).

    Returns (None, None) when geometry is absent or malformed.
    """
    if not isinstance(geometry, dict):
        return None, None

    geom_type = geometry.get("type", "")
    coords = geometry.get("coordinates")

    if geom_type == "Point" and isinstance(coords, (list, tuple)) and len(coords) >= 2:
        return float(coords[1]), float(coords[0])  # lat, lon

    if geom_type == "Polygon" and isinstance(coords, (list, tuple)) and coords:
        outer = coords[0]
        if outer:
            lons = [c[0] for c in outer if len(c) >= 2]
            lats = [c[1] for c in outer if len(c) >= 2]
            if lats and lons:
                return sum(lats) / len(lats), sum(lons) / len(lons)

    return None, None


# ---------------------------------------------------------------------------
# Review-state sidecar helpers
# These are the ONLY functions that touch <analysis>/<domain>_review.json.
# The detection JSON files are NEVER modified by any of these functions.
# ---------------------------------------------------------------------------

def _review_sidecar_path(site_dir: Path, domain: str) -> Path:
    """Return the canonical path for the domain sidecar review JSON."""
    return site_dir / "analysis" / f"{domain}_review.json"


def load_review_states(site_dir: Path, domain: str) -> dict[str, dict]:
    """
    Return the ``states`` sub-dict from the sidecar review JSON for this
    site+domain. Empty dict if the file is absent or unparseable. Never raises.
    """
    sidecar_path = _review_sidecar_path(site_dir, domain)
    if not sidecar_path.exists():
        return {}
    try:
        data = json.loads(sidecar_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("load_review_states: could not read %s: %s", sidecar_path, exc)
        return {}
    if not isinstance(data, dict):
        logger.warning("load_review_states: expected dict at root, got %s", type(data).__name__)
        return {}
    states = data.get("states", {})
    if not isinstance(states, dict):
        logger.warning("load_review_states: 'states' key is not a dict in %s", sidecar_path)
        return {}
    return states


def update_review_state(
    site_dir: Path,
    domain: str,
    detection_id: str,
    *,
    status: Literal["approved", "rejected", "pending"],
    reviewer: str,
    notes: str = "",
    summary_for_seed: dict | None = None,
) -> dict:
    """
    Update the sidecar review JSON: push the existing state (if any) onto
    history, then overwrite with the new state.

    If the sidecar file does not exist yet, create it with the
    site_id/tenant_id/mission_id seeded from summary_for_seed (so the audit
    trail records which mission this applied to).

    Atomic write: write to a .tmp file then os.replace() to avoid half-written
    JSON if the operator's machine crashes mid-write.

    Returns the new state dict.

    IMPORTANT: This function never modifies any detection JSON file.
    """
    sidecar_path = _review_sidecar_path(site_dir, domain)
    tmp_path = sidecar_path.with_suffix(".tmp")

    # Load or initialise the top-level document.
    doc: dict[str, Any]
    if sidecar_path.exists():
        try:
            doc = json.loads(sidecar_path.read_text(encoding="utf-8"))
            if not isinstance(doc, dict):
                doc = {}
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("update_review_state: could not parse %s (%s); reinitialising.", sidecar_path, exc)
            doc = {}
    else:
        doc = {}

    # Seed top-level metadata from summary when the document is new.
    if "schema_version" not in doc:
        seed = summary_for_seed or {}
        doc["site_id"] = seed.get("site_id", "")
        doc["tenant_id"] = seed.get("tenant_id", "")
        doc["mission_id"] = seed.get("mission_id", "")
        doc["schema_version"] = _REVIEW_SCHEMA_VERSION

    # Ensure states dict exists.
    if "states" not in doc or not isinstance(doc["states"], dict):
        doc["states"] = {}

    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Push the current state (if any) onto the history list before overwriting.
    existing = doc["states"].get(detection_id)
    history: list[dict] = []
    if existing is not None:
        # Carry forward any pre-existing history entries.
        history = list(existing.get("history", []))
        # Snapshot the current (pre-update) state into history.
        history_entry = {
            "status": existing.get("status", "pending"),
            "reviewer": existing.get("reviewer", ""),
            "reviewed_at_utc": existing.get("reviewed_at_utc", ""),
            "notes": existing.get("notes", ""),
        }
        history.append(history_entry)

    new_state: dict[str, Any] = {
        "status": status,
        "reviewer": reviewer,
        "reviewed_at_utc": now_utc,
        "notes": notes,
        "history": history,
    }

    doc["states"][detection_id] = new_state

    # Atomic write: tmp then os.replace.
    try:
        # Ensure the analysis/ directory exists before attempting the write.
        # The pipeline normally creates it earlier, but update_review_state must
        # not assume that — the review UI can call it on a fresh tmp_path.
        tmp_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path.write_text(json.dumps(doc, indent=2, sort_keys=False), encoding="utf-8")
        os.replace(tmp_path, sidecar_path)
    except OSError as exc:
        logger.error("update_review_state: failed to write %s: %s", sidecar_path, exc)
        # Clean up tmp if it exists.
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise

    # Emit audit log event after the successful atomic write.
    _prior_status = (
        existing.get("status", "pending") if existing is not None else "pending"
    )
    _audit_emit(
        site_dir=site_dir,
        event_type="review.state_changed",
        severity="notice",
        tenant_id=doc.get("tenant_id", ""),
        site_id=doc.get("site_id", ""),
        mission_id=doc.get("mission_id", ""),
        domain="frontend",
        actor=f"reviewer:{reviewer}",
        details={
            "detection_id": detection_id,
            "domain": domain,
            "prior_status": _prior_status,
            "new_status": status,
            "reviewer": reviewer,
            "notes": notes,
        },
    )

    return new_state


def get_review_status(states: dict[str, dict], detection_id: str) -> str:
    """
    Return the current status for a detection_id, defaulting to 'pending'
    when the detection isn't in the states dict.
    """
    entry = states.get(detection_id)
    if entry is None:
        return "pending"
    return str(entry.get("status", "pending"))


__all__ = [
    "discover_sites",
    "load_summary",
    "load_detections",
    "load_all_detections",
    "load_review_states",
    "update_review_state",
    "get_review_status",
]
