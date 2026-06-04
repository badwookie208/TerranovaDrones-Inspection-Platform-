from __future__ import annotations

"""Severity → color palette for label rendering.

Colors are hand-picked to align with the operator HMI's
:mod:`terranova_operator.theme` palette so deliverables that
reference both surfaces stay visually consistent. Kept in this
module (not imported from the operator) so the rendering layer
has no Qt dependency.
"""

from dataclasses import dataclass


_DEFAULT_PALETTE: dict[str, tuple[int, int, int]] = {
    "critical":         (192, 69, 69),    # DANGER red
    "high":             (216, 117, 49),   # orange (mid between DANGER + WARNING)
    "medium":           (232, 197, 71),   # WARNING amber
    "medium-high":      (224, 156, 60),   # bridge between high and medium
    "low":              (63, 167, 150),   # SUCCESS green-blue
    "info":             (94, 119, 167),   # BLUE-ish muted
    "warning":          (232, 163, 61),   # alt name for medium
    "":                 (130, 130, 130),  # unknown severity
}

_UNRESOLVED_COLOR: tuple[int, int, int] = (192, 69, 69)
"""Same as ``critical`` — UNRESOLVED findings need operator review
and the red flag makes them obvious in the deliverable."""


@dataclass(frozen=True)
class SeverityPalette:
    """Severity-string → RGB tuple lookup.

    Subclass / construct with a different ``mapping`` to override the
    defaults (e.g. customer-specific brand colors). The lookup is
    case-insensitive + whitespace-trimmed; unknown severities get the
    grey "unknown" color.
    """

    mapping: dict[str, tuple[int, int, int]] | None = None
    unresolved: tuple[int, int, int] = _UNRESOLVED_COLOR

    def color_for(self, severity: str) -> tuple[int, int, int]:
        normalised = (severity or "").strip().lower()
        table = self.mapping if self.mapping is not None else _DEFAULT_PALETTE
        return table.get(normalised, _DEFAULT_PALETTE[""])
