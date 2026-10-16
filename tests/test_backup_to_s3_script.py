"""The weekly-backup script's visibility + shrink guard.

Runs ``terranova/backend/scripts/backup_to_s3.sh`` under bash with stub
``pg_dump`` and ``aws`` executables on PATH, so no database and no AWS
account are needed. The stub ``pg_dump`` emits ``STUB_DUMP_BYTES`` of
incompressible bytes (so the gzipped size tracks it); the stub ``aws``
records every call and answers ``s3 ls <prefix>/`` with ``STUB_LS``.

Why this exists: the real backup failed every Sunday for 15 weeks in 2026
(the DB allowlist blocked it) and nobody saw. The script now prints the
recent dump-size history and refuses to call a sharply smaller dump a
success — AFTER uploading it, so the dump is never lost to the guard.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "terranova" / "backend" / "scripts" / "backup_to_s3.sh"

_PG_DUMP_STUB = """#!/usr/bin/env bash
# pretend to dump: STUB_DUMP_BYTES of random (incompressible) bytes
head -c "${STUB_DUMP_BYTES:?}" /dev/urandom
"""

_AWS_STUB = """#!/usr/bin/env bash
echo "aws $*" >> "${STUB_AWS_LOG:?}"
case "$1 $2" in
  "s3 cp")  # remember what was uploaded: the real bucket lists it afterwards
    echo "2026-10-16 06:00:00 $(stat -c%s "$3") $(basename "$4")" >> "${STUB_UPLOADED:?}"
    exit 0 ;;
  "s3 ls")
    case "$3" in
      */)  # directory listing = fixture history + anything uploaded this run
        if [ "${STUB_LS_FAIL:-0}" = "1" ]; then echo "An error occurred (ExpiredToken)" >&2; exit 255; fi
        printf '%b' "${STUB_LS:-}"; cat "${STUB_UPLOADED}"
        [ -n "${STUB_LS:-}" ] || [ -s "${STUB_UPLOADED}" ] || exit 1 ;;  # aws exits 1 on an empty prefix
      *)   # single-object verify
        echo "2026-10-16 14:46:06      11664 $(basename "$3")"; exit 0 ;;
    esac ;;
  *) echo "stub aws: unexpected $*" >&2; exit 99 ;;
esac
"""


def _bash() -> str:
    """A POSIX bash. On Windows prefer Git Bash: ``shutil.which('bash')`` can
    resolve to the WSL launcher in System32, which fails when WSL is absent."""
    if sys.platform == "win32":
        for candidate in (
            r"C:\Program Files\Git\bin\bash.exe",
            r"C:\Program Files\Git\usr\bin\bash.exe",
        ):
            if Path(candidate).exists():
                return candidate
        git = shutil.which("git")
        if git:
            cand = Path(git).resolve().parent.parent / "bin" / "bash.exe"
            if cand.exists():
                return str(cand)
        pytest.skip("Git Bash not found")
    found = shutil.which("bash")
    if not found:
        pytest.skip("bash not found")
    return found


def _write_exec(path: Path, body: str) -> None:
    path.write_text(body, newline="\n")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _run(tmp_path: Path, *, dump_bytes: int, ls: str = "", extra_env: dict | None = None):
    stubs = tmp_path / "bin"
    stubs.mkdir()
    _write_exec(stubs / "pg_dump", _PG_DUMP_STUB)
    _write_exec(stubs / "aws", _AWS_STUB)
    log = tmp_path / "aws.log"
    log.touch()
    uploaded = tmp_path / "uploaded.txt"
    uploaded.touch()
    env = os.environ.copy()
    env.update(
        {
            "PATH": str(stubs) + os.pathsep + env.get("PATH", ""),
            "BACKUP_DATABASE_URL": "postgres://u:p@h:5432/db",
            "BACKUP_S3_BUCKET": "bkt",
            "STUB_DUMP_BYTES": str(dump_bytes),
            "STUB_LS": ls,
            "STUB_AWS_LOG": str(log),
            "STUB_UPLOADED": str(uploaded),
        }
    )
    env.pop("BACKUP_ALLOW_SHRINK", None)
    env.pop("BACKUP_MIN_RATIO_PCT", None)
    if extra_env:
        env.update(extra_env)
    proc = subprocess.run(
        [_bash(), str(SCRIPT)],
        env=env,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    return proc, log.read_text()


def _ls_lines(sizes: list[tuple[str, int]]) -> str:
    return "".join(
        f"2026-{name[9:11]}-{name[11:13]} 06:00:00 {size:>10} {name}\n"
        for name, size in sizes
    )


def test_first_run_has_no_previous_and_passes(tmp_path):
    proc, log = _run(tmp_path, dump_bytes=20_000)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "no previous dump to compare against" in proc.stdout
    assert "[backup] OK" in proc.stdout
    assert "aws s3 cp" in log
    shown = [l for l in proc.stdout.splitlines() if l.startswith("[backup]   terranova-")]
    assert len(shown) == 1  # today's own object is listed, not treated as a baseline


def test_recent_history_is_printed_newest_last(tmp_path):
    names = [(f"terranova-2026{m:02d}{d:02d}-060000.sql.gz", 11_000 + m)
             for m, d in [(7, 5), (7, 12), (8, 2), (8, 9), (8, 16), (8, 23), (9, 6), (9, 13), (9, 20), (10, 4)]]
    proc, _ = _run(tmp_path, dump_bytes=12_000, ls=_ls_lines(names))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    out = proc.stdout
    assert "recent dumps in s3://bkt/pg-dumps/" in out
    shown = [l.split()[1] for l in out.splitlines() if l.startswith("[backup]   terranova-")]
    assert len(shown) == 8, out  # 10 historical + today's, capped at the last 8
    assert shown[-1].startswith("terranova-2026") and shown[-1] not in dict(names)  # today's, newest last
    assert shown[-2] == "terranova-20261004-060000.sql.gz"
    for cut in ("20260705", "20260712", "20260802"):
        assert f"terranova-{cut}-060000.sql.gz" not in out  # oldest three cut
    assert "baseline = largest of the last 8 dumps: terranova-20261004-060000.sql.gz (11010 bytes)" in out


def test_shrunk_dump_is_uploaded_then_fails(tmp_path):
    prev = [("terranova-20261004-060000.sql.gz", 100_000)]
    proc, log = _run(tmp_path, dump_bytes=20_000, ls=_ls_lines(prev))
    assert proc.returncode == 3, proc.stdout + proc.stderr
    assert "ERROR: dump shrank" in proc.stdout
    assert "[backup] OK" not in proc.stdout
    # the guard runs AFTER the upload — the dump is kept, the run is red
    assert "aws s3 cp" in log
    assert "BACKUP_ALLOW_SHRINK=1" in proc.stdout


def test_shrink_override_downgrades_to_warning(tmp_path):
    prev = [("terranova-20261004-060000.sql.gz", 100_000)]
    proc, _ = _run(tmp_path, dump_bytes=20_000, ls=_ls_lines(prev),
                   extra_env={"BACKUP_ALLOW_SHRINK": "1"})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "WARNING: dump shrank" in proc.stdout
    assert "[backup] OK" in proc.stdout


def test_ratio_is_configurable(tmp_path):
    prev = [("terranova-20261004-060000.sql.gz", 100_000)]
    # 20 % of previous: fails at the default 50 %, passes at 10 %
    proc, _ = _run(tmp_path, dump_bytes=20_000, ls=_ls_lines(prev),
                   extra_env={"BACKUP_MIN_RATIO_PCT": "10"})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "today must be ≥ 10% = 10000 bytes" in proc.stdout


def test_todays_object_is_not_its_own_previous(tmp_path):
    """After the upload the bucket listing contains today's dump — newest by
    name, so it would win a naive 'latest object' pick and the shrink guard
    could never fire. It must be excluded from the baseline."""
    import re
    prev = [("terranova-20261004-060000.sql.gz", 100_000)]
    proc, _ = _run(tmp_path, dump_bytes=20_000, ls=_ls_lines(prev))
    shown = [l.split()[1] for l in proc.stdout.splitlines() if l.startswith("[backup]   terranova-")]
    assert len(shown) == 2 and shown[-1].startswith("terranova-2026") and shown[-1] != prev[0][0], proc.stdout
    m = re.search(r"baseline = largest of the last 8 dumps: (terranova-\S+)", proc.stdout)
    assert m and m.group(1) == "terranova-20261004-060000.sql.gz", proc.stdout
    assert proc.returncode == 3


def test_shrink_does_not_become_its_own_baseline_next_week(tmp_path):
    """Week 0 healthy (100 KB), week 1 shrunk (20 KB, run went red). Week 2,
    still 20 KB and nobody acted: against 'the previous dump' this would pass
    and the workflow would close the alert as Recovered. The baseline is the
    largest of the recent window, so week 2 must still fail."""
    hist = [("terranova-20261004-060000.sql.gz", 100_000),
            ("terranova-20261011-060000.sql.gz", 20_000)]
    proc, log = _run(tmp_path, dump_bytes=20_000, ls=_ls_lines(hist))
    assert proc.returncode == 3, proc.stdout + proc.stderr
    assert "baseline = largest of the last 8 dumps: terranova-20261004-060000.sql.gz (100000 bytes)" in proc.stdout
    assert "aws s3 cp" in log


def test_baseline_window_is_the_last_eight_only(tmp_path):
    """A huge dump older than the window has aged out: 9 history entries,
    the oldest 1 MB, the eight newer ones 20 KB. Today at 20 KB passes."""
    hist = [("terranova-20260705-060000.sql.gz", 1_000_000)] + [
        (f"terranova-2026{m:02d}{d:02d}-060000.sql.gz", 20_000)
        for m, d in [(7, 12), (7, 19), (7, 26), (8, 2), (8, 9), (8, 16), (8, 23), (8, 30)]]
    proc, _ = _run(tmp_path, dump_bytes=20_000, ls=_ls_lines(hist))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "terranova-20260705" not in proc.stdout.split("baseline")[1]


def test_failed_listing_after_verified_upload_is_not_a_first_run(tmp_path):
    """`aws s3 ls <dir>/` fails (expired token). The object was verified one
    step earlier, so an empty listing is a contradiction, not a first run:
    exit 4, no '[backup] OK', and the dump stays uploaded."""
    proc, log = _run(tmp_path, dump_bytes=20_000, extra_env={"STUB_LS_FAIL": "1"})
    assert proc.returncode == 4, proc.stdout + proc.stderr
    assert "did not contain the object just verified" in proc.stdout
    assert "first run" not in proc.stdout
    assert "[backup] OK" not in proc.stdout
    assert "aws s3 cp" in log


def test_tiny_dump_is_refused_before_upload(tmp_path):
    proc, log = _run(tmp_path, dump_bytes=200)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "suspiciously small" in proc.stdout
    assert "aws s3 cp" not in log
