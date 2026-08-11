"""The report's priority pills must be readable.

🔴 EVERY PILL WAS `color: white`, AND TWO OF THE FOUR FAILED WCAG AA at their
8pt bold size (which needs 4.5:1):

    P0 #dc2626  white 4.83  ok
    P1 #ea580c  white 3.56  FAIL
    P2 #ca8a04  white 2.94  FAIL
    P3 #6b7280  white 4.83  ok

⚠️ The two that PASSED are the extremes. Anyone sanity-checking this by eye
would have looked at P0 (red) and P3 (grey), seen crisp white text, and moved
on — the failures are in the middle of the scale, which is also where the
reader has an actual decision to make ("monitor + schedule").

⭐ THIS TEST COMPUTES THE RATIO RATHER THAN PINNING THE HEX VALUES. Asserting
`color: #000000` would pass for a palette that had drifted somewhere unreadable;
asserting the CONTRAST holds means the pills stay legible no matter which
background someone picks later. The backgrounds are deliberately mutable — they
are synced to the web app's `severity-*` tokens — so the invariant has to be
about the RELATIONSHIP, not the values.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

TEMPLATE = Path(__file__).resolve().parents[1] / "templates" / "report.html.j2"

#: WCAG 2.1 AA for text below 18pt (or below 14pt bold). The pills are 8pt.
_AA_NORMAL_TEXT = 4.5

_RULE = re.compile(
    r"\.priority-(P\d)\s*\{\s*background:\s*(#[0-9a-fA-F]{6})\s*;\s*"
    r"color:\s*(#[0-9a-fA-F]{6})\s*;",
)


def _channels(hex_colour: str) -> tuple[float, float, float]:
    h = hex_colour.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def _relative_luminance(rgb: tuple[float, float, float]) -> float:
    def linear(channel: float) -> float:
        c = channel / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (linear(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(a: str, b: str) -> float:
    """WCAG 2.1 contrast ratio between two hex colours."""
    la, lb = _relative_luminance(_channels(a)), _relative_luminance(_channels(b))
    lighter, darker = max(la, lb), min(la, lb)
    return (lighter + 0.05) / (darker + 0.05)


def _pills() -> dict[str, tuple[str, str]]:
    """``{priority: (background, colour)}`` parsed from the template."""
    return {
        name: (background, colour)
        for name, background, colour in _RULE.findall(
            TEMPLATE.read_text(encoding="utf-8")
        )
    }


# --------------------------------------------------------------------------- #
# The maths first — a contrast helper nobody has seen reject anything is not    #
# evidence of anything (the drift-guard lesson, #585).                          #
# --------------------------------------------------------------------------- #


def test_the_contrast_helper_agrees_with_known_values():
    assert contrast_ratio("#000000", "#ffffff") == pytest.approx(21.0, abs=0.01)
    assert contrast_ratio("#ffffff", "#ffffff") == pytest.approx(1.0, abs=0.01)
    # The two that used to fail, against the white they used to use.
    assert contrast_ratio("#ea580c", "#ffffff") == pytest.approx(3.56, abs=0.05)
    assert contrast_ratio("#ca8a04", "#ffffff") == pytest.approx(2.94, abs=0.05)


def test_the_helper_rejects_the_old_combination():
    """⭐ The guard must be able to go red. These are the exact pairings that
    shipped, and they must not be able to pass."""
    for background in ("#ea580c", "#ca8a04"):
        assert contrast_ratio(background, "#ffffff") < _AA_NORMAL_TEXT


# --------------------------------------------------------------------------- #
# The template                                                                  #
# --------------------------------------------------------------------------- #


def test_all_four_pills_are_declared():
    pills = _pills()
    assert set(pills) == {"P0", "P1", "P2", "P3"}, (
        f"expected four priority pills, parsed {sorted(pills)} — if the CSS was "
        f"restructured, update this test's parser rather than deleting it"
    )


@pytest.mark.parametrize("priority", ["P0", "P1", "P2", "P3"])
def test_pill_text_meets_wcag_aa(priority):
    background, colour = _pills()[priority]
    ratio = contrast_ratio(background, colour)
    assert ratio >= _AA_NORMAL_TEXT, (
        f"{priority}: {colour} on {background} is {ratio:.2f}:1, below the "
        f"{_AA_NORMAL_TEXT}:1 WCAG AA minimum for 8pt text. Change the "
        f"FOREGROUND — the backgrounds are the report's severity palette and "
        f"are synced to the web app's severity-* tokens."
    )


def test_no_pill_relies_on_the_shared_colour():
    """The shared `.priority-pill` rule must not set `color`, or a per-pill
    foreground could be silently overridden by ordering."""
    css = TEMPLATE.read_text(encoding="utf-8")
    shared = re.search(r"\.priority-pill\s*\{([^}]*)\}", css)
    assert shared, "the shared .priority-pill rule went missing"
    assert "color:" not in shared.group(1), (
        "the shared rule sets a colour again — that is what made every pill "
        "white in the first place"
    )
