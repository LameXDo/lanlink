$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
python -m pip install -r requirements.txt
$pythonRoot = python -c 'import sys; print(sys.base_prefix)'
$compat = Join-Path $pythonRoot 'abi3t-compat\python3t.dll'
$extra = @()
if (Test-Path $compat) {
    $extra = @('--add-binary', "$compat;.")
}
python -m PyInstaller --noconfirm --clean --onefile --windowed --name LanLink @extra --distpath . --workpath "$PSScriptRoot\build" --specpath "$PSScriptRoot\build" app.py
Write-Host "Built $PSScriptRoot\LanLink.exe"
