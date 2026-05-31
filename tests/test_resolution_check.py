"""
Unit tests for tnv.resolution_check.

Module guards against transitive-dependency resolution drift in
requirements.txt by running `pip install --dry-run --ignore-installed`
and parsing the outcome into three cases (clean / impossible / error).

Coverage:
  - Pure helpers: _sha256_requirements, _make_synthetic_cve_id,
    compute_sha_prefix, _build_audit_details.
  - _write_sidecar_atomic: success path, atomic (.tmp + os.replace),
    parent-dir creation, returns False on failure (never raises).
  - run_resolution_check with mocked subprocess for each of the three
    outcomes (clean / impossible / error), plus the best-effort
    contract (subprocess.run raising returns None; outer exception
    swallowed).
  - Synthetic-cve_id stability: same requirements.txt content yields
    the same id; content change flips the id.
  - Sidecar filename follows the documented `resolution-<UTC-date>.txt`
    pattern; utc_date override is honoured.
"""
from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import pytest

from tnv import resolution_check as rc_mod
from tnv.resolution_check import (
    RESOLUTION_DRIFT_PREFIX,
    SHA_PREFIX_LEN,
    ResolutionResult,
    _build_audit_details,
    _make_synthetic_cve_id,
    _sha256_requirements,
    _write_sidecar_atomic,
    compute_sha_prefix,
    run_resolution_check,
)


# --------------------------------------------------------------------------- #
# Constants                                                                    #
# --------------------------------------------------------------------------- #


def test_constants_match_documented_contract() -> None:
    """Drift guard: changes here would silently break the audit-event
    cve_id convention and the sidecar parser downstream."""
    assert RESOLUTION_DRIFT_PREFIX == "RESOLUTION-DRIFT-"
    assert SHA_PREFIX_LEN == 8


# --------------------------------------------------------------------------- #
# _sha256_requirements + compute_sha_prefix                                    #
# --------------------------------------------------------------------------- #


def test_sha256_requirements_known_hash(tmp_path) -> None:
    p = tmp_path / "req.txt"
    p.write_bytes(b"hello world")
    expected = hashlib.sha256(b"hello world").hexdigest()
    assert _sha256_requirements(p) == expected


def test_compute_sha_prefix_length(tmp_path) -> None:
    p = tmp_path / "req.txt"
    p.write_text("pandas==2.0\nnumpy==1.25\n", encoding="utf-8")
    prefix = compute_sha_prefix(p)
    assert len(prefix) == SHA_PREFIX_LEN
    assert all(c in "0123456789abcdef" for c in prefix)


def test_compute_sha_prefix_stable_for_same_content(tmp_path) -> None:
    p1 = tmp_path / "a.txt"
    p2 = tmp_path / "b.txt"
    p1.write_text("requests==2.31\n", encoding="utf-8")
    p2.write_text("requests==2.31\n", encoding="utf-8")
    assert compute_sha_prefix(p1) == compute_sha_prefix(p2)


def test_compute_sha_prefix_changes_with_content(tmp_path) -> None:
    p = tmp_path / "req.txt"
    p.write_text("pandas==2.0\n", encoding="utf-8")
    before = compute_sha_prefix(p)
    p.write_text("pandas==3.0\n", encoding="utf-8")  # one byte changed
    after = compute_sha_prefix(p)
    assert before != after


# --------------------------------------------------------------------------- #
# _make_synthetic_cve_id                                                       #
# --------------------------------------------------------------------------- #


def test_make_synthetic_cve_id_format() -> None:
    cid = _make_synthetic_cve_id("deadbeef")
    assert cid == "RESOLUTION-DRIFT-deadbeef"
    assert cid.startswith(RESOLUTION_DRIFT_PREFIX)


# --------------------------------------------------------------------------- #
# _build_audit_details                                                         #
# --------------------------------------------------------------------------- #


def test_build_audit_details_full_shape() -> None:
    """The dict shape must match the `dependency.cve_found` audit-event
    contract documented in tnv/audit_log.py."""
    d = _build_audit_details(
        synthetic_cve_id="RESOLUTION-DRIFT-deadbeef",
        sha_prefix="deadbeef",
        scan_id="resolution-2026-05-31.txt",
    )
    assert d == {
        "cve_id":              "RESOLUTION-DRIFT-deadbeef",
        "package_name":        "requirements.txt",
        "vulnerable_version":  "deadbeef",
        "fix_version":         None,
        "cvss_v4_score":       None,
        "severity_tier":       "high",
        "osv_id":              None,
        "status":              "open",
        "scan_id":             "resolution-2026-05-31.txt",
    }


# --------------------------------------------------------------------------- #
# _write_sidecar_atomic                                                        #
# --------------------------------------------------------------------------- #


def test_write_sidecar_atomic_creates_file(tmp_path) -> None:
    out = tmp_path / "out.txt"
    assert _write_sidecar_atomic(out, "hello") is True
    assert out.read_text(encoding="utf-8") == "hello"


def test_write_sidecar_atomic_creates_parent_dir(tmp_path) -> None:
    out = tmp_path / "deep" / "nested" / "missing" / "out.txt"
    assert _write_sidecar_atomic(out, "hi") is True
    assert out.exists()


def test_write_sidecar_atomic_no_tmp_left_behind_on_success(tmp_path) -> None:
    out = tmp_path / "out.txt"
    _write_sidecar_atomic(out, "x")
    assert not out.with_suffix(".tmp").exists()


def test_write_sidecar_atomic_returns_false_on_failure(tmp_path) -> None:
    """When the destination cannot be written, returns False — never raises."""
    not_a_dir = tmp_path / "iam-a-file.txt"
    not_a_dir.write_text("blocking")
    # Try to write under not_a_dir as if it were a directory.
    target = not_a_dir / "subdir" / "out.txt"
    assert _write_sidecar_atomic(target, "x") is False


# --------------------------------------------------------------------------- #
# run_resolution_check — three outcomes                                        #
# --------------------------------------------------------------------------- #


@pytest.fixture
def fake_req(tmp_path) -> Path:
    req = tmp_path / "requirements.txt"
    req.write_text("pandas==2.0\nnumpy==1.25\n", encoding="utf-8")
    return req


def _mock_pip(monkeypatch, *, returncode: int, stdout: str = "", stderr: str = ""):
    def fake_run(cmd, *, capture_output, text, timeout):
        return subprocess.CompletedProcess(args=cmd, returncode=returncode,
                                            stdout=stdout, stderr=stderr)
    monkeypatch.setattr(rc_mod.subprocess, "run", fake_run)


def test_run_resolution_check_clean(monkeypatch, tmp_path, fake_req) -> None:
    _mock_pip(monkeypatch, returncode=0, stdout="Would install pandas-2.0 numpy-1.25\n")
    result = run_resolution_check(
        req_path=fake_req,
        python_executable="python",
        output_dir=tmp_path / "sca",
        utc_date="2026-05-31",
    )
    assert result is not None
    assert result.status == "clean"
    assert result.exit_code == 0
    assert result.details_for_audit is None  # clean -> no audit event
    assert result.sidecar_path is not None
    assert result.sidecar_path.name == "resolution-2026-05-31.txt"
    body = result.sidecar_path.read_text(encoding="utf-8")
    assert "resolution check: clean" in body
    assert result.synthetic_cve_id.startswith(RESOLUTION_DRIFT_PREFIX)


def test_run_resolution_check_impossible(monkeypatch, tmp_path, fake_req) -> None:
    """ResolutionImpossible in stderr -> status="impossible", audit details
    populated, sidecar carries conflict text."""
    _mock_pip(monkeypatch, returncode=1,
              stderr="ERROR: pip's dependency resolver does not currently take into account...\n"
                     "ResolutionImpossible: streamlit requires pandas<3 but pandas==3.0.3 pinned")
    result = run_resolution_check(
        req_path=fake_req,
        python_executable="python",
        output_dir=tmp_path / "sca",
        utc_date="2026-05-31",
    )
    assert result.status == "impossible"
    assert result.details_for_audit is not None
    assert result.details_for_audit["cve_id"] == result.synthetic_cve_id
    assert result.details_for_audit["status"] == "open"
    assert result.details_for_audit["severity_tier"] == "high"
    body = result.sidecar_path.read_text(encoding="utf-8")
    assert "CONFLICT" in body
    assert "ResolutionImpossible" in body


def test_run_resolution_check_impossible_message_in_stdout_also_detected(
    monkeypatch, tmp_path, fake_req,
) -> None:
    """Some pip versions emit ResolutionImpossible to stdout; the matcher
    should accept either stream."""
    _mock_pip(monkeypatch, returncode=1, stdout="ResolutionImpossible: x")
    result = run_resolution_check(
        req_path=fake_req,
        python_executable="python",
        output_dir=tmp_path / "sca",
        utc_date="2026-05-31",
    )
    assert result.status == "impossible"


def test_run_resolution_check_error_environmental(monkeypatch, tmp_path, fake_req) -> None:
    """Exit 1 with other error text -> status="error" (environmental, no
    audit event)."""
    _mock_pip(monkeypatch, returncode=1,
              stderr="ERROR: Could not find a version that satisfies the requirement xyz")
    result = run_resolution_check(
        req_path=fake_req,
        python_executable="python",
        output_dir=tmp_path / "sca",
        utc_date="2026-05-31",
    )
    assert result.status == "error"
    assert result.details_for_audit is None
    body = result.sidecar_path.read_text(encoding="utf-8")
    assert "ERROR (environmental" in body


# --------------------------------------------------------------------------- #
# run_resolution_check — best-effort: NEVER raises                             #
# --------------------------------------------------------------------------- #


def test_run_resolution_check_subprocess_raises_returns_none(
    monkeypatch, tmp_path, fake_req,
) -> None:
    """If subprocess.run itself throws, we return None — never propagate."""
    def boom(*a, **kw):
        raise OSError("python binary not found")
    monkeypatch.setattr(rc_mod.subprocess, "run", boom)
    result = run_resolution_check(
        req_path=fake_req,
        python_executable="python",
        output_dir=tmp_path / "sca",
        utc_date="2026-05-31",
    )
    assert result is None


def test_run_resolution_check_missing_req_path_returns_none(
    monkeypatch, tmp_path,
) -> None:
    """A missing requirements.txt should not crash the runner (the outer
    try/except swallows the FileNotFoundError from sha256 read)."""
    _mock_pip(monkeypatch, returncode=0)
    result = run_resolution_check(
        req_path=tmp_path / "does-not-exist.txt",
        python_executable="python",
        output_dir=tmp_path / "sca",
        utc_date="2026-05-31",
    )
    assert result is None


def test_run_resolution_check_uses_today_when_no_date(monkeypatch, tmp_path, fake_req) -> None:
    """No utc_date override -> uses today's UTC date in YYYY-MM-DD format."""
    _mock_pip(monkeypatch, returncode=0)
    result = run_resolution_check(
        req_path=fake_req,
        python_executable="python",
        output_dir=tmp_path / "sca",
    )
    assert result is not None
    # Filename should match the pattern resolution-YYYY-MM-DD.txt.
    import re
    assert re.fullmatch(r"resolution-\d{4}-\d{2}-\d{2}\.txt", result.sidecar_path.name)


# --------------------------------------------------------------------------- #
# Synthetic-cve_id stability                                                   #
# --------------------------------------------------------------------------- #


def test_synthetic_cve_id_stable_across_runs(monkeypatch, tmp_path, fake_req) -> None:
    """Two clean runs against the same requirements.txt content yield the
    same synthetic_cve_id."""
    _mock_pip(monkeypatch, returncode=0)
    r1 = run_resolution_check(
        req_path=fake_req, python_executable="python",
        output_dir=tmp_path / "sca1", utc_date="2026-05-31",
    )
    r2 = run_resolution_check(
        req_path=fake_req, python_executable="python",
        output_dir=tmp_path / "sca2", utc_date="2026-05-31",
    )
    assert r1.synthetic_cve_id == r2.synthetic_cve_id
    assert r1.sha_prefix == r2.sha_prefix


def test_synthetic_cve_id_changes_when_requirements_change(
    monkeypatch, tmp_path, fake_req,
) -> None:
    _mock_pip(monkeypatch, returncode=0)
    r1 = run_resolution_check(
        req_path=fake_req, python_executable="python",
        output_dir=tmp_path / "sca", utc_date="2026-05-31",
    )
    # Mutate the requirements file and re-run.
    fake_req.write_text("pandas==3.0\nnumpy==2.0\n", encoding="utf-8")
    r2 = run_resolution_check(
        req_path=fake_req, python_executable="python",
        output_dir=tmp_path / "sca", utc_date="2026-05-31",
    )
    assert r1.synthetic_cve_id != r2.synthetic_cve_id


# --------------------------------------------------------------------------- #
# ResolutionResult dataclass                                                   #
# --------------------------------------------------------------------------- #


def test_resolution_result_constructible_with_just_required_fields() -> None:
    r = ResolutionResult(status="clean", synthetic_cve_id="x", sha_prefix="y")
    assert r.stdout == ""
    assert r.stderr == ""
    assert r.exit_code == 0
    assert r.sidecar_path is None
    assert r.details_for_audit is None
