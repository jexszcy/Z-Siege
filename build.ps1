# Standalone Windows build: dist\Guntroller\Guntroller.exe
Set-Location $PSScriptRoot
.\.venv\Scripts\pyinstaller.exe --noconfirm --windowed --onedir --name Guntroller `
    --add-data "assets;assets" --add-data "maps/map_data;maps/map_data" main.py
