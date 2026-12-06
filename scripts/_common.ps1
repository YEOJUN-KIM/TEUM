# Shared helpers for setup.ps1 / start.ps1 / update.ps1 / make-mcp-config.ps1. ASCII only (Windows PowerShell 5.1 safe).
# Dot-sourced; never run directly. This file lives in <project>\scripts; everything is relative to the project folder above it.
Set-StrictMode -Version 2.0

$script:Root = Split-Path -Parent $PSScriptRoot   # project folder (parent of scripts\)
$script:AppDir = Join-Path $script:Root 'app'
$script:VenvDir = Join-Path $script:Root '.venv'
$script:VenvPython = Join-Path $script:VenvDir 'Scripts\python.exe'
$script:Manifest = Join-Path $script:Root '.install-manifest.json'

function Write-Step([string]$m) { Write-Host "[study] $m" }
function Fail([string]$m) { Write-Host "[study] ERROR: $m" -ForegroundColor Red; exit 1 }

# Run a native command, return exit code; output goes to the console. Avoids PS 5.1 stderr->ErrorRecord noise.
function Invoke-Native([string]$exe, [string[]]$arguments) {
    $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    try { & $exe @arguments | Out-Host; return $LASTEXITCODE } finally { $ErrorActionPreference = $old }
}

# Run a native command and capture stdout as text (stderr discarded).
function Invoke-Capture([string]$exe, [string[]]$arguments) {
    $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    try { $out = & $exe @arguments 2>$null; return @{ Code = $LASTEXITCODE; Text = (($out | Out-String).Trim()) } }
    finally { $ErrorActionPreference = $old }
}

# True when .venv really belongs to this folder (a copied/moved venv keeps a stale prefix). The comparison happens
# inside Python so non-ASCII folder names never go through console code pages.
function Test-VenvOwned {
    if (-not (Test-Path -LiteralPath $script:VenvPython)) { return $false }
    $r = Invoke-Capture $script:VenvPython @('-c', 'import sys,os; n=lambda p: os.path.normcase(os.path.realpath(p)); print(int(n(sys.prefix)==n(sys.argv[1])))', $script:VenvDir)
    return ($r.Code -eq 0 -and $r.Text -eq '1')
}

function Test-PortInUse([int]$port) {
    $l = $null
    try {
        $l = New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Parse('127.0.0.1'), $port)
        $l.Start(); return $false
    } catch { return $true } finally { if ($l) { $l.Stop() } }
}

function Test-IsAdmin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    return (New-Object Security.Principal.WindowsPrincipal($id)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

# Code files that belong to a release (everything else - data, .venv, logs, screenshots, mcp-config.json - is local state).
function Get-ReleaseFiles([string]$base) {
    $base = (Resolve-Path -LiteralPath $base).Path.TrimEnd('\')
    $files = @()
    # Project root: launchers, docs entry point and dependency pins only.
    foreach ($f in Get-ChildItem -LiteralPath $base -File -Force) {
        if ($f.Name -match '\.(cmd|md)$' -or $f.Name -in 'requirements.txt', 'requirements.lock.txt', 'VERSION', '.gitignore') { $files += $f }
    }
    # Code and content folders (app\static and app\seeds are inside app).
    foreach ($d in 'app', 'tests', 'tools', 'scripts', 'docs') {
        $p = Join-Path $base $d
        if (Test-Path -LiteralPath $p) { $files += Get-ChildItem -LiteralPath $p -File -Recurse -Force | Where-Object { $_.FullName -notmatch '\\__pycache__\\' -and $_.Extension -ne '.pyc' } }
    }
    $files | ForEach-Object { [pscustomobject]@{ Rel = $_.FullName.Substring($base.Length + 1); Full = $_.FullName } }
}

function Get-Sha([string]$path) { (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant() }

function Write-Utf8NoBom([string]$path, [string]$text) {
    [System.IO.File]::WriteAllText($path, $text, (New-Object System.Text.UTF8Encoding($false)))
}

function Save-Manifest([string]$base) {
    $h = [ordered]@{}
    foreach ($f in (Get-ReleaseFiles $base | Sort-Object Rel)) { $h[$f.Rel] = Get-Sha $f.Full }
    $ver = if (Test-Path -LiteralPath (Join-Path $base 'VERSION')) { (Get-Content -LiteralPath (Join-Path $base 'VERSION') -Raw).Trim() } else { 'unknown' }
    Write-Utf8NoBom $script:Manifest ((@{ version = $ver; files = $h } | ConvertTo-Json -Depth 4))
}

function Get-InstalledVersion { $v = Join-Path $script:Root 'VERSION'; if (Test-Path -LiteralPath $v) { (Get-Content -LiteralPath $v -Raw).Trim() } else { '0.0.0' } }

# Python processes (any venv/folder) that currently run this project's code from this folder.
function Get-ProjectProcesses {
    $rootPrefix = $script:Root.TrimEnd('\') + '\'
    Get-CimInstance Win32_Process -Filter "Name like 'python%'" -ErrorAction SilentlyContinue |
        Where-Object { ($_.ExecutablePath -and $_.ExecutablePath.StartsWith($rootPrefix, [StringComparison]::OrdinalIgnoreCase)) -or
                       ($_.CommandLine -and $_.CommandLine.IndexOf($rootPrefix, [StringComparison]::OrdinalIgnoreCase) -ge 0) }
}
