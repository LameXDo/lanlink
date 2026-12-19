$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

if (-not (Test-Path (Join-Path $PSScriptRoot 'LanLink.exe'))) {
    & (Join-Path $PSScriptRoot 'build.ps1')
}

$compiler = (Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source
if (-not $compiler) {
    $paths = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe'),
        (Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe')
    )
    $compiler = $paths | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $compiler) {
    throw 'Install Inno Setup 6 from https://jrsoftware.org/inno-setup/downloads'
}

& $compiler (Join-Path $PSScriptRoot 'LanLink.iss')
if ($LASTEXITCODE -ne 0) { throw "Installer build failed (exit $LASTEXITCODE)" }
Write-Host "Built $PSScriptRoot\LanLink-Setup.exe"
