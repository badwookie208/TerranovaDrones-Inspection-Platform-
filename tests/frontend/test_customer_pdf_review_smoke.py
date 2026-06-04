from __future__ import annotations

"""Streamlit smoke for the customer-PDF view rendering.

Uses ``streamlit.testing.v1.AppTest`` to load the review view as a
real Streamlit page without spinning a browser. Verifies:

* The customer-PDF view actually renders without raising.
* The empty-state copy (no sites under sites/) appears when the repo
  is bare.
* When a site exists, the four panels' headers show up.

We do NOT drive the existing Detection Review view in these tests —
that surface predates PR E and has its own larger test footprint;
the smoke here just guards that the view-switcher + customer-PDF
view don't regress on import.
"""

import importlib
import textwrap
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest


def _smoke_script(repo_root: Path) -> str:
    """Render the customer-PDF view standalone (not via the full
    frontend/app.py shell) so the smoke is fast + immune to changes
    in the detection-review path."""
    return textwrap.dedent(
        f"""
        from pathlib import Path
        import sys
        sys.path.insert(0, {str(Path(__file__).resolve().parents[2])!r})
        from frontend.customer_pdf_review import render
        render(Path({str(repo_root)!r}))
        """
    )


def test_view_renders_empty_state_when_no_sites(tmp_path: Path):
    at = AppTest.from_string(_smoke_script(tmp_path))
    at.run()
    assert not at.exception, at.exception
    # Empty state copy mentions onboarding through the operator GUI.
    info_texts = [el.value for el in at.info]
    assert any("No sites under" in (txt or "") for txt in info_texts)


def test_view_renders_panels_when_a_site_exists(tmp_path: Path):
    (tmp_path / "sites" / "smoke-2026-06-04").mkdir(parents=True)
    at = AppTest.from_string(_smoke_script(tmp_path))
    at.run()
    assert not at.exception, at.exception
    # Five subheaders for the five panels.
    subheader_texts = [el.value for el in at.subheader]
    expected = [
        "1 · Upload customer PDFs",
        "2 · Extract findings",
        "3 · Review extracted findings",
        "4 · Manual placement",
        "5 · Labeled ortho",
        "6 · Ask the findings",
    ]
    for header in expected:
        assert any(header in (txt or "") for txt in subheader_texts), header


def test_review_module_imports_clean():
    """A second guard: importing the review module triggers no syntax
    or import error against the current Streamlit pin. The AppTest
    above would catch this, but a bare ``importlib.import_module``
    surfaces the failure with a much smaller traceback."""
    mod = importlib.import_module("frontend.customer_pdf_review")
    assert hasattr(mod, "render")
