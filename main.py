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

from asset_generator import (
    AUTO_MENU_ICON_STYLES,
    AUTO_WALLPAPER_STYLES,
    build_theme_from_seed,
    generate_theme_assets,
)
from inspector_panel import InspectorPanel
from ipc_bridge import (
    create_gui_ipc_server,
    load_shared_state,
    load_user_prefs,
    save_shared_state,
    save_user_prefs,
)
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


class NewThemeDialog(QtWidgets.QDialog):
    """Dialog for creating a brand-new theme with optional auto-generated wallpaper & panel menu icon."""

    RADIUS_CHOICES = [
        ("Crisp (2px)", 2),
        ("Sharp (0px)", 0),
        ("Balanced (6px)", 6),
        ("Soft Modern (10px)", 10),
    ]

    def __init__(self, prefs: Dict[str, Any], default_author: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle("PlasmaDesign — Create New Theme")
        self.setMinimumWidth(440)
        self._accent = "#067D57"
        self._default_author = default_author

        lay = QtWidgets.QVBoxLayout(self)
        lay.setSpacing(10)

        form = QtWidgets.QFormLayout()
        form.setSpacing(8)

        self.ed_name = QtWidgets.QLineEdit("Midnight Prism")
        self.ed_name.selectAll()
        form.addRow("Theme Name:", self.ed_name)

        self.cmb_polarity = QtWidgets.QComboBox()
        self.cmb_polarity.addItems(["Dark", "Light", "Twilight"])
        form.addRow("Polarity:", self.cmb_polarity)

        acc_row = QtWidgets.QHBoxLayout()
        self.btn_accent = QtWidgets.QPushButton()
        self.btn_accent.setFixedSize(46, 26)
        self.btn_accent.clicked.connect(self._pick_accent)
        self.ed_accent = QtWidgets.QLineEdit(self._accent)
        self.ed_accent.setMaximumWidth(96)
        self.ed_accent.textChanged.connect(self._on_accent_text)
        acc_row.addWidget(self.btn_accent)
        acc_row.addWidget(self.ed_accent)
        acc_row.addStretch(1)
        acc_wrap = QtWidgets.QWidget()
        acc_wrap.setLayout(acc_row)
        form.addRow("Primary Accent:", acc_wrap)
        self._sync_accent_btn()

        self.cmb_radius = QtWidgets.QComboBox()
        for lbl, _val in self.RADIUS_CHOICES:
            self.cmb_radius.addItem(lbl)
        form.addRow("Corner Geometry:", self.cmb_radius)

        self.spn_panel_op = QtWidgets.QSpinBox()
        self.spn_panel_op.setRange(35, 100)
        self.spn_panel_op.setValue(50)
        self.spn_panel_op.setSuffix("%")
        form.addRow("Panel Opacity:", self.spn_panel_op)

        lay.addLayout(form)

        box = QtWidgets.QGroupBox("Auto-Generate & Apply Themed Assets")
        blay = QtWidgets.QVBoxLayout(box)
        blay.setSpacing(6)

        self.chk_wall = QtWidgets.QCheckBox("Generate & apply custom 1920×1080 wallpaper")
        self.chk_wall.setChecked(bool(prefs.get("auto_generate_wallpaper", True)))
        blay.addWidget(self.chk_wall)

        wrow = QtWidgets.QFormLayout()
        self.cmb_wall_style = QtWidgets.QComboBox()
        self.cmb_wall_style.addItems(AUTO_WALLPAPER_STYLES)
        widx = self.cmb_wall_style.findText(str(prefs.get("auto_wallpaper_style", "Fractured Glass")))
        if widx >= 0:
            self.cmb_wall_style.setCurrentIndex(widx)
        self.chk_wall.toggled.connect(self.cmb_wall_style.setEnabled)
        self.cmb_wall_style.setEnabled(self.chk_wall.isChecked())
        wrow.addRow("Wallpaper Style:", self.cmb_wall_style)
        blay.addLayout(wrow)

        self.chk_icon = QtWidgets.QCheckBox("Generate & apply custom panel menu icon")
        self.chk_icon.setChecked(bool(prefs.get("auto_generate_menu_icon", True)))
        blay.addWidget(self.chk_icon)

        irow = QtWidgets.QFormLayout()
        self.cmb_icon_style = QtWidgets.QComboBox()
        self.cmb_icon_style.addItems(AUTO_MENU_ICON_STYLES)
        iidx = self.cmb_icon_style.findText(str(prefs.get("auto_menu_icon_style", "Faceted Prism")))
        if iidx >= 0:
            self.cmb_icon_style.setCurrentIndex(iidx)
        self.chk_icon.toggled.connect(self.cmb_icon_style.setEnabled)
        self.cmb_icon_style.setEnabled(self.chk_icon.isChecked())
        irow.addRow("Menu Icon Style:", self.cmb_icon_style)
        blay.addLayout(irow)

        lay.addWidget(box)

        btns = QtWidgets.QHBoxLayout()
        btns.addStretch(1)
        btn_cancel = QtWidgets.QPushButton("Cancel")
        btn_cancel.clicked.connect(self.reject)
        btn_create = QtWidgets.QPushButton("Create Theme")
        btn_create.setDefault(True)
        btn_create.setStyleSheet("font-weight: bold; padding: 6px 14px;")
        btn_create.clicked.connect(self.accept)
        btns.addWidget(btn_cancel)
        btns.addWidget(btn_create)
        lay.addLayout(btns)

    def _sync_accent_btn(self):
        self.btn_accent.setStyleSheet(
            f"background-color: {self._accent}; border: 1px solid #64748B; border-radius: 3px;"
        )

    def _on_accent_text(self, txt: str):
        s = txt.strip()
        if re.fullmatch(r"#[0-9A-Fa-f]{6}", s):
            self._accent = s.upper()
            self._sync_accent_btn()

    def _pick_accent(self):
        col = QtWidgets.QColorDialog.getColor(QtGui.QColor(self._accent), self, "Choose Primary Accent Color")
        if col.isValid():
            self._accent = col.name().upper()
            self.ed_accent.setText(self._accent)
            self._sync_accent_btn()

    def result_config(self) -> Dict[str, Any]:
        _lbl, rad = self.RADIUS_CHOICES[max(0, self.cmb_radius.currentIndex())]
        return {
            "name": self.ed_name.text().strip() or "Custom Theme",
            "polarity": self.cmb_polarity.currentText(),
            "accent_primary": self._accent,
            "base_radius": rad,
            "panel_opacity": self.spn_panel_op.value(),
            "auto_generate_wallpaper": self.chk_wall.isChecked(),
            "auto_wallpaper_style": self.cmb_wall_style.currentText(),
            "auto_generate_menu_icon": self.chk_icon.isChecked(),
            "auto_menu_icon_style": self.cmb_icon_style.currentText(),
            "author": self._default_author,
        }


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"PlasmaDesign — KDE Plasma 6 Theme Designer ({QT_BACKEND})")
        self.resize(1340, 840)

        self.presets = build_presets()
        self.user_prefs = load_user_prefs()
        self.spec: ThemeSpec = copy.deepcopy(self.presets["Obsidian Glass (Dark)"])
        initial_elem = "button"
        initial_wall = "Dark Nebula"
        initial_custom_wall = ""

        # Restore shared state if edited previously (including via headless MCP)
        shared = load_shared_state()
        if shared and isinstance(shared.get("spec"), dict):
            try:
                self.spec = ThemeSpec.from_dict(shared["spec"])
                initial_elem = shared.get("selected_element", "button")
                initial_wall = shared.get("wallpaper", "Dark Nebula")
                initial_custom_wall = shared.get("custom_wallpaper_path", "") or self.spec.wallpaper_image_path
            except Exception:
                pass

        self._build_toolbar()

        splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        self.canvas = PlasmaPreviewCanvas(self.spec)
        if initial_custom_wall and os.path.isfile(os.path.expanduser(initial_custom_wall)):
            resolved = os.path.abspath(os.path.expanduser(initial_custom_wall))
            self.canvas.custom_wallpaper_path = resolved
            self.spec.wallpaper_image_path = resolved
            self._ensure_custom_wall_combo_item(resolved)
        if initial_wall == PlasmaPreviewCanvas.CUSTOM_WALLPAPER_LABEL and self.canvas.custom_wallpaper_path:
            self.canvas.set_custom_wallpaper(self.canvas.custom_wallpaper_path)
        else:
            self.canvas.set_wallpaper(initial_wall)
        self.canvas.set_selected_element(initial_elem)
        self.inspector = InspectorPanel(self.spec)
        self.inspector.set_auto_on_preset(bool(self.user_prefs.get("auto_generate_on_preset", False)))
        self.inspector.select_element(initial_elem)

        self.wall_combo.blockSignals(True)
        idx = self.wall_combo.findText(self.canvas.wallpaper_name)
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
        self.inspector.generateAssetsRequested.connect(self.generate_and_apply_assets)
        self.inspector.autoPrefsChanged.connect(self._on_auto_prefs_changed)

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

        act_new = tb.addAction("New Theme…")
        act_new.setToolTip("Create a new theme from an accent color with optional auto-generated wallpaper & menu icon")
        act_new.triggered.connect(self.create_new_theme_dialog)
        tb.addSeparator()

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
        act_load_wall = tb.addAction("Load Image…")
        act_load_wall.setToolTip("Load a custom PNG/JPG/WebP image as the desktop wallpaper backdrop")
        act_load_wall.triggered.connect(self._pick_custom_wallpaper)

        act_menu_icon = tb.addAction("Menu Icon…")
        act_menu_icon.setToolTip("Load a custom PNG/SVG icon for the Plasma panel launcher button")
        act_menu_icon.triggered.connect(self._pick_panel_menu_icon)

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
        save_shared_state(
            self.spec.to_dict(),
            self.canvas.selected_element,
            self.canvas.wallpaper_name,
            self.canvas.custom_wallpaper_path,
        )

    def _ensure_custom_wall_combo_item(self, path: str = ""):
        label = PlasmaPreviewCanvas.CUSTOM_WALLPAPER_LABEL
        if self.wall_combo.findText(label) < 0:
            self.wall_combo.blockSignals(True)
            self.wall_combo.addItem(label)
            self.wall_combo.blockSignals(False)
        if path:
            self.wall_combo.setToolTip(f"Custom wallpaper: {path}")

    def _apply_custom_wallpaper(self, path: str) -> bool:
        if not self.canvas.set_custom_wallpaper(path):
            return False
        resolved = self.canvas.custom_wallpaper_path
        self.spec.wallpaper_image_path = resolved
        self.spec.include_wallpaper = True
        if not any("wallpaper" in c.lower() for c in self.spec.components):
            self.spec.components.append("Custom Wallpaper(s)")
            if hasattr(self, "inspector"):
                self.inspector.sync_from_spec()
        self._ensure_custom_wall_combo_item(resolved)
        self.wall_combo.blockSignals(True)
        idx = self.wall_combo.findText(PlasmaPreviewCanvas.CUSTOM_WALLPAPER_LABEL)
        if idx >= 0:
            self.wall_combo.setCurrentIndex(idx)
        self.wall_combo.blockSignals(False)
        self._persist_shared_state()
        return True

    def _pick_custom_wallpaper(self):
        pics_dir = os.path.expanduser("~/Pictures")
        start_dir = (
            os.path.dirname(self.canvas.custom_wallpaper_path)
            if self.canvas.custom_wallpaper_path and os.path.isdir(os.path.dirname(self.canvas.custom_wallpaper_path))
            else (pics_dir if os.path.isdir(pics_dir) else os.path.expanduser("~"))
        )
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self,
            "PlasmaDesign — Choose Custom Wallpaper Image",
            start_dir,
            "Images (*.png *.jpg *.jpeg *.webp *.bmp);;All Files (*)",
        )
        if not path:
            return
        if self._apply_custom_wallpaper(path):
            self.statusBar().showMessage(f"Loaded custom wallpaper: {os.path.basename(path)}", 4000)
        else:
            QtWidgets.QMessageBox.warning(self, "Invalid Image", f"Could not load wallpaper image:\n{path}")

    def _apply_panel_menu_icon(self, path: str) -> bool:
        if not path:
            self.spec.panel_menu_icon_path = ""
            self.inspector.sync_from_spec()
            self.canvas.update()
            self._persist_shared_state()
            return True
        resolved = os.path.abspath(os.path.expanduser(path.strip()))
        if not os.path.isfile(resolved):
            return False
        pm = QtGui.QPixmap(resolved)
        if pm.isNull():
            return False
        self.spec.panel_menu_icon_path = resolved
        self.inspector.sync_from_spec()
        self.canvas.update()
        self._persist_shared_state()
        return True

    def _pick_panel_menu_icon(self):
        pics_dir = os.path.expanduser("~/Pictures")
        cur = getattr(self.spec, "panel_menu_icon_path", "") or ""
        start_dir = (
            os.path.dirname(cur)
            if cur and os.path.isdir(os.path.dirname(cur))
            else (pics_dir if os.path.isdir(pics_dir) else os.path.expanduser("~"))
        )
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self,
            "PlasmaDesign — Choose Panel Menu Icon",
            start_dir,
            "Icons & Images (*.png *.svg *.jpg *.jpeg *.webp *.ico);;All Files (*)",
        )
        if not path:
            return
        if self._apply_panel_menu_icon(path):
            self.statusBar().showMessage(f"Loaded custom panel menu icon: {os.path.basename(path)}", 4000)
        else:
            QtWidgets.QMessageBox.warning(self, "Invalid Icon", f"Could not load icon image:\n{path}")

    def _on_canvas_selected(self, key: str):
        self.inspector.select_element(key)
        self._persist_shared_state()

    def _on_list_selected(self, key: str):
        self.canvas.set_selected_element(key, emit_signal=False)
        self._persist_shared_state()

    def _on_wallpaper_changed(self, w: str):
        if w == PlasmaPreviewCanvas.CUSTOM_WALLPAPER_LABEL and not self.canvas.custom_wallpaper_path:
            self._pick_custom_wallpaper()
            return
        self.canvas.set_wallpaper(w)
        self._persist_shared_state()

    def _toggle_overlays(self, checked: bool):
        self.canvas.show_overlays = checked
        self.canvas.update()

    def _reset_window_position(self):
        self.canvas.reset_window_position()
        self.statusBar().showMessage("Reset simulated window position.", 2500)

    def _on_auto_prefs_changed(self, prefs: Dict[str, Any]):
        self.user_prefs.update(prefs)
        save_user_prefs(self.user_prefs)

    def generate_and_apply_assets(
        self,
        gen_wallpaper: bool = True,
        gen_menu_icon: bool = True,
        wallpaper_style: Optional[str] = None,
        menu_icon_style: Optional[str] = None,
    ) -> Dict[str, str]:
        if wallpaper_style and wallpaper_style in AUTO_WALLPAPER_STYLES:
            self.spec.auto_wallpaper_style = wallpaper_style
        if menu_icon_style and menu_icon_style in AUTO_MENU_ICON_STYLES:
            self.spec.auto_menu_icon_style = menu_icon_style

        res = generate_theme_assets(
            self.spec,
            generate_wallpaper=gen_wallpaper,
            generate_menu_icon=gen_menu_icon,
            wallpaper_style=self.spec.auto_wallpaper_style,
            menu_icon_style=self.spec.auto_menu_icon_style,
        )
        applied_parts = []
        if "wallpaper_path" in res:
            self.canvas._custom_wall_cache_key = None
            self.spec.include_wallpaper = True
            self.spec.wallpaper_notes = (
                f"Auto-generated {res['wallpaper_style']} wallpaper ({res['wallpaper_path']}) "
                f"matching {self.spec.name} ({self.spec.accent_primary})."
            )
            self._apply_custom_wallpaper(res["wallpaper_path"])
            applied_parts.append(f"wallpaper ({res['wallpaper_style']})")
        if "menu_icon_path" in res:
            self.canvas._menu_icon_cache_key = None
            self._apply_panel_menu_icon(res["menu_icon_path"])
            applied_parts.append(f"menu icon ({res['menu_icon_style']})")
        self.inspector.sync_from_spec()
        self.canvas.update()
        self._persist_shared_state()
        if applied_parts:
            self.statusBar().showMessage(f"Generated & applied {' + '.join(applied_parts)}.", 5000)
        return res

    def create_new_theme_dialog(self):
        dlg = NewThemeDialog(self.user_prefs, default_author=self.spec.author, parent=self)
        if not exec_dialog(dlg):
            return
        cfg = dlg.result_config()
        self.user_prefs.update({
            "auto_generate_wallpaper": cfg["auto_generate_wallpaper"],
            "auto_wallpaper_style": cfg["auto_wallpaper_style"],
            "auto_generate_menu_icon": cfg["auto_generate_menu_icon"],
            "auto_menu_icon_style": cfg["auto_menu_icon_style"],
        })
        save_user_prefs(self.user_prefs)
        self._create_theme_from_config(cfg)

    def _create_theme_from_config(self, cfg: Dict[str, Any]) -> Dict[str, str]:
        self.spec = build_theme_from_seed(**cfg)
        self.canvas.set_spec(self.spec)
        self.inspector.set_spec(self.spec)
        self.inspector.set_auto_on_preset(bool(self.user_prefs.get("auto_generate_on_preset", False)))

        generated: Dict[str, str] = {}
        if self.spec.auto_generate_wallpaper or self.spec.auto_generate_menu_icon:
            generated = self.generate_and_apply_assets(
                gen_wallpaper=self.spec.auto_generate_wallpaper,
                gen_menu_icon=self.spec.auto_generate_menu_icon,
                wallpaper_style=self.spec.auto_wallpaper_style,
                menu_icon_style=self.spec.auto_menu_icon_style,
            )
        else:
            fallback_wall = "Nordic Daylight" if self.spec.polarity == "Light" else "Dark Nebula"
            self.wall_combo.setCurrentText(fallback_wall)
            self._persist_shared_state()
        self.statusBar().showMessage(f"Created new theme: {self.spec.name}", 5000)
        return generated

    def _apply_preset(self, preset_name: str):
        if preset_name not in self.presets:
            return
        self.spec = copy.deepcopy(self.presets[preset_name])
        self.spec.auto_generate_wallpaper = bool(self.user_prefs.get("auto_generate_wallpaper", True))
        self.spec.auto_wallpaper_style = str(self.user_prefs.get("auto_wallpaper_style", "Fractured Glass"))
        self.spec.auto_generate_menu_icon = bool(self.user_prefs.get("auto_generate_menu_icon", True))
        self.spec.auto_menu_icon_style = str(self.user_prefs.get("auto_menu_icon_style", "Faceted Prism"))
        self.canvas.set_spec(self.spec)
        self.inspector.set_spec(self.spec)
        if self.user_prefs.get("auto_generate_on_preset", False) and (
            self.spec.auto_generate_wallpaper or self.spec.auto_generate_menu_icon
        ):
            self.generate_and_apply_assets(
                gen_wallpaper=self.spec.auto_generate_wallpaper,
                gen_menu_icon=self.spec.auto_generate_menu_icon,
            )
        else:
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
                "custom_wallpaper_path": self.canvas.custom_wallpaper_path,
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
            if "wallpaper_image_path" in cleaned and cleaned["wallpaper_image_path"]:
                if not self._apply_custom_wallpaper(cleaned["wallpaper_image_path"]):
                    return {"ok": False, "error": f"Could not load custom wallpaper image: {cleaned['wallpaper_image_path']}"}
            if "panel_menu_icon_path" in cleaned:
                if not self._apply_panel_menu_icon(cleaned["panel_menu_icon_path"]):
                    return {"ok": False, "error": f"Could not load panel menu icon: {cleaned['panel_menu_icon_path']}"}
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
            wall = str(params.get("wallpaper", "") or "").strip()
            img_path = str(params.get("image_path", "") or "").strip()
            if img_path or (wall and wall not in WALLPAPER_NAMES and wall != PlasmaPreviewCanvas.CUSTOM_WALLPAPER_LABEL):
                candidate = img_path or wall
                if not self._apply_custom_wallpaper(candidate):
                    return {
                        "ok": False,
                        "error": f"Unknown wallpaper or unreadable image '{candidate}'. Available presets: {WALLPAPER_NAMES}, or provide a valid image path.",
                    }
                self._set_mcp_badge(True, f"MCP: Wallpaper {os.path.basename(self.canvas.custom_wallpaper_path)}")
                return {
                    "ok": True,
                    "gui_connected": True,
                    "wallpaper": self.canvas.wallpaper_name,
                    "custom_wallpaper_path": self.canvas.custom_wallpaper_path,
                }
            if wall == PlasmaPreviewCanvas.CUSTOM_WALLPAPER_LABEL:
                target = self.canvas.custom_wallpaper_path or self.spec.wallpaper_image_path
                if not target or not self._apply_custom_wallpaper(target):
                    return {"ok": False, "error": "No custom wallpaper image loaded. Pass 'image_path' with a valid PNG/JPG path."}
                self._set_mcp_badge(True, f"MCP: Wallpaper {os.path.basename(self.canvas.custom_wallpaper_path)}")
                return {
                    "ok": True,
                    "gui_connected": True,
                    "wallpaper": self.canvas.wallpaper_name,
                    "custom_wallpaper_path": self.canvas.custom_wallpaper_path,
                }
            if wall not in WALLPAPER_NAMES:
                return {"ok": False, "error": f"Unknown wallpaper '{wall}'. Available: {WALLPAPER_NAMES}"}
            self.wall_combo.setCurrentText(wall)
            self._set_mcp_badge(True, f"MCP: Backdrop {wall}")
            return {"ok": True, "gui_connected": True, "wallpaper": wall}

        if action == "set_panel_menu_icon":
            icon_path = str(params.get("icon_path", "") or "").strip()
            if not self._apply_panel_menu_icon(icon_path):
                return {"ok": False, "error": f"Could not load panel menu icon: '{icon_path}'"}
            label = os.path.basename(self.spec.panel_menu_icon_path) if self.spec.panel_menu_icon_path else "Default (K)"
            self._set_mcp_badge(True, f"MCP: Menu Icon {label}")
            return {
                "ok": True,
                "gui_connected": True,
                "panel_menu_icon_path": self.spec.panel_menu_icon_path,
            }

        if action == "generate_theme_assets":
            gen_w = bool(params.get("generate_wallpaper", self.spec.auto_generate_wallpaper))
            gen_i = bool(params.get("generate_menu_icon", self.spec.auto_generate_menu_icon))
            w_style = params.get("wallpaper_style") or self.spec.auto_wallpaper_style
            i_style = params.get("menu_icon_style") or self.spec.auto_menu_icon_style
            res = self.generate_and_apply_assets(
                gen_wallpaper=gen_w,
                gen_menu_icon=gen_i,
                wallpaper_style=w_style,
                menu_icon_style=i_style,
            )
            self._set_mcp_badge(True, "MCP: Generated Assets")
            return {"ok": True, "gui_connected": True, **res}

        if action == "create_new_theme":
            cfg = {
                "name": str(params.get("name") or "Custom Theme"),
                "polarity": str(params.get("polarity") or "Dark"),
                "accent_primary": str(params.get("accent_primary") or "#067D57"),
                "base_radius": int(params.get("base_radius", 2)),
                "panel_opacity": int(params.get("panel_opacity", 50)),
                "auto_generate_wallpaper": bool(
                    params.get("auto_generate_wallpaper", self.user_prefs.get("auto_generate_wallpaper", True))
                ),
                "auto_wallpaper_style": str(
                    params.get("auto_wallpaper_style") or self.user_prefs.get("auto_wallpaper_style", "Fractured Glass")
                ),
                "auto_generate_menu_icon": bool(
                    params.get("auto_generate_menu_icon", self.user_prefs.get("auto_generate_menu_icon", True))
                ),
                "auto_menu_icon_style": str(
                    params.get("auto_menu_icon_style") or self.user_prefs.get("auto_menu_icon_style", "Faceted Prism")
                ),
                "author": str(params.get("author") or self.spec.author),
            }
            generated = self._create_theme_from_config(cfg)
            self._set_mcp_badge(True, f"MCP: Created {self.spec.name}")
            return {
                "ok": True,
                "gui_connected": True,
                "spec": self.spec.to_dict(),
                "generated": generated,
                "contrast_report": compute_contrast_report(self.spec),
            }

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
            if self.spec.wallpaper_image_path and os.path.isfile(os.path.expanduser(self.spec.wallpaper_image_path)):
                self._apply_custom_wallpaper(self.spec.wallpaper_image_path)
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
                custom_wallpaper_path=(
                    self.canvas.custom_wallpaper_path
                    if self.canvas.wallpaper_name == PlasmaPreviewCanvas.CUSTOM_WALLPAPER_LABEL
                    else ""
                ),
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
                custom_wallpaper_path=(
                    self.canvas.custom_wallpaper_path
                    if self.canvas.wallpaper_name == PlasmaPreviewCanvas.CUSTOM_WALLPAPER_LABEL
                    else ""
                ),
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
            if self.spec.wallpaper_image_path and os.path.isfile(os.path.expanduser(self.spec.wallpaper_image_path)):
                self._apply_custom_wallpaper(self.spec.wallpaper_image_path)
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

    # Also sync Qt's icon theme with KDE's [Icons] Theme (or derive breeze / breeze-dark from Window bg)
    icon_theme = ""
    if cfg.has_option("Icons", "Theme"):
        icon_theme = cfg.get("Icons", "Theme").strip()
    if not icon_theme:
        icon_theme = "breeze" if win_bg.lightness() >= 128 else "breeze-dark"
    try:
        if icon_theme and QtGui.QIcon.themeName() != icon_theme:
            QtGui.QIcon.setThemeName(icon_theme)
    except Exception:
        pass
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
