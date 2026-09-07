"""The pre-flight gate, on the substation path.

The gate has existed since the payload work landed, and `tnv/analyze.py` was
its only caller — the SOLAR pipeline. The failure it was written for was the
December 2025 Permian **substation** sortie: 220 `_V.JPG`, zero `_T.JPG`, the
payload never set to record thermal, nobody noticing until the card was on a
desk. `_expects_thermal_capture` has always returned True for a
`thermal_radiometric` substation. Nothing on that path called it, so the one
vertical the gate was built for was the one it did not cover.

⚠️ These tests exist because the existing substation suite could not catch
this. All 532 of its tests passed both before and after the gate was wired in:
none of them drives `tnv.substation.run()` far enough to reach it. A suite that
passes either way is not evidence, so every test below asserts against a run
that actually reaches the gate.
"""

import shutil
from pathlib import Path

import pytest

from tnv.preflight import PreflightGateError


REPO_ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = REPO_ROOT / "sites" / "example-substation-2026-05-22"

CHECKLIST_BLOCK = """
[pre_flight_gate]
checklist_completed = true
"""

BYPASS_BLOCK = """
[pre_flight_gate]
bypass = true
bypass_reason = "hand-flown sortie, no mission file"
"""


@pytest.fixture
def site(tmp_path):
    """A substation site copied from the shipped example, with no gate block."""
    dest = tmp_path / "substation-site"
    shutil.copytree(EXAMPLE, dest)
    assert "[pre_flight_gate]" not in (dest / "site.toml").read_text(encoding="utf-8")
    return dest


def _append(site_dir: Path, block: str) -> None:
    with open(site_dir / "site.toml", "a", encoding="utf-8") as fh:
        fh.write(block)


def _run(site_dir: Path):
    from tnv.substation import run
    return run(site_dir)


# --------------------------------------------------------------------------
# The gate is reached at all
# --------------------------------------------------------------------------

def test_substation_run_refuses_without_a_preflight_checklist(site):
    """The blast radius of wiring the gate in, asserted rather than assumed.

    Every substation site.toml in the repo today lacks `[pre_flight_gate]`,
    the shipped example included. That they now refuse is the intended
    behaviour and matches solar exactly.
    """
    with pytest.raises(PreflightGateError) as exc:
        _run(site)
    assert "no pre-flight checklist confirmation on file" in str(exc.value)


def test_the_refusal_names_a_fix_the_operator_can_actually_perform(site):
    """A gate that says only "blocked" gets bypassed or worked around.

    It must name the GUI panel and the CLI command, because the person
    reading it is standing in front of one or the other.
    """
    with pytest.raises(PreflightGateError) as exc:
        _run(site)
    message = str(exc.value)
    assert "Acquisition conditions" in message
    assert "tnv wizard preflight" in message


def test_a_completed_checklist_lets_the_run_proceed_past_the_gate(site):
    """The negative control.

    Without it, every assertion above passes for a gate that refuses
    everything — which is indistinguishable from a gate that works, and far
    worse.

    The example fixture's thermal image is a 0-byte placeholder, so the run
    still fails downstream. What matters is that it gets PAST the gate: the
    failure must not be a PreflightGateError.
    """
    _append(site, CHECKLIST_BLOCK)
    try:
        _run(site)
    except PreflightGateError:  # pragma: no cover - the failure this guards
        pytest.fail("a completed checklist must clear the gate")
    except Exception:
        pass  # any other failure is downstream of the gate, which is the point


def test_bypass_requires_a_reason(site):
    """`bypass = true` alone must not open the gate.

    A bypass with no reason is an unrecorded decision, which is the thing the
    audit trail exists to prevent.
    """
    _append(site, "\n[pre_flight_gate]\nbypass = true\n")
    with pytest.raises(PreflightGateError) as exc:
        _run(site)
    assert "bypass_reason" in str(exc.value)


def test_bypass_with_a_reason_clears_the_gate(site):
    _append(site, BYPASS_BLOCK)
    try:
        _run(site)
    except PreflightGateError:  # pragma: no cover
        pytest.fail("a reasoned bypass must clear the gate")
    except Exception:
        pass


# --------------------------------------------------------------------------
# The December failure itself
# --------------------------------------------------------------------------

def test_a_visible_only_mission_is_refused_on_the_substation_path(site, monkeypatch):
    """The whole reason this wiring exists.

    A KMZ that records `wide,zoom` produces visible frames only, and a thermal
    inspection cannot be built from them. Before this, the substation path
    would happily start such a run.
    """
    import tnv.preflight as pf

    _append(site, CHECKLIST_BLOCK)
    monkeypatch.setattr(
        pf, "_resolve_mission",
        lambda site_dir, checklist: pf.DjiMissionTemplate(
            available=True, payload_image_format="wide,zoom",
        ),
    )
    with pytest.raises(PreflightGateError) as exc:
        _run(site)
    message = str(exc.value)
    assert "no thermal/IR component" in message
    assert "DJI Pilot" in message


def test_a_thermal_mission_is_not_refused(site, monkeypatch):
    """Scoped, so the gate does not fire on flights it should not.

    A gate that refuses legitimate work is how a real gate gets switched off.
    """
    import tnv.preflight as pf

    _append(site, CHECKLIST_BLOCK)
    monkeypatch.setattr(
        pf, "_resolve_mission",
        lambda site_dir, checklist: pf.DjiMissionTemplate(
            available=True, payload_image_format="wide,ir",
        ),
    )
    try:
        _run(site)
    except PreflightGateError:  # pragma: no cover
        pytest.fail("a mission that records IR must clear the gate")
    except Exception:
        pass


# --------------------------------------------------------------------------
# What the audit log records
# --------------------------------------------------------------------------

def test_a_blocked_run_does_not_log_itself_as_started(site):
    """`pipeline.run_started` must not appear for a run that never began.

    The gate sits after the audit identity is resolved and before
    `run_started`, so the compliance log carries the gate outcome without
    claiming a run happened.
    """
    import json

    with pytest.raises(PreflightGateError):
        _run(site)

    log = site / "analysis" / "audit_log.jsonl"
    if not log.exists():
        return  # nothing written at all is also correct
    events = [json.loads(line)["event_type"] for line in
              log.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert "pipeline.run_started" not in events, events
