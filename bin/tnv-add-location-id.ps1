<#
.SYNOPSIS
  Backfill ``[site].location_id`` into every site.toml under sites/.
.DESCRIPTION
  PR α of the YoY trend arc introduced an explicit ``[site]
  .location_id`` field for stable site identity across inspections
  (see docs/scoping/yoy-trend-arc-2026-06-05.md). Sites created
  before that PR have no location_id field; this script backfills
  one by deriving it from the existing ``[site].short_id`` (stripping
  a trailing -YYYY-MM-DD date suffix when present).

  Idempotent: sites that already have a non-empty
  ``[site].location_id`` are left unchanged. Operator runs once
  after pulling PR α; safe to re-run.

  The script edits site.toml files via a focused string-edit
  (preserves comments, ordering, formatting) rather than a TOML
  round-trip — protects hand-crafted operator annotations that
  ``tomli_w`` doesn't preserve.

  Same migration shape as the other one-off operator-side fix-up
  scripts in bin/ (mirrors bin/tnv-emit-change.ps1's posture).

.PARAMETER RepoRoot
  Optional; the platform root. Defaults to the directory containing
  tnv\__init__.py walking up from the script location.

.PARAMETER WhatIf
  Standard PowerShell -WhatIf — reports the migration plan without
  writing any files.

.EXAMPLE
  bin\tnv-add-location-id.ps1
  bin\tnv-add-location-id.ps1 -WhatIf
#>

[CmdletBinding(SupportsShouldProcess = $true)]
param (
    [string]$RepoRoot
)

# ---------------------------------------------------------------------------
# Locate the repo root if not provided.
# ---------------------------------------------------------------------------

if (-not $RepoRoot) {
    $here = $PSScriptRoot
    while ($here -and -not (Test-Path (Join-Path $here "tnv\__init__.py"))) {
        $parent = Split-Path $here -Parent
        if ($parent -eq $here) { break }
        $here = $parent
    }
    if (-not (Test-Path (Join-Path $here "tnv\__init__.py"))) {
        Write-Error "Could not locate the platform root (tnv\__init__.py)."
        exit 1
    }
    $RepoRoot = $here
}

$SitesDir = Join-Path $RepoRoot "sites"
if (-not (Test-Path $SitesDir)) {
    Write-Host "No sites/ directory at $RepoRoot - nothing to migrate."
    exit 0
}

# ---------------------------------------------------------------------------
# Derive location_id from short_id by stripping a trailing -YYYY-MM-DD.
# ---------------------------------------------------------------------------

function Get-LocationIdFromShortId {
    param ([string]$ShortId)
    if ($ShortId -match '^(?<base>.+)-(\d{4})-(\d{2})-(\d{2})$') {
        return $Matches['base']
    }
    return $ShortId
}

# ---------------------------------------------------------------------------
# Walk sites/.
# ---------------------------------------------------------------------------

$added       = 0
$alreadyHad  = 0
$skipped     = 0
$errors      = 0

Get-ChildItem $SitesDir -Directory | ForEach-Object {
    $siteDir  = $_.FullName
    $siteToml = Join-Path $siteDir "site.toml"
    if (-not (Test-Path $siteToml)) {
        Write-Verbose "$($_.Name) - no site.toml; skip."
        $skipped++
        return
    }

    $content = Get-Content $siteToml -Raw -Encoding UTF8

    # Already migrated? (Detect *non-empty* location_id; an explicit
    # empty string `location_id = ""` is still "needs migration.")
    if ($content -match '(?m)^\s*location_id\s*=\s*"[^"]+"\s*$') {
        Write-Verbose "$($_.Name) - already has location_id; skip."
        $alreadyHad++
        return
    }

    # Extract short_id.
    $shortIdMatch = [regex]::Match(
        $content,
        '(?m)^\s*short_id\s*=\s*"(?<v>[^"]+)"\s*$'
    )
    if (-not $shortIdMatch.Success) {
        Write-Warning "$($_.Name) - no [site].short_id found; skip."
        $errors++
        return
    }
    $shortId    = $shortIdMatch.Groups['v'].Value
    $locationId = Get-LocationIdFromShortId -ShortId $shortId

    # Insert location_id immediately after the short_id line so the
    # two stable identifiers sit together in the [site] block.
    $newContent = [regex]::Replace(
        $content,
        '(?m)^(?<lead>\s*short_id\s*=\s*"[^"]+"\s*)$',
        "`${lead}`r`nlocation_id = `"$locationId`""
    )

    if ($PSCmdlet.ShouldProcess(
            $siteToml,
            "Add [site].location_id = `"$locationId`""
        )) {
        Set-Content -Path $siteToml -Value $newContent -Encoding UTF8 -NoNewline
        Write-Host "  $($_.Name) <- location_id = `"$locationId`""
        $added++
    }
}

# ---------------------------------------------------------------------------
# Report.
# ---------------------------------------------------------------------------

Write-Host ""
Write-Host "Summary:"
Write-Host "  Added location_id     : $added"
Write-Host "  Already had it        : $alreadyHad"
Write-Host "  Skipped (no site.toml): $skipped"
if ($errors -gt 0) {
    Write-Host "  Errors                : $errors" -ForegroundColor Yellow
}
