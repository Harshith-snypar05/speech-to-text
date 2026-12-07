# Stops only the processes recorded in run\pids.json by start_local.ps1, after checking each PID still belongs to the
# script that was started (guards against PID reuse). Never stops anything else (other projects' uvicorn/ngrok/node are untouched).
$ErrorActionPreference = 'Stop'
$RunDir = Join-Path $PSScriptRoot 'run'
$pidFile = Join-Path $RunDir 'pids.json'
if (-not (Test-Path $pidFile)) { 'nothing recorded; nothing stopped.'; return }
$rec = @(Get-Content $pidFile -Raw | ConvertFrom-Json)
[array]::Reverse($rec)                                          # relay first, API last
foreach ($r in $rec) {
    $cim = Get-CimInstance Win32_Process -Filter "ProcessId=$($r.pid)" -ErrorAction SilentlyContinue
    if (-not $cim) { "{0}: pid {1} already gone" -f $r.name, $r.pid; continue }
    if ($cim.CommandLine -notmatch [regex]::Escape($r.match)) { "{0}: pid {1} is a different process now ({2}); left alone" -f $r.name, $r.pid, $cim.Name; continue }
    Stop-Process -Id $r.pid -Force
    "{0}: stopped pid {1}" -f $r.name, $r.pid
}
Remove-Item $pidFile -Force
'pid record removed.'
