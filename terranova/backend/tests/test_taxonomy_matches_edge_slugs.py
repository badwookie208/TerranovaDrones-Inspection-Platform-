"""Ingest must accept the class slugs the edge actually sends.

`tnv.classify` emits the slugs in `config/iec_thresholds.toml`, and
`_finding_for_envelope` passes `class_slug` through as `defect_type_code` with
no translation. The 0002 seed used a different vocabulary, so **7 of 12 classes
had no row** — including `multi_cell_hotspot`, the most common class in a real
run.

🔴 An unmatched code is a per-row *error*, not an exception: the POST returns
201, `inserted` is 0, and the row never appears. A caller that checks the
status code sees success.

⛔ **WHY THE EXISTING SUITE COULD NOT SEE THIS.** `test_detection_findings_
ingest.py`'s fixture HAND-BUILDS its `DefectType` rows (`hotspot_multi`,
`soiling`), so the test's taxonomy is whatever the test wants it to be. Any
code "exists" in that world. This module seeds from the MIGRATION CONSTANTS
instead, so what it accepts is what production accepts.
"""

import ast
import pathlib
from uuid import uuid4

import pytest

from app.db.models import DefectType, VerticalType

# ⚠️ `solar_setup` is defined in another TEST MODULE, not in conftest, so pytest
# does not make it visible here. Importing the fixture function binds it as a
# module attribute of this module, which is what registers it. Without this the
# suite fails with `fixture 'solar_setup' not found` — which is exactly how CI
# first rejected this file.
from tests.test_detection_findings_ingest import solar_setup  # noqa: F401


VERSIONS = (pathlib.Path(__file__).resolve().parents[1]
            / "alembic" / "versions")
#: The repo root, four levels up from terranova/backend/tests/.
REPO = pathlib.Path(__file__).resolve().parents[3]


def _literal_constant(mod_path: pathlib.Path, name: str):
    """Read a module-level literal without importing the migration.

    Importing would run `from alembic import op` and bind a live migration
    context; `ast.literal_eval` cannot execute anything at all.
    """
    tree = ast.parse(mod_path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == name:
                    return ast.literal_eval(node.value)
    raise AssertionError("%s not found in %s" % (name, mod_path.name))


def _seeded_taxonomy_rows():
    rows = []
    for fname, attr in (("0002_seed_solar_defects.py", "SOLAR_DEFECTS"),
                        ("0033_align_solar_defect_taxonomy.py",
                         "ALIGNED_SOLAR_DEFECTS")):
        for code, name, _iec, _desc, sev in _literal_constant(
                VERSIONS / fname, attr):
            rows.append((code, name, sev))
    return rows


def _edge_slugs():
    import tomllib

    cfg = tomllib.loads(
        (REPO / "config" / "iec_thresholds.toml").read_text(encoding="utf-8"))
    return sorted(cfg["anomaly_classes"])


def test_the_migration_constants_are_readable():
    """⛔ THE CONTROL. Every test below loops over these lists, and an empty
    loop asserts nothing — it would report that the taxonomy accepts
    everything, precisely because it checked nothing."""
    rows = _seeded_taxonomy_rows()
    assert len(rows) >= 19, rows
    assert len(_edge_slugs()) >= 12


def test_every_edge_slug_is_seeded_by_a_migration():
    """The static half, so this fails on the backend shard too rather than
    only in the edge suite."""
    codes = {c for c, _, _ in _seeded_taxonomy_rows()}
    missing = [s for s in _edge_slugs() if s not in codes]
    assert not missing, (
        "no defect_types row for %r — findings of those classes are dropped "
        "as per-row errors while the POST still returns 201" % missing)


@pytest.mark.asyncio
async def test_a_real_edge_slug_ingests(client, solar_setup, db, admin_headers):
    """The live half: add the REAL taxonomy and post the class a real run
    produces most of.

    `multi_cell_hotspot` was 121 of the 150 findings in the bundle delivered on
    2026-09-07 and had no backend row at all.

    ⚠️ The rows come from the migration constants, not from a literal in this
    file. A hand-written `DefectType(code="multi_cell_hotspot")` would prove
    only that the ingest can look up a row this test just invented — which is
    exactly how the original mismatch stayed invisible.
    """
    from tests.test_detection_findings_ingest import (
        _MODULE_LAT, _MODULE_LNG, PROD_MV, _envelope,
    )

    from sqlalchemy import select

    s = solar_setup
    # ⚠️ `clean_tables` truncates `defect_types` before every test, so the
    # migration-seeded rows are gone and each test seeds its own. Query what
    # the fixture already added rather than hardcoding it — a hardcoded list
    # here would be a fourth copy of the taxonomy, and copies are what this
    # whole change exists to stop.
    have = set((await db.execute(select(DefectType.code))).scalars().all())
    db.add_all([
        DefectType(id=uuid4(), vertical=VerticalType.SOLAR, code=c,
                   display_name=n, default_severity=sev)
        for c, n, sev in _seeded_taxonomy_rows() if c not in have
    ])
    # ⚠️ COMMIT, not flush. The `client` fixture builds its own app and its own
    # session, so it sees only COMMITTED rows — `solar_setup` flushes as it
    # goes and ends with `await db.commit()` for exactly this reason. A flush
    # here left the new codes invisible to the request and the test failed with
    # the very error it exists to prevent: "defect_type_code
    # 'multi_cell_hotspot' not in solar taxonomy".
    await db.commit()

    payload = _envelope([{
        "source_detection_id": str(uuid4()),
        "defect_type_code": "multi_cell_hotspot",
        "severity": 3,
        "model_version": PROD_MV,
        "location": {"lat": _MODULE_LAT, "lng": _MODULE_LNG},
        "delta_temp_c": 11.6,
        "affected_module_count": 1,
        "confidence": 0.9,
    }])
    r = await client.post(
        f"/api/v1/inspections/{s['inspection'].id}/detection-findings",
        headers=admin_headers, json=payload,
    )
    assert r.status_code == 201, r.text
    body = r.json()
    # ⚠️ `inserted`, not the status code. The bug returned 201 with inserted=0
    # and an error row, so asserting only on the status would pass unchanged.
    assert body["inserted"] == 1, body
    assert body["errors"] == [], body["errors"]
