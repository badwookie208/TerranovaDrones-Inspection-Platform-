"""Drift-guards for the wizard-family rollup landing page (PR
#126; the standalone wrap-up after the operator-wizard family
closed at #125).

The rollup at docs/operator/wizard-family.md indexes all four
wizards + the cross-wizard cascade story. Tests here ensure the
landing page doesn't silently fall out of sync as new wizards
are added or existing walkthroughs are renamed.
"""
from __future__ import annotations

from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = REPO_ROOT / "docs"
ROLLUP_DOC = DOCS_DIR / "operator" / "wizard-family.md"

#: All wizard subcommands shipped today. Drift-guard: adding a
#: new subcommand to tnv/wizard/cli.py without updating this list
#: (and the rollup) is a docs regression.
_WIZARDS: tuple[str, ...] = (
    "preflight", "customer", "site", "substation", "aircraft",
)

#: Per-wizard walkthrough paths (relative to docs/operator/).
#: The preflight wizard is documented as a subsection of
#: how-to-run.md rather than its own file.
_WALKTHROUGH_FILES: tuple[str, ...] = (
    "customer-onboarding.md",
    "site-bootstrap.md",
    "substation-bootstrap.md",
    "how-to-run.md",  # preflight subsection lives here
)


# --------------------------------------------------------------------------- #
# Landing page existence + content                                             #
# --------------------------------------------------------------------------- #


def test_rollup_doc_exists():
    assert ROLLUP_DOC.is_file()


def test_rollup_lists_every_wizard_subcommand():
    """Drift-guard: every `tnv wizard <subcommand>` must appear on
    the landing page. Form updated 2026-06-24 (PR γ.1 of the
    GUI-replaces-CLI doc audit arc) from the launcher form
    `python -m tnv wizard X` to the shim form `tnv wizard X` per
    the arc's D1 decision."""
    text = ROLLUP_DOC.read_text(encoding="utf-8")
    for wizard in _WIZARDS:
        assert f"tnv wizard {wizard}" in text, (
            f"wizard-family.md missing the canonical command for "
            f"{wizard!r}"
        )


def test_rollup_links_to_every_walkthrough():
    """The landing page must cross-link every per-wizard
    walkthrough so operators can navigate from the rollup to the
    detailed page they need."""
    text = ROLLUP_DOC.read_text(encoding="utf-8")
    for filename in _WALKTHROUGH_FILES:
        assert filename in text, (
            f"wizard-family.md missing link to {filename}"
        )


@pytest.mark.parametrize("anchor", [
    "Quick decision table",
    "The cascade",
    "Consistent UX patterns",
    "Confirm-before-write",
    "Refuse-to-overwrite",
    "Audit-event emission",
    "Query the wizard history",
    "Migrating from",
    "Related work",
])
def test_rollup_has_expected_sections(anchor):
    """Section drift-guard. Removing any of these surfaces would
    leave operators without a known landing spot for common cross-
    wizard questions."""
    text = ROLLUP_DOC.read_text(encoding="utf-8")
    assert anchor in text


def test_rollup_explains_cascade_direction():
    """The cascade story is load-bearing — operators have to
    understand customer → site/substation → preflight ordering.
    Drift-guard against the cascade diagram being softened or
    removed."""
    text = ROLLUP_DOC.read_text(encoding="utf-8")
    # The ASCII cascade diagram references customer.toml as the
    # root + the two site wizards as siblings consuming it.
    assert "customer.toml" in text
    assert "cascades to" in text


def test_rollup_references_audit_dashboard_for_wizard_history():
    """The wizard-family rollup must cross-reference the audit
    dashboard for the operator.wizard_completed event #37
    queryability. Otherwise operators have no way to discover the
    audit trail from the rollup."""
    text = ROLLUP_DOC.read_text(encoding="utf-8")
    assert "audit-dashboard.md" in text
    assert "operator.wizard_completed" in text
    assert "--details.wizard_kind" in text


def test_rollup_documents_force_flag_posture():
    """Q3 of the customer wizard PR α was the --force flag being
    rejected for safety. The rollup's 'Refuse-to-overwrite'
    section should document that the customer wizard accepts
    --force for PS1 parity but refuses regardless."""
    text = ROLLUP_DOC.read_text(encoding="utf-8")
    assert "--force" in text


def test_rollup_documents_strict_ask_exact_for_nerc_cip():
    """The rollup's 'Prompt shape' section should document the
    strict ask_exact() helper used by the substation NERC CIP
    safety gate so operators understand the no-Enter-default
    pattern across wizards."""
    text = ROLLUP_DOC.read_text(encoding="utf-8")
    assert "ask_exact" in text
    assert "NERC CIP" in text


# --------------------------------------------------------------------------- #
# Per-walkthrough back-link                                                    #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("walkthrough", [
    "customer-onboarding.md",
    "site-bootstrap.md",
    "substation-bootstrap.md",
])
def test_per_wizard_walkthrough_back_links_to_rollup(walkthrough):
    """Each standalone walkthrough should carry a 'See also'
    back-link to the rollup so operators landing on a specific
    walkthrough can discover the family overview."""
    path = DOCS_DIR / "operator" / walkthrough
    text = path.read_text(encoding="utf-8")
    assert "wizard-family.md" in text, (
        f"{walkthrough} missing back-link to wizard-family.md"
    )
