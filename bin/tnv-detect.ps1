<#
.SYNOPSIS
  Run the solar thermal detection pipeline for a site directory.
.DESCRIPTION
  Loads site.toml [detect] config, extracts radiometric ortho tiles or R-JPEG
  frames, runs ML solar thermal inference, and writes:
    analysis/raw_anomalies.json         (consumed by tnv-analyze.ps1)
    analysis/solar_detections.json      (rich audit record)
    analysis/detect_summary.json        (publishability + quality flags)

  Mirrors the structure and style of tnv-methane.ps1.

.PARAMETER SitePath
  Path to the site folder (created by tnv-new-site.ps1). Must contain
  a site.toml with a [detect] section. E.g.
  C:\Terranova\Inspection-Platform\sites\acme-energy-bighorn-2-2026-05-15
.EXAMPLE
  .\bin\tnv-detect.ps1 -SitePath sites\acme-energy-bighorn-2-2026-05-15
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory=$true)][string]$SitePath
)
$ErrorActionPreference = "Stop"

function Write-Sec($msg) { Write-Host ""; Write-Host "=== $msg ===" -ForegroundColor Cyan }
function Write-Ok($msg)  { Write-Host "  [OK] $msg" -ForegroundColor Green }
function Write-Warn2($m) { Write-Host "  [!!] $m" -ForegroundColor Yellow }
function Write-Bad($m)   { Write-Host "  [FAIL] $m" -ForegroundColor Red }

# Locate the venv python -- walk up to find the platform root
$siteFull = (Resolve-Path $SitePath).Path
$platform = $siteFull
while ($platform -and -not (Test-Path (Join-Path $platform "tnv\__init__.py"))) {
  $platform = Split-Path -Parent $platform
}
if (-not $platform) {
  Write-Bad "Could not find platform root from $SitePath. Run from inside the repo."
  exit 1
}
$venvPy = Join-Path $platform "venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
  # Fallback to the shared thermo-venv that the agent uses
  $venvPy = "C:\Users\badwo\.claude\thermo-venv\Scripts\python.exe"
}
if (-not (Test-Path $venvPy)) {
  Write-Bad "Python venv not found. Run install.ps1 first."
  exit 1
}

if (-not (Test-Path $siteFull)) {
  Write-Bad "Site path not found: $siteFull"
  exit 1
}
if (-not (Test-Path (Join-Path $siteFull "site.toml"))) {
  Write-Bad "No site.toml in $siteFull. Is this a valid site folder?"
  exit 1
}

Write-Sec "Solar thermal detection pipeline"
Write-Host "  Site : $siteFull"
Write-Host "  Python: $venvPy"

$env:PYTHONPATH = $platform
$env:PYTHONIOENCODING = "utf-8"

$json = & $venvPy -m tnv.detect $siteFull
$exitCode = $LASTEXITCODE

if ($exitCode -ne 0) {
  Write-Bad "tnv.detect exited with code $exitCode"
  exit $exitCode
}

# Parse and display summary
try {
  $result = $json | ConvertFrom-Json
  Write-Host ""
  Write-Host "  Detections    : $($result.detection_count)"
  Write-Host "  Raw anomalies : $($result.raw_anomaly_count)"
  Write-Host "  Unpublishable : $($result.unpublishable)"
  Write-Host "  Raw anomalies JSON  : $($result.raw_anomalies_json)"
  Write-Host "  Solar detections JSON: $($result.solar_detections_json)"
  Write-Host "  Summary JSON  : $($result.summary_json)"
  Write-Host ""
  if ($result.unpublishable) {
    Write-Warn2 "Run marked UNPUBLISHABLE -- see analysis/detect_summary.json for reasons."
    Write-Warn2 "raw_anomalies.json is still written for internal pipeline use."
    Write-Warn2 "Do not send customer deliverables until tnv-analyze + tnv-report"
    Write-Warn2 "confirm the run is publishable via punchlist gating."
  } else {
    Write-Ok "Pipeline complete. Outputs are publishable."
  }
} catch {
  # JSON parse failed -- still a success exit, just print raw output
  Write-Host $json
  Write-Ok "Pipeline complete (could not parse summary JSON)."
}

exit 0
