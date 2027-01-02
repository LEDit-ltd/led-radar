@echo off
REM Builds "dist\LEDit Radar.exe" - give this single file to the salesmen.
cd /d "%~dp0"
python -m pip install --upgrade pyinstaller
python -m PyInstaller --noconfirm --onefile --windowed --name "LEDit Radar" --icon assets\ledit.ico --add-data "assets;assets" --hidden-import main_app desktop_app.py
echo.
echo Done: dist\LEDit Radar.exe
pause
