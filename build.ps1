# Standalone Windows build: dist\Z-Siege\Z-Siege.exe
Set-Location $PSScriptRoot
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --windowed --onedir --name Z-Siege `
    --icon assets\icons\app.ico `
    --add-data "assets;assets" main.py
