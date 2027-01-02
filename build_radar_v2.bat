@echo off
REM LEDit Radar 2.0 - production build (future, Stage C).
REM Target: dist\LEDit Radar 2.0.exe  (PySide6 + Qt WebEngine window, native title bar, LEDit icon,
REM remembers size/position, optional tray, splash; the React build is bundled and loaded from disk).
REM
REM Stage A (now) only builds the web interface so it can be checked. The desktop shell
REM (radar_v2\desktop) and the Python bridge are Stage B/C and are NOT implemented yet,
REM so this script does not produce an .exe and does not replace "LEDit Radar.exe".
cd /d "%~dp0radar_v2\frontend"

if not exist node_modules call npm install
call npm run build
if errorlevel 1 (echo Build failed. & pause & exit /b 1)

echo.
echo Web interface built in radar_v2\frontend\dist
echo "LEDit Radar 2.0.exe" is not produced yet: the desktop shell comes after design approval (Stage B/C).
pause
