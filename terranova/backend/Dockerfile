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
COPY app/ ./app/
COPY alembic.ini ./
COPY alembic/ ./alembic/
COPY scripts/ ./scripts/

RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir ".[pdf]"

EXPOSE 8000

# --loop asyncio (not uvloop): asyncpg's TLS handshake to Render's managed
# Postgres fails under uvloop with "connection was closed in the middle of
# operation", while the same connection succeeds under the standard asyncio
# loop (which alembic's pre-deploy uses). See the 2026-07-01 prod incident.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--loop", "asyncio"]
