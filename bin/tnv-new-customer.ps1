<#
.SYNOPSIS
  Scaffold a new customer profile from the template.
.DESCRIPTION
  Creates customers/<slug>/ pre-populated with customer.toml, the intake form,
  and a notes folder. Run this after the onboarding intake call so the structured
  config can be filled in from the form responses.
.PARAMETER CustomerName
  Customer organization name. Required.
.PARAMETER Slug
  URL/path-safe identifier. If omitted, derived from CustomerName.
.PARAMETER Force
  Overwrite an existing customer folder if it exists.
.EXAMPLE
  .\bin\tnv-new-customer.ps1 -CustomerName "Acme Energy Holdings"
.EXAMPLE
  .\bin\tnv-new-customer.ps1 -CustomerName "BlueRock Renewables" -Slug "bluerock"
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory=$true)][string]$CustomerName,
  [string]$Slug,
  [switch]$Force
)
$ErrorActionPreference = "Stop"

# Deprecation banner (PR β of the operator-wizard customer-arc, 2026-06-08).
# This script still works under the coexist+deprecate posture from Q1 of the
# arc memo; new operators should use `python -m tnv.wizard customer` which
# fills all 14 customer.toml blocks (PS1 fills 3 of ~50 fields) + writes an
# auto-generated transcript record + emits the operator.wizard_completed
# audit event. See docs/operator/customer-onboarding.md.
Write-Warning "bin/tnv-new-customer.ps1 is deprecated. Use ``python -m tnv.wizard customer`` instead - it fills all 14 customer.toml blocks (PS1 only fills 3 of ~50 fields), writes an auto-generated transcript record alongside customer.toml, and emits the operator.wizard_completed audit event. See docs/operator/customer-onboarding.md. This script will continue working but is no longer the recommended path."

# Locate repo root by walking up from this script
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot = Split-Path -Parent $scriptDir
if (-not (Test-Path (Join-Path $repoRoot "tnv\__init__.py"))) {
  Write-Error "Cannot find repo root from $scriptDir. Run from inside the platform repo."
  exit 1
}

# Derive slug if not supplied
if (-not $Slug) {
  $Slug = ($CustomerName -replace '[^a-zA-Z0-9-]', '-').ToLower() -replace '-+', '-' -replace '^-|-$', ''
}
if ($Slug -notmatch '^[a-z0-9-]+$') {
  Write-Error "Slug must be lowercase alphanumeric + dashes only. Got: '$Slug'"
  exit 1
}

$templateDir = Join-Path $repoRoot "customers\_template"
$customerDir = Join-Path $repoRoot "customers\$Slug"

if (Test-Path $customerDir) {
  if (-not $Force) {
    Write-Error "Customer folder already exists: $customerDir`nUse -Force to overwrite."
    exit 1
  }
  Write-Warning "Overwriting existing customer folder."
  Remove-Item $customerDir -Recurse -Force
}

if (-not (Test-Path $templateDir)) {
  Write-Error "Template not found at $templateDir. Repo may be incomplete."
  exit 1
}

# Copy template
Copy-Item -Path $templateDir -Destination $customerDir -Recurse
New-Item -ItemType Directory -Path (Join-Path $customerDir "notes") -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $customerDir "contracts") -Force | Out-Null

# Replace placeholder fields in customer.toml with the supplied values
$tomlPath = Join-Path $customerDir "customer.toml"
$utf8 = [System.Text.UTF8Encoding]::new($false)
$toml = [System.IO.File]::ReadAllText($tomlPath)
$today = Get-Date -Format "yyyy-MM-dd"
$toml = $toml -replace 'legal_name\s*=\s*""', "legal_name         = `"$CustomerName`""
$toml = $toml -replace 'slug\s*=\s*""',       "slug               = `"$Slug`""
$toml = $toml -replace 'date_onboarded\s*=\s*""', "date_onboarded     = `"$today`""
[System.IO.File]::WriteAllText($tomlPath, $toml, $utf8)

# Add a starter notes file
$notesFile = Join-Path $customerDir "notes\$today-onboarding.md"
$notesContent = @"
# $CustomerName -- Onboarding notes ($today)

## Who participated
- Terranova:
- Customer:

## Key takeaways
-

## Decisions made
-

## Open questions / follow-ups
-

## Next touchpoint
"@
[System.IO.File]::WriteAllText($notesFile, $notesContent, $utf8)

# .gitignore for the contracts folder (sensitive files should never be committed)
$gitignore = Join-Path $customerDir "contracts\.gitignore"
[System.IO.File]::WriteAllText($gitignore, "*`n!.gitignore`n", $utf8)

Write-Host ""
Write-Host "Customer profile scaffolded:" -ForegroundColor Green
Write-Host "  $customerDir"
Write-Host ""
Write-Host "Contents:"
Get-ChildItem $customerDir -Recurse -File | ForEach-Object {
  Write-Host "  $($_.FullName.Replace($customerDir,'').TrimStart('\'))"
}
Write-Host ""
Write-Host "Next steps:"
Write-Host "  1. Fill in CUSTOMER-INTAKE.md during the onboarding call"
Write-Host "  2. Transcribe structured fields into customer.toml"
Write-Host "  3. Drop the customer's logo at customers\$Slug\logo.png"
Write-Host "  4. For each of their sites:"
Write-Host "       .\bin\tnv-new-site.ps1 -CustomerSlug $Slug -SiteName ... -CapacityMW ..."
