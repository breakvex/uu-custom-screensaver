param([string]$PythonExecutable)

$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

$releaseDir = '.venv\release'
$venvPython = Join-Path $releaseDir 'Scripts\python.exe'
if (-not $PythonExecutable -and -not (Test-Path $venvPython)) {
    python -m venv $releaseDir
    if ($LASTEXITCODE -ne 0) { throw "Failed to create the build environment" }
}
$python = if ($PythonExecutable) { $PythonExecutable } else { $venvPython }
& $python -c 'import importlib.util, sys; sys.exit(not all(importlib.util.find_spec(p) for p in ("PySide6", "PyInstaller")))'
if ($LASTEXITCODE -ne 0 -and -not $PythonExecutable) {
    & $python -m pip install PySide6-Essentials PyInstaller
    if ($LASTEXITCODE -ne 0) { throw "Failed to install build dependencies" }
}
& $python -c 'from PySide6.QtWidgets import QApplication; import PyInstaller'
if ($LASTEXITCODE -ne 0) { throw "Qt or PyInstaller cannot load in this Python environment" }

& $python -m PyInstaller --noconfirm --clean package.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

Write-Host "打包完成：dist\UU自定义屏保.exe"
