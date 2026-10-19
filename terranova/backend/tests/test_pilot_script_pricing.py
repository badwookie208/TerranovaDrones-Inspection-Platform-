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

# This file lives in the BACKEND shard, not the tnv one, because it imports the
# real pricing engine -- and `app.schemas.quote` types `customer_email` as a
# pydantic `EmailStr`, which needs `email-validator`. The tnv shard installs a
# deliberately narrower dependency set and does not have it, so the four tests
# here failed there with `ImportError: email-validator is not installed` while
# passing locally, where the backend deps happen to be present.
BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

SCRIPT = ROOT / "docs" / "pilot-420mw" / "conversion-ask-script.md"


def test_the_script_this_file_guards_is_actually_present():
    """The other tests are worthless if they cannot find the document.

    🔴 THIS REPLACED A MODULE-LEVEL `skipif(not SCRIPT.is_file())`. The doc is
    tracked in git, so the skip protected against nothing real -- but it DID
    mean a wrong path silently skipped all four guards and reported green. That
    is the failure path producing the value that means "fine", and it was a live
    risk the moment this file moved between shards and every `parents[N]` index
    in it shifted.

    A missing script is now a RED test, which is the only way the absence of the
    thing being checked can be told apart from the thing being correct.
    """
    assert SCRIPT.is_file(), (
        "%s does not exist, so the pricing guards below verified NOTHING. If "
        "the document was deliberately removed, delete this file too -- do not "
        "let it pass vacuously." % SCRIPT)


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

    assert per == 27250, "the engine moved; update the script and this test"
    assert quarterly == 111520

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
    per = int(_rate(420))
    quarterly = per * 4 + 420 * 6
    assert per in said, "the spoken ask does not state the engine's per-inspection rate $%d" % per
    # The founder says a ROUNDED all-in figure aloud; accept any figure within
    # 1 % of the engine's, never a hard-coded literal (the previous version
    # accepted $91,000 regardless of what the engine said, which is how the
    # per-inspection line moved to $27,250 while the total stayed at $91,000).
    assert any(abs(x - quarterly) <= quarterly * 0.01 for x in said), (
        "the spoken ask states no all-in figure within 1%% of the engine's $%d: %s"
        % (quarterly, sorted(said)))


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
    # 🔴 THE REPO-RELATIVE PATH, NOT JUST THE BARE NAME. This asserted only the
    # substring "test_pilot_script_pricing", which the OLD path
    # `tests/test_pilot_script_pricing.py` also contains -- so when this file
    # moved to the backend shard, the document went on pointing at a path that
    # no longer existed and every test here still passed. A pointer that cannot
    # go stale-detectably is not a pointer.
    rel = Path(__file__).resolve().relative_to(ROOT).as_posix()
    assert rel in body.replace("\\", "/"), (
        "the script must name the test that pins it BY ITS CURRENT PATH (%s), "
        "or the next editor follows a dead reference. If this file moved, "
        "update the pointer in %s." % (rel, SCRIPT.name))
