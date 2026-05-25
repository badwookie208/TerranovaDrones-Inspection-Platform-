<#
.SYNOPSIS
  Run the agriculture inspection pipeline for a site directory.
.DESCRIPTION
  Loads site.toml [agriculture] config, extracts raw multispectral /
  hyperspectral / RGB data, runs ML inference, and writes:
    analysis/agriculture_detections.json
    analysis/agriculture_summary.json
    deliverable/<id>-agriculture.xlsx/.geojson/.kml  (publishable runs)
    deliverable_unpublishable/                        (scaffold/quality-gated runs)

  Mirrors the structure and style of tnv-substation.ps1.

.PARAMETER SitePath
  Path to the site folder (created by tnv-new-site.ps1). Must contain
  a site.toml with an [agriculture] section. E.g.
  C:\Terranova\Inspection-Platform\sites\example-agriculture-2026-05-22
.EXAMPLE
  .\bin\tnv-agriculture.ps1 -SitePath sites\example-agriculture-2026-05-22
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
  Write-Error "Python venv not found at $venvPy. Run install.ps1 first to create the project venv."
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

Write-Sec "Agriculture inspection pipeline"
Write-Host "  Site  : $siteFull"
Write-Host "  Python: $venvPy"

$env:PYTHONPATH = $platform
$env:PYTHONIOENCODING = "utf-8"

$json = & $venvPy -m tnv.agriculture $siteFull
$exitCode = $LASTEXITCODE

if ($exitCode -ne 0) {
  Write-Bad "tnv.agriculture exited with code $exitCode"
  exit $exitCode
}

# Parse and display summary
try {
  $result = $json | ConvertFrom-Json
  Write-Host ""
  Write-Host "  Detections     : $($result.detection_count)"
  Write-Host "  Unpublishable  : $($result.unpublishable)"
  Write-Host "  Detections JSON: $($result.detections_json)"
  Write-Host "  Summary JSON   : $($result.summary_json)"
  Write-Host ""
  if ($result.exports) {
    Write-Host "  Exports:"
    $result.exports.PSObject.Properties | ForEach-Object {
      Write-Host "    $($_.Name): $($_.Value)"
    }
  }
  Write-Host ""
  if ($result.unpublishable) {
    Write-Warn2 "Run marked UNPUBLISHABLE -- outputs written to deliverable_unpublishable/"
    Write-Warn2 "Check README.txt in that folder for details. Do not send to customer."
  } else {
    Write-Ok "Pipeline complete. Outputs are publishable."
  }
} catch {
  # JSON parse failed -- still a success exit, just print raw output
  Write-Host $json
  Write-Ok "Pipeline complete (could not parse summary JSON)."
}

exit 0
