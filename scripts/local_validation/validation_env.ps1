# Dot-source this file:  . .\validation_env.ps1
# Sets the isolated, offline environment for the CURRENT PowerShell process only. Nothing is written to disk,
# nothing is persisted, no env file is read. Secrets below are throw-away values made fresh on each dot-source.

$script:LV      = $PSScriptRoot
$script:Repo    = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent        # repo root (this folder is scripts\local_validation)
$script:RunDir  = Join-Path $PSScriptRoot 'run'
$script:Gate    = Join-Path $PSScriptRoot 'OWNER_AUTHORIZED_MODEL_RUN.txt'

# Interpreters (existing installs; nothing is installed or changed).
$script:RelayPy  = 'C:\Python313\python.exe'                                  # relay + local API (websockets, numpy, fastapi, mongomock)
$script:AsrPy    = if ($env:ASR_VENV_PY) { $env:ASR_VENV_PY } else { Join-Path (Split-Path $script:Repo -Parent) 'asr_venv\Scripts\python.exe' }   # Canary worker (torch cu128, NeMo); venv sits next to the repo folder

# Ports, loopback only.
$script:ApiPort = 8790; $script:RelayPort = 8772; $script:CanaryPort = 8781

# Expected artifacts (docs/validation/ASR_VALIDATION_MANIFEST.md).
$script:ParakeetFile  = Join-Path $script:Repo 'whisper.cpp\models\ggml-parakeet-tdt-0.6b-v2-q8_0.bin'
$script:ParakeetSize  = 658909748
$script:ParakeetSha   = 'e6e008e2456cef5037dbb15f0e3f6c211cc4b6819316014323301d04e799257b'
$script:HfHub         = Join-Path $env:USERPROFILE '.cache\huggingface\hub'
$script:HfExpected    = @{ 'models--nvidia--canary-qwen-2.5b' = 'b1469e1bba1cfe140205529c79c434ca47180960'
                           'models--Qwen--Qwen3-1.7B'          = '70d244cc86ccca08cf5af4e1e306ecf908b1ad5e' }

# 1. Remove anything that could carry staging, cloud, payment, mail or database credentials, or point at a real DB.
$sensitive = @('STT_ENV_FILE','MONGODB_URI','VERCEL_OIDC_TOKEN','HF_TOKEN','HUGGING_FACE_HUB_TOKEN',
               'SCRIPTLIV_API_URL','SCRIPTLIV_RELAY_SECRET','SCRIPTLIV_JWT_SECRET',
               'STRIPE_SECRET_KEY','CASHFREE_APP_ID','CASHFREE_SECRET_KEY','RESEND_API_KEY','SMTP_HOST','GMAIL_APP_PASSWORD')
foreach ($n in $sensitive) { Remove-Item "Env:$n" -ErrorAction SilentlyContinue }
foreach ($n in (Get-ChildItem Env: | Where-Object { $_.Name -match '^(AWS_|ATLAS_|STAGING_)' }).Name) { Remove-Item "Env:$n" -ErrorAction SilentlyContinue }

# 2. Offline model loading: a missing or changed file fails instead of fetching another revision.
$env:HF_HUB_OFFLINE = '1'; $env:TRANSFORMERS_OFFLINE = '1'; $env:HF_DATASETS_OFFLINE = '1'
$env:HF_HUB_DISABLE_TELEMETRY = '1'; $env:HF_HUB_DISABLE_IMPLICIT_TOKEN = '1'

# 3. Throw-away local secrets (process memory only; relay and local API are started from this same environment).
function New-LocalSecret([int]$bytes = 24) { -join ((1..$bytes) | ForEach-Object { '{0:x2}' -f (Get-Random -Maximum 256) }) }
$env:SCRIPTLIV_JWT_SECRET   = 'local-' + (New-LocalSecret)
$env:SCRIPTLIV_RELAY_SECRET = 'local-' + (New-LocalSecret)
$env:SCRIPTLIV_API_URL      = "http://127.0.0.1:$script:ApiPort"
$env:SCRIPTLIV_DEV_RETURN_TOKENS = '1'                       # local API hands back verification tokens instead of sending email
$env:SCRIPTLIV_APP_URL      = 'http://localhost:3100'
$env:SCRIPTLIV_CORS_ORIGINS = 'http://localhost:3100,http://127.0.0.1:3100'

# 4. Relay: native Parakeet v2 (STT_ENGINE unset) as the live engine, Canary as the second-pass refiner, one stream at a time.
Remove-Item Env:STT_ENGINE -ErrorAction SilentlyContinue
$env:STT_REFINE_ENGINE     = 'canary'
$env:STT_REFINE_WORKER_URL = "ws://127.0.0.1:$script:CanaryPort"
$env:STT_LISTEN_PORT       = "$script:RelayPort"
$env:RELAY_HOST            = '127.0.0.1'
$env:STT_MAX_ACTIVE_STREAMS = '1'
# Diagnostic logs stay off: no flush log, no scheduler log, no refine log, so no per-utterance records are written by the relay.
foreach ($n in 'STT_FLUSH_DIAG_FILE','STT_SCHED_LOG_FILE','STT_REFINE_LOG_FILE') { Remove-Item "Env:$n" -ErrorAction SilentlyContinue }

# 5. Python hygiene for anything started from here.
$env:PYTHONDONTWRITEBYTECODE = '1'; $env:PYTHONUTF8 = '1'

"validation env set for this process (offline=1, MONGODB_URI/STT_ENV_FILE cleared, loopback ports $script:ApiPort/$script:RelayPort/$script:CanaryPort)"
