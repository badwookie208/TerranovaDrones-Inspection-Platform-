"""The diode memo's dollar figures must match the model that produces them.

🔴 WHY. `docs/scoping/bypass-diode-band-2026-08-25.md` quoted **$21.15 per
module-year** and **$295.78 for 42 modules**. Both had the PERFORMANCE RATIO
applied — which is #601, the defect that made every dollar in every delivered
report ~17% too low. `tnv/production_loss.py` says it outright: *"There is no
performance-ratio term in that chain, on purpose — the specific yield already
carries it"*, and `LossModel.performance_ratio` adds that reintroducing it is a
regression.

The CODE has had a guard against that since #601. **Prose had none.** So the same
arithmetic error walked straight back in through a scoping memo — the one place
nobody was looking — and sat there for two days informing a commercial argument.

This derives both figures from `site.toml` through the real model rather than
pinning literals, so the memo cannot drift from the arithmetic it describes, and
a change to the site's yield or tariff updates the expectation instead of
breaking the test for the wrong reason.
"""
from __future__ import annotations


import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MEMO = ROOT / "docs" / "scoping" / "bypass-diode-band-2026-08-25.md"

#: 🔴 NOT IN THE REPO. `sites/` has been gitignored since #557 — it holds real
#: customer imagery and configuration (ADR-0032) — with only named fixtures
#: re-admitted. This site is a real customer record, so the derivation tests below
#: can only run on a machine that has the flight.
#:
#: ⚠️ I shipped this file without noticing, and it broke CI on merge: the tests
#: passed locally, where the site exists, and could ONLY ever fail on a runner.
#: A test whose subject is untracked is not a test the pipeline can run.
SITE = ROOT / "sites" / "permian-block087-2026-08-11" / "site.toml"
_HAVE_SITE = SITE.is_file()
_NEEDS_SITE = pytest.mark.skipif(
    not _HAVE_SITE,
    reason="sites/ is gitignored (#557); the derivation runs where the flight is")

#: The derate the memo prices against — one bypassed sub-string of three.
#: Externally sourced, unlike the ΔT band in the same memo: Sitemark publishes
#: 33.33% for a Single Bypassed Substring and Raptor Maps' glossary carries
#: "typically 1/3 of the module".
DERATE = 0.333
N_MODULES = 42


def _loss_model() -> dict:
    cfg = tomllib.loads(SITE.read_text(encoding="utf-8"))
    return cfg.get("loss_model", {}) or {}


def _per_module_year() -> float:
    """kW x specific yield x tariff — and deliberately NOT x performance_ratio.

    ⚠️ The site states module size in WATTS (`module_w_dc`), not kW. An earlier
    version of this file read a `module_kw` key that does not exist; a probe with
    an `or 0.4` fallback had been quietly returning the right number for the
    wrong reason, which is why the anti-vacuity test below exists.
    """
    m = _loss_model()
    return (float(m["module_w_dc"]) / 1000.0) * float(
        m["specific_yield_kwh_per_kw"]) * float(m["tariff_usd_per_kwh"])


@_NEEDS_SITE
def test_the_site_still_carries_the_inputs_this_test_reads():
    """Anti-vacuity: if the keys were renamed, every assertion below would be
    comparing two numbers derived from the same missing value."""
    m = _loss_model()
    for key in ("module_w_dc", "specific_yield_kwh_per_kw", "tariff_usd_per_kwh"):
        assert key in m, f"{key} missing from site.toml [loss_model]"
    assert _per_module_year() > 0


@_NEEDS_SITE
def test_the_memo_quotes_the_UNDISCOUNTED_per_module_figure():
    expected = _per_module_year()
    text = MEMO.read_text(encoding="utf-8")
    assert f"${expected:.2f} per module-year" in text, (
        f"the memo should quote ${expected:.2f} per module-year "
        f"(kW x yield x tariff, no performance ratio)")


@_NEEDS_SITE
def test_the_memo_quotes_the_UNDISCOUNTED_fleet_figure():
    expected = _per_module_year() * DERATE * N_MODULES
    text = MEMO.read_text(encoding="utf-8")
    assert f"${expected:.2f} /yr" in text, (
        f"the memo should quote ${expected:.2f}/yr for {N_MODULES} modules "
        f"at derate {DERATE}")


@_NEEDS_SITE
def test_the_performance_ratio_figures_are_GONE_and_stay_gone():
    """⛔ The specific regression. These two values are what the arithmetic
    produces WITH the performance ratio applied, i.e. #601 restated in prose."""
    m = _loss_model()
    pr = float(m.get("performance_ratio", 0.83))
    wrong_module = _per_module_year() * pr
    wrong_fleet = wrong_module * DERATE * N_MODULES
    text = MEMO.read_text(encoding="utf-8")

    body = text.split("CORRECTED 2026-08-27")[0]
    for wrong, label in ((wrong_module, "per-module"), (wrong_fleet, "fleet")):
        assert f"{wrong:.2f}" not in body, (
            f"the {label} figure {wrong:.2f} has the performance ratio applied — "
            f"that is #601, and `tnv/production_loss.py` says the specific yield "
            f"already carries it")


def test_the_memo_does_not_claim_the_delta_T_BAND_is_sourced():
    """The 0.333 derate has public citations; the ΔT band does not. They sit in
    the same block, and the risk is the sourced one lending authority to the
    unsourced one."""
    text = MEMO.read_text(encoding="utf-8")
    assert "do not let the two borrow each other's authority" in text, (
        "the memo must keep the sourced derate and the unsourced band distinct")


#: ⚠️ These literals track `[loss_model].module_w_dc`. They moved 25.48 -> 25.80
#: and 356.36 -> 360.82 on 2026-08-30 when the module nameplate was read off the
#: array (JinkoSolar JKM405M-72HL-V, 405 W) and the site's inferred 400 W was
#: corrected. The derivation tests above are what caught the memo drifting.
@pytest.mark.parametrize("figure", ["25.80", "360.82"])
def test_the_corrected_figures_are_the_ones_present(figure):
    """⭐ Runs EVERYWHERE, including CI, because it needs only the memo.

    The derivation tests above are the better guard but they are skipped wherever
    the flight is absent — which is every runner. This one carries the regression
    on its own: the corrected values must be what a reader sees."""
    assert figure in MEMO.read_text(encoding="utf-8")


#: The same two figures with the performance ratio (0.83) wrongly applied --
#: #601. Recomputed at 405 W alongside the correct pair, so the guard keeps
#: testing the CURRENT arithmetic rather than a historical pair that can no
#: longer appear for an unrelated reason.
@pytest.mark.parametrize("wrong", ["21.41", "299.48"])
def test_the_PERFORMANCE_RATIO_VALUES_never_come_back(wrong):
    """⛔ The regression itself, guarded without needing the site.

    These are #601's values — the arithmetic with the performance ratio applied.
    Pinned as literals ON PURPOSE: the derived test that computes them is skipped
    on every CI runner, so if this one did not exist the guard would be decorative
    exactly where it is most needed. The correction note is excluded from the
    search, since it quotes both figures in order to explain them."""
    body = MEMO.read_text(encoding="utf-8").split("CORRECTED 2026-08-27")[0]
    assert wrong not in body
