#!/usr/bin/env bash
# Build Searchery.AppImage (Linux, x86_64). Run from the repository root:
#   desktop/build_appimage.sh
# Needs a Python environment with requirements.txt, desktop/requirements.txt
# and CPU-only PyTorch installed (see desktop/README.md).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="${WORK:-$ROOT/build}"
OUT="${OUT:-$ROOT/dist}"
PYTHON="${PYTHON:-python3}"

# Searchery Photos lives in its own repository, linked here as a submodule.
if [ ! -f "$ROOT/photos/app.py" ]; then
  git -C "$ROOT" submodule update --init photos
fi

"$PYTHON" -m PyInstaller --noconfirm --log-level WARN \
  --distpath "$WORK/pyinstaller-dist" --workpath "$WORK/pyinstaller" "$ROOT/desktop/searchery.spec"

APPDIR="$WORK/Searchery.AppDir"
rm -rf "$APPDIR" && mkdir -p "$APPDIR/usr/lib" "$APPDIR/usr/share/icons/hicolor/256x256/apps"
cp -a "$WORK/pyinstaller-dist/searchery" "$APPDIR/usr/lib/searchery"
cp "$ROOT/desktop/searchery.png" "$APPDIR/searchery.png"
cp "$ROOT/desktop/searchery.png" "$APPDIR/usr/share/icons/hicolor/256x256/apps/searchery.png"
cat > "$APPDIR/searchery.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=Searchery
Comment=Search your documents and photos with AI, privately on your computer
Exec=searchery
Icon=searchery
Categories=Utility;Office;
Keywords=search;documents;photos;pdf;ai;
StartupWMClass=searchery
DESKTOP
cat > "$APPDIR/AppRun" <<'APPRUN'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/lib/searchery/searchery" "$@"
APPRUN
chmod +x "$APPDIR/AppRun"

# An AppImage is the AppImage runtime followed by a squashfs image of the
# AppDir. Built by hand rather than with appimagetool because appimagetool
# only makes zstd images, and older tools such as AppImageLauncher can read
# only zlib (gzip) and xz. Needs squashfs-tools (mksquashfs).
RUNTIME="$WORK/runtime-x86_64"
if [ ! -s "$RUNTIME" ]; then
  curl -fsSL -o "$RUNTIME" https://github.com/AppImage/type2-runtime/releases/download/continuous/runtime-x86_64
fi
mkdir -p "$OUT"
mksquashfs "$APPDIR" "$WORK/app.squashfs" -root-owned -noappend -comp gzip -quiet
cat "$RUNTIME" "$WORK/app.squashfs" > "$OUT/Searchery-x86_64.AppImage"
chmod +x "$OUT/Searchery-x86_64.AppImage"
rm -f "$WORK/app.squashfs"
ls -lh "$OUT/Searchery-x86_64.AppImage"
