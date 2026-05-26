<#
.SYNOPSIS
  Launch the detection review UI (Streamlit) for the TerranovaDrones platform.
.DESCRIPTION
  Resolves the platform root by walking up from the script's own directory
  until it finds tnv\__init__.py, then activates the project venv and runs:
      streamlit run frontend/app.py

  The review UI is read-only — it loads detection JSON from sites/*/analysis/
  and renders them in the browser. No write paths are exposed.

  Pre-requisites (in the project venv):
      pip install streamlit folium streamlit-folium

  To generate demo data for smoke-testing:
      python scripts/generate_review_demo_data.py
.EXAMPLE
  .\bin\tnv-review.ps1
#>
[CmdletBinding()]
param()
$ErrorActionPreference = "Stop"

function Write-Sec($msg) { Write-Host ""; Write-Host "=== $msg ===" -ForegroundColor Cyan }
function Write-Ok($msg)  { Write-Host "  [OK] $msg" -ForegroundColor Green }
function Write-Bad($m)   { Write-Host "  [FAIL] $m" -ForegroundColor Red }

# Locate the platform root — walk up from this script's directory until we
# find tnv\__init__.py (the canonical sentinel, mirrors tnv-substation.ps1).
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
$platform = $scriptDir
while ($platform -and -not (Test-Path (Join-Path $platform "tnv\__init__.py"))) {
  $platform = Split-Path -Parent $platform
}
if (-not $platform) {
  Write-Bad "Could not find platform root from $scriptDir. Run from inside the repo."
  exit 1
}

# Resolve Python interpreter — prefer repo-local venv if it exists, otherwise
# fall back to whatever `python` resolves to in the operator's PATH.
$venvPy = Join-Path $platform "venv\Scripts\python.exe"
if (Test-Path $venvPy) {
  $py = $venvPy
  $pySource = "venv"
} else {
  $py = "python"
  $pySource = "system PATH"
}

$appPath = Join-Path $platform "frontend\app.py"
if (-not (Test-Path $appPath)) {
  Write-Bad "Review app not found at $appPath. Is the repo layout correct?"
  exit 1
}

Write-Sec "TerranovaDrones - Detection Review UI"
Write-Host "  Platform: $platform"
Write-Host "  Python  : $py  ($pySource)"
Write-Host "  App     : $appPath"
Write-Host ""
Write-Ok "Starting Streamlit - open http://localhost:8501 in your browser."
Write-Host "  Press Ctrl+C to stop."
Write-Host ""

$env:PYTHONPATH = $platform
$env:PYTHONIOENCODING = "utf-8"

& $py -m streamlit run $appPath
exit $LASTEXITCODE
