"""Drift-guards for the GUI-replaces-CLI doc audit arc.

Arc scoped at `docs/scoping/gui-replaces-cli-doc-audit-2026-06-24.md`.
This file ships the skeleton in PR α: counts the operator-doc surface
and pins the `migration.md` exemption. PR β / γ / δ activate the form-
convention assertion per-doc as each sweep lands.

The form convention (locked in the scoping memo, D1): operator docs
must show `python -m tnv X` references ONLY inside
`<details><summary>Power-user CLI</summary>` collapsed blocks; the
default-expanded body must show the GUI walkthrough (or the
`tnv X` shim form when a CLI fallback is the right thing). PR β
activates the assertion for `daily-workflow.md`; PR γ for the five
workflow docs; PR δ for the rest.
"""
from __future__ import annotations

from pathlib import Path

import pytest


_REPO_ROOT = Path(__file__).resolve().parents[1]
_OPERATOR_DOCS_DIR = _REPO_ROOT / "docs" / "operator"

# `migration.md` is the four-surface map. Its `python -m tnv X`
# references are load-bearing — they document the per-module CLI
# column in the surface table. Operators debugging cross-surface
# need this reference. See D2 in the scoping memo.
#
# `shadow-comparison.md` documents `tnv shadow`, an internal
# validation instrument (train-detectors Phase 0) for the founder/
# dev/QA audience, not the daily-flow operator — it has no customer
# GUI counterpart (there is nothing to replace with a GUI). Same
# spirit as the migration.md exemption: a CLI-tool reference doc
# outside the GUI-first daily-operator sweep.
EXEMPT_DOCS: frozenset[str] = frozenset({"migration.md", "shadow-comparison.md"})


def _list_operator_docs() -> list[Path]:
    """All top-level operator-facing markdown docs. Skips subdirs
    (e.g. `runbooks/`) since runbooks target the founder/ops audience
    rather than the daily-flow operator — they're outside this arc's
    scope and may legitimately reference `python -m` forms."""
    return sorted(p for p in _OPERATOR_DOCS_DIR.glob("*.md") if p.is_file())


def _list_non_exempt_operator_docs() -> list[Path]:
    return [p for p in _list_operator_docs() if p.name not in EXEMPT_DOCS]


def test_operator_docs_surface_count_unchanged():
    """If a new operator doc is added or renamed, this fails loudly
    so the GUI-replaces-CLI arc's drift-guard can be extended to
    cover it. The current count is 11 docs (9 in-scope + 2 exempt:
    migration.md + shadow-comparison.md).
    """
    docs = _list_operator_docs()
    names = sorted(p.name for p in docs)
    assert len(docs) == 15, (
        f"Operator-docs surface changed (now {len(docs)} files, "
        f"expected 15). Update EXEMPT_DOCS and the per-doc activation "
        f"list in this file. Current files: {names}"
    )


def test_migration_md_is_present_and_exempted():
    """migration.md is load-bearing per D2 of the scoping memo. If
    it's renamed or moved, the exemption needs to follow."""
    path = _OPERATOR_DOCS_DIR / "migration.md"
    assert path.is_file(), (
        f"docs/operator/migration.md is missing or moved. It's the "
        f"four-surface map exempted from the GUI-replaces-CLI sweep "
        f"per D2 of the scoping memo. If it's been renamed, update "
        f"EXEMPT_DOCS in {__file__}."
    )
    assert "migration.md" in EXEMPT_DOCS


def test_non_exempt_doc_count_matches_arc_plan():
    """The scoping memo plans 9 in-scope docs (84 references). If
    this assertion fails, either a new doc landed (extend the arc)
    or one of the planned docs got renamed/deleted (revise the
    scoping memo)."""
    in_scope = _list_non_exempt_operator_docs()
    # 13 since 2026-09-14: README.md, the generated front door.
    assert len(in_scope) == 13, (
        f"In-scope operator-doc count changed (now {len(in_scope)}, "
        f"expected 13). Update the scoping memo at "
        f"docs/scoping/gui-replaces-cli-doc-audit-2026-06-24.md."
    )


# ---------------------------------------------------------------------------
# Per-doc form-convention assertion. Each entry will be flipped from
# xfail to passing as its sweep PR lands.
# ---------------------------------------------------------------------------

# Tuple of (filename, swept_yet). PR β flipped `daily-workflow.md`;
# PR γ flips the five workflow docs; PR δ flips the rest.
_DOCS_SWEPT_STATE: tuple[tuple[str, bool], ...] = (
    # The ordered front door. Generated from LEARN_RESOURCES, and it points at
    # documents rather than running commands, so it is shim-clean by
    # construction.
    ("README.md", True),  # 2026-09-14 — the new-hire front door
    ("daily-workflow.md", True),  # PR β (2026-06-24)
    ("wizard-family.md", True),  # PR γ.1 (2026-06-24)
    ("audit-dashboard.md", True),  # PR δ (2026-06-24) — arc complete
    ("customer-onboarding.md", True),  # PR γ.1 (2026-06-24)
    ("site-bootstrap.md", True),  # PR γ.2 (2026-06-24)
    ("substation-bootstrap.md", True),  # PR γ.2 (2026-06-24)
    ("stewardship-mode.md", True),  # PR γ.1 (2026-06-24)
    ("how-to-run.md", True),  # PR δ (2026-06-24) — arc complete
    ("field-reference.md", True),  # PR δ (2026-06-24) — arc complete
    ("GLOSSARY.md", True),  # #790 (2026-09-06) — no CLI forms at all
    # ⛔ START-HERE.md is deliberately NOT swept, and cannot be until a
    # `tnv report` shim exists.
    #
    # The sweep convention is "`tnv <subcommand>` shim form, never
    # `python -m tnv`". START-HERE's job is to get a brand-new hire from
    # nothing to one delivered report, so every command in it was executed
    # before being written. Two facts block the sweep:
    #
    #   1. There is no `tnv report` subcommand. The customer PDF is produced
    #      by `python -m tnv.report <site_dir>` — a module, with no shim
    #      equivalent. (`tnv customer-pdf` is a different thing: it needs a
    #      `render` subcommand and writes a PNG + GeoTIFF, not a PDF.)
    #   2. `bin/tnv.cmd` exists but `bin/` is not on PATH, so a new hire
    #      typing `tnv run ...` gets "command not found" until someone tells
    #      them otherwise — and nothing in the operator docs does.
    #
    # Rewriting START-HERE to the shim form would trade six verified
    # commands for six that do not run on a fresh machine. Sweeping it is a
    # PACKAGING task (declare a console_scripts entry point, add a
    # `tnv report` subcommand), not a docs task. Flip this to True in the
    # PR that does that.
    ("START-HERE.md", False),  # #790 (2026-09-06) — blocked on packaging
    # Not swept, for the same reason as START-HERE: it names
    # `python -m tnv wizard substation`, and the shim form does not resolve on
    # a machine that has not put bin/ on PATH. A field checklist whose one
    # command fails is worse than no checklist.
    ("substation-first-flight-checklist.md", False),  # 2026-09-07
)


def test_swept_state_matches_in_scope_docs():
    """The _DOCS_SWEPT_STATE tuple must enumerate every in-scope doc.
    If a doc is added/renamed in the operator surface, this fails so
    the arc plan can be revised."""
    in_scope_names = {p.name for p in _list_non_exempt_operator_docs()}
    state_names = {name for name, _ in _DOCS_SWEPT_STATE}
    assert in_scope_names == state_names, (
        f"_DOCS_SWEPT_STATE drift from in-scope operator docs.\n"
        f"  Missing from state: {in_scope_names - state_names}\n"
        f"  Extra in state:     {state_names - in_scope_names}"
    )


# ---------------------------------------------------------------------------
# Per-doc form-convention check.
#
# A doc is "swept" when:
#   1. It contains zero `python -m tnv` references (priority 2's bar).
#   2. Its `tnv <subcommand>` shim references can appear freely — they
#      are the canonical operator form per D1 / D4 / README convention.
#
# Some docs may legitimately mention `python -m tnv` in a code example
# *inside* a `<details><summary>Power-user CLI</summary>` block (the
# scoping memo's D1 left the door open for that). PR β chose the
# stricter "shim form only, no python -m tnv anywhere" path because it
# matches the strategic-direction memo's wording most directly. If a
# future PR needs to relax this — e.g. a doc that legitimately needs
# to show the per-module form for a niche debugging case — switch the
# check to parse `<details>` blocks and allow `python -m tnv` only
# inside them.
# ---------------------------------------------------------------------------


_SWEPT_DOC_NAMES = [name for name, swept in _DOCS_SWEPT_STATE if swept]


@pytest.mark.parametrize("doc_name", _SWEPT_DOC_NAMES)
def test_swept_doc_has_no_python_m_tnv_refs(doc_name: str):
    """Once a doc is marked swept, it must have zero `python -m tnv`
    references. The canonical operator form is the `tnv <subcommand>`
    shim per D1 / D4 / README convention.

    To sweep a new doc:
      1. Rewrite it (GUI walkthrough + collapsed Power-user CLI
         sidebar with shim form per D1).
      2. Flip the doc's entry in `_DOCS_SWEPT_STATE` from False to True.
      3. This test then activates for that doc on the next CI run.
    """
    path = _OPERATOR_DOCS_DIR / doc_name
    text = path.read_text(encoding="utf-8")
    assert "python -m tnv" not in text, (
        f"{doc_name} contains `python -m tnv` references — sweep "
        f"is incomplete. Replace with `tnv <subcommand>` shim form."
    )
    assert "python -m terranova_operator" not in text, (
        f"{doc_name} contains `python -m terranova_operator` "
        f"references — operator docs should point at the Start "
        f"Menu shortcut, not the python-m form."
    )
