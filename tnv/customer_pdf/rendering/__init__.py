"""Rendering layer (PR D of the customer_pdf arc).

Draws labels for resolved findings onto an orthomosaic raster.
Customer-PDF findings are visually distinguished from own-inspection
findings (outline marker vs filled marker + a "C" badge) so the
deliverable always shows the source tag at a glance — provenance
is non-negotiable per the brief.

Public API
----------

* :func:`render_labels_on_ortho(ortho_path, findings, out_dir)` —
  reads the GeoTIFF, draws labels via the chosen asset plugin
  (defaults to solar), writes annotated PNG + GeoTIFF copies into
  ``out_dir``. Returns the dict of output paths.

Pluggability
------------

Asset plugins live under ``rendering/asset_plugins/``. Each one
implements :class:`AssetPlugin` — for a given Finding, it knows how
to draw the right marker shape (panel / module square, string line,
substation bay rectangle, …). PR D ships the ``solar`` plugin; the
other verticals from the brief land later.
"""

from tnv.customer_pdf.rendering.ortho import render_labels_on_ortho
from tnv.customer_pdf.rendering.palette import SeverityPalette

__all__ = [
    "SeverityPalette",
    "render_labels_on_ortho",
]
