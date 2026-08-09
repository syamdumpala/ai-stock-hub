$ErrorActionPreference = 'Continue'

$projectRoot = Split-Path -Parent $PSScriptRoot
$launcher = Join-Path $PSScriptRoot 'start_public_stockhub.ps1'
$runRoot = Join-Path $projectRoot '.run'
$watchdogLog = Join-Path $runRoot 'public-watchdog.log'
$watchdogPid = Join-Path $runRoot 'public-watchdog.pid'

New-Item -ItemType Directory -Force -Path $runRoot | Out-Null

function Write-WatchdogLog([string]$message) {
  Add-Content -LiteralPath $watchdogLog -Value "$((Get-Date).ToString('yyyy-MM-dd HH:mm:ss')) $message"
}

Write-WatchdogLog 'watchdog started'
Set-Content -LiteralPath $watchdogPid -Value $PID
try {
  while ($true) {
    $runId = [guid]::NewGuid().ToString('N')
    $runOut = Join-Path $runRoot "watchdog-launch-$runId.out.log"
    $runErr = Join-Path $runRoot "watchdog-launch-$runId.err.log"
    try {
      $process = Start-Process `
        -FilePath 'powershell.exe' `
        -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $launcher) `
        -WorkingDirectory $projectRoot `
        -WindowStyle Hidden `
        -RedirectStandardOutput $runOut `
        -RedirectStandardError $runErr `
        -PassThru
      if (-not $process.WaitForExit(120000)) {
        Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue
        Write-WatchdogLog 'recovery timed out after 120 seconds'
        continue
      }
      $result = @(
        Get-Content -LiteralPath $runOut -ErrorAction SilentlyContinue
        Get-Content -LiteralPath $runErr -ErrorAction SilentlyContinue
      )
      $online = $result | Where-Object { "$_" -like 'StockHub is online at *' } |
        Select-Object -Last 1
      if ($online) {
        Write-WatchdogLog "$online"
      } elseif ($process.ExitCode -ne 0) {
        Write-WatchdogLog "recovery failed with exit code $($process.ExitCode)"
      }
    } catch {
      Write-WatchdogLog "recovery failed: $($_.Exception.Message)"
    } finally {
      Remove-Item -LiteralPath $runOut, $runErr -Force -ErrorAction SilentlyContinue
    }
    Start-Sleep -Seconds 45
  }
} finally {
  if ((Get-Content -LiteralPath $watchdogPid -Raw -ErrorAction SilentlyContinue).Trim() -eq "$PID") {
    Remove-Item -LiteralPath $watchdogPid -Force -ErrorAction SilentlyContinue
  }
}
