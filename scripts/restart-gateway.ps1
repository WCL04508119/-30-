# OpenClaw Gateway Restart Script
# Ensures a clean gateway startup by stopping any existing instance first.
# Usage: powershell -ExecutionPolicy Bypass -File .\scripts\restart-gateway.ps1

param(
    [int]$Port = 18789
)

Write-Host "Checking for existing OpenClaw gateway on port $Port..." -ForegroundColor Cyan

# Try openclaw stop first
$stopResult = & openclaw gateway stop 2>&1
if ($LASTEXITCODE -eq 0) {
    Write-Host "Gateway stopped via openclaw." -ForegroundColor Green
    Start-Sleep -Seconds 2
}

# Try stopping via scheduled task
$taskResult = & schtasks /Query /TN "OpenClaw Gateway" 2>&1
if ($LASTEXITCODE -eq 0) {
    Write-Host "Stopping OpenClaw Gateway scheduled task..." -ForegroundColor Yellow
    & schtasks /End /TN "OpenClaw Gateway" 2>&1 | Out-Null
    Start-Sleep -Seconds 2
}

# Kill any process still holding the port
$portProcess = Get-NetTCPConnection -LocalPort $Port -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty OwningProcess -First 1

if ($portProcess) {
    Write-Host "Port $Port still in use by PID $portProcess. Terminating..." -ForegroundColor Yellow
    Stop-Process -Id $portProcess -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
    Write-Host "Process $portProcess terminated." -ForegroundColor Green
}

# Verify port is now free
$stillInUse = Get-NetTCPConnection -LocalPort $Port -ErrorAction SilentlyContinue
if ($stillInUse) {
    Write-Host "ERROR: Port $Port is still in use. Please check manually." -ForegroundColor Red
    exit 1
}

Write-Host "Port $Port is free. Starting OpenClaw gateway..." -ForegroundColor Cyan
& openclaw gateway

