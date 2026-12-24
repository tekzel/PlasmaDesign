#!/usr/bin/env python3
"""
PlasmaDesign — Interactive KDE Plasma 6 Theme Designer (with live MCP control).
Launch: python3 main.py
"""

from __future__ import annotations

import configparser
import copy
import os
import re
import sys
from typing import Any, Dict, Optional

APP_DIR = os.path.dirname(os.path.abspath(__file__))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from inspector_panel import InspectorPanel
from ipc_bridge import create_gui_ipc_server, load_shared_state, save_shared_state
from mcp_server import WALLPAPER_NAMES, compute_contrast_report, validate_updates
from md_exporter import export_markdown
from preview_canvas import PlasmaPreviewCanvas
from qt_compat import QT_BACKEND, QtCore, QtGui, QtWidgets, exec_app, exec_dialog
from theme_builder import install_theme_to_host, package_theme_archive, theme_slug
from theme_model import ELEMENT_DEFINITIONS, ThemeSpec, build_presets


DOCUMENTS_DIR = os.path.expanduser("~/Documents")


class MarkdownPreviewDialog(QtWidgets.QDialog):
    def __init__(self, md_text: str, on_export_cb, parent=None):
        super().__init__(parent)
        self.setWindowTitle("PlasmaDesign — Generated Markdown Specification")
        self.resize(780, 620)
        self._md_text = md_text

        lay = QtWidgets.QVBoxLayout(self)
        self.edit = QtWidgets.QPlainTextEdit(md_text)
        self.edit.setReadOnly(True)
        mono = QtGui.QFont("Monospace")
        mono.setPointSize(9)
        self.edit.setFont(mono)
        lay.addWidget(self.edit, 1)

        btns = QtWidgets.QHBoxLayout()
        copy_btn = QtWidgets.QPushButton("Copy to Clipboard")
        copy_btn.clicked.connect(self._copy)
        save_btn = QtWidgets.QPushButton("Save Markdown File…")
        save_btn.setStyleSheet("background-color: #2471A3; color: white; font-weight: bold; padding: 6px 12px; border-radius: 5px;")
        save_btn.clicked.connect(lambda: (on_export_cb(), self.accept()))
        close_btn = QtWidgets.QPushButton("Close")
        close_btn.clicked.connect(self.close)
        btns.addWidget(copy_btn)
        btns.addStretch(1)
        btns.addWidget(save_btn)
        btns.addWidget(close_btn)
        lay.addLayout(btns)

    def _copy(self):
        QtWidgets.QApplication.clipboard().setText(self._md_text)
        QtWidgets.QMessageBox.information(self, "Copied", "Markdown specification copied to clipboard.")


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"PlasmaDesign — KDE Plasma 6 Theme Designer ({QT_BACKEND})")
        self.resize(1340, 840)

        self.presets = build_presets()
        self.spec: ThemeSpec = copy.deepcopy(self.presets["Obsidian Glass (Dark)"])
        initial_elem = "button"
        initial_wall = "Dark Nebula"

        # Restore shared state if edited previously (including via headless MCP)
        shared = load_shared_state()
        if shared and isinstance(shared.get("spec"), dict):
            try:
                self.spec = ThemeSpec.from_dict(shared["spec"])
                initial_elem = shared.get("selected_element", "button")
                initial_wall = shared.get("wallpaper", "Dark Nebula")
            except Exception:
                pass

        self._build_toolbar()

        splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        self.canvas = PlasmaPreviewCanvas(self.spec)
        self.canvas.set_wallpaper(initial_wall)
        self.canvas.set_selected_element(initial_elem)
        self.inspector = InspectorPanel(self.spec)
        self.inspector.select_element(initial_elem)

        self.wall_combo.blockSignals(True)
        idx = self.wall_combo.findText(initial_wall)
        if idx >= 0:
            self.wall_combo.setCurrentIndex(idx)
        self.wall_combo.blockSignals(False)

        self.preset_combo.blockSignals(True)
        for p_idx, (p_key, p_spec) in enumerate(self.presets.items()):
            if p_spec.name.lower() == self.spec.name.lower():
                self.preset_combo.setCurrentIndex(p_idx)
                break
        self.preset_combo.blockSignals(False)

        splitter.addWidget(self.canvas)
        splitter.addWidget(self.inspector)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([820, 500])
        self.setCentralWidget(splitter)

        # Wire UI interactions
        self.canvas.elementSelected.connect(self._on_canvas_selected)
        self.inspector.elementPickedFromList.connect(self._on_list_selected)
        self.inspector.specChanged.connect(self._on_spec_changed)
        self.inspector.installRequested.connect(self.install_theme_to_os)
        self.inspector.packageRequested.connect(self.package_theme_file)

        # Start Live MCP IPC Bridge (private per-user Unix socket)
        self.ipc_server = create_gui_ipc_server(self._handle_mcp_command, parent=self)
        self._mcp_badge = QtWidgets.QLabel()
        self._set_mcp_badge(active=self.ipc_server._active)
        self.statusBar().addPermanentWidget(self._mcp_badge)
        self.statusBar().showMessage(
            "Tip: Click any UI element to customize colors, radii & opacity — drag the active titlebar (or Alt+drag) to move the window!"
        )
        self._persist_shared_state()

    def _set_mcp_badge(self, active: bool, pulse_text: str = ""):
        if pulse_text:
            self._mcp_badge.setText(f"  {pulse_text}  ")
            self._mcp_badge.setStyleSheet(
                "background-color: #22C55E; color: #052E16; font-weight: bold; border-radius: 5px; padding: 2px 6px;"
            )
            QtCore.QTimer.singleShot(1800, lambda: self._set_mcp_badge(active=self.ipc_server._active))
        elif active:
            self._mcp_badge.setText("  MCP Bridge: Ready  ")
            self._mcp_badge.setStyleSheet(
                "background-color: #0F2942; color: #38BDF8; border: 1px solid #38BDF8; font-weight: bold; border-radius: 5px; padding: 2px 6px;"
            )
        else:
            self._mcp_badge.setText("  MCP Bridge: Secondary Window  ")
            self._mcp_badge.setStyleSheet("color: #94A3B8; padding: 2px 6px;")

    def _build_toolbar(self):
        tb = QtWidgets.QToolBar("Main Controls")
        tb.setMovable(False)
        tb.setIconSize(QtCore.QSize(18, 18))
        self.addToolBar(tb)

        tb.addWidget(QtWidgets.QLabel("  Starter Preset: "))
        self.preset_combo = QtWidgets.QComboBox()
        self.preset_combo.addItems(list(self.presets.keys()))
        self.preset_combo.currentTextChanged.connect(self._apply_preset)
        tb.addWidget(self.preset_combo)

        tb.addSeparator()
        tb.addWidget(QtWidgets.QLabel("  Wallpaper Backdrop: "))
        self.wall_combo = QtWidgets.QComboBox()
        self.wall_combo.addItems(list(PlasmaPreviewCanvas.WALLPAPERS.keys()))
        self.wall_combo.currentTextChanged.connect(self._on_wallpaper_changed)
        tb.addWidget(self.wall_combo)

        tb.addSeparator()
        self.chk_overlay = QtWidgets.QCheckBox("Selection Guides")
        self.chk_overlay.setChecked(True)
        self.chk_overlay.toggled.connect(self._toggle_overlays)
        tb.addWidget(self.chk_overlay)

        tb.addSeparator()
        act_reset_win = tb.addAction("Reset Window")
        act_reset_win.setToolTip("Reset the simulated active window to its default position")
        act_reset_win.triggered.connect(self._reset_window_position)

        spacer = QtWidgets.QWidget()
        spacer.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred)
        tb.addWidget(spacer)

        act_load = tb.addAction("Open Project (.json)")
        act_load.triggered.connect(self.load_project)
        act_save = tb.addAction("Save Project (.json)")
        act_save.triggered.connect(self.save_project)

    def _persist_shared_state(self):
        save_shared_state(self.spec.to_dict(), self.canvas.selected_element, self.canvas.wallpaper_name)

    def _on_canvas_selected(self, key: str):
        self.inspector.select_element(key)
        self._persist_shared_state()

    def _on_list_selected(self, key: str):
        self.canvas.set_selected_element(key, emit_signal=False)
        self._persist_shared_state()

    def _on_wallpaper_changed(self, w: str):
        self.canvas.set_wallpaper(w)
        self._persist_shared_state()

    def _toggle_overlays(self, checked: bool):
        self.canvas.show_overlays = checked
        self.canvas.update()

    def _reset_window_position(self):
        self.canvas.reset_window_position()
        self.statusBar().showMessage("Reset simulated window position.", 2500)

    def _apply_preset(self, preset_name: str):
        if preset_name not in self.presets:
            return
        self.spec = copy.deepcopy(self.presets[preset_name])
        self.canvas.set_spec(self.spec)
        self.inspector.set_spec(self.spec)
        if self.spec.polarity == "Light":
            self.wall_combo.setCurrentText("Nordic Daylight")
        elif "Espresso" in preset_name:
            self.wall_combo.setCurrentText("Warm Dusk")
        else:
            self.wall_combo.setCurrentText("Dark Nebula")
        self._persist_shared_state()
        self.statusBar().showMessage(f"Loaded preset: {preset_name}", 4000)

    def _on_spec_changed(self):
        self.canvas.update()
        self._persist_shared_state()

    # ---------- Live MCP Command Handler (runs on Qt main thread) ----------
    def _handle_mcp_command(self, action: str, params: Dict[str, Any]) -> Dict[str, Any]:
        if action == "get_state":
            return {
                "ok": True,
                "gui_connected": True,
                "selected_element": self.canvas.selected_element,
                "wallpaper": self.canvas.wallpaper_name,
                "spec": self.spec.to_dict(),
                "contrast_report": compute_contrast_report(self.spec),
            }

        if action == "apply_preset":
            name = params.get("name", "")
            matched = None
            for k in self.presets:
                if k.lower() == name.lower() or name.lower() in k.lower():
                    matched = k
                    break
            if not matched:
                return {"ok": False, "error": f"Preset '{name}' not found. Available: {list(self.presets.keys())}"}
            self.preset_combo.blockSignals(True)
            idx = self.preset_combo.findText(matched)
            if idx >= 0:
                self.preset_combo.setCurrentIndex(idx)
            self.preset_combo.blockSignals(False)
            self._apply_preset(matched)
            self._set_mcp_badge(True, f"MCP: Applied {matched}")
            return {"ok": True, "gui_connected": True, "applied_preset": matched, "spec": self.spec.to_dict()}

        if action == "select_element":
            key = params.get("element", "")
            if key not in ELEMENT_DEFINITIONS:
                return {"ok": False, "error": f"Unknown element '{key}'. Valid: {list(ELEMENT_DEFINITIONS.keys())}"}
            self.canvas.set_selected_element(key, emit_signal=False)
            self.inspector.select_element(key)
            self._persist_shared_state()
            self._set_mcp_badge(True, f"MCP: Selected {key}")
            return {"ok": True, "gui_connected": True, "selected_element": key, "definition": ELEMENT_DEFINITIONS[key]}

        if action == "update_theme":
            updates = params.get("updates", {})
            if not isinstance(updates, dict):
                return {"ok": False, "error": "'updates' must be an object."}
            cleaned, errors = validate_updates(self.spec, updates)
            if errors:
                return {"ok": False, "errors": errors}
            for k, v in cleaned.items():
                setattr(self.spec, k, v)
            self.inspector.set_spec(self.spec)
            self.canvas.set_spec(self.spec)
            self._persist_shared_state()
            summary = ", ".join(list(cleaned.keys())[:3])
            if len(cleaned) > 3:
                summary += f" +{len(cleaned) - 3}"
            self._set_mcp_badge(True, f"MCP: Updated {summary}")
            self.statusBar().showMessage(f"AI updated theme via MCP: {', '.join(cleaned.keys())}", 5000)
            return {
                "ok": True,
                "gui_connected": True,
                "updated_fields": list(cleaned.keys()),
                "contrast_report": compute_contrast_report(self.spec),
            }

        if action == "set_concentric_radii":
            base = int(params.get("base_radius", 10))
            self.spec.apply_concentric_scale(base)
            self.inspector.set_spec(self.spec)
            self.canvas.set_spec(self.spec)
            self._persist_shared_state()
            self._set_mcp_badge(True, f"MCP: Radii Scale {base}px")
            radii = {k: v for k, v in self.spec.to_dict().items() if k.startswith("radius_")}
            return {"ok": True, "gui_connected": True, "base_radius": base, "radii": radii}

        if action == "set_wallpaper":
            wall = params.get("wallpaper", "")
            if wall not in WALLPAPER_NAMES:
                return {"ok": False, "error": f"Unknown wallpaper '{wall}'. Available: {WALLPAPER_NAMES}"}
            self.wall_combo.setCurrentText(wall)
            self._set_mcp_badge(True, f"MCP: Backdrop {wall}")
            return {"ok": True, "gui_connected": True, "wallpaper": wall}

        if action == "capture_screenshot":
            out_path = params.get("output_path") or os.path.expanduser("~/.cache/plasmadesign-preview.png")
            out_path = os.path.expanduser(out_path)
            os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
            prev_overlays = self.canvas.show_overlays
            self.canvas.show_overlays = bool(params.get("show_overlays", False))
            self.canvas.repaint()
            pm = self.canvas.grab()
            self.canvas.show_overlays = prev_overlays
            self.canvas.update()
            ok = pm.save(out_path, "PNG")
            if not ok:
                return {"ok": False, "error": f"Failed to save PNG to {out_path}"}
            self._set_mcp_badge(True, "MCP: Captured Preview")
            return {"ok": True, "gui_connected": True, "path": out_path, "width": pm.width(), "height": pm.height()}

        if action == "export_markdown":
            out_path = params.get("output_path") or self._default_filename("md")
            out_path = os.path.expanduser(out_path)
            os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
            md = export_markdown(self.spec)
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(md)
            self._set_mcp_badge(True, "MCP: Exported .md")
            self.statusBar().showMessage(f"MCP exported Markdown spec to {out_path}", 6000)
            return {"ok": True, "gui_connected": True, "path": out_path, "bytes": len(md.encode("utf-8"))}

        if action == "save_project":
            out_path = os.path.expanduser(params["path"])
            os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
            self.spec.save_json(out_path)
            self._set_mcp_badge(True, "MCP: Saved Project")
            return {"ok": True, "gui_connected": True, "path": out_path}

        if action == "load_project":
            in_path = os.path.expanduser(params["path"])
            self.spec = ThemeSpec.load_json(in_path)
            self.canvas.set_spec(self.spec)
            self.inspector.set_spec(self.spec)
            self._persist_shared_state()
            self._set_mcp_badge(True, "MCP: Loaded Project")
            return {"ok": True, "gui_connected": True, "path": in_path, "spec": self.spec.to_dict()}

        return {"ok": False, "error": f"Unknown action '{action}'"}

    # ---------- Theme Install / Package & File Actions ----------
    def _capture_clean_preview_bytes(self) -> bytes:
        prev_overlays = self.canvas.show_overlays
        self.canvas.show_overlays = False
        self.canvas.repaint()
        pm = self.canvas.grab()
        self.canvas.show_overlays = prev_overlays
        self.canvas.update()
        ba = QtCore.QByteArray()
        buf = QtCore.QBuffer(ba)
        buf.open(QtCore.QIODevice.WriteOnly)
        pm.save(buf, "PNG")
        buf.close()
        return bytes(ba)

    def install_theme_to_os(self):
        try:
            self.statusBar().showMessage(f"Installing '{self.spec.name}' to KDE Plasma 6…")
            QtWidgets.QApplication.processEvents()
            preview_bytes = self._capture_clean_preview_bytes()
            res = install_theme_to_host(
                self.spec,
                preview_png_bytes=preview_bytes,
                wallpaper_name=self.canvas.wallpaper_name,
                apply_now=True,
            )
            applied_lines = "\n".join(f"  • {item}" for item in res.get("applied", []))
            warn_lines = "\n".join(f"  • {w}" for w in res.get("warnings", []))
            msg = (
                f"Installed '{self.spec.name}' ({res['files_written']} files) into ~/.local/share/\n\n"
                f"Applied live:\n{applied_lines or '  • Theme files written'}"
            )
            if warn_lines:
                msg += f"\n\nNotes:\n{warn_lines}"
            self.statusBar().showMessage(f"Installed & applied '{self.spec.name}' to KDE Plasma 6.", 6000)
            QtWidgets.QMessageBox.information(self, "Theme Installed", msg)
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Install Failed", str(exc))

    def package_theme_file(self):
        safe = re.sub(r"[^A-Za-z0-9_-]+", "_", self.spec.name.strip()).strip("_") or theme_slug(self.spec)
        base_dir = DOCUMENTS_DIR if os.path.isdir(DOCUMENTS_DIR) else os.path.expanduser("~")
        default_path = os.path.join(base_dir, f"{safe}_Plasma6_Theme.tar.gz")
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self,
            "PlasmaDesign — Package Installable KDE Plasma 6 Theme",
            default_path,
            "Theme Archive (*.tar.gz);;All Files (*)",
        )
        if not path:
            return
        if not path.lower().endswith(".tar.gz"):
            path += ".tar.gz"
        try:
            self.statusBar().showMessage(f"Packaging '{self.spec.name}'…")
            QtWidgets.QApplication.processEvents()
            preview_bytes = self._capture_clean_preview_bytes()
            res = package_theme_archive(
                self.spec,
                path,
                preview_png_bytes=preview_bytes,
                wallpaper_name=self.canvas.wallpaper_name,
            )
            kb = res["bytes"] / 1024.0
            self.statusBar().showMessage(f"Packaged theme archive to {path} ({kb:.1f} KB)", 6000)
            QtWidgets.QMessageBox.information(
                self,
                "Theme Packaged",
                f"Created portable KDE Plasma 6 theme package:\n\n{path}\n"
                f"({res['files_bundled']} files, {kb:.1f} KB)\n\n"
                f"To install on another Plasma 6 PC:\n"
                f"  1. Extract the .tar.gz archive\n"
                f"  2. Run ./install.sh inside the extracted folder\n"
                f"(Includes uninstall.sh to revert to Breeze Dark.)",
            )
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Package Failed", str(exc))

    def _default_filename(self, ext: str) -> str:
        safe = re.sub(r"[^A-Za-z0-9_-]+", "_", self.spec.name.strip()).strip("_") or "Custom_Plasma6_Theme"
        base_dir = DOCUMENTS_DIR if os.path.isdir(DOCUMENTS_DIR) else os.path.expanduser("~")
        return os.path.join(base_dir, f"{safe}_Theme_Spec.{ext}")

    def preview_markdown(self):
        md = export_markdown(self.spec)
        dlg = MarkdownPreviewDialog(md, self.export_markdown_file, self)
        exec_dialog(dlg)

    def export_markdown_file(self):
        default_path = self._default_filename("md")
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self,
            "PlasmaDesign — Export KDE Plasma 6 Theme Spec",
            default_path,
            "Markdown Files (*.md);;All Files (*)",
        )
        if not path:
            return
        if not path.lower().endswith(".md"):
            path += ".md"
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(export_markdown(self.spec))
            self.statusBar().showMessage(f"Exported Markdown spec to {path}", 6000)
            QtWidgets.QMessageBox.information(
                self,
                "Template Exported",
                f"Saved your KDE Plasma 6 theme specification to:\n\n{path}\n\nYou can now hand this file back to build the theme!",
            )
        except OSError as exc:
            QtWidgets.QMessageBox.critical(self, "Export Failed", str(exc))

    def save_project(self):
        default_path = self._default_filename("json")
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self,
            "PlasmaDesign — Save Project",
            default_path,
            "JSON Project (*.json);;All Files (*)",
        )
        if not path:
            return
        if not path.lower().endswith(".json"):
            path += ".json"
        try:
            self.spec.save_json(path)
            self.statusBar().showMessage(f"Saved project to {path}", 5000)
        except OSError as exc:
            QtWidgets.QMessageBox.critical(self, "Save Failed", str(exc))

    def load_project(self):
        base_dir = DOCUMENTS_DIR if os.path.isdir(DOCUMENTS_DIR) else os.path.expanduser("~")
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self,
            "PlasmaDesign — Open Project",
            base_dir,
            "JSON Project (*.json);;All Files (*)",
        )
        if not path:
            return
        try:
            self.spec = ThemeSpec.load_json(path)
            self.canvas.set_spec(self.spec)
            self.inspector.set_spec(self.spec)
            self._persist_shared_state()
            self.statusBar().showMessage(f"Loaded project from {path}", 5000)
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "Load Failed", str(exc))

    def closeEvent(self, event):
        self._persist_shared_state()
        if hasattr(self, "ipc_server") and self.ipc_server:
            self.ipc_server.stop()
        super().closeEvent(event)


KDEGLOBALS_PATH = os.path.expanduser("~/.config/kdeglobals")


def _parse_kde_rgb(raw: str) -> Optional[QtGui.QColor]:
    parts = [p.strip() for p in raw.split(",")]
    if len(parts) < 3:
        return None
    try:
        r, g, b = int(parts[0]), int(parts[1]), int(parts[2])
        a = int(parts[3]) if len(parts) >= 4 else 255
        return QtGui.QColor(r, g, b, a)
    except ValueError:
        return None


def apply_kde_system_palette(app: QtWidgets.QApplication) -> bool:
    """Sync the Qt application palette with KDE Plasma's active system color scheme (light or dark)."""
    if not os.path.isfile(KDEGLOBALS_PATH):
        return False
    cfg = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        cfg.read(KDEGLOBALS_PATH, encoding="utf-8")
    except Exception:
        return False

    def get_col(section: str, key: str) -> Optional[QtGui.QColor]:
        if cfg.has_option(section, key):
            return _parse_kde_rgb(cfg.get(section, key))
        return None

    win_bg = get_col("Colors:Window", "BackgroundNormal")
    win_fg = get_col("Colors:Window", "ForegroundNormal")
    if win_bg is None or win_fg is None:
        return False

    view_bg = get_col("Colors:View", "BackgroundNormal") or win_bg
    view_alt = get_col("Colors:View", "BackgroundAlternate") or view_bg
    view_fg = get_col("Colors:View", "ForegroundNormal") or win_fg
    btn_bg = get_col("Colors:Button", "BackgroundNormal") or win_bg
    btn_fg = get_col("Colors:Button", "ForegroundNormal") or win_fg
    sel_bg = get_col("Colors:Selection", "BackgroundNormal") or QtGui.QColor("#3DAEE9")
    sel_fg = get_col("Colors:Selection", "ForegroundNormal") or QtGui.QColor("#FFFFFF")
    link_fg = get_col("Colors:View", "ForegroundLink") or sel_bg
    visited_fg = get_col("Colors:View", "ForegroundVisited") or link_fg
    tt_bg = get_col("Colors:Tooltip", "BackgroundNormal") or btn_bg
    tt_fg = get_col("Colors:Tooltip", "ForegroundNormal") or win_fg
    inact_fg = get_col("Colors:Window", "ForegroundInactive") or win_fg

    pal = QtGui.QPalette()
    pal.setColor(QtGui.QPalette.Window, win_bg)
    pal.setColor(QtGui.QPalette.WindowText, win_fg)
    pal.setColor(QtGui.QPalette.Base, view_bg)
    pal.setColor(QtGui.QPalette.AlternateBase, view_alt)
    pal.setColor(QtGui.QPalette.Text, view_fg)
    pal.setColor(QtGui.QPalette.BrightText, sel_fg)
    pal.setColor(QtGui.QPalette.Button, btn_bg)
    pal.setColor(QtGui.QPalette.ButtonText, btn_fg)
    pal.setColor(QtGui.QPalette.Highlight, sel_bg)
    pal.setColor(QtGui.QPalette.HighlightedText, sel_fg)
    pal.setColor(QtGui.QPalette.Link, link_fg)
    pal.setColor(QtGui.QPalette.LinkVisited, visited_fg)
    pal.setColor(QtGui.QPalette.ToolTipBase, tt_bg)
    pal.setColor(QtGui.QPalette.ToolTipText, tt_fg)
    if hasattr(QtGui.QPalette, "PlaceholderText"):
        pal.setColor(QtGui.QPalette.PlaceholderText, inact_fg)

    # Disabled group
    disabled_fg = QtGui.QColor(inact_fg)
    disabled_fg.setAlpha(155)
    pal.setColor(QtGui.QPalette.Disabled, QtGui.QPalette.WindowText, disabled_fg)
    pal.setColor(QtGui.QPalette.Disabled, QtGui.QPalette.Text, disabled_fg)
    pal.setColor(QtGui.QPalette.Disabled, QtGui.QPalette.ButtonText, disabled_fg)

    app.setPalette(pal)
    return True


def main():
    # Ensure Qt picks up the native KDE Plasma platform theme even when launched from a minimal shell
    if os.path.isfile(KDEGLOBALS_PATH):
        os.environ.setdefault("XDG_CURRENT_DESKTOP", "KDE")
        os.environ.setdefault("XDG_SESSION_DESKTOP", "KDE")
        os.environ.setdefault("KDE_FULL_SESSION", "true")
        os.environ.setdefault("KDE_SESSION_VERSION", "6")

    app = QtWidgets.QApplication(sys.argv)
    app.setApplicationName("PlasmaDesign")
    app.setApplicationDisplayName("PlasmaDesign")
    app.setDesktopFileName("org.tekzel.plasmadesign")

    icon_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "plasmadesign.svg")
    app_icon = QtGui.QIcon(icon_path) if os.path.isfile(icon_path) else QtGui.QIcon.fromTheme("org.tekzel.plasmadesign")
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)

    apply_kde_system_palette(app)

    # Live-follow KDE Plasma light/dark mode switches via kdeglobals
    watcher = QtCore.QFileSystemWatcher(app)
    config_dir = os.path.dirname(KDEGLOBALS_PATH)
    if os.path.isdir(config_dir):
        watcher.addPath(config_dir)
    if os.path.isfile(KDEGLOBALS_PATH):
        watcher.addPath(KDEGLOBALS_PATH)

    def _reload_system_theme(_path: str = ""):
        if os.path.isfile(KDEGLOBALS_PATH) and KDEGLOBALS_PATH not in watcher.files():
            watcher.addPath(KDEGLOBALS_PATH)
        apply_kde_system_palette(app)

    watcher.fileChanged.connect(lambda p: QtCore.QTimer.singleShot(120, lambda: _reload_system_theme(p)))
    watcher.directoryChanged.connect(lambda p: QtCore.QTimer.singleShot(150, lambda: _reload_system_theme(p)))

    win = MainWindow()
    if not app_icon.isNull():
        win.setWindowIcon(app_icon)
    win.show()
    sys.exit(exec_app(app))


if __name__ == "__main__":
    main()
