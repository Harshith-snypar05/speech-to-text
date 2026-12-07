# Stops the recorded local stack and deletes this folder's run\ directory (logs and the pid record).
# Touches nothing else: not the model files, not the Hugging Face cache, not C:\data\svarah, not the repo.
# Preview with -WhatIf.
[CmdletBinding(SupportsShouldProcess)]
param()
$RunDir = Join-Path $PSScriptRoot 'run'
if (-not $WhatIfPreference) { & (Join-Path $PSScriptRoot 'stop_local.ps1') }
if (Test-Path $RunDir) {
    Get-ChildItem $RunDir -Force | ForEach-Object { "{0}  {1:N0} bytes" -f $_.Name, $_.Length }
    if ($PSCmdlet.ShouldProcess($RunDir, 'delete run folder (logs + pid record)')) { Remove-Item $RunDir -Recurse -Force; 'run folder deleted.' }
} else { 'no run folder.' }
