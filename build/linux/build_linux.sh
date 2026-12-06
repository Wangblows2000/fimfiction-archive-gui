#!/bin/sh
# Builds dist-linux/FAG-linux-x86_64 (single file) and FAG-x86_64.AppImage
set -e
cd "$(dirname "$0")/../.."
pip install -r requirements.txt
FFA_EXE_NAME=FAG-linux-x86_64 pyinstaller --noconfirm --clean --distpath dist-linux build/FimfictionArchive.spec
rm -rf /tmp/AppDir && mkdir -p /tmp/AppDir/usr/bin
cp dist-linux/FAG-linux-x86_64 /tmp/AppDir/usr/bin/fimfiction-archive
cp build/linux/AppRun build/linux/fimfiction-archive.desktop /tmp/AppDir/ && chmod +x /tmp/AppDir/AppRun
cp assets/icons/app.png /tmp/AppDir/fimfiction-archive.png
ARCH=x86_64 "${APPIMAGETOOL:-appimagetool}" /tmp/AppDir dist-linux/FAG-x86_64.AppImage
