"""The adjudication record's documentation must match what it writes.

`tnv/review_queue.py` documented the schema as::

    detection_id -> {verdict, verdict_class, adjudicated_at_utc, actor}

**Two of those four fields are never written.** `adjudicated_at_utc` does not
exist under that name — the real field is `decided_at_utc` — and `actor` does
not exist at all. Measured on block 087's 1,532 records: **0 carry an
adjudicator identity.**

⚠️ THAT IS NOT COSMETIC. A design review on 2026-09-08 proposed gating cloud
publication on *"a human confirmed this finding"* and took the attestation
fields it needed from that comment. They are not there. Of the 150 findings
delivered to a customer, **0 name who confirmed them** and 11 carry a
timestamp — and those 304 stamps across the file cover only **3 distinct
instants**, because `save_adjudications` stamps at SAVE time for every changed
verdict, so one session writes one identical microsecond across everything it
touched.

⛔ A comment that names a field which does not exist is worse than no comment.
The reader who checks it — an auditor, or the next engineer designing a gate —
concludes a capability exists. This file makes the divergence fail.
"""

import inspect
import re

import pytest

from tnv import review_queue


def _documented_fields() -> set:
    """Field names the module comment claims the record carries.

    Read from the source rather than a copy here, so this cannot pass by
    agreeing with itself.
    """
    src = inspect.getsource(review_queue)
    lines = src.splitlines()
    #: ⛔ WALK THE COMMENT BLOCK, do not slice a fixed number of characters.
    #: This read `src[start - 2200 : start]`, and on 2026-09-10 two paragraphs
    #: were added to that comment — pushing the table out of the window and
    #: making `_documented_fields()` return three names instead of nine. The
    #: test then failed for a reason that had nothing to do with the schema,
    #: which is how a guard gets loosened to make it quiet.
    end = next(i for i, ln in enumerate(lines)
               if ln.startswith("ADJUDICATIONS_FILENAME"))
    i = end - 1
    while i >= 0 and (lines[i].startswith("#") or not lines[i].strip()):
        i -= 1
    block = "\n".join(lines[i + 1:end])
    # ⚠️ Match only lines that are ENTIRELY `name count` pairs, then take the
    # pairs from those. Two earlier attempts failed in opposite directions and
    # the tests caught both: an anchored `^#:` pattern read only the first of
    # the two columns per line, and a bare `(\w+)\s+\d+` swept up prose
    # ("and 11", "only 3") from the narrative comment around the table.
    fields: set = set()
    for line in block.splitlines():
        body = line.strip()
        if not body.startswith("#:"):
            continue
        body = body[2:].strip()
        if not body or not re.fullmatch(r"(?:[a-z_]+\s+\d+\s*)+", body):
            continue
        fields |= set(re.findall(r"([a-z_]+)\s+\d+", body))
    return fields


#: Every field `save_adjudications` / `record_verdict` can actually write.
#: ⛔ READ FROM THE REAL FILE, not restated — a hand-copied list here would be a
#: third copy of the schema, which is the defect this test exists to prevent.
def _written_fields() -> set:
    import json
    import pathlib

    p = (pathlib.Path(__file__).resolve().parents[1] / "sites"
         / "permian-block087-2026-08-11" / "review_queue"
         / "adjudications.json")
    if not p.is_file():
        pytest.skip("block 087 adjudications not present in this checkout")
    recs = json.loads(p.read_text(encoding="utf-8"))["adjudications"]
    out: set = set()
    for v in recs.values():
        if isinstance(v, dict):
            out |= set(v)
    return out


# --------------------------------------------------------------------------
# The documentation matches reality
# --------------------------------------------------------------------------

def test_the_comment_lists_something_at_all():
    """⛔ THE CONTROL. Every assertion below is a set comparison, and the empty
    set satisfies most of them. If the comment is reformatted so the regex
    stops matching, this fails instead of the file passing vacuously."""
    assert len(_documented_fields()) >= 6, _documented_fields()


def test_no_documented_field_is_absent_from_the_record():
    """🔴 THE DEFECT. `adjudicated_at_utc` and `actor` were documented and
    never written."""
    missing = _documented_fields() - _written_fields()
    assert not missing, (
        "the module comment names field(s) the record does not carry: %s — a "
        "reader will conclude a capability exists" % sorted(missing))


def test_no_written_field_is_undocumented():
    """The other direction: five real fields were absent from the comment, so
    a reader could not learn what the record does hold."""
    undocumented = _written_fields() - _documented_fields()
    assert not undocumented, (
        "the record carries field(s) the comment does not mention: %s"
        % sorted(undocumented))


# --------------------------------------------------------------------------
# The two absent fields, named — so their absence stays a known fact
# --------------------------------------------------------------------------

@pytest.mark.parametrize("field", ["actor", "adjudicated_at_utc"])
def test_the_attestation_fields_are_still_absent(field):
    """⚠️ NOT a wish — a RECORD. If either field starts being written, this
    fails and someone must revisit every claim that rests on its absence:
    the compliance ruling against publication-on-attestation, and D-SP2's
    future gate keyed on adjudication coverage.
    """
    assert field not in _written_fields(), (
        "%r is now being written — the attestation premise has changed and "
        "the decisions resting on its absence need revisiting" % field)


def test_the_comment_says_attribution_is_absent():
    """The absence must be stated where the schema is, not only in a memo. It
    is the reason a gate cannot be built on human attestation today."""
    src = inspect.getsource(review_queue)
    assert "0 of 1,532 records carry an adjudicator" in src
