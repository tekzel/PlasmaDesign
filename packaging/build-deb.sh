#!/usr/bin/env bash
set -euo pipefail

# Build an Architecture: all .deb package for PlasmaDesign.
# Usage:
#   ./packaging/build-deb.sh [VERSION] [OUTPUT_DIR]
#
# Examples:
#   ./packaging/build-deb.sh              # derives version from git tag or commit
#   ./packaging/build-deb.sh 1.0.0        # writes dist/plasmadesign_1.0.0_all.deb

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

# Determine package version
if [[ -n "${1:-}" ]]; then
    VERSION="${1#v}"
elif git -C "$REPO_ROOT" describe --tags --exact-match >/dev/null 2>&1; then
    VERSION="$(git -C "$REPO_ROOT" describe --tags --exact-match)"
    VERSION="${VERSION#v}"
else
    DATE_STAMP="$(date -u +%Y%m%d)"
    SHORT_SHA="$(git -C "$REPO_ROOT" rev-parse --short HEAD 2>/dev/null || echo "local")"
    VERSION="0.1.0+git${DATE_STAMP}.${SHORT_SHA}"
fi

# Sanitize version to Debian policy characters [0-9A-Za-z.+~:-]
VERSION="$(echo "$VERSION" | tr -cd '0-9A-Za-z.+~:-')"
if [[ ! "$VERSION" =~ ^[0-9] ]]; then
    VERSION="0.1.0+${VERSION}"
fi

OUT_DIR="${2:-$REPO_ROOT/dist}"
PKG_NAME="plasmadesign"
APP_ID="org.tekzel.plasmadesign"
DEB_FILE="$OUT_DIR/${PKG_NAME}_${VERSION}_all.deb"

STAGE_DIR="$(mktemp -d)"
trap 'rm -rf "$STAGE_DIR"' EXIT

PKG_ROOT="$STAGE_DIR/${PKG_NAME}_${VERSION}_all"
SHARE_DIR="$PKG_ROOT/usr/share/$PKG_NAME"
BIN_DIR="$PKG_ROOT/usr/bin"
APPS_DIR="$PKG_ROOT/usr/share/applications"
ICON_SVG_DIR="$PKG_ROOT/usr/share/icons/hicolor/scalable/apps"
ICON_PNG_DIR="$PKG_ROOT/usr/share/icons/hicolor/128x128/apps"
DOC_DIR="$PKG_ROOT/usr/share/doc/$PKG_NAME"
DEBIAN_DIR="$PKG_ROOT/DEBIAN"

mkdir -p "$SHARE_DIR" "$BIN_DIR" "$APPS_DIR" "$ICON_SVG_DIR" "$ICON_PNG_DIR" "$DOC_DIR" "$DEBIAN_DIR" "$OUT_DIR"

# Copy Python application modules and assets
shopt -s nullglob
for pyfile in "$REPO_ROOT"/*.py; do
    cp "$pyfile" "$SHARE_DIR/"
done
shopt -u nullglob

if [[ -d "$REPO_ROOT/assets" ]]; then
    cp -a "$REPO_ROOT/assets" "$SHARE_DIR/"
fi

for extra in README.md mcp_config.example.json; do
    if [[ -f "$REPO_ROOT/$extra" ]]; then
        cp "$REPO_ROOT/$extra" "$SHARE_DIR/"
    fi
done

if [[ -f "$REPO_ROOT/LICENSE" ]]; then
    cp "$REPO_ROOT/LICENSE" "$DOC_DIR/copyright"
fi

# Install CLI wrappers in /usr/bin
cat > "$BIN_DIR/plasmadesign" <<'EOF'
#!/usr/bin/env bash
exec python3 /usr/share/plasmadesign/main.py "$@"
EOF

cat > "$BIN_DIR/plasmadesign-mcp" <<'EOF'
#!/usr/bin/env bash
exec python3 /usr/share/plasmadesign/mcp_server.py "$@"
EOF

chmod 0755 "$BIN_DIR/plasmadesign" "$BIN_DIR/plasmadesign-mcp"

# Install icons
cp "$REPO_ROOT/assets/plasmadesign.svg" "$ICON_SVG_DIR/${APP_ID}.svg"

QT_QPA_PLATFORM=offscreen python3 - "$REPO_ROOT/assets/plasmadesign.svg" "$ICON_PNG_DIR/${APP_ID}.png" <<'PYEOF' 2>/dev/null || true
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

# Remove empty PNG dir if offscreen Qt was unavailable during build
if [[ ! -f "$ICON_PNG_DIR/${APP_ID}.png" ]]; then
    rmdir "$ICON_PNG_DIR" 2>/dev/null || true
    rmdir "$PKG_ROOT/usr/share/icons/hicolor/128x128" 2>/dev/null || true
fi

# Install system-wide desktop entry
cat > "$APPS_DIR/${APP_ID}.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=PlasmaDesign
GenericName=KDE Plasma 6 Theme Designer
Comment=Interactive KDE Plasma 6 theme designer, installer, and packager
Exec=/usr/bin/plasmadesign
Icon=${APP_ID}
Terminal=false
Categories=Settings;DesktopSettings;Qt;KDE;
StartupNotify=true
StartupWMClass=${APP_ID}
EOF

# Calculate installed size in KiB
INSTALLED_SIZE="$(du -sk "$PKG_ROOT/usr" | awk '{print $1}')"

# Write DEBIAN/control
cat > "$DEBIAN_DIR/control" <<EOF
Package: ${PKG_NAME}
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: all
Installed-Size: ${INSTALLED_SIZE}
Maintainer: Michael <tekzel@users.noreply.github.com>
Homepage: https://github.com/tekzel/PlasmaDesign
Depends: python3 (>= 3.10), python3-pyqt5 | python3-pyside6.qtwidgets | python3-pyside6.qtcore
Recommends: plasma-workspace
Description: Interactive KDE Plasma 6 theme designer, installer, and packager
 PlasmaDesign is a native Qt interactive KDE Plasma 6 theme designer, live OS
 installer, and portable theme packager with built-in Model Context Protocol
 (MCP) support via /usr/bin/plasmadesign-mcp.
EOF

# Write postinst / postrm hooks to refresh desktop & icon caches cleanly
cat > "$DEBIAN_DIR/postinst" <<'EOF'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -f -t /usr/share/icons/hicolor || true
fi
exit 0
EOF

cat > "$DEBIAN_DIR/postrm" <<'EOF'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -f -t /usr/share/icons/hicolor || true
fi
exit 0
EOF

chmod 0755 "$DEBIAN_DIR/postinst" "$DEBIAN_DIR/postrm"

# Normalize permissions across staged tree
find "$PKG_ROOT" -type d -exec chmod 0755 {} +
find "$SHARE_DIR" -type f -exec chmod 0644 {} +
chmod 0755 "$SHARE_DIR/main.py" "$SHARE_DIR/mcp_server.py"
chmod 0644 "$APPS_DIR/${APP_ID}.desktop" "$ICON_SVG_DIR/${APP_ID}.svg" "$DEBIAN_DIR/control"
if [[ -f "$DOC_DIR/copyright" ]]; then
    chmod 0644 "$DOC_DIR/copyright"
fi
if [[ -f "$ICON_PNG_DIR/${APP_ID}.png" ]]; then
    chmod 0644 "$ICON_PNG_DIR/${APP_ID}.png"
fi

# Build .deb with root:root ownership inside the archive
dpkg-deb --root-owner-group --build "$PKG_ROOT" "$DEB_FILE"

echo ""
echo "Built Debian package: $DEB_FILE"
