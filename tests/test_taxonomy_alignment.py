"""Every class the edge can emit must exist in the backend's taxonomy.

`tnv.classify` emits the slugs defined in `config/iec_thresholds.toml`, and
`tnv.delivery.saas.build_findings_envelope` passes `class_slug` straight
through as `defect_type_code` with **no translation**. The backend looks that
code up per row, and an unmatched code becomes a per-row *error* rather than an
exception.

🔴 SO THE FAILURE IS SILENT. The POST succeeds, the batch reports fine, and the
rows never appear. Nothing downstream can tell "no defects of that class" from
"that class cannot be stored".

⚠️ Measured 2026-09-08, before this file existed: **7 of the 12 classes had no
backend row.**

| | |
|---|---|
| tnv emitted | `single_cell_hotspot` `multi_cell_hotspot` `glass_crack` `vegetation_shading` `module_outage` `warm_cell_monitor` `reflection_artifact` |
| backend had | `hotspot_single` `hotspot_multi` `cell_crack` `vegetation` `disconnected` `none_detected` |
| overlap | `bypass_diode` `junction_box` `pid` `soiling` `string_outage` — 5 of 12 |

⛔ **WHY NEITHER SUITE CAUGHT IT, WHICH IS THE POINT OF THIS FILE.** Each side's
fixtures spoke its own vocabulary and never the other's:

* `terranova/backend/tests/test_detection_findings_ingest.py` uses
  `"hotspot_multi"` ×7 — the backend's own code;
* `tests/delivery/test_saas.py` uses `"hotspot"` ×6 — a slug **neither side
  defines at all**.

The only slugs they shared were `soiling` and `string_outage`, which happen to
be two of the five that already matched. Both suites were green throughout.

A test that constructs its own input cannot discover that the other end
produces something different. This one takes both vocabularies from the real
sources and compares them.
"""

import ast
import pathlib
import tomllib

import pytest


REPO = pathlib.Path(__file__).resolve().parents[1]
VERSIONS = REPO / "terranova" / "backend" / "alembic" / "versions"


# ⚠️ The migrations `import alembic`, which is NOT installed in the `tnv` test
# shard — importing them here would raise ModuleNotFoundError on the very shard
# this test runs in. `ast.literal_eval` also cannot execute anything, which is
# the right property for a test that reads another component's source.


def _backend_codes() -> set:
    """Every solar `defect_types.code` any migration seeds.

    ⛔ DISCOVERED, NOT LISTED. This first hardcoded `("0002", "0033")` and
    missed **#0008**, which seeds four IEA PVPS T13-R10 codes - so the guard was
    comparing against an incomplete vocabulary and could have demanded a
    duplicate row for a code that already existed. A hardcoded list of the
    files to check is the same defect this test exists to catch, one level up.

    Read from the migrations' own constants rather than by parsing their SQL,
    so a change to the insert statement cannot silently empty this list.
    """
    codes = set()
    seen_files = 0
    for path in sorted(VERSIONS.glob("0*.py")):
        src = path.read_text(encoding="utf-8")
        if "defect_types" not in src:
            continue
        rows = _all_row_constants(src)
        if not rows:
            continue
        seen_files += 1
        codes |= rows
    assert seen_files >= 3, (
        "expected at least three migrations seeding defect_types (0002, 0008, "
        "0033); found %d" % seen_files)
    return codes


def _all_row_constants(src: str) -> set:
    """Codes from every module-level `NAME = [(code, ...), ...]` literal."""
    out = set()
    for node in ast.parse(src).body:
        if not isinstance(node, ast.Assign):
            continue
        try:
            val = ast.literal_eval(node.value)
        except (ValueError, TypeError, SyntaxError):
            continue
        if not isinstance(val, list) or not val:
            continue
        if all(isinstance(r, (tuple, list)) and r and isinstance(r[0], str)
               for r in val):
            out |= {r[0] for r in val}
    return out


def _edge_slugs() -> set:
    cfg = tomllib.loads(
        (REPO / "config" / "iec_thresholds.toml").read_text(encoding="utf-8"))
    return set(cfg["anomaly_classes"])


# --------------------------------------------------------------------------
# The controls run first: both sides must actually be found
# --------------------------------------------------------------------------

def test_both_vocabularies_are_non_empty():
    """⛔ WITHOUT THIS THE FILE IS DECORATION.

    Every assertion below is a subset check, and the empty set is a subset of
    everything. A renamed migration, a moved config or a changed constant name
    would make this file report perfect alignment precisely because it compared
    nothing.
    """
    edge, backend = _edge_slugs(), _backend_codes()
    assert len(edge) >= 12, edge
    assert len(backend) >= 19, backend


def test_the_known_real_slugs_are_present_on_each_side():
    """Pins the controls to specific strings, so "non-empty" cannot be
    satisfied by an unrelated set of values."""
    assert {"single_cell_hotspot", "multi_cell_hotspot"} <= _edge_slugs()
    assert {"hotspot_single", "hotspot_multi"} <= _backend_codes()


# --------------------------------------------------------------------------
# The alignment itself
# --------------------------------------------------------------------------

@pytest.mark.parametrize("slug", sorted(_edge_slugs()))
def test_every_edge_class_has_a_backend_row(slug):
    """Parametrised so a failure names the class that would vanish, rather
    than reporting a set difference."""
    assert slug in _backend_codes(), (
        "tnv can emit class_slug=%r but no defect_types row carries that "
        "code, so an ingested finding of this class is dropped as a per-row "
        "error while the request still succeeds" % slug)


def test_the_envelope_fallback_class_has_a_row():
    """`build_findings_envelope` substitutes `"unclassified"` when a finding
    carries no class. Without a row, the findings whose class is *unknown* are
    exactly the ones that disappear."""
    assert "unclassified" in _backend_codes()


def test_the_no_translation_assumption_still_holds():
    """🔴 THE PREMISE THIS FILE RESTS ON.

    Comparing the two vocabularies only proves anything while the edge sends
    `class_slug` through UNTRANSLATED. If a mapping layer is ever added, these
    tests would keep passing while checking the wrong thing — so assert the
    passthrough directly.
    """
    import inspect

    from tnv.delivery import saas

    # The passthrough is in the per-finding helper, not in
    # `build_findings_envelope` — checking the wrong function here would have
    # made this premise test fail for the wrong reason, or worse, pass for one.
    src = inspect.getsource(saas._finding_for_envelope)
    assert 'a.get("class_slug")' in src, (
        "_finding_for_envelope no longer passes class_slug straight to "
        "defect_type_code; this file's comparison may no longer be the right "
        "check")
    assert '"defect_type_code"' in src


# --------------------------------------------------------------------------
# What is deliberately NOT asserted
# --------------------------------------------------------------------------

def test_backend_only_codes_are_allowed_to_exist():
    """⛔ NOT a symmetric check, on purpose.

    The 0002 codes the edge never emits (`hotspot_single`, `hotspot_multi`,
    `cell_crack`, `vegetation`, `disconnected`, `none_detected`) are kept: two
    ungated paths — the legacy DJI Terra CSV import and manual `POST /defects`
    — can already have written `Defect` rows referencing them. Deleting a code
    to tidy the list would orphan real customer findings.

    This test exists so a later reader does not "fix" the asymmetry.
    """
    orphans = _backend_codes() - _edge_slugs()
    assert "hotspot_multi" in orphans
    assert orphans, "the 0002 vocabulary was removed — see the docstring"
