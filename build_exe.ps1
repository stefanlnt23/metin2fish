$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $projectRoot

python -m PyInstaller `
  --noconfirm `
  --clean `
  --windowed `
  --name "Fish-it" `
  run.py

Write-Host ""
Write-Host "Build complete."
Write-Host "EXE folder: $projectRoot\dist\Fish-it"
