from __future__ import annotations

"""Anthropic JSON-coerce pass for inconsistent vendor PDF layouts.

When the native + OCR + heuristics passes can't find structured
findings in a page (no recognised table, no component-ID regex hits),
the orchestrator can optionally ask Claude to coerce the page text
into the Finding JSON schema. This is the last-chance tier in the
extraction fallback — it catches reports written as free prose, or
ones with vendor-specific column names we don't yet know.

The Anthropic SDK dep is **not** pinned in :file:`requirements.txt`
yet — full chat lands in PR F. This module lazy-imports
:mod:`anthropic` and probes for ``ANTHROPIC_API_KEY``; if either is
absent, :func:`is_available` returns False and the orchestrator
silently skips this tier. That keeps PR C shippable without forcing
the Anthropic decision now.
"""

import json
import logging
import os
from functools import lru_cache

from tnv.customer_pdf.schema import Finding, FindingSource

logger = logging.getLogger(__name__)


_DEFAULT_MODEL = "claude-sonnet-4-6"
_DEFAULT_MAX_TOKENS = 4096


_SYSTEM_PROMPT = """You extract structured inspection findings from
customer-supplied PDF text. Return a JSON array of findings; each
finding is an object with these fields (omit any field you can't
extract — never invent data):

  component_id    string (e.g. "INV-03/STR-12/MOD-08", "Panel A-14")
  component_type  string ("panel" | "module" | "string" | ...)
  defect_type    string ("bypass diode", "hot spot", "PID", ...)
  severity       string ("critical" | "high" | "warning" | "info")
  delta_t_c      number (temperature delta in Celsius)
  latitude       number (decimal degrees, WGS84)
  longitude      number (decimal degrees, WGS84)
  timestamp      string (ISO 8601 if possible)
  notes          string (one-line summary of the finding's context)

Return ONLY the JSON array, no commentary. Return `[]` when the page
doesn't appear to contain inspection findings."""


@lru_cache(maxsize=1)
def is_available() -> bool:
    """True iff :mod:`anthropic` is importable AND
    ``ANTHROPIC_API_KEY`` is set. Cached so the orchestrator can
    decide once per process."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return False
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    return True


def coerce_text_to_findings(
    text: str,
    *,
    model: str = _DEFAULT_MODEL,
    max_tokens: int = _DEFAULT_MAX_TOKENS,
) -> list[Finding]:
    """Send ``text`` to Claude with the Finding JSON-schema prompt;
    return the parsed findings.

    Never raises — falls back to ``[]`` on API failure, JSON parse
    error, or unavailability. Logs at ``warning`` so the operator can
    inspect the run output.

    Every Finding returned carries ``source=FindingSource.CUSTOMER_PDF``
    — provenance is stamped here, not in the model. The model is
    trusted to extract data but never to assign provenance.
    """
    if not is_available() or not text.strip():
        return []
    try:
        import anthropic
    except ImportError:  # pragma: no cover — already gated by is_available
        return []

    try:
        client = anthropic.Anthropic()
        response = client.messages.create(
            model=model,
            max_tokens=max_tokens,
            system=_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": text}],
        )
    except Exception as exc:
        logger.warning("coerce_text_to_findings: Anthropic call failed: %s", exc)
        return []

    body = "".join(
        block.text
        for block in (response.content or [])
        if getattr(block, "type", "") == "text" and getattr(block, "text", None)
    ).strip()
    return _parse_response(body)


def _parse_response(body: str) -> list[Finding]:
    if not body:
        return []
    # The prompt asks for a bare JSON array; the model sometimes
    # wraps it in a code fence — strip if present.
    if body.startswith("```"):
        body = body.strip("`").lstrip("json").strip()

    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        logger.warning("coerce_text_to_findings: response was not JSON: %s", exc)
        return []
    if not isinstance(payload, list):
        return []

    findings: list[Finding] = []
    for entry in payload:
        if not isinstance(entry, dict):
            continue
        findings.append(_dict_to_finding(entry))
    return findings


def _dict_to_finding(entry: dict) -> Finding:
    from tnv.customer_pdf.schema import Coordinates

    readings: dict[str, float] = {}
    dt = entry.get("delta_t_c")
    if isinstance(dt, (int, float)):
        readings["delta_t_c"] = float(dt)

    coordinates: Coordinates | None = None
    lat = entry.get("latitude")
    lon = entry.get("longitude")
    if isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
        coordinates = Coordinates(x=float(lon), y=float(lat), crs="EPSG:4326")

    return Finding.new(
        source=FindingSource.CUSTOMER_PDF,
        component_id=str(entry.get("component_id") or ""),
        component_type=str(entry.get("component_type") or ""),
        defect_type=str(entry.get("defect_type") or ""),
        severity=str(entry.get("severity") or ""),
        readings=readings,
        timestamp=str(entry.get("timestamp") or ""),
        coordinates=coordinates,
        notes=str(entry.get("notes") or ""),
    )
