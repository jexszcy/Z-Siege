# Standalone Windows build: dist\Z-Siege\Z-Siege.exe
Set-Location $PSScriptRoot
.\.venv\Scripts\pyinstaller.exe --noconfirm --windowed --onedir --name Z-Siege `
    --icon assets\icons\app.ico `
    --add-data "assets;assets" main.py
