#!/usr/bin/env bash
# Weekly Postgres backup → gzipped pg_dump → S3.
#
# Belt-and-suspenders layer on top of Render's daily PG backups
# (7-day retention). This weekly external dump covers DR beyond
# that window — "we discovered corruption 3 weeks later" scenarios.
# See docs/scoping/c9-hosting-target-2026-06-23.md + the S1 PR.
#
# Required env vars (set as GitHub Actions secrets):
#   BACKUP_DATABASE_URL  postgres://user:pass@host:port/dbname
#   BACKUP_S3_BUCKET     e.g. terranova-prod-backups
#   BACKUP_S3_PREFIX     optional path prefix; default "pg-dumps/"
#   AWS_ACCESS_KEY_ID    standard AWS auth
#   AWS_SECRET_ACCESS_KEY
#   AWS_DEFAULT_REGION   e.g. us-east-1
#
# Usage (CI):
#   bash terranova/backend/scripts/backup_to_s3.sh
#
# Usage (local drill against terranova_test):
#   BACKUP_DATABASE_URL="postgres://terranova:terranova@localhost:5432/terranova_test" \
#   BACKUP_S3_BUCKET="my-drill-bucket" \
#   bash terranova/backend/scripts/backup_to_s3.sh

set -euo pipefail

: "${BACKUP_DATABASE_URL:?BACKUP_DATABASE_URL must be set}"
: "${BACKUP_S3_BUCKET:?BACKUP_S3_BUCKET must be set}"
PREFIX="${BACKUP_S3_PREFIX:-pg-dumps/}"

ts="$(date -u +%Y%m%d-%H%M%S)"
dump_name="terranova-${ts}.sql.gz"
dump_path="/tmp/${dump_name}"
s3_uri="s3://${BACKUP_S3_BUCKET}/${PREFIX%/}/${dump_name}"

echo "[backup] starting pg_dump → ${dump_path}"
# --no-owner: don't emit ownership commands (the restore target user
# differs from the source).  --no-acl: skip grants (same reason).
pg_dump "${BACKUP_DATABASE_URL}" \
    --format=plain \
    --no-owner \
    --no-acl \
    --quote-all-identifiers \
    | gzip -9 > "${dump_path}"

size_bytes="$(stat -c%s "${dump_path}" 2>/dev/null || stat -f%z "${dump_path}")"
echo "[backup] dump complete: ${size_bytes} bytes"

# Sanity check: a corrupted / empty dump is worse than no dump (it
# would replace a previous good one in restore retrieval). Hard-fail
# anything under 1 KiB.
if [ "${size_bytes}" -lt 1024 ]; then
    echo "[backup] ERROR: dump is suspiciously small (${size_bytes} bytes); aborting upload"
    exit 1
fi

echo "[backup] uploading to ${s3_uri}"
aws s3 cp "${dump_path}" "${s3_uri}" \
    --no-progress \
    --metadata "source=github-actions-weekly-backup"

echo "[backup] verifying object exists on S3"
aws s3 ls "${s3_uri}"

echo "[backup] cleaning up local dump"
rm -f "${dump_path}"

echo "[backup] OK — ${s3_uri}"
