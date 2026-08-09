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
$ngrok = Join-Path $projectRoot '.runtime\ngrok\ngrok.exe'
$publicUrl = 'https://scorn-bluff-conical.ngrok-free.dev'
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
    return (Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 3).StatusCode -eq 200
  } catch {
    return $false
  }
}

function Wait-Http([string]$url, [int]$timeoutSeconds) {
  $deadline = (Get-Date).AddSeconds($timeoutSeconds)
  do {
    if (Test-Http $url) {
      return $true
    }
    Start-Sleep -Seconds 1
  } while ((Get-Date) -lt $deadline)
  return $false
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
  if (-not (Test-Redis)) {
    return $false
  }
  try {
    $heartbeat = & $redisCli -h 127.0.0.1 -p 6379 get stockhub:worker:heartbeat 2>$null
    if (-not $heartbeat) {
      return $false
    }
    $heartbeatTime = [datetimeoffset]::Parse($heartbeat).ToUniversalTime()
    return ([datetimeoffset]::UtcNow - $heartbeatTime).TotalSeconds -le 20
  } catch {
    return $false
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
  $ngrok,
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
  $env:HOSTNAME = '127.0.0.1'
  Start-TrackedProcess `
    'C:\Program Files\nodejs\node.exe' @('server.js') $webStandalone `
    (Join-Path $runRoot 'public-web.pid') `
    (Join-Path $runRoot 'public-web.out.log') `
    (Join-Path $runRoot 'public-web.err.log') | Out-Null
}
if (-not (Wait-Http 'http://127.0.0.1:3000/login' 60)) {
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
$tunnelRunning = Get-Process -Name 'ngrok' -ErrorAction SilentlyContinue |
  Where-Object { $_.Path -eq $ngrok } |
  Select-Object -First 1
if ($tunnelRunning) {
  try {
    $activeTunnel = Invoke-RestMethod -Uri 'http://127.0.0.1:4040/api/tunnels' -TimeoutSec 3 |
      Select-Object -ExpandProperty tunnels |
      Where-Object {
        $_.public_url -eq $publicUrl -and
        $_.config.addr -eq 'http://127.0.0.1:8080'
      } |
      Select-Object -First 1
  } catch {
    $activeTunnel = $null
  }
  if (-not $activeTunnel) {
    $expiredTunnelId = $tunnelRunning.Id
    Stop-Process -Id $expiredTunnelId -Force -ErrorAction SilentlyContinue
    Wait-Process -Id $expiredTunnelId -Timeout 10 -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
    $tunnelRunning = $null
    Write-LauncherLog 'replacing unhealthy ngrok tunnel'
  }
}
if (-not $tunnelRunning) {
  Start-TrackedProcess `
    $ngrok @(
      'http',
      "--url=$($publicUrl.Substring(8))",
      'http://127.0.0.1:8080',
      "--log=$(Join-Path $runRoot 'ngrok.log')",
      '--log-format=json'
    ) $projectRoot `
    (Join-Path $runRoot 'public-ngrok.pid') `
    (Join-Path $runRoot 'public-ngrok.out.log') `
    (Join-Path $runRoot 'public-ngrok.err.log') | Out-Null
}

for ($attempt = 0; $attempt -lt 60; $attempt += 1) {
  try {
    $activeTunnel = Invoke-RestMethod -Uri 'http://127.0.0.1:4040/api/tunnels' -TimeoutSec 3 |
      Select-Object -ExpandProperty tunnels |
      Where-Object { $_.public_url -eq $publicUrl } |
      Select-Object -First 1
    if ($activeTunnel) {
      break
    }
  } catch {
    $activeTunnel = $null
  }
  Start-Sleep -Seconds 1
}
if (-not $activeTunnel) {
  throw 'ngrok did not start the assigned public endpoint.'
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
  $portDeadline = (Get-Date).AddSeconds(15)
  while ((Test-Port 8000) -and (Get-Date) -lt $portDeadline) {
    Start-Sleep -Milliseconds 500
  }
  if (Test-Port 8000) {
    throw 'The previous StockHub API did not release port 8000.'
  }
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

$workerPid = Join-Path $runRoot 'public-worker.pid'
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
  $workerDeadline = (Get-Date).AddSeconds(30)
  while (-not (Test-Worker) -and (Get-Date) -lt $workerDeadline) {
    Start-Sleep -Seconds 1
  }
  if (-not (Test-Worker)) {
    throw 'StockHub worker did not publish a health heartbeat.'
  }
}

if (-not (Wait-Http 'http://127.0.0.1:8000/health/ready' 60)) {
  throw 'StockHub API did not become ready.'
}
if (-not (Wait-Http "$publicUrl/health/ready" 60)) {
  throw 'StockHub public HTTPS endpoint did not become ready.'
}

Write-LauncherLog "ready at $publicUrl"
Write-Output "StockHub is online at $publicUrl"
