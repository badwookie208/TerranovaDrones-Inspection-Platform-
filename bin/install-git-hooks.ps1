<#
.SYNOPSIS
  Install the TerranovaDrones post-commit git hook into the current repo's
  .git/hooks/ directory.

.DESCRIPTION
  Copies scripts/git_hooks/post-commit → .git/hooks/post-commit.

  The hook emits a change.merged audit event to
  compliance/audit/platform_meta_audit_log.jsonl after every git commit.

  If .git/hooks/post-commit already exists, the operator is prompted to
  choose between overwriting it or installing the template as
  .git/hooks/post-commit.tnv for manual merging.

.EXAMPLE
  # Standard install
  .\bin\install-git-hooks.ps1

.EXAMPLE
  # Force overwrite without prompting
  .\bin\install-git-hooks.ps1 -Force
#>
[CmdletBinding()]
param(
    [switch]$Force
)

$ErrorActionPreference = "Stop"

function Write-Sec($msg)  { Write-Host ""; Write-Host "=== $msg ===" -ForegroundColor Cyan }
function Write-Ok($msg)   { Write-Host "  [OK] $msg" -ForegroundColor Green }
function Write-Warn2($m)  { Write-Host "  [!!] $m" -ForegroundColor Yellow }
function Write-Bad($m)    { Write-Host "  [FAIL] $m" -ForegroundColor Red }
function Write-Info($m)   { Write-Host "  [--] $m" -ForegroundColor DarkGray }

# ---------------------------------------------------------------------------
# Locate platform root (walk up from $PSScriptRoot to find tnv\__init__.py)
# ---------------------------------------------------------------------------
$platform = $PSScriptRoot
while ($platform -and -not (Test-Path (Join-Path $platform "tnv\__init__.py"))) {
    $parent = Split-Path -Parent $platform
    if ($parent -eq $platform) {
        # Reached filesystem root without finding the platform marker.
        $platform = $null
        break
    }
    $platform = $parent
}
if (-not $platform) {
    Write-Bad "Could not find platform root from $PSScriptRoot."
    Write-Bad "Ensure tnv\__init__.py exists in the repo root."
    exit 1
}
Write-Info "Platform root: $platform"

# ---------------------------------------------------------------------------
# Locate .git/ directory (walk up from platform root)
# ---------------------------------------------------------------------------
$gitRoot = $platform
while ($gitRoot -and -not (Test-Path (Join-Path $gitRoot ".git"))) {
    $parent = Split-Path -Parent $gitRoot
    if ($parent -eq $gitRoot) {
        $gitRoot = $null
        break
    }
    $gitRoot = $parent
}
if (-not $gitRoot) {
    Write-Bad "Could not find a .git/ directory."
    Write-Bad "Run 'git init' first, or run this script from inside a git repository."
    exit 1
}
Write-Info "Git root: $gitRoot"

$hooksDir = Join-Path $gitRoot ".git\hooks"
New-Item -ItemType Directory -Path $hooksDir -Force | Out-Null

# ---------------------------------------------------------------------------
# Locate hook template
# ---------------------------------------------------------------------------
$templatePath = Join-Path $platform "scripts\git_hooks\post-commit"
if (-not (Test-Path $templatePath)) {
    Write-Bad "Hook template not found: $templatePath"
    Write-Bad "Ensure scripts\git_hooks\post-commit exists in the repository."
    exit 1
}
Write-Info "Hook template: $templatePath"

# ---------------------------------------------------------------------------
# Check for existing hook
# ---------------------------------------------------------------------------
$destPath = Join-Path $hooksDir "post-commit"
Write-Sec "Installing post-commit hook"

if ((Test-Path $destPath) -and -not $Force) {
    Write-Warn2 ".git/hooks/post-commit already exists."
    Write-Warn2 "Options:"
    Write-Warn2 "  O = Overwrite (replaces existing hook)"
    Write-Warn2 "  S = Save as .git/hooks/post-commit.tnv for manual merge"
    Write-Warn2 "  C = Cancel"

    $choice = Read-Host "Choose [O/S/C]"
    switch ($choice.Trim().ToUpper()) {
        "O" {
            Copy-Item -Path $templatePath -Destination $destPath -Force
            Write-Ok "Overwritten: $destPath"
        }
        "S" {
            $sidePath = Join-Path $hooksDir "post-commit.tnv"
            Copy-Item -Path $templatePath -Destination $sidePath -Force
            Write-Ok "Saved as: $sidePath"
            Write-Info "Manually merge the .tnv file into your existing post-commit hook."
        }
        default {
            Write-Info "Installation cancelled."
            exit 0
        }
    }
} else {
    Copy-Item -Path $templatePath -Destination $destPath -Force
    Write-Ok "Installed: $destPath"
}

# ---------------------------------------------------------------------------
# Verify install
# ---------------------------------------------------------------------------
if (-not (Test-Path $destPath)) {
    Write-Bad "Verification failed: $destPath does not exist after copy."
    exit 1
}
Write-Ok "Verified: $destPath exists."

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
Write-Sec "Done"
Write-Ok "Post-commit hook installed at:"
Write-Ok "  $destPath"
Write-Info ""
Write-Info "After every git commit, the hook will emit a change.merged audit event to:"
Write-Info "  $(Join-Path $platform 'compliance\audit\platform_meta_audit_log.jsonl')"
Write-Info ""
Write-Info "Manual fallback (if the hook is not installed or the commit was via a UI):"
Write-Info "  .\bin\tnv-emit-change.ps1"
