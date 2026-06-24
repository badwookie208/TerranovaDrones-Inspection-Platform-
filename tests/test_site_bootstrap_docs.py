"""Drift-guards for PR β of the operator-wizard site-arc.

PR β doesn't change runtime behavior — its surfaces are the PS1
deprecation banner and three docs files. These tests make sure
those surfaces don't silently regress as the wizard's behavior
or the per-aircraft defaults table evolves.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from tnv.wizard.site_defaults import known_aircraft


REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = REPO_ROOT / "docs"
PS1_PATH = REPO_ROOT / "bin" / "tnv-new-site.ps1"
SITE_BOOTSTRAP_DOC = DOCS_DIR / "operator" / "site-bootstrap.md"
ONBOARDING_DOC = DOCS_DIR / "customer-onboarding-process.md"


# --------------------------------------------------------------------------- #
# PS1 deprecation banner                                                       #
# --------------------------------------------------------------------------- #


def test_ps1_carries_write_warning_deprecation_banner():
    """Q1 of PR β: the banner is Write-Warning, not Write-Host or
    interactive. Visible in shells + surfaces in runbook logs
    without breaking exit codes or hanging on stdin."""
    text = PS1_PATH.read_text(encoding="utf-8")
    assert "Write-Warning" in text
    assert "deprecated" in text.lower()
    # The banner points operators at the wizard. Incantation updated
    # 2026-06-14 to the consolidated launcher form via `bin/tnv.cmd`.
    assert "tnv wizard site" in text
    # And at the operator walkthrough.
    assert "docs/operator/site-bootstrap.md" in text


def test_ps1_deprecation_banner_is_non_blocking():
    """Drift-guard: the deprecation banner must not use Read-Host
    (which would hang scheduled / CI runs) or set
    $ErrorActionPreference such that the warning becomes a
    terminating error."""
    text = PS1_PATH.read_text(encoding="utf-8")
    # No Read-Host inside the deprecation comment block.
    banner_start = text.find("Write-Warning")
    banner_end = banner_start + 1000  # generous window
    banner_window = text[banner_start:banner_end]
    assert "Read-Host" not in banner_window
    # Read-Host elsewhere in the script (the overwrite-scaffolding
    # confirmation) is fine + intentional.


# --------------------------------------------------------------------------- #
# docs/operator/site-bootstrap.md                                              #
# --------------------------------------------------------------------------- #


def test_site_bootstrap_doc_exists():
    assert SITE_BOOTSTRAP_DOC.is_file()


def test_site_bootstrap_doc_carries_wizard_command():
    """Drift-guard: the canonical command operators copy-paste.
    Form is the shim `tnv wizard site` per the GUI-replaces-CLI
    doc audit arc's D1 decision (PR γ.2, 2026-06-24) — the
    `python -m tnv` per-module form lives in migration.md (the
    four-surface map) only."""
    text = SITE_BOOTSTRAP_DOC.read_text(encoding="utf-8")
    assert "tnv wizard site" in text


def test_site_bootstrap_doc_lists_every_known_aircraft():
    """The per-aircraft defaults table is one of the load-bearing
    sections of the walkthrough; every aircraft the wizard knows
    about has to appear so operators trust the defaults shown in
    the prompt."""
    text = SITE_BOOTSTRAP_DOC.read_text(encoding="utf-8")
    for aircraft in known_aircraft():
        assert aircraft in text, (
            f"site-bootstrap.md missing aircraft {aircraft!r} from "
            f"the defaults table; tnv.wizard.site_defaults._AIRCRAFT_"
            f"DEFAULTS keys = {known_aircraft()}"
        )


@pytest.mark.parametrize("anchor", [
    "Quick start",
    "Customer profile cascade",
    "Per-aircraft defaults",
    "Question flow",
    "`short_id` collision posture",
    "Example transcript",
    "Subdirectory scaffold",
    "Audit-event emit",
    "Migrating from",
    "Troubleshooting",
])
def test_site_bootstrap_doc_has_expected_sections(anchor):
    """Section drift-guard. The walkthrough's structure mirrors
    docs/operator/audit-dashboard.md; missing sections would leave
    operators without a known landing spot for common questions."""
    text = SITE_BOOTSTRAP_DOC.read_text(encoding="utf-8")
    assert anchor in text


# --------------------------------------------------------------------------- #
# docs/customer-onboarding-process.md Phase 4.1 rewrite                        #
# --------------------------------------------------------------------------- #


def test_onboarding_doc_phase_4_1_recommends_wizard():
    """Drift-guard: Phase 4.1 of the customer-onboarding SOP must
    recommend the wizard (GUI New Inspection → Customer & Site or
    the `tnv wizard site` CLI) first, with the PS1 demoted to a
    'legacy / migration' subsection. Form updated 2026-06-24 (PR
    ε of the GUI-replaces-CLI doc audit follow-on arc): shim form
    per D1."""
    text = ONBOARDING_DOC.read_text(encoding="utf-8")
    phase_start = text.find("### 4.1 Scaffold the site profile")
    assert phase_start >= 0, "Phase 4.1 anchor missing"
    phase_end = text.find("### 4.2", phase_start)
    assert phase_end > phase_start, "Phase 4.1 end anchor missing"
    section = text[phase_start:phase_end]
    # Wizard command comes first in the rewritten phase (shim form).
    wizard_pos = section.find("tnv wizard site")
    ps1_pos = section.find(".\\bin\\tnv-new-site.ps1")
    assert wizard_pos >= 0, "wizard command missing from Phase 4.1"
    assert ps1_pos >= 0, "PS1 reference missing from Phase 4.1"
    assert wizard_pos < ps1_pos, (
        "wizard command must precede the PS1 reference in Phase 4.1"
    )
    # The PS1 reference lives under a 'Legacy / migration' subsection
    # so operators can spot the demotion without reading the whole
    # paragraph.
    assert "Legacy / migration" in section
