$ErrorActionPreference = 'Stop'

$projectRoot = Split-Path -Parent $PSScriptRoot
$runRoot = Join-Path $projectRoot '.run'
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
$apiSource = Join-Path $projectRoot 'apps\api\src'
$webStandalone = Join-Path $projectRoot 'apps\web\.next\standalone'
$webStatic = Join-Path $projectRoot 'apps\web\.next\static'
$webStandaloneStatic = Join-Path $webStandalone '.next\static'
$redis = Join-Path $projectRoot '.run\memurai-4.1.8\tools\memurai.exe'
$redisCli = Join-Path $projectRoot '.run\memurai-4.1.8\tools\memurai-cli.exe'
$redisConfig = Join-Path $projectRoot '.runtime\memurai.conf'
$caddy = Join-Path $projectRoot '.runtime\tunnel-tools\caddy\caddy.exe'
$caddyConfig = Join-Path $projectRoot 'infra\caddy\Caddyfile.tunnel'
$cloudflared = Join-Path $projectRoot '.runtime\tunnel-tools\cloudflared.exe'
$environmentFile = Join-Path $projectRoot '.env'
$launcherLog = Join-Path $runRoot 'public-launcher.log'

New-Item -ItemType Directory -Force -Path $runRoot | Out-Null

function Write-LauncherLog([string]$message) {
  Add-Content -LiteralPath $launcherLog -Value "$((Get-Date).ToString('yyyy-MM-dd HH:mm:ss')) $message"
}

function Assert-File([string]$path) {
  if (-not (Test-Path -LiteralPath $path)) {
    throw "Required file is missing: $path"
  }
}

function Test-Port([int]$port) {
  return [bool](Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
}

function Test-Http([string]$url) {
  try {
    return (Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 5).StatusCode -eq 200
  } catch {
    return $false
  }
}

function Test-Redis {
  if (-not (Test-Port 6379)) {
    return $false
  }
  $previousPreference = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  try {
    $response = & $redisCli -h 127.0.0.1 -p 6379 ping 2>$null
    return $response -eq 'PONG'
  } finally {
    $ErrorActionPreference = $previousPreference
  }
}

function Test-Worker {
  $previousPreference = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  try {
    $response = & $python -m celery -A stockhub.worker:celery_app inspect ping --timeout=5 2>$null
    return $LASTEXITCODE -eq 0 -and ($response -join "`n") -match 'pong'
  } finally {
    $ErrorActionPreference = $previousPreference
  }
}

function Test-PidFile([string]$path) {
  if (-not (Test-Path -LiteralPath $path)) {
    return $false
  }
  try {
    $processId = [int](Get-Content -LiteralPath $path -Raw)
    return [bool](Get-Process -Id $processId -ErrorAction SilentlyContinue)
  } catch {
    return $false
  }
}

function Start-TrackedProcess(
  [string]$filePath,
  [string[]]$arguments,
  [string]$workingDirectory,
  [string]$pidFile,
  [string]$stdout,
  [string]$stderr
) {
  $process = Start-Process `
    -FilePath $filePath `
    -ArgumentList $arguments `
    -WorkingDirectory $workingDirectory `
    -WindowStyle Hidden `
    -RedirectStandardOutput $stdout `
    -RedirectStandardError $stderr `
    -PassThru
  Set-Content -LiteralPath $pidFile -Value $process.Id
  return $process
}

@(
  $python,
  $redis,
  $redisCli,
  $redisConfig,
  $caddy,
  $caddyConfig,
  $cloudflared,
  $environmentFile,
  (Join-Path $webStandalone 'server.js')
) | ForEach-Object { Assert-File $_ }

Write-LauncherLog 'startup requested'

if (-not (Test-Redis)) {
  Start-TrackedProcess `
    $redis @($redisConfig) $projectRoot `
    (Join-Path $runRoot 'public-redis.pid') `
    (Join-Path $runRoot 'public-redis.out.log') `
    (Join-Path $runRoot 'public-redis.err.log') | Out-Null
  for ($attempt = 0; $attempt -lt 30; $attempt += 1) {
    if (Test-Redis) {
      break
    }
    Start-Sleep -Seconds 1
  }
}
if (-not (Test-Redis)) {
  throw 'Redis-compatible queue did not become ready.'
}

if (-not (Test-Http 'http://127.0.0.1:3000/login')) {
  if (-not (Test-Path -LiteralPath $webStandaloneStatic)) {
    New-Item -ItemType Directory -Force -Path $webStandaloneStatic | Out-Null
    Copy-Item -Path (Join-Path $webStatic '*') -Destination $webStandaloneStatic -Recurse -Force
  }
  $env:NODE_ENV = 'production'
  $env:PORT = '3000'
  $env:HOSTNAME = '0.0.0.0'
  Start-TrackedProcess `
    'C:\Program Files\nodejs\node.exe' @('server.js') $webStandalone `
    (Join-Path $runRoot 'public-web.pid') `
    (Join-Path $runRoot 'public-web.out.log') `
    (Join-Path $runRoot 'public-web.err.log') | Out-Null
}
for ($attempt = 0; $attempt -lt 45; $attempt += 1) {
  if (Test-Http 'http://127.0.0.1:3000/login') {
    break
  }
  Start-Sleep -Seconds 1
}
if (-not (Test-Http 'http://127.0.0.1:3000/login')) {
  throw 'StockHub production frontend did not become ready.'
}

if (-not (Test-Port 8080)) {
  Start-TrackedProcess `
    $caddy @('run', '--config', $caddyConfig, '--adapter', 'caddyfile') $projectRoot `
    (Join-Path $runRoot 'public-caddy.pid') `
    (Join-Path $runRoot 'public-caddy.out.log') `
    (Join-Path $runRoot 'public-caddy.err.log') | Out-Null
}

$publicUrlFile = Join-Path $runRoot 'public-url.txt'
$tunnelRunning = Get-Process -Name 'cloudflared' -ErrorAction SilentlyContinue |
  Where-Object { $_.Path -eq $cloudflared } |
  Select-Object -First 1
$savedPublicUrl = $null
if (Test-Path -LiteralPath $publicUrlFile) {
  $candidateUrl = (Get-Content -LiteralPath $publicUrlFile -Raw).Trim()
  if ($candidateUrl -match '^https://[a-z0-9-]+\.trycloudflare\.com$') {
    $savedPublicUrl = $candidateUrl
  }
}
if ($tunnelRunning -and $savedPublicUrl) {
  $publicHealth = Test-Http "$savedPublicUrl/health/ready"
  if (-not $publicHealth) {
    Start-Sleep -Seconds 3
    $publicHealth = Test-Http "$savedPublicUrl/health/ready"
  }
  if (-not $publicHealth) {
    $expiredTunnelId = $tunnelRunning.Id
    Stop-Process -Id $expiredTunnelId -Force -ErrorAction SilentlyContinue
    Wait-Process -Id $expiredTunnelId -Timeout 10 -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
    $tunnelRunning = $null
    Write-LauncherLog "replacing unreachable tunnel $savedPublicUrl"
  }
}
if (-not $tunnelRunning) {
  Set-Content -LiteralPath (Join-Path $runRoot 'cloudflared.out.log') -Value ''
  Set-Content -LiteralPath (Join-Path $runRoot 'cloudflared.err.log') -Value ''
  Start-TrackedProcess `
    $cloudflared @(
      'tunnel',
      '--url',
      'http://127.0.0.1:8080',
      '--protocol',
      'http2',
      '--no-autoupdate'
    ) $projectRoot `
    (Join-Path $runRoot 'public-cloudflared.pid') `
    (Join-Path $runRoot 'cloudflared.out.log') `
    (Join-Path $runRoot 'cloudflared.err.log') | Out-Null
}

$publicUrl = $null
for ($attempt = 0; $attempt -lt 60; $attempt += 1) {
  $tunnelOutput = (
    (Get-Content (Join-Path $runRoot 'cloudflared.err.log') -Raw -ErrorAction SilentlyContinue) +
    "`n" +
    (Get-Content (Join-Path $runRoot 'cloudflared.out.log') -Raw -ErrorAction SilentlyContinue)
  )
  $match = [regex]::Match($tunnelOutput, 'https://[a-z0-9-]+\.trycloudflare\.com')
  if ($match.Success) {
    $publicUrl = $match.Value
    break
  }
  if ($tunnelRunning -and $savedPublicUrl) {
    $publicUrl = $savedPublicUrl
    break
  }
  Start-Sleep -Seconds 1
}
if (-not $publicUrl) {
  throw 'Cloudflare did not provide a public URL.'
}
Set-Content -LiteralPath $publicUrlFile -Value $publicUrl

$environmentText = [System.IO.File]::ReadAllText($environmentFile)
$existingPublicUrl = [regex]::Match(
  $environmentText,
  '(?m)^STOCKHUB_PUBLIC_WEB_URL=(.*)$'
).Groups[1].Value.Trim()
$publicUrlChanged = $existingPublicUrl -ne $publicUrl
$environmentText = [regex]::Replace(
  $environmentText,
  '(?m)^STOCKHUB_PUBLIC_WEB_URL=.*$',
  "STOCKHUB_PUBLIC_WEB_URL=$publicUrl"
)
[System.IO.File]::WriteAllText($environmentFile, $environmentText)

$env:PYTHONPATH = $apiSource
if ($publicUrlChanged -and (Test-Port 8000)) {
  Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue |
    ForEach-Object {
      $process = Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue
      if ($process -and $process.ProcessName -match 'python') {
        Stop-Process -Id $process.Id -Force
      }
    }
  Start-Sleep -Seconds 2
}
if (-not (Test-Port 8000)) {
  Start-TrackedProcess `
    $python @(
      '-m',
      'uvicorn',
      'stockhub.main:app',
      '--host',
      '127.0.0.1',
      '--port',
      '8000'
    ) $projectRoot `
    (Join-Path $runRoot 'public-api.pid') `
    (Join-Path $runRoot 'public-api.out.log') `
    (Join-Path $runRoot 'public-api.err.log') | Out-Null
}

$workerPid = Join-Path $runRoot 'public-worker.pid'
if ($publicUrlChanged -and (Test-PidFile $workerPid)) {
  $existingWorkerId = [int](Get-Content -LiteralPath $workerPid -Raw)
  Stop-Process -Id $existingWorkerId -Force -ErrorAction SilentlyContinue
  Start-Sleep -Seconds 2
}
$workerReady = Test-Worker
if (-not $workerReady) {
  Start-TrackedProcess `
    $python @(
      '-m',
      'celery',
      '-A',
      'stockhub.worker:celery_app',
      'worker',
      '--loglevel=info',
      '--pool=solo',
      '--logfile',
      (Join-Path $runRoot 'public-worker.log')
    ) $projectRoot `
    $workerPid `
    (Join-Path $runRoot 'public-worker.out.log') `
    (Join-Path $runRoot 'public-worker.err.log') | Out-Null
}

$beatPid = Join-Path $runRoot 'public-beat.pid'
$beatLogs = @(
  (Join-Path $runRoot 'public-beat.log'),
  (Join-Path $runRoot 'localhost-beat.log')
)
$beatReady = $beatLogs |
  Where-Object {
    (Test-Path -LiteralPath $_) -and
    (Get-Item -LiteralPath $_).LastWriteTime -gt (Get-Date).AddMinutes(-2)
  } |
  Select-Object -First 1
if (-not $beatReady -and -not (Test-PidFile $beatPid)) {
  Start-TrackedProcess `
    $python @(
      '-m',
      'celery',
      '-A',
      'stockhub.worker:celery_app',
      'beat',
      '--loglevel=info',
      '--schedule',
      (Join-Path $runRoot 'public-celerybeat-schedule'),
      '--logfile',
      (Join-Path $runRoot 'public-beat.log')
    ) $projectRoot `
    $beatPid `
    (Join-Path $runRoot 'public-beat.out.log') `
    (Join-Path $runRoot 'public-beat.err.log') | Out-Null
}

for ($attempt = 0; $attempt -lt 45; $attempt += 1) {
  if (Test-Http 'http://127.0.0.1:8000/health/ready') {
    break
  }
  Start-Sleep -Seconds 1
}
if (-not (Test-Http 'http://127.0.0.1:8000/health/ready')) {
  throw 'StockHub API did not become ready.'
}

Write-LauncherLog "ready at $publicUrl"
Write-Output "StockHub is online at $publicUrl"
