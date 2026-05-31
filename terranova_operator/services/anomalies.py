from __future__ import annotations

"""Filesystem-backed loader for the classified-anomaly punchlist.

Reads ``<site_dir>/analysis/anomalies.json`` produced by
:func:`tnv.analyze.run` and yields a list of ``ClassifiedAnomaly``
instances. Pure Python — no Qt dependency, no rasterio — so it can
be exercised under the regular pytest path and re-used by future
non-GUI consumers.

Missing or malformed file: returns an empty list and logs a warning;
this matches the operator wizard's needs (Review page shows "no
anomalies on record yet" rather than blowing up on a fresh site dir
where Process hasn't run).
"""

import json
import logging
from dataclasses import fields
from pathlib import Path

from tnv.classify import ClassifiedAnomaly

logger = logging.getLogger(__name__)


def anomalies_path(site_dir: Path) -> Path:
    return Path(site_dir) / "analysis" / "anomalies.json"


def load_anomalies(site_dir: Path) -> list[ClassifiedAnomaly]:
    path = anomalies_path(site_dir)
    if not path.is_file():
        return []
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("anomalies: could not read %s: %s", path, exc)
        return []

    if not isinstance(raw, list):
        logger.warning("anomalies: %s is not a JSON list", path)
        return []

    valid_keys = {f.name for f in fields(ClassifiedAnomaly)}
    out: list[ClassifiedAnomaly] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        try:
            scoped = {k: v for k, v in entry.items() if k in valid_keys}
            out.append(ClassifiedAnomaly(**scoped))
        except (TypeError, ValueError) as exc:
            logger.warning(
                "anomalies: skipping malformed entry in %s: %s", path, exc
            )
    return out


def summary_path(site_dir: Path) -> Path:
    return Path(site_dir) / "analysis" / "summary.json"


def load_summary(site_dir: Path) -> dict:
    path = summary_path(site_dir)
    if not path.is_file():
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("anomalies: could not read %s: %s", path, exc)
        return {}
    return data if isinstance(data, dict) else {}
