#!/usr/bin/env bash
# Сборка AstralMacro-Setup.exe (Windows-установщик) на Linux/macOS/Windows (Git Bash).
# Нужно: go 1.22+, python3 с Pillow (pip install pillow), zip.
set -euo pipefail
cd "$(dirname "$0")/.."
VERSION="${1:-$(sed -n 's/^APP_VERSION = "\(.*\)"/\1/p' src/AstralMacro/AstralMacro.pyw | head -1)}"
G=installer/go
rm -f "$G/payload.zip"
( cd src/AstralMacro && zip -q -r -9 "../../$G/payload.zip" . -x "*.pyc" "__pycache__/*" ".runtime/venv/*" ".runtime/shots/*" ".runtime/crash.log" )
cp installer/installer.ps1 "$G/installer.ps1"
mkdir -p "$G/assets"
cp src/AstralMacro/.runtime/assets/logo_256.png src/AstralMacro/.runtime/assets/logo_64.png "$G/assets/"
python3 installer/make_syso.py src/AstralMacro/.runtime/assets/logo_256.png "$G/rsrc_windows_amd64.syso"
sed -i "s/^const version = .*/const version = \"$VERSION\"/" "$G/main.go"
mkdir -p dist
( cd "$G" && GOOS=windows GOARCH=amd64 go build -trimpath -ldflags "-H windowsgui -s -w" -o "../../dist/AstralMacro-Setup.exe" . )
echo "Готово: dist/AstralMacro-Setup.exe ($VERSION)"
