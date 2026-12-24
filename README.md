# PlasmaDesign

**PlasmaDesign** is a native Qt interactive **KDE Plasma 6** theme designer, live OS installer, and portable theme packager—with built-in **Model Context Protocol (MCP)** support so you and AI assistants can design, preview, install, and package complete Plasma 6 themes in real time.

## Requirements

- Linux with **KDE Plasma 6** (Wayland or X11)
- **Python 3.10+**
- **PySide6** or **PyQt5** (auto-detected via `qt_compat.py`; PyQt5 is preinstalled on most KDE distros)
- Standard KDE Plasma 6 CLI utilities (`plasma-apply-colorscheme`, `plasma-apply-desktoptheme`, `plasma-apply-wallpaperimage`, `kwriteconfig6`, `qdbus6`) for live installation

## Launch the Desktop App

```bash
python3 main.py
```

To add PlasmaDesign to your KDE Application Launcher and register its native Wayland taskbar/titlebar icon:

```bash
./install-desktop.sh
```

The main window automatically follows your active KDE light/dark color scheme and updates live when your system theme changes.

## Key Features

- **Interactive Desktop Preview Canvas:**
  - Click directly on the Plasma panel, application launcher popup, notification card, active/inactive window titlebars, window control buttons, sidebar, content view, push buttons, inputs, tabs, checkboxes, toggle switches, sliders, radio buttons, combo/spin boxes, progress bars, scrollbars, tooltips, or semantic badges to edit them live.
  - **Draggable Simulated Window:** Drag the active window by its titlebar (or `Alt`+drag anywhere) to inspect translucency over textured wallpapers; double-click the titlebar or click **Reset Window** to re-center.
  - **Interactive Controls & Application Style Showcase:** Click the `K` launcher button to open/close the launcher popup, toggle checkboxes/switches/radios, drag the slider, and preview how Application Style widgets respond together.
- **Per-Element Corner Radii, Opacity & Surfaces:**
  - Adjust all 14 corner radii harmoniously via **Master Concentric Scale** or individually.
  - Tune per-element **Opacity (%)** for windows, content views, titlebars, push buttons, panels, popups, notifications, and tooltips.
  - Built-in **Application Style** inspector tab for configuring toggle switch style (pill or rounded-square outlined), slider handle style (circle or tactile 3-ridge square), and track thickness.
- **Window Decorations & Shell Layout:**
  - Supports **Windows 11 (Fluent)** (with customizable close button hover color), **Traffic Lights**, **Outlined**, and **Monochrome** Aurorae decorations.
  - Toggle **Left** or **Center** panel menu & taskbar alignment and floating panel style—saved with your theme and applied automatically on install.
- **Built-In Presets & Tileable Wallpapers:**
  - Includes **Stormy Night (Dark)**, **Obsidian Glass**, **Breeze Dark**, **Breeze Light**, **Tokyo Night**, **Warm Espresso**, and **Twilight Studio**.
  - Includes atmospheric backdrops plus procedural **Textured Grid** and seamlessly tileable **Dark Textured Grid** wallpapers generated from your theme palette.
- **Live WCAG Contrast Auditing:** Instant AA / AAA readability checks for every foreground/background surface pair.
- **One-Click Install & Portable `.tar.gz` Packaging:**
  - **Install Theme** compiles and applies all enabled components directly to your running KDE Plasma 6 desktop:
    - Color Scheme (`.colors`)
    - Plasma 6 Style / Desktop Theme (full SVG suite for translucent, solid, and opaque surfaces)
    - Aurorae Window Decorations
    - KDE Union CSS Application Style (Plasma 6.8+)
    - Global Theme / Look & Feel bundle (including panel alignment layout script)
    - Custom High-Res Wallpaper (`1920x1080`) + seamless `256x256` tile
    - KSplash Splash Screen
    - SDDM Login Screen (staged with an explicit `sudo` install helper)
    - Companion App Palettes (Konsole `.colorscheme` & Kate/KTextEditor `.theme`)
    - GTK 3 & GTK 4 CSS Overrides (with Breeze GTK theme sync and Flatpak `xdg-config/gtk-3.0:ro` / `gtk-4.0:ro` override)
  - **Package Theme…** bundles the compiled theme into a portable `.tar.gz` archive with self-contained `install.sh`, `uninstall.sh`, `theme.json`, and `README.txt` to transfer and install on any KDE Plasma 6 machine.

## Connecting AI Tools via MCP

PlasmaDesign ships with a standard stdio MCP server (`mcp_server.py`) that connects live to the running GUI over a private per-user Unix socket—or runs headlessly when the GUI is closed.

Add the entry from `mcp_config.example.json` to your MCP client configuration (replacing `/path/to/PlasmaDesign` with your local clone path):

```json
{
  "mcpServers": {
    "plasmadesign": {
      "command": "python3",
      "args": [
        "/path/to/PlasmaDesign/mcp_server.py"
      ]
    }
  }
}
```

### Exposed MCP Tools
- `get_theme_state` — Inspect the full current theme, selected element, wallpaper, and WCAG contrast report.
- `list_presets` / `apply_preset` — Browse and switch built-in presets.
- `list_ui_elements` / `select_ui_element` — Highlight and inspect any clickable UI element on the canvas.
- `update_theme` — Batch-update colors, corner radii, per-element opacities, borders, chrome, shell, or metadata in real time.
- `set_concentric_radii` — Harmoniously scale all 14 corner radii from a single window radius.
- `set_wallpaper_backdrop` — Change the preview wallpaper backdrop.
- `check_contrast` — Full WCAG AA/AAA accessibility audit.
- `capture_preview_screenshot` — Render/capture the desktop preview canvas as a PNG.
- `export_markdown_spec` — Save a complete Markdown theme specification.
- `save_project` / `load_project` — Save or load `.json` theme drafts.

## License

Licensed under the **GNU General Public License v3.0 (GPL-3.0)**. See [LICENSE](LICENSE) for details.
