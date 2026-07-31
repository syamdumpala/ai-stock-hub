$ErrorActionPreference = 'Continue'

$projectRoot = Split-Path -Parent $PSScriptRoot
$launcher = Join-Path $PSScriptRoot 'start_public_stockhub.ps1'
$runRoot = Join-Path $projectRoot '.run'
$watchdogLog = Join-Path $runRoot 'public-watchdog.log'

New-Item -ItemType Directory -Force -Path $runRoot | Out-Null

function Write-WatchdogLog([string]$message) {
  Add-Content -LiteralPath $watchdogLog -Value "$((Get-Date).ToString('yyyy-MM-dd HH:mm:ss')) $message"
}

Write-WatchdogLog 'watchdog started'
while ($true) {
  try {
    $result = & $launcher 2>&1
    $online = $result | Where-Object { "$_" -like 'StockHub is online at *' } |
      Select-Object -Last 1
    if ($online) {
      Write-WatchdogLog "$online"
    }
  } catch {
    Write-WatchdogLog "recovery failed: $($_.Exception.Message)"
  }
  Start-Sleep -Seconds 45
}
