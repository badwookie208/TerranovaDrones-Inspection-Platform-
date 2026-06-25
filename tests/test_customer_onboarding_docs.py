"""Drift-guards for PR β of the operator-wizard customer-arc.

PR β doesn't change runtime behavior — its surfaces are the
PS1 deprecation banner, the new operator walkthrough at
`docs/operator/customer-onboarding.md`, and the
`docs/customer-onboarding-process.md` Phase 3.3 rewrite (Phase
3.4 collapsed into 3.3 per Q1 of PR β). These tests ensure those
surfaces don't silently regress as the customer wizard's
behavior or schema evolves.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from tnv.wizard.customer_defaults import (
    INSPECTION_CADENCES,
    NERC_CIP_CLASSIFICATIONS,
)


REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = REPO_ROOT / "docs"
PS1_PATH = REPO_ROOT / "bin" / "tnv-new-customer.ps1"
CUSTOMER_DOC = DOCS_DIR / "operator" / "customer-onboarding.md"
ONBOARDING_DOC = DOCS_DIR / "customer-onboarding-process.md"


# --------------------------------------------------------------------------- #
# PS1 deprecation banner                                                       #
# --------------------------------------------------------------------------- #


def test_ps1_carries_write_warning_deprecation_banner():
    """Q1 of PR β (matches solar+substation PR β decisions): the
    banner is Write-Warning, not Write-Host or interactive.
    Visible in shells + surfaces in runbook logs without breaking
    exit codes or hanging on stdin."""
    text = PS1_PATH.read_text(encoding="utf-8")
    assert "Write-Warning" in text
    assert "deprecated" in text.lower()
    # The banner points operators at the wizard. Incantation updated
    # 2026-06-14 to the consolidated launcher form via `bin/tnv.cmd`.
    assert "tnv wizard customer" in text
    # And at the operator walkthrough.
    assert "docs/operator/customer-onboarding.md" in text


def test_ps1_deprecation_banner_is_non_blocking():
    """Drift-guard: the deprecation banner must not use Read-Host
    (which would hang scheduled / CI runs)."""
    text = PS1_PATH.read_text(encoding="utf-8")
    banner_start = text.find("Write-Warning")
    banner_end = banner_start + 1000
    banner_window = text[banner_start:banner_end]
    assert "Read-Host" not in banner_window


# --------------------------------------------------------------------------- #
# docs/operator/customer-onboarding.md                                         #
# --------------------------------------------------------------------------- #


def test_customer_onboarding_doc_exists():
    assert CUSTOMER_DOC.is_file()


def test_paper_intake_carries_substation_section():
    """G4 (#189) drift-guard: CUSTOMER-INTAKE.md must carry §4b
    (substation-specific intake) so onboarders ask substation
    customers the right questions. The section is load-bearing for
    sales-conversation quality with utility customers."""
    from pathlib import Path
    repo_root = Path(__file__).resolve().parent.parent
    intake = (
        repo_root / "customers" / "_template" / "CUSTOMER-INTAKE.md"
    ).read_text(encoding="utf-8")
    assert "### 4b. Substation" in intake, (
        "Paper intake form missing §4b substation section. Reverting "
        "this would silently degrade sales-conversation quality for "
        "substation customers. See "
        "docs/scoping/solar-substation-feature-stocktake-2026-06-24.md"
        " (G4)."
    )
    # Spot-check 3 of the load-bearing G4 fields surface in the form.
    for needle in (
        "Fleet-wide NERC CIP",
        "Bay-ID naming convention",
        "Voltage levels typically inspected",
        "NETA inspection class",
    ):
        assert needle in intake, f"Paper intake §4b missing: {needle!r}"


def test_customer_doc_carries_wizard_command():
    """The canonical command operators copy-paste. Form is the
    shim `tnv wizard customer` per the GUI-replaces-CLI doc audit
    arc's D1 decision (PR γ.1, 2026-06-24) — the `python -m tnv`
    per-module form lives in migration.md (the four-surface map)
    only."""
    text = CUSTOMER_DOC.read_text(encoding="utf-8")
    assert "tnv wizard customer" in text


def test_customer_doc_lists_every_inspection_cadence():
    """Drift-guard against INSPECTION_CADENCES additions — adding
    a new cadence to the enum must update the docs surface."""
    text = CUSTOMER_DOC.read_text(encoding="utf-8")
    for cadence in INSPECTION_CADENCES:
        assert cadence in text, (
            f"customer-onboarding.md missing cadence {cadence!r}; "
            f"INSPECTION_CADENCES = {INSPECTION_CADENCES}"
        )


def test_customer_doc_lists_every_nerc_cip_classification():
    """The [substation_defaults].nerc_cip_default field needs the
    full enum surfaced for utility customers; drift-guard against
    NERC_CIP_CLASSIFICATIONS additions."""
    text = CUSTOMER_DOC.read_text(encoding="utf-8")
    for classification in NERC_CIP_CLASSIFICATIONS:
        assert classification in text, (
            f"customer-onboarding.md missing NERC CIP "
            f"classification {classification!r}"
        )


def test_customer_doc_explains_refuse_to_overwrite_posture():
    """Q3 of PR α resolution: the wizard refuses to overwrite an
    existing customer dir. Drift-guard against accidentally
    softening the posture in the docs."""
    text = CUSTOMER_DOC.read_text(encoding="utf-8").lower()
    # Both verbs and the archive guidance must appear; phrasing
    # may span lines so we check substrings independently.
    assert "refuse" in text
    assert "overwrite" in text
    assert "archive" in text


def test_customer_doc_explains_transcript_record():
    """Q2 of PR α resolution: wizard writes a transcript record
    next to customer.toml. Drift-guard: the docs must explain it."""
    text = CUSTOMER_DOC.read_text(encoding="utf-8")
    assert "onboarding-transcript-" in text
    assert "transcript" in text.lower()


@pytest.mark.parametrize("anchor", [
    "Quick start",
    "When to use this wizard",
    "Customer profile schema",
    "Cascade map",
    "Question flow",
    "Slug derivation",
    "Refuse-to-overwrite posture",
    "Transcription record",
    "Example transcript",
    "Subdirectory scaffold",
    "Audit-event emit",
    "Onboarding SOP integration",
    "Migrating from",
    "Troubleshooting",
])
def test_customer_doc_has_expected_sections(anchor):
    """Section drift-guard. Mirrors the solar + substation
    walkthroughs' structure with customer-specific sections."""
    text = CUSTOMER_DOC.read_text(encoding="utf-8")
    assert anchor in text


# --------------------------------------------------------------------------- #
# docs/customer-onboarding-process.md Phase 3.3 rewrite                        #
# --------------------------------------------------------------------------- #


def test_onboarding_phase_3_3_recommends_wizard():
    """Drift-guard: Phase 3.3 of the customer-onboarding SOP must
    recommend the wizard (GUI Customers → New customer… or the
    `tnv wizard customer` CLI) first, with the PS1 demoted to a
    'Legacy / migration' subsection. Form updated 2026-06-24 (PR
    ε of the GUI-replaces-CLI doc audit follow-on arc): shim form
    `tnv wizard customer` per the arc's D1 decision; the
    `python -m tnv` per-module form lives in migration.md only."""
    text = ONBOARDING_DOC.read_text(encoding="utf-8")
    phase_start = text.find("### 3.3")
    assert phase_start >= 0, "Phase 3.3 anchor missing"
    # The next sibling section is either 3.4 or — per PR β's
    # consolidation — Phase 4. Find whichever comes first.
    candidates = [
        text.find("### 3.4", phase_start),
        text.find("## Phase 4", phase_start),
    ]
    valid = [c for c in candidates if c > phase_start]
    assert valid, "Phase 3 end anchor missing"
    phase_end = min(valid)
    section = text[phase_start:phase_end]

    # Wizard command comes first (shim form).
    wizard_pos = section.find("tnv wizard customer")
    ps1_pos = section.find(".\\bin\\tnv-new-customer.ps1")
    assert wizard_pos >= 0, "wizard command missing from Phase 3.3"
    assert ps1_pos >= 0, "PS1 reference missing from Phase 3.3"
    assert wizard_pos < ps1_pos, (
        "wizard command must precede the PS1 reference in Phase 3.3"
    )
    # PS1 reference lives under a 'Legacy / migration' subsection.
    assert "Legacy / migration" in section


def test_onboarding_phase_3_4_consolidated_per_pr_beta_q1():
    """Q1 of PR β: Phase 3.4 ('Transcribe + commit') was
    consolidated into Phase 3.3 per the recommendation. The old
    standalone Phase 3.4 anchor must NOT be present."""
    text = ONBOARDING_DOC.read_text(encoding="utf-8")
    assert "### 3.4 Transcribe + commit" not in text


def test_onboarding_phase_3_3_references_operator_walkthrough():
    """Drift-guard: Phase 3.3 must cross-reference the new
    operator walkthrough at docs/operator/customer-onboarding.md."""
    text = ONBOARDING_DOC.read_text(encoding="utf-8")
    phase_start = text.find("### 3.3")
    candidates = [
        text.find("### 3.4", phase_start),
        text.find("## Phase 4", phase_start),
    ]
    valid = [c for c in candidates if c > phase_start]
    phase_end = min(valid)
    section = text[phase_start:phase_end]
    assert "operator/customer-onboarding.md" in section
