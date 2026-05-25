<#
.SYNOPSIS
  Tail the structured audit log for a TerranovaDrones site.
.DESCRIPTION
  Walks up from the script location to find the platform root (the directory
  containing tnv\__init__.py), then tails <SiteDir>/analysis/audit_log.jsonl
  in real time.

  Each line is a self-contained JSON event. By default all events are shown.
  Use -EventType to filter to a specific dotted event name (e.g.
  pipeline.run_failed, review.state_changed).

  This tool is the operator's first-response surface during an active incident.
  It reconstructs the event timeline from the structured audit log without
  requiring SIEM access or log aggregation infrastructure.

  Registered event types (from tnv/audit_log.py::KNOWN_EVENT_TYPES):
    pipeline.run_started          pipeline.run_completed
    pipeline.run_failed           extraction.quality_gate_fired
    detection.emitted             publishability.gate_fired
    deliverable.written           review.state_changed
    nerc_cip.classification_change  data_classification.default_applied

  See compliance/audit_log_retention.md for retention policy and schema.
  See compliance/runbooks/incident_response.md §2.1 for incident workflow.
.PARAMETER SiteDir
  Path to the site directory (e.g. sites\my-site-2026-05-22). The script
  will look for analysis\audit_log.jsonl inside this directory. If omitted,
  the script lists qualifying site directories under sites\ and prompts.
.PARAMETER EventType
  Optional. When supplied, only lines whose event_type field matches this
  string exactly are printed. Case-sensitive. Example: pipeline.run_failed
.PARAMETER Tail
  Number of historical lines to show before entering follow mode.
  Default: 20. Pass 0 to start from the end of the file.
.EXAMPLE
  .\bin\tnv-audit-tail.ps1 -SiteDir sites\demo-review-2026-05-22
.EXAMPLE
  .\bin\tnv-audit-tail.ps1 -SiteDir sites\demo-review-2026-05-22 -EventType pipeline.run_failed
.EXAMPLE
  .\bin\tnv-audit-tail.ps1 -SiteDir sites\demo-review-2026-05-22 -EventType review.state_changed -Tail 50
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $false)]
    [string]$SiteDir = "",

    [Parameter(Mandatory = $false)]
    [string]$EventType = "",

    [Parameter(Mandatory = $false)]
    [int]$Tail = 20
)
$ErrorActionPreference = "Stop"

function Write-Sec($msg) { Write-Host ""; Write-Host "=== $msg ===" -ForegroundColor Cyan }
function Write-Ok($msg)  { Write-Host "  [OK] $msg" -ForegroundColor Green }
function Write-Bad($msg) { Write-Host "  [FAIL] $msg" -ForegroundColor Red }
function Write-Info($msg){ Write-Host "  $msg" -ForegroundColor Gray }

# ---------------------------------------------------------------------------
# Locate platform root by walking up from $PSScriptRoot
# ---------------------------------------------------------------------------
$platform = $PSScriptRoot
while ($platform -and -not (Test-Path (Join-Path $platform "tnv\__init__.py"))) {
    $platform = Split-Path -Parent $platform
}
if (-not $platform) {
    Write-Bad "Could not find platform root from $PSScriptRoot. Run from inside the repo."
    exit 1
}

# ---------------------------------------------------------------------------
# Resolve the site directory
# ---------------------------------------------------------------------------
if (-not $SiteDir) {
    # List qualifying site directories (those with analysis/audit_log.jsonl).
    $sitesRoot = Join-Path $platform "sites"
    if (-not (Test-Path $sitesRoot)) {
        Write-Bad "No sites/ directory found under $platform. Generate demo data first."
        exit 1
    }
    $candidates = Get-ChildItem -Path $sitesRoot -Directory |
        Where-Object { Test-Path (Join-Path $_.FullName "analysis\audit_log.jsonl") } |
        Sort-Object Name -Descending

    if (-not $candidates) {
        Write-Bad "No site directories with audit_log.jsonl found under $sitesRoot."
        Write-Info "Run a pipeline first to generate audit events."
        exit 1
    }

    Write-Sec "Available sites with audit logs"
    $idx = 0
    foreach ($c in $candidates) {
        Write-Host ("  [{0}] {1}" -f $idx, $c.Name)
        $idx++
    }
    Write-Host ""
    $choice = Read-Host "Enter site index (default 0)"
    if ($choice -eq "") { $choice = 0 }
    $SiteDir = $candidates[[int]$choice].FullName
}

# Resolve SiteDir — allow both relative (from platform root) and absolute paths.
if (-not [System.IO.Path]::IsPathRooted($SiteDir)) {
    $SiteDir = Join-Path $platform $SiteDir
}
if (-not (Test-Path $SiteDir)) {
    Write-Bad "Site directory not found: $SiteDir"
    exit 1
}

$auditLog = Join-Path $SiteDir "analysis\audit_log.jsonl"
if (-not (Test-Path $auditLog)) {
    Write-Bad "Audit log not found at $auditLog"
    Write-Info "Run a pipeline first to generate audit events in this site."
    exit 1
}

# ---------------------------------------------------------------------------
# Display header
# ---------------------------------------------------------------------------
Write-Sec "TerranovaDrones — Audit Log Tail"
Write-Host "  Platform  : $platform"
Write-Host "  Site      : $SiteDir"
Write-Host "  Log file  : $auditLog"
if ($EventType) {
    Write-Host "  Filter    : event_type = $EventType" -ForegroundColor Yellow
} else {
    Write-Host "  Filter    : (all events)"
}
Write-Host "  Tail      : $Tail historical lines"
Write-Host ""
Write-Ok "Following $auditLog  (Ctrl+C to stop)"
Write-Host ""

# ---------------------------------------------------------------------------
# Tail the JSONL file, optionally filtering by EventType
# ---------------------------------------------------------------------------
# Get-Content -Wait streams new lines as they are appended.
# We use -Tail N to show the last N historical lines first.
$getContentArgs = @{
    Path  = $auditLog
    Wait  = $true
    Tail  = $Tail
    Encoding = "UTF8"
}

Get-Content @getContentArgs | ForEach-Object {
    $line = $_
    if (-not $line.Trim()) { return }

    # Parse the JSON line for filtering and coloured display.
    try {
        $evt = $line | ConvertFrom-Json -ErrorAction Stop
    } catch {
        # Unparseable line — show raw in red.
        Write-Host "[MALFORMED] $line" -ForegroundColor Red
        return
    }

    # Apply EventType filter if set.
    if ($EventType -and $evt.event_type -ne $EventType) { return }

    # Choose display colour based on severity.
    $colour = switch ($evt.severity) {
        "critical" { "Red" }
        "error"    { "Red" }
        "warning"  { "Yellow" }
        "notice"   { "Cyan" }
        default    { "White" }
    }

    # Format a concise one-line summary.
    $ts = if ($evt.timestamp_utc) { $evt.timestamp_utc.Substring(0, 19) } else { "?" }
    $summary = "[{0}] {1,-38} sev={2,-8} actor={3}" -f `
        $ts,
        $evt.event_type,
        $evt.severity,
        $evt.actor

    Write-Host $summary -ForegroundColor $colour

    # For error/critical events, dump the details dict on a second line.
    if ($evt.severity -in @("error", "critical", "warning")) {
        if ($evt.details) {
            $detailStr = ($evt.details | ConvertTo-Json -Compress)
            Write-Host ("    details: {0}" -f $detailStr) -ForegroundColor DarkGray
        }
    }
}

exit 0
