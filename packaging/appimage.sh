#!/usr/bin/env bash
# Monta o GenieDark-x86_64.AppImage a partir da pasta gerada pelo PyInstaller.
# Uso: packaging/appimage.sh <pasta dist/GenieDark> <saida.AppImage> [appimagetool]
set -euo pipefail
SRC="$(readlink -f "$1")"
OUT="$(readlink -f "$(dirname "$2")")/$(basename "$2")"
HERE="$(cd "$(dirname "$0")" && pwd)"
TOOL="${3:-}"
WORK="$(mktemp -d)"
APPDIR="$WORK/GenieDark.AppDir"
mkdir -p "$APPDIR/usr/lib" "$APPDIR/usr/share/applications" "$APPDIR/usr/share/icons/hicolor/256x256/apps"
cp -a "$SRC" "$APPDIR/usr/lib/geniedark"

cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
# Abre o app. Com --mcp (ou qualquer opção de linha de comando) usa o genie-cli.
HERE="$(dirname "$(readlink -f "$0")")"
case "${1:-}" in
  --mcp|--port|--host|--demo|--help|-h) exec "$HERE/usr/lib/geniedark/genie-cli" "$@" ;;
  *) exec "$HERE/usr/lib/geniedark/GenieDark" "$@" ;;
esac
EOF
chmod +x "$APPDIR/AppRun"

cat > "$APPDIR/geniedark.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Genie Dark
Comment=Automação de canais dark do YouTube
Exec=AppRun
Icon=geniedark
Categories=AudioVideo;Video;
Terminal=false
EOF
cp "$APPDIR/geniedark.desktop" "$APPDIR/usr/share/applications/"

python3 - "$HERE/icon.png" "$APPDIR/geniedark.png" <<'EOF'
import sys
from PIL import Image
Image.open(sys.argv[1]).resize((256, 256)).save(sys.argv[2])
EOF
cp "$APPDIR/geniedark.png" "$APPDIR/usr/share/icons/hicolor/256x256/apps/geniedark.png"
ln -s geniedark.png "$APPDIR/.DirIcon"

if [ -z "$TOOL" ]; then
  TOOL="$WORK/appimagetool"
  curl -sSL -o "$TOOL" https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage
fi
chmod +x "$TOOL"
# --appimage-extract-and-run: funciona mesmo sem FUSE (ex.: em CI e contêineres)
ARCH=x86_64 "$TOOL" --appimage-extract-and-run --no-appstream "$APPDIR" "$OUT"
rm -rf "$WORK"
echo "AppImage pronto: $OUT"
