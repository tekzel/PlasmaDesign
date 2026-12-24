#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_ID="org.tekzel.plasmadesign"
ICON_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"
APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"

mkdir -p "$ICON_DIR" "$APPS_DIR"
cp "$SCRIPT_DIR/assets/plasmadesign.svg" "$ICON_DIR/${APP_ID}.svg"

cat > "$APPS_DIR/${APP_ID}.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=PlasmaDesign
GenericName=KDE Plasma 6 Theme Designer
Comment=Interactive KDE Plasma 6 theme designer, installer, and packager
Exec=python3 "$SCRIPT_DIR/main.py"
Path=$SCRIPT_DIR
Icon=${APP_ID}
Terminal=false
Categories=Settings;DesktopSettings;Qt;KDE;
StartupNotify=true
StartupWMClass=${APP_ID}
EOF

chmod 644 "$APPS_DIR/${APP_ID}.desktop"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t "${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor" >/dev/null 2>&1 || true
fi
if command -v kbuildsycoca6 >/dev/null 2>&1; then
    kbuildsycoca6 --noincremental >/dev/null 2>&1 || true
fi

echo "Installed PlasmaDesign icon and launcher entry:"
echo "  Icon:    $ICON_DIR/${APP_ID}.svg"
echo "  Desktop: $APPS_DIR/${APP_ID}.desktop"
