"""Repo-root pytest config.

The `terranova/` subdirectory is a separate sub-project with its own
`pyproject.toml`, dependency tree (FastAPI, SQLAlchemy 2 async, GeoAlchemy2,
…), and integration tests that require a live Postgres + PostGIS service.
It runs its own pytest from `terranova/backend/` and will get its own CI
workflow when it's ready to ship.

For the repo-root CI (which installs from the repo-root `requirements.txt`
and targets the existing HelioSight test suite), we skip the terranova
subtree entirely. Without this, pytest's default test discovery walks into
`terranova/backend/tests/` and fails at import time on missing deps.
"""
import os

collect_ignore_glob = ["terranova/*"]


def _pin_proj_to_rasterio() -> None:
    """Point PROJ at rasterio's OWN bundled `proj_data` for the test session.

    🔴 WHY. A machine-level `PROJ_LIB` — set on this platform by the
    PostgreSQL 15 / PostGIS 3.6 installer — points PROJ at PostGIS's older
    `proj.db`, which shadows the newer one shipped with rasterio. Every CRS
    lookup then dies with::

        CRSError: The EPSG code is unknown. PROJ: proj_create_from_database:
        …postgis-3.6\\proj\\proj.db contains DATABASE.LAYOUT.VERSION.MINOR = 2
        whereas a number >= 6 is expected. It comes from another PROJ
        installation.

    That took out 12 tests locally while CI stayed green, because CI runners
    have no PostGIS and so never set the variable. A geospatial test that fails
    on one machine and passes on another reads exactly like a code regression —
    it cost a wrong diagnosis on 2026-08-02 before the cause was found.

    ⭐ THIS IS NOT A LOCAL WORKAROUND, IT IS DETERMINISM. CI already runs with
    PROJ unset, so rasterio uses this same bundled directory there. Pinning it
    makes every machine match CI instead of matching whatever geospatial
    software happens to be installed.

    ⚠️ Deliberately scoped to the TEST SESSION and set on `os.environ` here
    rather than machine-wide: the real `PROJ_LIB` belongs to PostGIS, and
    overriding it globally would change `shp2pgsql` / `ogr2ogr` for the user.
    A genuinely misconfigured PROJ will therefore still surface in real `tnv`
    runs — which is correct, because that is a real problem worth seeing.
    """
    if os.environ.get("TNV_KEEP_SYSTEM_PROJ"):
        return  # escape hatch: debug the machine's real PROJ configuration
    try:
        import rasterio
    except Exception:
        return  # shard without rasterio (operator / process_worker) — nothing to pin
    bundled = os.path.join(os.path.dirname(rasterio.__file__), "proj_data")
    if os.path.isdir(bundled):
        # PROJ >= 9.1 reads PROJ_DATA and falls back to PROJ_LIB; set both so
        # the pin holds regardless of which PROJ the wheel was built against.
        os.environ["PROJ_DATA"] = bundled
        os.environ["PROJ_LIB"] = bundled


_pin_proj_to_rasterio()
