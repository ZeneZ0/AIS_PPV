$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (-not (Test-Path .env)) {
  $config = Get-Content .env.example -Raw -Encoding UTF8
  foreach ($name in 'POSTGRES_PASSWORD','DEMO_PASSWORD','ADMIN_PASSWORD') {
    $secret = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
    $config = $config.Replace("$name=", "$name=$secret")
  }
  Set-Content -Path .env -Value $config -Encoding Ascii
}
docker compose version
if ($LASTEXITCODE -ne 0) {throw 'Install Docker Desktop with Docker Compose V2.'}
docker info --format '{{.ServerVersion}}'
if ($LASTEXITCODE -ne 0) {throw 'Start Docker Desktop (Linux containers) first.'}
docker compose build api
if ($LASTEXITCODE -ne 0) {throw 'Build failed. Check internet and Docker logs.'}
docker compose up -d --no-build
if ($LASTEXITCODE -ne 0) {throw 'Failed to start. Run docker compose logs.'}
$port = ((Get-Content .env | Where-Object {$_ -match '^PPV_PORT='}) -split '=')[-1]
$url = "http://127.0.0.1:$port"
foreach ($i in 1..60) {
  try {
    $null = Invoke-RestMethod "$url/api/public" -TimeoutSec 3
    Write-Output $url
    Start-Process $url
    exit 0
  } catch { Start-Sleep -Seconds 2 }
}
docker compose logs --tail 40
throw 'Timeout waiting for the local server.'
