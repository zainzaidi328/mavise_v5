@echo off
color 0D
title MAVISE AI - PUBLIC DEMO (Cloudflare Tunnel)
echo =========================================================
echo    MAVISE AI - PUBLIC DEMO LAUNCHER
echo    Backend + free public URL via Cloudflare Tunnel
echo =========================================================
echo.

cd /d "%~dp0"

set DB_HOST=localhost
set DB_PORT=5432
set DB_NAME=mavise
set DB_USER=postgres
set DB_PASSWORD=postgres

set CLOUDFLARED=%LOCALAPPDATA%\cloudflared\cloudflared.exe
if not exist "%CLOUDFLARED%" (
    echo [Downloading cloudflared - one time only...]
    mkdir "%LOCALAPPDATA%\cloudflared" 2>nul
    curl -sL -o "%CLOUDFLARED%" "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe"
)

echo [Clearing port 8000 if already in use...]
for /f "tokens=5" %%a in ('netstat -ano ^| findstr :8000 ^| findstr LISTENING') do taskkill /PID %%a /F >nul 2>&1

echo [1/2] Starting backend on http://127.0.0.1:8000 ...
start "MAVISE Backend" cmd /k python -m uvicorn api.main:app --host 127.0.0.1 --port 8000 --timeout-keep-alive 300

echo [2/2] Starting Cloudflare tunnel...
echo.
echo   YOUR PUBLIC URL will appear in a box below
echo   (looks like https://xxxx.trycloudflare.com)
echo   Share that link - the full app runs on it.
echo   It changes each time you restart this window.
echo.
"%CLOUDFLARED%" tunnel --url http://127.0.0.1:8000

pause
