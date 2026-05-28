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
collect_ignore_glob = ["terranova/*"]
