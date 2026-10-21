<#
.SYNOPSIS
  Scaffolds a new inspection site folder under sites/.
.DESCRIPTION
  Two modes:
    1. -CustomerSlug points to an existing customers/<slug>/ profile.
       Customer defaults (tariff, yield, PR, branding, contacts, delivery prefs)
       cascade into the site config automatically. The operator only fills
       site-specific values + acquisition conditions in the field.
    2. -CustomerName supplied alone (no -CustomerSlug) creates an ad-hoc site
       without a customer profile. Used for prospect demos or one-off pilots.
.PARAMETER CustomerSlug
  Folder name under customers/ to inherit defaults from. Optional but preferred.
.PARAMETER CustomerName
  Customer organization name. Required if -CustomerSlug not supplied; otherwise
  derived from the customer profile.
.PARAMETER SiteName
  Site name (e.g. "Permian-Block-3"). Required.
.PARAMETER CapacityMW
  Site DC capacity in MW. Required.
.PARAMETER FlightDate
  Date of flight, YYYY-MM-DD. Defaults to today.
.EXAMPLE
  # Preferred: cascade from a customer profile
  .\bin\tnv-new-site.ps1 -CustomerSlug "acme-energy" -SiteName "Permian-Block-3" -CapacityMW 75
.EXAMPLE
  # Ad-hoc demo / prospect site (no customer profile yet)
  .\bin\tnv-new-site.ps1 -CustomerName "Prospect Co" -SiteName "Demo Site" -CapacityMW 50
#>
[CmdletBinding()]
param(
  [string]$CustomerSlug,
  [string]$CustomerName,
  [Parameter(Mandatory=$true)][string]$SiteName,
  [Parameter(Mandatory=$true)][double]$CapacityMW,
  [string]$FlightDate = (Get-Date -Format "yyyy-MM-dd")
)
$ErrorActionPreference = "Stop"

# Deprecation banner (PR β of the operator-wizard site-arc, 2026-06-07;
# extended PR β of the operator-wizard substation-arc to mention the
# substation flow). This script still works under the coexist+deprecate
# posture; new operators should use the appropriate wizard subcommand
# which writes the [detect] / [substation] block + the canonical
# location_id + emits the operator.wizard_completed audit event.
Write-Warning "bin/tnv-new-site.ps1 is deprecated. Solar inspections: use ``tnv wizard site``. Substation inspections: use ``tnv wizard substation`` (writes the [substation] block + NERC CIP classification + per-modality dispatch). Both wizards write the audit-dashboard tenant-isolation gate field + the YoY location_id + emit the audit event. See docs/operator/site-bootstrap.md (solar) or docs/operator/substation-bootstrap.md (substation). This script will continue working but is no longer the recommended path."

# Find install root by walking up from this script's location
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$installRoot = Split-Path -Parent $scriptDir
if (-not (Test-Path (Join-Path $installRoot "tnv\__init__.py"))) {
  Write-Error "Cannot find install root from $scriptDir. Run from inside the platform repo."
  exit 1
}

# Resolve customer source — profile (preferred) or ad-hoc
$customerProfilePath = ""
$module_w_dc          = 0        # REQUIRED: no default (every MW and $ figure multiplies by it)
$specific_yield       = 1800
$tariff               = 0.05
$pr                   = 0.83
$customerLogoPath     = ""
$inspectionCadence    = ""

if ($CustomerSlug) {
  $customerProfilePath = Join-Path $installRoot "customers\$CustomerSlug\customer.toml"
  if (-not (Test-Path $customerProfilePath)) {
    Write-Error "Customer profile not found: $customerProfilePath`nRun 'bin\tnv-new-customer.ps1' first, or use -CustomerName for ad-hoc sites."
    exit 1
  }
  Write-Host "Inheriting defaults from customer profile: $customerProfilePath" -ForegroundColor Cyan

  # Parse the TOML's economic defaults via Python (more robust than regex)
  $venvPy = "C:\Users\badwo\.claude\thermo-venv\Scripts\python.exe"
  if (-not (Test-Path $venvPy)) { $venvPy = "python" }
  $env:PYTHONIOENCODING = "utf-8"
  $parsed = & $venvPy -c @"
import tomllib, json, sys
with open(r'$customerProfilePath','rb') as f: c=tomllib.load(f)
out = {
  'name': c.get('identity',{}).get('legal_name',''),
  'logo_path': c.get('branding',{}).get('logo_path',''),
  'module_w_dc': c.get('technical_defaults',{}).get('module_w_dc',0),
  'specific_yield': c.get('economics_defaults',{}).get('specific_yield_kwh_per_kw',1800),
  'tariff': c.get('economics_defaults',{}).get('tariff_usd_per_kwh',0.05),
  'pr': c.get('economics_defaults',{}).get('performance_ratio',0.83),
  'inspection_cadence': c.get('portfolio',{}).get('inspection_cadence',''),
}
print(json.dumps(out))
"@
  $cust = $parsed | ConvertFrom-Json
  if (-not $CustomerName) { $CustomerName = $cust.name }
  $module_w_dc       = $cust.module_w_dc
  $specific_yield    = $cust.specific_yield
  $tariff            = $cust.tariff
  $pr                = $cust.pr
  $inspectionCadence = $cust.inspection_cadence
  if ($cust.logo_path) {
    # Customer logo is relative to the customer folder; resolve to absolute
    $customerLogoPath = Join-Path $installRoot "customers\$CustomerSlug\$($cust.logo_path)"
  } else {
    # Fall back to logo.png in the customer folder if it exists
    $candidateLogo = Join-Path $installRoot "customers\$CustomerSlug\logo.png"
    if (Test-Path $candidateLogo) { $customerLogoPath = $candidateLogo }
  }
}

if (-not $CustomerName) {
  Write-Error "Either -CustomerSlug or -CustomerName must be supplied."
  exit 1
}

# Slug the site name + assemble short id
$siteSlug = ($SiteName -replace '[^a-zA-Z0-9-]', '-').ToLower() -replace '-+', '-' -replace '^-|-$', ''
if ($CustomerSlug) {
  $shortId = "$CustomerSlug-$siteSlug-$FlightDate"
} else {
  $shortId = "$siteSlug-$FlightDate"
}
$siteRoot = Join-Path $installRoot "sites\$shortId"

if (Test-Path $siteRoot) {
  Write-Warning "Site folder already exists at $siteRoot"
  $resp = Read-Host "Continue and overwrite scaffolding? (y/N)"
  if ($resp -ne 'y') { exit 1 }
}

$subdirs = @(
  "raw\flight-photos","terra-project","pix4d-project",
  "analysis","analysis\anomaly-tiles","deliverable","logs"
)
foreach ($d in $subdirs) {
  New-Item -ItemType Directory -Path (Join-Path $siteRoot $d) -Force | Out-Null
}

# Build the site.toml with customer-inherited defaults baked in as starting values
$logoLine = if ($customerLogoPath) { "logo_path = `"$($customerLogoPath -replace '\\','\\\\')`"" } else { 'logo_path = ""' }
# The nameplate has no default: a profile without it, or an ad-hoc site, stops here.
if ($module_w_dc -le 0) {
  Write-Error "Module nameplate (W DC) is required and has no default: set [technical_defaults].module_w_dc in the customer profile, or use tnv wizard site which asks for it. Every MW and $ figure multiplies by it."
  exit 1
}

$configContent = @"
# Site-specific configuration for $SiteName
# Customer profile: $(if ($CustomerSlug) { "customers/$CustomerSlug/" } else { "(ad-hoc, no profile)" })
# Inspection cadence: $inspectionCadence

[site]
name        = "$SiteName"
short_id    = "$shortId"
capacity_mw = $CapacityMW
location    = ""
crs_local   = ""

[customer]
slug      = "$CustomerSlug"
name      = "$CustomerName"
$logoLine

[flight]
date              = "$FlightDate"
pilot             = ""
pilot_credential  = ""
aircraft          = ""
altitude_m_agl    = 40
thermal_gsd_cm    = 4.7
overlap           = "80 / 80"
photogrammetry    = "DJI Terra (radiometric, Scene=Field)"

[loss_model]
# Inherited from customer profile; override here if this specific site has different economics.
module_w_dc                  = $module_w_dc
specific_yield_kwh_per_kw    = $specific_yield
tariff_usd_per_kwh           = $tariff
performance_ratio            = $pr

[acquisition]
# Filled in by field operator during/after flight per IEC TS 62446-3 ::6.2.
irradiance_w_per_m2     = 0
wind_avg_m_per_s        = 0
wind_gust_m_per_s       = 0
ambient_c_takeoff       = 0
ambient_c_landing       = 0
reflected_temp_c        = 0
notes                   = ""
"@

$utf8 = [System.Text.UTF8Encoding]::new($false)
[System.IO.File]::WriteAllText((Join-Path $siteRoot "site.toml"), $configContent, $utf8)

# Copy the PRE-FLIGHT-INTAKE.md template into the site folder
$preflightTemplate = Join-Path $installRoot "customers\_template\PRE-FLIGHT-INTAKE.md"
$preflightDest = Join-Path $siteRoot "PRE-FLIGHT-INTAKE.md"
if (Test-Path $preflightTemplate) {
  $preflightContent = [System.IO.File]::ReadAllText($preflightTemplate)
  $preflightContent = $preflightContent -replace '\{\{SITE_NAME\}\}', $SiteName
  $preflightContent = $preflightContent -replace '\{\{FLIGHT_DATE\}\}', $FlightDate
  $preflightContent = $preflightContent -replace '\{\{CUSTOMER_NAME\}\}', $CustomerName
  [System.IO.File]::WriteAllText($preflightDest, $preflightContent, $utf8)
}

# Site README
$readme = @"
# $SiteName Inspection -- $FlightDate

Customer: $CustomerName$(if ($CustomerSlug) { " (profile: customers/$CustomerSlug/)" })
Capacity: $CapacityMW MW DC
Short ID: $shortId

## Folders
| Path | Purpose |
| --- | --- |
| raw/flight-photos/ | Untouched _V and _T frames straight from SD card |
| terra-project/ | DJI Terra project files and outputs |
| pix4d-project/ | Pix4Dmapper project (only if customer requires) |
| analysis/ | Python pipeline outputs |
| deliverable/ | Final customer bundle (PDF + KML + GeoJSON + XLSX + raw GeoTIFFs) |
| logs/ | Audit log of each pipeline stage |

## Workflow
1. Print PRE-FLIGHT-INTAKE.md and bring to the field. Fill in before/during/after flight.
2. Drop SD-card photos into raw/flight-photos/ (or use tnv-ingest.ps1 to copy + audit).
3. Open Terra; output to terra-project/ with Radiometric Processing ON, Scene=Field.
4. tnv.validate against terra-project/map/result.tif (hard-fails non-radiometric output).
5. Transcribe filled-in PRE-FLIGHT-INTAKE.md values into site.toml [acquisition] + [flight].
6. tnv.analyze to produce analysis/anomalies.geojson.
7. tnv.report to produce deliverable/$shortId-inspection-report.pdf.
8. Deliver per the method in customers/$CustomerSlug/customer.toml [delivery].
"@
[System.IO.File]::WriteAllText((Join-Path $siteRoot "README.md"), $readme, $utf8)

Write-Host ""
Write-Host "Site scaffolded:" -ForegroundColor Green
Write-Host "  $siteRoot"
Write-Host ""
if ($CustomerSlug) {
  Write-Host "Inherited from customer profile:" -ForegroundColor Cyan
  Write-Host "  module_w_dc                 = $module_w_dc W"
  Write-Host "  specific_yield_kwh_per_kw   = $specific_yield"
  Write-Host "  tariff_usd_per_kwh          = $tariff"
  Write-Host "  performance_ratio           = $pr"
  if ($customerLogoPath) { Write-Host "  customer logo               = $customerLogoPath" }
}
Write-Host ""
Write-Host "Next:"
Write-Host "  1. Fill out PRE-FLIGHT-INTAKE.md before flying (printed copy to field)"
Write-Host "  2. After flight: transcribe values into site.toml"
Write-Host "  3. Drop photos: tnv-ingest.ps1 -SitePath $siteRoot -SdPath <SD-path>"
