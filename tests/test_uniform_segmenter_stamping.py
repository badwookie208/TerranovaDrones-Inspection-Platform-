from __future__ import annotations

"""The uniform detector must declare the segmenter that produced its inputs.

The publishability gate splits ``model_version`` on ``"+"`` and requires EVERY
component to carry ``-prod``. A component that emits no records of its own —
the panel-row segmenter — is therefore invisible to it unless its version is
stamped onto the records it shaped. ``_combine_model_versions``'s own docstring
puts it plainly: *the stamping, not the check, is the weak link*.

The hotspot path got that stamping in #405. The uniform post-pass was added later
and did not: its records read ``uniform_anomaly-x.y.z-<stage>`` alone, while every
module observation it clusters comes from ``module_sink``, filled inside
``_detect_per_module`` AFTER ``segmenter.segment()``.

Consequence if left alone: promoting uniform to ``-prod`` would publish findings
whose every input came from a ``-candidate`` segmenter, and the gate would say the
run was fine. The hole is invisible until the day someone promotes — which is
exactly when it does damage.
"""

import pytest

pytest.importorskip("torch")

from ml.inference.solar.thermal._version import MODEL_VERSION_REGISTRY
from ml.inference.solar.thermal.detect import _combine_model_versions
from tnv.detect import _is_publishable_model_version


def _uniform_mv(uniform_stage: str, segment_stage: str) -> str:
    """The version string tnv.detect composes for a uniform record."""
    return _combine_model_versions(
        f"uniform_anomaly-0.1.0-{uniform_stage}",
        segmenting=f"module_segmenter-0.2.0-{segment_stage}",
    )


def test_the_stamped_version_carries_a_segment_component():
    mv = _uniform_mv("candidate", "candidate")

    assert mv.startswith("uniform_anomaly-")
    assert "+segment:module_segmenter-" in mv


def test_a_prod_uniform_fed_by_a_candidate_segmenter_is_NOT_publishable():
    """🔴 THE LOAD-BEARING TEST — the exact case promotion would hit.

    Promote uniform alone and this must still fail the gate, because the
    segmenter that decided which pixels became modules is not promoted.
    """
    assert _is_publishable_model_version(_uniform_mv("prod", "candidate")) is False


def test_both_prod_is_publishable():
    assert _is_publishable_model_version(_uniform_mv("prod", "prod")) is True


@pytest.mark.parametrize("uniform_stage,segment_stage", [
    ("candidate", "prod"),
    ("candidate", "candidate"),
    ("scaffold", "prod"),
])
def test_any_non_prod_component_blocks(uniform_stage, segment_stage):
    assert _is_publishable_model_version(
        _uniform_mv(uniform_stage, segment_stage)) is False


def test_an_unstamped_uniform_record_would_slip_the_gate_once_promoted():
    """Why the stamping matters, stated as the failure it prevents.

    This is the OLD behaviour: a bare uniform version with no segment component.
    At -prod it passes the gate while the segmenter is unexamined — which is what
    would have shipped.
    """
    unstamped_prod = "uniform_anomaly-0.1.0-prod"

    assert _is_publishable_model_version(unstamped_prod) is True      # the hole
    assert _is_publishable_model_version(_uniform_mv("prod", "candidate")) is False


def test_tnv_detect_composes_the_stamp_rather_than_a_bare_version():
    """Reads the emit site itself, so removing the stamp fails here.

    A behavioural test would need a full detect run with real frames; this asserts
    the one line that matters is present and that it uses the registry rather than
    a literal.
    """
    import inspect

    import tnv.detect

    src = inspect.getsource(tnv.detect)
    assert "_combine_model_versions(" in src, (
        "tnv.detect no longer composes a uniform model_version — a bare version "
        "leaves the segmenter invisible to the publishability gate")
    assert 'segmenting=str(MODEL_VERSION_REGISTRY["segment"])' in src


def test_the_registry_still_pins_both_components():
    """If either key disappears the stamp silently degrades."""
    assert "uniform" in MODEL_VERSION_REGISTRY
    assert "segment" in MODEL_VERSION_REGISTRY
