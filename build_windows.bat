@echo off
setlocal
set PYINSTALLER_CONFIG_DIR=%CD%\.pyinstaller-cache
python -m PyInstaller --noconfirm --clean --onefile --windowed --name ASBS app.py
if errorlevel 1 exit /b 1
echo Windows application created at dist\ASBS.exe
