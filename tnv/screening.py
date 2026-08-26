"""The screening deliverable — a ranked, human-verified triage list.

Sells PRECISION, not completeness. The platform cannot claim to have found every
defect on a site (measured: of 115 modules with sub-module fault geometry, 103
produced no detection at all), so this deliverable never implies it did. What it
can stand behind is that everything in the list is real, because a human
confirmed each entry, and that the ordering is informative — measured on a random
holdout at 100% precision through the top 50 and 94.0% through the top 100.

See `docs/scoping/screening-product-2026-08-22.md`. D-SP2 (2026-08-23) routes this
through `deliverable_unpublishable/screening/` rather than the customer portal:
the publishability gate is a security boundary implemented three times and
double-gated server-side, and a screening pilot does not need that door opened.

⛔ **What this must never claim**, each enforced rather than assumed:

* **a count** — the list has a length the OWNER chose, not a total the detector
  produced. The count swings 42-64% with dedup tolerance;
* **a dollar figure** — 🔴 the pipeline EMITS one by default
  (`annual_revenue_loss_usd`), so absence here is a gate, not a property.
  :func:`assert_no_money_or_count` raises on any such field reaching an outbound
  row;
* **completeness** — `not_looked_for` is a required argument with no default, so
  a caller cannot omit the disclosure by forgetting it;
* **"the worst" faults** — these are the highest-RANKED entries in a list the
  model was able to produce. "Worst" is a completeness claim wearing a
  superlative, so the renderer never uses it;
* **that a human verdict promotes a component** — 🔴 added 2026-08-25. Until
  then `verdict == "confirmed"` was the ONLY eligibility test, so a confirmed
  `-scaffold` candidate was eligible for this document; the only thing holding
  it back was that `artifact_score=None` sorts unscored last, which is a sort
  order and not a gate. The operator answers *"is this thermal feature real?"*,
  which is not *"was this produced by a component whose constants were chosen to
  ship?"*. :data:`DELIVERABLE_STAGES` answers the second, at both entry points.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence

logger = logging.getLogger(__name__)

#: Subdirectory of `deliverable_unpublishable/`. Kept separate because that
#: directory's own README says "NOT FOR CUSTOMER DELIVERY" of the punch-list
#: exports — true of those, and NOT true of this document, which is deliberately
#: deliverable under narrower claims. Two artefacts, two statements.
SCREENING_SUBDIR = "screening"

#: Model stages a screening entry may carry. An ALLOW-LIST, checked per
#: "+"-joined component, and anything unrecognised is REFUSED.
#:
#: 🔴 This is deliberately NOT `tnv.detect._is_publishable_model_version`. That
#: requires every component to be `-prod`, and the whole premise of this
#: deliverable (D-SP2) is that it ships `-candidate` detections under a narrower
#: claim: a human confirmed each one. Gating on publishability would empty the
#: list — measured: block 087's 5,834 findings are all
#: `hotspot_unet-0.4.0-candidate` — and it would empty it SILENTLY, rendering as
#: "No findings were confirmed in this review".
#:
#: What is excluded is `-scaffold`: constants "chosen to MAKE A MEASUREMENT, not
#: to ship", in the words of the one component that carries it. A human verdict
#: on a scaffold candidate does not mean what a verdict on a trained detector's
#: output means — measured 2026-08-25, the sub-string rule's own candidates sit
#: on crops that are frequently two adjacent modules, so the operator may be
#: confirming a feature that belongs to a module they were not shown.
#:
#: ⛔ Do NOT "tighten" this into an allow-list of role prefixes (`refine:`,
#: `segment:`) — an unrecognised role would then be skipped, and a skipped
#: component is an ungated one. Same lesson, same words, as
#: `_is_publishable_model_version`.
DELIVERABLE_STAGES: frozenset = frozenset({"candidate", "shadow", "prod"})

#: Fields that would turn a triage list into a loss estimate or a census. Checked
#: by NAME across every outbound row: the pipeline populates these by default, so
#: the safe state has to be actively enforced.
FORBIDDEN_FIELDS: tuple = (
    "annual_loss_usd",
    "annual_revenue_loss_usd",
    "annual_revenue_loss_usd_max",
    "p1_recoverable_annual_usd",
    "affected_kw",
    "estimated_power_loss_kw",
    "estimated_annual_loss_usd",
    "production_derate",
    "anomaly_count",
    "total_findings",
)


def is_deliverable_stage(model_version: Optional[str]) -> bool:
    """True iff every component of ``model_version`` is staged for delivery.

    Fails CLOSED. ``None``, an empty string, or a component whose stage is not
    in :data:`DELIVERABLE_STAGES` all return False: "I cannot tell what produced
    this" must never read as "send it to the customer".
    """
    if not model_version or not model_version.strip():
        return False
    for component in model_version.split("+"):
        # Strip any "<role>:" prefix; rpartition yields ("", "", component) when
        # there is no ":", so an unprefixed component falls through unchanged.
        _role, _, stage_carrier = component.rpartition(":")
        stage = stage_carrier.rpartition("-")[2]
        if stage not in DELIVERABLE_STAGES:
            return False
    return True


class ScreeningClaimError(RuntimeError):
    """A row carried a field the screening deliverable must never claim.

    A hard gate, not a warning. A dollar figure that leaks into a triage
    document changes what the customer believes they bought, and the failure is
    invisible once the file is sent.
    """


@dataclass(frozen=True)
class ScreeningEntry:
    """One human-confirmed finding, in rank order."""

    rank: int
    detection_id: str
    #: What produced the finding, so the write path can re-check the stage
    #: itself. REQUIRED, with no default: a row that cannot say what produced it
    #: is exactly the row that must not be exported, and a default would let a
    #: caller build one by forgetting.
    model_version: Optional[str]
    verdict_class: Optional[str]
    delta_t_c: Optional[float]
    lat: Optional[float]
    lon: Optional[float]
    address: Optional[str]
    recommended_action: Optional[str]
    thermal_thumbnail: Optional[str]


def assert_no_money_or_count(rows: Sequence[dict]) -> None:
    """Raise :class:`ScreeningClaimError` if any row carries a forbidden field.

    Checks for PRESENCE with a non-null value, not truthiness: a `0.0` loss is
    still a loss claim, and `0` findings is still a count.
    """
    for i, row in enumerate(rows):
        for field in FORBIDDEN_FIELDS:
            if row.get(field) is not None:
                raise ScreeningClaimError(
                    f"row {i} carries {field!r}={row[field]!r}. A screening "
                    "deliverable states no count and no loss estimate — it has "
                    "neither the recall to support completeness nor a stable "
                    "count (42-64% band). Remove the field; do not zero it."
                )


def assert_deliverable_stage(entries: Sequence["ScreeningEntry"]) -> None:
    """Raise :class:`ScreeningClaimError` if any entry is not staged for delivery.

    🔴 The SECOND layer, deliberately. :func:`rank_confirmed` filters, but a
    caller can build ``ScreeningEntry`` objects by hand and hand them straight to
    :func:`write_screening_export` — and a filter that only one of two entry
    points applies is not a gate. This one RAISES rather than filtering, matching
    :func:`assert_no_money_or_count`: at the write boundary, a bad row is a bug
    in the caller, not something to quietly drop.
    """
    for i, e in enumerate(entries):
        mv = getattr(e, "model_version", None)
        if not is_deliverable_stage(mv):
            raise ScreeningClaimError(
                f"entry {i} ({getattr(e, 'detection_id', '?')}) carries "
                f"model_version={mv!r}, whose stage is not in "
                f"{sorted(DELIVERABLE_STAGES)}. A human verdict does not promote "
                "a component: a scaffold's constants were chosen to make a "
                "measurement, not to ship."
            )


def rank_confirmed(
    adjudications: dict,
    detections: dict,
    anomalies: dict,
    *,
    top_n: int,
    max_fabricated_fraction: Optional[float] = None,
) -> list:
    """The top ``top_n`` CONFIRMED findings, most-likely-real first.

    Ordering is the artifact rejector's score ascending (low = least like an
    artifact). Entries the rejector never scored sort last rather than being
    treated as certain — the same absent-is-not-zero rule the queue uses.

    🔴 Only ``verdict == "confirmed"`` is eligible. An unadjudicated detection
    has not been verified by anyone, and the entire claim of this deliverable is
    that a human stood behind every line.

    ``max_fabricated_fraction`` drops entries whose module crop was substantially
    invented by the warp's edge smear (#692) — a judgement made partly on pixels
    that were never measured is not one to hand a customer. ``None`` on a record
    means unmeasured, and unmeasured entries are KEPT: the field postdates most
    existing adjudications, and dropping them all would empty the list.
    """
    eligible = []
    stage_withheld = 0
    for did, verdict in adjudications.items():
        if verdict.get("verdict") != "confirmed":
            continue
        det = detections.get(did)
        if det is None:
            continue
        # 🔴 A HUMAN VERDICT IS NOT A STAGE. `confirmed` was the ONLY test here
        # until 2026-08-25, so a confirmed `-scaffold` candidate was eligible for
        # a customer document; the only thing holding it back was that
        # `artifact_score=None` sorts unscored last, which is a sort order and
        # not a gate.
        if not is_deliverable_stage(det.get("model_version")):
            stage_withheld += 1
            continue
        if max_fabricated_fraction is not None:
            frac = det.get("crop_fabricated_fraction")
            if frac is not None and frac > max_fabricated_fraction:
                continue
        score = det.get("artifact_score")
        eligible.append((
            score is None,                     # unscored sorts last
            score if score is not None else 0.0,
            did, verdict, det,
        ))
    eligible.sort(key=lambda t: (t[0], t[1]))

    if stage_withheld:
        # 🔴 LOUD, and never a silent shrink. If the stage gate removed
        # everything, the document would otherwise render "No findings were
        # confirmed in this review" — which is FALSE: findings were confirmed
        # and then withheld, and those are different statements. The count stays
        # out of the customer document (it is a count) and goes to the operator.
        logger.warning(
            "%d confirmed finding(s) withheld from the screening export: their "
            "model stage is not in %s. This is not an error — a scaffold "
            "component's constants were chosen to make a measurement, not to "
            "ship. %d remain eligible.",
            stage_withheld, sorted(DELIVERABLE_STAGES), len(eligible),
        )

    out = []
    for rank, (_unscored, _score, did, verdict, det) in enumerate(eligible[:top_n], 1):
        anom = anomalies.get(did, {})
        out.append(ScreeningEntry(
            rank=rank,
            detection_id=did,
            model_version=det.get("model_version"),
            verdict_class=verdict.get("verdict_class"),
            delta_t_c=det.get("delta_t_c"),
            lat=anom.get("lat"),
            lon=anom.get("lon"),
            address=anom.get("address"),
            recommended_action=anom.get("recommended_action"),
            thermal_thumbnail=det.get("thermal_thumbnail"),
        ))
    return out


def render_screening_report(
    entries: Sequence[ScreeningEntry],
    *,
    site_name: str,
    flight_date: str,
    not_looked_for: Sequence[str],
    reviewed_count: int,
) -> str:
    """The deliverable's text. ``not_looked_for`` has NO DEFAULT on purpose.

    The disclosure is the load-bearing half of this document: without it a
    ranked list of real defects reads as a complete list of defects. Making it a
    required argument means a caller cannot drop it by forgetting it.
    """
    if not not_looked_for:
        raise ScreeningClaimError(
            "not_looked_for is empty. A screening deliverable must state what it "
            "did not look for — without it, a list of real findings reads as a "
            "complete list of findings."
        )

    lines = [
        f"# Thermal screening — {site_name}",
        "",
        f"Flight date: {flight_date}",
        "",
        "## What this is",
        "",
        "A **prioritised triage list**. Every entry below was reviewed and",
        "confirmed by an inspector — these are not model predictions. The list",
        "is ordered so the entries most likely to need attention come first.",
        "",
        "## What this is NOT",
        "",
        "This is **not a complete list of the defects on this site**, and no",
        "total is stated anywhere in this document. It reports what was found",
        "and verified, not everything that exists. It carries no estimate of",
        "energy or revenue loss.",
        "",
        f"Entries below: {len(entries)} (a review depth chosen for this",
        f"inspection, from {reviewed_count} findings examined).",
        "",
        "## What was not looked for",
        "",
    ]
    lines += [f"* {item}" for item in not_looked_for]
    lines += ["", "## Findings, in review order", ""]
    if not entries:
        lines.append("_No findings were confirmed in this review._")
    for e in entries:
        loc = f"{e.lat:.6f}, {e.lon:.6f}" if e.lat is not None and e.lon is not None else "not located"
        dt = f"{e.delta_t_c:.1f} K" if e.delta_t_c is not None else "not recorded"
        lines += [
            f"### {e.rank}. {e.verdict_class or 'thermal anomaly'}",
            "",
            f"* Location: {loc}",
            f"* Address: {e.address or 'not recorded'}",
            f"* Temperature rise: {dt}",
            f"* Suggested action: {e.recommended_action or 'inspect'}",
            "",
        ]
    return "\n".join(lines)


def write_screening_export(
    site_dir: Path | str,
    entries: Sequence[ScreeningEntry],
    *,
    site_name: str,
    flight_date: str,
    not_looked_for: Sequence[str],
    reviewed_count: int,
) -> Path:
    """Write the screening report under ``deliverable_unpublishable/screening/``.

    Returns the directory written. Raises :class:`ScreeningClaimError` rather
    than writing anything if a forbidden field reaches an outbound row.
    """
    from dataclasses import asdict

    rows = [asdict(e) for e in entries]
    assert_no_money_or_count(rows)          # before any file exists
    assert_deliverable_stage(entries)       # ...and so is this

    out = Path(site_dir) / "deliverable_unpublishable" / SCREENING_SUBDIR
    out.mkdir(parents=True, exist_ok=True)
    (out / "screening-report.md").write_text(
        render_screening_report(
            entries, site_name=site_name, flight_date=flight_date,
            not_looked_for=not_looked_for, reviewed_count=reviewed_count,
        ),
        encoding="utf-8",
    )
    (out / "README.txt").write_text(
        "SCREENING DELIVERABLE — this IS for the customer.\n\n"
        "It sits inside deliverable_unpublishable/ because the detector is not\n"
        "yet promoted to -prod, and that directory's own README correctly says\n"
        "its punch-list exports must not be delivered. This subdirectory is a\n"
        "different artefact making narrower claims, and it is deliverable.\n\n"
        "What it claims:\n"
        "  - every listed finding was confirmed by a human inspector;\n"
        "  - the ordering is informative (measured on a random hold-out).\n\n"
        "What it does NOT claim:\n"
        "  - completeness. It is not a census, and states no total;\n"
        "  - any energy or revenue loss figure;\n"
        "  - that the listed items are the site's worst faults. They are the\n"
        "    highest-ranked entries in a list the detector was able to produce.\n\n"
        "See docs/scoping/screening-product-2026-08-22.md (D-SP1, D-SP2).\n",
        encoding="utf-8",
    )
    return out


__all__ = [
    "DELIVERABLE_STAGES",
    "FORBIDDEN_FIELDS",
    "assert_deliverable_stage",
    "is_deliverable_stage",
    "SCREENING_SUBDIR",
    "ScreeningClaimError",
    "ScreeningEntry",
    "assert_no_money_or_count",
    "rank_confirmed",
    "render_screening_report",
    "write_screening_export",
]
