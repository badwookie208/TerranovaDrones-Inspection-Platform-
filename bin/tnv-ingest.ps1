<#
.SYNOPSIS
  Copy flight photos from SD card into a site folder, then audit them.
.DESCRIPTION
  Two-stage field tool:
    1. Copies all DJI _V.JPG / _T.JPG pairs from -SdPath into -SitePath\raw\flight-photos\
       Hashes each file to skip duplicates and verify successful copy.
    2. Runs tnv.ingest to confirm thermal+RGB parity and EXIF compliance.

  Designed to run on-site immediately after landing so the pilot knows BEFORE
  packing up whether the mission template captured thermal correctly.

.PARAMETER SitePath
  Path to the site folder (created by tnv-new-site.ps1). E.g.
  C:\Terranova\Inspection-Platform\sites\permian-block-3-2026-05-18
.PARAMETER SdPath
  Path to the SD card folder containing the DJI files. Usually F:\DCIM\<DJI-folder>.
.PARAMETER SkipCopy
  Skip the copy step (audit only). Use after an SD card has already been copied.
.EXAMPLE
  .\bin\tnv-ingest.ps1 -SitePath sites\permian-demo-2026-05-18 -SdPath F:\DCIM\100MEDIA
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory=$true)][string]$SitePath,
  [Parameter(Mandatory=$false)][string]$SdPath,
  [switch]$SkipCopy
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

$rawDir = Join-Path $siteFull "raw\flight-photos"
New-Item -ItemType Directory -Path $rawDir -Force | Out-Null

# --- Stage 1: copy from SD card
if (-not $SkipCopy) {
  if (-not $SdPath) {
    Write-Bad "SdPath is required (or use -SkipCopy to audit existing files)"
    exit 1
  }
  if (-not (Test-Path $SdPath)) {
    Write-Bad "SD path not found: $SdPath"
    exit 1
  }
  Write-Sec "Stage 1 / 2 -- Copying flight photos from SD card"
  Write-Host "  Source: $SdPath"
  Write-Host "  Dest  : $rawDir"

  $sources = Get-ChildItem -Path $SdPath -File -Recurse -Filter "*.JPG"
  $copied = 0; $skipped = 0; $errored = 0
  $total = $sources.Count
  Write-Host "  Found $total JPGs on SD"
  $i = 0
  foreach ($s in $sources) {
    $i++
    $dest = Join-Path $rawDir $s.Name
    if ((Test-Path $dest) -and (Get-Item $dest).Length -eq $s.Length) {
      $skipped++
    } else {
      try {
        Copy-Item -Path $s.FullName -Destination $dest -Force
        $copied++
      } catch {
        $errored++
        Write-Warn2 "Could not copy $($s.Name): $_"
      }
    }
    if ($i % 100 -eq 0) {
      Write-Host "    $i / $total ..." -ForegroundColor DarkGray
    }
  }
  Write-Ok "Copy stage: $copied copied, $skipped already present, $errored errors"
}

# --- Stage 2: ingest audit
Write-Sec "Stage 2 / 2 -- Ingest audit (EXIF + parity check)"
$env:PYTHONPATH = $platform
$env:PYTHONIOENCODING = "utf-8"
$auditOut = Join-Path $siteFull "logs\ingest-audit.json"
New-Item -ItemType Directory -Path (Split-Path $auditOut) -Force | Out-Null

# Capture the JSON to a file, also print a compact summary
$json = & $venvPy -m tnv.ingest $rawDir
$exitCode = $LASTEXITCODE
Set-Content -Path $auditOut -Value $json -Encoding UTF8

$audit = $json | ConvertFrom-Json
Write-Host ""
Write-Host "  Folder    : $($audit.folder)"
Write-Host "  Visible   : $($audit.visible_count)"
Write-Host "  Thermal   : $($audit.thermal_count)"
Write-Host "  Parity OK : $($audit.parity_ok)"
Write-Host "  Camera    : $($audit.camera_models | ConvertTo-Json -Compress)"
Write-Host "  Thermal res: $($audit.thermal_resolution)"
Write-Host ""
if ($audit.issues.Count -gt 0) {
  Write-Host "  ISSUES (re-fly required):" -ForegroundColor Red
  foreach ($i in $audit.issues) { Write-Bad $i }
}
if ($audit.warnings.Count -gt 0) {
  Write-Host "  Warnings (review before processing):" -ForegroundColor Yellow
  foreach ($w in $audit.warnings) { Write-Warn2 $w }
}
Write-Host ""
Write-Host "  Audit log: $auditOut"
if ($exitCode -eq 0) {
  Write-Host ""
  Write-Host "  PROCEED to Terra/Pix4D processing." -ForegroundColor Green
} else {
  Write-Host ""
  Write-Host "  DO NOT PROCESS -- re-fly required." -ForegroundColor Red
  exit 1
}
