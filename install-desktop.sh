#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_ID="org.tekzel.plasmadesign"
DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}"
ICON_DIR="$DATA_DIR/icons/hicolor/scalable/apps"
ICON_PNG_DIR="$DATA_DIR/icons/hicolor/128x128/apps"
APPS_DIR="$DATA_DIR/applications"

mkdir -p "$ICON_DIR" "$ICON_PNG_DIR" "$APPS_DIR"
cp "$SCRIPT_DIR/assets/plasmadesign.svg" "$ICON_DIR/${APP_ID}.svg"

# Also render a 128x128 PNG fallback for icon caches / launchers that prefer raster icons
QT_QPA_PLATFORM=offscreen python3 - "$SCRIPT_DIR/assets/plasmadesign.svg" "$ICON_PNG_DIR/${APP_ID}.png" <<'PYEOF' 2>/dev/null || true
import sys
try:
    from PySide6 import QtWidgets, QtGui
except ImportError:
    from PyQt5 import QtWidgets, QtGui
app = QtWidgets.QApplication([])
ic = QtGui.QIcon(sys.argv[1])
if not ic.isNull():
    ic.pixmap(128, 128).save(sys.argv[2])
PYEOF

cat > "$APPS_DIR/${APP_ID}.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=PlasmaDesign
GenericName=KDE Plasma 6 Theme Designer
Comment=Interactive KDE Plasma 6 theme designer, installer, and packager
Exec=python3 "$SCRIPT_DIR/main.py"
Path=$SCRIPT_DIR
Icon=$ICON_DIR/${APP_ID}.svg
Terminal=false
Categories=Settings;DesktopSettings;Qt;KDE;
StartupNotify=true
StartupWMClass=${APP_ID}
EOF

chmod 644 "$APPS_DIR/${APP_ID}.desktop"

# Clear Plasma's icon cache and rebuild KDE's service index so the panel picks up the icon immediately
rm -f "${XDG_CACHE_HOME:-$HOME/.cache}/icon-cache.kcache" 2>/dev/null || true

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t "$DATA_DIR/icons/hicolor" >/dev/null 2>&1 || true
fi
if command -v kbuildsycoca6 >/dev/null 2>&1; then
    kbuildsycoca6 --noincremental >/dev/null 2>&1 || true
fi

echo "Installed PlasmaDesign icon and launcher entry:"
echo "  Icon:    $ICON_DIR/${APP_ID}.svg"
echo "  Desktop: $APPS_DIR/${APP_ID}.desktop"
