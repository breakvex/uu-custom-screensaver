#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"

if [[ "$(uname -s)" != Darwin ]]; then
  echo 'Run this build on macOS.' >&2
  exit 1
fi

venv=.venv/macos
python="$venv/bin/python"
if [[ ! -x "$python" ]]; then
  "${PYTHON:-python3}" -m venv "$venv"
fi
if ! "$python" -c 'from PySide6.QtWidgets import QApplication; import PIL, PyInstaller'; then
  "$python" -m pip install PySide6-Essentials Pillow PyInstaller
fi

"$python" -m unittest -q
"$python" -m PyInstaller --noconfirm --clean macos.spec
codesign --verify --deep --strict dist/UUCustomScreensaver.app
ditto -c -k --sequesterRsrc --keepParent dist/UUCustomScreensaver.app dist/UUCustomScreensaver-macOS.zip
printf '%s\n' 'dist/UUCustomScreensaver.app' 'dist/UUCustomScreensaver-macOS.zip'
