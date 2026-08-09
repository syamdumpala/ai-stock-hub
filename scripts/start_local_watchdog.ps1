$ErrorActionPreference = 'Stop'

$projectRoot = Split-Path -Parent $PSScriptRoot
$watchdog = Join-Path $PSScriptRoot 'watch_public_stockhub.ps1'
$watchdogPid = Join-Path $projectRoot '.run\public-watchdog.pid'
$watchdogOut = Join-Path $projectRoot '.run\public-watchdog.out.log'
$watchdogErr = Join-Path $projectRoot '.run\public-watchdog.err.log'

if (-not (Test-Path -LiteralPath $watchdog)) {
  throw "Watchdog script not found: $watchdog"
}

if (Test-Path -LiteralPath $watchdogPid) {
  $existingId = [int](Get-Content -LiteralPath $watchdogPid -Raw)
  if (Get-Process -Id $existingId -ErrorAction SilentlyContinue) {
    Write-Host "StockHub watchdog is already running (PID $existingId)."
    exit 0
  }
}

$process = Start-Process -FilePath 'powershell.exe' `
  -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $watchdog) `
  -WorkingDirectory $projectRoot `
  -WindowStyle Hidden `
  -RedirectStandardOutput $watchdogOut `
  -RedirectStandardError $watchdogErr `
  -PassThru
Set-Content -LiteralPath $watchdogPid -Value $process.Id

Write-Host "StockHub watchdog started (PID $($process.Id)). Log: $projectRoot\.run\public-watchdog.log"
