"""A substation screening deliverable: human-confirmed triage, not a census.

Third bite of the substation screening path, after
:mod:`tnv.substation_identity` and :mod:`tnv.substation_review`.

Why this exists
---------------
Substation's only existing deliverable is the version-gated XLSX/KML/GeoJSON
export in :mod:`tnv.substation`, which stays in ``deliverable_unpublishable/``
until the models are ``-prod``. That needs real data, a held-out evaluation and
a promotion decision — so nothing reaches a customer until all three land.

Solar hit the same wall and solved it with a second, narrower product: a ranked
list every entry of which a human confirmed, carrying **no count and no dollar
figure**. It is honest before ``-prod`` because it never claims completeness.
This is that product for substation.

⛔ THE ONE GATE THIS MUST NOT BORROW FROM SOLAR
-----------------------------------------------
Solar's screening deliberately BYPASSES the publishability gate — that is the
entire point, and :mod:`tnv.screening` says so: gating on publishability would
empty the list SILENTLY.

**Substation must not bypass all of it.** The scaffold / model-stage reasons
are claim-strength questions and screening's narrower claims answer them. The
``nerc_cip_blocks_publish`` reason is not a claim-strength question. Shipping
BES topology to a party not on the CIP-004-7 authorised list is a regulatory
violation regardless of how carefully the document is worded, and no amount of
hedging in the prose makes it lawful.

So :func:`assert_cip_public` RAISES on anything that is not exactly
``"public"``, and it runs at the write boundary where it cannot be skipped by
building entries by hand.
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Sequence

# Reused rather than re-derived: these gates and their reasoning are already
# argued out in tnv.screening, and a second copy would drift from the first.
from tnv.screening import ScreeningClaimError, assert_no_money_or_count
from tnv.substation_review import SubstationReviewItem

from tnv.masking import MaskingPolicy

#: The only classification that may reach a customer. "BCSI" and "CEII" block
#: delivery by design; "unknown" is not permission, it is the absence of a
#: decision.
DELIVERABLE_CIP_CLASSIFICATION = "public"


@dataclass
class SubstationScreeningEntry:
    """One human-confirmed finding, ready to render."""

    asset_key: str
    bay_name: Optional[str] = None
    component_class: Optional[str] = None
    peak_temp_c: Optional[float] = None
    delta_t_phase_c: Optional[float] = None
    delta_t_ambient_c: Optional[float] = None
    severity_tier: Optional[str] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    nerc_cip_classification: Optional[str] = None

    def to_row(self, *, salt: Optional[str] = None) -> dict:
        """The row as it is written to ``entries.json``.

        🔴 ``asset_key`` IS NOT EMITTED. It is
        ``"{bay_id}|{component_class}|{lat:.6f}|{lon:.6f}"`` — the bay
        designation and a ~0.11 m coordinate, concatenated into one string.
        Emitting it put BES topology into the customer file **immediately below
        the fields designed to redact it**: ``redact_metadata_keys`` removes
        top-level keys by exact name and ``coordinate_precision_m`` rounds
        ``lat``/``lon``, and neither can see inside a composite string. Masking
        would have reported success while the same information shipped intact
        two lines down.

        ⚠️ Verified in a real export before this change: ``bay_name`` and
        ``asset_key`` both carried ``"Bay 4 / 138kV / Breaker 4-3"``, and
        ``asset_key`` also carried ``32.119900|-102.534600``.

        In its place goes ``finding_ref`` — :func:`tnv.masking.pseudonymise` of
        the asset key, a 12-hex-character handle. It is stable for a given
        ``salt``, so a customer can quote a reference back and the operator can
        resolve it against the queue, which keeps the real key. Rotating the
        salt per delivery makes references unlinkable across exports, which is
        what ``sites/example-substation-*/site.toml`` already prescribes for
        this data.

        ⛔ Without a salt the reference is omitted entirely rather than
        defaulting to an unsalted hash. An unsalted hash of a low-entropy key
        is reversible by anyone who can guess bay names and coordinates — a
        few thousand guesses — so it would look like protection while providing
        none.
        """
        from tnv.masking import pseudonymise

        row = {k: v for k, v in self.__dict__.items() if k != "asset_key"}
        if salt:
            row["finding_ref"] = pseudonymise(self.asset_key, salt=salt)
        return row

    def masked(self, policy: MaskingPolicy) -> "SubstationScreeningEntry":
        """A copy with the policy applied - used for BOTH output artefacts.

        🔴 THIS IS NOT ``to_row``'S JOB, AND PUTTING IT THERE WAS THE BUG.

        ``to_row`` feeds ``entries.json``. The markdown report never goes near
        it: :func:`render_report` reads ``e.bay_name`` and prints
        ``"* Bay: Bay 4 / 138kV / Breaker 4-3"``, then prints the coordinate at
        ``%.6f`` - about 0.11 m. A masking fix applied inside ``to_row`` cleans
        the JSON, returns successfully, and leaves the primary customer
        document carrying the bay designation in plain text.

        So the entry is masked ONCE and both artefacts render from the result.
        There is no path that renders from an unmasked entry, rather than two
        paths that each have to remember.

        ⚠️ ``asset_key`` is deliberately NOT masked here. It never reaches an
        artefact (``to_row`` drops it) and ``finding_ref`` is derived from it -
        redacting it would silently change every reference a customer holds.
        """
        from tnv.masking import mask_coordinates

        if policy.is_noop:
            return self

        out = replace(self)
        for key in policy.redact_metadata_keys:
            if key in out.__dict__ and out.__dict__[key] is not None:
                setattr(out, key, "<redacted>")

        # ⛔ ``apply_to`` is NOT used: it rounds ``centroid_lat`` /
        # ``centroid_lon``, the names :class:`SubstationDetection` uses. A
        # screening entry carries ``lat`` / ``lon``, so ``apply_to`` would
        # return success having rounded nothing.
        if (policy.coordinate_precision_m is not None
                and out.lat is not None and out.lon is not None):
            lat, lon = mask_coordinates(float(out.lat), float(out.lon),
                                        policy.coordinate_precision_m)
            out.lat, out.lon = lat, lon
        return out

def assert_cip_public(entries: Sequence[SubstationScreeningEntry]) -> None:
    """Raise unless EVERY entry is classified exactly ``"public"``.

    ⛔ Checks for the exact string, not for "not BCSI". ``None``, ``""``,
    ``"unknown"``, and any future classification are all refused, because the
    safe direction here is to withhold. A gate written as a denylist would
    silently pass every classification nobody has thought of yet.

    ⚠️ Raises rather than filtering. Filtering would produce a shorter document
    that looks complete — the operator would have no way to see that records
    were withheld, and a substation deliverable missing its restricted findings
    without saying so is worse than one that refuses to build.
    """
    for i, e in enumerate(entries):
        cip = getattr(e, "nerc_cip_classification", None)
        if cip != DELIVERABLE_CIP_CLASSIFICATION:
            raise ScreeningClaimError(
                "entry %d (%s) is classified %r, not %r. Substation imagery is "
                "BCSI / CEII-sensitive under NERC CIP-011-3 and 18 CFR "
                "§ 388.113; only 'public' may be delivered. This is not a "
                "claim-strength question that a narrower document can answer — "
                "fix the classification on the run, or do not deliver."
                % (i, e.asset_key, cip, DELIVERABLE_CIP_CLASSIFICATION)
            )


def rank_confirmed(
    items: Sequence[SubstationReviewItem],
    adjudications: dict,
) -> list:
    """Keep only the findings a human confirmed, in queue order.

    🔴 Only ``verdict == "confirmed"`` is eligible. An unadjudicated detection
    has not been verified by anyone, and the entire claim of this deliverable is
    that a human stood behind every line.

    The join is on ``asset_key``, which survives a re-run;
    :attr:`SubstationReviewItem.detection_id` deliberately is not used, because
    it is a fresh uuid4 each run and solar measured 0 of 102 surviving.
    """
    out = []
    for it in items:
        verdict = adjudications.get(it.asset_key)
        if not isinstance(verdict, dict):
            continue
        if verdict.get("verdict") != "confirmed":
            continue
        out.append(SubstationScreeningEntry(
            asset_key=it.asset_key,
            bay_name=it.bay_name,
            component_class=it.component_class,
            peak_temp_c=it.peak_temp_c,
            delta_t_phase_c=it.delta_t_phase_c,
            delta_t_ambient_c=it.delta_t_ambient_c,
            severity_tier=it.severity_tier,
            lat=it.lat,
            lon=it.lon,
            nerc_cip_classification=it.nerc_cip_classification,
        ))
    return out


def render_report(
    entries: Sequence[SubstationScreeningEntry],
    *,
    site_name: str,
    flight_date: str,
    not_looked_for: Sequence[str],
    examined: int,
) -> str:
    """Render the markdown document.

    ``not_looked_for`` has NO DEFAULT on purpose: a caller cannot omit the
    disclosure by forgetting it, which is how the omission would happen.
    """
    if not not_looked_for:
        raise ScreeningClaimError(
            "not_looked_for is empty. A screening deliverable must state what "
            "it did NOT screen for; without that the reader reasonably infers "
            "the list is everything."
        )

    lines = [
        "# Substation thermal screening — %s" % site_name,
        "",
        "Inspection date: %s" % flight_date,
        "",
        "## What this is",
        "",
        "A **prioritised triage list**. Every entry below was reviewed and",
        "confirmed by an inspector — these are not model predictions. The list",
        "is ordered so the entries most likely to need attention come first.",
        "",
        "## What this is NOT",
        "",
        "This is **not a complete list of the defects in this substation**, and",
        "no total is stated anywhere in this document. It reports what was found",
        "and verified, not everything that exists. It carries no estimate of",
        "energy or revenue loss.",
        "",
        "Entries below: %d (a review depth chosen for this inspection, from %d"
        % (len(entries), examined),
        "candidates examined).",
        "",
        "## What was not looked for",
        "",
    ]
    lines += ["* %s" % c for c in not_looked_for]
    lines += ["", "## Findings", ""]

    if not entries:
        # Never rendered as a clean bill. This says how much review has
        # happened, not that the substation is healthy.
        lines.append("_No findings were confirmed in this review. This states "
                     "how much review has happened; it does not state that the "
                     "equipment is healthy._")
        return "\n".join(lines) + "\n"

    for i, e in enumerate(entries, start=1):
        lines.append("### %d. %s" % (i, e.component_class or "unclassified"))
        lines.append("")
        if e.bay_name:
            lines.append("* Bay: %s" % e.bay_name)
        if e.severity_tier:
            # NETA tier, stated as the tier it is -- not translated into a
            # deadline or a dollar figure.
            lines.append("* NETA severity tier: %s" % e.severity_tier)
        for label, val in (("Rise over the reference phase", e.delta_t_phase_c),
                           ("Rise over ambient", e.delta_t_ambient_c)):
            # An absent reading is stated as absent. Printing "0.0 K" for an
            # unmeasured rise is the failure path producing the value that
            # means "fine" -- solar shipped that exact bug in its wind rows.
            lines.append("* %s: %s" % (
                label, "%.1f K" % val if isinstance(val, (int, float))
                and not isinstance(val, bool) else "not measured"))
        if isinstance(e.lat, (int, float)) and isinstance(e.lon, (int, float)):
            lines.append("* Location: %.6f, %.6f" % (e.lat, e.lon))
        lines.append("")
    return "\n".join(lines) + "\n"


def _assert_masked_values_absent(
    policy: MaskingPolicy,
    unmasked: Sequence[SubstationScreeningEntry],
    *rendered: str,
) -> None:
    """Refuse to write if a redacted value survived into either artefact.

    ⛔ THE GATE IS ON THE RENDERED BYTES, NOT ON THE ROW DICT, and that is
    the whole point. Checking the dict would have passed on the exact defect
    this replaces: ``to_row`` masked, ``render_report`` did not, and the bay
    designation shipped in the markdown a customer actually opens.

    Scanning the output text is agnostic to how many artefacts there are and
    to how each one reaches a field, so a third writer added later is covered
    without being told about it.

    Raises :class:`ScreeningClaimError` rather than warning. A leak of BES
    topology is not a degraded deliverable; it is one that must not be
    written.
    """
    if policy.is_noop:
        return
    for entry in unmasked:
        for key in policy.redact_metadata_keys:
            val = getattr(entry, key, None)
            if not isinstance(val, str) or not val.strip():
                continue
            for text in rendered:
                if val in text:
                    raise ScreeningClaimError(
                        "masking was configured to redact %r but the value "
                        "%r reached the deliverable. Refusing to write."
                        % (key, val))

        # ⛔ AND THE COORDINATES, which the loop above cannot see: they are
        # floats, not strings, and no `redact_metadata_keys` entry names them.
        # Without this, deleting the `mask_coordinates` call leaves the gate
        # passing while ~0.11 m positions ship - a check that cannot fail for
        # half of what the policy was asked to do reads exactly like one that
        # passed. Matched at "%.6f" because that is the format
        # :func:`render_report` prints.
        if (policy.coordinate_precision_m is not None
                and entry.lat is not None and entry.lon is not None):
            exact = "%.6f, %.6f" % (entry.lat, entry.lon)
            for text in rendered:
                if exact in text:
                    raise ScreeningClaimError(
                        "masking asked for %.0f m coordinate precision but the "
                        "exact position %s reached the deliverable. Refusing "
                        "to write." % (policy.coordinate_precision_m, exact))

def write_substation_screening_export(
    site_dir: str | Path,
    entries: Sequence[SubstationScreeningEntry],
    *,
    site_name: str,
    flight_date: str,
    not_looked_for: Sequence[str],
    examined: int,
    delivery_salt: Optional[str] = None,
    site_toml: Optional[dict] = None,
) -> Path:
    """Write the deliverable, refusing anything it must not claim.

    Three gates run here, at the write boundary, because a filter applied at
    only one of several entry points is not a gate:

    1. :func:`assert_cip_public` — regulatory, and never bypassable.
    2. :func:`tnv.screening.assert_no_money_or_count` — no dollar figure and no
       count reaches a row.
    3. ``not_looked_for`` non-empty, enforced in :func:`render_report`.
    """
    assert_cip_public(entries)

    # 🔴 MASK FIRST, AND ONCE. Until this existed the `[masking]` block in
    # site.toml was inert for substation screening: nothing here read it, so an
    # operator who configured `redact_metadata_keys = ["bay_id", "bay_name"]`
    # and `coordinate_precision_m = 100` got a fully unmasked export and no
    # indication that the setting had done nothing.
    policy = MaskingPolicy.from_site_toml(site_toml or {})
    unmasked, entries = entries, [e.masked(policy) for e in entries]

    # ⚠️ The money/count gate runs over the FULL row, salt included, so a
    # forbidden field cannot slip through by being present only in the
    # un-pseudonymised form.
    assert_no_money_or_count([e.to_row(salt=delivery_salt) for e in entries])

    site = Path(site_dir)
    out_dir = site / "deliverable_unpublishable" / "substation_screening"
    out_dir.mkdir(parents=True, exist_ok=True)
    report_md = render_report(
        entries, site_name=site_name, flight_date=flight_date,
        not_looked_for=not_looked_for, examined=examined)
    entries_json = json.dumps({
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "entries": [e.to_row(salt=delivery_salt) for e in entries],
    }, indent=2)

    _assert_masked_values_absent(policy, unmasked, report_md, entries_json)

    report = out_dir / "substation-screening-report.md"
    report.write_text(report_md, encoding="utf-8")
    (out_dir / "entries.json").write_text(entries_json, encoding="utf-8")
    return report


def _load_site_toml(site_dir: Path) -> dict:
    """Parse ``site.toml``, or ``{}`` when there is none.

    ⚠️ An absent file yields a no-op policy, which means NO masking - the
    same output as before this change. That is the right default for the
    asset owner, who is entitled to their own bay names, and it is why the
    gate above keys off what the policy asks for rather than off a fixed
    field list: an empty policy asks for nothing and forbids nothing.
    """
    import tomllib

    f = Path(site_dir) / "site.toml"
    if not f.is_file():
        return {}
    return tomllib.loads(f.read_text(encoding="utf-8"))


def cli(argv: Optional[Sequence[str]] = None) -> int:
    """``python -m tnv substation-screening <site-dir>``.

    Captures the review queue, joins the human verdicts, and writes the
    deliverable.

    ⛔ RETURNS 1 AND WRITES NOTHING when no eligible confirmed finding exists.
    That is not an error and it is NOT a clean bill: it says the review queue
    has not produced confirmations yet, which is a statement about how much
    review has happened, not about the equipment. Solar's screening CLI makes
    the same distinction and for the same reason.
    """
    import argparse

    from tnv.substation_review import (
        capture_substation_review_queue, load_substation_adjudications,
    )

    ap = argparse.ArgumentParser(
        prog="python -m tnv substation-screening",
        description="Write a human-confirmed substation screening deliverable.")
    ap.add_argument("site_dir")
    ap.add_argument("--site-name", default=None,
                    help="Customer-facing name; defaults to the site dir name.")
    ap.add_argument("--flight-date", default="unrecorded")
    ap.add_argument(
        "--not-looked-for", action="append", default=None, metavar="CLASS",
        help="A class this inspection did NOT screen for. Repeatable, and "
             "REQUIRED: without it the reader infers the list is everything.")
    ap.add_argument("--max-items", type=int, default=None)
    ap.add_argument(
        "--delivery-salt", default=None, metavar="SALT",
        help="Per-delivery salt for the opaque finding_ref. ROTATE IT PER "
             "RECIPIENT: the same salt makes references linkable across "
             "exports. Without it no reference is emitted at all, because an "
             "unsalted hash of a bay name plus coordinates is guessable.")
    args = ap.parse_args(argv)

    site = Path(args.site_dir)
    if not args.not_looked_for:
        print("tnv substation-screening: --not-looked-for is required. A "
              "screening deliverable must state what it did NOT screen for; "
              "without that disclosure the reader reasonably infers the list "
              "is everything.", file=sys.stderr)
        return 2

    queue = capture_substation_review_queue(site, max_items=args.max_items)
    entries = rank_confirmed(queue.items, load_substation_adjudications(site))
    if not entries:
        print("tnv substation-screening: no eligible confirmed findings — "
              "nothing written. This says the review queue has not produced "
              "confirmations; it does not say the equipment is healthy. "
              "(%d item(s) are queued for adjudication.)" % len(queue.items),
              file=sys.stderr)
        return 1

    out = write_substation_screening_export(
        site, entries,
        site_name=args.site_name or site.name,
        flight_date=args.flight_date,
        not_looked_for=args.not_looked_for,
        examined=queue.total_flagged,
        delivery_salt=args.delivery_salt,
        site_toml=_load_site_toml(site),
    )
    print(out)
    return 0


__all__ = [
    "DELIVERABLE_CIP_CLASSIFICATION",
    "SubstationScreeningEntry",
    "cli",
    "assert_cip_public",
    "rank_confirmed",
    "render_report",
    "write_substation_screening_export",
]
