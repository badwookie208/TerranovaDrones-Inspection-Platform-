"""The sales script's numbers must equal the engine that bills.

🔴 THIS DRIFTED TWICE, AND THE SECOND TIME IT REACHED A CUSTOMER-FACING
SCRIPT. `docs/pilot-420mw/conversion-ask-script.md` quoted `$1,200 / insp` and
`$7,320 / yr` all-in for a 420 MW site. The live engine returns **$22,150** and
**$91,120** — 18.5x and 12.4x.

The mechanism: `$1,200` is `_SOLAR_MOBILIZATION`, the FIXED half of a two-part
tariff. The script printed it as the whole per-inspection price, so the error
scaled with site size and was worst on the largest prospect.

⚠️ Why it matters more than an ordinary stale doc: `delivery-day-runbook.md`
has the founder say these numbers out loud and then generate the real quote at
`/admin/quotes/new` in the same meeting. A 12.4x correction between the verbal
ask and the PDF is a credibility event, not a typo.

🔑 `terranova/backend/app/api/v1/quotes.py` records the FIRST occurrence: a
TypeScript copy of the rates "displayed $1,200 against a backend that bills
$17,050". That copy was deleted from the app and left standing in the document.
Deleting a duplicate in one place and not the other is how this recurs — so
this test pins the document itself.
"""
from __future__ import annotations

import re
import sys
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "terranova" / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

SCRIPT = ROOT / "docs" / "pilot-420mw" / "conversion-ask-script.md"

pytestmark = pytest.mark.skipif(
    not SCRIPT.is_file(), reason="pilot script not present")


def _rate(mw):
    from app.services.pricing import solar_per_inspection_rate
    return solar_per_inspection_rate(Decimal(mw))


def _money(text: str) -> set:
    """Every $N,NNN figure in the text, as ints."""
    return {int(m.replace(",", ""))
            for m in re.findall(r"\$([0-9][0-9,]{2,})", text)}


def test_the_scripts_420MW_numbers_are_the_ENGINES_numbers():
    """The headline ask, the per-inspection rate and the all-in total."""
    body = SCRIPT.read_text(encoding="utf-8")
    per = int(_rate(420))
    platform = 420 * 6
    quarterly = per * 4 + platform

    assert per == 22150, "the engine moved; update the script and this test"
    assert quarterly == 91120

    found = _money(body)
    assert per in found, (
        "the script does not state the real per-inspection rate $%d" % per)
    assert quarterly in found, (
        "the script does not state the real quarterly all-in $%d" % quarterly)


def _spoken_ask() -> str:
    """The blockquote the founder reads ALOUD, and nothing else.

    🔑 Scoping matters here. The retraction note deliberately quotes the old
    $1,200 / $7,320 to explain what went wrong, and a test that banned those
    digits document-wide would force the correction to be deleted to go green —
    removing the only record of why the numbers moved. What must be clean is
    the sentence a customer HEARS.
    """
    body = SCRIPT.read_text(encoding="utf-8")
    start = body.index("## The ask")
    end = body.index("## Pricing recap")
    return body[start:end]


def test_the_SPOKEN_ask_carries_no_retracted_figure():
    """⛔ $7,320 was the all-in and $3,720 the annual fallback, both built on
    the mobilization-as-full-price mistake. Neither may survive in the words
    said to a customer."""
    said = _money(_spoken_ask())
    for stale in (7320, 3720, 4800, 1200):
        assert stale not in said, (
            "$%d is retracted pricing and is still in the spoken ask" % stale)


def test_the_SPOKEN_ask_states_the_engines_numbers():
    """And it must state the real ones — removing the wrong figure without
    supplying the right one leaves the founder improvising."""
    said = _money(_spoken_ask())
    assert int(_rate(420)) in said or 91000 in said, (
        "the ask quotes no per-inspection or all-in figure the engine agrees "
        "with")


def test_1200_survives_ONLY_where_it_is_NAMED_as_mobilization():
    """⚠️ $1,200 is a REAL number — `_SOLAR_MOBILIZATION`, the fixed half of
    the two-part tariff. Banning it outright would be wrong. What must never
    recur is $1,200 presented as the whole per-inspection price."""
    from app.services.pricing import _SOLAR_MOBILIZATION

    assert int(_SOLAR_MOBILIZATION) == 1200
    for line in SCRIPT.read_text(encoding="utf-8").splitlines():
        if "$1,200" not in line:
            continue
        low = line.lower()
        # "displayed" catches the verbatim `quotes.py` citation, whose
        # sentence wraps so "$17,050" lands on the following line.
        assert ("mobilization" in low or "12.4x" in low or "17,050" in low
                or "quoted" in low or "displayed" in low), (
            "$1,200 appears without being named as the mobilization "
            "component or as the historical error: %r" % line.strip())


def test_every_row_of_the_size_table_matches_the_engine():
    """The table is the thing the founder reads from, so every row is pinned —
    not just the headline site. A row that drifts is the same bug in a smaller
    deal."""
    body = SCRIPT.read_text(encoding="utf-8")
    found = _money(body)
    for mw in (5, 50, 100, 250, 420):
        per = int(_rate(mw))
        assert per in found, (
            "%d MW: the script omits the engine's per-inspection rate $%d"
            % (mw, per))


def test_the_script_says_where_the_numbers_come_from():
    """A table with no cited source is how the last two copies drifted."""
    body = SCRIPT.read_text(encoding="utf-8")
    assert "pricing.py" in body
    assert "test_pilot_script_pricing" in body, (
        "the script must name the test that pins it, or the next editor will "
        "not know one exists")
