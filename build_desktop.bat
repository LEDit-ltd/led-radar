@echo off
REM Builds "dist\LED Radar.exe" - give this single file to the salesmen.
REM Before building, set DEFAULT_FEED_URL in desktop_app.py to your GitHub Pages address.
python -m pip install --upgrade pyinstaller
python -m PyInstaller --noconfirm --onefile --windowed --name "LED Radar" desktop_app.py
echo.
echo Done: dist\LED Radar.exe
pause
