# One-time (and repeatable) setup for THIS folder, wherever it lives. No admin rights, no global changes:
# creates .venv inside the folder, installs pinned packages from requirements.lock.txt, generates mcp-config.json.
# Never touches data/ (your learning records). Safe to re-run.
param(
    [string]$Python,            # optional: full path to python.exe (3.10+); default: py launcher, then python on PATH
    [switch]$RecreateVenv,      # delete and rebuild .venv (never data/)
    [switch]$SkipMcpConfig
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_common.ps1')
Set-Location -LiteralPath $Root
$env:PYTHONUTF8 = '1'
$env:PIP_DISABLE_PIP_VERSION_CHECK = '1'

if (Test-IsAdmin) { Write-Step 'Note: running elevated. Not needed; a normal user session is enough.' }

function Test-PythonOk([string]$exe, [string[]]$pre) {
    $r = Invoke-Capture $exe ($pre + @('-c', 'import sys; print(*sys.version_info[:3], sep=chr(46)); print(sys.executable)'))
    if ($r.Code -ne 0 -or -not $r.Text) { return $null }
    $lines = $r.Text -split "`r?`n"
    $ver = $null
    if (-not [version]::TryParse($lines[0], [ref]$ver)) { return $null }
    if ($ver -lt [version]'3.10') { return $null }
    return @{ Version = $lines[0]; Exe = $lines[1] }
}

$found = $null
if ($Python) {
    $found = Test-PythonOk $Python @()
    if (-not $found) { Fail "-Python '$Python' is not a working Python 3.10+." }
} else {
    $cands = @()
    if (Get-Command py -ErrorAction SilentlyContinue) { $cands += , @('py', @('-3')) }
    if (Get-Command python -ErrorAction SilentlyContinue) { $cands += , @('python', @()) }
    foreach ($c in $cands) { $found = Test-PythonOk $c[0] $c[1]; if ($found) { break } }
    if (-not $found) { Fail 'No Python 3.10+ found. Install it per-user from https://www.python.org/downloads/ (untick "for all users"; no admin needed), or pass -Python <path>. The Microsoft Store stub does not count.' }
}
Write-Step "Using Python $($found.Version) at $($found.Exe)"

# A venv that was copied/moved from another folder keeps working-looking paths but is broken: rebuild it.
$needBuild = $true
if ((Test-Path -LiteralPath $VenvPython) -and -not $RecreateVenv) {
    if (Test-VenvOwned) { $needBuild = $false }
    else { Write-Step '.venv does not belong to this folder (moved or copied?) - rebuilding it.'; $RecreateVenv = $true }
}
if ($needBuild) {
    if (Test-Path -LiteralPath $VenvDir) {
        # Only ever delete exactly <this folder>\.venv.
        if ((Resolve-Path -LiteralPath $VenvDir).Path -ine (Join-Path (Resolve-Path -LiteralPath $Root).Path '.venv')) { Fail 'Refusing to delete an unexpected .venv path.' }
        if (Get-ProjectProcesses) { Fail 'Study_Poc processes are running (server or MCP client). Stop them first.' }
        Remove-Item -LiteralPath $VenvDir -Recurse -Force
    }
    Write-Step 'Creating .venv'
    if ((Invoke-Native $found.Exe @('-m', 'venv', $VenvDir)) -ne 0) { Fail 'python -m venv failed.' }
}

Write-Step 'Installing pinned packages (requirements.lock.txt)'
if ((Invoke-Native $VenvPython @('-m', 'pip', 'install', '--no-input', '-r', (Join-Path $Root 'requirements.lock.txt'))) -ne 0) {
    Fail 'pip install failed (network needed for a fresh install). Your data/ was not touched.'
}
if ((Invoke-Native $VenvPython @('-m', 'pip', 'check')) -ne 0) { Fail 'pip check reported conflicts.' }
if ((Invoke-Native $VenvPython @('-X', 'utf8', '-c', 'import fastapi, uvicorn, fsrs, mcp, httpx; print(chr(105)+chr(109)+chr(112)+chr(111)+chr(107))')) -ne 0) { Fail 'Package import check failed.' }

if (-not $SkipMcpConfig) { & (Join-Path $Root 'make-mcp-config.ps1') }

# Baseline for update.ps1: which code files are "as installed". Only created once; never replaced here.
if (-not (Test-Path -LiteralPath $Manifest)) { Save-Manifest $Root; Write-Step 'Recorded install baseline (.install-manifest.json)' }

Write-Step "Setup complete (version $(Get-InstalledVersion)). Start with: .\start.ps1  (or start.cmd)"
