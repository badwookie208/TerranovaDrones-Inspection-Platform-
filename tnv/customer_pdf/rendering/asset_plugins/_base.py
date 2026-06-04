from __future__ import annotations

"""Asset plugin protocol + shared marker primitives.

The plugin's job is per-component-type marker rendering — how a
"panel" looks vs how a "string" looks for solar; how a "bay" looks
vs how a "transformer" looks for substation. The orchestrator
walks findings and calls the plugin per finding.

Two visual axes for every marker:

1. **Color** — driven by severity via :class:`SeverityPalette`.
2. **Source distinction** — :data:`FindingSource.CUSTOMER_PDF`
   gets an *outline* marker + a small "C" badge; :data:`FindingSource.
   OWN_INSPECTION` gets a *filled* marker. This is the non-negotiable
   provenance discipline from the brief — a customer-supplied finding
   must never appear unattributed.

UNRESOLVED findings (no resolver tier succeeded) get a diamond
overlay regardless of source so the operator can manually place them.

DISMISSED findings (PR #80, follow-on to PR #79's review_state) get
a grey diagonal "✗" cross overlay. The marker still draws so the
customer can see what was reviewed — transparency over silent
omission — but the cross signals "looked, decided this isn't a
defect."
"""

from typing import Protocol

from PIL import ImageDraw, ImageFont

from tnv.customer_pdf.rendering.palette import SeverityPalette
from tnv.customer_pdf.schema import (
    ConfidenceTier,
    Finding,
    FindingSource,
    ReviewState,
)


_BADGE_BG = (255, 255, 255)
_BADGE_TEXT = (27, 42, 74)  # NAVY
_LABEL_HALO = (255, 255, 255)
_LABEL_TEXT = (27, 42, 74)
_DISMISSED_COLOR = (130, 130, 130)
_DISMISSED_HALF = 12
_DISMISSED_LINE_WIDTH = 3


class AssetPlugin(Protocol):
    """Subclass / implementation contract.

    Implementations live under ``rendering/asset_plugins/<vertical>.py``
    and get wired into :func:`plugin_for_vertical`.
    """

    name: str

    def render_marker(
        self,
        draw: ImageDraw.ImageDraw,
        x_px: int,
        y_px: int,
        finding: Finding,
        palette: SeverityPalette,
        font: ImageFont.ImageFont,
    ) -> None: ...


# ---------------------------------------------------------------------------
# Primitive drawing helpers — shared by every plugin
# ---------------------------------------------------------------------------


def draw_filled_square(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    color: tuple[int, int, int],
    half: int,
    *,
    outline: tuple[int, int, int] = _LABEL_TEXT,
    outline_width: int = 2,
) -> None:
    draw.rectangle(
        [x - half, y - half, x + half, y + half],
        fill=color,
        outline=outline,
        width=outline_width,
    )


def draw_outline_square(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    color: tuple[int, int, int],
    half: int,
    *,
    outline_width: int = 3,
) -> None:
    """Hollow square — visual marker for customer_pdf findings."""
    draw.rectangle(
        [x - half, y - half, x + half, y + half],
        outline=color,
        width=outline_width,
    )


def draw_source_badge(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    finding: Finding,
    font: ImageFont.ImageFont,
) -> None:
    """For customer_pdf findings, draw a small "C" badge above the
    marker so the source is identifiable at glance distance."""
    if finding.source != FindingSource.CUSTOMER_PDF:
        return
    badge_w, badge_h = 14, 14
    bx0 = x + 6
    by0 = y - 18
    draw.rectangle(
        [bx0, by0, bx0 + badge_w, by0 + badge_h],
        fill=_BADGE_BG,
        outline=_BADGE_TEXT,
        width=1,
    )
    draw.text((bx0 + 3, by0 + 1), "C", fill=_BADGE_TEXT, font=font)


def draw_unresolved_flag(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    finding: Finding,
    palette: SeverityPalette,
) -> None:
    """Diamond overlay for UNRESOLVED findings, regardless of source.
    Catches the operator's eye for manual-placement candidates."""
    if finding.confidence_tier != ConfidenceTier.UNRESOLVED:
        return
    points = [(x, y - 10), (x + 10, y), (x, y + 10), (x - 10, y)]
    draw.polygon(points, outline=palette.unresolved, width=2)


def draw_dismissed_overlay(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    finding: Finding,
) -> None:
    """Grey diagonal ✗ cross for findings marked
    :attr:`ReviewState.DISMISSED` in the review panel.

    The marker itself still draws (audit-trail transparency — the
    customer can see what was inspected) but the cross signals
    "reviewed and waived" so the operator and the customer reading
    the deliverable both know it doesn't count against the defect
    tally.

    No-op for PENDING and CONFIRMED findings.
    """
    if finding.review_state != ReviewState.DISMISSED:
        return
    draw.line(
        [(x - _DISMISSED_HALF, y - _DISMISSED_HALF),
         (x + _DISMISSED_HALF, y + _DISMISSED_HALF)],
        fill=_DISMISSED_COLOR,
        width=_DISMISSED_LINE_WIDTH,
    )
    draw.line(
        [(x - _DISMISSED_HALF, y + _DISMISSED_HALF),
         (x + _DISMISSED_HALF, y - _DISMISSED_HALF)],
        fill=_DISMISSED_COLOR,
        width=_DISMISSED_LINE_WIDTH,
    )


def draw_label_text(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    text: str,
    font: ImageFont.ImageFont,
) -> None:
    """Component-ID text with a 1-pixel white halo for legibility on
    arbitrary ortho backgrounds."""
    if not text:
        return
    ox = x + 10
    oy = y - 8
    # Halo: render the same text 8 times at unit offsets in white,
    # then the real text on top in navy.
    for dx, dy in (
        (-1, 0), (1, 0), (0, -1), (0, 1),
        (-1, -1), (1, -1), (-1, 1), (1, 1),
    ):
        draw.text((ox + dx, oy + dy), text, fill=_LABEL_HALO, font=font)
    draw.text((ox, oy), text, fill=_LABEL_TEXT, font=font)
