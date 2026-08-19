FROM python:3.13-slim-bookworm

# System libs: libpq for asyncpg dependencies; build tools for any wheels that
# need C compilation; Cairo/Pango for WeasyPrint (optional [pdf] extra).
#
# Pinned to bookworm (Debian 12) — the bare `python:3.13-slim` tag now
# tracks trixie (Debian 13) where several WeasyPrint-adjacent packages
# (notably libgdk-pixbuf2.0-0) were renamed. Bookworm has LTS through
# 2028 and a stable, well-known package set for WeasyPrint.
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    libcairo2 \
    libpango-1.0-0 \
    libpangoft2-1.0-0 \
    libgdk-pixbuf2.0-0 \
    libffi-dev \
    shared-mime-info \
    fonts-dejavu \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml ./
COPY constraints.txt ./
COPY app/ ./app/
COPY alembic.ini ./
COPY alembic/ ./alembic/
COPY scripts/ ./scripts/

# -c constraints.txt pins the resolution. Without it every build resolved the
# LATEST of every dependency, because pyproject's ranges are all bare `>=` - so
# two builds of the SAME commit could install different packages, and a deploy
# unrelated to dependencies could silently pick up a broken release. See the
# header of constraints.txt for why, and how to regenerate it.
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -c constraints.txt ".[pdf]"

EXPOSE 8000

# Entrypoint migrates the DB to head, then execs uvicorn (see scripts/start.py).
# This is the belt-and-suspenders guarantee that the schema is at head before
# serving — Render's no-shell pre-deploy execution silently dropped the
# migration for weeks, so we no longer rely on pre-deploy alone. The report
# worker overrides this CMD via render.yaml `dockerCommand`, so only the web
# service migrates (no two-service race).
#
# uvicorn (inside start.py) uses --loop asyncio (not uvloop): asyncpg's TLS
# handshake to Render's managed Postgres fails under uvloop with "connection
# was closed in the middle of operation". See the 2026-07-01 prod incident.
CMD ["python", "scripts/start.py"]
