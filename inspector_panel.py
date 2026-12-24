"""
Right-hand inspector panel for the KDE Plasma 6 Interactive Theme Designer:
- Context-sensitive Quick Inspector card for whichever element is clicked on the canvas
- Tabbed controls for Colors, Radii & Geometry, Chrome & Shell, and Identity & Export
"""

from __future__ import annotations

import os
from typing import Callable, Dict, List, Optional

from asset_generator import AUTO_MENU_ICON_STYLES, AUTO_WALLPAPER_STYLES
from qt_compat import QtCore, QtGui, QtWidgets, Signal
from theme_model import (
    ELEMENT_DEFINITIONS,
    ThemeSpec,
    best_text_on,
    contrast_ratio,
    wcag_grade,
)


class ColorSwatchRow(QtWidgets.QWidget):
    colorChanged = Signal(str, str)  # field_name, new_hex

    def __init__(self, field_name: str, label: str, initial_hex: str, parent=None):
        super().__init__(parent)
        self.field_name = field_name
        self._hex = initial_hex

        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(8)

        self.lbl = QtWidgets.QLabel(label)
        self.lbl.setMinimumWidth(135)
        lay.addWidget(self.lbl, 1)

        self.hex_edit = QtWidgets.QLineEdit(initial_hex.upper())
        self.hex_edit.setFixedWidth(78)
        self.hex_edit.setAlignment(QtCore.Qt.AlignCenter)
        self.hex_edit.editingFinished.connect(self._on_text_edited)
        lay.addWidget(self.hex_edit)

        self.btn = QtWidgets.QPushButton()
        self.btn.setFixedSize(36, 24)
        self.btn.setCursor(QtCore.Qt.PointingHandCursor)
        self.btn.clicked.connect(self._pick_color)
        lay.addWidget(self.btn)

        self._apply_swatch()

    def set_color(self, hex_val: str):
        self._hex = hex_val.upper()
        self.hex_edit.blockSignals(True)
        self.hex_edit.setText(self._hex)
        self.hex_edit.blockSignals(False)
        self._apply_swatch()

    def _apply_swatch(self):
        self.btn.setStyleSheet(
            f"QPushButton {{ background-color: {self._hex}; border: 1px solid #64748B; border-radius: 5px; }}"
            f"QPushButton:hover {{ border: 2px solid #3DAEE9; }}"
        )

    def _on_text_edited(self):
        val = self.hex_edit.text().strip()
        if not val.startswith("#"):
            val = "#" + val
        if QtGui.QColor(val).isValid() and len(val) == 7:
            self._hex = val.upper()
            self.hex_edit.setText(self._hex)
            self._apply_swatch()
            self.colorChanged.emit(self.field_name, self._hex)
        else:
            self.hex_edit.setText(self._hex)

    def _pick_color(self):
        col = QtWidgets.QColorDialog.getColor(QtGui.QColor(self._hex), self, f"Choose {self.lbl.text()}")
        if col.isValid():
            self._hex = col.name().upper()
            self.hex_edit.setText(self._hex)
            self._apply_swatch()
            self.colorChanged.emit(self.field_name, self._hex)


class SliderRow(QtWidgets.QWidget):
    valueChanged = Signal(str, int)  # field_name, value

    def __init__(
        self,
        field_name: str,
        label: str,
        minimum: int,
        maximum: int,
        initial: int,
        suffix: str = "px",
        pill_mode: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self.field_name = field_name
        self.suffix = suffix
        self.pill_mode = pill_mode

        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(8)

        self.lbl = QtWidgets.QLabel(label)
        self.lbl.setMinimumWidth(145)
        lay.addWidget(self.lbl)

        self.slider = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.slider.setRange(minimum, maximum)
        lay.addWidget(self.slider, 1)

        self.val_lbl = QtWidgets.QLabel()
        self.val_lbl.setFixedWidth(48)
        self.val_lbl.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        lay.addWidget(self.val_lbl)

        self.set_value(initial)
        self.slider.valueChanged.connect(self._on_changed)

    def set_value(self, val: int):
        self.slider.blockSignals(True)
        if self.pill_mode and val >= 999:
            self.slider.setValue(self.slider.maximum())
            self.val_lbl.setText("Pill")
        else:
            self.slider.setValue(max(self.slider.minimum(), min(self.slider.maximum(), int(val))))
            self.val_lbl.setText(f"{val}{self.suffix}")
        self.slider.blockSignals(False)

    def _on_changed(self, v: int):
        if self.pill_mode and v >= self.slider.maximum():
            self.val_lbl.setText("Pill")
            self.valueChanged.emit(self.field_name, 999)
        else:
            self.val_lbl.setText(f"{v}{self.suffix}")
            self.valueChanged.emit(self.field_name, v)


def _scroll_wrap(inner: QtWidgets.QWidget) -> QtWidgets.QScrollArea:
    sa = QtWidgets.QScrollArea()
    sa.setWidgetResizable(True)
    sa.setFrameShape(QtWidgets.QFrame.NoFrame)
    sa.setWidget(inner)
    return sa


def _section_label(text: str) -> QtWidgets.QLabel:
    lbl = QtWidgets.QLabel(text)
    lbl.setStyleSheet("font-weight: bold; font-size: 11pt; padding-top: 6px; padding-bottom: 2px; color: #3DAEE9;")
    return lbl


class InspectorPanel(QtWidgets.QWidget):
    specChanged = Signal()
    elementPickedFromList = Signal(str)
    installRequested = Signal()
    packageRequested = Signal()
    generateAssetsRequested = Signal(bool, bool)  # (gen_wallpaper, gen_menu_icon)
    autoPrefsChanged = Signal(dict)

    def __init__(self, spec: ThemeSpec, parent=None):
        super().__init__(parent)
        self.spec = spec
        self._selected_element = "button"
        self._color_rows: Dict[str, List[ColorSwatchRow]] = {}
        self._int_rows: Dict[str, List[SliderRow]] = {}
        self._combo_rows: Dict[str, List[QtWidgets.QComboBox]] = {}
        self._updating_ui = False

        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(8)

        # --- Top Context-Sensitive Quick Inspector Card ---
        self.quick_box = QtWidgets.QGroupBox("Selected Element Inspector")
        self.quick_box.setStyleSheet(
            "QGroupBox { font-weight: bold; border: 1px solid #3DAEE9; border-radius: 8px; margin-top: 10px; padding-top: 10px; }"
            "QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; color: #3DAEE9; }"
        )
        qb_lay = QtWidgets.QVBoxLayout(self.quick_box)
        qb_lay.setContentsMargins(10, 8, 10, 8)
        qb_lay.setSpacing(6)

        top_row = QtWidgets.QHBoxLayout()
        self.elem_combo = QtWidgets.QComboBox()
        for key, info in ELEMENT_DEFINITIONS.items():
            self.elem_combo.addItem(info["label"], key)
        self.elem_combo.currentIndexChanged.connect(self._on_elem_combo_changed)
        top_row.addWidget(self.elem_combo, 1)

        self.quick_wcag = QtWidgets.QLabel("")
        self.quick_wcag.setAlignment(QtCore.Qt.AlignCenter)
        self.quick_wcag.setFixedHeight(22)
        top_row.addWidget(self.quick_wcag)
        qb_lay.addLayout(top_row)

        self.elem_desc = QtWidgets.QLabel("")
        self.elem_desc.setWordWrap(True)
        self.elem_desc.setStyleSheet("color: #94A3B8; font-size: 9pt; font-weight: normal;")
        qb_lay.addWidget(self.elem_desc)

        self.quick_controls_container = QtWidgets.QWidget()
        self.quick_controls_lay = QtWidgets.QVBoxLayout(self.quick_controls_container)
        self.quick_controls_lay.setContentsMargins(0, 2, 0, 2)
        self.quick_controls_lay.setSpacing(4)
        qb_lay.addWidget(self.quick_controls_container)

        root.addWidget(self.quick_box)

        # --- Tabbed Full Controls ---
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.addTab(self._build_colors_tab(), "Colors")
        self.tabs.addTab(self._build_geometry_tab(), "Radii && Opacity")
        self.tabs.addTab(self._build_app_style_tab(), "App Style")
        self.tabs.addTab(self._build_chrome_tab(), "Chrome && Shell")
        self.tabs.addTab(self._build_identity_tab(), "Identity")
        root.addWidget(self.tabs, 1)

        # Bottom Theme Actions CTA bar
        cta_row = QtWidgets.QHBoxLayout()
        btn_pkg = QtWidgets.QPushButton("Package Theme…")
        btn_pkg.setToolTip("Export a portable .tar.gz installer archive to transfer and install on another KDE Plasma 6 PC")
        btn_pkg.setStyleSheet(
            "QPushButton { padding: 7px 14px; font-weight: bold; border-radius: 6px; }"
        )
        btn_pkg.clicked.connect(self.packageRequested.emit)

        btn_inst = QtWidgets.QPushButton("Install Theme")
        btn_inst.setToolTip("Build, install, and apply this theme live to your running KDE Plasma 6 OS")
        btn_inst.setStyleSheet(
            "QPushButton { background-color: #1D56B8; color: white; font-weight: bold; padding: 7px 14px; border-radius: 6px; }"
            "QPushButton:hover { background-color: #2563EB; }"
        )
        btn_inst.clicked.connect(self.installRequested.emit)
        cta_row.addWidget(btn_pkg)
        cta_row.addWidget(btn_inst, 1)
        root.addLayout(cta_row)

        self.select_element("button")
        self.sync_from_spec()

    def set_spec(self, spec: ThemeSpec):
        self.spec = spec
        self.sync_from_spec()
        self.select_element(self._selected_element)

    # ---------- Quick Inspector ----------
    def select_element(self, key: str):
        if key not in ELEMENT_DEFINITIONS:
            return
        self._selected_element = key
        idx = self.elem_combo.findData(key)
        if idx >= 0:
            self.elem_combo.blockSignals(True)
            self.elem_combo.setCurrentIndex(idx)
            self.elem_combo.blockSignals(False)

        info = ELEMENT_DEFINITIONS[key]
        self.elem_desc.setText(info["description"])

        # Clear previous quick controls
        while self.quick_controls_lay.count():
            item = self.quick_controls_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for field_name, label in info["colors"]:
            row = ColorSwatchRow(field_name, label, getattr(self.spec, field_name))
            row.colorChanged.connect(self._on_color_changed)
            self.quick_controls_lay.addWidget(row)

        for field_name, label in info["radii"]:
            pill = field_name == "radius_scrollbar"
            mx = 12 if pill else 24
            row = SliderRow(field_name, label, 0, mx, getattr(self.spec, field_name), suffix="px", pill_mode=pill)
            row.valueChanged.connect(self._on_int_changed)
            self.quick_controls_lay.addWidget(row)

        if info["opacity"]:
            op_field, op_label = info["opacity"]
            row = SliderRow(op_field, op_label, 35, 100, getattr(self.spec, op_field), suffix="%")
            row.valueChanged.connect(self._on_int_changed)
            self.quick_controls_lay.addWidget(row)

        self._update_quick_wcag()

    def _update_quick_wcag(self):
        info = ELEMENT_DEFINITIONS.get(self._selected_element, {})
        pair = info.get("contrast_pair")
        if not pair:
            self.quick_wcag.setVisible(False)
            return
        fg_f, bg_f = pair
        bg = getattr(self.spec, bg_f)
        if bg_f in ("header_bg", "panel_bg", "popup_bg", "tooltip_bg"):
            fg = best_text_on(bg, "#F8FAFC", "#0F172A")
        else:
            fg = getattr(self.spec, fg_f)
        ratio = contrast_ratio(fg, bg)
        badge, col = wcag_grade(ratio)
        self.quick_wcag.setVisible(True)
        self.quick_wcag.setText(f" {badge} ")
        self.quick_wcag.setStyleSheet(
            f"background-color: {col}; color: #0B1220; font-weight: bold; font-size: 8.5pt; border-radius: 5px; padding: 2px 6px;"
        )

    def _on_elem_combo_changed(self, idx: int):
        key = self.elem_combo.itemData(idx)
        if key:
            self.select_element(key)
            self.elementPickedFromList.emit(key)

    # ---------- Tab 1: Colors ----------
    def _build_colors_tab(self) -> QtWidgets.QScrollArea:
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)
        lay.setSpacing(4)

        groups = [
            ("Brand & Accents", [
                ("accent_primary", "Primary Accent"),
                ("accent_secondary", "Secondary Accent"),
                ("selection_fg", "Text on Accent / Selection"),
            ]),
            ("Surfaces & Chrome", [
                ("view_bg", "Content View Canvas"),
                ("window_bg", "Window Surface / Sidebar"),
                ("elevated_bg", "Elevated Surface / Cards"),
                ("button_bg", "Button Normal Fill"),
                ("button_hover_bg", "Button Hover Fill"),
                ("header_bg", "Active Titlebar / Header"),
                ("inactive_header_bg", "Inactive Titlebar"),
                ("panel_bg", "Plasma Panel / Dock"),
                ("popup_bg", "Plasma Popups / Menus"),
                ("tooltip_bg", "Tooltip Background"),
            ]),
            ("Text & Borders", [
                ("text_primary", "Primary Text"),
                ("text_muted", "Muted / Secondary Text"),
                ("border_color", "Hairline Border / Divider"),
            ]),
            ("Semantic Feedback", [
                ("semantic_positive", "Positive (Success)"),
                ("semantic_neutral", "Neutral (Warning)"),
                ("semantic_negative", "Negative (Error)"),
                ("semantic_link", "Hyperlink"),
                ("semantic_visited", "Visited Link"),
            ]),
        ]

        for title, items in groups:
            lay.addWidget(_section_label(title))
            for fname, flabel in items:
                lay.addWidget(self._make_color_row(fname, flabel))

        lay.addWidget(_section_label("Live WCAG Contrast Check"))
        self.wcag_summary = QtWidgets.QLabel()
        self.wcag_summary.setWordWrap(True)
        self.wcag_summary.setStyleSheet("font-size: 9pt; padding: 6px; border: 1px solid #475569; border-radius: 6px;")
        lay.addWidget(self.wcag_summary)

        lay.addStretch(1)
        return _scroll_wrap(w)

    def _update_wcag_summary(self):
        s = self.spec
        checks = [
            ("Text on View", s.text_primary, s.view_bg),
            ("Text on Window", s.text_primary, s.window_bg),
            ("Text on Button", s.text_primary, s.button_bg),
            ("Text on Accent", s.selection_fg, s.accent_primary),
        ]
        parts = []
        for name, fg, bg in checks:
            ratio = contrast_ratio(fg, bg)
            badge, col = wcag_grade(ratio)
            parts.append(f"<b>{name}:</b> <span style='color:{col}; font-weight:bold;'>{badge}</span>")
        self.wcag_summary.setText("<br>".join(parts))

    # ---------- Tab 2: Radii & Geometry ----------
    def _build_geometry_tab(self) -> QtWidgets.QScrollArea:
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)
        lay.setSpacing(6)

        lay.addWidget(_section_label("Master Concentric Scale"))
        hint = QtWidgets.QLabel("Drag to harmoniously scale all corner radii at once, or fine-tune individual sliders below.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #94A3B8; font-size: 9pt;")
        lay.addWidget(hint)

        self.master_radius = SliderRow("_master", "All Corners (Scale)", 0, 20, self.spec.radius_window_top, suffix="px")
        self.master_radius.valueChanged.connect(self._on_master_radius)
        lay.addWidget(self.master_radius)

        lay.addWidget(_section_label("Per-Element Corner Radii"))
        radii_defs = [
            ("radius_window_top", "Window Corners — Top", 0, 24, False),
            ("radius_window_bottom", "Window Corners — Bottom", 0, 24, False),
            ("radius_panel", "Floating Panel / Dock", 0, 24, False),
            ("radius_popup", "Popups & Plasma Applets", 0, 24, False),
            ("radius_notification", "Notifications & OSDs", 0, 24, False),
            ("radius_menu", "Context Menus", 0, 20, False),
            ("radius_menu_item", "Menu Item Highlight", 0, 16, False),
            ("radius_tooltip", "Tooltips", 0, 16, False),
            ("radius_button", "Push Buttons", 0, 20, False),
            ("radius_input", "Text Inputs / Search", 0, 20, False),
            ("radius_tab", "Tabs", 0, 16, False),
            ("radius_list_item", "List Items / Cards", 0, 16, False),
            ("radius_checkbox", "Checkboxes", 0, 9, False),
            ("radius_scrollbar", "Scrollbars", 0, 10, True),
        ]
        for fname, label, lo, hi, pill in radii_defs:
            lay.addWidget(self._make_slider_row(fname, label, lo, hi, suffix="px", pill_mode=pill))

        lay.addWidget(_section_label("UI Element Opacity (%)"))
        op_defs = [
            ("window_opacity", "Window / Sidebar", 45, 100),
            ("view_opacity", "Content View Canvas", 50, 100),
            ("titlebar_opacity", "Window Titlebars", 45, 100),
            ("button_opacity", "Push Buttons", 40, 100),
            ("panel_opacity", "Plasma Panel / Dock", 35, 100),
            ("popup_opacity", "Popups & Launcher", 40, 100),
            ("notification_opacity", "Notifications & OSDs", 40, 100),
            ("tooltip_opacity", "Tooltips", 45, 100),
        ]
        for fname, label, lo, hi in op_defs:
            lay.addWidget(self._make_slider_row(fname, label, lo, hi, suffix="%"))

        lay.addWidget(_section_label("Borders & Spacing Density"))
        form = QtWidgets.QFormLayout()
        self.cmb_win_border = self._make_combo("window_border_style", ["None", "Hairline (1px)", "Accent Active", "Medium (2px)"])
        self.cmb_popup_outline = self._make_combo("popup_outline_style", ["Subtle hairline", "Crisp solid", "Dual glass highlight"])
        self.cmb_density = self._make_combo("density", ["Compact", "Balanced", "Spacious"])
        form.addRow("Window Border:", self.cmb_win_border)
        form.addRow("Popup / Panel Outline:", self.cmb_popup_outline)
        form.addRow("UI Density:", self.cmb_density)
        lay.addLayout(form)

        lay.addStretch(1)
        return _scroll_wrap(w)

    # ---------- Tab 3: Application Style (Qt6 / Kirigami / Union Widgets) ----------
    def _build_app_style_tab(self) -> QtWidgets.QScrollArea:
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)
        lay.setSpacing(6)

        hint = QtWidgets.QLabel(
            "Configure the Qt6 / Kirigami / Union Application Style widgets (buttons, switches, checkboxes, sliders, inputs, tabs, lists & scrollbars)."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #94A3B8; font-size: 9pt;")
        lay.addWidget(hint)

        lay.addWidget(_section_label("Application Style Engine"))
        f_eng = QtWidgets.QFormLayout()
        self.cmb_app_engine = self._make_combo("app_style_engine", ["Union (CSS)", "Breeze", "Kvantum", "Klassy", "Recommend"])
        self.cmb_gtk_sync = self._make_combo("gtk_sync", ["Breeze-GTK auto-sync", "Custom GTK3/GTK4 CSS", "None"])
        self.cmb_app_density = self._make_combo("density", ["Compact", "Balanced", "Spacious"])
        f_eng.addRow("Qt6 Widget Engine:", self.cmb_app_engine)
        f_eng.addRow("GTK Integration:", self.cmb_gtk_sync)
        f_eng.addRow("Control Density:", self.cmb_app_density)
        lay.addLayout(f_eng)

        lay.addWidget(_section_label("Push Buttons"))
        f_btn = QtWidgets.QFormLayout()
        self.cmb_push_style = self._make_combo("button_style", [
            "Flat + hairline border",
            "Flat solid",
            "Subtle gradient",
            "Outlined",
            "Soft tinted",
        ])
        f_btn.addRow("Button Style:", self.cmb_push_style)
        lay.addLayout(f_btn)
        lay.addWidget(self._make_slider_row("button_height", "Button Min Height", 24, 42, suffix="px"))
        lay.addWidget(self._make_slider_row("radius_button", "Button Corner Radius", 0, 20, suffix="px"))
        lay.addWidget(self._make_slider_row("button_opacity", "Button Opacity", 40, 100, suffix="%"))
        lay.addWidget(self._make_color_row("button_bg", "Button Normal Fill"))
        lay.addWidget(self._make_color_row("button_hover_bg", "Button Hover Fill"))
        lay.addWidget(self._make_color_row("accent_primary", "Primary Button Accent"))

        lay.addWidget(_section_label("Checkboxes, Switches & Radio Controls"))
        f_sw = QtWidgets.QFormLayout()
        self.cmb_toggle_style = self._make_combo("toggle_radio_style", [
            "Filled pill",
            "Rounded-square outlined",
            "Outlined pill",
        ])
        f_sw.addRow("Switch / Radio Style:", self.cmb_toggle_style)
        lay.addLayout(f_sw)
        lay.addWidget(self._make_slider_row("radius_checkbox", "Checkbox Corner Radius", 0, 9, suffix="px"))

        lay.addWidget(_section_label("Sliders & Progress Bars"))
        f_sl = QtWidgets.QFormLayout()
        self.cmb_slider_thumb = self._make_combo("slider_thumb_style", [
            "Circle",
            "Square tactile with ridges",
            "Square flat",
        ])
        f_sl.addRow("Slider Handle Style:", self.cmb_slider_thumb)
        lay.addLayout(f_sl)
        lay.addWidget(self._make_slider_row("slider_track_height", "Slider Track Thickness", 4, 14, suffix="px"))

        lay.addWidget(_section_label("Inputs, Tabs, Lists & Scrollbars"))
        lay.addWidget(self._make_slider_row("radius_input", "Text Input Radius", 0, 20, suffix="px"))
        f_misc = QtWidgets.QFormLayout()
        self.cmb_tab_style = self._make_combo("tab_style", ["Underline indicator", "Floating pill", "Attached classic"])
        self.cmb_list_style = self._make_combo("list_item_style", ["Floating rounded pill", "Full-width solid", "Left accent bar"])
        self.cmb_scroll_style = self._make_combo("scrollbar_style", ["Overlay auto-hide", "Always visible slim", "Classic with arrows"])
        f_misc.addRow("Tab Bar Style:", self.cmb_tab_style)
        f_misc.addRow("List Row Style:", self.cmb_list_style)
        f_misc.addRow("Scrollbar Style:", self.cmb_scroll_style)
        lay.addLayout(f_misc)
        lay.addWidget(self._make_slider_row("radius_tab", "Tab Corner Radius", 0, 16, suffix="px"))
        lay.addWidget(self._make_slider_row("radius_list_item", "List Item / Card Radius", 0, 16, suffix="px"))
        lay.addWidget(self._make_slider_row("radius_scrollbar", "Scrollbar Radius", 0, 10, suffix="px", pill_mode=True))

        lay.addStretch(1)
        return _scroll_wrap(w)

    # ---------- Tab 3: Chrome & Shell ----------
    def _build_chrome_tab(self) -> QtWidgets.QScrollArea:
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)
        lay.setSpacing(6)

        lay.addWidget(_section_label("Window Decorations & Titlebar"))
        f1 = QtWidgets.QFormLayout()
        self.cmb_deco = self._make_combo("deco_engine", ["Recommend", "Aurorae", "Breeze", "Klassy"])
        self.cmb_title_align = self._make_combo("title_alignment", ["Center", "Left"])
        self.cmb_hdr_integ = self._make_combo("header_integration", ["Unified", "Distinct", "Tinted"])
        self.cmb_hdr_div = self._make_combo("header_divider", ["Seamless", "Subtle 1px hairline", "Clear contrast"])
        self.cmb_btn_place = self._make_combo("win_btn_placement", ["Right (KDE/Windows)", "Left (macOS)"])
        self.cmb_btn_style = self._make_combo("win_btn_style", [
            "Windows 11 (Fluent)",
            "Themed geometric (Squares + X)",
            "Traffic lights (colored)",
            "Traffic lights (hover)",
            "Monochrome minimal",
            "Outlined geometric",
        ])
        self.cmb_shadow = self._make_combo("shadow_size", ["None", "Small", "Medium", "Large"])
        f1.addRow("Decoration Engine:", self.cmb_deco)
        f1.addRow("Title Alignment:", self.cmb_title_align)
        f1.addRow("Header Integration:", self.cmb_hdr_integ)
        f1.addRow("Header Divider:", self.cmb_hdr_div)
        f1.addRow("Window Buttons:", self.cmb_btn_place)
        f1.addRow("Button Style:", self.cmb_btn_style)
        f1.addRow("Window Shadows:", self.cmb_shadow)
        lay.addLayout(f1)

        self.sl_tb_height = self._make_slider_row("titlebar_height", "Titlebar Height", 24, 44, suffix="px")
        lay.addWidget(self.sl_tb_height)

        self.sl_wbtn_size = self._make_slider_row("win_btn_size", "Window Button Size", 10, 20, suffix="px")
        lay.addWidget(self.sl_wbtn_size)

        for fname, label in [
            ("win_btn_close_color", "Close Button Color"),
            ("win_btn_max_color", "Maximize Button Color"),
            ("win_btn_min_color", "Minimize Button Color"),
        ]:
            lay.addWidget(self._make_color_row(fname, label))

        lay.addWidget(_section_label("Plasma Panel, Popups & Effects"))
        self.chk_floating = QtWidgets.QCheckBox("Floating Panel / Dock (rounded with edge margin)")
        self.chk_floating.toggled.connect(lambda v: self._set_attr("panel_floating", v))
        lay.addWidget(self.chk_floating)

        self.chk_notif_bar = QtWidgets.QCheckBox("Show accent stripe on notifications")
        self.chk_notif_bar.toggled.connect(lambda v: self._set_attr("notification_accent_bar", v))
        lay.addWidget(self.chk_notif_bar)

        self.sl_panel_h = self._make_slider_row("panel_height", "Panel Height", 32, 56, suffix="px")
        lay.addWidget(self.sl_panel_h)

        self.sl_panel_op = self._make_slider_row("panel_opacity", "Panel Opacity", 35, 100, suffix="%")
        lay.addWidget(self.sl_panel_op)

        self.sl_popup_op = self._make_slider_row("popup_opacity", "Popup / Dialog Opacity", 40, 100, suffix="%")
        lay.addWidget(self.sl_popup_op)

        f2 = QtWidgets.QFormLayout()
        self.cmb_panel_align = self._make_combo("panel_alignment", ["Left", "Center"])
        self.cmb_panel_trans = self._make_combo("panel_transparency_mode", ["Adaptive", "Translucent + Blur", "Opaque"])
        self.cmb_task_ind = self._make_combo("task_indicator", ["Bottom accent line", "Small dot/pill", "Filled rounded pill"])
        self.cmb_blur = self._make_combo("blur_level", ["Off", "Subtle Blur", "Frosted Glass", "Heavy Blur"])
        f2.addRow("Menu & Tasks Align:", self.cmb_panel_align)
        f2.addRow("Panel Transparency:", self.cmb_panel_trans)
        f2.addRow("Task Indicator:", self.cmb_task_ind)
        f2.addRow("KWin Blur Level:", self.cmb_blur)

        icon_row = QtWidgets.QHBoxLayout()
        icon_row.setContentsMargins(0, 0, 0, 0)
        icon_row.setSpacing(6)
        self.lbl_menu_icon_thumb = QtWidgets.QLabel()
        self.lbl_menu_icon_thumb.setFixedSize(22, 22)
        self.lbl_menu_icon_thumb.setAlignment(QtCore.Qt.AlignCenter)
        self.lbl_menu_icon_name = QtWidgets.QLabel("Default (K)")
        self.lbl_menu_icon_name.setStyleSheet("color: #94A3B8;")
        btn_pick_icon = QtWidgets.QPushButton("Choose…")
        btn_pick_icon.setFixedWidth(74)
        btn_pick_icon.clicked.connect(self._pick_panel_menu_icon)
        btn_clear_icon = QtWidgets.QPushButton("Clear")
        btn_clear_icon.setFixedWidth(54)
        btn_clear_icon.clicked.connect(self._clear_panel_menu_icon)
        icon_row.addWidget(self.lbl_menu_icon_thumb)
        icon_row.addWidget(self.lbl_menu_icon_name, 1)
        icon_row.addWidget(btn_pick_icon)
        icon_row.addWidget(btn_clear_icon)
        icon_wrap = QtWidgets.QWidget()
        icon_wrap.setLayout(icon_row)
        f2.addRow("Panel Menu Icon:", icon_wrap)
        lay.addLayout(f2)

        lay.addWidget(_section_label("Auto-Generate Themed Wallpaper & Menu Icon"))
        self.chk_auto_wall = QtWidgets.QCheckBox("Auto-generate themed wallpaper for new themes")
        self.chk_auto_wall.toggled.connect(self._on_auto_gen_toggled)
        lay.addWidget(self.chk_auto_wall)

        self.chk_auto_icon = QtWidgets.QCheckBox("Auto-generate themed panel menu icon for new themes")
        self.chk_auto_icon.toggled.connect(self._on_auto_gen_toggled)
        lay.addWidget(self.chk_auto_icon)

        self.chk_auto_on_preset = QtWidgets.QCheckBox("Also auto-generate & apply when switching Starter Presets")
        self.chk_auto_on_preset.toggled.connect(self._on_auto_gen_toggled)
        lay.addWidget(self.chk_auto_on_preset)

        f_auto = QtWidgets.QFormLayout()
        self.cmb_auto_wall_style = self._make_combo("auto_wallpaper_style", AUTO_WALLPAPER_STYLES)
        self.cmb_auto_icon_style = self._make_combo("auto_menu_icon_style", AUTO_MENU_ICON_STYLES)
        self.cmb_auto_wall_style.currentTextChanged.connect(lambda _v: self._emit_auto_prefs())
        self.cmb_auto_icon_style.currentTextChanged.connect(lambda _v: self._emit_auto_prefs())
        f_auto.addRow("Wallpaper Style:", self.cmb_auto_wall_style)
        f_auto.addRow("Menu Icon Style:", self.cmb_auto_icon_style)
        lay.addLayout(f_auto)

        gen_btns = QtWidgets.QHBoxLayout()
        gen_btns.setSpacing(6)
        btn_gen_both = QtWidgets.QPushButton("Generate & Apply Both")
        btn_gen_both.setToolTip("Procedurally generate a matching 1920x1080 wallpaper & 256x256 panel icon from your current colors and apply them")
        btn_gen_both.clicked.connect(lambda: self.generateAssetsRequested.emit(True, True))
        btn_gen_wall = QtWidgets.QPushButton("Wallpaper Only")
        btn_gen_wall.clicked.connect(lambda: self.generateAssetsRequested.emit(True, False))
        btn_gen_icon = QtWidgets.QPushButton("Icon Only")
        btn_gen_icon.clicked.connect(lambda: self.generateAssetsRequested.emit(False, True))
        gen_btns.addWidget(btn_gen_both, 2)
        gen_btns.addWidget(btn_gen_wall, 1)
        gen_btns.addWidget(btn_gen_icon, 1)
        lay.addLayout(gen_btns)

        lay.addStretch(1)
        return _scroll_wrap(w)

    # ---------- Tab 4: Identity & Export ----------
    def _build_identity_tab(self) -> QtWidgets.QScrollArea:
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)
        lay.setSpacing(6)

        lay.addWidget(_section_label("Theme Metadata"))
        f = QtWidgets.QFormLayout()
        self.ed_name = QtWidgets.QLineEdit()
        self.ed_name.textChanged.connect(lambda v: self._set_attr("name", v))
        self.ed_author = QtWidgets.QLineEdit()
        self.ed_author.textChanged.connect(lambda v: self._set_attr("author", v))
        self.ed_desc = QtWidgets.QLineEdit()
        self.ed_desc.textChanged.connect(lambda v: self._set_attr("description", v))
        self.cmb_polarity = self._make_combo("polarity", ["Dark", "Light", "Twilight", "Dual Pair"])
        self.cmb_wcag = self._make_combo("contrast_target", ["WCAG AA", "WCAG AAA", "Relaxed"])
        self.ed_font_ui = QtWidgets.QLineEdit()
        self.ed_font_ui.textChanged.connect(lambda v: self._set_attr("font_ui", v))
        self.ed_font_mono = QtWidgets.QLineEdit()
        self.ed_font_mono.textChanged.connect(lambda v: self._set_attr("font_mono", v))

        f.addRow("Theme Name:", self.ed_name)
        f.addRow("Author:", self.ed_author)
        f.addRow("Description:", self.ed_desc)
        f.addRow("Polarity:", self.cmb_polarity)
        f.addRow("Contrast Target:", self.cmb_wcag)
        f.addRow("UI Font:", self.ed_font_ui)
        f.addRow("Monospace Font:", self.ed_font_mono)
        lay.addLayout(f)

        lay.addWidget(_section_label("Components to Build"))
        self.comp_checks: Dict[str, QtWidgets.QCheckBox] = {}
        wired_options = [
            ("Color Scheme (.colors)", "System-wide KDE/Qt color palette (.colors)."),
            ("Plasma Style / Desktop Theme", "Frosted panel, popup, tooltip, switch & slider SVGs."),
            ("Window Decorations", "Aurorae titlebars, borders, shadows & caption buttons."),
            ("Global Theme / Look & Feel bundle", "Master System Settings bundle + Left/Center panel layout."),
            ("Qt6 Application Style (Union CSS)", "Native KDE Plasma 6.8 Union CSS widget styling."),
            ("Custom Wallpaper(s)", "Renders a 1920x1080 wallpaper from your selected backdrop."),
            ("Splash Screen (KSplash)", "Custom QtQuick 6 KSplash login transition screen."),
            ("SDDM Login Screen", "Stages a Qt6 SDDM theme with a 1-click sudo install-sddm.sh helper."),
            ("GTK 3 / GTK 4 CSS Overrides", "Writes matching colors & radii to ~/.config/gtk-3.0 & gtk-4.0 (with backup)."),
            ("Companion App Palettes (Konsole/Kate)", "Generates matching Konsole .colorscheme and Kate .theme files."),
        ]
        coming_soon_options = [
            ("Kvantum Qt6 Theme (Coming soon)", "Not wired yet — requires Kvantum SVG generator."),
            ("Icon Theme / Recolored Icons (Coming soon)", "Not wired yet — future Breeze accent folder recolorer."),
            ("Cursor Theme (Coming soon)", "Not wired yet — Plasma keeps Breeze Cursors for now."),
        ]
        for opt, tip in wired_options:
            cb = QtWidgets.QCheckBox(opt)
            cb.setToolTip(tip)
            cb.toggled.connect(self._on_components_changed)
            self.comp_checks[opt] = cb
            lay.addWidget(cb)

        for opt, tip in coming_soon_options:
            cb = QtWidgets.QCheckBox(opt)
            cb.setEnabled(False)
            cb.setChecked(False)
            cb.setToolTip(tip)
            cb.setStyleSheet("color: #64748B;")
            lay.addWidget(cb)

        lay.addWidget(_section_label("Notes, Must-Haves & Dealbreakers"))
        self.ed_mood = QtWidgets.QLineEdit()
        self.ed_mood.setPlaceholderText("Inspiration / mood (e.g., Tokyo Night meets frosted glass)")
        self.ed_mood.textChanged.connect(lambda v: self._set_attr("mood_notes", v))
        lay.addWidget(self.ed_mood)

        self.ed_must = QtWidgets.QLineEdit()
        self.ed_must.setPlaceholderText("Absolute must-haves (e.g., crisp at 150% HiDPI)")
        self.ed_must.textChanged.connect(lambda v: self._set_attr("must_haves", v))
        lay.addWidget(self.ed_must)

        self.ed_deal = QtWidgets.QLineEdit()
        self.ed_deal.setPlaceholderText("Dealbreakers to avoid (e.g., no heavy transparency on editors)")
        self.ed_deal.textChanged.connect(lambda v: self._set_attr("dealbreakers", v))
        lay.addWidget(self.ed_deal)

        lay.addStretch(1)
        return _scroll_wrap(w)

    # ---------- Helpers ----------
    def _make_color_row(self, field_name: str, label: str) -> ColorSwatchRow:
        row = ColorSwatchRow(field_name, label, getattr(self.spec, field_name))
        row.colorChanged.connect(self._on_color_changed)
        self._color_rows.setdefault(field_name, []).append(row)
        return row

    def _make_slider_row(
        self,
        field_name: str,
        label: str,
        lo: int,
        hi: int,
        suffix: str = "px",
        pill_mode: bool = False,
    ) -> SliderRow:
        row = SliderRow(field_name, label, lo, hi, getattr(self.spec, field_name), suffix=suffix, pill_mode=pill_mode)
        row.valueChanged.connect(self._on_int_changed)
        self._int_rows.setdefault(field_name, []).append(row)
        return row

    def _make_combo(self, field_name: str, options: List[str]) -> QtWidgets.QComboBox:
        cb = QtWidgets.QComboBox()
        cb.addItems(options)
        cb.currentTextChanged.connect(lambda val, f=field_name: self._set_attr(f, val))
        self._combo_rows.setdefault(field_name, []).append(cb)
        return cb

    def _set_attr(self, field_name: str, value):
        if self._updating_ui:
            return
        setattr(self.spec, field_name, value)
        if field_name in self._combo_rows:
            self._updating_ui = True
            for cmb in self._combo_rows[field_name]:
                idx = cmb.findText(str(value))
                if idx >= 0 and cmb.currentIndex() != idx:
                    cmb.setCurrentIndex(idx)
            self._updating_ui = False
        self.specChanged.emit()

    def _on_color_changed(self, field_name: str, new_hex: str):
        if self._updating_ui:
            return
        setattr(self.spec, field_name, new_hex)
        self._updating_ui = True
        for row in self._color_rows.get(field_name, []):
            row.set_color(new_hex)
        self._updating_ui = False
        self._update_quick_wcag()
        self._update_wcag_summary()
        self.specChanged.emit()

    def _on_int_changed(self, field_name: str, val: int):
        if self._updating_ui:
            return
        setattr(self.spec, field_name, val)
        self._updating_ui = True
        for row in self._int_rows.get(field_name, []):
            row.set_value(val)
        self._updating_ui = False
        self.specChanged.emit()

    def _on_master_radius(self, _field: str, val: int):
        if self._updating_ui:
            return
        self.spec.apply_concentric_scale(val)
        self._updating_ui = True
        for fname, rows in self._int_rows.items():
            if fname.startswith("radius_"):
                cur = getattr(self.spec, fname)
                for row in rows:
                    row.set_value(cur)
        self._updating_ui = False
        self.select_element(self._selected_element)
        self.specChanged.emit()

    def _on_auto_gen_toggled(self, _checked: bool):
        if self._updating_ui:
            return
        self.spec.auto_generate_wallpaper = self.chk_auto_wall.isChecked()
        self.spec.auto_generate_menu_icon = self.chk_auto_icon.isChecked()
        self._emit_auto_prefs()
        self.specChanged.emit()

    def _emit_auto_prefs(self):
        if self._updating_ui:
            return
        self.autoPrefsChanged.emit({
            "auto_generate_wallpaper": self.chk_auto_wall.isChecked(),
            "auto_wallpaper_style": self.cmb_auto_wall_style.currentText(),
            "auto_generate_menu_icon": self.chk_auto_icon.isChecked(),
            "auto_menu_icon_style": self.cmb_auto_icon_style.currentText(),
            "auto_generate_on_preset": self.chk_auto_on_preset.isChecked(),
        })

    def set_auto_on_preset(self, enabled: bool):
        self._updating_ui = True
        self.chk_auto_on_preset.setChecked(bool(enabled))
        self._updating_ui = False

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
        resolved = os.path.abspath(os.path.expanduser(path))
        pm = QtGui.QPixmap(resolved)
        if pm.isNull():
            QtWidgets.QMessageBox.warning(self, "Invalid Icon", f"Could not load icon image:\n{path}")
            return
        self.spec.panel_menu_icon_path = resolved
        self._sync_menu_icon_preview()
        self.specChanged.emit()

    def _clear_panel_menu_icon(self):
        if not self.spec.panel_menu_icon_path:
            return
        self.spec.panel_menu_icon_path = ""
        self._sync_menu_icon_preview()
        self.specChanged.emit()

    def _sync_menu_icon_preview(self):
        path = getattr(self.spec, "panel_menu_icon_path", "") or ""
        resolved = os.path.abspath(os.path.expanduser(path)) if path else ""
        if resolved and os.path.isfile(resolved):
            pm = QtGui.QPixmap(resolved)
            if not pm.isNull():
                self.lbl_menu_icon_thumb.setPixmap(
                    pm.scaled(20, 20, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)
                )
                self.lbl_menu_icon_name.setText(os.path.basename(resolved))
                self.lbl_menu_icon_name.setToolTip(resolved)
                self.lbl_menu_icon_name.setStyleSheet("")
                return
        self.lbl_menu_icon_thumb.clear()
        self.lbl_menu_icon_name.setText("Default (K)")
        self.lbl_menu_icon_name.setToolTip("Using default PlasmaDesign 'K' launcher badge")
        self.lbl_menu_icon_name.setStyleSheet("color: #94A3B8;")

    def _on_components_changed(self):
        if self._updating_ui:
            return
        self.spec.components = [k for k, cb in self.comp_checks.items() if cb.isChecked()]
        self.specChanged.emit()

    def sync_from_spec(self):
        self._updating_ui = True
        s = self.spec
        for fname, rows in self._color_rows.items():
            col = getattr(s, fname)
            for row in rows:
                row.set_color(col)
        for fname, rows in self._int_rows.items():
            val = getattr(s, fname)
            for row in rows:
                row.set_value(val)
        self.master_radius.set_value(s.radius_window_top)

        for fname, cmbs in self._combo_rows.items():
            val = str(getattr(s, fname))
            for cmb in cmbs:
                idx = cmb.findText(val)
                if idx >= 0:
                    cmb.setCurrentIndex(idx)

        self.chk_floating.setChecked(s.panel_floating)
        self.chk_notif_bar.setChecked(s.notification_accent_bar)
        self.chk_auto_wall.setChecked(bool(getattr(s, "auto_generate_wallpaper", True)))
        self.chk_auto_icon.setChecked(bool(getattr(s, "auto_generate_menu_icon", True)))
        self._sync_menu_icon_preview()

        self.ed_name.setText(s.name)
        self.ed_author.setText(s.author)
        self.ed_desc.setText(s.description)
        self.ed_font_ui.setText(s.font_ui)
        self.ed_font_mono.setText(s.font_mono)
        self.ed_mood.setText(s.mood_notes)
        self.ed_must.setText(s.must_haves)
        self.ed_deal.setText(s.dealbreakers)

        for opt, cb in self.comp_checks.items():
            key_word = opt.split(" ")[0].lower()
            cb.setChecked(any(key_word in c.lower() for c in s.components))

        self._update_quick_wcag()
        self._update_wcag_summary()
        self._updating_ui = False
