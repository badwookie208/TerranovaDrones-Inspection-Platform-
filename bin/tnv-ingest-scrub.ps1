<#
.SYNOPSIS
  Strip EXIF deny-list fields from raw JPEG frames before platform extraction.
.DESCRIPTION
  Runs tnv.ingest_scrub over a directory of source JPEGs, writing scrubbed
  copies to a separate output directory. Source files are NEVER modified.

  Deny-listed EXIF tags stripped:
    Author, Copyright, Artist, OwnerName, CameraOwnerName, BodySerialNumber,
    MakerNote.
  IPTC Byline / Credit / Contact and XMP dc:creator / dc:rights are also
  dropped at the Pillow save-time layer (best-effort).

  GPS tags, DateTimeOriginal, Make, and Model are explicitly preserved.

  One audit event (ingest.exif_scrubbed) is emitted per file to
  <SiteDir>/analysis/audit_log.jsonl.

.PARAMETER SourceDir
  Directory of source JPEG files (e.g. raw\flight-photos or an SD card path).
.PARAMETER OutputDir
  Directory where scrubbed copies are written. Created if absent.
.PARAMETER SiteDir
  Platform site directory (contains analysis/ and site.toml). Used for
  the audit log and tenant context.
.PARAMETER TenantId
  Tenant identifier (e.g. "acme-energy"). Required for audit log.
.PARAMETER SiteId
  Site identifier (e.g. "permian-block-7"). Required for audit log.
.PARAMETER MissionId
  Mission identifier (e.g. "mission-2026-05-20-001"). Required for audit log.
.PARAMETER Glob
  File glob pattern. Default: *.JPG. Use **/*.JPG for recursive walks.
.EXAMPLE
  .\bin\tnv-ingest-scrub.ps1 `
    -SourceDir sites\permian-demo-2026-05-22\raw\flight-photos `
    -OutputDir sites\permian-demo-2026-05-22\raw\flight-photos-scrubbed `
    -SiteDir  sites\permian-demo-2026-05-22 `
    -TenantId  acme-energy `
    -SiteId    permian-block-7 `
    -MissionId mission-2026-05-20-001
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory=$true)][string]$SourceDir,
  [Parameter(Mandatory=$true)][string]$OutputDir,
  [Parameter(Mandatory=$true)][string]$SiteDir,
  [Parameter(Mandatory=$true)][string]$TenantId,
  [Parameter(Mandatory=$true)][string]$SiteId,
  [Parameter(Mandatory=$true)][string]$MissionId,
  [Parameter(Mandatory=$false)][string]$Glob = "*.JPG"
)
$ErrorActionPreference = "Stop"

function Write-Sec($msg) { Write-Host ""; Write-Host "=== $msg ===" -ForegroundColor Cyan }
function Write-Ok($msg)  { Write-Host "  [OK] $msg" -ForegroundColor Green }
function Write-Bad($m)   { Write-Host "  [FAIL] $m" -ForegroundColor Red }

# Locate the venv python -- walk up from SiteDir to find the platform root.
$siteFull = (Resolve-Path $SiteDir).Path
$platform = $siteFull
while ($platform -and -not (Test-Path (Join-Path $platform "tnv\__init__.py"))) {
  $platform = Split-Path -Parent $platform
}
if (-not $platform) {
  Write-Bad "Could not find platform root from $SiteDir. Run from inside the repo."
  exit 1
}

$venvPy = Join-Path $platform "venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
  $venvPy = "C:\Users\badwo\.claude\thermo-venv\Scripts\python.exe"
}
if (-not (Test-Path $venvPy)) {
  Write-Bad "Python venv not found. Run install.ps1 first."
  exit 1
}

Write-Sec "EXIF deny-list scrub"
Write-Host "  Source  : $SourceDir"
Write-Host "  Output  : $OutputDir"
Write-Host "  Site    : $SiteDir"
Write-Host "  Tenant  : $TenantId"
Write-Host "  Site ID : $SiteId"
Write-Host "  Mission : $MissionId"
Write-Host "  Glob    : $Glob"
Write-Host ""

$env:PYTHONPATH = $platform
$env:PYTHONIOENCODING = "utf-8"

& $venvPy -m tnv.ingest_scrub `
  --source-dir $SourceDir `
  --output-dir $OutputDir `
  --site-dir   $SiteDir `
  --tenant-id  $TenantId `
  --site-id    $SiteId `
  --mission-id $MissionId `
  --glob       $Glob

$exitCode = $LASTEXITCODE
if ($exitCode -eq 0) {
  Write-Ok "Scrub complete. Scrubbed copies are in: $OutputDir"
  Write-Host "  Source files were NOT modified."
  Write-Host "  Audit events written to: $SiteDir\analysis\audit_log.jsonl"
} else {
  Write-Bad "Scrub failed (exit code $exitCode). Check output above for details."
  exit $exitCode
}
