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
# Optional:
#   BACKUP_MIN_RATIO_PCT  today's dump must be at least this percentage of
#                         the previous dump's size (default 50). A dump that
#                         shrinks by more than that is treated as a defect
#                         (wrong database, truncated output, silent data
#                         loss) and the run FAILS — after the upload, so the
#                         dump itself is kept.
#   BACKUP_ALLOW_SHRINK   set to 1 to downgrade that failure to a warning,
#                         for a deliberate shrink (e.g. after a data purge).
#
# Exit codes:
#   0  dump uploaded and verified
#   1  prerequisites missing / dump under 1 KiB (nothing uploaded) / aws error
#   3  dump uploaded, but it shrank past BACKUP_MIN_RATIO_PCT of the previous one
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
MIN_RATIO_PCT="${BACKUP_MIN_RATIO_PCT:-50}"
RECENT_N=8

ts="$(date -u +%Y%m%d-%H%M%S)"
dump_name="terranova-${ts}.sql.gz"
dump_path="/tmp/${dump_name}"
s3_dir="s3://${BACKUP_S3_BUCKET}/${PREFIX%/}/"
s3_uri="${s3_dir}${dump_name}"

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

# ---------------------------------------------------------------------------
# Visibility: print the recent history so every run's log answers "is this
# dump the size the last ones were?", and refuse to call a sharply smaller
# dump a success. The backup ran unseen for 15 weeks in 2026 (the DB's
# allowlist blocked it); a size trend in the log is the cheapest guard
# against the next silent regression — a dump of the WRONG or an EMPTY
# database passes the 1 KiB floor above.
#
# `aws s3 ls <dir>/` prints "<date> <time> <bytes> <name>" per object and
# exits 1 when the prefix is empty, hence the `|| true`.
# ---------------------------------------------------------------------------
listing="$( (aws s3 ls "${s3_dir}" || true) \
    | awk '$4 ~ /^terranova-[0-9]{8}-[0-9]{6}\.sql\.gz$/ {print $4, $3, $1, $2}' \
    | sort)"

echo "[backup] recent dumps in ${s3_dir} (newest last):"
if [ -z "${listing}" ]; then
    echo "[backup]   (listing came back empty — the object above should have appeared here)"
else
    printf '%s\n' "${listing}" | tail -n "${RECENT_N}" \
        | awk '{printf "[backup]   %s  %12d bytes  %s %s\n", $1, $2, $3, $4}'
fi

prev_line="$(printf '%s\n' "${listing}" | awk -v me="${dump_name}" '$1 != me' | tail -n 1)"
if [ -z "${prev_line}" ]; then
    echo "[backup] no previous dump to compare against (first run under this prefix)"
else
    prev_name="$(printf '%s' "${prev_line}" | awk '{print $1}')"
    prev_size="$(printf '%s' "${prev_line}" | awk '{print $2}')"
    min_bytes=$(( prev_size * MIN_RATIO_PCT / 100 ))
    echo "[backup] previous dump: ${prev_name} (${prev_size} bytes); today must be ≥ ${MIN_RATIO_PCT}% = ${min_bytes} bytes"
    if [ "${size_bytes}" -lt "${min_bytes}" ]; then
        if [ "${BACKUP_ALLOW_SHRINK:-0}" = "1" ]; then
            echo "[backup] WARNING: dump shrank to ${size_bytes} bytes (< ${MIN_RATIO_PCT}% of previous) — allowed by BACKUP_ALLOW_SHRINK=1"
        else
            echo "[backup] ERROR: dump shrank to ${size_bytes} bytes, under ${MIN_RATIO_PCT}% of the previous ${prev_size} bytes."
            echo "[backup]        The dump WAS uploaded (${s3_uri}); this run is marked failed so a human checks"
            echo "[backup]        that BACKUP_DATABASE_URL still points at the production database."
            echo "[backup]        If the shrink is deliberate, re-run with BACKUP_ALLOW_SHRINK=1."
            exit 3
        fi
    fi
fi

echo "[backup] OK — ${s3_uri}"
