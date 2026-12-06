# Retires the legacy flat-layout copies that the 2026-12-06 reorganization left in the project root so that
# a server started BEFORE the reorganization (which still imports/serves them) kept working. Run it ONCE, after you
# have stopped the old server and any MCP client that uses this folder and restarted with start.cmd.
#   scripts\finalize-layout.ps1 -DryRun    # list what would be moved
#   scripts\finalize-layout.ps1            # move them
# Nothing is deleted: items are MOVED to data\backups\legacy-root-layout-<timestamp>\ . Only items whose new
# counterpart (see docs\LAYOUT_MIGRATION.json) exists are moved. data\, .venv and mcp-config.json are never touched.
param([switch]$DryRun)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_common.ps1')
Set-Location -LiteralPath $Root

$running = @(Get-ProjectProcesses)
if ($running.Count) { Fail ('Study_Poc is still running (PID ' + (($running | ForEach-Object { $_.ProcessId }) -join ', ') + '). Stop the server and MCP clients first.') }
if (Test-PortInUse 8765) { Fail 'Port 8765 is in use; stop the old server first.' }
if (-not (Test-Path -LiteralPath (Join-Path $AppDir 'server.py'))) { Fail 'app\server.py is missing; nothing to finalize.' }

$map = Get-Content -LiteralPath (Join-Path $Root 'docs\LAYOUT_MIGRATION.json') -Raw | ConvertFrom-Json
$newOf = @{}
foreach ($r in $map.moved_or_edited) { if ($r.old -ne $r.new) { $top = ($r.old -split '/')[0]; if (-not $newOf.ContainsKey($top)) { $newOf[$top] = $r.new } } }
$items = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'legacy-root-items.txt') | Where-Object { $_ -and $_.Trim() }
$dest = Join-Path (Join-Path (Join-Path $Root 'data') 'backups') ('legacy-root-layout-' + (Get-Date -Format 'yyyyMMddTHHmmss'))
$oldRec = @{}
foreach ($r in $map.moved_or_edited) { $oldRec[$r.old] = $r }
$ledger = New-Object System.Collections.ArrayList
# Every file under a legacy item must be byte-identical to the baseline recorded in LAYOUT_MIGRATION.json AND have its new
# counterpart; otherwise the item is kept (it may hold local edits that exist nowhere else).
function Get-ItemFiles([string]$path) {
    if (Test-Path -LiteralPath $path -PathType Leaf) { return @(Get-Item -LiteralPath $path -Force) }
    @(Get-ChildItem -LiteralPath $path -File -Recurse -Force | Where-Object { $_.FullName -notmatch '[\\]__pycache__[\\]' -and $_.Extension -ne '.pyc' })
}
$moved = 0
foreach ($name in $items) {
    $src = Join-Path $Root $name
    if (-not (Test-Path -LiteralPath $src)) { continue }
    if (-not $newOf.ContainsKey($name) -or -not (Test-Path -LiteralPath (Join-Path $Root $newOf[$name]))) { Write-Step "kept (no new counterpart): $name"; continue }
    $files = Get-ItemFiles $src
    $bad = @(); $pre = @{}
    foreach ($f in $files) {
        $rel = $f.FullName.Substring($Root.Length + 1).Replace('\', '/')
        $rec = $oldRec[$rel]; $h = Get-Sha $f.FullName; $pre[$rel] = $h
        if (-not $rec -or $rec.old_sha256 -ne $h -or -not (Test-Path -LiteralPath (Join-Path $Root ($rec.new.Replace('/', '\'))) -PathType Leaf)) { $bad += $rel }
    }
    if ($bad.Count) { Write-Step ("kept (not identical to recorded baseline or no new counterpart): $name  e.g. " + ($bad | Select-Object -First 3) -join ', '); continue }
    if ($DryRun) { Write-Host "   would move $name -> $($newOf[$name])"; $moved++; continue }
    New-Item -ItemType Directory -Force -Path $dest | Out-Null
    Move-Item -LiteralPath $src -Destination (Join-Path $dest $name)
    foreach ($rel in $pre.Keys) {
        $d = Join-Path $dest ($rel.Replace('/', '\'))
        $ok = (Test-Path -LiteralPath $d) -and ((Get-Sha $d) -eq $pre[$rel])
        [void]$ledger.Add([pscustomobject]@{ file = $rel; sha256 = $pre[$rel]; backup_verified = $ok })
        if (-not $ok) { Fail "hash mismatch after move: $rel (moved copy is in $dest)" }
    }
    $moved++
}
$pyc = Join-Path $Root '__pycache__'
if ((Test-Path -LiteralPath $pyc) -and -not $DryRun) { New-Item -ItemType Directory -Force -Path $dest | Out-Null; Move-Item -LiteralPath $pyc -Destination (Join-Path $dest '__pycache__') }
if (-not $DryRun -and $ledger.Count) { Write-Utf8NoBom (Join-Path $dest 'moved-manifest.json') ($ledger | ConvertTo-Json -Depth 3); Write-Step "Verified $($ledger.Count) file hash(es); ledger: moved-manifest.json" }
if ($DryRun) { Write-Step "Dry run: $moved item(s) would be moved; nothing changed." } else { Write-Step "Moved $moved legacy item(s) to $dest" }
Write-Step 'If an MCP client still starts <project>\server.py (stdio), regenerate its entry: scripts\make-mcp-config.ps1 -Force, then copy the new Study_Poc entry into the client yourself.'
