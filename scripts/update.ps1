# Applies a NEW RELEASE (a folder or .zip of this project's code) to THIS installation. Local only: no network
# download of code, no Git. Code files are replaced; data/, .venv, mcp-config.json, logs are never touched.
#   update.cmd -Source D:\path\to\new\Study_Poc -DryRun     # show what would happen, change nothing
#   update.cmd -Source D:\path\to\Study_Poc-0.9.1.zip
param(
    [Parameter(Mandatory)][string]$Source,
    [switch]$DryRun,
    [switch]$Force,        # allow replacing locally edited code files (they are saved first) and equal/older versions
    [switch]$SkipDeps      # do not run pip install from the new requirements.lock.txt
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_common.ps1')
Set-Location -LiteralPath $Root
$env:PYTHONUTF8 = '1'
$env:PIP_DISABLE_PIP_VERSION_CHECK = '1'
$stamp = Get-Date -Format 'yyyyMMddTHHmmss'
$dataDir = Join-Path $Root 'data'
$dbPath = if ($env:STUDY_DB) { $env:STUDY_DB } else { Join-Path $dataDir 'study.sqlite3' }
$problems = New-Object System.Collections.ArrayList
$tmpExtract = $null

function Is-Inside([string]$child, [string]$parent) {
    $c = [IO.Path]::GetFullPath($child).TrimEnd('\') + '\'; $p = [IO.Path]::GetFullPath($parent).TrimEnd('\') + '\'
    return $c.StartsWith($p, [StringComparison]::OrdinalIgnoreCase)
}

try {
    if (-not (Test-Path -LiteralPath $VenvPython)) { Fail 'No .venv here. Run setup.cmd first.' }
    if (-not (Test-Path -LiteralPath $Source)) { Fail "Source not found: $Source" }
    $src = (Resolve-Path -LiteralPath $Source).Path

    # --- 1. Source: folder or zip (zip entries must stay inside the extraction folder) -------------------------
    if (Test-Path -LiteralPath $src -PathType Leaf) {
        if ($src -notmatch '\.zip$') { Fail 'Source must be a folder or a .zip file.' }
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $tmpExtract = Join-Path ([IO.Path]::GetTempPath()) ('study-update-' + [guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $tmpExtract | Out-Null
        $zip = [IO.Compression.ZipFile]::OpenRead($src)
        try {
            $total = 0
            foreach ($e in $zip.Entries) {
                $dest = [IO.Path]::GetFullPath((Join-Path $tmpExtract $e.FullName))
                if (-not (Is-Inside $dest $tmpExtract)) { Fail "Unsafe path in zip: $($e.FullName)" }
                $total += $e.Length
                if ($total -gt 200MB) { Fail 'Zip is unreasonably large (>200MB uncompressed).' }
                if ($e.FullName.EndsWith('/')) { New-Item -ItemType Directory -Force -Path $dest | Out-Null; continue }
                New-Item -ItemType Directory -Force -Path (Split-Path $dest) | Out-Null
                [IO.Compression.ZipFileExtensions]::ExtractToFile($e, $dest, $false)
            }
        } finally { $zip.Dispose() }
        $src = $tmpExtract
        $top = @(Get-ChildItem -LiteralPath $src -Force)
        if ($top.Count -eq 1 -and $top[0].PSIsContainer) { $src = $top[0].FullName }
    }
    if ((Is-Inside $src $Root) -or (Is-Inside $Root $src)) { Fail 'Source must be a separate folder, not this install or a folder containing/inside it.' }
    foreach ($need in 'app\server.py', 'app\store.py', 'requirements.lock.txt', 'VERSION', 'tools\dbtool.py', 'scripts\update.ps1', 'scripts\setup.ps1') {
        if (-not (Test-Path -LiteralPath (Join-Path $src $need))) { Fail "Source is not a valid release (missing $need)." }
    }

    # --- 2. Version rule ---------------------------------------------------------------------------------------
    $newVer = [version](Get-Content -LiteralPath (Join-Path $src 'VERSION') -Raw).Trim()
    $curVer = [version](Get-InstalledVersion)
    Write-Step "Installed version $curVer -> release $newVer"
    if ($newVer -lt $curVer -and -not $Force) { [void]$problems.Add("Release $newVer is OLDER than installed $curVer (downgrade). Use -Force only if you really mean it.") }
    if ($newVer -eq $curVer -and -not $Force) { [void]$problems.Add("Release $newVer equals the installed version; nothing to update (-Force to re-apply).") }

    # --- 3. Nothing may be running from this folder ------------------------------------------------------------
    $running = @(Get-ProjectProcesses)
    if ($running.Count) { [void]$problems.Add('Study_Poc is running (PID ' + (($running | ForEach-Object { $_.ProcessId }) -join ', ') + '). Stop the server and MCP clients that use this folder first.') }
    if (Test-PortInUse 8765) { [void]$problems.Add('Port 8765 is in use; a Study_Poc server may be running.') }

    # --- 4. Unsafe overwrite check: locally edited code files -------------------------------------------------
    $rel = @(Get-ReleaseFiles $src)
    $base = @{}
    if (Test-Path -LiteralPath $Manifest) { $m = Get-Content -LiteralPath $Manifest -Raw | ConvertFrom-Json; foreach ($p in $m.files.PSObject.Properties) { $base[$p.Name] = $p.Value } }
    else { [void]$problems.Add('No install baseline (.install-manifest.json). Run setup.cmd once to record the current files as baseline, then retry. (-Force skips this and saves every replaced file.)') }
    $plan = @(); $modified = @()
    foreach ($f in $rel) {
        $dst = Join-Path $Root $f.Rel
        $newHash = Get-Sha $f.Full
        if (-not (Test-Path -LiteralPath $dst)) { $plan += [pscustomobject]@{ Rel = $f.Rel; Action = 'add'; Full = $f.Full }; continue }
        $cur = Get-Sha $dst
        if ($cur -eq $newHash) { continue }
        $isLocal = if ($base.ContainsKey($f.Rel)) { $cur -ne $base[$f.Rel] } else { $true }
        if ($isLocal) { $modified += $f.Rel }
        $plan += [pscustomobject]@{ Rel = $f.Rel; Action = $(if ($isLocal) { 'replace (LOCALLY MODIFIED)' } else { 'replace' }); Full = $f.Full }
    }
    if ($modified.Count -and $base.Count -and -not $Force) { [void]$problems.Add('Locally modified files would be overwritten: ' + ($modified -join ', ') + '. Review them, or use -Force (copies are saved first).') }

    # --- 5. DB state ----------------------------------------------------------------------------------------
    $dbBefore = $null
    if (Test-Path -LiteralPath $dbPath) {
        $r = Invoke-Capture $VenvPython @('-I', '-X', 'utf8', (Join-Path $src 'tools\dbtool.py'), 'check', '--db', $dbPath)
        if ($r.Code -ne 0) { [void]$problems.Add("Database check failed before update: $($r.Text)") } else { $dbBefore = $r.Text }
    }

    Write-Step ("Plan: " + $plan.Count + ' file(s) to change; data/ and .venv untouched')
    $plan | ForEach-Object { Write-Host ("   {0,-28} {1}" -f $_.Action, $_.Rel) }
    if ($problems.Count) { Write-Host ''; $problems | ForEach-Object { Write-Host "[study] REFUSED: $_" -ForegroundColor Yellow }; Write-Step 'Nothing was changed.'; exit 1 }
    if ($DryRun) { Write-Step 'Dry run: nothing was changed.'; exit 0 }

    # --- 6. Backups (DB first, via SQLite backup API, verified; then code files that will be replaced) -------
    $backupDir = Join-Path $dataDir 'backups'
    $dbBackup = $null
    $bk = Invoke-Capture $VenvPython @('-I', '-X', 'utf8', (Join-Path $src 'tools\dbtool.py'), 'backup', '--db', $dbPath, '--dest', $backupDir)
    if ($bk.Code -ne 0) { Fail "Database backup failed or did not verify; aborting before any change. $($bk.Text)" }
    Write-Step "DB backup: $((($bk.Text | ConvertFrom-Json).backup))"
    $codeBackup = Join-Path $backupDir "code-pre-update-$stamp"
    foreach ($p in ($plan | Where-Object { $_.Action -ne 'add' })) {
        $b = Join-Path $codeBackup $p.Rel
        New-Item -ItemType Directory -Force -Path (Split-Path $b) | Out-Null
        Copy-Item -LiteralPath (Join-Path $Root $p.Rel) -Destination $b
    }

    # --- 7. Apply, migrate, verify; roll code back on failure --------------------------------------------------
    $applied = @(); $ok = $false
    try {
        foreach ($p in $plan) {
            $dst = Join-Path $Root $p.Rel
            New-Item -ItemType Directory -Force -Path (Split-Path $dst) | Out-Null
            Copy-Item -LiteralPath $p.Full -Destination $dst -Force
            $applied += $p
        }
        if (-not $SkipDeps) {
            if ((Invoke-Native $VenvPython @('-m', 'pip', 'install', '--no-input', '-r', (Join-Path $Root 'requirements.lock.txt'))) -ne 0) { throw 'pip install failed' }
            if ((Invoke-Native $VenvPython @('-m', 'pip', 'check')) -ne 0) { throw 'pip check failed' }
        }
        $mg = Invoke-Capture $VenvPython @('-I', '-X', 'utf8', (Join-Path $Root 'tools\dbtool.py'), 'migrate', '--db', $dbPath)
        if ($mg.Code -ne 0) { throw "migration/verification failed: $($mg.Text)" }
        $ok = $true
    } catch {
        Write-Host "[study] Update failed: $($_.Exception.Message). Rolling code back." -ForegroundColor Red
        foreach ($p in $applied) {
            $dst = Join-Path $Root $p.Rel; $b = Join-Path $codeBackup $p.Rel
            if ($p.Action -eq 'add') { Remove-Item -LiteralPath $dst -Force -ErrorAction SilentlyContinue } elseif (Test-Path -LiteralPath $b) { Copy-Item -LiteralPath $b -Destination $dst -Force }
        }
        Write-Host "[study] Code restored. Database backup (if any) is in $backupDir; the DB was not overwritten." -ForegroundColor Yellow
        exit 1
    }
    if ($ok) {
        Save-Manifest $Root
        Write-Step "Updated to $newVer. Data preserved. Backups: $backupDir"
        Write-Step 'Optional: run scripts\make-mcp-config.ps1 -Force only if the folder location changed (or to point an MCP client at app\server.py).'
    }
} finally {
    if ($tmpExtract -and (Test-Path -LiteralPath $tmpExtract)) { Remove-Item -LiteralPath $tmpExtract -Recurse -Force -ErrorAction SilentlyContinue }
}
