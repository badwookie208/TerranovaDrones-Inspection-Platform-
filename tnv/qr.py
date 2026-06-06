"""Per-anomaly QR codes for the XLSX punchlist + PDF report
(unscoped customer-value item from the 2026-06-05 three-perspective
evaluation).

**The use case**: O&M crews dispatched against the punchlist scan
the QR with a phone camera to navigate to the anomaly's location.
The encoded payload is a ``geo:`` URI per RFC 5870 + Google Maps'
labelled-query extension; phone cameras open it in the system maps
app with the location pinned and the anomaly metadata as the pin
label.

Payload format::

    geo:<lat>,<lon>?q=<lat>,<lon>(<id> | <class> | <severity>)

The label parenthetical works on Android (Google Maps deep-link)
and degrades gracefully on iOS (Apple Maps strips the parenthetical
+ uses just the coords). Both platforms open the maps app with the
location pinned — the field-crew use case the evaluation flagged.

This module is pure-Python; no IO; never raises. Wraps the
``qrcode`` library (PR γ.5-of-camera-cal lineage: lazy import of
optional deps; surface failures as a sentinel return rather than a
crash). The :mod:`tnv.punchlist` XLSX export embeds PNG bytes per
row; :mod:`tnv.report`'s PDF template embeds inline base64 data
URIs in the per-anomaly detail block.
"""
from __future__ import annotations

import base64
import logging
from io import BytesIO
from typing import Any
from urllib.parse import quote

logger = logging.getLogger(__name__)

#: QR PNG box size in module units (one "box" = one black/white
#: cell in the QR grid). 4 produces a ~120×120 px PNG for the
#: typical ~50-byte ``geo:`` URI — large enough to scan reliably
#: from a phone camera at arm's length, small enough to embed
#: in an XLSX row without bloating the file.
DEFAULT_BOX_SIZE: int = 4

#: QR error-correction level. ``ERROR_CORRECT_M`` ≈ 15%
#: recoverable damage — handles smudges + partial occlusion
#: typical of a punchlist printed at a construction site without
#: bloating the QR's pixel count.
_DEFAULT_ERROR_CORRECT: int = 1  # qrcode.constants.ERROR_CORRECT_M

#: Compact label format. Pipes separate id / class / severity.
#: URL-encoded so spaces and special chars don't break the
#: ``geo:`` URI's query parsing. PR γ of YoY established the
#: pipe separator for the punchlist short identity.
_LABEL_TEMPLATE: str = "{id} | {class_slug} | {severity}"


def geo_uri_for_anomaly(anomaly: Any) -> str:
    """Build the ``geo:`` URI an anomaly's QR encodes.

    Reads lat / lon / id / class_slug / severity from *anomaly*
    (works for both :class:`tnv.classify.ClassifiedAnomaly`
    instances and raw dicts loaded from ``anomalies.json``).
    Returns an empty string when lat or lon are unparseable —
    callers (the XLSX + PDF exports) treat empty as "skip QR
    generation for this row" so a missing-coord anomaly doesn't
    break the export.

    Format::

        geo:<lat>,<lon>?q=<lat>,<lon>(<URL-encoded label>)

    Numbers formatted to 6 decimal places (~10 cm precision at
    mid-latitudes — sufficient for field-crew navigation; tighter
    precision adds bytes without adding actionable resolution).
    """
    lat = _attr_or_key(anomaly, "lat")
    lon = _attr_or_key(anomaly, "lon")
    try:
        lat_f = float(lat)
        lon_f = float(lon)
    except (TypeError, ValueError):
        return ""

    id_ = str(_attr_or_key(anomaly, "id") or "").strip()
    class_slug = str(_attr_or_key(anomaly, "class_slug") or "").strip()
    severity = str(_attr_or_key(anomaly, "severity") or "").strip()
    label = _LABEL_TEMPLATE.format(
        id=id_, class_slug=class_slug, severity=severity,
    )
    encoded_label = quote(label, safe="")
    return (
        f"geo:{lat_f:.6f},{lon_f:.6f}?q={lat_f:.6f},{lon_f:.6f}"
        f"({encoded_label})"
    )


def generate_qr_png(text: str, *, box_size: int = DEFAULT_BOX_SIZE) -> bytes:
    """Render *text* as a PNG QR code; return the raw PNG bytes.

    Returns ``b""`` when *text* is empty or when the ``qrcode``
    library isn't importable — the XLSX + PDF exports treat
    empty as "skip QR for this row" so a venv without ``qrcode``
    installed degrades gracefully (the rest of the export still
    runs).

    The :data:`box_size` parameter overrides
    :data:`DEFAULT_BOX_SIZE` when the caller wants a different
    pixel density (e.g. PDF wants a smaller QR than the XLSX
    embedded image).
    """
    if not text:
        return b""
    try:
        import qrcode  # lazy import — pinned in requirements.txt:103
    except ImportError:  # pragma: no cover — qrcode is pinned
        logger.warning("tnv.qr: qrcode not importable; returning empty PNG")
        return b""

    try:
        qr = qrcode.QRCode(
            version=None,
            error_correction=_DEFAULT_ERROR_CORRECT,
            box_size=box_size,
            border=1,
        )
        qr.add_data(text)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")
        buf = BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()
    except Exception:  # pragma: no cover — qrcode is well-behaved
        logger.exception("tnv.qr: PNG generation failed for %r", text[:40])
        return b""


def generate_qr_data_uri(text: str, *, box_size: int = DEFAULT_BOX_SIZE) -> str:
    """Convenience wrapper: PNG bytes → base64 ``data:`` URI for
    inline embedding in HTML templates (the PDF report's per-
    anomaly detail block).

    Returns an empty string when QR generation fails — the PDF
    template tests with ``{% if a.qr_data_uri %}`` so the
    surrounding ``<div>`` is skipped cleanly.
    """
    png = generate_qr_png(text, box_size=box_size)
    if not png:
        return ""
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")


def generate_qr_data_uri_for_anomaly(
    anomaly: Any, *, box_size: int = DEFAULT_BOX_SIZE,
) -> str:
    """Compose :func:`geo_uri_for_anomaly` +
    :func:`generate_qr_data_uri` into a one-call helper the PDF
    report renderer uses to enrich anomaly dicts with the inline
    QR before passing to the template."""
    return generate_qr_data_uri(
        geo_uri_for_anomaly(anomaly), box_size=box_size,
    )


def _attr_or_key(anomaly: Any, name: str) -> Any:
    """Read *name* from *anomaly* whether it's a dataclass
    instance or a dict. PR γ of YoY's tagger uses the same dual-
    shape access pattern for the same reason — the analyze
    pipeline passes ClassifiedAnomaly instances + the PDF
    renderer passes dicts loaded from anomalies.json.
    """
    if isinstance(anomaly, dict):
        return anomaly.get(name)
    return getattr(anomaly, name, None)


__all__ = [
    "DEFAULT_BOX_SIZE",
    "generate_qr_data_uri",
    "generate_qr_data_uri_for_anomaly",
    "generate_qr_png",
    "geo_uri_for_anomaly",
]
