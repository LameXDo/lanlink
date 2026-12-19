$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
python -m pip install -r requirements.txt
python -m PyInstaller --noconfirm --clean --onefile --windowed --name LanLink --distpath . --workpath "$PSScriptRoot\build" --specpath "$PSScriptRoot\build" app.py
Write-Host "Built $PSScriptRoot\LanLink.exe"
