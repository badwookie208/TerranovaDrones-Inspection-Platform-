"""The customer-facing path must not consume ABSOLUTE temperature.

This is the premise the 2026-08-25 rewrite of the extractor `-prod` criterion
rests on. That rewrite withdrew the contact-probe clauses on the grounds that
IEC TS 62446-3 §5.4.2 classifies drone survey as a *simplified* inspection —
one in which "no absolute temperatures are determined" — AND that this
codebase's deliverable genuinely does not use them.

The second half is the part that can rot. If someone adds `peak_temp_c` to a
report, a severity rule or the loss model, the criterion's justification is
silently invalidated and `-prod` would be gated on the wrong thing again.

⚠️ Deliberately NOT a test that pins the criterion's PROSE. A guard over wording
proves a claim is stable, never that it is true — that failure already happened
once here, where a test asserted "the flight's UTC offset is NOT stored" and
held a falsehood in place for ten days. This pins the CODE FACT instead.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent

#: Fields that carry an absolute temperature. `delta_t_c` is deliberately absent:
#: it is a within-frame difference, immune to both the NUC sawtooth (a rigid
#: offset that cancels) and largely to reflected-temperature error.
_ABSOLUTE_FIELDS = ("peak_temp_c", "baseline_temp_c")

#: The modules that decide what a customer is told. Severity, class, recommended
#: action and the loss figure all come from here.
_CUSTOMER_PATH = (
    "tnv/report.py",
    "tnv/classify.py",
    "tnv/production_loss.py",
)


@pytest.mark.parametrize("rel", _CUSTOMER_PATH)
@pytest.mark.parametrize("field", _ABSOLUTE_FIELDS)
def test_the_customer_path_does_not_consume_absolute_temperature(rel, field):
    path = _ROOT / rel
    assert path.is_file(), f"{rel} moved — update this guard rather than deleting it"
    src = path.read_text(encoding="utf-8")

    # Ignore comment lines: prose ABOUT absolute temperature is fine and
    # expected; it is a code reference that would break the premise.
    code = "\n".join(
        line for line in src.splitlines() if not line.lstrip().startswith("#")
    )
    assert field not in code, (
        f"{rel} now references {field!r}. The extractor -prod criterion "
        "(thermography/extract/solar/rjpeg.py) withdrew its absolute-temperature "
        "clauses BECAUSE the customer path was ΔT-only. If that is no longer "
        "true, the criterion needs revisiting — do not just delete this test."
    )


def test_the_guard_is_not_vacuous():
    """Anti-vacuity: the files must exist, be non-trivial, and actually be the
    ones that decide severity — otherwise the assertions above pass by reading
    empty strings."""
    for rel in _CUSTOMER_PATH:
        src = (_ROOT / rel).read_text(encoding="utf-8")
        assert len(src) > 2000, f"{rel} is suspiciously small"
    # `delta_t_c` IS what the customer path keys on — if this ever fails, the
    # deliverable has stopped being ΔT-based and the premise is gone.
    classify = (_ROOT / "tnv/classify.py").read_text(encoding="utf-8")
    assert "delta_t_c" in classify


def test_the_iec_severity_thresholds_are_expressed_as_delta_t():
    """The other half of the premise: the thresholds themselves are ΔT."""
    cfg = (_ROOT / "config/iec_thresholds.toml").read_text(encoding="utf-8")
    assert re.search(r"^delta_t_c_min\s*=", cfg, re.M), (
        "the IEC threshold config no longer keys on delta_t_c"
    )
