"""Drift-guards for ``docs/operator/stewardship-mode.md`` (PR β
of the stewardship-mode enforcement arc, memo at
``docs/scoping/stewardship-mode-arc-2026-06-08.md``).

The landing page is the canonical operator-facing surface for
stewardship-mode posture. These tests fail loudly if a future
edit drops the canonical event name, breaks the ADR-0025
citation, omits a stewardship domain, or unlinks the back-
references from `how-to-run.md` / `wizard-family.md`.

The drift-guards are pure-text checks (the page itself is
prose), so they don't import any platform module.
"""
from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def docs_dir(repo_root: Path) -> Path:
    return repo_root / "docs" / "operator"


@pytest.fixture(scope="module")
def landing_page_text(docs_dir: Path) -> str:
    page = docs_dir / "stewardship-mode.md"
    assert page.is_file(), (
        f"{page} is missing. PR β of the stewardship-mode arc "
        "ships this landing page."
    )
    return page.read_text(encoding="utf-8")


def test_landing_page_carries_canonical_event_name(landing_page_text: str):
    """The page must cite ``pipeline.stewardship_mode_run`` so
    audit-dashboard consumers can copy-paste the query example
    directly."""
    assert "pipeline.stewardship_mode_run" in landing_page_text, (
        "stewardship-mode.md is missing the canonical event name "
        "`pipeline.stewardship_mode_run`. Operators need it to "
        "construct audit-dashboard queries."
    )


def test_landing_page_cites_adr_0025(landing_page_text: str):
    """The page must cite ADR-0025 (the authoritative strategic-
    focus ADR). Without the cite, operators can't trace the
    posture back to its source."""
    assert "ADR-0025" in landing_page_text


def test_landing_page_lists_both_stewardship_domains(landing_page_text: str):
    """Both stewarded modalities must be named so an operator
    reading the page knows which pipelines are affected. Case-
    sensitive lowercase match to mirror the canonical domain
    strings in ``tnv.audit_log._VALID_DOMAINS``."""
    assert "methane" in landing_page_text
    assert "agriculture" in landing_page_text


def test_landing_page_references_pytest_marker(landing_page_text: str):
    """The page must surface the ``@pytest.mark.stewardship``
    marker discipline so engineers writing new tests in stewarded
    domains discover the enforcement at the right moment."""
    assert "pytest.mark.stewardship" in landing_page_text


def test_landing_page_references_naics_callout(landing_page_text: str):
    """The customer-wizard NAICS callout is a load-bearing piece
    of the operator-facing surface; the page must call it out by
    name (the four prefix codes) so onboarding operators can
    cross-reference."""
    for prefix in ("111", "112", "211", "213"):
        assert prefix in landing_page_text, (
            f"stewardship-mode.md is missing the NAICS prefix "
            f"{prefix!r} from the customer-onboarding callout "
            "table."
        )


def test_landing_page_documents_reactivation_path(landing_page_text: str):
    """The page must document how to reactivate a stewarded
    modality (single supersession ADR citing ADR-0025) so the
    door isn't operationally sealed shut."""
    text = landing_page_text.lower()
    assert "reactivat" in text, (
        "stewardship-mode.md must document the reactivation path "
        "(supersession ADR citing ADR-0025)."
    )
    assert "supersed" in text


def test_how_to_run_top_of_file_banner_links_to_landing_page(
    docs_dir: Path,
):
    """`how-to-run.md` is the first surface operators read. Its
    top-of-file banner must mention stewardship mode + link to
    the landing page so operators considering a methane /
    agriculture inspection discover the posture upfront."""
    how_to_run = (docs_dir / "how-to-run.md").read_text(encoding="utf-8")
    # The banner lives near the top — restrict the search to the
    # first 50 lines so the test fails fast if the placement
    # drifts to a per-domain section (Q4 lean: top-of-file).
    head = "\n".join(how_to_run.splitlines()[:50])
    assert "stewardship" in head.lower(), (
        "how-to-run.md top-of-file banner doesn't mention "
        "stewardship mode. Q4 of PR α resolved this as a top-of-"
        "file banner placement; check that it didn't drift to a "
        "per-domain section."
    )
    assert "stewardship-mode.md" in head, (
        "how-to-run.md top-of-file banner doesn't link to "
        "stewardship-mode.md."
    )


def test_wizard_family_related_work_links_to_landing_page(
    docs_dir: Path,
):
    """`wizard-family.md` rollups the four wizards. Its
    "Related work" section must cross-link the landing page so
    operators reading the wizard family find stewardship
    context."""
    wizard_family = (
        docs_dir / "wizard-family.md"
    ).read_text(encoding="utf-8")
    assert "stewardship-mode.md" in wizard_family, (
        "wizard-family.md is missing the cross-link to "
        "stewardship-mode.md. The customer wizard's NAICS "
        "callout sends operators here, so the rollup must "
        "discover it back."
    )
