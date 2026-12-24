"""
Procedural Theme Asset Generator for PlasmaDesign.

Generates crisp, theme-matched 1920x1080 wallpapers and 256x256 transparent
panel menu icons purely with Qt QPainter (no external APIs required), using
the active ThemeSpec's exact palette and deterministic seed from theme name.
"""

from __future__ import annotations

import colorsys
import hashlib
import math
import os
import random
import re
from typing import Dict, List, Optional, Tuple

from qt_compat import QtCore, QtGui
from theme_model import ThemeSpec, blend_hex, contrast_ratio, hex_to_rgb, rgb_to_hex

AUTO_WALLPAPER_STYLES: List[str] = [
    "Fractured Glass",
    "Stealth Carbon Plates",
    "Obsidian Monoliths",
    "Machined Grid",
    "Atmospheric Waves",
]

AUTO_MENU_ICON_STYLES: List[str] = [
    "Faceted Prism",
    "Stealth Crest",
    "Storm Shield",
    "Orbital Ring",
    "Minimal Monogram",
]

GENERATED_ASSETS_DIR = os.path.expanduser("~/Pictures/PlasmaDesign")


def _qc(hex_str: str, alpha: int = 255) -> QtGui.QColor:
    r, g, b = hex_to_rgb(hex_str)
    return QtGui.QColor(r, g, b, max(0, min(255, int(alpha))))


def _shift_lightness(hex_str: str, delta_l: float = 0.0, mult_s: float = 1.0) -> str:
    r, g, b = hex_to_rgb(hex_str)
    h, l, s = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
    l = max(0.0, min(1.0, l + delta_l))
    s = max(0.0, min(1.0, s * mult_s))
    nr, ng, nb = colorsys.hls_to_rgb(h, l, s)
    return rgb_to_hex(int(round(nr * 255)), int(round(ng * 255)), int(round(nb * 255)))


def _safe_slug(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_-]+", "_", (name or "Custom_Theme").strip()).strip("_")
    return s or "Custom_Theme"


def _seed_rng(spec: ThemeSpec, salt: str, seed: Optional[int] = None) -> random.Random:
    if seed is not None:
        raw = f"{seed}|{salt}".encode("utf-8")
    else:
        raw = f"{spec.name}|{spec.accent_primary}|{spec.header_bg}|{salt}".encode("utf-8")
    digest = int(hashlib.sha256(raw).hexdigest()[:16], 16)
    return random.Random(digest)


def _save_qimage_png(img: QtGui.QImage, out_path: str) -> str:
    resolved = os.path.abspath(os.path.expanduser(out_path))
    os.makedirs(os.path.dirname(resolved), exist_ok=True)
    img.save(resolved, "PNG")
    return resolved


# ---------------------------------------------------------------------------
# Smart Palette Synthesizer (for "New Theme..." dialog)
# ---------------------------------------------------------------------------
def build_theme_from_seed(
    name: str,
    polarity: str = "Dark",
    accent_primary: str = "#067D57",
    base_radius: int = 2,
    panel_opacity: int = 50,
    auto_generate_wallpaper: bool = True,
    auto_wallpaper_style: str = "Fractured Glass",
    auto_generate_menu_icon: bool = True,
    auto_menu_icon_style: str = "Faceted Prism",
    author: str = "",
) -> ThemeSpec:
    """Synthesize a harmonious, WCAG-verified ThemeSpec from a name, polarity, and accent hex."""
    r, g, b = hex_to_rgb(accent_primary)
    h, l, s = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)

    def hsl(hue: float, light: float, sat: float) -> str:
        rr, gg, bb = colorsys.hls_to_rgb(hue % 1.0, max(0.0, min(1.0, light)), max(0.0, min(1.0, sat)))
        return rgb_to_hex(int(round(rr * 255)), int(round(gg * 255)), int(round(bb * 255)))

    # Keep accent contrast-friendly for white selection text
    acc_l = max(0.28, min(0.46, l))
    acc_s = max(0.45, min(0.92, s))
    prim = accent_primary.upper()
    if contrast_ratio("#F8FAFC", prim) < 4.5 and contrast_ratio("#0F172A", prim) < 4.5:
        prim = hsl(h, acc_l, acc_s)
    sel_fg = "#F8FAFC" if contrast_ratio("#F8FAFC", prim) >= contrast_ratio("#0F172A", prim) else "#0F172A"
    sec = hsl(h, min(0.68, acc_l + 0.16), min(0.95, acc_s * 1.05))

    is_light = polarity == "Light"
    is_twilight = polarity == "Twilight"

    if is_light:
        view_bg = hsl(h, 0.985, min(0.20, s * 0.25))
        window_bg = hsl(h, 0.945, min(0.22, s * 0.28))
        elevated_bg = hsl(h, 0.905, min(0.25, s * 0.30))
        button_bg = hsl(h, 0.915, min(0.24, s * 0.30))
        button_hover_bg = hsl(h, 0.855, min(0.32, s * 0.38))
        header_bg = hsl(h, 0.92, min(0.28, s * 0.35))
        inactive_header_bg = hsl(h, 0.95, min(0.18, s * 0.22))
        panel_bg = hsl(h, 0.94, min(0.25, s * 0.30))
        popup_bg = hsl(h, 0.96, min(0.22, s * 0.26))
        tooltip_bg = hsl(h, 0.97, min(0.20, s * 0.24))
        border_color = hsl(h, 0.78, min(0.26, s * 0.32))
        text_primary = hsl(h, 0.11, min(0.22, s * 0.25))
        text_muted = hsl(h, 0.35, min(0.16, s * 0.20))
        win_op, view_op, tb_op, pop_op = 96, 98, 92, 92
    elif is_twilight:
        view_bg = hsl(h, 0.985, min(0.15, s * 0.20))
        window_bg = hsl(h, 0.945, min(0.18, s * 0.22))
        elevated_bg = hsl(h, 0.90, min(0.22, s * 0.25))
        button_bg = hsl(h, 0.91, min(0.20, s * 0.25))
        button_hover_bg = hsl(h, 0.85, min(0.28, s * 0.32))
        header_bg = hsl(h, 0.11, min(0.55, s * 0.65))
        inactive_header_bg = hsl(h, 0.08, min(0.25, s * 0.30))
        panel_bg = hsl(h, 0.09, min(0.52, s * 0.62))
        popup_bg = hsl(h, 0.10, min(0.48, s * 0.58))
        tooltip_bg = hsl(h, 0.13, min(0.35, s * 0.45))
        border_color = hsl(h, 0.76, min(0.22, s * 0.28))
        text_primary = hsl(h, 0.11, min(0.20, s * 0.22))
        text_muted = hsl(h, 0.36, min(0.14, s * 0.18))
        win_op, view_op, tb_op, pop_op = 96, 98, 82, 88
    else:  # Dark
        view_bg = hsl(h, 0.042, min(0.22, s * 0.30))
        window_bg = hsl(h, 0.072, min(0.24, s * 0.32))
        elevated_bg = hsl(h, 0.108, min(0.26, s * 0.34))
        button_bg = hsl(h, 0.118, min(0.32, s * 0.42))
        button_hover_bg = hsl(h, 0.172, min(0.38, s * 0.48))
        header_bg = hsl(h, 0.115, min(0.62, s * 0.78))
        inactive_header_bg = hsl(h, 0.062, min(0.20, s * 0.25))
        panel_bg = hsl(h, 0.088, min(0.60, s * 0.75))
        popup_bg = hsl(h, 0.082, min(0.54, s * 0.68))
        tooltip_bg = hsl(h, 0.112, min(0.36, s * 0.45))
        border_color = hsl(h, 0.215, min(0.45, s * 0.56))
        text_primary = hsl(h, 0.945, min(0.22, s * 0.28))
        text_muted = hsl(h, 0.62, min(0.16, s * 0.22))
        win_op, view_op, tb_op, pop_op = 86, 90, 76, 86

    default_components = [
        "Color Scheme (.colors)",
        "Plasma Style / Desktop Theme",
        "Window Decorations",
        "Global Theme / Look & Feel bundle",
        "Qt6 Application Style (Union CSS)",
        "Splash Screen (KSplash)",
        "GTK 3 / GTK 4 CSS Overrides",
        "Companion App Palettes (Konsole/Kate)",
    ]
    if auto_generate_wallpaper:
        default_components.insert(5, "Custom Wallpaper(s)")

    spec = ThemeSpec(
        name=name.strip() or "Custom Theme",
        author=author,
        description=(
            f"A {polarity.lower()} frosted-glass KDE Plasma 6 theme built around {name.strip() or 'custom'} "
            f"accents ({prim}) with crisp geometry and procedural wallpaper & menu emblem."
        ),
        polarity=polarity,
        components=default_components,
        visual_styles=[
            "Glassmorphism / Frosted Translucent",
            "Sharp / Architectural / High-precision" if base_radius <= 4 else "Soft / Organic / Rounded",
        ],
        accent_primary=prim,
        accent_secondary=sec,
        view_bg=view_bg,
        window_bg=window_bg,
        elevated_bg=elevated_bg,
        button_bg=button_bg,
        button_hover_bg=button_hover_bg,
        header_bg=header_bg,
        inactive_header_bg=inactive_header_bg,
        panel_bg=panel_bg,
        popup_bg=popup_bg,
        tooltip_bg=tooltip_bg,
        text_primary=text_primary,
        text_muted=text_muted,
        selection_fg=sel_fg,
        border_color=border_color,
        semantic_positive="#34D399" if not is_light else "#15803D",
        semantic_neutral="#F59E0B" if not is_light else "#B45309",
        semantic_negative="#F43F5E" if not is_light else "#DC2626",
        semantic_link=hsl(h, 0.72 if not is_light else 0.36, min(0.88, max(0.55, s))),
        semantic_visited=hsl((h + 0.16) % 1.0, 0.72 if not is_light else 0.38, 0.65),
        win_btn_style="Windows 11 (Fluent)",
        win_btn_close_color="#F43F5E",
        win_btn_max_color="#22C55E",
        win_btn_min_color="#F59E0B",
        panel_floating=True,
        panel_alignment="Center",
        panel_opacity=max(35, min(100, int(panel_opacity))),
        popup_opacity=pop_op,
        notification_opacity=pop_op,
        window_opacity=win_op,
        view_opacity=view_op,
        titlebar_opacity=tb_op,
        popup_outline_style="Dual glass highlight",
        toggle_radio_style="Rounded-square outlined",
        slider_thumb_style="Square tactile with ridges",
        slider_track_height=10,
        blur_level="Frosted Glass",
        include_wallpaper=True,
        auto_generate_wallpaper=auto_generate_wallpaper,
        auto_wallpaper_style=auto_wallpaper_style,
        auto_generate_menu_icon=auto_generate_menu_icon,
        auto_menu_icon_style=auto_menu_icon_style,
    )

    if base_radius <= 2:
        spec.radius_window_top = base_radius
        spec.radius_window_bottom = base_radius
        spec.radius_panel = base_radius
        spec.radius_popup = base_radius
        spec.radius_notification = base_radius
        spec.radius_menu = base_radius
        spec.radius_tooltip = base_radius
        spec.radius_button = base_radius
        spec.radius_input = base_radius
        spec.radius_tab = base_radius
        spec.radius_list_item = base_radius
        spec.radius_menu_item = max(0, base_radius - 1)
        spec.radius_checkbox = max(0, base_radius - 1)
        spec.radius_scrollbar = base_radius
    else:
        spec.apply_concentric_scale(base_radius)

    return spec


# ---------------------------------------------------------------------------
# Procedural Wallpapers (1920x1080 PNG)
# ---------------------------------------------------------------------------
def _make_carbon_tile(base_dark: str, highlight_gray: str, tile_sz: int = 32, cell: int = 4) -> QtGui.QImage:
    """Create a crisp seamless 2x2 twill carbon-fiber weave tile."""
    tile_sz = max(cell * 4, (tile_sz // (cell * 4)) * (cell * 4))
    tile = QtGui.QImage(tile_sz, tile_sz, QtGui.QImage.Format_ARGB32_Premultiplied)
    tile.fill(_qc(base_dark))
    p = QtGui.QPainter(tile)
    p.setRenderHint(QtGui.QPainter.Antialiasing, False)

    c_hi = _qc(highlight_gray, 255)
    c_mid = _qc(blend_hex(base_dark, highlight_gray, 0.48), 255)
    c_lo = _qc(blend_hex(base_dark, "#000000", 0.45), 255)

    for y in range(0, tile_sz, cell):
        for x in range(0, tile_sz, cell):
            phase = ((x // cell) + (y // cell)) % 4
            if phase in (0, 1):
                grad = QtGui.QLinearGradient(x, y, x + cell, y + cell)
                grad.setColorAt(0.0, c_hi if phase == 0 else c_mid)
                grad.setColorAt(1.0, c_lo)
                p.fillRect(x, y, cell, cell, grad)
            else:
                grad = QtGui.QLinearGradient(x, y + cell, x + cell, y)
                grad.setColorAt(0.0, c_lo)
                grad.setColorAt(1.0, c_mid if phase == 2 else c_hi)
                p.fillRect(x, y, cell, cell, grad)

    p.end()
    return tile


def render_procedural_wallpaper_image(
    spec: ThemeSpec,
    style: str = "Fractured Glass",
    width: int = 1920,
    height: int = 1080,
    seed: Optional[int] = None,
) -> QtGui.QImage:
    """Render a 1920x1080 procedural desktop wallpaper harmonized with `spec`."""
    img = QtGui.QImage(width, height, QtGui.QImage.Format_ARGB32_Premultiplied)
    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.Antialiasing, True)
    p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform, True)

    w, h = float(width), float(height)
    rng = _seed_rng(spec, f"wall:{style}", seed=seed)
    is_light = spec.polarity == "Light"

    deep = blend_hex(spec.view_bg, "#000000", 0.55) if not is_light else spec.view_bg
    mid = blend_hex(spec.window_bg, spec.header_bg, 0.35) if not is_light else spec.window_bg
    chrome = spec.header_bg
    acc = spec.accent_primary
    acc2 = spec.accent_secondary
    bright = _shift_lightness(acc2, 0.14 if not is_light else -0.10, 1.1)

    if style == "Stealth Carbon Plates":
        # 1. Pitch dark carbon-fiber weave foundation with randomized weave pitch & spotlight
        carbon_base = blend_hex(spec.view_bg, "#060608", 0.65) if not is_light else blend_hex(spec.window_bg, "#CBD5E1", 0.35)
        carbon_hi = blend_hex(spec.elevated_bg, "#22242A", 0.45) if not is_light else blend_hex(spec.border_color, "#FFFFFF", 0.35)
        cell_sz = rng.choice([4, 5, 6])
        tile = _make_carbon_tile(carbon_base, carbon_hi, tile_sz=cell_sz * 8, cell=cell_sz)
        p.fillRect(QtCore.QRectF(0, 0, w, h), QtGui.QBrush(tile))

        flip_x = rng.choice([False, True])
        sx_spot = rng.uniform(0.32, 0.68)
        sy_spot = rng.uniform(0.20, 0.45)
        sheen = QtGui.QRadialGradient(w * sx_spot, h * sy_spot, w * rng.uniform(0.58, 0.76))
        sheen.setColorAt(0.0, _qc("#FFFFFF", 26 if not is_light else 48))
        sheen.setColorAt(0.65, _qc(deep, 75))
        sheen.setColorAt(1.0, _qc("#000000", 165 if not is_light else 35))
        p.fillRect(QtCore.QRectF(0, 0, w, h), sheen)

        def mx(nx: float) -> float:
            return w * (1.0 - nx if flip_x else nx)

        # Randomized recessed accent underglow strips peeking from behind angled armor plates
        j1 = rng.uniform(-0.07, 0.07)
        j2 = rng.uniform(-0.07, 0.07)
        seams = [
            [(mx(0.14 + j1), h * rng.uniform(0.70, 0.84)), (mx(0.52 + j2), h * rng.uniform(0.08, 0.20))],
            [(mx(0.42 + j2), h * rng.uniform(0.80, 0.90)), (mx(0.88 + j1 * 0.5), h * rng.uniform(0.10, 0.26))],
            [(mx(0.0), h * rng.uniform(0.18, 0.30)), (mx(0.38 + j1), h * rng.uniform(0.18, 0.30))],
            [(mx(0.58 + j2), h * rng.uniform(0.62, 0.78)), (mx(1.0), h * rng.uniform(0.38, 0.56))],
        ]
        for (x1, y1), (x2, y2) in seams:
            for width_px, alpha in ((34.0, 26), (16.0, 62), (5.0, 145), (2.0, 235)):
                col = acc if width_px > 6 else bright
                pen = QtGui.QPen(_qc(col, alpha), width_px, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap)
                p.setPen(pen)
                p.drawLine(QtCore.QPointF(x1, y1), QtCore.QPointF(x2, y2))

        # Matte anodized stealth armor plates with jittered architectural bevels
        plate_dark = blend_hex(spec.view_bg, "#0B0C10", 0.60) if not is_light else blend_hex(spec.window_bg, "#E2E8F0", 0.4)
        plate_lit = blend_hex(spec.elevated_bg, "#1F2128", 0.55) if not is_light else "#FFFFFF"
        y_top = rng.uniform(0.18, 0.27)
        y_mid = rng.uniform(0.30, 0.40)
        plates = [
            [(mx(0.0), 0), (mx(0.42 + j1), 0), (mx(0.28 + j1), h * y_top), (mx(0.0), h * y_top)],
            [(mx(0.0), h * y_mid), (mx(0.31 + j1), h * y_mid), (mx(0.47 + j2), h * (y_mid - 0.14)), (mx(0.50 + j2), h * (y_mid + 0.04)), (mx(0.18 + j1), h * 0.88), (mx(0.0), h * 0.88)],
            [(mx(0.54 + j2), h * rng.uniform(0.58, 0.70)), (mx(0.72 + j2), h * rng.uniform(0.30, 0.42)), (mx(1.0), h * rng.uniform(0.30, 0.42)), (mx(1.0), h * 0.88), (mx(0.44 + j2), h * 0.88)],
            [(mx(0.48 + j2), 0), (mx(0.64 + j2), 0), (mx(0.49 + j2), h * rng.uniform(0.17, 0.26)), (mx(0.40 + j2), h * rng.uniform(0.17, 0.26))],
        ]
        for pts in plates:
            poly = QtGui.QPolygonF([QtCore.QPointF(px, py) for px, py in pts])
            path = QtGui.QPainterPath()
            path.addPolygon(poly)
            path.closeSubpath()

            p.save()
            p.translate(-10 if flip_x else 10, 12)
            p.fillPath(path, QtGui.QColor(0, 0, 0, 130))
            p.restore()

            pgrad = QtGui.QLinearGradient(0, 0, w * 0.8, h * 0.9)
            pgrad.setColorAt(0.0, _qc(plate_lit, 248))
            pgrad.setColorAt(0.55, _qc(plate_dark, 252))
            pgrad.setColorAt(1.0, _qc(blend_hex(plate_dark, "#000000", 0.4), 255))
            p.fillPath(path, pgrad)

            p.setPen(QtGui.QPen(_qc(blend_hex(plate_lit, "#FFFFFF", 0.18), 110), 1.6))
            p.drawPath(path)

        # Clean calm shelf along bottom edge for floating taskbar
        shelf = QtGui.QLinearGradient(0, h * 0.84, 0, h)
        shelf.setColorAt(0.0, _qc(plate_dark, 0))
        shelf.setColorAt(0.22, _qc(plate_dark, 235))
        shelf.setColorAt(1.0, _qc(deep, 255))
        p.fillRect(QtCore.QRectF(0, h * 0.84, w, h * 0.16), shelf)
        p.setPen(QtGui.QPen(_qc(blend_hex(plate_lit, acc, 0.25), 95), 1.2))
        p.drawLine(QtCore.QPointF(0, h * 0.875), QtCore.QPointF(w, h * 0.875))

    elif style == "Obsidian Monoliths":
        bg = QtGui.QLinearGradient(0, 0, w, h)
        bg.setColorAt(0.0, _qc(deep))
        bg.setColorAt(0.55, _qc(blend_hex(deep, chrome, 0.42)))
        bg.setColorAt(1.0, _qc(blend_hex(deep, "#000000", 0.35) if not is_light else spec.window_bg))
        p.fillRect(QtCore.QRectF(0, 0, w, h), bg)

        flip_x = rng.choice([False, True])
        def mx(nx: float) -> float:
            return w * (1.0 - nx if flip_x else nx)

        # Randomized internal atmospheric glow orbs
        for col, al in ((acc, 120), (acc2, 92), (chrome, 120)):
            cx = rng.uniform(0.22, 0.78)
            cy = rng.uniform(0.26, 0.62)
            rad = rng.uniform(0.30, 0.48)
            orb = QtGui.QRadialGradient(w * cx, h * cy, max(w, h) * rad)
            orb.setColorAt(0.0, _qc(col, al))
            orb.setColorAt(1.0, _qc(col, 0))
            p.fillRect(QtCore.QRectF(0, 0, w, h), orb)

        # Randomized matte basalt monolith blocks
        bl_y = rng.uniform(0.26, 0.44)
        br_y = rng.uniform(0.14, 0.34)
        blocks = [
            [(mx(0.0), h * (bl_y + 0.14)), (mx(rng.uniform(0.20, 0.30)), h * bl_y), (mx(rng.uniform(0.32, 0.42)), h * (bl_y + 0.14)), (mx(0.08), h * 0.74), (mx(0.0), h * 0.70)],
            [(mx(rng.uniform(0.62, 0.72)), h * (br_y + 0.24)), (mx(1.0), h * br_y), (mx(1.0), h * 0.78), (mx(rng.uniform(0.62, 0.72)), h * (br_y + 0.38))],
        ]
        for pts in blocks:
            path = QtGui.QPainterPath()
            path.addPolygon(QtGui.QPolygonF([QtCore.QPointF(x, y) for x, y in pts]))
            path.closeSubpath()
            bgrad = QtGui.QLinearGradient(0, h * 0.2, w, h * 0.8)
            bgrad.setColorAt(0.0, _qc(blend_hex(mid, "#FFFFFF", 0.08), 245))
            bgrad.setColorAt(1.0, _qc(deep, 252))
            p.fillPath(path, bgrad)
            p.setPen(QtGui.QPen(_qc(blend_hex(spec.border_color, acc2, 0.45), 140), 1.6))
            p.drawPath(path)

        # Randomized 3-5 layered translucent smoked-glass slabs
        n_slabs = rng.randint(3, 5)
        for idx in range(n_slabs):
            cx = rng.uniform(0.24, 0.74)
            cy = rng.uniform(0.18, 0.56)
            sw = rng.uniform(0.22, 0.42)
            sh = rng.uniform(0.10, 0.22)
            skew = rng.uniform(-0.14, 0.14)
            pts = [
                (mx(cx - sw * 0.5), h * (cy - sh * 0.5 + skew)),
                (mx(cx + sw * 0.5), h * (cy - sh * 0.5 - skew)),
                (mx(cx + sw * 0.5 + 0.07), h * (cy + sh * 0.5 - skew)),
                (mx(cx - sw * 0.5 + 0.07), h * (cy + sh * 0.5 + skew)),
            ]
            path = QtGui.QPainterPath()
            path.addPolygon(QtGui.QPolygonF([QtCore.QPointF(x, y) for x, y in pts]))
            path.closeSubpath()
            sgrad = QtGui.QLinearGradient(w * 0.1, 0, w * 0.75, h * 0.75)
            sgrad.setColorAt(0.0, _qc(blend_hex(chrome, "#FFFFFF", 0.16), 88 + idx * 12))
            sgrad.setColorAt(0.5, _qc(acc, 52 + idx * 14))
            sgrad.setColorAt(1.0, _qc(deep, 130))
            p.fillPath(path, sgrad)
            p.setPen(QtGui.QPen(_qc(bright, 175), 2.0))
            p.drawPath(path)

        fade = QtGui.QLinearGradient(0, h * 0.74, 0, h)
        fade_target = spec.view_bg if is_light else blend_hex(deep, "#000000", 0.55)
        fade.setColorAt(0.0, _qc(fade_target, 0))
        fade.setColorAt(1.0, _qc(fade_target, 245))
        p.fillRect(QtCore.QRectF(0, h * 0.74, w, h * 0.26), fade)

    elif style == "Machined Grid":
        # Seamless architectural weave & machined pins with randomized pitch, pin shape & spotlight
        cell = rng.choice([48, 64, 80])
        tile_sz = cell * 4
        hatch_step = rng.choice([12, 16, 20])
        pin_style = rng.choice(["dot", "diamond", "cross"])
        tile = QtGui.QImage(tile_sz, tile_sz, QtGui.QImage.Format_ARGB32_Premultiplied)
        tile.fill(_qc(blend_hex(spec.view_bg, spec.header_bg, 0.14)))
        tp = QtGui.QPainter(tile)
        tp.setRenderHint(QtGui.QPainter.Antialiasing, True)
        f_light = _qc(blend_hex(spec.window_bg, spec.header_bg, 0.25), 195)
        f_dark = _qc(blend_hex(spec.view_bg, "#000000", 0.22) if not is_light else spec.view_bg, 185)
        for gy in range(0, tile_sz, cell):
            for gx in range(0, tile_sz, cell):
                tp.fillRect(gx, gy, cell, cell, f_light if ((gx // cell + gy // cell) % 2 == 0) else f_dark)
        tp.setPen(QtGui.QPen(_qc(spec.header_bg, 115), 1.0))
        for off in range(-tile_sz, tile_sz * 2, hatch_step):
            tp.drawLine(off, 0, off + tile_sz, tile_sz)
        tp.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0, 72 if not is_light else 24), 1.0))
        for off in range(-tile_sz, tile_sz * 2, hatch_step):
            tp.drawLine(off + tile_sz, 0, off, tile_sz)
        tp.setPen(QtGui.QPen(_qc(spec.border_color, 155), 1.0))
        for pos in range(0, tile_sz, cell):
            tp.drawLine(pos, 0, pos, tile_sz)
            tp.drawLine(0, pos, tile_sz, pos)
        pin_col = _qc(blend_hex(acc, spec.text_muted, 0.45), 165)
        for gy in range(0, tile_sz, cell):
            for gx in range(0, tile_sz, cell):
                if pin_style == "cross":
                    tp.setPen(QtGui.QPen(pin_col, 1.4))
                    tp.drawLine(gx - 3, gy, gx + 3, gy)
                    tp.drawLine(gx, gy - 3, gx, gy + 3)
                elif pin_style == "diamond":
                    tp.setPen(QtCore.Qt.NoPen)
                    tp.setBrush(pin_col)
                    tp.drawPolygon(QtGui.QPolygonF([
                        QtCore.QPointF(gx, gy - 2.6),
                        QtCore.QPointF(gx + 2.6, gy),
                        QtCore.QPointF(gx, gy + 2.6),
                        QtCore.QPointF(gx - 2.6, gy),
                    ]))
                else:
                    tp.setPen(QtCore.Qt.NoPen)
                    tp.setBrush(pin_col)
                    tp.drawEllipse(QtCore.QPointF(gx + 0.5, gy + 0.5), 1.8, 1.8)
        tp.end()
        p.fillRect(QtCore.QRectF(0, 0, w, h), QtGui.QBrush(tile))

        gx_glow = w * rng.uniform(0.28, 0.72)
        gy_glow = h * rng.uniform(0.25, 0.65)
        glow = QtGui.QRadialGradient(gx_glow, gy_glow, w * rng.uniform(0.48, 0.66))
        glow.setColorAt(0.0, _qc(acc, 72))
        glow.setColorAt(1.0, _qc("#000000", 125 if not is_light else 18))
        p.fillRect(QtCore.QRectF(0, 0, w, h), glow)

    elif style == "Atmospheric Waves":
        bg = QtGui.QLinearGradient(0, 0, w, h)
        bg.setColorAt(0.0, _qc(deep))
        bg.setColorAt(0.5, _qc(mid))
        bg.setColorAt(1.0, _qc(deep))
        p.fillRect(QtCore.QRectF(0, 0, w, h), bg)

        for col, al in ((acc, 115), (acc2, 95), (chrome, 135)):
            orb = QtGui.QRadialGradient(
                w * rng.uniform(0.15, 0.85),
                h * rng.uniform(0.18, 0.72),
                max(w, h) * rng.uniform(0.36, 0.52),
            )
            orb.setColorAt(0.0, _qc(col, al))
            orb.setColorAt(1.0, _qc(col, 0))
            p.fillRect(QtCore.QRectF(0, 0, w, h), orb)

        n_waves = rng.randint(5, 8)
        sign = rng.choice([-1.0, 1.0])
        c1x = rng.uniform(0.22, 0.38)
        c2x = rng.uniform(0.62, 0.78)
        amp1 = rng.uniform(0.10, 0.22) * sign
        amp2 = -rng.uniform(0.10, 0.22) * sign
        tilt = rng.uniform(-0.10, 0.10)
        for i in range(n_waves):
            y0 = h * (0.12 + i * (0.72 / n_waves))
            path = QtGui.QPainterPath()
            path.moveTo(-40, y0)
            path.cubicTo(
                w * c1x,
                y0 + h * (amp1 * (1.0 - i * 0.08)),
                w * c2x,
                y0 + h * (amp2 * (1.0 - i * 0.06)),
                w + 40,
                y0 + h * tilt,
            )
            path.lineTo(w + 40, h + 40)
            path.lineTo(-40, h + 40)
            path.closeSubpath()

            wgrad = QtGui.QLinearGradient(0, y0 - 120, w, y0 + 220)
            col_a = blend_hex(chrome, acc, min(0.85, 0.22 + i * 0.09))
            wgrad.setColorAt(0.0, _qc(col_a, 58))
            wgrad.setColorAt(0.5, _qc(blend_hex(deep, acc2, 0.22), 92))
            wgrad.setColorAt(1.0, _qc(deep, 175))
            p.fillPath(path, wgrad)

            rim = QtGui.QPainterPath()
            rim.moveTo(-40, y0)
            rim.cubicTo(
                w * c1x,
                y0 + h * (amp1 * (1.0 - i * 0.08)),
                w * c2x,
                y0 + h * (amp2 * (1.0 - i * 0.06)),
                w + 40,
                y0 + h * tilt,
            )
            p.setPen(QtGui.QPen(_qc(bright, 95 + i * 11), 1.6))
            p.setBrush(QtCore.Qt.NoBrush)
            p.drawPath(rim)

    else:  # "Fractured Glass" (default)
        bg = QtGui.QLinearGradient(0, 0, w, h)
        bg.setColorAt(0.0, _qc(blend_hex(deep, "#000000", 0.35) if not is_light else spec.view_bg))
        bg.setColorAt(0.45, _qc(blend_hex(deep, chrome, 0.32)))
        bg.setColorAt(1.0, _qc(blend_hex(deep, "#000000", 0.65) if not is_light else spec.window_bg))
        p.fillRect(QtCore.QRectF(0, 0, w, h), bg)

        core_fx = rng.uniform(0.30, 0.70)
        core_fy = rng.uniform(0.28, 0.52)
        for col, al in ((acc, 130), (acc2, 100), (chrome, 115), (acc, 85)):
            orb = QtGui.QRadialGradient(
                w * rng.uniform(0.20, 0.80),
                h * rng.uniform(0.22, 0.58),
                max(w, h) * rng.uniform(0.28, 0.45),
            )
            orb.setColorAt(0.0, _qc(col, al))
            orb.setColorAt(1.0, _qc(col, 0))
            p.fillRect(QtCore.QRectF(0, 0, w, h), orb)

        cols = rng.randint(6, 10)
        rows = rng.randint(4, 6)
        pts: List[List[QtCore.QPointF]] = []
        for ry in range(rows + 1):
            row_pts: List[QtCore.QPointF] = []
            for cx in range(cols + 1):
                bx = (cx / cols) * w
                by = (ry / rows) * (h * 0.86)
                if 0 < cx < cols:
                    bx += rng.uniform(-w * 0.055, w * 0.055)
                if 0 < ry < rows:
                    by += rng.uniform(-h * 0.075, h * 0.075)
                row_pts.append(QtCore.QPointF(bx, by))
            pts.append(row_pts)

        diag_flip = rng.choice([0, 1])
        for ry in range(rows):
            for cx in range(cols):
                p00 = pts[ry][cx]
                p10 = pts[ry][cx + 1]
                p01 = pts[ry + 1][cx]
                p11 = pts[ry + 1][cx + 1]
                tris = (
                    [(p00, p10, p11), (p00, p11, p01)]
                    if (cx + ry + diag_flip) % 2 == 0
                    else [(p00, p10, p01), (p10, p11, p01)]
                )
                for a, b, c in tris:
                    center_x = (a.x() + b.x() + c.x()) / 3.0
                    center_y = (a.y() + b.y() + c.y()) / 3.0
                    dist_core = math.hypot((center_x / w - core_fx) * 1.2, (center_y / h - core_fy) * 1.4)
                    energy = max(0.0, 1.0 - dist_core * 1.35)

                    tri_path = QtGui.QPainterPath()
                    tri_path.moveTo(a)
                    tri_path.lineTo(b)
                    tri_path.lineTo(c)
                    tri_path.closeSubpath()

                    tgrad = QtGui.QLinearGradient(a, c)
                    c_start = blend_hex(deep, chrome, 0.25 + 0.55 * energy)
                    c_end = blend_hex(deep, acc if energy > 0.35 else mid, 0.15 + 0.55 * energy * rng.uniform(0.6, 1.0))
                    tgrad.setColorAt(0.0, _qc(c_start, 215))
                    tgrad.setColorAt(1.0, _qc(c_end, 235))
                    p.fillPath(tri_path, tgrad)

                    edge_col = bright if energy > 0.45 and rng.random() > 0.35 else blend_hex(spec.border_color, acc2, 0.45)
                    edge_alpha = int(45 + 165 * energy)
                    p.setPen(QtGui.QPen(_qc(edge_col, edge_alpha), 1.3 if energy < 0.55 else 2.0))
                    p.drawPath(tri_path)

        # Diagonal glowing internal energy fracture lines
        n_fractures = rng.randint(4, 7)
        base_ang = rng.choice([-0.55, 0.55])
        for _ in range(n_fractures):
            sx = w * rng.uniform(0.14, 0.78)
            sy = h * rng.uniform(0.14, 0.64)
            ang = base_ang + rng.uniform(-0.25, 0.25)
            length = w * rng.uniform(0.14, 0.34)
            ex = sx + math.cos(ang) * length
            ey = sy + math.sin(ang) * length
            for lw, al in ((14.0, 22), (5.0, 75), (1.8, 225)):
                p.setPen(QtGui.QPen(_qc(bright if lw < 3 else acc2, al), lw, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap))
                p.drawLine(QtCore.QPointF(sx, sy), QtCore.QPointF(ex, ey))

        # Calm fade along bottom edge for floating taskbar readability
        fade = QtGui.QLinearGradient(0, h * 0.68, 0, h)
        if is_light:
            fade.setColorAt(0.0, _qc(spec.view_bg, 0))
            fade.setColorAt(0.55, _qc(spec.window_bg, 185))
            fade.setColorAt(1.0, _qc(spec.view_bg, 250))
        else:
            fade.setColorAt(0.0, _qc(deep, 0))
            fade.setColorAt(0.55, _qc(blend_hex(deep, "#000000", 0.65), 220))
            fade.setColorAt(1.0, _qc("#030405", 255))
        p.fillRect(QtCore.QRectF(0, h * 0.68, w, h * 0.32), fade)

    p.end()
    return img


# ---------------------------------------------------------------------------
# Procedural Panel Menu Icons (256x256 Transparent RGBA PNG)
# ---------------------------------------------------------------------------
def _poly_path(pts: List[Tuple[float, float]]) -> QtGui.QPainterPath:
    path = QtGui.QPainterPath()
    if not pts:
        return path
    path.moveTo(pts[0][0], pts[0][1])
    for x, y in pts[1:]:
        path.lineTo(x, y)
    path.closeSubpath()
    return path


def render_procedural_menu_icon_image(
    spec: ThemeSpec,
    style: str = "Faceted Prism",
    size: int = 256,
    seed: Optional[int] = None,
) -> QtGui.QImage:
    """Render a crisp 256x256 transparent RGBA panel menu icon matched to `spec`."""
    img = QtGui.QImage(size, size, QtGui.QImage.Format_ARGB32_Premultiplied)
    img.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.Antialiasing, True)
    p.setRenderHint(QtGui.QPainter.TextAntialiasing, True)

    rng = _seed_rng(spec, f"icon:{style}", seed=seed)
    s = float(size)
    cx, cy = s / 2.0, s / 2.0
    acc = spec.accent_primary
    acc2 = spec.accent_secondary
    bright = _shift_lightness(acc2, 0.18, 1.05)
    deep = _shift_lightness(acc, -0.18, 0.95)
    dark_rim = blend_hex(spec.header_bg, "#06080A", 0.45)
    metal_hi = blend_hex(spec.border_color, acc2, 0.45)
    metal_lo = blend_hex(spec.button_bg, spec.header_bg, 0.45)

    if style == "Stealth Crest":
        # Randomized interlocking beveled armor blades around a luminous faceted core
        gap = rng.uniform(0.032, 0.055)
        reach = rng.uniform(0.41, 0.45)
        wing_mid = rng.uniform(0.24, 0.32)
        rot_deg = rng.choice([0, 45])
        p.save()
        p.translate(cx, cy)
        p.rotate(rot_deg)
        p.translate(-cx, -cy)
        for qx, qy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            b1 = [
                (cx + qx * s * gap, cy + qy * s * reach),
                (cx + qx * s * wing_mid, cy + qy * s * wing_mid),
                (cx + qx * s * 0.17, cy + qy * s * 0.14),
                (cx + qx * s * gap, cy + qy * s * 0.24),
            ]
            b2 = [
                (cx + qx * s * reach, cy + qy * s * gap),
                (cx + qx * s * (wing_mid + 0.04), cy + qy * s * (wing_mid - 0.05)),
                (cx + qx * s * 0.17, cy + qy * s * 0.10),
                (cx + qx * s * 0.24, cy + qy * s * gap),
            ]
            for pts in (b1, b2):
                path = _poly_path(pts)
                g = QtGui.QLinearGradient(cx, cy - s * 0.4, cx, cy + s * 0.4)
                g.setColorAt(0.0, _qc(metal_hi))
                g.setColorAt(1.0, _qc(metal_lo))
                p.fillPath(path, g)
                p.setPen(QtGui.QPen(_qc(bright, 175), s * 0.012))
                p.drawPath(path)
        p.restore()

        core_h = rng.uniform(0.20, 0.25)
        core_w = rng.uniform(0.14, 0.19)
        core_outer = [(cx, cy - s * core_h), (cx + s * core_w, cy), (cx, cy + s * core_h), (cx - s * core_w, cy)]
        core_inner = [(cx, cy - s * core_h * 0.52), (cx + s * core_w * 0.52, cy), (cx, cy + s * core_h * 0.52), (cx - s * core_w * 0.52, cy)]
        facets = [
            ([core_outer[0], core_outer[1], core_inner[1], core_inner[0]], bright),
            ([core_outer[1], core_outer[2], core_inner[2], core_inner[1]], acc),
            ([core_outer[2], core_outer[3], core_inner[3], core_inner[2]], deep),
            ([core_outer[3], core_outer[0], core_inner[0], core_inner[3]], acc2),
        ]
        for pts, col in facets:
            p.fillPath(_poly_path(pts), _qc(col))
        p.fillPath(_poly_path(core_inner), _qc(bright))
        p.setPen(QtGui.QPen(_qc("#FFFFFF", 180), s * 0.01))
        p.drawPath(_poly_path(core_outer))

    elif style == "Storm Shield":
        # Machined beveled polygonal shield (6 or 8 sides) cleaved by a randomized lightning bolt
        sides = rng.choice([6, 6, 8])
        rot_off = 0 if sides == 6 else 22.5
        def poly_pts(rad: float) -> List[Tuple[float, float]]:
            return [
                (
                    cx + rad * math.sin(math.radians(rot_off + i * 360.0 / sides)),
                    cy - rad * math.cos(math.radians(rot_off + i * 360.0 / sides)),
                )
                for i in range(sides)
            ]

        outer = poly_pts(s * 0.44)
        inner = poly_pts(s * rng.uniform(0.32, 0.36))
        rim_palette = [metal_hi, acc2, acc, deep, metal_lo, blend_hex(metal_hi, "#FFFFFF", 0.20), acc, metal_hi]
        shift = rng.randint(0, sides - 1)
        for i in range(sides):
            j = (i + 1) % sides
            p.fillPath(_poly_path([outer[i], outer[j], inner[j], inner[i]]), _qc(rim_palette[(i + shift) % len(rim_palette)]))

        core_g = QtGui.QLinearGradient(cx - s * 0.3, cy - s * 0.3, cx + s * 0.3, cy + s * 0.3)
        core_g.setColorAt(0.0, _qc(deep))
        core_g.setColorAt(0.55, _qc(acc))
        core_g.setColorAt(1.0, _qc(acc2))
        p.fillPath(_poly_path(inner), core_g)

        p.setPen(QtGui.QPen(_qc(dark_rim, 230), s * 0.016))
        p.drawPath(_poly_path(outer))
        p.drawPath(_poly_path(inner))

        flip_b = rng.choice([-1.0, 1.0])
        lean = rng.uniform(0.08, 0.14)
        bolt = [
            (cx + flip_b * s * lean, cy - s * 0.34),
            (cx - flip_b * s * 0.16, cy + s * 0.03),
            (cx - flip_b * s * 0.01, cy + s * 0.03),
            (cx - flip_b * s * lean, cy + s * 0.34),
            (cx + flip_b * s * 0.17, cy - s * 0.04),
            (cx + flip_b * s * 0.02, cy - s * 0.04),
        ]
        bp = _poly_path(bolt)
        p.setPen(QtGui.QPen(_qc(dark_rim, 245), s * 0.038, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap, QtCore.Qt.MiterJoin))
        p.drawPath(bp)
        bg = QtGui.QLinearGradient(cx - s * 0.15, cy - s * 0.3, cx + s * 0.15, cy + s * 0.3)
        bg.setColorAt(0.0, _qc("#FFFFFF"))
        bg.setColorAt(0.55, _qc(bright))
        bg.setColorAt(1.0, _qc(acc2))
        p.fillPath(bp, bg)
        p.setPen(QtGui.QPen(_qc("#FFFFFF", 220), s * 0.012))
        p.drawPath(bp)

    elif style == "Orbital Ring":
        # Precision multi-segment architectural ring + randomized geometric core
        r_out = s * rng.uniform(0.38, 0.42)
        r_in = s * rng.uniform(0.24, 0.28)
        n_arcs = rng.choice([2, 3])
        start_a = rng.randint(0, 120)
        span_a = int((360 / n_arcs) * rng.uniform(0.68, 0.80))
        pen_out = QtGui.QPen(_qc(acc2), s * rng.uniform(0.046, 0.062), QtCore.Qt.SolidLine, QtCore.Qt.FlatCap)
        p.setPen(pen_out)
        p.setBrush(QtCore.Qt.NoBrush)
        for i in range(n_arcs):
            ang = start_a + int(i * (360 / n_arcs))
            p.drawArc(QtCore.QRectF(cx - r_out, cy - r_out, r_out * 2, r_out * 2), ang * 16, span_a * 16)

        start_b = rng.randint(0, 180)
        pen_in = QtGui.QPen(_qc(bright, 220), s * 0.028, QtCore.Qt.SolidLine, QtCore.Qt.FlatCap)
        p.setPen(pen_in)
        for i in range(2):
            ang = start_b + i * 180
            p.drawArc(QtCore.QRectF(cx - r_in, cy - r_in, r_in * 2, r_in * 2), ang * 16, 125 * 16)

        core_sides = rng.choice([4, 6, 3])
        c_rad = s * 0.16
        c_rot = rng.choice([0, 45]) if core_sides == 4 else 0
        core = [
            (
                cx + c_rad * math.sin(math.radians(c_rot + i * 360.0 / core_sides)),
                cy - c_rad * math.cos(math.radians(c_rot + i * 360.0 / core_sides)),
            )
            for i in range(core_sides)
        ]
        cg = QtGui.QLinearGradient(cx - c_rad, cy - c_rad, cx + c_rad, cy + c_rad)
        cg.setColorAt(0.0, _qc("#FFFFFF"))
        cg.setColorAt(0.45, _qc(bright))
        cg.setColorAt(1.0, _qc(acc))
        p.fillPath(_poly_path(core), cg)

    elif style == "Minimal Monogram":
        # Crisp architectural beveled frame with randomized chamfer geometry & gradient angle
        pad = s * 0.11
        cut = s * rng.uniform(0.11, 0.18)
        variant = rng.choice(["diag_lr", "diag_rl", "all_four"])
        if variant == "diag_rl":
            frame = [
                (pad, pad),
                (s - pad - cut, pad),
                (s - pad, pad + cut),
                (s - pad, s - pad),
                (pad + cut, s - pad),
                (pad, s - pad - cut),
            ]
        elif variant == "all_four":
            frame = [
                (pad + cut, pad),
                (s - pad - cut, pad),
                (s - pad, pad + cut),
                (s - pad, s - pad - cut),
                (s - pad - cut, s - pad),
                (pad + cut, s - pad),
                (pad, s - pad - cut),
                (pad, pad + cut),
            ]
        else:
            frame = [
                (pad + cut, pad),
                (s - pad, pad),
                (s - pad, s - pad - cut),
                (s - pad - cut, s - pad),
                (pad, s - pad),
                (pad, pad + cut),
            ]
        fp = _poly_path(frame)
        g_flip = rng.choice([False, True])
        fg_grad = QtGui.QLinearGradient(s if g_flip else 0, 0, 0 if g_flip else s, s)
        fg_grad.setColorAt(0.0, _qc(acc2))
        fg_grad.setColorAt(0.55, _qc(acc))
        fg_grad.setColorAt(1.0, _qc(deep))
        p.fillPath(fp, fg_grad)
        p.setPen(QtGui.QPen(_qc(bright, 220), s * 0.022))
        p.drawPath(fp)

        letter = next((ch.upper() for ch in (spec.name or "P") if ch.isalnum()), "P")
        font = QtGui.QFont(spec.font_ui or "Inter")
        font.setPixelSize(int(s * 0.48))
        font.setBold(True)
        p.setFont(font)
        p.setPen(_qc(spec.selection_fg or "#FFFFFF"))
        p.drawText(QtCore.QRectF(0, 0, s, s), QtCore.Qt.AlignCenter, letter)

    else:  # "Faceted Prism" (default)
        # Bold jewel-cut crystal with randomized proportions, asymmetric internal facets & glint
        w_scale = rng.uniform(0.88, 1.08)
        top = (cx, cy - s * 0.45)
        ul = (cx - s * 0.30 * w_scale, cy - s * rng.uniform(0.18, 0.24))
        ur = (cx + s * 0.30 * w_scale, cy - s * rng.uniform(0.18, 0.24))
        ml = (cx - s * 0.39 * w_scale, cy + s * rng.uniform(-0.03, 0.03))
        mr = (cx + s * 0.39 * w_scale, cy + s * rng.uniform(-0.03, 0.03))
        ll = (cx - s * 0.30 * w_scale, cy + s * rng.uniform(0.18, 0.24))
        lr = (cx + s * 0.30 * w_scale, cy + s * rng.uniform(0.18, 0.24))
        bot = (cx, cy + s * 0.45)

        it = (cx + s * rng.uniform(-0.04, 0.04), cy - s * rng.uniform(0.24, 0.30))
        il = (cx - s * rng.uniform(0.15, 0.22), cy - s * rng.uniform(0.08, 0.14))
        ir = (cx + s * rng.uniform(0.15, 0.22), cy - s * rng.uniform(0.06, 0.13))
        ib = (cx + s * rng.uniform(-0.05, 0.05), cy + s * rng.uniform(0.22, 0.28))
        im = (cx + s * rng.uniform(0.11, 0.18), cy + s * rng.uniform(0.09, 0.16))
        il2 = (cx - s * rng.uniform(0.13, 0.20), cy + s * rng.uniform(0.09, 0.16))

        bright2 = _shift_lightness(bright, 0.08, 0.95)
        deep2 = blend_hex(deep, acc, 0.32)
        c_flip = rng.choice([False, True])
        c_l, c_r = (bright, acc2) if not c_flip else (acc2, bright)

        facets = [
            ([top, ur, it], c_r),
            ([top, it, ul], bright2 if not c_flip else c_l),
            ([ul, it, il], acc2),
            ([ur, mr, ir], acc),
            ([ur, ir, it], c_r),
            ([ul, il, ml], c_l),
            ([ml, il, il2], acc),
            ([ml, il2, ll], deep),
            ([mr, lr, im], deep),
            ([mr, im, ir], acc),
            ([ll, il2, ib], acc),
            ([ll, ib, bot], deep),
            ([lr, bot, ib], deep2),
            ([lr, im, ib], acc),
            ([it, ir, im, ib, il2, il], acc2),
            ([it, ir, il2, il], c_l),
            ([ir, im, ib, il2], acc),
        ]
        for pts, col in facets:
            path = _poly_path(pts)
            p.fillPath(path, _qc(col))
            p.setPen(QtGui.QPen(_qc(dark_rim, 225), s * 0.015, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin))
            p.drawPath(path)

        outer_crystal = _poly_path([top, ur, mr, lr, bot, ll, ml, ul])
        p.setPen(QtGui.QPen(_qc(acc2, 190), s * 0.012, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin))
        p.setBrush(QtCore.Qt.NoBrush)
        p.drawPath(outer_crystal)

        glint = _poly_path([it, (cx + s * (-0.04 if not c_flip else 0.04), cy - s * 0.05), il if not c_flip else ir])
        p.fillPath(glint, QtGui.QColor(255, 255, 255, 82))

    p.end()
    return img


def generate_theme_assets(
    spec: ThemeSpec,
    generate_wallpaper: bool = True,
    generate_menu_icon: bool = True,
    wallpaper_style: Optional[str] = None,
    menu_icon_style: Optional[str] = None,
    output_dir: str = GENERATED_ASSETS_DIR,
    seed: Optional[int] = None,
    randomize: bool = True,
) -> Dict[str, str]:
    """
    Generate and save themed PNG wallpaper and/or transparent panel menu icon.
    Uses a fresh random seed by default so clicking regenerate produces a new variation every time.
    """
    slug = _safe_slug(spec.name)
    out_dir = os.path.abspath(os.path.expanduser(output_dir))
    os.makedirs(out_dir, exist_ok=True)
    eff_seed = seed if seed is not None else (random.SystemRandom().randrange(1, 2**31) if randomize else None)
    result: Dict[str, str] = {}
    if eff_seed is not None:
        result["seed"] = str(eff_seed)

    if generate_wallpaper:
        w_style = wallpaper_style or getattr(spec, "auto_wallpaper_style", "Fractured Glass") or "Fractured Glass"
        w_img = render_procedural_wallpaper_image(spec, style=w_style, width=1920, height=1080, seed=eff_seed)
        w_path = _save_qimage_png(w_img, os.path.join(out_dir, f"{slug}_Wallpaper.png"))
        result["wallpaper_path"] = w_path
        result["wallpaper_style"] = w_style

    if generate_menu_icon:
        i_style = menu_icon_style or getattr(spec, "auto_menu_icon_style", "Faceted Prism") or "Faceted Prism"
        i_img = render_procedural_menu_icon_image(spec, style=i_style, size=256, seed=eff_seed)
        i_path = _save_qimage_png(i_img, os.path.join(out_dir, f"{slug}_Menu_Icon.png"))
        result["menu_icon_path"] = i_path
        result["menu_icon_style"] = i_style

    return result
