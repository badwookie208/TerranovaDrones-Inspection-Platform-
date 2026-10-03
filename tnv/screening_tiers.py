"""The three priority tiers a customer reads, derived from the class config.

The screening report groups every anomaly class into one of three tiers,
the shape the customer asked for (2026-09-16, "something like Zeitview's
reports"). The tier is a customer-facing URGENCY scale and is DERIVED here
from the two axes `config/iec_thresholds.toml` already keeps — production
loss (`severity`) and fire risk (`danger_rank`) — rather than stored as a
third field that could drift from either.

The rule, applied uniformly to every class:

    severity == "High"  OR  danger_rank <= 2  ->  Remediation Recommended
    severity in {"Medium-High", "Medium"}     ->  Monitor and Remediate
    severity == "Low"                         ->  Long-term Monitoring

⚠️ The union in the first line is deliberate. Urgency is driven by EITHER
axis at its top: an outage is danger_rank 5 (nothing to burn) and still needs
a truck because the loss is total; a multi-cell hotspot is severity Medium
and still needs a truck because a live cell is driving heat into the
laminate (danger_rank 2). The platform's P0–P3 pill in `tnv/classify.py`
ranks on `danger_rank` ALONE, so the pill and the tier disagree on exactly
those classes — on purpose, and the definitions page says so.

⛔ Classes with an unknown severity FAIL CLOSED to Monitor and Remediate
rather than to "not a work order": a class the config forgot to rank must not
read as harmless.

The customer prose for each class (display name, description, remediation)
lives in `config/anomaly_class_cards.toml`; the typical loss per module is
`production_derate * 100`, computed at render so it cannot drift from the
number `tnv/production_loss.py` multiplies by.
"""
from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

_REPO_ROOT = Path(__file__).resolve().parents[1]
_THRESHOLDS = _REPO_ROOT / "config" / "iec_thresholds.toml"
_CARDS = _REPO_ROOT / "config" / "anomaly_class_cards.toml"


@dataclass(frozen=True)
class Tier:
    key: str
    index: int          # 1..3, the number printed in the pill
    name: str
    definition: str
    css: str            # the pill class in the template


REMEDIATION_RECOMMENDED = Tier(
    "remediation_recommended", 1, "Remediation Recommended",
    "Dispatch a technician in the current maintenance cycle. Either the "
    "module or circuit is producing nothing, or the finding carries a safety "
    "concern that should not wait.",
    "t1")
MONITOR_AND_REMEDIATE = Tier(
    "monitor_and_remediate", 2, "Monitor and Remediate",
    "A defect with a measurable production effect. Plan the repair into the "
    "next scheduled O&M window; re-inspect if that window is far off.",
    "t2")
LONG_TERM_MONITORING = Tier(
    "long_term_monitoring", 3, "Long-term Monitoring",
    "Not a work order. Track at the next inspection; act only if it grows or "
    "is confirmed as something else.",
    "t3")

TIERS: tuple[Tier, ...] = (REMEDIATION_RECOMMENDED, MONITOR_AND_REMEDIATE,
                           LONG_TERM_MONITORING)

_HIGH = "high"
_MIDDLE = {"medium-high", "medium"}
_LOW = "low"


def tier_for(entry: dict) -> Tier:
    """The tier for one `[anomaly_classes.<slug>]` table."""
    sev = str(entry.get("severity") or "").strip().lower()
    try:
        danger = int(entry.get("danger_rank"))
    except (TypeError, ValueError):
        danger = None
    if sev == _HIGH or (danger is not None and danger <= 2):
        return REMEDIATION_RECOMMENDED
    if sev in _MIDDLE:
        return MONITOR_AND_REMEDIATE
    if sev == _LOW:
        return LONG_TERM_MONITORING
    # Unranked -> fail closed to "plan a repair", never to "ignore".
    return MONITOR_AND_REMEDIATE


@dataclass(frozen=True)
class ClassCard:
    slug: str
    display_name: str
    description: str
    remediation: str
    tier: Tier
    #: `production_derate * 100`, or None when the class carries no derate.
    loss_per_module_pct: Optional[float]
    #: The ΔT at which the class is defined to begin, from the thresholds.
    delta_t_floor_k: Optional[float]

    @property
    def loss_text(self) -> str:
        if self.loss_per_module_pct is None:
            return "Not stated."
        if self.loss_per_module_pct == 0:
            return ("0 % — no production loss is claimed for this category.")
        pct = self.loss_per_module_pct
        s = f"{pct:.0f}" if float(pct).is_integer() else f"{pct:.1f}"
        return (f"{s} % of the module's output. Typical value for this defect "
                "type from the platform's classification table; not a "
                "measurement of this module or this site.")


def load_class_cards(thresholds_path: Path = _THRESHOLDS,
                     cards_path: Path = _CARDS) -> dict[str, ClassCard]:
    """Every class that has BOTH a threshold entry and customer copy.

    ⛔ A class present in the thresholds but missing from the cards file is
    RAISED, not skipped: skipping would let the report silently drop a class
    from its definitions while still counting it in the tables.
    `reflection_artifact` is the one exception — severity Reject, withheld
    from every deliverable — and is never a card.
    """
    live = tomllib.loads(thresholds_path.read_text(encoding="utf-8")).get(
        "anomaly_classes") or {}
    copy = tomllib.loads(cards_path.read_text(encoding="utf-8")).get(
        "anomaly_classes") or {}
    out: dict[str, ClassCard] = {}
    missing = []
    for slug, entry in live.items():
        if str(entry.get("severity") or "").strip().lower() == "reject":
            continue
        card = copy.get(slug)
        if not card:
            missing.append(slug)
            continue
        derate = entry.get("production_derate")
        floor = entry.get("delta_t_c_min")
        out[slug] = ClassCard(
            slug=slug,
            display_name=str(card.get("display_name") or slug),
            description=str(card.get("description") or ""),
            remediation=str(card.get("remediation") or ""),
            tier=tier_for(entry),
            loss_per_module_pct=(round(float(derate) * 100.0, 1)
                                 if derate is not None else None),
            delta_t_floor_k=(float(floor) if floor is not None else None),
        )
    if missing:
        raise KeyError(
            "config/anomaly_class_cards.toml has no card for: %s. Every "
            "deliverable class needs customer copy, or the report counts a "
            "class it never defines." % ", ".join(sorted(missing)))
    return out


def display_name(slug: Optional[str], cards: dict[str, ClassCard]) -> str:
    """The customer-facing name, or the slug opened up when there is no card."""
    if not slug:
        return "Thermal anomaly"
    c = cards.get(slug)
    if c:
        return c.display_name
    pretty = slug.replace("_", " ")
    return pretty[:1].upper() + pretty[1:]


__all__ = ["Tier", "TIERS", "REMEDIATION_RECOMMENDED", "MONITOR_AND_REMEDIATE",
           "LONG_TERM_MONITORING", "tier_for", "ClassCard", "load_class_cards",
           "display_name"]
