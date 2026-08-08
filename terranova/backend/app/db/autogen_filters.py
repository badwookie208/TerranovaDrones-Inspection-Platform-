from __future__ import annotations

"""What autogenerate and the drift check must NOT compare.

Lives here rather than in ``alembic/env.py`` because ``env.py`` cannot be
imported outside an Alembic run — it touches ``context.config`` at module scope.
The drift checker needs the same exclusions, and two copies of a filter list is
how the checker and the generator end up disagreeing about what counts.
"""

#: Tables PostGIS creates and owns. They are not in ``Base.metadata``, so
#: autogenerate sees them as "in the database, absent from the models".
#:
#: 🔴 Without this, ``alembic revision --autogenerate`` emits
#: ``op.drop_table('spatial_ref_sys')`` — PostGIS's SRID catalogue, which every
#: geometry column in this schema depends on. A reviewer skimming a generated
#: migration full of plausible-looking changes could let it through, and it
#: would take the spatial half of the platform down on the next deploy.
POSTGIS_OWNED_TABLES = frozenset({
    "spatial_ref_sys",
    "geography_columns",
    "geometry_columns",
    "raster_columns",
    "raster_overviews",
})


def include_object(object_, name, type_, reflected, compare_to):
    """Keep PostGIS's own catalogue out of autogenerate and out of drift checks."""
    if type_ == "table" and name in POSTGIS_OWNED_TABLES:
        return False
    return True
