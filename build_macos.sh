#!/bin/sh
set -eu

export PYINSTALLER_CONFIG_DIR="$(pwd)/.pyinstaller-cache"

python3 -m PyInstaller \
  --noconfirm \
  --clean \
  --windowed \
  --name ASBS \
  app.py

echo "macOS application created at dist/ASBS.app"
