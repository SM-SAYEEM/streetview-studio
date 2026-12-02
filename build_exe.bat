@echo off
setlocal
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo Python is required to build StreetView Studio.
    exit /b 1
)

python -c "import PyInstaller" >nul 2>nul
if errorlevel 1 (
    echo PyInstaller not found. Installing it for the current Python...
    python -m pip install pyinstaller
    if errorlevel 1 (
        echo Failed to install PyInstaller.
        exit /b 1
    )
)

python -m PyInstaller --onefile --noconsole --name "StreetViewStudio" --copy-metadata streetlevel --add-data "studio;studio" --hidden-import control_window --hidden-import control_core --hidden-import ui_bridge --hidden-import instance_probe --noconfirm --clean server.py
if errorlevel 1 (
    echo Build failed.
    exit /b 1
)

if not exist "dist\StreetViewStudio.exe" (
    echo Build finished but dist\StreetViewStudio.exe was not created.
    exit /b 1
)

echo Build successful: dist\StreetViewStudio.exe
