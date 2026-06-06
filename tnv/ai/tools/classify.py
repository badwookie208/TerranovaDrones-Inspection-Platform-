"""Anomaly re-categorisation tool (side-effect).

PR δ''.2 of the adaptive-assistant arc. The model invokes this when
the operator says things like "this finding is mis-classified;
change it to bypass_diode". **Side-effect tool** — rewrites the
site's ``analysis/anomalies.json`` to change one anomaly's
``class_slug`` + ``class_name`` (+ optional ``severity`` override).

The panel layer (PR δ''.3) is responsible for the operator-approval
modal before this tool runs; the ``approved_by_operator`` flag in
the :data:`tnv.ai.tools.AI_ASSISTANCE_TOOL_CALL` audit event
records the approval traversal.

Cloud-egress gate: only available against ``public`` +
``farmer_confidential`` sensitivity classes. Re-categorising a
substation / methane anomaly via a cloud LLM is a compliance gate
this PR doesn't open.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from ._types import ToolDef

logger = logging.getLogger(__name__)

#: Tool name for the registry / Anthropic SDK.
RECATEGORISE_TOOL_NAME = "classify.recategorise"


def recategorise_tool(
    site_dir: str,
    *,
    anomaly_id: str,
    new_class_slug: str,
    new_class_name: str | None = None,
    new_severity: str | None = None,
) -> dict:
    """Re-classify one anomaly in *site_dir*'s ``analysis/anomalies.json``.

    Reads the JSON, finds the anomaly whose ``id`` matches
    *anomaly_id*, updates ``class_slug`` (+ optional
    ``class_name`` / ``severity``), and writes the JSON back. Pure
    in-place mutation of the one matching record — every other
    field on the anomaly + every other anomaly is untouched.

    Returns a dict with ``status`` (``"ok"`` / ``"not_found"`` /
    ``"file_missing"`` / ``"write_failed"``), ``anomaly_id``,
    ``old_class_slug``, ``new_class_slug``, ``wrote_file`` (bool),
    and ``site_id``. The audit-event summariser surfaces these so
    compliance reviewers can trace what changed.

    Side-effect: mutates a customer-owned file on disk. The panel
    must require operator approval before invoking this tool.
    """
    path = Path(site_dir) / "analysis" / "anomalies.json"
    if not path.is_file():
        return {
            "status": "file_missing",
            "anomaly_id": anomaly_id,
            "old_class_slug": None,
            "new_class_slug": new_class_slug,
            "wrote_file": False,
            "site_id": Path(site_dir).name,
        }
    try:
        with open(path, encoding="utf-8") as f:
            anomalies = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning(
            "recategorise_tool: could not read %s: %s", path, exc
        )
        return {
            "status": "read_failed",
            "anomaly_id": anomaly_id,
            "old_class_slug": None,
            "new_class_slug": new_class_slug,
            "wrote_file": False,
            "site_id": Path(site_dir).name,
        }
    if not isinstance(anomalies, list):
        return {
            "status": "malformed_anomalies_json",
            "anomaly_id": anomaly_id,
            "old_class_slug": None,
            "new_class_slug": new_class_slug,
            "wrote_file": False,
            "site_id": Path(site_dir).name,
        }

    old_class_slug = None
    for record in anomalies:
        if not isinstance(record, dict):
            continue
        if record.get("id") != anomaly_id:
            continue
        old_class_slug = record.get("class_slug")
        record["class_slug"] = new_class_slug
        if new_class_name is not None:
            record["class_name"] = new_class_name
        if new_severity is not None:
            record["severity"] = new_severity
        break
    else:
        return {
            "status": "not_found",
            "anomaly_id": anomaly_id,
            "old_class_slug": None,
            "new_class_slug": new_class_slug,
            "wrote_file": False,
            "site_id": Path(site_dir).name,
        }

    try:
        path.write_text(json.dumps(anomalies, indent=2), encoding="utf-8")
    except OSError as exc:
        logger.warning(
            "recategorise_tool: could not write %s: %s", path, exc
        )
        return {
            "status": "write_failed",
            "anomaly_id": anomaly_id,
            "old_class_slug": old_class_slug,
            "new_class_slug": new_class_slug,
            "wrote_file": False,
            "site_id": Path(site_dir).name,
        }

    return {
        "status": "ok",
        "anomaly_id": anomaly_id,
        "old_class_slug": old_class_slug,
        "new_class_slug": new_class_slug,
        "wrote_file": True,
        "site_id": Path(site_dir).name,
    }


def _summarise_recategorise(outputs: dict) -> dict:
    """Audit summary: status + IDs + old/new class. Captures
    everything compliance needs to verify the side-effect ran as
    expected; no full anomaly payload."""
    return {
        "status": outputs.get("status", ""),
        "anomaly_id": outputs.get("anomaly_id", ""),
        "old_class_slug": outputs.get("old_class_slug"),
        "new_class_slug": outputs.get("new_class_slug", ""),
        "wrote_file": outputs.get("wrote_file", False),
        "site_id": outputs.get("site_id", ""),
    }


RECATEGORISE_TOOL = ToolDef(
    name=RECATEGORISE_TOOL_NAME,
    description=(
        "Re-classify one anomaly in the site's anomalies.json. "
        "Side-effect: rewrites the file on disk. Use only when "
        "the operator has explicitly confirmed the change."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "site_dir": {
                "type": "string",
                "description": "Absolute path to the inspection site directory.",
            },
            "anomaly_id": {
                "type": "string",
                "description": "The anomaly's `id` field (e.g. 'A-001').",
            },
            "new_class_slug": {
                "type": "string",
                "description": "The new class_slug to assign (e.g. 'bypass_diode').",
            },
            "new_class_name": {
                "type": ["string", "null"],
                "description": "Optional new human-readable class name.",
            },
            "new_severity": {
                "type": ["string", "null"],
                "enum": ["Low", "Medium", "High", "Critical", None],
                "description": "Optional severity override.",
            },
        },
        "required": ["site_dir", "anomaly_id", "new_class_slug"],
    },
    callable=recategorise_tool,
    allowed_sensitivity_classes=(
        "public",
        "farmer_confidential",
    ),
    side_effects=True,
    summarise_output=_summarise_recategorise,
)
