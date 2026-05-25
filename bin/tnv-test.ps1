<#
.SYNOPSIS
  Run the platform invariant test suite.
.DESCRIPTION
  Walks up from the script location to find the platform root (the directory
  containing tnv\__init__.py), locates the venv python, and runs pytest
  against the tests/ directory.

  Exit code mirrors pytest: 0 = all passed, non-zero = failures or errors.
.EXAMPLE
  .\bin\tnv-test.ps1
#>
[CmdletBinding()]
param()
$ErrorActionPreference = "Stop"

function Write-Sec($msg) { Write-Host ""; Write-Host "=== $msg ===" -ForegroundColor Cyan }
function Write-Ok($msg)  { Write-Host "  [OK] $msg" -ForegroundColor Green }
function Write-Bad($msg) { Write-Host "  [FAIL] $msg" -ForegroundColor Red }

# ---------------------------------------------------------------------------
# Locate platform root by walking up from $PSScriptRoot
# ---------------------------------------------------------------------------
$platform = $PSScriptRoot
while ($platform -and -not (Test-Path (Join-Path $platform "tnv\__init__.py"))) {
    $platform = Split-Path -Parent $platform
}
if (-not $platform) {
    Write-Bad "Could not find platform root from $PSScriptRoot. Run from inside the repo."
    exit 1
}

# ---------------------------------------------------------------------------
# Locate venv python — venv\Scripts\python.exe first (local install)
# ---------------------------------------------------------------------------
$venvPy = Join-Path $platform "venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
    Write-Bad "Python venv not found at $venvPy. Run install.ps1 first."
    exit 1
}

Write-Sec "Terranova platform invariant test suite"
Write-Host "  Platform root : $platform"
Write-Host "  Python        : $venvPy"
Write-Host ""

$env:PYTHONPATH = $platform
$env:PYTHONIOENCODING = "utf-8"

& $venvPy -m pytest tests/ -v --color=yes

exit $LASTEXITCODE
