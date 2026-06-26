<#
.SYNOPSIS
  Terranova Drones — PV Inspection Platform installer
.DESCRIPTION
  One-shot setup for a fresh Windows 10/11 laptop. Idempotent — safe to re-run.
  Sets up Python venv, installs pinned dependencies, configures report tooling,
  verifies the install with a smoke test.
.PARAMETER InstallRoot
  Where the platform lives. Default: C:\Users\<user>\TerranovaDrones-Inspection-Platform
.PARAMETER SkipDjiTerra
  Skip the DJI Terra install prompt (when re-running on a laptop that already has it).
.EXAMPLE
  .\install.ps1
.EXAMPLE
  .\install.ps1 -SkipDjiTerra
#>
[CmdletBinding()]
param(
  [string]$InstallRoot = (Join-Path $env:USERPROFILE "TerranovaDrones-Inspection-Platform"),
  [switch]$SkipDjiTerra
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"  # speeds up winget output

function Write-Section($msg) {
  Write-Host ""
  Write-Host "=== $msg ===" -ForegroundColor Cyan
}
function Write-Ok($msg)    { Write-Host "  [OK]   $msg" -ForegroundColor Green }
function Write-Skip($msg)  { Write-Host "  [skip] $msg" -ForegroundColor DarkGray }
function Write-Warn2($msg) { Write-Host "  [WARN] $msg" -ForegroundColor Yellow }
function Write-Fail($msg)  { Write-Host "  [FAIL] $msg" -ForegroundColor Red }

# 1. System checks
Write-Section "Step 1 / 9 — System checks"
$os = Get-CimInstance Win32_OperatingSystem
$ram = [math]::Round($os.TotalVisibleMemorySize / 1MB, 1)
$winVer = $os.Version
$freeGB = [math]::Round(((Get-PSDrive C).Free / 1GB), 0)
Write-Host "  OS: $($os.Caption) ($winVer)"
Write-Host "  RAM: $ram GB"
Write-Host "  Free on C: $freeGB GB"
if ($ram -lt 15) { Write-Warn2 "RAM < 16 GB — Terra reconstructions may be slow on large sites" }
if ($freeGB -lt 256) { Write-Warn2 "Free disk < 256 GB — typical utility-scale flight ~80 GB; plan accordingly" }
Write-Ok "System OK"

# 2. winget
Write-Section "Step 2 / 9 — winget package manager"
$winget = Get-Command winget -ErrorAction SilentlyContinue
if (-not $winget) {
  Write-Fail "winget not available. Install 'App Installer' from Microsoft Store, then re-run."
  exit 1
}
Write-Ok "winget present"

# 3. Python 3.13
Write-Section "Step 3 / 9 — Python 3.13"
$pythonOk = $false
$pyExe = $null
try {
  $cmd = Get-Command python -ErrorAction Stop
  $ver = & python --version 2>&1
  if ($ver -match "Python 3\.1[3-9]") { $pythonOk = $true; $pyExe = $cmd.Source; Write-Ok "Python present: $ver at $pyExe" }
} catch {}
if (-not $pythonOk) {
  Write-Host "  Installing Python 3.13 via winget..."
  winget install --id Python.Python.3.13 --silent --source winget --accept-package-agreements --accept-source-agreements --disable-interactivity | Out-Null
  $env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User")
  $cmd = Get-Command python -ErrorAction Stop
  $pyExe = $cmd.Source
  Write-Ok "Python installed: $pyExe"
}

# 4. Pandoc (markdown -> HTML for reports)
Write-Section "Step 4 / 9 — Pandoc"
$pandocOk = $false
try { $null = Get-Command pandoc -ErrorAction Stop; $pandocOk = $true; Write-Ok "Pandoc present" } catch {}
if (-not $pandocOk) {
  Write-Host "  Installing Pandoc via winget..."
  winget install --id JohnMacFarlane.Pandoc --silent --source winget --accept-package-agreements --accept-source-agreements --disable-interactivity | Out-Null
  $env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User")
  Write-Ok "Pandoc installed"
}

# 5. Microsoft Edge (HTML -> PDF). Ships with Windows 10/11, just verify.
Write-Section "Step 5 / 9 — Microsoft Edge (PDF renderer)"
$edge = "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
if (-not (Test-Path $edge)) { $edge = "C:\Program Files\Microsoft\Edge\Application\msedge.exe" }
if (Test-Path $edge) { Write-Ok "Edge present: $edge" } else { Write-Fail "Edge not found — required for PDF generation"; exit 1 }

# 6. Venv + Python dependencies
Write-Section "Step 6 / 9 — Python venv + dependencies"
$venvPath = Join-Path $InstallRoot "venv"
if (Test-Path $venvPath) {
  Write-Skip "venv already exists at $venvPath (re-run will reuse)"
} else {
  New-Item -ItemType Directory -Path $InstallRoot -Force | Out-Null
  & $pyExe -m venv $venvPath
  Write-Ok "venv created at $venvPath"
}
$venvPy = Join-Path $venvPath "Scripts\python.exe"
& $venvPy -m pip install --upgrade pip --quiet
$req = Join-Path $InstallRoot "requirements.txt"
if (Test-Path $req) {
  Write-Host "  Installing pinned requirements (this can take 3-5 min on first run)..."
  & $venvPy -m pip install -r $req --quiet
  Write-Ok "Requirements installed"
} else {
  Write-Warn2 "requirements.txt not found at $req — skipping pip install. Re-run after cloning the repo."
}

# 7. Smoke test
Write-Section "Step 7 / 9 — Smoke test"
$tnvPkg = Join-Path $InstallRoot "tnv"
if (Test-Path $tnvPkg) {
  $smokeScript = @"
import sys
sys.path.insert(0, r'$InstallRoot')
from tnv import validate
print('tnv package imported OK')
import numpy, pandas, rasterio, cv2, matplotlib, geopandas
print('All scientific libs imported OK')
print(f'  numpy={numpy.__version__}')
print(f'  pandas={pandas.__version__}')
print(f'  rasterio={rasterio.__version__}')
print(f'  opencv={cv2.__version__}')
print(f'  geopandas={geopandas.__version__}')
"@
  & $venvPy -c $smokeScript
  if ($LASTEXITCODE -eq 0) { Write-Ok "Smoke test passed" } else { Write-Fail "Smoke test failed"; exit 1 }
} else {
  Write-Warn2 "tnv package not yet at $tnvPkg — smoke test skipped"
}

# 8. Start Menu shortcut for the operator GUI
Write-Section "Step 8 / 9 — Operator GUI shortcut"
$launcher = Join-Path $InstallRoot "bin\launch_operator.pyw"
$pythonwExe = Join-Path $venvPath "Scripts\pythonw.exe"
$startMenuDir = Join-Path ([Environment]::GetFolderPath("Programs")) "Terranova Drones"
$shortcutPath = Join-Path $startMenuDir "Terranova Operator.lnk"
$iconPath = Join-Path $InstallRoot "assets\terranova.ico"
if ((Test-Path $launcher) -and (Test-Path $pythonwExe)) {
  if (-not (Test-Path $startMenuDir)) {
    New-Item -ItemType Directory -Path $startMenuDir -Force | Out-Null
  }
  $shell = New-Object -ComObject WScript.Shell
  $shortcut = $shell.CreateShortcut($shortcutPath)
  $shortcut.TargetPath = $pythonwExe
  $shortcut.Arguments = "`"$launcher`""
  $shortcut.WorkingDirectory = $InstallRoot
  $shortcut.WindowStyle = 1
  if (Test-Path $iconPath) { $shortcut.IconLocation = $iconPath }
  $shortcut.Description = "Terranova Drones — operator HMI"
  $shortcut.Save()
  Write-Ok "Start Menu shortcut created: $shortcutPath"
} else {
  Write-Warn2 "Launcher or pythonw not found yet — skipping shortcut. Re-run after cloning the repo + venv install."
}

# 9. Render field-reference.md as HTML so the operator can open it
# in their browser instead of seeing raw markdown in Notepad.
Write-Section "Step 9 / 10 — Field-reference cheat sheet"
$frPath = Join-Path $InstallRoot "docs\operator\field-reference.html"
& $venvPy -m tnv docs render-field-reference 2>&1 | ForEach-Object { Write-Host "  $_" }
if ($LASTEXITCODE -eq 0 -and (Test-Path $frPath)) {
  Write-Ok "Rendered $frPath"
} else {
  Write-Warn2 "Field-reference HTML render failed; the markdown source at docs\operator\field-reference.md is still usable."
  $frPath = Join-Path $InstallRoot "docs\operator\field-reference.md"
}

# 10. DJI Terra (manual — licensed install)
Write-Section "Step 10 / 10 — DJI Terra"
if ($SkipDjiTerra) {
  Write-Skip "DJI Terra install skipped (per -SkipDjiTerra)"
} else {
  $terraPaths = @("C:\Program Files\DJI\DJI Terra", "C:\Program Files (x86)\DJI\DJI Terra")
  $terraInstalled = $terraPaths | Where-Object { Test-Path $_ } | Select-Object -First 1
  if ($terraInstalled) {
    Write-Ok "DJI Terra detected at $terraInstalled"
  } else {
    Write-Warn2 "DJI Terra not installed."
    Write-Host "    Manual step: download from https://www.dji.com/downloads/products/dji-terra"
    Write-Host "    License activation is per-laptop and must be done in-app."
  }
}

Write-Host ""
Write-Host "================================================================" -ForegroundColor Green
Write-Host "  Terranova Drones Inspection Platform — install complete" -ForegroundColor Green
Write-Host "================================================================" -ForegroundColor Green
Write-Host "  Install root: $InstallRoot"
Write-Host "  Venv python : $venvPy"
Write-Host ""
Write-Host "  Next steps:"
Write-Host "    1. Launch 'Terranova Operator' from the Start Menu (the operator HMI)"
Write-Host "    2. Activate Terra license in-app (one-time per laptop)"
Write-Host "    3. Review the field-reference cheat sheet before your first flight:"
Write-Host "       $frPath"
Write-Host "       (double-click to open in your browser)"
Write-Host ""
