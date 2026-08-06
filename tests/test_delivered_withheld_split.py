from __future__ import annotations

"""A run may now contain both proven and unproven findings. Only the proven ones
may be delivered — and the report must SAY which classes it covers.

Since 2026-08-06 `uniform_anomaly` and `module_segmenter` are -prod (scope-limited)
while `hotspot_unet` stays -candidate, having found 0 of 39 marked hotspots. So a
single run legitimately produces dead-string findings that may be delivered and
hotspot findings that may not.

Two failure modes, opposite in kind, and both are tested here:

1. **Delivering the unproven.** A customer export containing -candidate findings is
   the thing the publishability gate exists to prevent.
2. **Silently omitting a class.** A report that just… has no hotspots in it reads as
   "your array has no hotspots". The reader cannot tell that from "we did not report
   them", and would reasonably assume the first. The coverage statement is what makes
   the difference legible, so it is asserted, not left to the template.
"""

import pytest

from tnv.analyze import _coverage_statement
from tnv.classify import ClassifiedAnomaly
from tnv.detect import _is_publishable_model_version

PROD = "uniform_anomaly-0.1.0-prod+segment:module_segmenter-0.2.0-prod"
CANDIDATE = "hotspot_unet-0.4.0-candidate+segment:module_segmenter-0.2.0-prod"


def _anom(idx, class_slug, mv):
    return ClassifiedAnomaly(
        id=f"a{idx}", lat=32.11, lon=-102.55, delta_t_c=5.3,
        class_slug=class_slug, class_name=class_slug.replace("_", " ").title(),
        severity="High", confidence=0.9, recommended_action="x",
        production_derate=1.0, address="—", priority="P0", model_version=mv,
    )


def _split(anoms):
    delivered = [a for a in anoms
                 if a.model_version is None
                 or _is_publishable_model_version(a.model_version)]
    withheld = [a for a in anoms if a not in delivered]
    return delivered, withheld


def test_the_uniform_stack_delivers_and_the_candidate_head_does_not():
    """🔴 THE LOAD-BEARING SPLIT."""
    anoms = [_anom(1, "module_outage", PROD),
             _anom(2, "string_outage", PROD),
             _anom(3, "single_cell_hotspot", CANDIDATE)]

    delivered, withheld = _split(anoms)

    assert [a.id for a in delivered] == ["a1", "a2"]
    assert [a.id for a in withheld] == ["a3"]


def test_coverage_names_the_withheld_classes_and_the_reason():
    """A class that vanishes without explanation reads as 'none found'."""
    delivered, withheld = _split([
        _anom(1, "module_outage", PROD),
        _anom(2, "single_cell_hotspot", CANDIDATE),
        _anom(3, "single_cell_hotspot", CANDIDATE)])

    cov = _coverage_statement(delivered, withheld)

    assert cov["delivered_classes"] == ["module_outage"]
    assert cov["withheld_classes"] == ["single_cell_hotspot"]
    assert cov["withheld_count"] == 2
    assert cov["withheld_by_class"] == {"single_cell_hotspot": 2}
    assert "not reported here" in cov["withheld_reason"]


def test_a_fully_proven_run_makes_no_coverage_caveat():
    """Nothing withheld => no scope paragraph, so an ordinary report is unchanged."""
    delivered, withheld = _split([_anom(1, "module_outage", PROD)])

    cov = _coverage_statement(delivered, withheld)

    assert cov["withheld_count"] == 0
    assert cov["withheld_classes"] == []
    assert cov["withheld_reason"] is None


def test_a_row_with_no_model_version_still_delivers():
    """Hand-authored / Terra-era rows predate this gate and must not be swept up."""
    delivered, withheld = _split([_anom(1, "module_outage", None)])

    assert len(delivered) == 1 and withheld == []


def test_a_candidate_segmenter_withholds_even_a_prod_head():
    """The whole chain has to be prod — the reason uniform stamps its segmenter."""
    mv = "uniform_anomaly-0.1.0-prod+segment:module_segmenter-0.2.0-candidate"
    delivered, withheld = _split([_anom(1, "module_outage", mv)])

    assert delivered == [] and len(withheld) == 1


def test_the_template_states_scope_when_something_is_withheld():
    """The section is conditional; assert the condition and the wording exist, since
    the whole protection is that a reader is TOLD."""
    from pathlib import Path

    tpl = Path("templates/report.html.j2").read_text(encoding="utf-8")

    assert "Scope of this inspection" in tpl
    assert "summary.coverage.withheld_count" in tpl
    assert "summary.coverage.withheld_classes" in tpl
    assert "summary.coverage.withheld_reason" in tpl
