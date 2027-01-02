@echo off
REM LEDit Radar 2.0 - Stage A visual prototype (development launcher).
REM 1. Copies today's data to %LOCALAPPDATA%\LEDitRadar\radar_v2\snapshot (read-only, outside the repository)
REM 2. Starts the private contacts service on http://127.0.0.1:5176 (loopback only, token protected)
REM 3. Starts the interface on http://127.0.0.1:5174 (this computer only) and opens it in the browser.
REM The current "LEDit Radar.exe" app is not touched and keeps working as before.
cd /d "%~dp0"

where node >nul 2>nul || (echo Node.js is required: https://nodejs.org & pause & exit /b 1)

echo Exporting local data snapshot...
python radar_v2\services\snapshot_export.py
if errorlevel 1 (
  echo Live feed unavailable - trying offline cache.
  python radar_v2\services\snapshot_export.py --offline
)

echo Starting the private contacts service (127.0.0.1:5176)...
start "LEDit Radar contacts service" /min python radar_v2\services\radar_service.py

cd radar_v2\frontend
if not exist node_modules (
  echo Installing interface dependencies, first run only...
  call npm install
)

start "" http://127.0.0.1:5174/
call npm run dev
