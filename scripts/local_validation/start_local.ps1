# Starts the isolated local validation stack: local API, Canary refine worker, relay (native Parakeet v2).
#
#   .\start_local.ps1            DRY RUN (default). Prints the plan. Starts nothing, loads nothing.
#   .\start_local.ps1 -Run       Starts it. REFUSES unless ALL of these hold:
#                                  1. OWNER_AUTHORIZED_MODEL_RUN.txt exists next to this script (only the owner creates it),
#                                  2. preflight.ps1 reports no FAIL (Parakeet v2 size+SHA-256, HF revisions, ports, env),
#                                  3. nothing from a previous run is still recorded in run\pids.json.
#   -NoCanary                    skip the Canary worker (no refinement pass; relay refiner then degrades to unrefined finals).
#
# The web app and any tunnel are NOT started here (see README.md: Next.js auto-loads .env.local; owner decision pending).
param([switch]$Run, [switch]$NoCanary)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'validation_env.ps1') | Out-Null

$plan = @(
  [pscustomobject]@{ Name='api';    Py=$RelayPy; Args=@((Join-Path $LV 'local_api.py'));                     Cwd=$LV;                              Ready='http' }
)
if (-not $NoCanary) {
  $plan += [pscustomobject]@{ Name='canary'; Py=$AsrPy; Args=@('canary_worker.py','--port',"$CanaryPort"); Cwd=(Join-Path $Repo 'asr_worker'); Ready='log:Canary worker listening' }
}
$plan += [pscustomobject]@{ Name='relay';  Py=$RelayPy; Args=@('parakeet_relay.py');                        Cwd=(Join-Path $Repo 'relays_phase7c'); Ready='log:listening' }

'== plan =='
foreach ($p in $plan) { '{0,-7} {1} {2}   (cwd {3})' -f $p.Name, $p.Py, ($p.Args -join ' '), $p.Cwd }
'env: HF_HUB_OFFLINE=1  STT_ENGINE=(native parakeet v2)  STT_REFINE_ENGINE=canary  STT_MAX_ACTIVE_STREAMS=1  MONGODB_URI/STT_ENV_FILE=(unset)'
'logs: ' + $RunDir + '   (transcript text can appear in the Canary worker log; cleanup_local.ps1 deletes the folder)'
if (-not $Run) { 'DRY RUN: nothing started. Add -Run (after owner authorization) to start.'; return }

# ---- guards --------------------------------------------------------------------------------------------------
if (-not (Test-Path $Gate)) { throw "refused: $Gate does not exist. Model execution needs the owner's explicit authorization." }
$pidFile = Join-Path $RunDir 'pids.json'
if (Test-Path $pidFile) { throw "refused: $pidFile exists (a previous run is recorded). Run stop_local.ps1 or cleanup_local.ps1 first." }
& (Join-Path $LV 'preflight.ps1') -SkipHash:$false
if ($LASTEXITCODE -ne 0) { throw 'refused: preflight reported FAIL (see above).' }

# ---- start ---------------------------------------------------------------------------------------------------
New-Item -ItemType Directory -Force $RunDir | Out-Null
$started = @()
function Wait-Ready($p, $logOut, $timeoutSec) {
    $t0 = Get-Date
    while (((Get-Date) - $t0).TotalSeconds -lt $timeoutSec) {
        if ($p.Ready -eq 'http') {
            try { if ((Invoke-WebRequest "http://127.0.0.1:$ApiPort/healthz" -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200) { return $true } } catch {}
        } else {
            $needle = $p.Ready.Substring(4)
            if ((Test-Path $logOut) -and (Select-String -Path $logOut,"$logOut.err" -Pattern $needle -SimpleMatch -Quiet -ErrorAction SilentlyContinue)) { return $true }
        }
        if ($p.Proc.HasExited) { return $false }
        Start-Sleep -Seconds 2
    }
    return $false
}
try {
    foreach ($p in $plan) {
        $out = Join-Path $RunDir "$($p.Name).log"
        $proc = Start-Process -FilePath $p.Py -ArgumentList $p.Args -WorkingDirectory $p.Cwd -PassThru -WindowStyle Hidden `
                              -RedirectStandardOutput $out -RedirectStandardError "$out.err"
        $p | Add-Member -NotePropertyName Proc -NotePropertyValue $proc
        $started += [pscustomobject]@{ name=$p.Name; pid=$proc.Id; started=(Get-Date).ToString('s'); match=$p.Args[0] }
        ($started | ConvertTo-Json -AsArray) | Set-Content $pidFile -Encoding utf8
        $limit = if ($p.Name -eq 'canary') { 900 } else { 120 }          # Canary preload can take minutes
        if (-not (Wait-Ready $p $out $limit)) { throw "$($p.Name) did not become ready (see $out and $out.err)" }
        "{0} ready (pid {1})" -f $p.Name, $proc.Id
    }
    "stack up: API http://127.0.0.1:$ApiPort  relay ws://127.0.0.1:$RelayPort  canary ws://127.0.0.1:$CanaryPort"
    'stop with: .\stop_local.ps1     wipe logs with: .\cleanup_local.ps1'
} catch {
    Write-Warning $_
    & (Join-Path $LV 'stop_local.ps1')
    throw
}
