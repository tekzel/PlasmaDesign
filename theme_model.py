"""
Data model, WCAG contrast helpers, starter presets, and JSON persistence
for the KDE Plasma 6 Interactive Theme Designer.
"""

from __future__ import annotations

import copy
import json
import re
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Tuple


def hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    s = hex_color.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        return (128, 128, 128)
    try:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except ValueError:
        return (128, 128, 128)


def rgb_to_hex(r: int, g: int, b: int) -> str:
    return f"#{max(0, min(255, int(r))):02X}{max(0, min(255, int(g))):02X}{max(0, min(255, int(b))):02X}"


def blend_hex(c1: str, c2: str, t: float) -> str:
    r1, g1, b1 = hex_to_rgb(c1)
    r2, g2, b2 = hex_to_rgb(c2)
    return rgb_to_hex(
        r1 + (r2 - r1) * t,
        g1 + (g2 - g1) * t,
        b1 + (b2 - b1) * t,
    )


def relative_luminance(hex_color: str) -> float:
    r, g, b = hex_to_rgb(hex_color)
    vals = []
    for c in (r / 255.0, g / 255.0, b / 255.0):
        vals.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]


def contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    l1 = relative_luminance(fg_hex)
    l2 = relative_luminance(bg_hex)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def wcag_grade(ratio: float) -> Tuple[str, str]:
    """Returns (badge_text, color_hex)."""
    if ratio >= 7.0:
        return (f"AAA {ratio:.1f}:1", "#22C55E")
    if ratio >= 4.5:
        return (f"AA {ratio:.1f}:1", "#38BDF8")
    if ratio >= 3.0:
        return (f"AA Large {ratio:.1f}:1", "#F59E0B")
    return (f"Low {ratio:.1f}:1", "#EF4444")


def best_text_on(bg_hex: str, light="#F8FAFC", dark="#111827") -> str:
    return light if contrast_ratio(light, bg_hex) >= contrast_ratio(dark, bg_hex) else dark


def slugify_id(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "", name.lower())
    return f"org.custom.{slug or 'mytheme'}"


@dataclass
class ThemeSpec:
    # 1. Identity & Scope
    name: str = "Obsidian Glass"
    plugin_id: str = "Auto"
    author: str = ""
    version: str = "1.0.0"
    license: str = "GPL-3.0-or-later"
    description: str = "A refined modern KDE Plasma 6 theme with balanced contrast and crisp geometry."
    polarity: str = "Dark"  # Dark, Light, Twilight, Dual Pair
    visual_styles: List[str] = field(default_factory=lambda: ["Glassmorphism / Frosted Translucent", "Soft / Organic / Rounded"])
    mood_notes: str = ""
    contrast_target: str = "WCAG AA"  # WCAG AA, WCAG AAA, Relaxed
    components: List[str] = field(default_factory=lambda: [
        "Color Scheme (.colors)",
        "Plasma Style / Desktop Theme",
        "Window Decorations",
        "Global Theme / Look & Feel bundle",
    ])

    # 2. Core Colors
    accent_primary: str = "#3DAEE9"
    accent_secondary: str = "#6366F1"
    view_bg: str = "#14171D"
    window_bg: str = "#1C2028"
    elevated_bg: str = "#262C37"
    button_bg: str = "#2B3240"
    button_hover_bg: str = "#353E4F"
    header_bg: str = "#1F242E"
    inactive_header_bg: str = "#181B22"
    panel_bg: str = "#161A22"
    popup_bg: str = "#1E232D"
    tooltip_bg: str = "#272E3B"
    text_primary: str = "#EEF2F7"
    text_muted: str = "#94A3B8"
    selection_fg: str = "#FFFFFF"
    border_color: str = "#333C4D"
    semantic_positive: str = "#22C55E"
    semantic_neutral: str = "#F59E0B"
    semantic_negative: str = "#EF4444"
    semantic_link: str = "#38BDF8"
    semantic_visited: str = "#A855F7"

    accent_policy: str = "Fixed"  # Fixed, Dynamic
    header_integration: str = "Unified"  # Unified, Distinct, Tinted
    inactive_dimming: str = "Subtle"  # Off, Subtle, Noticeable
    kde_contrast: int = 4

    # 3. Geometry & Corner Radii (px)
    radius_window_top: int = 12
    radius_window_bottom: int = 12
    radius_panel: int = 14
    radius_popup: int = 12
    radius_menu: int = 8
    radius_menu_item: int = 6
    radius_tooltip: int = 8
    radius_notification: int = 10
    radius_button: int = 7
    radius_input: int = 7
    radius_checkbox: int = 4
    radius_tab: int = 7
    radius_list_item: int = 7
    radius_scrollbar: int = 999  # 999 = full pill

    window_border_style: str = "Hairline (1px)"  # None, Hairline (1px), Accent Active, Medium (2px)
    window_border_width: int = 1
    popup_outline_style: str = "Dual glass highlight"  # Subtle hairline, Crisp solid, Dual glass highlight
    density: str = "Balanced"  # Compact, Balanced, Spacious

    # 4. Buttons & Controls
    button_style: str = "Flat + hairline border"  # Flat solid, Flat + hairline border, Subtle gradient, Outlined, Soft tinted
    button_height: int = 32
    tab_style: str = "Underline indicator"  # Underline indicator, Floating pill, Attached classic
    scrollbar_style: str = "Overlay auto-hide"  # Overlay auto-hide, Always visible slim, Classic with arrows
    list_item_style: str = "Floating rounded pill"  # Full-width solid, Floating rounded pill, Left accent bar
    toggle_radio_style: str = "Filled pill"  # Filled pill, Rounded-square outlined, Outlined pill
    slider_thumb_style: str = "Circle"  # Circle, Square tactile with ridges, Square flat
    slider_track_height: int = 5  # px (4 - 14)

    # 5. Window Decorations & Chrome
    deco_engine: str = "Recommend"  # Aurorae, Breeze, Klassy, Recommend
    titlebar_height: int = 34
    title_alignment: str = "Center"  # Center, Left
    header_divider: str = "Subtle 1px hairline"  # Seamless, Subtle 1px hairline, Clear contrast
    win_btn_placement: str = "Right (KDE/Windows)"  # Right (KDE/Windows), Left (macOS)
    win_btn_style: str = "Traffic lights (colored)"  # Windows 11 (Fluent), Monochrome minimal, Traffic lights (colored), Traffic lights (hover), Outlined geometric
    win_btn_close_color: str = "#EF4444"
    win_btn_max_color: str = "#22C55E"
    win_btn_min_color: str = "#F59E0B"
    win_btn_size: int = 14
    shadow_size: str = "Medium"  # None, Small, Medium, Large

    # 6. Plasma Style / Shell & UI Element Opacity (%)
    panel_floating: bool = True
    panel_height: int = 44
    panel_margin: int = 8
    panel_opacity: int = 82  # 35 - 100 %
    popup_opacity: int = 88  # 40 - 100 %
    notification_opacity: int = 88  # 40 - 100 %
    tooltip_opacity: int = 95  # 45 - 100 %
    window_opacity: int = 100  # 45 - 100 %
    view_opacity: int = 100  # 50 - 100 %
    titlebar_opacity: int = 100  # 45 - 100 %
    button_opacity: int = 100  # 40 - 100 %
    panel_transparency_mode: str = "Adaptive"  # Opaque, Translucent + Blur, Adaptive
    panel_alignment: str = "Left"  # Left, Center
    panel_menu_icon_path: str = ""
    task_indicator: str = "Bottom accent line"  # Bottom accent line, Small dot/pill, Filled rounded pill
    notification_accent_bar: bool = True

    # 7. Application Style
    app_style_engine: str = "Recommend"  # Breeze, Kvantum, Klassy, Recommend
    gtk_sync: str = "Breeze-GTK auto-sync"  # Breeze-GTK auto-sync, Custom GTK CSS

    # 8. Typography
    font_ui: str = "Inter"
    font_mono: str = "JetBrains Mono"
    font_size: int = 10
    font_title_weight: str = "Medium / SemiBold"
    font_rendering: str = "Slight hinting + RGB subpixel"

    # 9. Icons, Cursors & Wallpaper
    icon_strategy: str = "Recolored Breeze"
    folder_color_mode: str = "Primary Accent"
    cursor_strategy: str = "Keep Breeze Cursors"
    cursor_size: int = 24
    include_wallpaper: bool = True
    wallpaper_notes: str = "Abstract atmospheric dark gradient matching the theme accent"
    wallpaper_image_path: str = ""
    auto_generate_wallpaper: bool = True
    auto_wallpaper_style: str = "Fractured Glass"
    auto_generate_menu_icon: bool = True
    auto_menu_icon_style: str = "Faceted Prism"

    # 10. Motion & KWin Effects
    blur_level: str = "Frosted Glass"  # Off, Subtle Blur, Frosted Glass, Heavy Blur
    background_contrast: bool = True
    animation_speed: str = "Standard Plasma 6"

    # 11. Extended Surfaces
    extended_surfaces: List[str] = field(default_factory=lambda: ["Konsole / Yakuake ANSI Palette"])

    # 12. Constraints & Hardware
    must_haves: str = ""
    dealbreakers: str = ""
    display_notes: str = "Wayland"

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "ThemeSpec":
        valid = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid}
        return cls(**filtered)

    def save_json(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=2)

    @classmethod
    def load_json(cls, path: str) -> "ThemeSpec":
        with open(path, "r", encoding="utf-8") as f:
            return cls.from_dict(json.load(f))

    def apply_concentric_scale(self, base_window_radius: int) -> None:
        """Harmoniously scales all corner radii from a single window corner radius."""
        r = max(0, min(22, int(base_window_radius)))
        self.radius_window_top = r
        self.radius_window_bottom = r
        self.radius_panel = min(24, r + 2) if r > 0 else 0
        self.radius_popup = r
        self.radius_notification = max(0, r - 2) if r >= 4 else r
        self.radius_menu = max(0, int(round(r * 0.72)))
        self.radius_tooltip = max(0, int(round(r * 0.72)))
        self.radius_menu_item = max(0, int(round(r * 0.55)))
        self.radius_button = max(0, int(round(r * 0.6)))
        self.radius_input = max(0, int(round(r * 0.6)))
        self.radius_tab = max(0, int(round(r * 0.6)))
        self.radius_list_item = max(0, int(round(r * 0.6)))
        self.radius_checkbox = max(0, min(6, int(round(r * 0.35))))
        self.radius_scrollbar = 999 if r >= 4 else r


def build_presets() -> Dict[str, ThemeSpec]:
    presets: Dict[str, ThemeSpec] = {}

    presets["Obsidian Glass (Dark)"] = ThemeSpec()

    presets["Breeze Dark (Native)"] = ThemeSpec(
        name="Custom Breeze Dark",
        description="Clean native Plasma 6 Breeze Dark foundation with balanced corners.",
        polarity="Dark",
        visual_styles=["Minimal / Flat Modern"],
        accent_primary="#3DAEE9",
        accent_secondary="#2980B9",
        view_bg="#141618",
        window_bg="#202326",
        elevated_bg="#292C30",
        button_bg="#292C30",
        button_hover_bg="#33373C",
        header_bg="#292C30",
        inactive_header_bg="#202326",
        panel_bg="#202326",
        popup_bg="#25292E",
        tooltip_bg="#292C30",
        text_primary="#FCFCFC",
        text_muted="#A1A9B1",
        selection_fg="#FCFCFC",
        border_color="#3B4046",
        radius_window_top=6,
        radius_window_bottom=0,
        radius_panel=8,
        radius_popup=6,
        radius_menu=5,
        radius_menu_item=4,
        radius_tooltip=5,
        radius_notification=6,
        radius_button=5,
        radius_input=5,
        radius_checkbox=3,
        radius_tab=5,
        radius_list_item=4,
        win_btn_style="Monochrome minimal",
        panel_floating=True,
        panel_opacity=88,
        popup_opacity=94,
    )

    presets["Breeze Light (Crisp)"] = ThemeSpec(
        name="Nordic Daylight",
        description="Bright, airy light theme with cool slate surfaces and crisp legibility.",
        polarity="Light",
        visual_styles=["Minimal / Flat Modern", "Soft / Organic / Rounded"],
        accent_primary="#2563EB",
        accent_secondary="#0EA5E9",
        view_bg="#FFFFFF",
        window_bg="#F1F5F9",
        elevated_bg="#FFFFFF",
        button_bg="#E2E8F0",
        button_hover_bg="#CBD5E1",
        header_bg="#E8EEF5",
        inactive_header_bg="#F1F5F9",
        panel_bg="#F8FAFC",
        popup_bg="#FFFFFF",
        tooltip_bg="#1E293B",
        text_primary="#0F172A",
        text_muted="#64748B",
        selection_fg="#FFFFFF",
        border_color="#CBD5E1",
        semantic_positive="#16A34A",
        semantic_neutral="#D97706",
        semantic_negative="#DC2626",
        semantic_link="#2563EB",
        semantic_visited="#7C3AED",
        radius_window_top=10,
        radius_window_bottom=10,
        radius_panel=14,
        radius_popup=10,
        radius_menu=8,
        radius_menu_item=6,
        radius_tooltip=7,
        radius_notification=10,
        radius_button=7,
        radius_input=7,
        radius_checkbox=4,
        radius_tab=7,
        radius_list_item=6,
        win_btn_style="Traffic lights (colored)",
        panel_floating=True,
        panel_opacity=84,
        popup_opacity=92,
        wallpaper_notes="Soft bright Nordic sky and frosted alabaster waves",
    )

    presets["Tokyo Night (Neon Slate)"] = ThemeSpec(
        name="Tokyo Night Plasma",
        description="Deep indigo-slate surfaces with electric blue and violet accents.",
        polarity="Dark",
        visual_styles=["Glassmorphism / Frosted Translucent", "Crisp / Technical / Precision"],
        accent_primary="#7AA2F7",
        accent_secondary="#BB9AF7",
        view_bg="#16161E",
        window_bg="#1A1B26",
        elevated_bg="#24283B",
        button_bg="#292E42",
        button_hover_bg="#363D57",
        header_bg="#1F2335",
        inactive_header_bg="#16161E",
        panel_bg="#16161E",
        popup_bg="#1F2335",
        tooltip_bg="#24283B",
        text_primary="#C0CAF5",
        text_muted="#7982A9",
        selection_fg="#15161E",
        border_color="#3B4261",
        semantic_positive="#9ECE6A",
        semantic_neutral="#E0AF68",
        semantic_negative="#F7768E",
        semantic_link="#7DCFFF",
        semantic_visited="#BB9AF7",
        radius_window_top=10,
        radius_window_bottom=10,
        radius_panel=12,
        radius_popup=10,
        radius_menu=8,
        radius_menu_item=6,
        radius_tooltip=7,
        radius_notification=9,
        radius_button=6,
        radius_input=6,
        radius_checkbox=4,
        radius_tab=6,
        radius_list_item=6,
        win_btn_placement="Left (macOS)",
        win_btn_style="Traffic lights (colored)",
        win_btn_close_color="#F7768E",
        win_btn_max_color="#9ECE6A",
        win_btn_min_color="#E0AF68",
        panel_floating=True,
        panel_opacity=80,
        popup_opacity=86,
        wallpaper_notes="Midnight Tokyo skyline abstract indigo and electric blue glow",
    )

    presets["Warm Espresso & Brass"] = ThemeSpec(
        name="Atelier Espresso",
        description="Warm dark roast neutrals paired with burnished amber-gold accents.",
        polarity="Dark",
        visual_styles=["Soft / Organic / Rounded", "Tactile / Subtle Gradients & Depth"],
        accent_primary="#E5A93C",
        accent_secondary="#D97757",
        view_bg="#171412",
        window_bg="#211D1A",
        elevated_bg="#2B2521",
        button_bg="#332C27",
        button_hover_bg="#403731",
        header_bg="#26211E",
        inactive_header_bg="#1C1816",
        panel_bg="#1B1715",
        popup_bg="#26211E",
        tooltip_bg="#332C27",
        text_primary="#F5EFE6",
        text_muted="#A89B8C",
        selection_fg="#171412",
        border_color="#453C35",
        semantic_positive="#6BCB77",
        semantic_neutral="#F2B84B",
        semantic_negative="#E06C75",
        semantic_link="#F2B84B",
        semantic_visited="#C792EA",
        radius_window_top=14,
        radius_window_bottom=14,
        radius_panel=16,
        radius_popup=14,
        radius_menu=10,
        radius_menu_item=7,
        radius_tooltip=9,
        radius_notification=12,
        radius_button=8,
        radius_input=8,
        radius_checkbox=5,
        radius_tab=8,
        radius_list_item=8,
        button_style="Subtle gradient",
        win_btn_style="Outlined geometric",
        win_btn_close_color="#E06C75",
        win_btn_max_color="#6BCB77",
        win_btn_min_color="#E5A93C",
        panel_floating=True,
        panel_opacity=88,
        popup_opacity=92,
        wallpaper_notes="Warm organic espresso and brushed gold minimal curves",
    )

    presets["Twilight Studio (Hybrid)"] = ThemeSpec(
        name="Twilight Studio",
        description="Dark frosted Plasma panels and header bars paired with clean light document windows.",
        polarity="Twilight",
        visual_styles=["Minimal / Flat Modern", "Glassmorphism / Frosted Translucent"],
        accent_primary="#0284C7",
        accent_secondary="#38BDF8",
        view_bg="#FFFFFF",
        window_bg="#F3F4F6",
        elevated_bg="#FFFFFF",
        button_bg="#E5E7EB",
        button_hover_bg="#D1D5DB",
        header_bg="#1E2430",
        inactive_header_bg="#2B3342",
        panel_bg="#141821",
        popup_bg="#1D2330",
        tooltip_bg="#1E2430",
        text_primary="#111827",
        text_muted="#6B7280",
        selection_fg="#FFFFFF",
        border_color="#D1D5DB",
        radius_window_top=10,
        radius_window_bottom=10,
        radius_panel=14,
        radius_popup=12,
        radius_menu=8,
        radius_menu_item=6,
        radius_tooltip=8,
        radius_notification=10,
        radius_button=6,
        radius_input=6,
        radius_checkbox=4,
        radius_tab=6,
        radius_list_item=6,
        header_integration="Distinct",
        win_btn_style="Monochrome minimal",
        panel_floating=True,
        panel_opacity=80,
        popup_opacity=86,
        wallpaper_notes="Dusk twilight horizon blending deep slate blue and cool mist",
    )

    presets["Stormy Night (Dark)"] = ThemeSpec(
        name="Stormy Night",
        description="A moody dark blue and charcoal KDE Plasma 6 theme with Windows 11 Fluent decorations, frosted navy chrome, and tactile hardware controls.",
        polarity="Dark",
        visual_styles=["Glassmorphism / Frosted Translucent", "Soft / Organic / Rounded"],
        components=[
            "Color Scheme (.colors)",
            "Plasma Style / Desktop Theme",
            "Window Decorations",
            "Global Theme / Look & Feel bundle",
            "Qt6 Application Style (Union CSS)",
            "Custom Wallpaper(s)",
            "Splash Screen (KSplash)",
            "SDDM Login Screen",
            "GTK 3 / GTK 4 CSS Overrides",
            "Companion App Palettes (Konsole/Kate)",
        ],
        accent_primary="#1D56B8",
        accent_secondary="#3B82F6",
        view_bg="#101216",
        window_bg="#16191E",
        elevated_bg="#1E232B",
        button_bg="#1D2738",
        button_hover_bg="#27364F",
        header_bg="#122852",
        inactive_header_bg="#13161B",
        panel_bg="#122852",
        popup_bg="#122852",
        tooltip_bg="#1E2530",
        text_primary="#E6ECF5",
        text_muted="#8B98AC",
        selection_fg="#FFFFFF",
        border_color="#2A3649",
        semantic_positive="#22C55E",
        semantic_neutral="#F59E0B",
        semantic_negative="#EF4444",
        semantic_link="#60A5FA",
        semantic_visited="#818CF8",
        radius_window_top=3,
        radius_window_bottom=3,
        radius_panel=3,
        radius_popup=3,
        radius_menu=2,
        radius_menu_item=2,
        radius_tooltip=2,
        radius_notification=3,
        radius_button=2,
        radius_input=2,
        radius_checkbox=1,
        radius_tab=2,
        radius_list_item=2,
        radius_scrollbar=3,
        button_height=24,
        toggle_radio_style="Rounded-square outlined",
        slider_thumb_style="Square tactile with ridges",
        slider_track_height=10,
        titlebar_height=32,
        title_alignment="Left",
        win_btn_placement="Right (KDE/Windows)",
        win_btn_style="Windows 11 (Fluent)",
        win_btn_close_color="#2563EB",
        panel_floating=True,
        panel_alignment="Center",
        panel_opacity=82,
        popup_opacity=88,
        notification_opacity=88,
        tooltip_opacity=95,
        window_opacity=86,
        view_opacity=88,
        titlebar_opacity=70,
        button_opacity=100,
    )

    return presets


# Registry of interactive elements selectable directly on the desktop preview canvas
ELEMENT_DEFINITIONS = {
    "panel": {
        "label": "Plasma Panel / Dock",
        "description": "Main desktop taskbar / floating dock surface, corners, and opacity.",
        "colors": [("panel_bg", "Panel Background"), ("accent_primary", "Task Indicator Accent"), ("border_color", "Panel Outline")],
        "radii": [("radius_panel", "Panel Corner Radius")],
        "opacity": ("panel_opacity", "Panel Opacity"),
        "contrast_pair": ("text_primary", "panel_bg"),
    },
    "popup": {
        "label": "Plasma Popup / Launcher",
        "description": "Kickoff launcher, system tray popups, and Plasma dialog surfaces.",
        "colors": [("popup_bg", "Popup Background"), ("accent_primary", "Menu Highlight"), ("border_color", "Popup Outline")],
        "radii": [("radius_popup", "Popup Radius"), ("radius_menu_item", "Menu Item Radius")],
        "opacity": ("popup_opacity", "Popup Opacity"),
        "contrast_pair": ("text_primary", "popup_bg"),
    },
    "notification": {
        "label": "Notification Toast / OSD",
        "description": "Desktop notification cards and volume/brightness OSD overlays.",
        "colors": [("popup_bg", "Card Background"), ("accent_primary", "Urgency Accent Bar"), ("text_primary", "Title Text")],
        "radii": [("radius_notification", "Notification Radius")],
        "opacity": ("notification_opacity", "Notification Opacity"),
        "contrast_pair": ("text_primary", "popup_bg"),
    },
    "titlebar": {
        "label": "Active Window Titlebar",
        "description": "Focused window titlebar and header area (`[Colors:Header]` & `[WM]`).",
        "colors": [("header_bg", "Header Background"), ("text_primary", "Title Text"), ("border_color", "Window Border")],
        "radii": [("radius_window_top", "Window Top Corner Radius")],
        "opacity": ("titlebar_opacity", "Titlebar Opacity"),
        "contrast_pair": ("text_primary", "header_bg"),
    },
    "inactive_titlebar": {
        "label": "Inactive Window Titlebar",
        "description": "Unfocused background window titlebar (`[Colors:Header][Inactive]`).",
        "colors": [("inactive_header_bg", "Inactive Header Bg"), ("text_muted", "Inactive Title Text"), ("window_bg", "Window Surface")],
        "radii": [("radius_window_top", "Window Top Corner Radius")],
        "opacity": ("titlebar_opacity", "Titlebar Opacity"),
        "contrast_pair": ("text_muted", "inactive_header_bg"),
    },
    "win_btn_close": {
        "label": "Window Close Button",
        "description": "Close button fill / hover danger accent in the titlebar.",
        "colors": [("win_btn_close_color", "Close Button Color"), ("semantic_negative", "Danger / Negative"), ("header_bg", "Titlebar Background")],
        "radii": [],
        "opacity": None,
        "contrast_pair": None,
    },
    "win_btn_max": {
        "label": "Window Maximize Button",
        "description": "Maximize / restore button color in the titlebar.",
        "colors": [("win_btn_max_color", "Maximize Button Color"), ("semantic_positive", "Positive Accent"), ("header_bg", "Titlebar Background")],
        "radii": [],
        "opacity": None,
        "contrast_pair": None,
    },
    "win_btn_min": {
        "label": "Window Minimize Button",
        "description": "Minimize button color in the titlebar.",
        "colors": [("win_btn_min_color", "Minimize Button Color"), ("semantic_neutral", "Warning / Neutral"), ("header_bg", "Titlebar Background")],
        "radii": [],
        "opacity": None,
        "contrast_pair": None,
    },
    "window_surface": {
        "label": "Window Chrome & Sidebar",
        "description": "Structural application background, sidebars, and dialogs (`[Colors:Window]`).",
        "colors": [("window_bg", "Window Background"), ("text_primary", "Primary Text"), ("border_color", "Hairline Border")],
        "radii": [("radius_window_bottom", "Window Bottom Corners"), ("radius_list_item", "List Item Radius")],
        "opacity": ("window_opacity", "Window / Sidebar Opacity"),
        "contrast_pair": ("text_primary", "window_bg"),
    },
    "view_canvas": {
        "label": "Content View Canvas",
        "description": "Main document, editor, file list, and input canvas (`[Colors:View]`).",
        "colors": [("view_bg", "View Background"), ("text_primary", "Primary Text"), ("text_muted", "Muted / Secondary Text")],
        "radii": [("radius_window_bottom", "Window Bottom Corners")],
        "opacity": ("view_opacity", "Content View Opacity"),
        "contrast_pair": ("text_primary", "view_bg"),
    },
    "selection": {
        "label": "Selection & Primary Accent",
        "description": "Selected list rows, active tabs, highlights, and focus rings (`[Colors:Selection]`).",
        "colors": [("accent_primary", "Primary Accent"), ("selection_fg", "Text on Selection"), ("accent_secondary", "Secondary Accent")],
        "radii": [("radius_list_item", "Selected Row Radius")],
        "opacity": None,
        "contrast_pair": ("selection_fg", "accent_primary"),
    },
    "button": {
        "label": "Standard Push Button",
        "description": "Interactive push buttons and tool buttons (`[Colors:Button]`).",
        "colors": [("button_bg", "Button Normal Fill"), ("button_hover_bg", "Button Hover Fill"), ("text_primary", "Button Text"), ("border_color", "Button Border")],
        "radii": [("radius_button", "Button Corner Radius")],
        "opacity": ("button_opacity", "Button Opacity"),
        "contrast_pair": ("text_primary", "button_bg"),
    },
    "primary_button": {
        "label": "Primary Action Button",
        "description": "Default / CTA button highlighted with the Primary Accent color.",
        "colors": [("accent_primary", "Primary Accent Fill"), ("selection_fg", "Button Label Text")],
        "radii": [("radius_button", "Button Corner Radius")],
        "opacity": None,
        "contrast_pair": ("selection_fg", "accent_primary"),
    },
    "input": {
        "label": "Text Input / Search Field",
        "description": "Line edits, search bars, and dropdown inputs.",
        "colors": [("view_bg", "Input Fill"), ("accent_primary", "Focus Ring Color"), ("border_color", "Resting Border"), ("text_muted", "Placeholder Text")],
        "radii": [("radius_input", "Input Corner Radius")],
        "opacity": None,
        "contrast_pair": ("text_primary", "view_bg"),
    },
    "tabs": {
        "label": "Tab Bar",
        "description": "Application tab strips and active tab indicator.",
        "colors": [("accent_primary", "Active Tab Indicator"), ("elevated_bg", "Tab Surface"), ("text_primary", "Active Tab Text"), ("text_muted", "Inactive Tab Text")],
        "radii": [("radius_tab", "Tab Corner Radius")],
        "opacity": None,
        "contrast_pair": ("text_primary", "elevated_bg"),
    },
    "controls": {
        "label": "Checkboxes, Switches & Sliders",
        "description": "Toggle switches, checkboxes, and slider tracks/thumbs.",
        "colors": [("accent_primary", "Active Control Accent"), ("elevated_bg", "Unchecked Track"), ("border_color", "Control Outline")],
        "radii": [("radius_checkbox", "Checkbox Radius")],
        "opacity": None,
        "contrast_pair": None,
    },
    "scrollbar": {
        "label": "Scrollbar",
        "description": "Scroll thumb geometry and visibility style.",
        "colors": [("text_muted", "Thumb Color"), ("accent_primary", "Hover Accent")],
        "radii": [("radius_scrollbar", "Scrollbar Radius (999=Pill)")],
        "opacity": None,
        "contrast_pair": None,
    },
    "tooltip": {
        "label": "Tooltip Bubble",
        "description": "Contextual hover tooltips (`[Colors:Tooltip]`).",
        "colors": [("tooltip_bg", "Tooltip Background"), ("border_color", "Tooltip Outline")],
        "radii": [("radius_tooltip", "Tooltip Radius")],
        "opacity": ("tooltip_opacity", "Tooltip Opacity"),
        "contrast_pair": ("text_primary", "tooltip_bg"),
    },
    "semantic": {
        "label": "Semantic Status & Link Colors",
        "description": "Positive, Neutral/Warning, Negative/Error, and Hyperlink colors.",
        "colors": [
            ("semantic_positive", "Positive (Success)"),
            ("semantic_neutral", "Neutral (Warning)"),
            ("semantic_negative", "Negative (Error)"),
            ("semantic_link", "Hyperlink"),
            ("semantic_visited", "Visited Link"),
        ],
        "radii": [],
        "opacity": None,
        "contrast_pair": None,
    },
}
