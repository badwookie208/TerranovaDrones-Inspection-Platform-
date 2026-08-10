from __future__ import annotations

"""How many substation defects lost their asset link to the D5 bug? READ-ONLY.

🔴 THE BUG (#588, fixed 2026-08-08). Until that fix, edge ingest chose its
asset-match strategy by whether a finding carried a location rather than by the
site's vertical, and the spatial arm hardcoded `AssetType.MODULE`. A substation
has no MODULE assets, so a substation finding reporting coordinates matched
nothing — and because the arms were `if/elif`, it never fell through to its
`bay_id`. Those defects were stored with `asset_id = NULL`.

⚠️ THE FIX IS NOT RETROACTIVE, AND A BACKFILL IS NOT POSSIBLE. At the time
those rows were written, `asset_external_id` was not stored anywhere: it was
consumed to resolve `asset_id` and discarded, the ingest route retains no
envelope, and the audit log's `extra` is `{}`. The bay id for every affected row
is gone from the platform's own data. Anything that "restored" the link would be
inventing it, most likely by spatially matching bay polygons — a rule ADR-0033
D5 deliberately did NOT choose for this vertical, on assets whose geometry is
optional and which nothing in the platform populates.

Migration 0032 added `defects.asset_external_id` so this is never unrecoverable
again — but it CANNOT be read backwards. A pre-0032 row is NULL there because
the value was never captured, not because the edge sent nothing.

So this script does the one honest thing available: it COUNTS. Whether the bug
touched any real customer data is currently unknown — this box has no production
database credentials — and that is the question worth answering before deciding
anything else.

It reports the count AGAINST THE POPULATION it scanned, because the first
production run printed "no defects are missing an asset link" when the scanned
set was almost certainly EMPTY (the edge wire publishes nothing while the
detector is `-candidate`). A zero-of-zero and a zero-of-ten-thousand are
different facts; the output now distinguishes them in words.

It writes nothing. Run it against production with:

    DATABASE_URL=<prod url> python scripts/check_unmapped_substation_defects.py
"""

import asyncio
import os
import sys


_POPULATION_SQL = """
    -- 🔑 THE DENOMINATOR. Same population as _SQL WITHOUT the
    -- `d.asset_id IS NULL` filter, so "how many are broken" can be reported
    -- against "how many exist at all".
    --
    -- 🔴 WHY THIS EXISTS. The first production run printed "No edge-ingested
    -- substation defects are missing an asset link" and that reads as "#588
    -- damaged nothing" — but the edge->cloud wire publishes NOTHING while the
    -- detector is `-candidate` (every run ends `skip_reason="unpublishable"`),
    -- so the scanned set was almost certainly EMPTY. A zero-of-zero and a
    -- zero-of-ten-thousand are different facts, and they produced byte-
    -- identical output. Only outside knowledge separated them, and an output
    -- that needs outside knowledge will eventually be read without it.
    SELECT count(*)              AS total,
           count(DISTINCT s.id)  AS sites
      FROM defects d
      JOIN inspections i ON i.id = d.inspection_id
      JOIN sites s       ON s.id = i.site_id
     WHERE s.vertical = 'substation'
       AND d.source_detection_id IS NOT NULL   -- edge-ingested only
"""

_SQL = """
    SELECT s.id            AS site_id,
           s.name          AS site_name,
           o.name          AS org_name,
           count(*)        AS unmapped,
           count(*) FILTER (WHERE d.location IS NOT NULL) AS unmapped_with_location,
           -- Since 0032 the edge's claimed id is kept. Rows from BEFORE that
           -- migration are NULL here because the value was never stored, not
           -- because the edge sent nothing -- which is exactly the ambiguity
           -- 0032 exists to end, and why it cannot be read backwards.
           count(*) FILTER (WHERE d.asset_external_id IS NOT NULL) AS named_an_asset,
           min(d.created_at) AS first_seen,
           max(d.created_at) AS last_seen
      FROM defects d
      JOIN inspections i ON i.id = d.inspection_id
      JOIN sites s       ON s.id = i.site_id
      JOIN organizations o ON o.id = s.organization_id
     -- Lowercase: the pg enum labels are the VALUES ('substation'), not the
     -- Python member names ('SUBSTATION'). Getting this wrong does not return
     -- zero rows, it raises InvalidTextRepresentationError — which is the good
     -- failure, and is how the control run caught it.
     WHERE s.vertical = 'substation'
       AND d.asset_id IS NULL
       AND d.source_detection_id IS NOT NULL   -- edge-ingested only
     GROUP BY s.id, s.name, o.name
     ORDER BY unmapped DESC
"""


def render(rows, pop) -> list[str]:
    """The counter's output as a list of lines. PURE — no IO, no DB.

    🔑 SEPARATED SO IT CAN BE TESTED. This script's whole value is the sentence
    it prints, and the first production run printed one that was true but
    misleading ("no defects are missing an asset link" when the scanned set was
    empty). A message that subtle needs a test, and a message wrapped around a
    live database connection cannot have one.
    """
    out: list[str] = []
    if pop.total == 0:
        # ⚠️ THE VACUOUS CASE, SAID OUT LOUD. Nothing has been edge-ingested for
        # any substation site, so "none are broken" is trivially true and
        # demonstrates nothing about asset matching.
        out.append("ZERO OF ZERO: no substation defects have been edge-ingested at "
              "all, so nothing could have been affected.")
        out.append("This does NOT show that asset matching works - there was "
              "nothing to match.")
        out.append("Re-run after the first real substation publish (the edge wire "
              "stays silent while the detector is `-candidate`).")
        return out

    if not rows:
        out.append(f"0 of {pop.total} edge-ingested substation defect(s) across "
              f"{pop.sites} site(s) are missing an asset link.")
        out.append("The #588 bug did not reach production data.")
        return out

    total = sum(r.unmapped for r in rows)
    located = sum(r.unmapped_with_location for r in rows)
    named = sum(r.named_an_asset for r in rows)
    # A row that RECORDED the id it claimed is post-0032, so #588 cannot be its
    # explanation — it named an asset the site does not have. Counting those as
    # #588 would overstate the bug's blast radius, and the headline number is
    # the one someone acts on.
    attributable = located - named
    out.append(f"{total} of {pop.total} edge-ingested substation defect(s) have no "
          f"asset link, across {len(rows)} of {pop.sites} site(s).")
    out.append(f"{attributable} match the #588 shape: coordinates present, and no "
          f"record of the id the edge claimed (pre-0032).")
    if named:
        out.append(f"{named} named an asset this site does not have - a DATA "
              f"problem, not #588.")
    out.append(f"{total - located} were unmapped for unrelated reasons "
          f"(no coordinates at all).\n")
    for r in rows:
        out.append(f"  {r.org_name} / {r.site_name}")
        out.append(f"    {r.unmapped} unmapped ({r.unmapped_with_location} with "
              f"coordinates), {r.first_seen} .. {r.last_seen}")
        if r.named_an_asset:
            out.append(f"    {r.named_an_asset} of them recorded the id the edge "
                  f"claimed (post-0032) - those name an asset this site does "
                  f"not have, which is a DATA problem, not the #588 bug")

    # ASCII only in printed output: a Windows console on cp1252 raises
    # UnicodeEncodeError on emoji, and this crashed mid-report the first time it
    # actually found something — i.e. only on the path that matters.
    out.append(
        "\nNOTE: these CANNOT be repaired from the database - the bay id was "
        "never stored. Re-ingesting the affected inspections from the edge, "
        "which still holds the original findings, is the only route that "
        "restores the real link rather than guessing one."
    )
    return out


async def main() -> int:
    if not os.environ.get("DATABASE_URL"):
        print("DATABASE_URL is not set.", file=sys.stderr)
        return 2

    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    from app.core.config import get_settings

    # 🔴 BUILD THE ENGINE THE WAY THE APP DOES — do not re-derive it.
    #
    # This read `os.environ["DATABASE_URL"]` and handed it straight to
    # `create_async_engine`. On Render that value arrives as a bare
    # `postgresql://…`, which SQLAlchemy resolves to the psycopg2 dialect —
    # not installed here — so the script died with `ModuleNotFoundError: No
    # module named 'psycopg2'` the first time anyone ran it against prod.
    #
    # `Settings._normalize_to_asyncpg` already fixes exactly that, and its
    # docstring names this very failure. The defect was never missing
    # knowledge; it was a SECOND copy of the connection logic that could not
    # benefit from it.
    #
    # `db_connect_args` matters for the same reason: Render's managed PG
    # requires TLS and asyncpg ignores libpq's `?sslmode=`, so the SSL context
    # must arrive through connect_args — it cannot be expressed in the URL.
    #
    # NullPool matches app/db/session.py, whose comment records the 2026-07-01
    # incident: a POOLED engine raised "connection was closed in the middle of
    # operation" against Render on a URL and credential that worked fine with
    # NullPool. A read-only counter has no reason to re-litigate that.
    settings = get_settings()
    engine = create_async_engine(
        settings.database_url,
        connect_args=settings.db_connect_args,
        poolclass=NullPool,
    )
    try:
        async with engine.connect() as conn:
            rows = (await conn.execute(text(_SQL))).fetchall()
            pop = (await conn.execute(text(_POPULATION_SQL))).one()
    finally:
        await engine.dispose()

    for line in render(rows, pop):
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
