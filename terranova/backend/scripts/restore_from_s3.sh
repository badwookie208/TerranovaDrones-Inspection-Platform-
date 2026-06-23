#!/usr/bin/env bash
# Disaster-recovery restore: pull a gzipped pg_dump from S3 and
# replay it into a TARGET database.
#
# This script is the second half of S1: the runbook at
# docs/operator/runbooks/restore-from-backup.md walks through the
# full DR procedure (pick a backup, provision a target DB, run
# this script, run smoke queries). Use the runbook to drive the
# actual restore; this script just executes the mechanical steps.
#
# Required env vars:
#   RESTORE_S3_URI       s3://bucket/path/to/terranova-YYYYMMDD-HHMMSS.sql.gz
#   RESTORE_DATABASE_URL postgres://user:pass@host:port/dbname
#   AWS_ACCESS_KEY_ID    standard AWS auth
#   AWS_SECRET_ACCESS_KEY
#   AWS_DEFAULT_REGION   e.g. us-east-1
#
# Safety:
# - This script REFUSES to run if the target DB has any non-empty
#   user tables (avoid clobbering a healthy prod). Override with
#   RESTORE_ALLOW_NONEMPTY=1 for the drill against a known-empty
#   test DB.
# - Always restore into a FRESH database, NOT prod-in-place.

set -euo pipefail

: "${RESTORE_S3_URI:?RESTORE_S3_URI must be set, e.g. s3://bucket/pg-dumps/terranova-20260623-060000.sql.gz}"
: "${RESTORE_DATABASE_URL:?RESTORE_DATABASE_URL must be set}"

local_path="/tmp/restore.sql.gz"

echo "[restore] downloading ${RESTORE_S3_URI}"
aws s3 cp "${RESTORE_S3_URI}" "${local_path}" --no-progress

echo "[restore] checking target DB for existing user tables"
existing="$(psql "${RESTORE_DATABASE_URL}" -tA -c \
    "SELECT count(*) FROM pg_tables WHERE schemaname='public' AND tablename NOT IN ('spatial_ref_sys');")"
echo "[restore] target has ${existing} user tables in public schema"

if [ "${existing}" -gt 0 ] && [ "${RESTORE_ALLOW_NONEMPTY:-0}" != "1" ]; then
    echo "[restore] ABORT: target DB is not empty (${existing} user tables)."
    echo "[restore]        Set RESTORE_ALLOW_NONEMPTY=1 to override (DRILL ONLY)."
    exit 1
fi

echo "[restore] enabling postgis on target if missing"
psql "${RESTORE_DATABASE_URL}" -c "CREATE EXTENSION IF NOT EXISTS postgis;"

echo "[restore] replaying dump"
gunzip -c "${local_path}" | psql "${RESTORE_DATABASE_URL}" --set ON_ERROR_STOP=1 --quiet

echo "[restore] post-restore sanity check: row counts on core tables"
psql "${RESTORE_DATABASE_URL}" -c "
SELECT 'organizations' AS table, count(*) AS rows FROM organizations
UNION ALL SELECT 'users', count(*) FROM users
UNION ALL SELECT 'sites', count(*) FROM sites
UNION ALL SELECT 'inspections', count(*) FROM inspections
UNION ALL SELECT 'defects', count(*) FROM defects
UNION ALL SELECT 'audit_log', count(*) FROM audit_log;"

rm -f "${local_path}"
echo "[restore] OK"
