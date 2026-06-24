"""Drift-guards for ``docs/operator/daily-workflow.md`` — PR β
of Move A (the daily-workflow rollup + tnv top-level launcher).

The walkthrough is the map across all per-page walkthroughs +
the public face of the launcher's nine subcommands. These guards
ensure the walkthrough doesn't silently fall out of sync as new
subcommands are added (must appear in the doc), cross-links are
renamed, or the ADR-0025 stewardship section drifts.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from tnv import _top_launcher as launcher


REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = REPO_ROOT / "docs"
OPERATOR_DIR = DOCS_DIR / "operator"
WORKFLOW_DOC = OPERATOR_DIR / "daily-workflow.md"


@pytest.fixture(scope="module")
def workflow_text() -> str:
    assert WORKFLOW_DOC.is_file(), (
        f"daily-workflow.md not found at {WORKFLOW_DOC}"
    )
    return WORKFLOW_DOC.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Subcommand coverage — every launcher subcommand appears in the doc
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "subcommand",
    sorted(e.name for e in launcher._TOP_TABLE),
)
def test_every_launcher_subcommand_appears_in_walkthrough(
    workflow_text: str, subcommand: str,
) -> None:
    """Adding a new operator-facing subcommand to ``_TOP_TABLE``
    without referencing it from the walkthrough is a docs
    regression — operators reading the canonical map miss the
    new tool.

    Form: `tnv <subcommand>` (the bin/tnv.cmd shim) per the
    GUI-replaces-CLI doc audit arc's D1 decision. The
    `python -m tnv <subcommand>` per-module form is documented in
    migration.md (the four-surface map), not here.
    """
    needle = f"tnv {subcommand}"
    assert needle in workflow_text, (
        f"walkthrough doesn't reference `{needle}` — new "
        f"launcher subcommand needs a phase / quick-table entry"
    )


def test_walkthrough_references_shim_launcher_form(
    workflow_text: str,
) -> None:
    """The walkthrough's CLI form is the shim (`tnv <subcommand>`)
    per the GUI-replaces-CLI doc audit arc's D1 decision."""
    assert "tnv wizard" in workflow_text
    assert "tnv detect" in workflow_text


# ---------------------------------------------------------------------------
# Cross-link integrity — every linked doc resolves
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "linked_doc",
    [
        "customer-onboarding.md",
        "site-bootstrap.md",
        "substation-bootstrap.md",
        "how-to-run.md",
        "audit-dashboard.md",
        "stewardship-mode.md",
        "wizard-family.md",
        "migration.md",
    ],
)
def test_cross_references_resolve(
    workflow_text: str, linked_doc: str,
) -> None:
    """Each per-page walkthrough cited in the rollup must exist +
    must be referenced from the walkthrough text."""
    assert linked_doc in workflow_text, (
        f"walkthrough doesn't reference {linked_doc}"
    )
    assert (OPERATOR_DIR / linked_doc).is_file(), (
        f"linked doc {linked_doc} missing under docs/operator/"
    )


def test_walkthrough_back_link_from_how_to_run() -> None:
    """`how-to-run.md` must point operators at the daily-workflow
    walkthrough so the rollup is discoverable from the platform's
    canonical setup guide."""
    how_to_run = (OPERATOR_DIR / "how-to-run.md").read_text(encoding="utf-8")
    assert "daily-workflow.md" in how_to_run, (
        "how-to-run.md missing back-link to daily-workflow.md"
    )


def test_walkthrough_back_link_from_wizard_family() -> None:
    """`wizard-family.md` must cite the daily-workflow walkthrough
    in its related-work section so the wizard rollup connects to
    the end-to-end inspection flow."""
    wf = (OPERATOR_DIR / "wizard-family.md").read_text(encoding="utf-8")
    assert "daily-workflow.md" in wf, (
        "wizard-family.md missing cross-ref to daily-workflow.md"
    )


def test_walkthrough_back_link_from_audit_dashboard() -> None:
    ad = (OPERATOR_DIR / "audit-dashboard.md").read_text(encoding="utf-8")
    assert "daily-workflow.md" in ad, (
        "audit-dashboard.md missing cross-ref to daily-workflow.md"
    )


def test_walkthrough_back_link_from_stewardship_mode() -> None:
    sm = (OPERATOR_DIR / "stewardship-mode.md").read_text(encoding="utf-8")
    assert "daily-workflow.md" in sm, (
        "stewardship-mode.md missing cross-ref to daily-workflow.md"
    )


# ---------------------------------------------------------------------------
# Stewardship-mode discipline
# ---------------------------------------------------------------------------


def test_walkthrough_cites_adr_0025(workflow_text: str) -> None:
    """The stewardship-mode posture is load-bearing for the
    methane / agriculture phase entries; ADR-0025 must be cited."""
    assert "ADR-0025" in workflow_text


def test_walkthrough_marks_stewardship_pipelines(
    workflow_text: str,
) -> None:
    """Methane + agriculture pipelines must be presented with
    their stewardship status, not silently listed alongside
    in-focus solar / substation."""
    assert "stewardship" in workflow_text.lower()
    # Both pipelines named (shim form per D1).
    assert "tnv methane" in workflow_text
    assert "tnv agriculture" in workflow_text


# ---------------------------------------------------------------------------
# Code-block style consistency with the operator-docs cluster
# ---------------------------------------------------------------------------


def test_walkthrough_uses_powershell_code_blocks(
    workflow_text: str,
) -> None:
    """The operator-docs cluster uses PowerShell-flavored code
    blocks (backtick line continuations; Windows-first paths).
    Drift-guard the walkthrough matches that convention."""
    assert "```powershell" in workflow_text, (
        "walkthrough missing PowerShell code blocks "
        "(operator-docs convention)"
    )


# ---------------------------------------------------------------------------
# Stale launcher-path drift-guard — wizard-family.md fix
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# GUI-panel column — newcomer-GUI polish 2026-06-14
#
# The five-phase quick-reference table grew a "GUI panel" column so a
# newcomer reading the CLI walkthrough can find the corresponding
# operator-GUI sub-panel. Drift-guards below pin: the column exists;
# every phase row mentions a GUI panel; the explanatory blockquote
# referencing migration.md is still present.
# ---------------------------------------------------------------------------


def test_phase_table_leads_with_gui_panel_column(workflow_text: str) -> None:
    """Per the GUI-replaces-CLI doc audit's D1: the phase table
    leads with the GUI panel as the primary surface; CLI moves to
    a subordinate column with the shim form."""
    assert "| Phase | GUI panel | Power-user CLI | Walkthrough |" in workflow_text


@pytest.mark.parametrize(
    "needle",
    [
        "Customers → New customer",
        "New Inspection → Customer & Site",
        "New Inspection → Acquisition conditions",
        "New Inspection → Process",
        "Audit log tab",
    ],
)
def test_phase_table_names_canonical_gui_panels(
    workflow_text: str, needle: str,
) -> None:
    """Each phase row must name the GUI sub-panel an operator can
    click into. Pinning specific labels here matches the actual
    nav strings in `terranova_operator/navigation.py` +
    `intake_panels/*.py::section_title` + `pipeline_panels/process.py::section_title`."""
    assert needle in workflow_text


def test_phase_table_blockquote_cross_links_migration_doc(
    workflow_text: str,
) -> None:
    assert "[`migration.md`](migration.md)" in workflow_text


def test_wizard_family_doc_uses_correct_audit_dashboard_path() -> None:
    """The pre-PR-β `wizard-family.md` referenced
    `python -m tnv.wizard.audit_dashboard` — a path that doesn't
    exist (actual module is `tnv.audit_dashboard`). This guard
    keeps that drift from recurring. Updated 2026-06-14 to assert
    the launcher form `python -m tnv audit-dashboard` (the doc
    sweep migrated all operator walkthroughs to the launcher form);
    the original module path `tnv.audit_dashboard` is still valid
    but no longer the canonical surface."""
    wf = (OPERATOR_DIR / "wizard-family.md").read_text(encoding="utf-8")
    assert "tnv.wizard.audit_dashboard" not in wf, (
        "wizard-family.md references nonexistent module "
        "`tnv.wizard.audit_dashboard` — use `tnv audit-dashboard`"
    )
    # And the correct launcher form is used.
    assert "python -m tnv audit-dashboard" in wf
