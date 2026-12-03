@echo off
setlocal
cd /d "%~dp0"
python -m PyInstaller --noconfirm --clean --windowed --onefile --name Workspace --icon "assets\workspace.ico" --add-data "ui\index.html;ui" --add-data "ui\empty.json;ui" --add-data "ui\model.js;ui" --add-data "assets;assets" main.py
if errorlevel 1 (echo Build failed. & pause & exit /b 1)
echo Built: dist\Workspace.exe
pause
