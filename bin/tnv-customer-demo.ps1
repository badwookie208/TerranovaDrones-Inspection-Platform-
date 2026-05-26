<#
.SYNOPSIS
  Launch the TerranovaDrones customer demo (Streamlit) for sales calls.
.DESCRIPTION
  Resolves the platform root by walking up from the script's own directory
  until it finds tnv\__init__.py, then runs:
      streamlit run frontend/customer_demo_app.py

  The demo walks a prospect through the platform's full inspection lifecycle
  on synthetic data. Real vendor SDK + customer authentication are scaffold-
  tier; the demo simulates them honestly.

  Per ADR-0031 §"Forward work": this is the synthetic-data demo subset of
  the future customer-facing review portal. Production-grade customer portal
  requires geo pipelines candidate-stage + real OIDC/SAML authentication.

  Pre-requisites (in the project venv):
      pip install streamlit folium streamlit-folium
.EXAMPLE
  .\bin\tnv-customer-demo.ps1
#>
[CmdletBinding()]
param()
$ErrorActionPreference = "Stop"

function Write-Sec($msg) { Write-Host ""; Write-Host "=== $msg ===" -ForegroundColor Cyan }
function Write-Ok($msg)  { Write-Host "  [OK] $msg" -ForegroundColor Green }
function Write-Bad($m)   { Write-Host "  [FAIL] $m" -ForegroundColor Red }

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
$dir = $scriptDir
while ($dir -and -not (Test-Path (Join-Path $dir "tnv\__init__.py"))) {
    $parent = Split-Path -Parent $dir
    if ($parent -eq $dir) { Write-Bad "Could not locate platform root"; exit 1 }
    $dir = $parent
}
$repoRoot = $dir
Write-Sec "TerranovaDrones Customer Demo"
Write-Ok "Platform root: $repoRoot"
Write-Ok "Streamlit app: frontend/customer_demo_app.py"
Write-Host ""
Write-Host "Synthetic data only. Vendor SDK + auth are scaffold-tier per ADR-0025-0031." -ForegroundColor Yellow
Write-Host ""

Set-Location $repoRoot
# Use `python -m streamlit` (not bare `streamlit`) so the launcher works
# even when <python>\Scripts\ isn't on the operator's PATH (common when
# Python was installed without the optional "Add Scripts to PATH" toggle).
python -m streamlit run frontend/customer_demo_app.py
