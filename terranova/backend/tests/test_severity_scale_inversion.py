"""Two 1-5 integer scales in this platform run in OPPOSITE directions.

    `Defect.severity` / `Severity`   1 = Info            ... 5 = Critical
    `danger_rank` (config/iec_thresholds.toml)
                                     1 = MOST dangerous  ... 5 = LEAST

Both are "how bad is it, 1 to 5". Neither name says which way it points. An
inline `int(danger_rank)` handed to `Severity` is a coin flip that reads like
ordinary code — and it fails in the worst possible direction: `junction_box`,
the one class the owner ranked as the top FIRE risk, would be filed as
`Severity.INFO` and drop off every dashboard that keys on severity.

This file pins the conversion, and pins the WARNINGS that tell a reader the
scales differ — because a guard nobody can find is a guard nobody uses.
"""

import inspect
import re

import pytest

from app.services.correlation_rules import (
    DANGER_RANK_LEAST_DANGEROUS,
    DANGER_RANK_MOST_DANGEROUS,
    Severity,
    severity_from_danger_rank,
)


# --------------------------------------------------------------------------
# The conversion
# --------------------------------------------------------------------------

def test_the_most_dangerous_rank_becomes_the_highest_severity():
    """🔴 THE DEFECT, stated as the case that would have shipped. danger_rank 1
    is `junction_box` — arcing, a live fire risk. It must not read as Info."""
    assert severity_from_danger_rank(1) is Severity.CRITICAL
    assert severity_from_danger_rank(1).value == 5


def test_the_least_dangerous_rank_becomes_the_lowest_severity():
    assert severity_from_danger_rank(5) is Severity.INFO
    assert severity_from_danger_rank(5).value == 1


@pytest.mark.parametrize(
    "danger_rank,expected",
    [(1, 5), (2, 4), (3, 3), (4, 2), (5, 1)],
)
def test_every_rank_maps_to_its_mirror(danger_rank, expected):
    assert severity_from_danger_rank(danger_rank).value == expected


def test_the_mapping_is_a_bijection_over_the_whole_scale():
    """⛔ THE CONTROL. Rank 3 maps to severity 3 under BOTH the correct
    inversion and the naive identity, so a test built only on the midpoint
    would pass on the bug. Requiring all five distinct values, and requiring
    the ends to swap, cannot."""
    got = [severity_from_danger_rank(r).value for r in range(1, 6)]
    assert sorted(got) == [1, 2, 3, 4, 5], got
    assert got[0] > got[-1], (
        "the scales must run in opposite directions; got %r which is the "
        "IDENTITY mapping — the exact bug this function exists to prevent"
        % (got,))


# --------------------------------------------------------------------------
# It refuses rather than clamps
# --------------------------------------------------------------------------

@pytest.mark.parametrize("bad", [0, 6, -1, 99])
def test_out_of_range_is_refused_not_clamped(bad):
    """A rank outside 1-5 means the vocabularies have drifted. Clamping would
    file the drift as whichever endpoint it hit — and at the dangerous end
    that silently invents a CRITICAL."""
    with pytest.raises(ValueError, match="drift"):
        severity_from_danger_rank(bad)


@pytest.mark.parametrize("bad", ["1", 1.0, None, True])
def test_non_int_is_refused(bad):
    """`True` is included on purpose: `isinstance(True, int)` is True in
    Python, and `Severity(5 + 1 - True)` would quietly return HIGH."""
    with pytest.raises(TypeError):
        severity_from_danger_rank(bad)


def test_the_endpoints_are_named_not_literal():
    """If the fire-risk scale ever grows a rank 6, the constants move and the
    conversion follows. A bare `6 - x` would not."""
    assert DANGER_RANK_MOST_DANGEROUS == 1
    assert DANGER_RANK_LEAST_DANGEROUS == 5
    src = inspect.getsource(severity_from_danger_rank)
    body = src.split('"""')[-1]
    assert "6 -" not in body, (
        "the conversion hard-codes the magic 6; it must be derived from the "
        "named endpoints")


# --------------------------------------------------------------------------
# The warnings a reader needs are actually where they will look
# --------------------------------------------------------------------------

def test_the_severity_enum_documents_the_inversion():
    from app.services import correlation_rules

    doc = inspect.getdoc(correlation_rules.Severity) or ""
    assert "danger_rank" in doc, (
        "Severity's own docstring must name the opposing scale — this is the "
        "first thing a reader opens before writing a conversion")
    assert re.search(r"opposit|invert|reverse", doc, re.I), doc


def test_the_orm_column_carries_the_warning_too():
    """⚠️ The ORM model is the OTHER place someone meets this field, and they
    may never open `correlation_rules`. Read from the file rather than
    importing: `app.db.models` needs geoalchemy2 + a live DB, which this box
    does not have, and an ImportError here would look like a passing skip."""
    import pathlib

    p = (pathlib.Path(__file__).resolve().parents[1]
         / "app" / "db" / "models.py")
    src = p.read_text(encoding="utf-8")
    assert "danger_rank" in src, (
        "models.py must warn, at the `severity` column, that a second 1-5 "
        "scale runs the other way")
    # The warning must sit with the column it is about, not anywhere in a
    # 2,000-line file.
    i = src.index("danger_rank")
    j = src.find("severity", i)
    assert 0 < j - i < 2000, (
        "the danger_rank warning is not adjacent to the severity column")
