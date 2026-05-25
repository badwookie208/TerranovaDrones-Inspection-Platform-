<#
.SYNOPSIS
  Portfolio + per-customer status dashboard.
.DESCRIPTION
  Two modes:
    (no args)          : All-customer portfolio rollup. Show every customer,
                         sites delivered, overdue inspections, total $ loss
                         surfaced across the book of business.
    -CustomerSlug X    : Single-customer detail. Per-site table with last
                         inspection date, next-due date computed from cadence,
                         pipeline status, anomaly counts, $ loss/yr.

  Reads from customers/<slug>/customer.toml and sites/*/site.toml +
  sites/*/analysis/summary.json. No external services hit.
.PARAMETER CustomerSlug
  Folder name under customers/ to drill into. Omit for portfolio view.
.PARAMETER Out
  Optional path to write the output to a file (in addition to console).
  Useful for emailing weekly status to yourself / the team.
.EXAMPLE
  # Portfolio-wide overview
  .\bin\tnv-customer-status.ps1
.EXAMPLE
  # Single-customer detail
  .\bin\tnv-customer-status.ps1 -CustomerSlug acme-energy
.EXAMPLE
  # Save weekly status to a file
  .\bin\tnv-customer-status.ps1 -Out "weekly-status-$(Get-Date -Format yyyy-MM-dd).txt"
#>
[CmdletBinding()]
param(
  [string]$CustomerSlug,
  [string]$Out
)
$ErrorActionPreference = "Stop"

# Locate repo root
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot = Split-Path -Parent $scriptDir
if (-not (Test-Path (Join-Path $repoRoot "tnv\__init__.py"))) {
  Write-Error "Cannot find repo root from $scriptDir. Run from inside the platform repo."
  exit 1
}

# Locate the venv python
$venvPy = Join-Path $repoRoot "venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
  $venvPy = "C:\Users\badwo\.claude\thermo-venv\Scripts\python.exe"
}
if (-not (Test-Path $venvPy)) {
  Write-Error "Python venv not found. Run install.ps1 first."
  exit 1
}

$env:PYTHONPATH = $repoRoot
$env:PYTHONIOENCODING = "utf-8"

if ($CustomerSlug) {
  $output = & $venvPy -m tnv.dashboard $CustomerSlug
} else {
  $output = & $venvPy -m tnv.dashboard
}
$exitCode = $LASTEXITCODE

# Print to console
$output | ForEach-Object { Write-Host $_ }

# Optionally tee to file
if ($Out) {
  $utf8 = [System.Text.UTF8Encoding]::new($false)
  [System.IO.File]::WriteAllText($Out, ($output -join "`r`n"), $utf8)
  Write-Host ""
  Write-Host "Saved to: $Out" -ForegroundColor Cyan
}

exit $exitCode
