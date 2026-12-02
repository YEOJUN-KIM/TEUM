# Starts the local web UI + HTTP MCP endpoint (loopback only) from wherever this folder is.
param(
    [ValidateRange(1024, 65535)][int]$Port = 8765,
    [switch]$Stdio     # run the MCP stdio server instead (normally an MCP client launches this itself)
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_common.ps1')
Set-Location -LiteralPath $Root
$env:PYTHONUTF8 = '1'

if (-not (Test-Path -LiteralPath $VenvPython)) { Fail 'No .venv here. Run .\setup.ps1 first.' }
if (-not (Test-VenvOwned)) { Fail '.venv belongs to another folder (moved/copied). Run .\setup.ps1 to rebuild it.' }

if ($Stdio) { & $VenvPython (Join-Path $Root 'server.py') --stdio; exit $LASTEXITCODE }

if (Test-PortInUse $Port) { Fail "Port $Port is already in use (another server instance?). Close it or choose -Port <number>." }
$env:STUDY_PORT = "$Port"
Write-Step "http://127.0.0.1:$Port  (Ctrl+C to stop; data in $(Join-Path $Root 'data'))"
& $VenvPython (Join-Path $Root 'server.py')
exit $LASTEXITCODE
