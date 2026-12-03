$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "Failed to create the build environment" }
}
$python = '.\.venv\Scripts\python.exe'
& $python -c 'import importlib.util, sys; sys.exit(not all(importlib.util.find_spec(p) for p in ("PySide6", "PyInstaller")))'
if ($LASTEXITCODE -ne 0) {
    & $python -m pip install PySide6 PyInstaller
    if ($LASTEXITCODE -ne 0) { throw "Failed to install build dependencies" }
}

& $python -m PyInstaller --noconfirm --clean --onefile --noconsole `
    --name "UU自定义屏保" --icon "assets\icon.ico" `
    app.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

Write-Host "打包完成：dist\UU自定义屏保.exe"
