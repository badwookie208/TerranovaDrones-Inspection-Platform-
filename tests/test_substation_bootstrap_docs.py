"""Drift-guards for PR β of the operator-wizard substation-arc.

PR β doesn't change runtime behavior — its surfaces are the
PS1 deprecation-banner extension, the new operator walkthrough at
`docs/operator/substation-bootstrap.md`, and the
`docs/customer-onboarding-process.md` Phase 4.1 substation callout.
These tests ensure those surfaces don't silently regress as the
substation wizard's behavior or per-modality dispatch evolves.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from tnv.wizard.substation_defaults import (
    NERC_CIP_CLASSIFICATIONS,
    SUBSTATION_MODALITIES,
)


REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = REPO_ROOT / "docs"
PS1_PATH = REPO_ROOT / "bin" / "tnv-new-site.ps1"
SUBSTATION_DOC = DOCS_DIR / "operator" / "substation-bootstrap.md"
ONBOARDING_DOC = DOCS_DIR / "customer-onboarding-process.md"


# --------------------------------------------------------------------------- #
# PS1 deprecation banner — extended to mention substation                      #
# --------------------------------------------------------------------------- #


def test_ps1_banner_mentions_substation_wizard():
    """PR β extends the solar PR β banner to point substation
    operators at the substation wizard. The exact incantation was
    updated 2026-06-14 from ``python -m tnv.wizard substation`` to
    ``tnv wizard substation`` (consolidated launcher form via the
    `bin/tnv.cmd` shim). Drift-guard: removing the substation
    reference is a docs regression."""
    text = PS1_PATH.read_text(encoding="utf-8")
    assert "tnv wizard substation" in text
    assert "docs/operator/substation-bootstrap.md" in text


def test_ps1_banner_still_mentions_solar_wizard():
    """PR β must NOT regress the solar reference from solar PR β —
    the banner covers both wizards. Incantation updated 2026-06-14
    to the consolidated launcher form."""
    text = PS1_PATH.read_text(encoding="utf-8")
    assert "tnv wizard site" in text


# --------------------------------------------------------------------------- #
# docs/operator/substation-bootstrap.md                                        #
# --------------------------------------------------------------------------- #


def test_substation_bootstrap_doc_exists():
    assert SUBSTATION_DOC.is_file()


def test_substation_doc_carries_wizard_command():
    """The canonical command operators copy-paste. Form is the
    shim `tnv wizard substation` per the GUI-replaces-CLI doc
    audit arc's D1 decision (PR γ.2, 2026-06-24) — the
    `python -m tnv` per-module form lives in migration.md (the
    four-surface map) only."""
    text = SUBSTATION_DOC.read_text(encoding="utf-8")
    assert "tnv wizard substation" in text


def test_substation_doc_lists_every_nerc_cip_classification():
    """All four classifications must appear so operators understand
    the full enum before reaching the safety prompt. Drift-guard:
    adding a new classification to NERC_CIP_CLASSIFICATIONS must
    also update the docs."""
    text = SUBSTATION_DOC.read_text(encoding="utf-8")
    for classification in NERC_CIP_CLASSIFICATIONS:
        assert classification in text, (
            f"substation-bootstrap.md missing NERC CIP "
            f"classification {classification!r}; "
            f"NERC_CIP_CLASSIFICATIONS = {NERC_CIP_CLASSIFICATIONS}"
        )


def test_substation_doc_lists_every_modality():
    """All three modalities must appear in the dispatch table
    + the modality column. Drift-guard against
    SUBSTATION_MODALITIES additions."""
    text = SUBSTATION_DOC.read_text(encoding="utf-8")
    for modality in SUBSTATION_MODALITIES:
        assert modality in text, (
            f"substation-bootstrap.md missing modality "
            f"{modality!r}; SUBSTATION_MODALITIES = "
            f"{SUBSTATION_MODALITIES}"
        )


def test_substation_doc_carries_bes_cyber_asset_safety_warning():
    """Load-bearing: the platform owner's explicit safety warning
    text MUST appear in the walkthrough. Drift-guard against
    accidentally softening the language during a docs cleanup."""
    text = SUBSTATION_DOC.read_text(encoding="utf-8")
    assert "BES CYBER ASSET" in text


def test_substation_doc_explains_no_default_accept():
    """Q1 of PR α: the NERC CIP field has no Enter-to-accept
    default. Drift-guard: the walkthrough must explain this
    (operators encountering the strict prompt otherwise won't
    know it's intentional)."""
    text = SUBSTATION_DOC.read_text(encoding="utf-8")
    assert "no Enter-to-accept-default" in text.lower() or (
        "no default" in text.lower() and "type the four-letter" in text.lower()
    )


@pytest.mark.parametrize("anchor", [
    "Quick start",
    "Customer profile cascade",
    "Modality dispatch",
    "Question flow",
    "NERC CIP classification",
    "`short_id` and `location_id` generation",
    "Example transcript",
    "Subdirectory scaffold",
    "Audit-event emit",
    "Migrating from",
    "Troubleshooting",
])
def test_substation_doc_has_expected_sections(anchor):
    """Section drift-guard. Mirrors solar's site-bootstrap.md
    structure with substation-specific sections added."""
    text = SUBSTATION_DOC.read_text(encoding="utf-8")
    assert anchor in text


# --------------------------------------------------------------------------- #
# docs/customer-onboarding-process.md Phase 4.1 substation callout             #
# --------------------------------------------------------------------------- #


def test_onboarding_phase_4_1_carries_substation_callout():
    """Phase 4.1 was rewritten for solar at PR #119; PR β extends
    it with a substation-flow callout pointing at the substation
    wizard + the substation walkthrough. Form updated 2026-06-24
    (PR ε of the GUI-replaces-CLI doc audit follow-on arc): shim
    form per D1."""
    text = ONBOARDING_DOC.read_text(encoding="utf-8")
    phase_start = text.find("### 4.1 Scaffold the site profile")
    assert phase_start >= 0
    phase_end = text.find("### 4.2", phase_start)
    assert phase_end > phase_start
    section = text[phase_start:phase_end]
    assert "tnv wizard substation" in section
    assert "operator/substation-bootstrap.md" in section
    # Solar callout from PR #119 still present (shim form).
    assert "tnv wizard site" in section
