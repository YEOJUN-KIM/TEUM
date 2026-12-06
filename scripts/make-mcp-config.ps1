# Generates mcp-config.json for THIS folder (absolute paths are computed here, on this PC; the file is git-ignored
# and never committed). It only writes the file: it does not register anything with any MCP client.
param([switch]$Force)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_common.ps1')

$target = Join-Path $Root 'mcp-config.json'
$config = [ordered]@{ mcpServers = [ordered]@{ Study_Poc = [ordered]@{
    command = $VenvPython
    args    = @((Join-Path $AppDir 'server.py'), '--stdio')
} } }
$json = $config | ConvertTo-Json -Depth 5

if ((Test-Path -LiteralPath $target) -and ((Get-Content -LiteralPath $target -Raw).Trim() -ne $json.Trim())) {
    if (-not $Force) { Write-Step "mcp-config.json already exists and differs; kept as is (use -Force to replace; the old file is saved as .bak)."; exit 0 }
    Copy-Item -LiteralPath $target -Destination ($target + '.bak-' + (Get-Date -Format 'yyyyMMddTHHmmss')) -ErrorAction Stop
}
Write-Utf8NoBom $target $json
Write-Step "Wrote $target"
Write-Step "Copy its 'Study_Poc' entry into your MCP client's config yourself; nothing was registered."
