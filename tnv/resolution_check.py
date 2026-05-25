from __future__ import annotations

"""
Fresh-resolution check for requirements.txt.

Invoked by ``bin/tnv-sca-scan.ps1 -CheckFreshResolution`` and directly
by ``tests/test_invariants.py`` Section M.

The check runs::

    pip install --dry-run --ignore-installed -r requirements.txt

to surface transitive-dependency resolution conflicts that would prevent
``pip install`` from succeeding on a freshly-provisioned laptop.  This is
the gap that ``pip-audit`` does NOT close: pip-audit scans against an
already-installed (and potentially inconsistent) venv; this check tests
whether the pinned versions in ``requirements.txt`` are MUTUALLY COMPATIBLE
without relying on anything already installed.

Canonical example of the gap (closed 2026-05-23):
    streamlit 1.45.1 pinned ``pandas<3`` in its metadata; the platform
    pinned ``pandas==3.0.3``.  pip-audit scanned the installed venv (which
    had both at the wrong versions) and reported no CVEs.  A fresh
    ``pip install -r requirements.txt`` would have failed with
    ``ResolutionImpossible``.  Bumping streamlit to 1.57.0 cleared the
    conflict; the fresh-resolution check now guards against regressions.

Three-case outcome
------------------
- **Exit 0 (clean)**: print ``resolution: clean``; write would-install list
  to ``.sca/resolution-<UTC-date>.txt`` sidecar; return a ``ResolutionResult``
  with ``status="clean"``.  No audit event is fired.
- **Exit 1 with ``ResolutionImpossible`` in stderr (conflict)**: print error;
  write conflict text to sidecar; return a ``ResolutionResult`` with
  ``status="impossible"`` and a synthetic ``cve_id`` of the form
  ``RESOLUTION-DRIFT-<sha-prefix>`` where ``<sha-prefix>`` is the first
  8 characters of ``sha256(requirements.txt content)`` at scan time.
  The caller (PS1 runner) emits a ``dependency.cve_found`` audit event.
- **Exit 1 with other errors (network, missing wheel, etc.)**: print warning;
  write failure text to sidecar; return a ``ResolutionResult`` with
  ``status="error"``.  No audit event is fired (this is environmental noise,
  not a real dependency conflict).

Synthetic cve_id convention
---------------------------
``cve_id = "RESOLUTION-DRIFT-<sha-prefix>"``

- ``<sha-prefix>`` = ``sha256(requirements.txt bytes)[:8]``.
- The prefix is stable across multiple runs against the same file content;
  it changes only when ``requirements.txt`` changes.
- ``severity_tier = "high"`` — a fresh-install failure breaks BCP §3 step 3
  (laptop-loss recovery).
- ``cvss_v4_score = None`` — resolution drift has no CVSS score.
- ``package_name = "requirements.txt"`` — the file, not a package.
- ``vulnerable_version = <sha-prefix>`` — matches the ``cve_id`` suffix.
- ``fix_version = None`` — operator must resolve manually.
- ``osv_id = None``.
- ``status = "open"``.

Atomic sidecar writes
---------------------
Sidecar files are written via ``.tmp`` + ``os.replace()`` to avoid partial
writes.

Best-effort semantics
---------------------
Every failure path (subprocess raises, output dir not writable, …) logs at
``logger.error`` and returns ``None``.  The runner exits 0 in all such
cases.  Resolution drift is NOT surfaced as an unhandled exception.
"""

import hashlib
import logging
import os
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Public constants
# ---------------------------------------------------------------------------

#: Prefix for synthetic CVE IDs generated from resolution-drift events.
RESOLUTION_DRIFT_PREFIX: str = "RESOLUTION-DRIFT-"

#: Number of hex characters from sha256(requirements.txt) to use in the ID.
SHA_PREFIX_LEN: int = 8


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass
class ResolutionResult:
    """Outcome of a single fresh-resolution check run.

    Parameters
    ----------
    status:
        One of ``"clean"`` | ``"impossible"`` | ``"error"``.
    synthetic_cve_id:
        The ``RESOLUTION-DRIFT-<sha-prefix>`` synthetic identifier.
        Always present (derived from the requirements.txt hash); useful even
        for ``"clean"`` runs as a fingerprint of the file at scan time.
    sha_prefix:
        The first ``SHA_PREFIX_LEN`` hex characters of
        ``sha256(requirements.txt bytes)`` at scan time.
    stdout:
        Combined stdout from the ``pip install --dry-run`` invocation.
    stderr:
        Combined stderr from the ``pip install --dry-run`` invocation.
    exit_code:
        Process exit code (0 = clean; non-zero = error or conflict).
    sidecar_path:
        Path to the written sidecar file, or ``None`` if the write failed.
    details_for_audit:
        Pre-built ``details`` dict for a ``dependency.cve_found`` audit event.
        Populated only when ``status == "impossible"``; ``None`` otherwise.
    """

    status: str  # "clean" | "impossible" | "error"
    synthetic_cve_id: str
    sha_prefix: str
    stdout: str = ""
    stderr: str = ""
    exit_code: int = 0
    sidecar_path: Path | None = None
    details_for_audit: dict | None = None


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _sha256_requirements(req_path: Path) -> str:
    """Return the hex sha256 digest of the requirements.txt file bytes."""
    raw = req_path.read_bytes()
    return hashlib.sha256(raw).hexdigest()


def _make_synthetic_cve_id(sha_prefix: str) -> str:
    """Return ``RESOLUTION-DRIFT-<sha_prefix>``."""
    return f"{RESOLUTION_DRIFT_PREFIX}{sha_prefix}"


def _write_sidecar_atomic(
    sidecar_path: Path,
    content: str,
) -> bool:
    """Write ``content`` to ``sidecar_path`` atomically via .tmp + os.replace.

    Returns ``True`` on success; ``False`` on any error (logged).
    """
    try:
        sidecar_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = sidecar_path.with_suffix(".tmp")
        tmp_path.write_text(content, encoding="utf-8")
        os.replace(tmp_path, sidecar_path)
        return True
    except Exception as exc:
        logger.error(
            "resolution_check: sidecar write failed for %s: %s", sidecar_path, exc
        )
        return False


def _build_audit_details(
    *,
    synthetic_cve_id: str,
    sha_prefix: str,
    scan_id: str,
) -> dict:
    """Build the ``details`` dict for a ``dependency.cve_found`` audit event."""
    return {
        "cve_id": synthetic_cve_id,
        "package_name": "requirements.txt",
        "vulnerable_version": sha_prefix,
        "fix_version": None,
        "cvss_v4_score": None,
        "severity_tier": "high",
        "osv_id": None,
        "status": "open",
        "scan_id": scan_id,
    }


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def run_resolution_check(
    *,
    req_path: Path,
    python_executable: Path | str,
    output_dir: Path,
    utc_date: str | None = None,
) -> ResolutionResult | None:
    """Run the fresh-resolution check against ``requirements.txt``.

    Invokes::

        <python_executable> -m pip install --dry-run --ignore-installed -r <req_path>

    Parses the outcome and writes a dated sidecar file to ``output_dir``.

    Parameters
    ----------
    req_path:
        Absolute path to the ``requirements.txt`` file to check.
    python_executable:
        Path to the Python interpreter in the target venv.
    output_dir:
        Directory where sidecar files are written (``<output_dir>/resolution-<date>.txt``).
        Created if it does not exist.
    utc_date:
        Date string in ``YYYY-MM-DD`` format used in the sidecar filename.
        Defaults to today's UTC date.

    Returns
    -------
    ResolutionResult | None
        A ``ResolutionResult`` on success.  ``None`` if the subprocess
        invocation fails with an unexpected exception (best-effort).
    """
    try:
        req_path = Path(req_path).resolve()
        python_executable = Path(python_executable)
        output_dir = Path(output_dir)

        if utc_date is None:
            utc_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

        # Compute sha-prefix from requirements.txt content.
        sha_hex = _sha256_requirements(req_path)
        sha_prefix = sha_hex[:SHA_PREFIX_LEN]
        synthetic_cve_id = _make_synthetic_cve_id(sha_prefix)

        sidecar_path = output_dir / f"resolution-{utc_date}.txt"
        scan_id = f"resolution-{utc_date}.txt"

        # Run pip install --dry-run --ignore-installed.
        cmd = [
            str(python_executable),
            "-m", "pip", "install",
            "--dry-run",
            "--ignore-installed",
            "-r", str(req_path),
        ]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=120,
            )
        except Exception as exc:
            logger.error(
                "resolution_check: subprocess.run raised: %s", exc
            )
            return None

        combined_stdout = proc.stdout or ""
        combined_stderr = proc.stderr or ""
        exit_code = proc.returncode

        # Determine outcome.
        if exit_code == 0:
            status = "clean"
            sidecar_content = (
                f"resolution check: clean\n"
                f"date: {utc_date}\n"
                f"requirements_sha256_prefix: {sha_prefix}\n"
                f"synthetic_cve_id: {synthetic_cve_id}\n\n"
                f"--- pip output ---\n{combined_stdout}\n{combined_stderr}"
            )
            written = _write_sidecar_atomic(sidecar_path, sidecar_content)
            return ResolutionResult(
                status="clean",
                synthetic_cve_id=synthetic_cve_id,
                sha_prefix=sha_prefix,
                stdout=combined_stdout,
                stderr=combined_stderr,
                exit_code=exit_code,
                sidecar_path=sidecar_path if written else None,
                details_for_audit=None,
            )

        elif "ResolutionImpossible" in combined_stderr or "ResolutionImpossible" in combined_stdout:
            status = "impossible"
            conflict_text = combined_stderr or combined_stdout
            sidecar_content = (
                f"resolution check: CONFLICT (ResolutionImpossible)\n"
                f"date: {utc_date}\n"
                f"requirements_sha256_prefix: {sha_prefix}\n"
                f"synthetic_cve_id: {synthetic_cve_id}\n\n"
                f"--- conflict detail ---\n{conflict_text}"
            )
            written = _write_sidecar_atomic(sidecar_path, sidecar_content)
            audit_details = _build_audit_details(
                synthetic_cve_id=synthetic_cve_id,
                sha_prefix=sha_prefix,
                scan_id=scan_id,
            )
            return ResolutionResult(
                status="impossible",
                synthetic_cve_id=synthetic_cve_id,
                sha_prefix=sha_prefix,
                stdout=combined_stdout,
                stderr=combined_stderr,
                exit_code=exit_code,
                sidecar_path=sidecar_path if written else None,
                details_for_audit=audit_details,
            )

        else:
            # Exit 1 with other errors (network, missing wheel, etc.)
            status = "error"
            error_text = combined_stderr or combined_stdout
            sidecar_content = (
                f"resolution check: ERROR (environmental; no audit event fired)\n"
                f"date: {utc_date}\n"
                f"requirements_sha256_prefix: {sha_prefix}\n"
                f"synthetic_cve_id: {synthetic_cve_id}\n"
                f"exit_code: {exit_code}\n\n"
                f"--- error detail ---\n{error_text}"
            )
            written = _write_sidecar_atomic(sidecar_path, sidecar_content)
            return ResolutionResult(
                status="error",
                synthetic_cve_id=synthetic_cve_id,
                sha_prefix=sha_prefix,
                stdout=combined_stdout,
                stderr=combined_stderr,
                exit_code=exit_code,
                sidecar_path=sidecar_path if written else None,
                details_for_audit=None,
            )

    except Exception as exc:
        logger.error(
            "resolution_check: run_resolution_check failed (best-effort): %s", exc
        )
        return None


def compute_sha_prefix(req_path: Path) -> str:
    """Return the ``SHA_PREFIX_LEN``-char sha256 prefix for a requirements.txt path.

    Used by tests to verify stability of the synthetic cve_id.
    """
    return _sha256_requirements(Path(req_path))[:SHA_PREFIX_LEN]
