<#
.SYNOPSIS
  Install desktop shortcuts to the TerranovaDrones platform launchers.
.DESCRIPTION
  Creates Windows .lnk shortcuts on the current user's desktop pointing
  at:
    - bin/tnv-customer-demo.ps1 — sales-demo Streamlit app
    - bin/tnv-review.ps1        — operator detection review UI

  Each shortcut launches PowerShell with the script + sets working
  directory to the platform root. Re-run safely overwrites existing
  shortcuts with the same name.
.EXAMPLE
  .\scripts\install_desktop_shortcuts.ps1
#>
[CmdletBinding()]
param(
    [switch]$DemoOnly,
    [switch]$ReviewOnly
)
$ErrorActionPreference = "Stop"

function Write-Sec($msg) { Write-Host ""; Write-Host "=== $msg ===" -ForegroundColor Cyan }
function Write-Ok($msg)  { Write-Host "  [OK] $msg" -ForegroundColor Green }
function Write-Bad($m)   { Write-Host "  [FAIL] $m" -ForegroundColor Red }

# Resolve repo root — walk up from this script until tnv\__init__.py is found.
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
$dir = $scriptDir
while ($dir -and -not (Test-Path (Join-Path $dir "tnv\__init__.py"))) {
    $parent = Split-Path -Parent $dir
    if ($parent -eq $dir) { Write-Bad "Could not locate platform root"; exit 1 }
    $dir = $parent
}
$repoRoot = $dir

$desktop = [Environment]::GetFolderPath("Desktop")
if (-not (Test-Path $desktop)) {
    Write-Bad "Desktop folder not found: $desktop"
    exit 1
}

$shell = New-Object -ComObject WScript.Shell

function New-PlatformShortcut($name, $launcherRelPath, $description) {
    $launcherFull = Join-Path $repoRoot $launcherRelPath
    if (-not (Test-Path $launcherFull)) {
        Write-Bad "Launcher missing: $launcherFull"
        return
    }
    $lnkPath = Join-Path $desktop "$name.lnk"
    if (Test-Path $lnkPath) {
        Write-Host "  Overwriting existing: $name.lnk" -ForegroundColor Yellow
    }
    $sc = $shell.CreateShortcut($lnkPath)
    $sc.TargetPath = "powershell.exe"
    $sc.Arguments = "-NoExit -ExecutionPolicy Bypass -File `"$launcherFull`""
    $sc.WorkingDirectory = $repoRoot
    $sc.Description = $description
    $sc.IconLocation = "powershell.exe,0"
    $sc.WindowStyle = 1  # Normal window
    $sc.Save()
    Write-Ok "Created: $lnkPath"
}

Write-Sec "TerranovaDrones - installing desktop shortcuts"
Write-Ok "Platform root: $repoRoot"
Write-Ok "Desktop: $desktop"

$installDemo   = (-not $ReviewOnly) -or $DemoOnly
$installReview = (-not $DemoOnly) -or $ReviewOnly

if ($installDemo) {
    $demoDesc = 'TerranovaDrones customer demo - Streamlit; synthetic data; for sales prospect calls'
    New-PlatformShortcut "TerranovaDrones Customer Demo" "bin\tnv-customer-demo.ps1" $demoDesc
}

if ($installReview) {
    $reviewDesc = 'TerranovaDrones operator review - Streamlit; reads sites analysis JSON'
    New-PlatformShortcut "TerranovaDrones Review" "bin\tnv-review.ps1" $reviewDesc
}

Write-Sec "Done"
Write-Host "Shortcuts installed. Double-click on your desktop to launch." -ForegroundColor Green
Write-Host ""
Write-Host "Re-run options:" -ForegroundColor Gray
Write-Host "  .\scripts\install_desktop_shortcuts.ps1            # both shortcuts" -ForegroundColor Gray
Write-Host "  .\scripts\install_desktop_shortcuts.ps1 -DemoOnly  # demo only" -ForegroundColor Gray
Write-Host "  .\scripts\install_desktop_shortcuts.ps1 -ReviewOnly # review only" -ForegroundColor Gray
