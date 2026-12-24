"""
Interactive QPainter-based KDE Plasma 6 Desktop Preview Canvas.
Users can hover and click directly on UI elements (panels, popups, titlebars,
window buttons, views, buttons, inputs, tabs, controls, tooltips, notifications)
to select and edit them in real time.
"""

from __future__ import annotations

import os
from typing import List, Optional, Tuple

from qt_compat import QtCore, QtGui, QtWidgets, Signal, mouse_pos_f
from theme_model import (
    ELEMENT_DEFINITIONS,
    ThemeSpec,
    best_text_on,
    blend_hex,
    hex_to_rgb,
)


def qcolor(hex_str: str, alpha: int = 255) -> QtGui.QColor:
    r, g, b = hex_to_rgb(hex_str)
    return QtGui.QColor(r, g, b, max(0, min(255, int(alpha))))


def mixed_corners_path(rect: QtCore.QRectF, r_top: float, r_bottom: float) -> QtGui.QPainterPath:
    """Create a rounded rectangle path with independent top and bottom radii."""
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    rt = max(0.0, min(float(r_top), w / 2.0, h / 2.0))
    rb = max(0.0, min(float(r_bottom), w / 2.0, h / 2.0))

    path = QtGui.QPainterPath()
    path.moveTo(x + rt, y)
    path.lineTo(x + w - rt, y)
    if rt > 0:
        path.arcTo(x + w - 2 * rt, y, 2 * rt, 2 * rt, 90, -90)
    path.lineTo(x + w, y + h - rb)
    if rb > 0:
        path.arcTo(x + w - 2 * rb, y + h - 2 * rb, 2 * rb, 2 * rb, 0, -90)
    path.lineTo(x + rb, y + h)
    if rb > 0:
        path.arcTo(x, y + h - 2 * rb, 2 * rb, 2 * rb, 270, -90)
    path.lineTo(x, y + rt)
    if rt > 0:
        path.arcTo(x, y, 2 * rt, 2 * rt, 180, -90)
    path.closeSubpath()
    return path


def rounded_path(rect: QtCore.QRectF, radius: float) -> QtGui.QPainterPath:
    r = max(0.0, min(float(radius), rect.width() / 2.0, rect.height() / 2.0))
    path = QtGui.QPainterPath()
    path.addRoundedRect(rect, r, r)
    return path


def draw_soft_shadow(
    painter: QtGui.QPainter,
    rect: QtCore.QRectF,
    r_top: float,
    r_bottom: float,
    spread: int,
    y_offset: int,
    base_alpha: int,
):
    if spread <= 0 or base_alpha <= 0:
        return
    steps = max(4, min(10, spread // 2))
    for i in range(steps, 0, -1):
        frac = i / steps
        expand = spread * frac
        alpha = int(base_alpha * (1.0 - frac * 0.85) / steps * 2.2)
        s_rect = rect.adjusted(-expand, -expand * 0.5 + y_offset, expand, expand + y_offset)
        p = mixed_corners_path(s_rect, r_top + expand * 0.6, r_bottom + expand * 0.6)
        painter.fillPath(p, QtGui.QColor(0, 0, 0, max(1, min(60, alpha))))


class PlasmaPreviewCanvas(QtWidgets.QWidget):
    elementSelected = Signal(str)

    CUSTOM_WALLPAPER_LABEL = "Custom Image"

    WALLPAPERS = {
        "Dark Nebula": ("#0B1220", "#16243D", "#1E3A5F", "#2A1F4D"),
        "Plasma Ocean": ("#0A192F", "#123456", "#1D6F96", "#102A43"),
        "Nordic Daylight": ("#DCE7F3", "#C5D8EC", "#EBF2F7", "#B8CCE2"),
        "Warm Dusk": ("#1D1419", "#3B222C", "#6B3A3E", "#281B24"),
        "Textured Grid": ("#182233", "#2A3C56", "#38BDF8", "#818CF8"),
        "Dark Textured Grid": ("#101216", "#16191E", "#122852", "#1D2738"),
    }

    def __init__(self, spec: ThemeSpec, parent=None):
        super().__init__(parent)
        self.spec = spec
        self.selected_element: str = "button"
        self.hovered_element: Optional[str] = None
        self.wallpaper_name: str = "Dark Nebula"
        self.custom_wallpaper_path: str = ""
        self._custom_wall_pixmap: Optional[QtGui.QPixmap] = None
        self._custom_wall_cache_key: Optional[Tuple[str, float]] = None
        self.show_overlays: bool = True
        self._hitboxes: List[Tuple[str, QtCore.QRectF]] = []
        self._active_win_offset = QtCore.QPointF(0.0, 0.0)
        self._active_win_rect = QtCore.QRectF()
        self._drag_target: Optional[str] = None
        self._drag_start_pos = QtCore.QPointF()
        self._drag_start_offset = QtCore.QPointF()
        self._dragging: bool = False
        self._drag_press_hit: Optional[str] = None
        self._checkbox_on: bool = True
        self._checkbox_rect = QtCore.QRectF()
        self._checkbox2_on: bool = False
        self._checkbox2_rect = QtCore.QRectF()
        self._radio_index: int = 0
        self._radio_rects: List[QtCore.QRectF] = []
        self._combo_options: List[str] = ["Stormy Night", "Union (CSS)", "Breeze"]
        self._combo_index: int = 0
        self._combo_rect = QtCore.QRectF()
        self._spin_value: int = 88
        self._spin_up_rect = QtCore.QRectF()
        self._spin_down_rect = QtCore.QRectF()
        self._switch_on: bool = True
        self._switch_rect = QtCore.QRectF()
        self._slider_value: float = 0.65
        self._slider_track_rect = QtCore.QRectF()
        self._slider_hit_rect = QtCore.QRectF()
        self._launcher_open: bool = True
        self._kickoff_rect = QtCore.QRectF()
        self._menu_icon_pixmap: Optional[QtGui.QPixmap] = None
        self._menu_icon_cache_key: Optional[Tuple[str, float]] = None
        self._texture_tile: Optional[QtGui.QPixmap] = None
        self._dark_tile_cache: Optional[Tuple[Tuple[str, ...], QtGui.QPixmap]] = None

        self.setMouseTracking(True)
        self.setMinimumSize(640, 520)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)

    def reset_window_position(self):
        self._active_win_offset = QtCore.QPointF(0.0, 0.0)
        self.update()

    def set_spec(self, spec: ThemeSpec):
        self.spec = spec
        self.update()

    def _load_custom_wallpaper_pixmap(self) -> Optional[QtGui.QPixmap]:
        path = self.custom_wallpaper_path
        if not path or not os.path.isfile(path):
            return None
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            return None
        key = (path, mtime)
        if self._custom_wall_cache_key == key and self._custom_wall_pixmap is not None:
            return self._custom_wall_pixmap
        pm = QtGui.QPixmap(path)
        if pm.isNull():
            return None
        self._custom_wall_pixmap = pm
        self._custom_wall_cache_key = key
        return pm

    def set_custom_wallpaper(self, path: str) -> bool:
        resolved = os.path.abspath(os.path.expanduser(path.strip())) if path else ""
        if not resolved or not os.path.isfile(resolved):
            return False
        pm = QtGui.QPixmap(resolved)
        if pm.isNull():
            return False
        self.custom_wallpaper_path = resolved
        try:
            mtime = os.path.getmtime(resolved)
        except OSError:
            mtime = 0.0
        self._custom_wall_pixmap = pm
        self._custom_wall_cache_key = (resolved, mtime)
        self.wallpaper_name = self.CUSTOM_WALLPAPER_LABEL
        self.update()
        return True

    def set_wallpaper(self, name: str):
        if name in self.WALLPAPERS:
            self.wallpaper_name = name
            self.update()
        elif name == self.CUSTOM_WALLPAPER_LABEL:
            if self._load_custom_wallpaper_pixmap() is not None:
                self.wallpaper_name = self.CUSTOM_WALLPAPER_LABEL
                self.update()
        elif name and os.path.isfile(os.path.expanduser(name)):
            self.set_custom_wallpaper(name)

    def set_selected_element(self, element_key: str, emit_signal: bool = False):
        if element_key in ELEMENT_DEFINITIONS:
            self.selected_element = element_key
            if element_key == "popup":
                self._launcher_open = True
            if emit_signal:
                self.elementSelected.emit(element_key)
            self.update()

    def _register_hit(self, key: str, rect: QtCore.QRectF):
        self._hitboxes.append((key, QtCore.QRectF(rect)))

    def _hit_test(self, pos: QtCore.QPointF) -> Optional[str]:
        # Reverse order: top-most drawn elements win
        for key, rect in reversed(self._hitboxes):
            if rect.contains(pos):
                return key
        return None

    def _cursor_for_hit(self, hit: Optional[str]):
        if self._dragging:
            return QtCore.Qt.ClosedHandCursor
        if hit == "titlebar":
            return QtCore.Qt.OpenHandCursor
        if hit:
            return QtCore.Qt.PointingHandCursor
        return QtCore.Qt.ArrowCursor

    def _set_slider_from_x(self, x: float):
        w = self._slider_track_rect.width()
        if w > 0:
            self._slider_value = max(0.0, min(1.0, (x - self._slider_track_rect.left()) / w))

    def mouseMoveEvent(self, event):
        pos = mouse_pos_f(event)
        if self._drag_target == "slider":
            self._set_slider_from_x(pos.x())
            self.update()
            return
        if self._drag_target == "active_window":
            delta = pos - self._drag_start_pos
            if not self._dragging and (delta.x() ** 2 + delta.y() ** 2) >= 16.0:
                self._dragging = True
                self.setCursor(QtCore.Qt.ClosedHandCursor)
            if self._dragging:
                self._active_win_offset = self._drag_start_offset + delta
                self.update()
            return

        hit = self._hit_test(pos)
        if hit != self.hovered_element:
            self.hovered_element = hit
            self.setCursor(self._cursor_for_hit(hit))
            self.update()

    def leaveEvent(self, event):
        if self._drag_target is None and self.hovered_element is not None:
            self.hovered_element = None
            self.setCursor(QtCore.Qt.ArrowCursor)
            self.update()

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton:
            pos = mouse_pos_f(event)
            hit = self._hit_test(pos)
            # Alt + drag anywhere on the active window moves it (KDE Plasma style)
            if (event.modifiers() & QtCore.Qt.AltModifier) and self._active_win_rect.contains(pos):
                self._drag_target = "active_window"
                self._drag_press_hit = None
                self._drag_start_pos = pos
                self._drag_start_offset = QtCore.QPointF(self._active_win_offset)
                self._dragging = True
                self.setCursor(QtCore.Qt.ClosedHandCursor)
                self.update()
                return
            # Dragging the active titlebar moves the window; clicking selects it
            if hit == "titlebar":
                self._drag_target = "active_window"
                self._drag_press_hit = "titlebar"
                self._drag_start_pos = pos
                self._drag_start_offset = QtCore.QPointF(self._active_win_offset)
                self._dragging = False
                return
            if hit:
                if hit == "panel" and self._kickoff_rect.contains(pos):
                    self._launcher_open = not self._launcher_open
                    self.selected_element = "popup" if self._launcher_open else "panel"
                    self.elementSelected.emit(self.selected_element)
                    self.update()
                    return
                if hit == "controls":
                    if self._slider_hit_rect.contains(pos):
                        self._drag_target = "slider"
                        self._drag_press_hit = None
                        self._dragging = True
                        self._set_slider_from_x(pos.x())
                        self.selected_element = hit
                        self.elementSelected.emit(hit)
                        self.setCursor(QtCore.Qt.ClosedHandCursor)
                        self.update()
                        return
                    if self._checkbox_rect.contains(pos):
                        self._checkbox_on = not self._checkbox_on
                    elif self._checkbox2_rect.contains(pos):
                        self._checkbox2_on = not self._checkbox2_on
                    elif self._switch_rect.contains(pos):
                        self._switch_on = not self._switch_on
                    else:
                        for r_idx, r_rect in enumerate(self._radio_rects):
                            if r_rect.contains(pos):
                                self._radio_index = r_idx
                                break
                elif hit == "input":
                    if self._combo_rect.contains(pos):
                        self._combo_index = (self._combo_index + 1) % len(self._combo_options)
                    elif self._spin_up_rect.contains(pos):
                        self._spin_value = min(100, self._spin_value + 2)
                    elif self._spin_down_rect.contains(pos):
                        self._spin_value = max(0, self._spin_value - 2)
                self.selected_element = hit
                self.elementSelected.emit(hit)
                self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton and self._drag_target is not None:
            was_dragging = self._dragging
            press_hit = self._drag_press_hit
            self._drag_target = None
            self._dragging = False
            self._drag_press_hit = None
            if not was_dragging and press_hit:
                self.selected_element = press_hit
                self.elementSelected.emit(press_hit)
            pos = mouse_pos_f(event)
            self.hovered_element = self._hit_test(pos)
            self.setCursor(self._cursor_for_hit(self.hovered_element))
            self.update()

    def mouseDoubleClickEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton:
            pos = mouse_pos_f(event)
            if self._hit_test(pos) == "titlebar":
                self._drag_target = None
                self._dragging = False
                self._drag_press_hit = None
                self.reset_window_position()

    def _font(self, size_offset: int = 0, bold: bool = False, mono: bool = False) -> QtGui.QFont:
        family = self.spec.font_mono if mono else self.spec.font_ui
        f = QtGui.QFont(family)
        if not QtGui.QFontInfo(f).exactMatch():
            f = QtGui.QFont("Monospace" if mono else "Sans Serif")
        f.setPointSize(max(7, self.spec.font_size + size_offset))
        f.setBold(bold)
        return f

    def paintEvent(self, event):
        self._hitboxes.clear()
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
        painter.setRenderHint(QtGui.QPainter.TextAntialiasing, True)

        w = float(self.width())
        h = float(self.height())
        s = self.spec

        # 1. Atmospheric Wallpaper Backdrop
        self._draw_wallpaper(painter, w, h)

        # Layout metrics scaled cleanly to widget size
        pad = max(14.0, min(26.0, w * 0.025))
        panel_h = float(max(34, min(56, s.panel_height)))
        panel_margin = float(s.panel_margin if s.panel_floating else 0)
        desktop_bottom = h - panel_h - panel_margin - 12.0

        # 2. Inactive Background Window (upper-left)
        inact_w = min(310.0, w * 0.42)
        inact_h = min(190.0, desktop_bottom * 0.42)
        inact_rect = QtCore.QRectF(pad + 6, pad + 30, inact_w, inact_h)
        self._draw_inactive_window(painter, inact_rect)

        # 3. Active Application Window (center-right, draggable via titlebar or Alt+drag)
        act_w = min(560.0, max(360.0, w * 0.64))
        act_h = min(400.0, max(290.0, desktop_bottom * 0.72))
        base_act_x = max(pad + 60, (w - act_w) * 0.66)
        if base_act_x + act_w > w - pad:
            base_act_x = w - pad - act_w
        base_act_y = max(pad + 54, (desktop_bottom - act_h) * 0.42)

        min_act_x = -act_w + 100.0
        max_act_x = w - 100.0
        min_act_y = 4.0
        max_act_y = max(min_act_y, desktop_bottom - 34.0)

        act_x = max(min_act_x, min(max_act_x, base_act_x + self._active_win_offset.x()))
        act_y = max(min_act_y, min(max_act_y, base_act_y + self._active_win_offset.y()))
        self._active_win_offset = QtCore.QPointF(act_x - base_act_x, act_y - base_act_y)

        act_rect = QtCore.QRectF(act_x, act_y, act_w, act_h)
        self._active_win_rect = QtCore.QRectF(act_rect)
        self._draw_active_window(painter, act_rect)

        # 4. Plasma Notification Toast (top-right)
        notif_w = min(245.0, w * 0.32)
        notif_h = 68.0
        notif_rect = QtCore.QRectF(w - pad - notif_w, pad + 30, notif_w, notif_h)
        self._draw_notification(painter, notif_rect)

        # 5. Plasma Launcher / Tray Popup (above panel, aligned with Left or Center panel menu)
        if self._launcher_open:
            pop_w = min(230.0, w * 0.30)
            pop_h = min(215.0, max(165.0, desktop_bottom * 0.46))
            if s.panel_alignment == "Center":
                pop_x = max(pad, min(w - pad - pop_w, (w - pop_w) / 2.0))
            else:
                pop_x = pad + (panel_margin * 0.5)
            pop_y = desktop_bottom - pop_h + 2
            pop_rect = QtCore.QRectF(pop_x, pop_y, pop_w, pop_h)
            self._draw_plasma_popup(painter, pop_rect)

        # 6. Plasma Panel / Floating Dock (bottom)
        if s.panel_floating:
            panel_rect = QtCore.QRectF(pad, h - panel_h - panel_margin, w - 2 * pad, panel_h)
        else:
            panel_rect = QtCore.QRectF(0, h - panel_h, w, panel_h)
        self._draw_panel(painter, panel_rect)

        # 7. Interactive Selection & Hover Outlines + Top Status Chip
        if self.show_overlays:
            self._draw_selection_overlays(painter, w)

        painter.end()

    def _get_texture_tile(self) -> QtGui.QPixmap:
        if self._texture_tile is not None:
            return self._texture_tile
        tile_sz = 64
        pm = QtGui.QPixmap(tile_sz, tile_sz)
        pm.fill(QtCore.Qt.transparent)
        p = QtGui.QPainter(pm)
        p.setRenderHint(QtGui.QPainter.Antialiasing, True)

        # Alternating subtle geometric checker facets
        half = tile_sz // 2
        p.fillRect(0, 0, half, half, QtGui.QColor(255, 255, 255, 16))
        p.fillRect(half, half, half, half, QtGui.QColor(255, 255, 255, 16))
        p.fillRect(half, 0, half, half, QtGui.QColor(0, 0, 0, 18))
        p.fillRect(0, half, half, half, QtGui.QColor(0, 0, 0, 18))

        # Diagonal woven cross-hatch texture lines
        p.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, 18), 1.0))
        for offset in range(-tile_sz, tile_sz * 2, 16):
            p.drawLine(offset, 0, offset + tile_sz, tile_sz)
        p.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0, 22), 1.0))
        for offset in range(-tile_sz, tile_sz * 2, 16):
            p.drawLine(offset + tile_sz, 0, offset, tile_sz)

        # Crisp major grid lines + intersection dots so window opacity is unmistakable
        p.setPen(QtGui.QPen(QtGui.QColor(226, 232, 240, 42), 1.0))
        p.drawLine(0, 0, tile_sz, 0)
        p.drawLine(0, 0, 0, tile_sz)
        p.drawLine(0, half, tile_sz, half)
        p.drawLine(half, 0, half, tile_sz)

        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(QtGui.QColor(248, 250, 252, 85))
        for gx in (0, half):
            for gy in (0, half):
                p.drawEllipse(QtCore.QPointF(gx + 0.5, gy + 0.5), 1.5, 1.5)

        p.end()
        self._texture_tile = pm
        return pm

    def _get_dark_theme_tile(self) -> QtGui.QPixmap:
        """Build a seamlessly tileable 256x256 dark textured grid using the theme's darker colors."""
        s = self.spec
        key = (s.view_bg, s.window_bg, s.elevated_bg, s.header_bg, s.border_color, s.accent_primary, s.text_muted)
        if self._dark_tile_cache is not None and self._dark_tile_cache[0] == key:
            return self._dark_tile_cache[1]

        tile_sz = 256
        cell = 64
        pm = QtGui.QPixmap(tile_sz, tile_sz)
        pm.fill(qcolor(blend_hex(s.view_bg, s.header_bg, 0.14)))
        p = QtGui.QPainter(pm)
        p.setRenderHint(QtGui.QPainter.Antialiasing, True)

        # Alternating subtle dark charcoal / deep navy checker facets (perfectly periodic over 256px)
        facet_light = qcolor(blend_hex(s.window_bg, s.header_bg, 0.24), 195)
        facet_dark = qcolor(blend_hex(s.view_bg, "#000000", 0.22), 185)
        for gy in range(0, tile_sz, cell):
            for gx in range(0, tile_sz, cell):
                is_alt = ((gx // cell) + (gy // cell)) % 2 == 0
                p.fillRect(gx, gy, cell, cell, facet_light if is_alt else facet_dark)

        # Subtle periodic diagonal woven cross-hatch (16px pitch wraps seamlessly across 256px)
        p.setPen(QtGui.QPen(qcolor(s.header_bg, 115), 1.0))
        for offset in range(-tile_sz, tile_sz * 2, 16):
            p.drawLine(offset, 0, offset + tile_sz, tile_sz)
        p.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0, 80), 1.0))
        for offset in range(-tile_sz, tile_sz * 2, 16):
            p.drawLine(offset + tile_sz, 0, offset, tile_sz)

        # Subtle diagonal dark-blue tonal band (wraps seamlessly via 3 tiled passes)
        band_col = qcolor(s.header_bg, 72)
        for shift in (-tile_sz, 0, tile_sz):
            path = QtGui.QPainterPath()
            path.moveTo(shift, 0)
            path.lineTo(shift + 52, 0)
            path.lineTo(shift + tile_sz + 52, tile_sz)
            path.lineTo(shift + tile_sz, tile_sz)
            path.closeSubpath()
            p.fillPath(path, band_col)

        # Fine 32px sub-grid + crisp 64px major architectural grid
        p.setPen(QtGui.QPen(qcolor(s.elevated_bg, 105), 1.0))
        for pos in range(32, tile_sz, 64):
            p.drawLine(pos, 0, pos, tile_sz)
            p.drawLine(0, pos, tile_sz, pos)

        p.setPen(QtGui.QPen(qcolor(s.border_color, 155), 1.0))
        for pos in range(0, tile_sz, cell):
            p.drawLine(pos, 0, pos, tile_sz)
            p.drawLine(0, pos, tile_sz, pos)

        # Subtle machined corner pins at 64px intersections
        p.setPen(QtCore.Qt.NoPen)
        pin_col = qcolor(blend_hex(s.accent_primary, s.text_muted, 0.45), 145)
        p.setBrush(pin_col)
        for gy in range(0, tile_sz, cell):
            for gx in range(0, tile_sz, cell):
                p.drawEllipse(QtCore.QPointF(gx + 0.5, gy + 0.5), 1.6, 1.6)

        p.end()
        self._dark_tile_cache = (key, pm)
        return pm

    def _draw_wallpaper(self, painter: QtGui.QPainter, w: float, h: float):
        if self.wallpaper_name == self.CUSTOM_WALLPAPER_LABEL:
            pm = self._load_custom_wallpaper_pixmap()
            if pm is not None and not pm.isNull() and w > 0 and h > 0:
                pw, ph = float(pm.width()), float(pm.height())
                if pw > 0 and ph > 0:
                    target_ratio = w / h
                    src_ratio = pw / ph
                    if src_ratio > target_ratio:
                        crop_w = ph * target_ratio
                        src_rect = QtCore.QRectF((pw - crop_w) / 2.0, 0.0, crop_w, ph)
                    else:
                        crop_h = pw / target_ratio
                        src_rect = QtCore.QRectF(0.0, (ph - crop_h) / 2.0, pw, crop_h)
                    painter.save()
                    painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform, True)
                    painter.drawPixmap(QtCore.QRectF(0.0, 0.0, w, h), pm, src_rect)
                    painter.restore()
                    return

        if self.wallpaper_name == "Dark Textured Grid":
            painter.drawTiledPixmap(QtCore.QRectF(0, 0, w, h), self._get_dark_theme_tile())
            return

        c1, c2, c3, c4 = self.WALLPAPERS.get(self.wallpaper_name, self.WALLPAPERS["Dark Nebula"])
        grad = QtGui.QLinearGradient(0, 0, w, h)
        grad.setColorAt(0.0, qcolor(c1))
        grad.setColorAt(0.55, qcolor(c2))
        grad.setColorAt(1.0, qcolor(c1))
        painter.fillRect(QtCore.QRectF(0, 0, w, h), grad)

        # Soft glowing ambient orbs so translucency is visually obvious
        orb1 = QtGui.QRadialGradient(w * 0.25, h * 0.72, max(w, h) * 0.45)
        orb1.setColorAt(0.0, qcolor(c3, 130))
        orb1.setColorAt(1.0, qcolor(c3, 0))
        painter.fillRect(QtCore.QRectF(0, 0, w, h), orb1)

        orb2 = QtGui.QRadialGradient(w * 0.80, h * 0.22, max(w, h) * 0.40)
        orb2.setColorAt(0.0, qcolor(c4, 125))
        orb2.setColorAt(1.0, qcolor(c4, 0))
        painter.fillRect(QtCore.QRectF(0, 0, w, h), orb2)

        # Subtle accent tint orb
        orb3 = QtGui.QRadialGradient(w * 0.55, h * 0.88, max(w, h) * 0.32)
        orb3.setColorAt(0.0, qcolor(self.spec.accent_primary, 55))
        orb3.setColorAt(1.0, qcolor(self.spec.accent_primary, 0))
        painter.fillRect(QtCore.QRectF(0, 0, w, h), orb3)

        if self.wallpaper_name == "Textured Grid":
            # Luminous diagonal accent ribbons to test translucency over bright & dark zones
            ribbon1 = QtGui.QPainterPath()
            ribbon1.moveTo(0, h * 0.68)
            ribbon1.lineTo(w, h * 0.18)
            ribbon1.lineTo(w, h * 0.34)
            ribbon1.lineTo(0, h * 0.84)
            ribbon1.closeSubpath()
            r1_grad = QtGui.QLinearGradient(0, h * 0.75, w, h * 0.25)
            r1_grad.setColorAt(0.0, QtGui.QColor(56, 189, 248, 70))
            r1_grad.setColorAt(0.5, QtGui.QColor(147, 197, 253, 95))
            r1_grad.setColorAt(1.0, QtGui.QColor(129, 140, 248, 75))
            painter.fillPath(ribbon1, r1_grad)

            ribbon2 = QtGui.QPainterPath()
            ribbon2.moveTo(w * 0.15, 0)
            ribbon2.lineTo(w * 0.32, 0)
            ribbon2.lineTo(w * 0.92, h)
            ribbon2.lineTo(w * 0.75, h)
            ribbon2.closeSubpath()
            painter.fillPath(ribbon2, QtGui.QColor(248, 250, 252, 34))

            # Crisp seamless architectural weave + grid tile
            painter.drawTiledPixmap(QtCore.QRectF(0, 0, w, h), self._get_texture_tile())

    def _shadow_params(self, active: bool) -> Tuple[int, int, int]:
        mapping = {
            "None": (0, 0, 0),
            "Small": (8, 3, 75),
            "Medium": (16, 6, 115),
            "Large": (24, 9, 150),
        }
        sp, yo, al = mapping.get(self.spec.shadow_size, (16, 6, 115))
        if not active:
            return (int(sp * 0.55), int(yo * 0.5), int(al * 0.5))
        return (sp, yo, al)

    def _draw_window_border(self, painter: QtGui.QPainter, path: QtGui.QPainterPath, active: bool):
        s = self.spec
        if s.window_border_style == "None":
            return
        bw = max(1, s.window_border_width)
        if s.window_border_style == "Accent Active" and active:
            col = qcolor(s.accent_primary, 210)
            bw = max(1, bw)
        elif s.window_border_style == "Medium (2px)":
            col = qcolor(s.border_color, 220 if active else 140)
            bw = 2
        else:
            col = qcolor(s.border_color, 200 if active else 120)
            bw = 1
        painter.setPen(QtGui.QPen(col, bw))
        painter.drawPath(path)

    def _draw_inactive_window(self, painter: QtGui.QPainter, rect: QtCore.QRectF):
        s = self.spec
        sp, yo, al = self._shadow_params(active=False)
        draw_soft_shadow(painter, rect, s.radius_window_top, s.radius_window_bottom, sp, yo, al)

        win_path = mixed_corners_path(rect, s.radius_window_top, s.radius_window_bottom)
        painter.save()
        painter.setClipPath(win_path)

        # Body (respects window_opacity)
        win_alpha = int(255 * max(0.35, min(1.0, s.window_opacity / 100.0)))
        tb_alpha = int(255 * max(0.35, min(1.0, s.titlebar_opacity / 100.0)))
        tb_h = float(max(24, min(42, s.titlebar_height)))
        tb_rect = QtCore.QRectF(rect.x(), rect.y(), rect.width(), tb_h)
        body_rect = QtCore.QRectF(rect.x(), tb_rect.bottom(), rect.width(), rect.height() - tb_h)

        painter.fillRect(body_rect, qcolor(s.window_bg, win_alpha))
        painter.fillRect(tb_rect, qcolor(s.inactive_header_bg, tb_alpha))
        self._register_hit("inactive_titlebar", tb_rect)

        # Title text
        hdr_fg = best_text_on(s.inactive_header_bg, "#F8FAFC", "#0F172A")
        muted_hdr = blend_hex(hdr_fg, s.inactive_header_bg, 0.42)
        painter.setFont(self._font(-1, bold=False))
        painter.setPen(qcolor(muted_hdr))
        left_mode = s.win_btn_placement.startswith("Left")
        is_win11 = s.win_btn_style in ("Windows 11 (Fluent)", "Themed geometric (Squares + X)")
        is_themed_sq = s.win_btn_style == "Themed geometric (Squares + X)"
        align = QtCore.Qt.AlignCenter if s.title_alignment == "Center" else (QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft)
        pad_btns = 112 if is_win11 else 66
        text_rect = tb_rect.adjusted(pad_btns if left_mode else 14, 0, -(14 if left_mode else pad_btns), 0)
        painter.drawText(text_rect, align, "Background Window (Inactive)")

        # Dimmed window control buttons
        btn_y = tb_rect.center().y()
        if is_themed_sq:
            btn_w = 34.0
            syms = [
                ("x", s.win_btn_close_color),
                ("+", s.win_btn_max_color),
                ("-", s.win_btn_min_color),
            ] if not left_mode else [
                ("x", s.win_btn_close_color),
                ("-", s.win_btn_min_color),
                ("+", s.win_btn_max_color),
            ]
            for idx, (sym, col) in enumerate(syms):
                cx = (tb_rect.left() + (idx + 0.5) * btn_w) if left_mode else (tb_rect.right() - (idx + 0.5) * btn_w)
                if sym == "x":
                    r = 4.4
                    painter.setBrush(QtCore.Qt.NoBrush)
                    painter.setPen(QtGui.QPen(qcolor(col, 130), 1.6, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin))
                    painter.drawLine(QtCore.QPointF(cx - r, btn_y - r), QtCore.QPointF(cx + r, btn_y + r))
                    painter.drawLine(QtCore.QPointF(cx + r, btn_y - r), QtCore.QPointF(cx - r, btn_y + r))
                elif sym == "+":
                    sq = 9.6
                    painter.setBrush(qcolor(col, 32))
                    painter.setPen(QtGui.QPen(qcolor(col, 130), 1.5))
                    painter.drawRoundedRect(QtCore.QRectF(cx - sq / 2, btn_y - sq / 2, sq, sq), 1.8, 1.8)
                else:
                    sq = 5.0
                    painter.setBrush(qcolor(col, 115))
                    painter.setPen(QtGui.QPen(qcolor(col, 130), 1.1))
                    painter.drawRoundedRect(QtCore.QRectF(cx - sq / 2, btn_y - sq / 2, sq, sq), 1.0, 1.0)
        elif is_win11:
            btn_w = 34.0
            syms = ["x", "+", "-"] if not left_mode else ["x", "-", "+"]
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.setPen(QtGui.QPen(qcolor(muted_hdr, 185), 1.1, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin))
            for idx, sym in enumerate(syms):
                cx = (tb_rect.left() + (idx + 0.5) * btn_w) if left_mode else (tb_rect.right() - (idx + 0.5) * btn_w)
                r = 4.2
                if sym == "x":
                    painter.drawLine(QtCore.QPointF(cx - r, btn_y - r), QtCore.QPointF(cx + r, btn_y + r))
                    painter.drawLine(QtCore.QPointF(cx + r, btn_y - r), QtCore.QPointF(cx - r, btn_y + r))
                elif sym == "+":
                    painter.drawRoundedRect(QtCore.QRectF(cx - r, btn_y - r, r * 2, r * 2), 1.3, 1.3)
                else:
                    painter.drawLine(QtCore.QPointF(cx - r, btn_y), QtCore.QPointF(cx + r, btn_y))
        else:
            for idx in range(3):
                bx = (tb_rect.left() + 14 + idx * 16) if left_mode else (tb_rect.right() - 14 - idx * 16)
                painter.setPen(QtCore.Qt.NoPen)
                painter.setBrush(qcolor(s.text_muted, 95))
                painter.drawEllipse(QtCore.QPointF(bx, btn_y), 4.5, 4.5)

        # Subtle content lines inside inactive window
        inner = QtCore.QRectF(rect.x() + 14, tb_rect.bottom() + 14, rect.width() - 28, rect.height() - tb_h - 24)
        painter.fillPath(rounded_path(inner, max(2, s.radius_input)), qcolor(s.view_bg, 220))
        painter.setPen(qcolor(s.text_muted, 150))
        painter.setFont(self._font(-1))
        painter.drawText(inner.adjusted(10, 10, -10, -10), QtCore.Qt.AlignLeft | QtCore.Qt.AlignTop, "Dolphin — ~/Documents\nInactive window preview")
        painter.restore()

        self._draw_window_border(painter, win_path, active=False)

    def _draw_active_window(self, painter: QtGui.QPainter, rect: QtCore.QRectF):
        s = self.spec
        sp, yo, al = self._shadow_params(active=True)
        draw_soft_shadow(painter, rect, s.radius_window_top, s.radius_window_bottom, sp, yo, al)

        win_path = mixed_corners_path(rect, s.radius_window_top, s.radius_window_bottom)
        painter.save()
        painter.setClipPath(win_path)

        # --- Titlebar & Regions (with independent per-element opacity) ---
        tb_h = float(max(26, min(44, s.titlebar_height)))
        tb_rect = QtCore.QRectF(rect.x(), rect.y(), rect.width(), tb_h)
        content_top = tb_rect.bottom() + 1
        content_h = rect.bottom() - content_top
        sidebar_w = min(145.0, rect.width() * 0.28)
        sidebar_rect = QtCore.QRectF(rect.x(), content_top, sidebar_w, content_h)
        view_rect = QtCore.QRectF(rect.x() + sidebar_w, content_top, rect.width() - sidebar_w, content_h)

        win_alpha = int(255 * max(0.35, min(1.0, s.window_opacity / 100.0)))
        tb_alpha = int(255 * max(0.35, min(1.0, s.titlebar_opacity / 100.0)))
        view_alpha = int(255 * max(0.35, min(1.0, s.view_opacity / 100.0)))

        # Sidebar / Window Chrome surface
        painter.fillRect(sidebar_rect, qcolor(s.window_bg, win_alpha))
        self._register_hit("window_surface", sidebar_rect)

        # Titlebar surface
        if s.header_integration == "Tinted":
            tb_fill = blend_hex(s.header_bg, s.accent_primary, 0.14)
        else:
            tb_fill = s.header_bg
        painter.fillRect(tb_rect, qcolor(tb_fill, tb_alpha))
        if s.blur_level != "Off" and s.titlebar_opacity < 98:
            sheen = QtGui.QLinearGradient(tb_rect.topLeft(), tb_rect.bottomLeft())
            sheen.setColorAt(0.0, QtGui.QColor(255, 255, 255, 20))
            sheen.setColorAt(1.0, QtGui.QColor(255, 255, 255, 0))
            painter.fillRect(tb_rect, sheen)
        self._register_hit("titlebar", tb_rect)

        if s.header_divider == "Subtle 1px hairline":
            painter.setPen(QtGui.QPen(qcolor(s.border_color, 160), 1))
            painter.drawLine(QtCore.QPointF(tb_rect.left(), tb_rect.bottom()), QtCore.QPointF(tb_rect.right(), tb_rect.bottom()))
        elif s.header_divider == "Clear contrast":
            painter.setPen(QtGui.QPen(qcolor(s.border_color, 255), 1.5))
            painter.drawLine(QtCore.QPointF(tb_rect.left(), tb_rect.bottom()), QtCore.QPointF(tb_rect.right(), tb_rect.bottom()))

        # Title Text
        hdr_fg = best_text_on(tb_fill, "#F8FAFC", "#0F172A")
        painter.setFont(self._font(0, bold=(s.font_title_weight != "Regular")))
        painter.setPen(qcolor(hdr_fg))
        left_btns = s.win_btn_placement.startswith("Left")
        btn_reserve = 136 if s.win_btn_style in ("Windows 11 (Fluent)", "Themed geometric (Squares + X)") else 78
        if s.title_alignment == "Center":
            painter.drawText(tb_rect, QtCore.Qt.AlignCenter, f"{s.name} — System Settings")
        else:
            t_pad_l = btn_reserve if left_btns else 14
            t_pad_r = 14 if left_btns else btn_reserve
            painter.drawText(tb_rect.adjusted(t_pad_l, 0, -t_pad_r, 0), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft, f"{s.name} — System Settings")

        # Window Control Buttons
        self._draw_window_buttons(painter, tb_rect, hdr_fg)

        # Sidebar separator
        painter.setPen(QtGui.QPen(qcolor(s.border_color, 130), 1))
        painter.drawLine(QtCore.QPointF(sidebar_rect.right(), sidebar_rect.top()), QtCore.QPointF(sidebar_rect.right(), sidebar_rect.bottom()))

        # Sidebar items
        density_pad = {"Compact": 5.0, "Balanced": 8.0, "Spacious": 11.0}.get(s.density, 8.0)
        items = ["Appearance", "Colors & Fonts", "Window Style", "Plasma Shell", "Effects"]
        row_h = 26.0 if s.density == "Compact" else (30.0 if s.density == "Balanced" else 34.0)
        for idx, label in enumerate(items):
            is_sel = idx == 0
            ry = sidebar_rect.top() + density_pad + idx * (row_h + 3)
            if ry + row_h > sidebar_rect.bottom() - 6:
                break
            if s.list_item_style == "Full-width solid":
                r_rect = QtCore.QRectF(sidebar_rect.left(), ry, sidebar_w - 1, row_h)
                r_rad = 0
            else:
                r_rect = QtCore.QRectF(sidebar_rect.left() + 8, ry, sidebar_w - 16, row_h)
                r_rad = s.radius_list_item

            if is_sel:
                if s.list_item_style == "Left accent bar":
                    painter.fillPath(rounded_path(r_rect, r_rad), qcolor(s.accent_primary, 45))
                    bar = QtCore.QRectF(r_rect.left(), r_rect.top() + 4, 3.5, r_rect.height() - 8)
                    painter.fillPath(rounded_path(bar, 2), qcolor(s.accent_primary))
                    painter.setPen(qcolor(s.text_primary))
                else:
                    painter.fillPath(rounded_path(r_rect, r_rad), qcolor(s.accent_primary))
                    painter.setPen(qcolor(s.selection_fg))
                self._register_hit("selection", r_rect)
            else:
                painter.setPen(qcolor(s.text_primary if idx < 3 else s.text_muted))

            painter.setFont(self._font(-1, bold=is_sel))
            painter.drawText(r_rect.adjusted(10, 0, -6, 0), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft, label)

        # --- Main View Canvas (respects view_opacity) ---
        painter.fillRect(view_rect, qcolor(s.view_bg, view_alpha))
        self._register_hit("view_canvas", view_rect)

        vx = view_rect.left() + density_pad * 1.5
        vw = view_rect.width() - density_pad * 3.0 - 12
        vy = view_rect.top() + density_pad * 1.3

        # Tabs
        tab_h = 26.0
        tabs_rect = QtCore.QRectF(vx, vy, vw, tab_h)
        self._register_hit("tabs", tabs_rect)
        tab_labels = ["Overview", "Buttons", "Effects"]
        tx = vx
        for tidx, tlbl in enumerate(tab_labels):
            tw = 74.0
            trect = QtCore.QRectF(tx, vy, tw, tab_h)
            is_act = tidx == 0
            if s.tab_style == "Floating pill":
                if is_act:
                    painter.fillPath(rounded_path(trect, s.radius_tab), qcolor(s.elevated_bg))
                    painter.setPen(QtGui.QPen(qcolor(s.border_color, 160), 1))
                    painter.drawPath(rounded_path(trect, s.radius_tab))
            elif s.tab_style == "Attached classic":
                if is_act:
                    painter.fillPath(mixed_corners_path(trect, s.radius_tab, 0), qcolor(s.elevated_bg))
                    painter.setPen(QtGui.QPen(qcolor(s.accent_primary), 2))
                    painter.drawLine(QtCore.QPointF(trect.left() + 4, trect.top() + 1), QtCore.QPointF(trect.right() - 4, trect.top() + 1))
            else:  # Underline indicator
                if is_act:
                    painter.fillRect(QtCore.QRectF(trect.left() + 6, trect.bottom() - 2.5, tw - 12, 2.5), qcolor(s.accent_primary))

            painter.setFont(self._font(-1, bold=is_act))
            painter.setPen(qcolor(s.text_primary if is_act else s.text_muted))
            painter.drawText(trect, QtCore.Qt.AlignCenter, tlbl)
            tx += tw + 6

        if s.tab_style != "Floating pill":
            painter.setPen(QtGui.QPen(qcolor(s.border_color, 110), 1))
            painter.drawLine(QtCore.QPointF(vx, vy + tab_h), QtCore.QPointF(vx + vw, vy + tab_h))

        vy += tab_h + density_pad * 1.4

        # Search / Text Input
        inp_h = 30.0
        inp_rect = QtCore.QRectF(vx, vy, vw, inp_h)
        inp_path = rounded_path(inp_rect, s.radius_input)
        inp_fill = blend_hex(s.view_bg, s.window_bg, 0.35)
        painter.fillPath(inp_path, qcolor(inp_fill))
        painter.setBrush(QtCore.Qt.NoBrush)
        painter.setPen(QtGui.QPen(qcolor(s.accent_primary, 220), 1.6))
        painter.drawPath(inp_path)
        painter.setFont(self._font(-1))
        painter.setPen(qcolor(s.text_muted))
        painter.drawText(inp_rect.adjusted(10, 0, -10, 0), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft, "Search theme settings…")
        self._register_hit("input", inp_rect)

        vy += inp_h + density_pad * 1.5

        # Buttons Row
        btn_h = float(max(26, min(38, s.button_height)))
        btn_w = min(115.0, (vw - 12) / 2.0)
        std_btn_rect = QtCore.QRectF(vx, vy, btn_w, btn_h)
        pri_btn_rect = QtCore.QRectF(vx + btn_w + 10, vy, btn_w, btn_h)

        # Standard Push Button
        is_btn_hover = self.hovered_element == "button"
        self._draw_styled_button(painter, std_btn_rect, "Reset", primary=False, hovered=is_btn_hover)
        self._register_hit("button", std_btn_rect)

        # Primary Accent Button
        self._draw_styled_button(painter, pri_btn_rect, "Apply Theme", primary=True, hovered=(self.hovered_element == "primary_button"))
        self._register_hit("primary_button", pri_btn_rect)

        vy += btn_h + density_pad * 1.6

        # Form Controls Row (Checkbox + Toggle Switch + Slider)
        ctrl_rect = QtCore.QRectF(vx, vy, vw, 28.0)
        self._register_hit("controls", ctrl_rect)

        # Checkbox (click checkbox or label to toggle)
        is_light = s.polarity == "Light"
        off_ctrl_bg = "#E2E5EA" if is_light else "#090B0E"
        off_ctrl_border = "#B8BFC9" if is_light else s.accent_primary
        cb_rect = QtCore.QRectF(vx, vy + 4, 18, 18)
        self._checkbox_rect = QtCore.QRectF(vx, vy + 2, 70, 22)
        cb_path = rounded_path(cb_rect, s.radius_checkbox)
        if self._checkbox_on:
            painter.fillPath(cb_path, qcolor(s.accent_primary))
            painter.setPen(QtGui.QPen(qcolor(s.selection_fg), 2.0, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin))
            painter.drawLine(QtCore.QPointF(cb_rect.left() + 4, cb_rect.center().y()), QtCore.QPointF(cb_rect.left() + 7.5, cb_rect.bottom() - 4.5))
            painter.drawLine(QtCore.QPointF(cb_rect.left() + 7.5, cb_rect.bottom() - 4.5), QtCore.QPointF(cb_rect.right() - 4, cb_rect.top() + 5))
        else:
            painter.fillPath(cb_path, qcolor(off_ctrl_bg))
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.setPen(QtGui.QPen(qcolor(off_ctrl_border, 210), 1.5))
            painter.drawPath(cb_path)
        painter.setFont(self._font(-1))
        painter.setPen(qcolor(s.text_primary))
        painter.drawText(QtCore.QRectF(cb_rect.right() + 6, vy, 55, 26), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft, "Blur")

        # Toggle Switch / Radio State Control (click switch to preview ON/OFF states)
        if s.toggle_radio_style == "Rounded-square outlined":
            sw_rect = QtCore.QRectF(vx + 76, vy + 3, 34, 20)
            self._switch_rect = QtCore.QRectF(sw_rect)
            sw_rad = max(3.0, min(5.0, float(s.radius_checkbox) + 2.0))
            sw_path = rounded_path(sw_rect, sw_rad)
            if self._switch_on:
                sw_bg = s.accent_primary if is_light else blend_hex(s.accent_secondary, "#93C5FD", 0.32)
                sw_border = s.accent_secondary if is_light else s.accent_primary
                thumb_x = sw_rect.right() - 10.0
            else:
                sw_bg = off_ctrl_bg
                sw_border = off_ctrl_border
                thumb_x = sw_rect.left() + 10.0
            painter.fillPath(sw_path, qcolor(sw_bg))
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.setPen(QtGui.QPen(qcolor(sw_border), 1.6))
            painter.drawPath(sw_path)
            painter.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0, 55), 0.9))
            painter.setBrush(qcolor("#FFFFFF"))
            painter.drawEllipse(QtCore.QPointF(thumb_x, sw_rect.center().y()), 5.8, 5.8)
        elif s.toggle_radio_style == "Outlined pill":
            sw_rect = QtCore.QRectF(vx + 78, vy + 4, 36, 18)
            self._switch_rect = QtCore.QRectF(sw_rect)
            sw_path = rounded_path(sw_rect, 9)
            sw_bg = (s.accent_primary if is_light else blend_hex(s.accent_secondary, "#93C5FD", 0.32)) if self._switch_on else off_ctrl_bg
            thumb_x = (sw_rect.right() - 9.0) if self._switch_on else (sw_rect.left() + 9.0)
            painter.fillPath(sw_path, qcolor(sw_bg))
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.setPen(QtGui.QPen(qcolor(s.accent_secondary if (is_light and self._switch_on) else (off_ctrl_border if not self._switch_on else s.accent_primary)), 1.6))
            painter.drawPath(sw_path)
            painter.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0, 55), 0.9))
            painter.setBrush(qcolor("#FFFFFF"))
            painter.drawEllipse(QtCore.QPointF(thumb_x, sw_rect.center().y()), 5.6, 5.6)
        else:  # Filled pill
            sw_rect = QtCore.QRectF(vx + 78, vy + 4, 36, 18)
            self._switch_rect = QtCore.QRectF(sw_rect)
            sw_bg = s.accent_primary if self._switch_on else (off_ctrl_bg if is_light else s.elevated_bg)
            thumb_x = (sw_rect.right() - 9.0) if self._switch_on else (sw_rect.left() + 9.0)
            painter.fillPath(rounded_path(sw_rect, 9), qcolor(sw_bg))
            painter.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0, 45), 0.8))
            painter.setBrush(qcolor("#FFFFFF"))
            painter.drawEllipse(QtCore.QPointF(thumb_x, sw_rect.center().y()), 6.2, 6.2)

        # Slider (click or drag to slide)
        sl_x = vx + 128
        sl_w = max(55.0, vw - 132)
        sl_y = vy + 13
        tr_h = float(max(4, min(14, s.slider_track_height)))
        tr_rad = min(tr_h / 2.0, 3.0 if s.slider_thumb_style != "Circle" else tr_h / 2.0)
        self._slider_track_rect = QtCore.QRectF(sl_x, sl_y - tr_h / 2.0, sl_w, tr_h)
        self._slider_hit_rect = QtCore.QRectF(sl_x - 10, sl_y - max(12.0, tr_h), sl_w + 20, max(24.0, tr_h * 2.0))
        filled_w = max(0.0, sl_w * self._slider_value)
        thumb_x = sl_x + filled_w
        track_path = rounded_path(self._slider_track_rect, tr_rad)
        painter.fillPath(track_path, qcolor(s.elevated_bg))
        if filled_w > 0.5:
            fill_rect = QtCore.QRectF(sl_x, sl_y - tr_h / 2.0, filled_w, tr_h)
            painter.fillPath(rounded_path(fill_rect, tr_rad), qcolor(s.accent_primary))
        if tr_h >= 8.0:
            # Subtle recessed channel outline for thicker hardware-style tracks
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.setPen(QtGui.QPen(qcolor(s.border_color, 150), 1.0))
            painter.drawPath(track_path)

        if s.slider_thumb_style == "Square tactile with ridges":
            cap_w = 20.0 if tr_h >= 8.0 else 16.0
            cap_h = max(16.0, tr_h + 10.0)
            cap_rect = QtCore.QRectF(thumb_x - cap_w / 2.0, sl_y - cap_h / 2.0, cap_w, cap_h)
            cap_rad = 2.5
            if self._drag_target == "slider":
                painter.fillPath(rounded_path(cap_rect.adjusted(-3, -3, 3, 3), 4.5), qcolor(s.accent_primary, 85))
            # Physical drop shadow beneath the hardware cap
            painter.fillPath(rounded_path(cap_rect.translated(0.0, 1.8), cap_rad), QtGui.QColor(0, 0, 0, 145))
            # Brushed/machined face gradient
            cap_path = rounded_path(cap_rect, cap_rad)
            grad = QtGui.QLinearGradient(cap_rect.topLeft(), cap_rect.bottomLeft())
            grad.setColorAt(0.0, qcolor(blend_hex(s.button_hover_bg, "#FFFFFF", 0.16)))
            grad.setColorAt(0.45, qcolor(s.button_bg))
            grad.setColorAt(1.0, qcolor(blend_hex(s.window_bg, "#000000", 0.25)))
            painter.fillPath(cap_path, grad)
            # Crisp top inner specular bevel highlight
            painter.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, 95), 1.1))
            painter.drawLine(
                QtCore.QPointF(cap_rect.left() + 2.0, cap_rect.top() + 1.3),
                QtCore.QPointF(cap_rect.right() - 2.0, cap_rect.top() + 1.3),
            )
            # Three pronounced vertical tactile grip ridges (deep shadow groove + bold bright crest)
            ridge_top = cap_rect.top() + 3.8
            ridge_bot = cap_rect.bottom() - 3.8
            ridge_hi = qcolor(blend_hex(s.accent_secondary, "#FFFFFF", 0.35), 245) if self._drag_target == "slider" else qcolor(s.text_primary, 225)
            ridge_step = 4.6 if cap_w >= 20.0 else 3.6
            for dx in (-ridge_step, 0.0, ridge_step):
                rx = thumb_x + dx
                painter.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0, 235), 1.5, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap))
                painter.drawLine(QtCore.QPointF(rx - 0.8, ridge_top), QtCore.QPointF(rx - 0.8, ridge_bot))
                painter.setPen(QtGui.QPen(ridge_hi, 1.5, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap))
                painter.drawLine(QtCore.QPointF(rx + 0.6, ridge_top), QtCore.QPointF(rx + 0.6, ridge_bot))
            # Crisp outer housing border matching switch/input stroke weight
            border_col = s.accent_secondary if self._drag_target == "slider" else s.accent_primary
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.setPen(QtGui.QPen(qcolor(border_col, 245), 1.6))
            painter.drawPath(cap_path)
        elif s.slider_thumb_style == "Square flat":
            sz = max(13.0, tr_h + 7.0)
            cap_rect = QtCore.QRectF(thumb_x - sz / 2.0, sl_y - sz / 2.0, sz, sz)
            if self._drag_target == "slider":
                painter.fillPath(rounded_path(cap_rect.adjusted(-3, -3, 3, 3), 4.0), qcolor(s.accent_primary, 75))
            cap_path = rounded_path(cap_rect, 2.0)
            painter.fillPath(cap_path, qcolor(s.view_bg))
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.setPen(QtGui.QPen(qcolor(s.accent_primary), 2.0))
            painter.drawPath(cap_path)
        else:  # Circle
            rad = max(6.5, tr_h / 2.0 + 3.5)
            if self._drag_target == "slider":
                painter.setPen(QtCore.Qt.NoPen)
                painter.setBrush(qcolor(s.accent_primary, 75))
                painter.drawEllipse(QtCore.QPointF(thumb_x, sl_y), rad + 3.5, rad + 3.5)
            painter.setPen(QtGui.QPen(qcolor(s.accent_primary), 2))
            painter.setBrush(qcolor(s.view_bg))
            painter.drawEllipse(QtCore.QPointF(thumb_x, sl_y), rad, rad)

        vy += 28 + density_pad * 0.7

        # --- Application Style Widget Showcase Box (mirrors KDE System Settings preview) ---
        app_box_h = 96.0
        if vy + app_box_h < view_rect.bottom() - 48:
            box_rect = QtCore.QRectF(vx, vy, vw, app_box_h)
            box_path = rounded_path(box_rect, max(2, s.radius_list_item))
            box_bg = blend_hex(s.view_bg, s.window_bg, 0.48)
            painter.fillPath(box_path, qcolor(box_bg, min(235, view_alpha)))
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.setPen(QtGui.QPen(qcolor(s.border_color, 175), 1.0))
            painter.drawPath(box_path)

            bx0 = box_rect.left() + 10.0
            bw = box_rect.width() - 20.0
            by = box_rect.top() + 6.0

            # Section header inside showcase box
            painter.setFont(self._font(-2, bold=True))
            painter.setPen(qcolor(s.text_muted))
            painter.drawText(QtCore.QRectF(bx0, by, bw, 14), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft, "Application Style")
            by += 16.0

            # Row 1: Radio Buttons (A / B) + Unchecked Checkbox (Glow)
            row1_rect = QtCore.QRectF(bx0, by, bw, 20.0)
            self._register_hit("controls", row1_rect)
            self._radio_rects = []
            radio_labels = ["Option A", "Option B"]
            rx_cursor = bx0
            for r_idx, r_lbl in enumerate(radio_labels):
                selected = (self._radio_index == r_idx)
                rr = QtCore.QRectF(rx_cursor, by + 2, 16, 16)
                hit_r = QtCore.QRectF(rx_cursor, by, 76, 20)
                self._radio_rects.append(hit_r)
                if selected:
                    painter.setBrush(qcolor(s.accent_primary))
                    painter.setPen(QtGui.QPen(qcolor(s.accent_secondary if is_light else s.accent_primary, 240), 1.4))
                    painter.drawEllipse(rr)
                    painter.setPen(QtCore.Qt.NoPen)
                    painter.setBrush(qcolor("#FFFFFF"))
                    painter.drawEllipse(rr.center(), 3.8, 3.8)
                else:
                    painter.setBrush(qcolor(off_ctrl_bg))
                    painter.setPen(QtGui.QPen(qcolor(off_ctrl_border if is_light else s.border_color, 225), 1.5))
                    painter.drawEllipse(rr)
                painter.setFont(self._font(-2))
                painter.setPen(qcolor(s.text_primary))
                painter.drawText(QtCore.QRectF(rr.right() + 5, by, 58, 20), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft, r_lbl)
                rx_cursor += 82.0

            # Second Checkbox (starts unchecked so both states are visible at once)
            cb2_x = rx_cursor + 4.0
            if cb2_x + 64 <= bx0 + bw:
                cb2_rect = QtCore.QRectF(cb2_x, by + 2, 16, 16)
                self._checkbox2_rect = QtCore.QRectF(cb2_x, by, 68, 20)
                cb2_path = rounded_path(cb2_rect, s.radius_checkbox)
                if self._checkbox2_on:
                    painter.fillPath(cb2_path, qcolor(s.accent_primary))
                    painter.setPen(QtGui.QPen(qcolor(s.selection_fg), 1.8, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin))
                    painter.drawLine(QtCore.QPointF(cb2_rect.left() + 3.5, cb2_rect.center().y()), QtCore.QPointF(cb2_rect.left() + 6.5, cb2_rect.bottom() - 4.0))
                    painter.drawLine(QtCore.QPointF(cb2_rect.left() + 6.5, cb2_rect.bottom() - 4.0), QtCore.QPointF(cb2_rect.right() - 3.5, cb2_rect.top() + 4.2))
                else:
                    painter.fillPath(cb2_path, qcolor(off_ctrl_bg))
                    painter.setBrush(QtCore.Qt.NoBrush)
                    painter.setPen(QtGui.QPen(qcolor(off_ctrl_border if is_light else s.accent_primary, 210), 1.4))
                    painter.drawPath(cb2_path)
                painter.setFont(self._font(-2))
                painter.setPen(qcolor(s.text_primary))
                painter.drawText(QtCore.QRectF(cb2_rect.right() + 5, by, 48, 20), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft, "Glow")
            by += 24.0

            # Row 2: ComboBox Dropdown + SpinBox
            cmb_w = max(110.0, bw * 0.56)
            spn_w = max(72.0, bw - cmb_w - 8.0)
            cmb_rect = QtCore.QRectF(bx0, by, cmb_w, 24.0)
            self._combo_rect = QtCore.QRectF(cmb_rect)
            self._register_hit("input", cmb_rect)
            cmb_path = rounded_path(cmb_rect, s.radius_input)
            painter.fillPath(cmb_path, qcolor(s.button_bg))
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.setPen(QtGui.QPen(qcolor(s.border_color, 210), 1.1))
            painter.drawPath(cmb_path)
            painter.setFont(self._font(-2))
            painter.setPen(qcolor(s.text_primary))
            painter.drawText(cmb_rect.adjusted(8, 0, -22, 0), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft, self._combo_options[self._combo_index])
            # ComboBox chevron divider & arrow
            chev_x = cmb_rect.right() - 12.0
            chev_y = cmb_rect.center().y()
            painter.setPen(QtGui.QPen(qcolor(s.text_muted), 1.4, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin))
            painter.drawLine(QtCore.QPointF(chev_x - 3.5, chev_y - 1.5), QtCore.QPointF(chev_x, chev_y + 2.0))
            painter.drawLine(QtCore.QPointF(chev_x, chev_y + 2.0), QtCore.QPointF(chev_x + 3.5, chev_y - 1.5))

            # SpinBox
            spn_rect = QtCore.QRectF(cmb_rect.right() + 8.0, by, spn_w, 24.0)
            self._register_hit("input", spn_rect)
            spn_path = rounded_path(spn_rect, s.radius_input)
            painter.fillPath(spn_path, qcolor(blend_hex(s.view_bg, s.window_bg, 0.35)))
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.setPen(QtGui.QPen(qcolor(s.border_color, 210), 1.1))
            painter.drawPath(spn_path)
            painter.setFont(self._font(-2))
            painter.setPen(qcolor(s.text_primary))
            painter.drawText(spn_rect.adjusted(8, 0, -22, 0), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft, f"{self._spin_value}%")
            # SpinBox +/- buttons on right
            sp_btn_x = spn_rect.right() - 18.0
            self._spin_up_rect = QtCore.QRectF(sp_btn_x, spn_rect.top(), 18.0, 12.0)
            self._spin_down_rect = QtCore.QRectF(sp_btn_x, spn_rect.top() + 12.0, 18.0, 12.0)
            painter.setPen(QtGui.QPen(qcolor(s.border_color, 160), 1.0))
            painter.drawLine(QtCore.QPointF(sp_btn_x, spn_rect.top() + 2), QtCore.QPointF(sp_btn_x, spn_rect.bottom() - 2))
            painter.drawLine(QtCore.QPointF(sp_btn_x, spn_rect.center().y()), QtCore.QPointF(spn_rect.right() - 1, spn_rect.center().y()))
            painter.setPen(QtGui.QPen(qcolor(s.text_muted), 1.2, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin))
            ux, uy = self._spin_up_rect.center().x(), self._spin_up_rect.center().y()
            painter.drawLine(QtCore.QPointF(ux - 2.5, uy + 1.2), QtCore.QPointF(ux, uy - 1.5))
            painter.drawLine(QtCore.QPointF(ux, uy - 1.5), QtCore.QPointF(ux + 2.5, uy + 1.2))
            dx_s, dy_s = self._spin_down_rect.center().x(), self._spin_down_rect.center().y()
            painter.drawLine(QtCore.QPointF(dx_s - 2.5, dy_s - 1.2), QtCore.QPointF(dx_s, dy_s + 1.5))
            painter.drawLine(QtCore.QPointF(dx_s, dy_s + 1.5), QtCore.QPointF(dx_s + 2.5, dy_s - 1.2))
            by += 30.0

            # Row 3: Progress Bar (live-synced with slider percentage!)
            pb_h = 10.0
            pb_rect = QtCore.QRectF(bx0, by + 2, bw - 34.0, pb_h)
            self._register_hit("controls", pb_rect)
            pb_rad = min(pb_h / 2.0, max(2.0, float(s.radius_button)))
            pb_path = rounded_path(pb_rect, pb_rad)
            painter.fillPath(pb_path, qcolor(s.elevated_bg))
            pb_fill_w = max(0.0, pb_rect.width() * self._slider_value)
            if pb_fill_w > 1.0:
                painter.fillPath(rounded_path(QtCore.QRectF(pb_rect.left(), pb_rect.top(), pb_fill_w, pb_h), pb_rad), qcolor(s.accent_primary))
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.setPen(QtGui.QPen(qcolor(s.border_color, 165), 1.0))
            painter.drawPath(pb_path)
            painter.setFont(self._font(-2))
            painter.setPen(qcolor(s.text_muted))
            painter.drawText(QtCore.QRectF(pb_rect.right() + 4, by - 1, 30, 16), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignRight, f"{int(round(self._slider_value * 100))}%")

            vy += app_box_h + density_pad * 0.9
        else:
            vy += 6.0

        # Semantic Badges Row
        sem_rect = QtCore.QRectF(vx, vy, vw, 24)
        if sem_rect.bottom() < view_rect.bottom() - 28:
            self._register_hit("semantic", sem_rect)
            badges = [
                ("OK", s.semantic_positive),
                ("Warn", s.semantic_neutral),
                ("Error", s.semantic_negative),
                ("Link", s.semantic_link),
            ]
            bx = vx
            painter.setFont(self._font(-2, bold=True))
            for blbl, bcol in badges:
                br = QtCore.QRectF(bx, vy, 46, 20)
                if br.right() > vx + vw:
                    break
                painter.fillPath(rounded_path(br, min(10, s.radius_button)), qcolor(bcol, 42))
                painter.setBrush(QtCore.Qt.NoBrush)
                painter.setPen(QtGui.QPen(qcolor(bcol, 190), 1))
                painter.drawPath(rounded_path(br, min(10, s.radius_button)))
                painter.setPen(qcolor(bcol))
                painter.drawText(br, QtCore.Qt.AlignCenter, blbl)
                bx += 52

        # Scrollbar on right edge of view
        sb_w = 6.0 if s.scrollbar_style != "Classic with arrows" else 10.0
        sb_rect = QtCore.QRectF(view_rect.right() - sb_w - 4, view_rect.top() + 14, sb_w, max(50.0, view_rect.height() * 0.42))
        sb_rad = sb_w / 2.0 if s.radius_scrollbar >= 999 else min(float(s.radius_scrollbar), sb_w / 2.0)
        painter.fillPath(rounded_path(sb_rect, sb_rad), qcolor(s.text_muted, 130))
        self._register_hit("scrollbar", sb_rect.adjusted(-4, -4, 4, 4))

        # Tooltip Bubble near bottom-right of view (respects tooltip_opacity)
        tt_w = 138.0
        tt_h = 26.0
        tt_rect = QtCore.QRectF(view_rect.right() - tt_w - 14, view_rect.bottom() - tt_h - 10, tt_w, tt_h)
        if tt_rect.top() > vy + 8:
            tt_path = rounded_path(tt_rect, s.radius_tooltip)
            tt_alpha = int(255 * max(0.35, min(1.0, s.tooltip_opacity / 100.0)))
            painter.fillPath(tt_path, qcolor(s.tooltip_bg, tt_alpha))
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.setPen(QtGui.QPen(qcolor(s.border_color, 210), 1))
            painter.drawPath(tt_path)
            tt_fg = best_text_on(s.tooltip_bg, "#F8FAFC", "#0F172A")
            painter.setFont(self._font(-2))
            painter.setPen(qcolor(tt_fg))
            painter.drawText(tt_rect, QtCore.Qt.AlignCenter, "Tooltip: Click to style")
            self._register_hit("tooltip", tt_rect)

        painter.restore()

        # Window Outer Border
        painter.setBrush(QtCore.Qt.NoBrush)
        self._draw_window_border(painter, win_path, active=True)

    def _draw_window_buttons(self, painter: QtGui.QPainter, tb_rect: QtCore.QRectF, hdr_fg: str):
        s = self.spec
        left_mode = s.win_btn_placement.startswith("Left")
        size = float(max(10, min(20, s.win_btn_size)))
        cy = tb_rect.center().y()

        if s.win_btn_style in ("Windows 11 (Fluent)", "Themed geometric (Squares + X)"):
            is_themed_sq = s.win_btn_style == "Themed geometric (Squares + X)"
            btn_w = max(36.0, min(46.0, size * 3.0))
            btn_h = tb_rect.height()
            if left_mode:
                order = [
                    ("win_btn_close", s.win_btn_close_color, "x"),
                    ("win_btn_min", s.win_btn_min_color, "-"),
                    ("win_btn_max", s.win_btn_max_color, "+"),
                ]
            else:
                order = [
                    ("win_btn_close", s.win_btn_close_color, "x"),
                    ("win_btn_max", s.win_btn_max_color, "+"),
                    ("win_btn_min", s.win_btn_min_color, "-"),
                ]

            r = max(4.0, min(5.5, size * 0.34))
            for idx, (key, col, sym) in enumerate(order):
                if left_mode:
                    bx = tb_rect.left() + idx * btn_w
                else:
                    bx = tb_rect.right() - (idx + 1) * btn_w
                brect = QtCore.QRectF(bx, tb_rect.top(), btn_w, btn_h)
                cx = brect.center().x()
                is_hov = self.hovered_element == key
                self._register_hit(key, brect)

                if is_hov:
                    if key == "win_btn_close":
                        painter.fillRect(brect, qcolor(col, 245))
                    elif is_themed_sq:
                        painter.fillRect(brect, qcolor(col, 52))
                    else:
                        painter.fillRect(brect, qcolor(hdr_fg, 30))

                if is_themed_sq:
                    glyph_col = "#FFFFFF" if (is_hov and key == "win_btn_close") else col
                    if sym == "x":
                        painter.setBrush(QtCore.Qt.NoBrush)
                        painter.setPen(QtGui.QPen(qcolor(glyph_col, 248), 1.9, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin))
                        painter.drawLine(QtCore.QPointF(cx - r, cy - r), QtCore.QPointF(cx + r, cy + r))
                        painter.drawLine(QtCore.QPointF(cx + r, cy - r), QtCore.QPointF(cx - r, cy + r))
                    elif sym == "+":
                        sq = max(9.8, min(12.2, size * 0.78))
                        painter.setBrush(qcolor(glyph_col, 58))
                        painter.setPen(QtGui.QPen(qcolor(glyph_col, 245), 1.8, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin))
                        painter.drawRoundedRect(QtCore.QRectF(cx - sq / 2, cy - sq / 2, sq, sq), 2.0, 2.0)
                    else:
                        sq = max(5.2, min(6.6, size * 0.40))
                        painter.setBrush(qcolor(glyph_col, 225))
                        painter.setPen(QtGui.QPen(qcolor(glyph_col, 250), 1.3, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin))
                        painter.drawRoundedRect(QtCore.QRectF(cx - sq / 2, cy - sq / 2, sq, sq), 1.2, 1.2)
                else:
                    glyph_col = "#FFFFFF" if (is_hov and key == "win_btn_close") else hdr_fg
                    painter.setBrush(QtCore.Qt.NoBrush)
                    painter.setPen(QtGui.QPen(qcolor(glyph_col, 235), 1.15, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin))
                    if sym == "x":
                        painter.drawLine(QtCore.QPointF(cx - r, cy - r), QtCore.QPointF(cx + r, cy + r))
                        painter.drawLine(QtCore.QPointF(cx + r, cy - r), QtCore.QPointF(cx - r, cy + r))
                    elif sym == "+":
                        painter.drawRoundedRect(QtCore.QRectF(cx - r, cy - r, r * 2, r * 2), 1.5, 1.5)
                    else:
                        painter.drawLine(QtCore.QPointF(cx - r, cy), QtCore.QPointF(cx + r, cy))
            painter.setBrush(QtCore.Qt.NoBrush)
            return

        gap = 8.0

        if left_mode:
            order = [
                ("win_btn_close", s.win_btn_close_color, "x"),
                ("win_btn_min", s.win_btn_min_color, "-"),
                ("win_btn_max", s.win_btn_max_color, "+"),
            ]
            start_x = tb_rect.left() + 14 + size / 2.0
            step = size + gap
        else:
            order = [
                ("win_btn_close", s.win_btn_close_color, "x"),
                ("win_btn_max", s.win_btn_max_color, "+"),
                ("win_btn_min", s.win_btn_min_color, "-"),
            ]
            start_x = tb_rect.right() - 14 - size / 2.0
            step = -(size + gap)

        for idx, (key, col, sym) in enumerate(order):
            cx = start_x + idx * step
            brect = QtCore.QRectF(cx - size / 2.0, cy - size / 2.0, size, size)
            is_hov = self.hovered_element == key
            self._register_hit(key, brect.adjusted(-3, -3, 3, 3))

            if s.win_btn_style == "Traffic lights (colored)":
                painter.setPen(QtCore.Qt.NoPen)
                painter.setBrush(qcolor(col))
                painter.drawEllipse(brect)
            elif s.win_btn_style == "Traffic lights (hover)":
                painter.setPen(QtCore.Qt.NoPen)
                painter.setBrush(qcolor(col if is_hov else s.text_muted, 240 if is_hov else 120))
                painter.drawEllipse(brect)
            elif s.win_btn_style == "Outlined geometric":
                painter.setBrush(qcolor(col, 60 if is_hov else 0))
                painter.setPen(QtGui.QPen(qcolor(col if is_hov else hdr_fg, 220), 1.5))
                painter.drawEllipse(brect)
            else:  # Monochrome minimal
                if is_hov:
                    painter.setPen(QtCore.Qt.NoPen)
                    painter.setBrush(qcolor(col if key == "win_btn_close" else hdr_fg, 220 if key == "win_btn_close" else 45))
                    painter.drawEllipse(brect.adjusted(-2, -2, 2, 2))
                glyph_col = "#FFFFFF" if (is_hov and key == "win_btn_close") else hdr_fg
                painter.setPen(QtGui.QPen(qcolor(glyph_col), 1.5, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap))
                r = size * 0.28
                if sym == "x":
                    painter.drawLine(QtCore.QPointF(cx - r, cy - r), QtCore.QPointF(cx + r, cy + r))
                    painter.drawLine(QtCore.QPointF(cx + r, cy - r), QtCore.QPointF(cx - r, cy + r))
                elif sym == "+":
                    painter.drawRect(QtCore.QRectF(cx - r, cy - r, r * 2, r * 2))
                else:
                    painter.drawLine(QtCore.QPointF(cx - r, cy + r * 0.4), QtCore.QPointF(cx + r, cy + r * 0.4))
        painter.setBrush(QtCore.Qt.NoBrush)

    def _draw_styled_button(self, painter: QtGui.QPainter, rect: QtCore.QRectF, label: str, primary: bool, hovered: bool):
        s = self.spec
        path = rounded_path(rect, s.radius_button)
        if primary:
            fill = blend_hex(s.accent_primary, "#FFFFFF", 0.10) if hovered else s.accent_primary
            if s.button_style == "Subtle gradient":
                grad = QtGui.QLinearGradient(rect.topLeft(), rect.bottomLeft())
                grad.setColorAt(0.0, qcolor(blend_hex(fill, "#FFFFFF", 0.12)))
                grad.setColorAt(1.0, qcolor(blend_hex(fill, "#000000", 0.08)))
                painter.fillPath(path, grad)
            else:
                painter.fillPath(path, qcolor(fill))
            painter.setPen(qcolor(s.selection_fg))
        else:
            fill = s.button_hover_bg if hovered else s.button_bg
            btn_alpha = int(255 * max(0.35, min(1.0, s.button_opacity / 100.0)))
            painter.setBrush(QtCore.Qt.NoBrush)
            if s.button_style == "Outlined":
                painter.fillPath(path, qcolor(fill, int(btn_alpha * 0.22) if hovered else 0))
                painter.setPen(QtGui.QPen(qcolor(s.accent_primary if hovered else s.border_color), 1.3))
                painter.drawPath(path)
            elif s.button_style == "Soft tinted":
                painter.fillPath(path, qcolor(s.accent_primary, int(btn_alpha * (0.30 if hovered else 0.18))))
            elif s.button_style == "Subtle gradient":
                grad = QtGui.QLinearGradient(rect.topLeft(), rect.bottomLeft())
                grad.setColorAt(0.0, qcolor(blend_hex(fill, "#FFFFFF", 0.08), btn_alpha))
                grad.setColorAt(1.0, qcolor(blend_hex(fill, "#000000", 0.08), btn_alpha))
                painter.fillPath(path, grad)
                painter.setPen(QtGui.QPen(qcolor(s.border_color, 200), 1))
                painter.drawPath(path)
            elif s.button_style == "Flat + hairline border":
                painter.fillPath(path, qcolor(fill, btn_alpha))
                painter.setPen(QtGui.QPen(qcolor(s.accent_primary if hovered else s.border_color, 210), 1))
                painter.drawPath(path)
            else:  # Flat solid
                painter.fillPath(path, qcolor(fill, btn_alpha))
            painter.setPen(qcolor(s.text_primary))

        painter.setFont(self._font(-1, bold=primary))
        painter.drawText(rect, QtCore.Qt.AlignCenter, label)

    def _draw_glass_surface(self, painter: QtGui.QPainter, rect: QtCore.QRectF, radius: float, bg_hex: str, opacity_pct: int):
        s = self.spec
        alpha = int(255 * max(0.35, min(1.0, opacity_pct / 100.0)))
        path = rounded_path(rect, radius)
        painter.fillPath(path, qcolor(bg_hex, alpha))

        # Simulated subtle frosted sheen when blur is enabled
        if s.blur_level != "Off" and opacity_pct < 98:
            sheen = QtGui.QLinearGradient(rect.topLeft(), rect.bottomLeft())
            sheen.setColorAt(0.0, QtGui.QColor(255, 255, 255, 22))
            sheen.setColorAt(0.4, QtGui.QColor(255, 255, 255, 4))
            sheen.setColorAt(1.0, QtGui.QColor(0, 0, 0, 12))
            painter.fillPath(path, sheen)

        painter.setBrush(QtCore.Qt.NoBrush)
        if s.popup_outline_style == "Dual glass highlight":
            inner = rounded_path(rect.adjusted(1, 1, -1, -1), max(0, radius - 1))
            painter.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, 36), 1))
            painter.drawPath(inner)
            painter.setPen(QtGui.QPen(qcolor(s.border_color, 200), 1))
            painter.drawPath(path)
        elif s.popup_outline_style == "Crisp solid":
            painter.setPen(QtGui.QPen(qcolor(s.border_color, 255), 1.2))
            painter.drawPath(path)
        else:
            painter.setPen(QtGui.QPen(qcolor(s.border_color, 150), 1))
            painter.drawPath(path)

    def _draw_notification(self, painter: QtGui.QPainter, rect: QtCore.QRectF):
        s = self.spec
        draw_soft_shadow(painter, rect, s.radius_notification, s.radius_notification, 10, 4, 85)
        self._draw_glass_surface(painter, rect, s.radius_notification, s.popup_bg, s.notification_opacity)
        self._register_hit("notification", rect)

        if s.notification_accent_bar:
            bar = QtCore.QRectF(rect.left() + 5, rect.top() + 8, 3.5, rect.height() - 16)
            painter.fillPath(rounded_path(bar, 2), qcolor(s.accent_primary))

        fg = best_text_on(s.popup_bg, "#F8FAFC", "#0F172A")
        muted = blend_hex(fg, s.popup_bg, 0.35)
        tx = rect.left() + (16 if s.notification_accent_bar else 12)
        painter.setFont(self._font(-1, bold=True))
        painter.setPen(qcolor(fg))
        painter.drawText(QtCore.QRectF(tx, rect.top() + 10, rect.width() - 24, 20), QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, "Theme Preview Active")
        painter.setFont(self._font(-2))
        painter.setPen(qcolor(muted))
        painter.drawText(QtCore.QRectF(tx, rect.top() + 30, rect.width() - 24, 28), QtCore.Qt.AlignLeft | QtCore.Qt.AlignTop | QtCore.Qt.TextWordWrap, "Click any UI element on screen to edit its colors & radii.")

    def _draw_plasma_popup(self, painter: QtGui.QPainter, rect: QtCore.QRectF):
        s = self.spec
        draw_soft_shadow(painter, rect, s.radius_popup, s.radius_popup, 14, 5, 100)
        self._draw_glass_surface(painter, rect, s.radius_popup, s.popup_bg, s.popup_opacity)
        self._register_hit("popup", rect)

        fg = best_text_on(s.popup_bg, "#F8FAFC", "#0F172A")
        muted = blend_hex(fg, s.popup_bg, 0.38)
        pad = 10.0

        # Mini search bar inside launcher
        sr = QtCore.QRectF(rect.left() + pad, rect.top() + pad, rect.width() - 2 * pad, 26)
        painter.fillPath(rounded_path(sr, s.radius_input), qcolor(s.view_bg, 190))
        painter.setPen(QtGui.QPen(qcolor(s.border_color, 170), 1))
        painter.drawPath(rounded_path(sr, s.radius_input))
        painter.setFont(self._font(-2))
        painter.setPen(qcolor(muted))
        painter.drawText(sr.adjusted(8, 0, -8, 0), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft, "Application Launcher…")

        # Menu entries
        apps = ["Dolphin Files", "Konsole Terminal", "Kate Editor", "System Settings"]
        y = sr.bottom() + 8
        for idx, name in enumerate(apps):
            mr = QtCore.QRectF(rect.left() + pad, y, rect.width() - 2 * pad, 28)
            if mr.bottom() > rect.bottom() - 8:
                break
            if idx == 0:
                painter.fillPath(rounded_path(mr, s.radius_menu_item), qcolor(s.accent_primary))
                painter.setPen(qcolor(s.selection_fg))
            else:
                painter.setPen(qcolor(fg))
            painter.setFont(self._font(-1, bold=(idx == 0)))
            painter.drawText(mr.adjusted(10, 0, -8, 0), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft, name)
            y += 31

    def _load_menu_icon_pixmap(self) -> Optional[QtGui.QPixmap]:
        path = getattr(self.spec, "panel_menu_icon_path", "") or ""
        if not path:
            return None
        resolved = os.path.abspath(os.path.expanduser(path.strip()))
        if not os.path.isfile(resolved):
            return None
        try:
            mtime = os.path.getmtime(resolved)
        except OSError:
            return None
        key = (resolved, mtime)
        if self._menu_icon_cache_key == key and self._menu_icon_pixmap is not None:
            return self._menu_icon_pixmap
        pm = QtGui.QPixmap(resolved)
        if pm.isNull():
            return None
        self._menu_icon_pixmap = pm
        self._menu_icon_cache_key = key
        return pm

    def _draw_panel(self, painter: QtGui.QPainter, rect: QtCore.QRectF):
        s = self.spec
        rad = float(s.radius_panel if s.panel_floating else 0)
        if s.panel_floating:
            draw_soft_shadow(painter, rect, rad, rad, 12, 4, 95)

        eff_opacity = 100 if s.panel_transparency_mode == "Opaque" else s.panel_opacity
        self._draw_glass_surface(painter, rect, rad, s.panel_bg, eff_opacity)
        self._register_hit("panel", rect)

        fg = best_text_on(s.panel_bg, "#F8FAFC", "#0F172A")
        cy = rect.center().y()

        # Kickoff launcher + Running Tasks block (Left or Center justified)
        tasks = [("Files", True), ("Term", False), ("Web", False), ("Code", False)]
        menu_pm = self._load_menu_icon_pixmap()
        k_size = min(28.0, rect.height() - 10.0) if menu_pm is not None else 22.0
        k_gap = 16.0
        task_w = 52.0
        task_step = 58.0
        group_w = k_size + k_gap + (len(tasks) - 1) * task_step + task_w
        if s.panel_alignment == "Center":
            start_x = max(rect.left() + 12.0, min(rect.right() - 82.0 - group_w, rect.center().x() - group_w / 2.0))
        else:
            start_x = rect.left() + 12.0

        k_rect = QtCore.QRectF(start_x, cy - k_size / 2.0, k_size, k_size)
        self._kickoff_rect = k_rect.adjusted(-4, -4, 4, 4)
        k_rad = min(6, s.radius_button)
        k_path = rounded_path(k_rect, k_rad)
        if menu_pm is not None:
            if self._launcher_open:
                bg_rect = k_rect.adjusted(-3.0, -3.0, 3.0, 3.0)
                bg_path = rounded_path(bg_rect, k_rad)
                painter.fillPath(bg_path, qcolor(s.accent_primary, 48))
                painter.setBrush(QtCore.Qt.NoBrush)
                painter.setPen(QtGui.QPen(qcolor(s.accent_secondary, 170), 1.0))
                painter.drawPath(bg_path)
            pw, ph = float(menu_pm.width()), float(menu_pm.height())
            if pw > 0 and ph > 0:
                scale = min(k_rect.width() / pw, k_rect.height() / ph)
                dw, dh = pw * scale, ph * scale
                dst = QtCore.QRectF(k_rect.center().x() - dw / 2.0, k_rect.center().y() - dh / 2.0, dw, dh)
                painter.save()
                painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform, True)
                painter.drawPixmap(dst, menu_pm, QtCore.QRectF(0.0, 0.0, pw, ph))
                painter.restore()
        else:
            if self._launcher_open:
                painter.fillPath(k_path, qcolor(s.accent_primary))
                painter.setBrush(QtCore.Qt.NoBrush)
                painter.setPen(QtGui.QPen(qcolor(s.accent_secondary, 220), 1.2))
                painter.drawPath(k_path)
                painter.setPen(qcolor(s.selection_fg))
            else:
                painter.fillPath(k_path, qcolor(s.button_bg, 210))
                painter.setBrush(QtCore.Qt.NoBrush)
                painter.setPen(QtGui.QPen(qcolor(s.border_color, 200), 1.0))
                painter.drawPath(k_path)
                painter.setPen(qcolor(fg))
            painter.setFont(self._font(-2, bold=True))
            painter.drawText(k_rect, QtCore.Qt.AlignCenter, "K")

        # Task Manager icons (right next to Kickoff launcher)
        tx = k_rect.right() + k_gap
        for lbl, active in tasks:
            t_rect = QtCore.QRectF(tx, rect.top() + 5, task_w, rect.height() - 10)
            if active:
                if s.task_indicator == "Filled rounded pill":
                    painter.fillPath(rounded_path(t_rect, min(10, s.radius_button)), qcolor(s.accent_primary, 75))
                elif s.task_indicator == "Small dot/pill":
                    painter.fillPath(rounded_path(t_rect, min(8, s.radius_button)), qcolor(fg, 22))
                    painter.setPen(QtCore.Qt.NoPen)
                    painter.setBrush(qcolor(s.accent_primary))
                    painter.drawEllipse(QtCore.QPointF(t_rect.center().x(), rect.bottom() - 4.5), 3.0, 3.0)
                else:  # Bottom accent line
                    painter.fillPath(rounded_path(t_rect, min(8, s.radius_button)), qcolor(fg, 24))
                    painter.fillPath(rounded_path(QtCore.QRectF(t_rect.left() + 10, rect.bottom() - 4, t_rect.width() - 20, 3), 1.5), qcolor(s.accent_primary))
            painter.setFont(self._font(-2, bold=active))
            painter.setPen(qcolor(fg if active else blend_hex(fg, s.panel_bg, 0.35)))
            painter.drawText(t_rect, QtCore.Qt.AlignCenter, lbl)
            tx += task_step

        # System Tray & Clock (right)
        painter.setFont(self._font(-1, bold=True))
        painter.setPen(qcolor(fg))
        clock_rect = QtCore.QRectF(rect.right() - 74, rect.top(), 62, rect.height())
        painter.drawText(clock_rect, QtCore.Qt.AlignVCenter | QtCore.Qt.AlignRight, "21:07")

    def _overlay_radius_for(self, key: Optional[str]) -> float:
        s = self.spec
        if key in ("button", "primary_button", "semantic"):
            return float(s.radius_button)
        if key == "input":
            return float(s.radius_input)
        if key == "tabs":
            return float(s.radius_tab)
        if key == "selection":
            return float(s.radius_list_item)
        if key == "tooltip":
            return float(s.radius_tooltip)
        if key == "notification":
            return float(s.radius_notification)
        if key == "popup":
            return float(s.radius_popup)
        if key == "panel":
            return float(s.radius_panel if s.panel_floating else 0)
        if key in ("titlebar", "inactive_titlebar"):
            return float(s.radius_window_top)
        if key in ("win_btn_close", "win_btn_max", "win_btn_min"):
            return 1.0 if s.win_btn_style == "Windows 11 (Fluent)" else float(s.win_btn_size / 2.0)
        if key == "controls":
            return float(max(2, s.radius_checkbox + 1))
        return float(s.radius_button)

    def _draw_selection_overlays(self, painter: QtGui.QPainter, w: float):
        # Find rect for selected and hovered element
        sel_rect = None
        hov_rect = None
        for key, rect in reversed(self._hitboxes):
            if key == self.selected_element and sel_rect is None:
                sel_rect = rect
            if key == self.hovered_element and hov_rect is None:
                hov_rect = rect

        if not self._dragging and hov_rect is not None and self.hovered_element != self.selected_element:
            hr = self._overlay_radius_for(self.hovered_element)
            pen = QtGui.QPen(QtGui.QColor("#38BDF8"), 1.6, QtCore.Qt.DashLine)
            painter.setPen(pen)
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.drawRoundedRect(hov_rect.adjusted(-2, -2, 2, 2), hr, hr)

        if not self._dragging and sel_rect is not None:
            sr = self._overlay_radius_for(self.selected_element)
            pen = QtGui.QPen(QtGui.QColor("#3DAEE9"), 2.2, QtCore.Qt.SolidLine)
            painter.setPen(pen)
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.drawRoundedRect(sel_rect.adjusted(-2.5, -2.5, 2.5, 2.5), sr, sr)

        # Top status pill showing what is selected, hovered, or being moved
        if self._drag_target == "slider":
            text = f"Slider Preview: {int(round(self._slider_value * 100))}%"
        elif self._dragging:
            text = "Moving Active Window (double-click titlebar to reset)"
        else:
            active_key = self.hovered_element or self.selected_element
            info = ELEMENT_DEFINITIONS.get(active_key, {})
            if self.hovered_element == "titlebar":
                prefix = "Hover (click to select, drag to move): "
            elif self.hovered_element:
                prefix = "Hover (click to select): "
            else:
                prefix = "Selected: "
            text = prefix + info.get("label", active_key)

        chip_f = self._font(-2, bold=True)
        painter.setFont(chip_f)
        fm = QtGui.QFontMetrics(chip_f)
        tw = fm.horizontalAdvance(text) + 24
        chip = QtCore.QRectF(14, 10, min(w - 28, tw), 24)
        painter.fillPath(rounded_path(chip, 12), QtGui.QColor(15, 23, 42, 205))
        painter.setPen(QtGui.QPen(QtGui.QColor("#3DAEE9"), 1))
        painter.drawPath(rounded_path(chip, 12))
        painter.setPen(QtGui.QColor("#F8FAFC"))
        painter.drawText(chip, QtCore.Qt.AlignCenter, text)
