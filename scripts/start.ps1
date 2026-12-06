# One-click launcher (called by the root start.cmd). Starts the local web UI + HTTP MCP endpoint (loopback only), waits until
# /api/health answers, then opens the default browser. ASCII only (PS 5.1); Korean texts live in start.messages.ko.txt.
#  - same project already serving on the port  -> opens the browser only (no second server)
#  - another program holds the port            -> clear error, nothing is killed
#  - concurrent launches                       -> serialized by a per-folder+port mutex; only the first opens the browser
#  - stop: Q or Ctrl+C in this console -> graceful (Ctrl+C event to the server we started); foreign processes are never touched
param(
    [ValidateRange(1024, 65535)][int]$Port = 8765,
    [switch]$Stdio,        # run the MCP stdio server instead (normally an MCP client launches this itself)
    [switch]$NoBrowser,    # do not open the browser
    [ValidateRange(5, 600)][int]$TimeoutSec = 60
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_common.ps1')
Set-Location -LiteralPath $Root
$env:PYTHONUTF8 = '1'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}

$Msg = @{}
$msgFile = Join-Path $PSScriptRoot 'start.messages.ko.txt'
if (Test-Path -LiteralPath $msgFile) {
    foreach ($line in [System.IO.File]::ReadAllLines($msgFile, [System.Text.Encoding]::UTF8)) {
        $i = $line.IndexOf('='); if ($i -gt 0) { $Msg[$line.Substring(0, $i)] = $line.Substring($i + 1) }
    }
}
function T([string]$key, [object[]]$a = @()) { $t = if ($Msg.ContainsKey($key)) { $Msg[$key] } else { $key }; return [string]::Format($t, $a) }
function Die([string]$key, [object[]]$a = @()) { Write-Host ('[study] ' + (T $key $a)) -ForegroundColor Red; exit 1 }
function Say([string]$key, [object[]]$a = @()) { Write-Host ('[study] ' + (T $key $a)) }

$ServerPy = Join-Path $AppDir 'server.py'
if (-not (Test-Path -LiteralPath $VenvPython)) { Die 'no_venv' }
if (-not (Test-VenvOwned)) { Die 'venv_foreign' }
if (-not (Test-Path -LiteralPath $ServerPy)) { Die 'no_app' }

if ($Stdio) { & $VenvPython $ServerPy --stdio; exit $LASTEXITCODE }

$Url = "http://127.0.0.1:$Port/"

function Get-PortOwnerPid([int]$p) {
    try {
        $c = Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction Stop | Select-Object -First 1
        if ($c) { return [int]$c.OwningProcess }
    } catch {}
    return 0
}
function Test-Health([int]$p) {
    try {
        $r = Invoke-WebRequest -Uri "http://127.0.0.1:$p/api/health" -UseBasicParsing -TimeoutSec 2
        $body = if ($r.Content -is [byte[]]) { [Text.Encoding]::UTF8.GetString($r.Content) } else { [string]$r.Content }
        return ($r.StatusCode -eq 200 -and $body -match '"ok"\s*:\s*true')
    } catch { return $false }
}
# A process "is ours" only when its command line runs THIS folder's app\server.py (full path), never by name alone.
function Test-OwnedServerProcess([int]$procId) {
    $pr = Get-CimInstance Win32_Process -Filter "ProcessId=$procId" -ErrorAction SilentlyContinue
    if (-not $pr -or -not $pr.CommandLine) { return $false }
    return ($pr.CommandLine.IndexOf($ServerPy, [StringComparison]::OrdinalIgnoreCase) -ge 0)
}
# Last resort, only for the server process tree this launcher itself started (venv python.exe re-spawns the real interpreter).
function Stop-OwnTree { if ($proc -and -not $proc.HasExited) { & taskkill.exe /T /F /PID $proc.Id 2>$null | Out-Null } }
function Open-Browser([string]$u) {
    if ($NoBrowser) { return }
    $log = $env:STUDY_LAUNCHER_OPENLOG    # test hook: record instead of opening a real browser
    if ($log) { Add-Content -LiteralPath $log -Value $u -Encoding ASCII; return }
    try { Start-Process -FilePath $u } catch { Write-Host "[study] $u" }
}

# --- serialize concurrent launches (per project folder + port) ---
$sha = [System.Security.Cryptography.SHA256]::Create()
$tag = -join ($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($Root.ToLowerInvariant())) | Select-Object -First 6 | ForEach-Object { $_.ToString('x2') })
$mutex = New-Object System.Threading.Mutex($false, "Local\StudyPocLauncher-$tag-$Port")
$contended = $false
$held = $false
$proc = $null
$ready = $false
try {
    try { $held = $mutex.WaitOne(0) } catch [System.Threading.AbandonedMutexException] { $held = $true }
    if (-not $held) {
        $contended = $true
        try { $held = $mutex.WaitOne(($TimeoutSec + 10) * 1000) } catch [System.Threading.AbandonedMutexException] { $held = $true }
        if (-not $held) { Die 'mutex_wait' }
    }

    $owner = Get-PortOwnerPid $Port
    if ($owner -eq 0 -and (Test-PortInUse $Port)) { Die 'port_unknown' @($Port) }
    if ($owner -ne 0) {
        if (Test-OwnedServerProcess $owner) {
            if (-not (Test-Health $Port)) { Die 'port_ours_bad' @($Port, $owner) }
            $pr = Get-CimInstance Win32_Process -Filter "ProcessId=$owner" -ErrorAction SilentlyContinue
            $fresh = ($pr -and $pr.CreationDate -and ((Get-Date) - $pr.CreationDate).TotalSeconds -lt 20)   # another launcher just started it and opens the browser
            if ($contended -or $fresh) { Say 'contended' @($Url) } else { Say 'already' @($Url, $owner); Open-Browser $Url }
            exit 0
        }
        $pn = (Get-Process -Id $owner -ErrorAction SilentlyContinue).ProcessName
        Die 'port_foreign' @($Port, $(if ($pn) { $pn } else { '?' }), $owner)
    }

    # --- start our own server, sharing this console so Ctrl+C reaches it ---
    $env:STUDY_PORT = "$Port"
    Say 'starting' @($Port)
    $proc = Start-Process -FilePath $VenvPython -ArgumentList ('"' + $ServerPy + '"') -NoNewWindow -PassThru
    $null = $proc.Handle   # keep the handle so ExitCode is readable after exit
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $deadline) {
        if ($proc.HasExited) { Die 'exited_early' @($proc.ExitCode) }
        if (Test-Health $Port) { $ready = $true; break }
        Start-Sleep -Milliseconds 300
    }
    if (-not $ready) {
        Stop-OwnTree   # the process this launcher itself started
        Die 'timeout' @($TimeoutSec, $proc.Id)
    }
    if ($NoBrowser) { Say 'ready_nobrowser' @($Url) } else { Say 'ready' @($Url) }
    Open-Browser $Url
    Say 'how_to_stop' @((Join-Path $Root 'data'))
} finally {
    if ($proc -and -not $ready) { Stop-OwnTree }   # interrupted (Ctrl+C) or failed before the server became ready
    if ($held) { try { $mutex.ReleaseMutex() } catch {} }
    $mutex.Dispose()
}

# --- wait for the server; Q (or Ctrl+C) stops it gracefully ---
Add-Type -Namespace StudyNative -Name Con -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("kernel32.dll")] public static extern bool GenerateConsoleCtrlEvent(uint e, uint g);
[System.Runtime.InteropServices.DllImport("kernel32.dll")] public static extern uint GetConsoleProcessList(uint[] list, uint count);
[System.Runtime.InteropServices.DllImport("kernel32.dll")] public static extern bool SetConsoleCtrlHandler(System.IntPtr h, bool add);
'@
# The Ctrl+C event is delivered to EVERY process on the console, so Q is honoured only when the console holds nothing but
# this launcher, its direct start.cmd parent (cmd.exe) and the server we started (plus its children).
function Test-ConsoleIsOurs {
    $list = New-Object 'uint32[]' 64
    $n = [StudyNative.Con]::GetConsoleProcessList($list, 64)
    if ($n -eq 0 -or $n -gt 64) { return $false }
    $all = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue)
    $ours = @{ $PID = 1 }
    $me = $all | Where-Object { $_.ProcessId -eq $PID }
    $par = $all | Where-Object { $me -and $_.ProcessId -eq $me.ParentProcessId }
    if ($par -and $par.Name -ieq 'cmd.exe' -and $par.CommandLine -and $par.CommandLine.IndexOf('start.cmd', [StringComparison]::OrdinalIgnoreCase) -ge 0) { $ours[[int]$par.ProcessId] = 1 }
    $ours[[int]$proc.Id] = 1
    do { $grew = $false; foreach ($x in $all) { if ($ours.ContainsKey([int]$x.ParentProcessId) -and -not $ours.ContainsKey([int]$x.ProcessId)) { $ours[[int]$x.ProcessId] = 1; $grew = $true } } } while ($grew)
    foreach ($i in 0..($n - 1)) { if (-not $ours.ContainsKey([int]$list[$i])) { return $false } }
    return $true
}
function Stop-Graceful {
    if ($proc.HasExited) { return }
    if (-not (Test-ConsoleIsOurs)) { Say 'q_unsafe'; return }
    Say 'stopping'
    [void][StudyNative.Con]::SetConsoleCtrlHandler([IntPtr]::Zero, $true)   # this launcher ignores the event it is about to send
    [void][StudyNative.Con]::GenerateConsoleCtrlEvent(0, 0)                 # CTRL_C to the shared console -> uvicorn shuts down
    if (-not $proc.WaitForExit(15000)) {
        Say 'stop_slow' @(15, $proc.Id)
        Stop-OwnTree
    }
}
try {
    while (-not $proc.HasExited) {
        $key = $null
        try { if ([Console]::KeyAvailable) { $key = [Console]::ReadKey($true) } } catch {}
        $stopFile = $env:STUDY_LAUNCHER_STOPFILE    # test hook: behaves like pressing Q
        if (($key -and $key.Key -eq 'Q') -or ($stopFile -and (Test-Path -LiteralPath $stopFile))) { Stop-Graceful; if ($proc.HasExited) { break }; if ($stopFile) { Start-Sleep -Seconds 2 } }
        Start-Sleep -Milliseconds 250
    }
} finally {
    if (-not $proc.HasExited) { $proc.WaitForExit(15000) | Out-Null }   # Ctrl+C already reached the server
    if ($proc.HasExited) { Say 'stopped' } else { Stop-OwnTree }
}
exit 0
