# Read-only readiness check. Loads no model, starts no process, opens no network connection, reads no env file.
# Usage:  . .\validation_env.ps1 ; .\preflight.ps1        (exit code 0 = no FAIL, 1 = at least one FAIL)
param([switch]$SkipHash)
. (Join-Path $PSScriptRoot 'validation_env.ps1') | Out-Null

$script:fail = 0; $script:warn = 0
function Say($level, $name, $detail) {
    if ($level -eq 'FAIL') { $script:fail++ } elseif ($level -eq 'WARN') { $script:warn++ }
    '{0,-5} {1,-34} {2}' -f $level, $name, $detail
}

# --- A. Parakeet v2 ggml (blocking until copied from the Mac and verified) ---------------------------------------
if (-not (Test-Path $ParakeetFile)) {
    Say FAIL 'parakeet v2 ggml' "missing: $ParakeetFile (copy it from the Mac; do not substitute v3)"
} else {
    $len = (Get-Item $ParakeetFile).Length
    if ($len -ne $ParakeetSize) { Say FAIL 'parakeet v2 size' "$len bytes, expected $ParakeetSize" }
    elseif ($SkipHash)          { Say WARN 'parakeet v2 sha256' 'skipped (-SkipHash); size matches' }
    else {
        $h = (Get-FileHash -Algorithm SHA256 $ParakeetFile).Hash.ToLower()
        if ($h -eq $ParakeetSha) { Say PASS 'parakeet v2 size+sha256' "$len bytes, sha256 matches the manifest" }
        else                     { Say FAIL 'parakeet v2 sha256' "got $h, expected $ParakeetSha" }
    }
}
$v3 = Join-Path $Repo 'whisper.cpp\models\ggml-parakeet-tdt-0.6b-v3-q8_0.bin'
if (Test-Path $v3) { Say INFO 'parakeet v3 present' 'not used by the relay path; never a stand-in for v2' }

# --- B. Hugging Face cache vs manifest (offline) -----------------------------------------------------------------
foreach ($m in $HfExpected.GetEnumerator()) {
    $dir = Join-Path $HfHub $m.Key
    $refFile = Join-Path $dir 'refs\main'
    $ref = if (Test-Path $refFile) { (Get-Content $refFile -Raw).Trim() } else { $null }
    if ($ref -ne $m.Value) { Say FAIL "hf refs/main $($m.Key)" "got '$ref', expected $($m.Value); stop and report, do not update the cache"; continue }
    $snap = Join-Path $dir "snapshots\$($m.Value)"
    if (-not (Test-Path $snap)) { Say FAIL "hf snapshot $($m.Key)" 'snapshot folder missing'; continue }
    $files = Get-ChildItem $snap -Force
    $broken = @($files | Where-Object { -not (Test-Path $_.FullName) })
    if ($broken.Count) { Say FAIL "hf snapshot $($m.Key)" ("dangling links: " + ($broken.Name -join ', ')) }
    else { Say PASS "hf snapshot $($m.Key)" ("rev $($m.Value.Substring(0,8)), files: " + ($files.Name -join ', ')) }
}
Say WARN 'canary offline load' 'UNKNOWN: whether SALM.from_pretrained completes from this cache offline is only known by loading it (not authorized yet)'

# --- C. Native Parakeet library --------------------------------------------------------------------------------
$bin = Join-Path $Repo 'whisper.cpp\build-shared\bin'
foreach ($f in 'parakeet.dll','ggml.dll','ggml-base.dll','ggml-cpu.dll') {
    if (Test-Path (Join-Path $bin $f)) { Say PASS "native lib $f" 'present' } else { Say FAIL "native lib $f" "missing in $bin" }
}
if (-not (Test-Path (Join-Path $bin 'ggml-cuda.dll'))) { Say WARN 'native Parakeet backend' 'CPU-only build (no ggml-cuda.dll, GGML_CUDA=OFF); latency numbers will be CPU numbers' }

# --- D. Interpreters and packages (metadata only: nothing heavy is imported) -------------------------------------
function Pkgs($py, $names) {
    if (-not (Test-Path $py)) { return $null }
    $code = "import importlib.metadata as m`nfor n in $($names | ConvertTo-Json -Compress | ForEach-Object { $_ -replace '"',"'" }):`n  try: print(n, m.version(n))`n  except Exception: print(n, 'MISSING')"
    & $py -c $code
}
foreach ($pair in @(@('relay/API python', $RelayPy, @('websockets','numpy','fastapi','uvicorn','mongomock','pymongo','httpx')),
                    @('asr venv python',   $AsrPy,   @('torch','nemo_toolkit','transformers','websockets','soundfile','numpy','huggingface_hub')))) {
    $out = Pkgs $pair[1] $pair[2]
    if ($null -eq $out) { Say FAIL $pair[0] "interpreter missing: $($pair[1])"; continue }
    $missing = @($out | Where-Object { $_ -match 'MISSING' })
    if ($missing.Count) { Say FAIL $pair[0] ($missing -join '; ') } else { Say PASS $pair[0] (($out -join ', ')) }
}

# --- E. Environment hygiene (names only, never values) ----------------------------------------------------------
$leak = @('STT_ENV_FILE','MONGODB_URI','VERCEL_OIDC_TOKEN','HF_TOKEN','STRIPE_SECRET_KEY','CASHFREE_SECRET_KEY','RESEND_API_KEY') | Where-Object { Test-Path "Env:$_" }
if ($leak) { Say FAIL 'env hygiene' ("set: " + ($leak -join ', ')) } else { Say PASS 'env hygiene' 'no staging/DB/payment/mail/HF-token variables set' }
if ($env:HF_HUB_OFFLINE -eq '1') { Say PASS 'offline mode' 'HF_HUB_OFFLINE=1' } else { Say FAIL 'offline mode' 'HF_HUB_OFFLINE is not 1' }
$self = Select-String -Path (Join-Path $PSScriptRoot '*.ps1'),(Join-Path $PSScriptRoot '*.py') -Pattern 'staging_secrets|\.env\.local|api\.env' |
        Where-Object { $_.Path -notmatch 'preflight\.ps1$' -and $_.Line -notmatch '^\s*#' -and $_.Line -notmatch '^\s*"""' }
if ($self) { Say FAIL 'scripts avoid secret files' ($self | ForEach-Object { "$($_.Filename):$($_.LineNumber)" }) } else { Say PASS 'scripts avoid secret files' 'no reference to staging_secrets, api.env or .env.local in start/api/env scripts' }

# --- F. Ports and resources ------------------------------------------------------------------------------------
foreach ($p in $ApiPort,$RelayPort,$CanaryPort) {
    $c = Get-NetTCPConnection -State Listen -LocalPort $p -ErrorAction SilentlyContinue
    if ($c) { Say FAIL "port $p" "already listening (pid $($c[0].OwningProcess))" } else { Say PASS "port $p" 'free' }
}
$gpu = & nvidia-smi --query-gpu=memory.total,memory.used --format=csv,noheader,nounits 2>$null
if ($gpu) {
    $t,$u = ($gpu -split ',') | ForEach-Object { [int]$_.Trim() }
    $free = $t - $u
    if ($free -ge 6000) { Say PASS 'GPU free memory' "$free MiB of $t (Canary bf16 needs roughly 5-6 GB; not measured)" }
    else { Say WARN 'GPU free memory' "$free MiB of $t; Canary may not fit" }
} else { Say WARN 'GPU' 'nvidia-smi unavailable' }
$os = Get-CimInstance Win32_OperatingSystem
$ramFree = [math]::Round($os.FreePhysicalMemory/1MB,1)
if ($ramFree -lt 6) { Say WARN 'free RAM' "$ramFree GB of $([math]::Round($os.TotalVisibleMemorySize/1MB,1)); close other apps before loading Canary" } else { Say PASS 'free RAM' "$ramFree GB" }
$freeDisk = [math]::Round((Get-PSDrive C).Free/1GB,0)
if ($freeDisk -lt 20) { Say WARN 'free disk' "$freeDisk GB" } else { Say PASS 'free disk' "$freeDisk GB" }

# --- G. Gate -----------------------------------------------------------------------------------------------------
if (Test-Path $Gate) { Say INFO 'owner run gate' "present: $Gate" } else { Say INFO 'owner run gate' 'absent: start_local.ps1 -Run will refuse until the owner creates it' }

''
"summary: FAIL=$script:fail WARN=$script:warn"
if ($script:fail) { exit 1 } else { exit 0 }
