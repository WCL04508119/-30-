@echo off
REM OpenClaw Gateway Restart Script (Batch version)
REM Stops any existing gateway instance and starts a fresh one.
REM Usage: scripts\restart-gateway.bat

echo Stopping existing OpenClaw gateway instances...

REM Try openclaw stop
openclaw gateway stop >nul 2>&1
timeout /t 2 /nobreak >nul

REM Try stopping scheduled task
schtasks /End /TN "OpenClaw Gateway" >nul 2>&1
timeout /t 2 /nobreak >nul

REM Kill any process on port 18789
for /f "tokens=5" %%a in ('netstat -aon ^| findstr ":18789 "') do (
    echo Killing process %%a on port 18789...
    taskkill /PID %%a /F >nul 2>&1
)
timeout /t 2 /nobreak >nul

REM Verify port is free
netstat -aon | findstr ":18789 " >nul 2>&1
if %ERRORLEVEL% == 0 (
    echo ERROR: Port 18789 is still in use. Please check manually.
    pause
    exit /b 1
)

echo Port 18789 is free. Starting OpenClaw gateway...
openclaw gateway
