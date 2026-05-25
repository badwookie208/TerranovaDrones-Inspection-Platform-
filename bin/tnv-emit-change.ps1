<#
.SYNOPSIS
  Manually emit a change.merged audit event for the most recent git commit.

.DESCRIPTION
  For operators who merge via a UI that does not trigger git hooks, or who
  are in a non-git environment and need to emit the event by hand.

  Invokes python -m tnv.post_commit_hook with the supplied arguments and
  writes the event to compliance/audit/platform_meta_audit_log.jsonl.

  The event is best-effort: if git is unavailable or the commit metadata
  cannot be read, the command exits 0 with a warning rather than failing.

.PARAMETER Rollback
  Set this flag when the change is reverting a prior commit.

.PARAMETER PriorSha
  The SHA of the commit being rolled back. Specify with -Rollback.

.PARAMETER RiskTier
  Override the inferred risk tier. One of:
    ROUTINE | STANDARD | HIGH_RISK | CRITICAL_EMERGENCY | PER_TENANT
  When omitted the tier is inferred from the changed files heuristic.

.PARAMETER AuditLog
  Override path for the platform-meta audit log.
  Default: <repo_root>\compliance\audit\platform_meta_audit_log.jsonl

.EXAMPLE
  # Standard emit after a normal merge
  .\bin\tnv-emit-change.ps1

.EXAMPLE
  # Rollback emit
  .\bin\tnv-emit-change.ps1 -Rollback -PriorSha abc1234

.EXAMPLE
  # Force high_risk tier (e.g. for a cross-domain refactor)
  .\bin\tnv-emit-change.ps1 -RiskTier HIGH_RISK

.EXAMPLE
  # Write to a custom audit log path (e.g. for testing)
  .\bin\tnv-emit-change.ps1 -AuditLog C:\tmp\test_meta.jsonl
#>
[CmdletBinding()]
param(
    [switch]$Rollback,
    [Parameter(Mandatory=$false)][string]$PriorSha = "",
    [Parameter(Mandatory=$false)]
    [ValidateSet("ROUTINE", "STANDARD", "HIGH_RISK", "CRITICAL_EMERGENCY", "PER_TENANT")]
    [string]$RiskTier = "",
    [Parameter(Mandatory=$false)][string]$AuditLog = ""
)

$ErrorActionPreference = "Stop"

function Write-Sec($msg)  { Write-Host ""; Write-Host "=== $msg ===" -ForegroundColor Cyan }
function Write-Ok($msg)   { Write-Host "  [OK] $msg" -ForegroundColor Green }
function Write-Warn2($m)  { Write-Host "  [!!] $m" -ForegroundColor Yellow }
function Write-Bad($m)    { Write-Host "  [FAIL] $m" -ForegroundColor Red }
function Write-Info($m)   { Write-Host "  [--] $m" -ForegroundColor DarkGray }

# ---------------------------------------------------------------------------
# Locate platform root
# ---------------------------------------------------------------------------
$platform = $PSScriptRoot
while ($platform -and -not (Test-Path (Join-Path $platform "tnv\__init__.py"))) {
    $parent = Split-Path -Parent $platform
    if ($parent -eq $platform) { $platform = $null; break }
    $platform = $parent
}
if (-not $platform) {
    Write-Bad "Could not find platform root from $PSScriptRoot."
    Write-Bad "Ensure tnv\__init__.py exists in the repo root."
    exit 1
}
Write-Info "Platform root: $platform"

# ---------------------------------------------------------------------------
# Locate venv Python
# ---------------------------------------------------------------------------
$venvPy = Join-Path $platform "venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
    # Fallback: shared thermo-venv (mirrors tnv-sca-scan.ps1 style)
    $venvPy = "C:\Users\badwo\.claude\thermo-venv\Scripts\python.exe"
}
if (-not (Test-Path $venvPy)) {
    # Last resort: PATH python
    $venvPy = "python"
}
Write-Info "Python: $venvPy"

# ---------------------------------------------------------------------------
# Build argument list
# ---------------------------------------------------------------------------
$pyArgs = @(
    "-m", "tnv.post_commit_hook",
    "--repo-root", $platform
)

if ($Rollback) {
    $pyArgs += "--rollback"
}
if ($PriorSha) {
    $pyArgs += @("--prior-sha", $PriorSha)
}
if ($RiskTier) {
    # CLI expects lowercase tier names.
    $pyArgs += @("--risk-tier", $RiskTier.ToLower())
}
if ($AuditLog) {
    $pyArgs += @("--audit-log", $AuditLog)
}

Write-Sec "Emitting change.merged audit event"
Write-Info "Args: $($pyArgs -join ' ')"

# ---------------------------------------------------------------------------
# Invoke
# ---------------------------------------------------------------------------
& $venvPy @pyArgs
$exitCode = $LASTEXITCODE

if ($exitCode -ne 0) {
    # The Python module always exits 0 on best-effort.  A non-zero exit here
    # means Python itself could not be launched (e.g. import error).
    Write-Warn2 "post_commit_hook exited $exitCode — check Python environment."
} else {
    Write-Ok "change.merged event emit completed."
    $logPath = if ($AuditLog) {
        $AuditLog
    } else {
        Join-Path $platform "compliance\audit\platform_meta_audit_log.jsonl"
    }
    Write-Info "Platform-meta audit log: $logPath"
}

# Always exit 0 — manual emit is best-effort.
exit 0
