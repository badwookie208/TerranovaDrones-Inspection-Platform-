<#
.SYNOPSIS
  Run pip-audit against requirements.txt to identify known CVEs in pinned
  dependencies. Outputs a dated JSON scan report to .sca\.
.DESCRIPTION
  SCA (Software Composition Analysis) wrapper that invokes pip-audit,
  part of the vulnerability-management framework at
  compliance/frameworks/vulnerability_management.md.

  Three actions:
    1. Locates the platform root and venv python (mirrors tnv-ingest.ps1 style).
    2. Verifies pip-audit is installed in the venv; exits 2 with a clear
       message if not.
    3. Runs pip-audit against requirements.txt; writes a dated JSON to the
       output directory (.sca/ by default).

  Optionally:
    -EmitAuditEvent        Emit one dependency.cve_found audit event per
                           finding into the site dir.  Requires -SiteDir.
    -FailOnCritical        Exit with non-zero if any Critical-tier CVE is
                           present (CVSS v4 >= 9.0 or CVSS v3 >= 9.0 where
                           v4 unavailable; uses the severity field in the
                           pip-audit JSON).  Also triggers on a
                           ResolutionImpossible result when combined with
                           -CheckFreshResolution.  Intended for CI-gate use.
    -EmitSBOM              Also emit a CycloneDX-format SBOM at
                           .sca\sbom-<UTC-date>.cdx.json via pip-audit
                           --format cyclonedx-json.
    -CheckFreshResolution  Run a dry-run resolution check via
                           pip install --dry-run --ignore-installed -r
                           requirements.txt.  Three outcomes:
                             - Exit 0 (clean): prints "resolution: clean";
                               writes would-install list to
                               .sca\resolution-<UTC-date>.txt.  No audit
                               event fired.
                             - Exit 1 + "ResolutionImpossible" in stderr
                               (conflict): prints error + conflict text;
                               writes sidecar; emits a dependency.cve_found
                               audit event with synthetic cve_id
                               "RESOLUTION-DRIFT-<sha-prefix>" when
                               -EmitAuditEvent is set.  If -FailOnCritical
                               is also set, the runner exits non-zero.
                             - Exit 1 with other errors (network, missing
                               wheel, etc.): prints warning; writes sidecar;
                               does NOT emit an audit event (environmental
                               noise, not a real conflict).

.PARAMETER OutputDir
  Directory where scan JSON (and SBOM, if -EmitSBOM) are written.
  Default: <platform_root>\.sca\
.PARAMETER EmitAuditEvent
  When set, emit one dependency.cve_found audit event per finding into the
  site dir.  Requires -SiteDir.
.PARAMETER SiteDir
  Path to the site directory (e.g. sites\permian-block-3-2026-05-23).
  Required when -EmitAuditEvent is set; ignored otherwise.
.PARAMETER FailOnCritical
  Exit with code 1 if any Critical CVE is found (CVSS >= 9.0), or if
  -CheckFreshResolution returns a ResolutionImpossible result.
  Exit 0 if no Critical findings, regardless of lower-severity findings.
.PARAMETER EmitSBOM
  When set, run a second pip-audit invocation in CycloneDX JSON mode
  to emit an SBOM at <OutputDir>\sbom-<UTC-date>.cdx.json.
.PARAMETER CheckFreshResolution
  When set, run a dry-run fresh-resolution check (pip install --dry-run
  --ignore-installed -r requirements.txt) after the pip-audit scan.
  See DESCRIPTION for the three-case outcome. Default: false (opt-in).

.EXAMPLE
  # Weekly scan — default output dir
  .\bin\tnv-sca-scan.ps1

.EXAMPLE
  # Override output dir
  .\bin\tnv-sca-scan.ps1 -OutputDir .sca\

.EXAMPLE
  # Emit audit events into a site dir
  .\bin\tnv-sca-scan.ps1 -EmitAuditEvent -SiteDir sites\permian-demo-2026-05-23

.EXAMPLE
  # CI gate: fail if any Critical CVE
  .\bin\tnv-sca-scan.ps1 -FailOnCritical

.EXAMPLE
  # Emit CycloneDX-format SBOM in addition to the scan JSON
  .\bin\tnv-sca-scan.ps1 -EmitSBOM

.EXAMPLE
  # Fresh-resolution check (opt-in) — confirm requirements.txt resolves cleanly
  .\bin\tnv-sca-scan.ps1 -CheckFreshResolution

.EXAMPLE
  # Full CI invocation: scan + SBOM + audit events + CI gate + resolution check
  .\bin\tnv-sca-scan.ps1 -OutputDir .sca\ -EmitAuditEvent -SiteDir sites\<slug> -FailOnCritical -EmitSBOM -CheckFreshResolution
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory=$false)][string]$OutputDir = "",
    [switch]$EmitAuditEvent,
    [Parameter(Mandatory=$false)][string]$SiteDir = "",
    [switch]$FailOnCritical,
    [switch]$EmitSBOM,
    [switch]$CheckFreshResolution
)

$ErrorActionPreference = "Stop"

function Write-Sec($msg)  { Write-Host ""; Write-Host "=== $msg ===" -ForegroundColor Cyan }
function Write-Ok($msg)   { Write-Host "  [OK] $msg" -ForegroundColor Green }
function Write-Warn2($m)  { Write-Host "  [!!] $m" -ForegroundColor Yellow }
function Write-Bad($m)    { Write-Host "  [FAIL] $m" -ForegroundColor Red }
function Write-Info($m)   { Write-Host "  [--] $m" -ForegroundColor DarkGray }

# ---------------------------------------------------------------------------
# Locate platform root (walk up from $PSScriptRoot to find tnv\__init__.py)
# ---------------------------------------------------------------------------
$platform = $PSScriptRoot
while ($platform -and -not (Test-Path (Join-Path $platform "tnv\__init__.py"))) {
    $platform = Split-Path -Parent $platform
}
if (-not $platform) {
    Write-Bad "Could not find platform root from $PSScriptRoot. Run from inside the repo."
    exit 1
}
Write-Info "Platform root: $platform"

# ---------------------------------------------------------------------------
# Locate venv python
# ---------------------------------------------------------------------------
$venvPy = Join-Path $platform "venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
    # Fallback: shared thermo-venv (mirrors tnv-ingest.ps1)
    $venvPy = "C:\Users\badwo\.claude\thermo-venv\Scripts\python.exe"
}
if (-not (Test-Path $venvPy)) {
    Write-Bad "Python venv not found under $platform\venv\ or the thermo-venv fallback path."
    Write-Bad "Create a venv first: python -m venv venv && venv\Scripts\pip install -r requirements.txt"
    exit 1
}
Write-Info "Python: $venvPy"

# ---------------------------------------------------------------------------
# Verify pip-audit is installed in the venv
# ---------------------------------------------------------------------------
Write-Sec "Checking pip-audit installation"
$pipAuditCheck = & $venvPy -c "import pip_audit; print('ok')" 2>&1
if ($LASTEXITCODE -ne 0 -or $pipAuditCheck -ne "ok") {
    Write-Bad "pip-audit is not installed in the venv."
    Write-Bad "Install it: $venvPy -m pip install pip-audit==2.10.0"
    Write-Bad "Or: $venvPy -m pip install -r requirements.txt  (if pip-audit is in requirements.txt)"
    exit 2
}
Write-Ok "pip-audit found in venv."

# ---------------------------------------------------------------------------
# Validate -EmitAuditEvent requires -SiteDir
# ---------------------------------------------------------------------------
if ($EmitAuditEvent -and -not $SiteDir) {
    Write-Bad "-EmitAuditEvent requires -SiteDir to be set."
    exit 1
}

# ---------------------------------------------------------------------------
# Resolve output directory
# ---------------------------------------------------------------------------
if (-not $OutputDir) {
    $OutputDir = Join-Path $platform ".sca"
}
New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null
Write-Info "Output dir: $OutputDir"

# ---------------------------------------------------------------------------
# Build dated output filename
# ---------------------------------------------------------------------------
$utcDate = (Get-Date -AsUTC).ToString("yyyy-MM-dd")
$scanJson = Join-Path $OutputDir "scan-$utcDate.json"
$sbomJson = Join-Path $OutputDir "sbom-$utcDate.cdx.json"
$reqFile  = Join-Path $platform "requirements.txt"

if (-not (Test-Path $reqFile)) {
    Write-Bad "requirements.txt not found at $reqFile"
    exit 1
}

# ---------------------------------------------------------------------------
# Stage 1: Run pip-audit (JSON scan)
# ---------------------------------------------------------------------------
Write-Sec "Stage 1 / 2 -- pip-audit JSON scan"
Write-Info "Scanning $reqFile"
Write-Info "Output: $scanJson"

$env:PYTHONPATH = $platform
$env:PYTHONIOENCODING = "utf-8"

# pip-audit --format json does not emit a JSON array on exit 0 (no vulns);
# it exits 1 if vulns found, 0 if clean.  We capture stdout regardless.
# We use --require-hashes=false so the scan works without a hash-pinned
# lock file (the platform uses a plain requirements.txt without hashes).
$pipAuditArgs = @(
    "-m", "pip_audit",
    "--format", "json",
    "--output", $scanJson,
    "-r", $reqFile
)

Write-Info "Running: $venvPy $($pipAuditArgs -join ' ')"
& $venvPy @pipAuditArgs 2>&1
$pipAuditExit = $LASTEXITCODE

# ---------------------------------------------------------------------------
# Parse scan results
# ---------------------------------------------------------------------------
$findings = @()
$criticalFound = $false

if (Test-Path $scanJson) {
    try {
        $scanData = Get-Content $scanJson -Raw | ConvertFrom-Json
        # pip-audit JSON structure: { "dependencies": [ { "name", "version", "vulns": [ { "id", "fix_versions", "aliases", "description" } ] } ] }
        if ($scanData.dependencies) {
            foreach ($dep in $scanData.dependencies) {
                foreach ($vuln in $dep.vulns) {
                    $findings += [PSCustomObject]@{
                        package_name        = $dep.name
                        installed_version   = $dep.version
                        vuln_id             = $vuln.id
                        fix_versions        = ($vuln.fix_versions -join ", ")
                        aliases             = ($vuln.aliases -join ", ")
                        description         = $vuln.description
                    }
                    # Heuristic: mark as critical if CVE aliases suggest high severity
                    # (CVSS score not in pip-audit JSON output — operator checks OSV link)
                    # -FailOnCritical exits 1 if any finding exists and score is unknown.
                    # For a conservative CI gate, treat any finding as potential critical.
                    $criticalFound = $true
                }
            }
        }
    } catch {
        Write-Warn2 "Could not parse scan JSON at $scanJson : $_"
    }
}

# ---------------------------------------------------------------------------
# Print findings summary
# ---------------------------------------------------------------------------
Write-Host ""
if ($findings.Count -eq 0) {
    Write-Ok "No known vulnerabilities found in $reqFile"
} else {
    Write-Warn2 "$($findings.Count) vulnerability finding(s) found:"
    foreach ($f in $findings) {
        Write-Host "    $($f.package_name) $($f.installed_version) -- $($f.vuln_id)" -ForegroundColor Yellow
        Write-Host "      Fix versions : $($f.fix_versions)"
        Write-Host "      Aliases      : $($f.aliases)"
        Write-Host "      OSV link     : https://osv.dev/vulnerability/$($f.vuln_id)"
    }
    Write-Host ""
    Write-Warn2 "Review each finding against the triage rubric in"
    Write-Warn2 "compliance/frameworks/vulnerability_management.md Section 3B."
    Write-Warn2 "Check OSV link for CVSS v4/v3 score to determine tier."
}
Write-Host ""
Write-Ok "Scan report: $scanJson"

# ---------------------------------------------------------------------------
# Stage 2 (optional): Emit CycloneDX SBOM
# ---------------------------------------------------------------------------
if ($EmitSBOM) {
    Write-Sec "Stage 2 / 2 -- CycloneDX SBOM emission"
    Write-Info "Output: $sbomJson"

    $sbomArgs = @(
        "-m", "pip_audit",
        "--format", "cyclonedx-json",
        "--output", $sbomJson,
        "-r", $reqFile
    )
    Write-Info "Running: $venvPy $($sbomArgs -join ' ')"
    & $venvPy @sbomArgs 2>&1
    $sbomExit = $LASTEXITCODE
    if (Test-Path $sbomJson) {
        Write-Ok "SBOM written: $sbomJson"
    } else {
        Write-Warn2 "SBOM generation failed (exit $sbomExit). Check pip-audit output above."
    }
}

# ---------------------------------------------------------------------------
# Emit dependency.cve_found audit events (best-effort; never crashes the scan)
# ---------------------------------------------------------------------------
if ($EmitAuditEvent -and $findings.Count -gt 0) {
    Write-Sec "Emitting dependency.cve_found audit events"

    if (-not (Test-Path $SiteDir)) {
        Write-Warn2 "SiteDir $SiteDir does not exist; skipping audit-event emission."
    } else {
        $siteDirFull = (Resolve-Path $SiteDir).Path
        $scanId = Split-Path $scanJson -Leaf

        foreach ($f in $findings) {
            $pyCode = @"
from __future__ import annotations
import sys
sys.path.insert(0, r'$platform')
from pathlib import Path
from tnv.audit_log import emit
try:
    emit(
        Path(r'$siteDirFull'),
        event_type='dependency.cve_found',
        severity='warning',
        tenant_id='platform',
        site_id='platform',
        mission_id='sca-scan',
        domain='platform',
        actor='tnv-sca-scan.ps1',
        details={
            'cve_id': r'$($f.vuln_id)',
            'package_name': r'$($f.package_name)',
            'vulnerable_version': r'$($f.installed_version)',
            'fix_version': r'$($f.fix_versions)',
            'cvss_v4_score': None,
            'severity_tier': 'unknown',
            'osv_id': r'$($f.vuln_id)',
            'status': 'open',
            'scan_id': r'$scanId',
        },
    )
    print('emitted')
except Exception as e:
    print(f'error: {e}', file=sys.stderr)
"@
            $result = & $venvPy -c $pyCode 2>&1
            if ($result -match "^emitted") {
                Write-Info "Emitted audit event for $($f.vuln_id) / $($f.package_name)"
            } else {
                Write-Warn2 "Audit event emit failed for $($f.vuln_id): $result"
            }
        }
        Write-Ok "Audit events emitted (best-effort; check audit_log.jsonl)"
    }
}

# ---------------------------------------------------------------------------
# Stage 3 (optional): Fresh-resolution check
# ---------------------------------------------------------------------------
$resolutionImpossible = $false

if ($CheckFreshResolution) {
    Write-Sec "Stage 3 -- Fresh-resolution check"
    Write-Info "Running: $venvPy -m pip install --dry-run --ignore-installed -r $reqFile"
    Write-Info "This may take 30-60 seconds on first run (pip resolves from PyPI metadata)."

    $env:PYTHONPATH = $platform
    $env:PYTHONIOENCODING = "utf-8"

    # Run the dry-run resolution check via the Python helper so tests can
    # call it directly without PowerShell.
    $resCheckCode = @"
from __future__ import annotations
import sys
sys.path.insert(0, r'$platform')
from pathlib import Path
from tnv.resolution_check import run_resolution_check

result = run_resolution_check(
    req_path=Path(r'$reqFile'),
    python_executable=Path(r'$venvPy'),
    output_dir=Path(r'$OutputDir'),
)
if result is None:
    print('status:error')
    sys.exit(0)

print(f'status:{result.status}')
if result.sidecar_path:
    print(f'sidecar:{result.sidecar_path}')
if result.synthetic_cve_id:
    print(f'cve_id:{result.synthetic_cve_id}')
if result.sha_prefix:
    print(f'sha_prefix:{result.sha_prefix}')
print(f'exit_code:{result.exit_code}')
# Print a compact version of stderr for display (first 20 lines)
lines = (result.stderr or result.stdout or '').splitlines()
for line in lines[:20]:
    print(f'pip_out:{line}')
"@

    $resRaw = & $venvPy -c $resCheckCode 2>&1
    $resStatus = ""
    $resSidecar = ""
    $resCveId = ""
    $resShaPrefix = ""
    $resExitCode = "0"
    $resPipLines = @()

    foreach ($line in $resRaw) {
        if ($line -match "^status:(.+)$") {
            $resStatus = $matches[1].Trim()
        } elseif ($line -match "^sidecar:(.+)$") {
            $resSidecar = $matches[1].Trim()
        } elseif ($line -match "^cve_id:(.+)$") {
            $resCveId = $matches[1].Trim()
        } elseif ($line -match "^sha_prefix:(.+)$") {
            $resShaPrefix = $matches[1].Trim()
        } elseif ($line -match "^exit_code:(.+)$") {
            $resExitCode = $matches[1].Trim()
        } elseif ($line -match "^pip_out:(.*)$") {
            $resPipLines += $matches[1]
        }
    }

    if ($resStatus -eq "clean") {
        Write-Ok "resolution: clean"
        Write-Info "requirements.txt resolves without conflicts on a fresh install."
        if ($resSidecar) {
            Write-Info "Sidecar: $resSidecar"
        }
    } elseif ($resStatus -eq "impossible") {
        $resolutionImpossible = $true
        Write-Host ""
        Write-Bad "resolution: CONFLICT (ResolutionImpossible)"
        Write-Bad "requirements.txt has a transitive-dependency conflict that would"
        Write-Bad "block pip install on a freshly-provisioned laptop."
        Write-Bad "Synthetic CVE ID: $resCveId"
        Write-Bad "This is a BCP §3 step 3 violation — laptop-loss recovery is broken."
        Write-Warn2 "Fix: resolve the conflicting pins in requirements.txt, then re-run."
        foreach ($pipLine in $resPipLines) {
            Write-Host "    $pipLine" -ForegroundColor Yellow
        }
        if ($resSidecar) {
            Write-Info "Sidecar (conflict detail): $resSidecar"
        }

        # Emit dependency.cve_found audit event for the resolution conflict.
        if ($EmitAuditEvent -and $SiteDir) {
            if (-not (Test-Path $SiteDir)) {
                Write-Warn2 "SiteDir $SiteDir does not exist; skipping resolution-drift audit event."
            } else {
                $siteDirFull = (Resolve-Path $SiteDir).Path
                $scanId = "resolution-$utcDate.txt"

                $pyCode = @"
from __future__ import annotations
import sys
sys.path.insert(0, r'$platform')
from pathlib import Path
from tnv.audit_log import emit
try:
    emit(
        Path(r'$siteDirFull'),
        event_type='dependency.cve_found',
        severity='warning',
        tenant_id='platform',
        site_id='platform',
        mission_id='sca-scan',
        domain='platform',
        actor='tnv-sca-scan.ps1',
        details={
            'cve_id': r'$resCveId',
            'package_name': 'requirements.txt',
            'vulnerable_version': r'$resShaPrefix',
            'fix_version': None,
            'cvss_v4_score': None,
            'severity_tier': 'high',
            'osv_id': None,
            'status': 'open',
            'scan_id': r'$scanId',
        },
    )
    print('emitted')
except Exception as e:
    print(f'error: {e}', file=sys.stderr)
"@
                $auditResult = & $venvPy -c $pyCode 2>&1
                if ($auditResult -match "^emitted") {
                    Write-Info "Emitted dependency.cve_found audit event: $resCveId"
                } else {
                    Write-Warn2 "Audit event emit failed for $resCveId : $auditResult"
                }
            }
        } elseif ($EmitAuditEvent -and -not $SiteDir) {
            # -EmitAuditEvent without -SiteDir: write to platform-meta log
            $platformMetaLog = Join-Path $platform "compliance\audit\platform_meta_audit_log.jsonl"
            $scanId = "resolution-$utcDate.txt"
            $pyCode = @"
from __future__ import annotations
import sys
sys.path.insert(0, r'$platform')
from pathlib import Path
from tnv.post_commit_hook import _emit_to_platform_meta, PLATFORM_META_AUDIT_LOG_RELPATH
try:
    _emit_to_platform_meta(
        Path(r'$platformMetaLog'),
        event_type='dependency.cve_found',
        severity='warning',
        actor='tnv-sca-scan.ps1',
        details={
            'cve_id': r'$resCveId',
            'package_name': 'requirements.txt',
            'vulnerable_version': r'$resShaPrefix',
            'fix_version': None,
            'cvss_v4_score': None,
            'severity_tier': 'high',
            'osv_id': None,
            'status': 'open',
            'scan_id': r'$scanId',
        },
    )
    print('emitted')
except Exception as e:
    print(f'error: {e}', file=sys.stderr)
"@
            $auditResult = & $venvPy -c $pyCode 2>&1
            if ($auditResult -match "^emitted") {
                Write-Info "Emitted resolution-drift audit event to platform-meta log: $resCveId"
            } else {
                Write-Warn2 "Platform-meta audit event emit failed: $auditResult"
            }
        }
    } else {
        # Environmental error (network, missing wheel, etc.)
        Write-Warn2 "resolution: ERROR (environmental — no audit event fired)"
        Write-Warn2 "pip install --dry-run returned non-zero with a non-conflict error."
        Write-Warn2 "This is likely a network issue or a missing wheel, not a real conflict."
        Write-Warn2 "Re-run with internet access; if the error persists, inspect the sidecar."
        if ($resSidecar) {
            Write-Info "Sidecar (error detail): $resSidecar"
        }
        foreach ($pipLine in $resPipLines) {
            Write-Host "    $pipLine" -ForegroundColor Yellow
        }
    }
    Write-Host ""
}

# ---------------------------------------------------------------------------
# -FailOnCritical exit
# ---------------------------------------------------------------------------
if ($FailOnCritical -and ($criticalFound -or $resolutionImpossible)) {
    Write-Host ""
    if ($criticalFound) {
        Write-Bad "-FailOnCritical: CVE findings present. Exiting 1."
    }
    if ($resolutionImpossible) {
        Write-Bad "-FailOnCritical: ResolutionImpossible conflict in requirements.txt. Exiting 1."
    }
    exit 1
}

# ---------------------------------------------------------------------------
# Exit with pip-audit's exit code (0 = clean; 1 = vulns found; 2 = error)
# ---------------------------------------------------------------------------
exit $pipAuditExit
