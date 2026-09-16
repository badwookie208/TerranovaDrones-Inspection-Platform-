"""The confirmed-location list: one row per inspector-confirmed location.

Zeitview's "Module Anomaly List" is a landscape table, one row per module,
with the electrical address and peak / base / delta temperatures. Ours is
the same shape over what the platform can vouch for: rank, the inspector's
class and tier, the circuit where an as-built exists, the coordinate, ΔT,
peak and base, the suggested action. It lists EVERY eligible confirmed
location, not only the top-N the findings section shows with crops — the
outsider review of 2026-09-16 found the 150-entry list read as the whole
confirmed set while the counts page recorded 289.

Two outputs from one row list:
* landscape pages inside the PDF (ADR-0035 D1: the PDF is the unit of
  egress; nothing else is packaged);
* `screening-list.xlsx` beside the bundle as a BUILD ARTEFACT, for an
  operator to hand over on request. It carries the same rows and nothing
  the PDF does not.

⛔ No money, no kW, no count column: the rows are the entries the claim
gates already passed (`assert_no_money_or_count` runs on them).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence

XLSX_NAME = "screening-list.xlsx"

COLUMNS = ("Rank", "Class", "Tier", "Circuit", "Latitude", "Longitude",
           "dT (K)", "Peak (C)", "Base (C)", "Below class floor", "Suggested action")


@dataclass(frozen=True)
class ListRow:
    rank: int
    class_name: str
    class_slug: str
    tier_index: int
    tier_name: str
    circuit: str
    lat: Optional[float]
    lon: Optional[float]
    delta_t_k: Optional[float]
    peak_c: Optional[float]
    base_c: Optional[float]
    below_floor: bool
    action: str

    def cells(self) -> list:
        return [self.rank, self.class_name, f"{self.tier_index} — {self.tier_name}",
                self.circuit, self.lat, self.lon, self.delta_t_k, self.peak_c,
                self.base_c, "yes" if self.below_floor else "", self.action]


def list_rows(entries: Sequence, *, cards: dict, detections: Optional[dict] = None,
              tiers_fallback=None) -> list[ListRow]:
    """Rows in rank order. Temperatures are read from the detection record
    joined by id, then by module_id (ids do not survive a re-detect)."""
    from tnv.screening import delta_t_basis_note
    from tnv.screening_tiers import TIERS, display_name
    detections = detections or {}
    by_module: dict = {}
    for d in detections.values():
        m = str(d.get("module_id") or "")
        if m:
            by_module[m] = None if m in by_module else d
    by_module = {k: v for k, v in by_module.items() if v is not None}
    rows = []
    for e in entries:
        det = detections.get(getattr(e, "detection_id", None)) or \
            (by_module.get(str(e.module_id)) if getattr(e, "module_id", None) else None) or {}
        card = cards.get(e.verdict_class or "")
        tier = card.tier if card else (tiers_fallback or TIERS[1])
        rows.append(ListRow(
            rank=int(e.rank), class_name=display_name(e.verdict_class, cards),
            class_slug=str(e.verdict_class or ""),
            tier_index=tier.index, tier_name=tier.name,
            circuit=str(getattr(e, "asset_address", None) or ""),
            lat=(round(float(e.lat), 6) if e.lat is not None else None),
            lon=(round(float(e.lon), 6) if e.lon is not None else None),
            delta_t_k=(round(float(e.delta_t_c), 1) if e.delta_t_c is not None else None),
            peak_c=(round(float(det["peak_temp_c"]), 1) if det.get("peak_temp_c") is not None else None),
            base_c=(round(float(det["baseline_temp_c"]), 1) if det.get("baseline_temp_c") is not None else None),
            below_floor=bool(delta_t_basis_note(e)),
            action=str(e.recommended_action or "inspect"),
        ))
    return rows


def write_xlsx(rows: Sequence[ListRow], out_path: "str | Path", *,
               site_name: str, flight_date: str, note: str) -> Path:
    """The same rows as a workbook, with the document's not-a-census note on
    a second sheet so the file cannot travel without it."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Confirmed locations"
    ws.append(list(COLUMNS))
    for col in range(1, len(COLUMNS) + 1):
        c = ws.cell(row=1, column=col)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="0E3B46")
        c.alignment = Alignment(horizontal="left", vertical="center")
    for r in rows:
        ws.append(r.cells())
    widths = (6, 26, 26, 30, 12, 13, 8, 9, 9, 10, 46)
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"

    about = wb.create_sheet("About this list")
    about.column_dimensions["A"].width = 110
    for line in (f"Thermal screening — {site_name} — flight {flight_date}",
                 "One row per inspector-confirmed location, in the platform's confidence order.",
                 note,
                 "No energy or revenue figure is stated; no count of the array is implied.",
                 "Positions are metre-grade GPS without RTK; use the coordinate to reach the "
                 "row, and the crops in the PDF to identify the module."):
        about.append([line])
    out_path = Path(out_path)
    wb.save(str(out_path))
    return out_path


__all__ = ["COLUMNS", "ListRow", "XLSX_NAME", "list_rows", "write_xlsx"]
