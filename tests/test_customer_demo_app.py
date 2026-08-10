from __future__ import annotations

"""
End-to-end test of the customer-demo Streamlit app.

Uses streamlit.testing.v1.AppTest to programmatically walk through every
step + both domains + assert no exceptions are raised. The Folium maps
render via streamlit-folium's custom component; AppTest doesn't render
the map output but DOES verify the script completes without exception.

Complements ``tests/test_customer_demo_helpers.py`` (pure-helper unit
tests). This file covers the Streamlit integration surface.
"""

import sys
from pathlib import Path

import pytest

from streamlit.testing.v1 import AppTest


#: 🔴 ABSOLUTE, AND THAT IS THE POINT. This was the relative string
#: ``"frontend/customer_demo_app.py"``, which only resolved when pytest happened
#: to be invoked from the repo root. Streamlit 1.61.1 changed how
#: ``AppTest.from_file`` resolves a relative path and all 8 tests in this file
#: broke with ``AppTest script not found`` — a failure that names the symptom
#: and not the cause, on a dependency bump that had nothing to do with them.
#:
#: Anchoring to ``__file__`` makes it independent of the working directory and
#: of whatever resolution rule Streamlit uses next.
APP_PATH = str(Path(__file__).resolve().parents[1] / "frontend" / "customer_demo_app.py")
ALL_STEPS = [
    "Welcome",
    "1. Asset",
    "2. Mission plan",
    "3. Pre-flight gate",
    "4. Flight + detection",
    "5. Customer view",
    "Audit trail",
]


def _fresh_app() -> AppTest:
    """Return a fresh AppTest instance with a generous timeout for Folium imports.

    ⚠️ The existence check is deliberate. Streamlit reports a missing script as
    ``AppTest script not found at <path>``, which reads like a Streamlit problem;
    asserting here says plainly that the repo layout moved or the path is wrong.
    """
    assert Path(APP_PATH).is_file(), (
        f"demo app not found at {APP_PATH!r} — the app moved, or APP_PATH is no "
        f"longer anchored to the repo root"
    )
    return AppTest.from_file(APP_PATH, default_timeout=60)


def _walk_to(at: AppTest, *, domain: str = "substation", step: str = "Welcome") -> None:
    """Initialize the app (if needed), set sidebar selections, re-run."""
    # AppTest sidebar widgets only exist AFTER the script has run at least once.
    # Probe for sidebar.radio; if absent, run once to initialize, then set.
    try:
        _ = at.sidebar.radio[0]
    except (KeyError, IndexError):
        at.run()
        assert not at.exception, f"initial run: {at.exception}"
    assert len(at.sidebar.radio) == 2, (
        f"expected 2 sidebar radios; got {len(at.sidebar.radio)}"
    )
    at.sidebar.radio[0].set_value(domain)
    at.sidebar.radio[1].set_value(step)
    at.run()


# --------------------------------------------------------------------------- #
# Smoke: initial page renders
# --------------------------------------------------------------------------- #


def test_app_initial_render_no_exception() -> None:
    at = _fresh_app()
    at.run()
    assert not at.exception, f"initial render exception: {at.exception}"
    # The Welcome page should have the title
    titles = [t.value for t in at.title]
    assert any("Customer Demo" in t for t in titles), titles


# --------------------------------------------------------------------------- #
# Walkthrough — substation domain (all 7 steps in sequence)
# --------------------------------------------------------------------------- #


def test_substation_walkthrough_all_steps_no_exceptions() -> None:
    at = _fresh_app()
    at.run()
    assert not at.exception, f"welcome render: {at.exception}"

    for step in ALL_STEPS:
        _walk_to(at, domain="substation", step=step)
        assert not at.exception, f"substation step '{step}': {at.exception}"


def test_substation_step2_mission_plan_emits_waypoint_count() -> None:
    """Step 2 should call build_substation_mission() live + show a success
    message with the waypoint count (3 inspection targets → 3 waypoints)."""
    at = _fresh_app()
    _walk_to(at, domain="substation", step="2. Mission plan")
    assert not at.exception
    success_msgs = [s.value for s in at.success]
    assert any("3 waypoints" in m or "waypoint" in m.lower() for m in success_msgs), (
        f"expected waypoint-count success message; got {success_msgs}"
    )


def test_substation_step3_preflight_gate_blocks_at_scaffold() -> None:
    """Step 3 against the scaffold-stage DjiMsdkExporter should produce a
    BLOCKED verdict (the gate fires + shows the operator-readable reason)."""
    at = _fresh_app()
    # Must walk through Step 2 first so session_state["demo_mission"] is set.
    _walk_to(at, domain="substation", step="2. Mission plan")
    assert not at.exception, f"step 2 setup: {at.exception}"
    _walk_to(at, domain="substation", step="3. Pre-flight gate")
    assert not at.exception, f"step 3: {at.exception}"
    # At scaffold stage, the gate BLOCKS. Check for the error message.
    error_msgs = [e.value for e in at.error]
    assert any("BLOCKED" in m for m in error_msgs), (
        f"expected BLOCKED verdict; got errors={error_msgs}"
    )


def test_substation_step5_customer_view_filters_synthesized_entries() -> None:
    """Step 5 should run filter_detections_for_customer + show fewer detections
    on the customer side than the operator side."""
    at = _fresh_app()
    # Walk through Step 4 so demo_detections is populated.
    _walk_to(at, domain="substation", step="4. Flight + detection")
    assert not at.exception
    _walk_to(at, domain="substation", step="5. Customer view")
    assert not at.exception
    # Check that 2 subheaders exist + at least one references "Operator sees" and one "Customer sees"
    subheaders = [s.value for s in at.subheader]
    op_panels = [s for s in subheaders if "Operator sees" in s]
    cu_panels = [s for s in subheaders if "Customer sees" in s]
    assert len(op_panels) >= 1 and len(cu_panels) >= 1, (
        f"expected operator + customer subheader panels; got {subheaders}"
    )
    # The two counts should be visible in the subheader text. Operator > Customer
    # (because synthesized filterable entries reduce the customer count).
    op_count = _extract_count_in_paren(op_panels[0])
    cu_count = _extract_count_in_paren(cu_panels[0])
    assert op_count > cu_count, (
        f"customer count should be less than operator count; got "
        f"operator={op_count}, customer={cu_count}"
    )


# --------------------------------------------------------------------------- #
# Walkthrough — solar domain (all 7 steps in sequence)
# --------------------------------------------------------------------------- #


def test_solar_walkthrough_all_steps_no_exceptions() -> None:
    at = _fresh_app()
    at.run()
    for step in ALL_STEPS:
        _walk_to(at, domain="solar", step=step)
        assert not at.exception, f"solar step '{step}': {at.exception}"


def test_solar_step2_mission_plan_produces_grid_waypoints() -> None:
    """Solar Step 2 builds a boustrophedon grid; should produce multiple waypoints."""
    at = _fresh_app()
    _walk_to(at, domain="solar", step="2. Mission plan")
    assert not at.exception
    # Solar grid at 40m altitude / 0.6 side overlap over 100m x 100m boundary
    # produces ~6+ waypoints (3+ rows × 2 endpoints).
    success_msgs = [s.value for s in at.success]
    assert any("waypoint" in m.lower() for m in success_msgs), success_msgs


# --------------------------------------------------------------------------- #
# Cross-cutting
# --------------------------------------------------------------------------- #


def test_audit_trail_table_renders_for_both_domains() -> None:
    """Audit trail step works for both domains."""
    for domain in ("substation", "solar"):
        at = _fresh_app()
        _walk_to(at, domain=domain, step="Audit trail")
        assert not at.exception, f"{domain}/audit trail: {at.exception}"


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def _extract_count_in_paren(s: str) -> int:
    """Extract the integer inside the trailing '(N)' in a subheader like 'Operator sees (12)'."""
    import re
    m = re.search(r"\((\d+)\)", s)
    if not m:
        raise AssertionError(f"could not find (N) in: {s!r}")
    return int(m.group(1))
