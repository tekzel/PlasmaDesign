#!/usr/bin/env python3
"""
Model Context Protocol (MCP) Server for KDE Plasma 6 Interactive Theme Designer.

Transport: Standard MCP JSON-RPC 2.0 over stdio (zero third-party dependencies).
Behavior:
  - When the desktop GUI (main.py) is open, commands execute LIVE against the
    running Qt window over a private per-user Unix domain socket so the user
    sees every color, radius, preset, and selection update in real time.
  - When the GUI is not open, commands operate cleanly against the shared state
    file (~/.cache/plasma-theme-designer-state.json) and can even render
    offscreen PNG screenshots of the desktop preview canvas.
"""

from __future__ import annotations

import copy
import json
import os
import re
import subprocess
import sys
from typing import Any, Dict, List, Optional, Tuple

APP_DIR = os.path.dirname(os.path.abspath(__file__))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from ipc_bridge import load_shared_state, save_shared_state, send_ipc_command
from md_exporter import export_markdown
from theme_model import (
    ELEMENT_DEFINITIONS,
    ThemeSpec,
    best_text_on,
    build_presets,
    contrast_ratio,
    wcag_grade,
)

SERVER_INFO = {
    "name": "plasmadesign",
    "version": "1.0.0",
}
PROTOCOL_VERSION = "2024-11-05"
DOCUMENTS_DIR = os.path.expanduser("~/Documents")

WALLPAPER_NAMES = ["Dark Nebula", "Plasma Ocean", "Nordic Daylight", "Warm Dusk", "Textured Grid", "Dark Textured Grid"]
HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

COLOR_FIELDS = {
    "accent_primary",
    "accent_secondary",
    "view_bg",
    "window_bg",
    "elevated_bg",
    "button_bg",
    "button_hover_bg",
    "header_bg",
    "inactive_header_bg",
    "panel_bg",
    "popup_bg",
    "tooltip_bg",
    "text_primary",
    "text_muted",
    "selection_fg",
    "border_color",
    "semantic_positive",
    "semantic_neutral",
    "semantic_negative",
    "semantic_link",
    "semantic_visited",
    "win_btn_close_color",
    "win_btn_max_color",
    "win_btn_min_color",
}


def compute_contrast_report(spec: ThemeSpec) -> List[Dict[str, Any]]:
    hdr_fg = best_text_on(spec.header_bg, "#F8FAFC", "#0F172A")
    panel_fg = best_text_on(spec.panel_bg, "#F8FAFC", "#0F172A")
    popup_fg = best_text_on(spec.popup_bg, "#F8FAFC", "#0F172A")
    tt_fg = best_text_on(spec.tooltip_bg, "#F8FAFC", "#0F172A")
    pairs = [
        ("Primary text on Content View", spec.text_primary, spec.view_bg),
        ("Muted text on Content View", spec.text_muted, spec.view_bg),
        ("Primary text on Window Surface", spec.text_primary, spec.window_bg),
        ("Primary text on Push Button", spec.text_primary, spec.button_bg),
        ("Selection text on Primary Accent", spec.selection_fg, spec.accent_primary),
        ("Auto title text on Active Titlebar", hdr_fg, spec.header_bg),
        ("Auto text on Plasma Panel", panel_fg, spec.panel_bg),
        ("Auto text on Plasma Popup", popup_fg, spec.popup_bg),
        ("Auto text on Tooltip", tt_fg, spec.tooltip_bg),
    ]
    report = []
    for label, fg, bg in pairs:
        ratio = round(contrast_ratio(fg, bg), 2)
        badge, _ = wcag_grade(ratio)
        report.append({
            "pair": label,
            "foreground": fg,
            "background": bg,
            "ratio": ratio,
            "grade": badge,
            "passes_aa": ratio >= 4.5,
            "passes_aa_large": ratio >= 3.0,
        })
    return report


def validate_updates(spec: ThemeSpec, updates: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    valid_fields = {f.name: f for f in ThemeSpec.__dataclass_fields__.values()}
    cleaned: Dict[str, Any] = {}
    errors: List[str] = []

    for key, val in updates.items():
        if key not in valid_fields:
            errors.append(f"Unknown theme field '{key}'.")
            continue
        if key in COLOR_FIELDS:
            s = str(val).strip()
            if not s.startswith("#"):
                s = "#" + s
            if not HEX_RE.match(s):
                errors.append(f"Field '{key}' requires a 6-digit hex color like #3DAEE9 (got '{val}').")
                continue
            cleaned[key] = s.upper()
        elif isinstance(getattr(spec, key), bool):
            cleaned[key] = bool(val)
        elif isinstance(getattr(spec, key), int):
            try:
                iv = int(val)
            except (ValueError, TypeError):
                errors.append(f"Field '{key}' requires an integer (got '{val}').")
                continue
            if key.startswith("radius_"):
                iv = 999 if (key == "radius_scrollbar" and iv >= 999) else max(0, min(28, iv))
            elif key.endswith("_opacity"):
                iv = max(35, min(100, iv))
            cleaned[key] = iv
        elif isinstance(getattr(spec, key), list):
            if isinstance(val, list):
                cleaned[key] = [str(x) for x in val]
            else:
                errors.append(f"Field '{key}' requires a list of strings.")
        else:
            cleaned[key] = str(val)
    return cleaned, errors


class HeadlessController:
    """Fallback controller when the GUI is not currently running."""

    def __init__(self):
        self.presets = build_presets()
        self.spec = ThemeSpec()
        self.selected_element = "button"
        self.wallpaper = "Dark Nebula"
        self._load_state()

    def _load_state(self):
        st = load_shared_state()
        if st and isinstance(st.get("spec"), dict):
            self.spec = ThemeSpec.from_dict(st["spec"])
            self.selected_element = st.get("selected_element", "button")
            self.wallpaper = st.get("wallpaper", "Dark Nebula")

    def _save_state(self):
        save_shared_state(self.spec.to_dict(), self.selected_element, self.wallpaper)

    def handle(self, action: str, params: Dict[str, Any]) -> Dict[str, Any]:
        self._load_state()

        if action == "get_state":
            return {
                "ok": True,
                "gui_connected": False,
                "selected_element": self.selected_element,
                "wallpaper": self.wallpaper,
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
            self.spec = copy.deepcopy(self.presets[matched])
            self._save_state()
            return {"ok": True, "gui_connected": False, "applied_preset": matched, "spec": self.spec.to_dict()}

        if action == "select_element":
            key = params.get("element", "")
            if key not in ELEMENT_DEFINITIONS:
                return {"ok": False, "error": f"Unknown element '{key}'. Valid: {list(ELEMENT_DEFINITIONS.keys())}"}
            self.selected_element = key
            self._save_state()
            return {"ok": True, "gui_connected": False, "selected_element": key, "definition": ELEMENT_DEFINITIONS[key]}

        if action == "update_theme":
            updates = params.get("updates", {})
            if not isinstance(updates, dict):
                return {"ok": False, "error": "'updates' must be an object mapping field names to values."}
            cleaned, errors = validate_updates(self.spec, updates)
            if errors:
                return {"ok": False, "errors": errors}
            for k, v in cleaned.items():
                setattr(self.spec, k, v)
            self._save_state()
            return {
                "ok": True,
                "gui_connected": False,
                "updated_fields": list(cleaned.keys()),
                "contrast_report": compute_contrast_report(self.spec),
            }

        if action == "set_concentric_radii":
            base = int(params.get("base_radius", 10))
            self.spec.apply_concentric_scale(base)
            self._save_state()
            radii = {k: v for k, v in self.spec.to_dict().items() if k.startswith("radius_")}
            return {"ok": True, "gui_connected": False, "base_radius": base, "radii": radii}

        if action == "set_wallpaper":
            wall = params.get("wallpaper", "")
            if wall not in WALLPAPER_NAMES:
                return {"ok": False, "error": f"Unknown wallpaper '{wall}'. Available: {WALLPAPER_NAMES}"}
            self.wallpaper = wall
            self._save_state()
            return {"ok": True, "gui_connected": False, "wallpaper": wall}

        if action == "capture_screenshot":
            out_path = params.get("output_path") or os.path.expanduser("~/.cache/plasmadesign-preview.png")
            out_path = os.path.expanduser(out_path)
            os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
            self._save_state()
            # Render via offscreen Qt subprocess so mcp_server stays lightweight & fast
            script = f"""
import sys, os
sys.path.insert(0, {APP_DIR!r})
from qt_compat import QtWidgets
from preview_canvas import PlasmaPreviewCanvas
from theme_model import ThemeSpec
from ipc_bridge import load_shared_state
app = QtWidgets.QApplication([])
st = load_shared_state() or {{}}
spec = ThemeSpec.from_dict(st.get("spec", {{}}))
c = PlasmaPreviewCanvas(spec)
c.set_wallpaper(st.get("wallpaper", "Dark Nebula"))
c.set_selected_element(st.get("selected_element", "button"))
c.show_overlays = {bool(params.get("show_overlays", True))!r}
c.resize({int(params.get("width", 960))}, {int(params.get("height", 680))})
c.grab().save({out_path!r})
"""
            env = os.environ.copy()
            env["QT_QPA_PLATFORM"] = "offscreen"
            proc = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, text=True, timeout=15)
            if proc.returncode != 0 or not os.path.isfile(out_path):
                return {"ok": False, "error": f"Screenshot render failed: {proc.stderr.strip()}"}
            return {
                "ok": True,
                "gui_connected": False,
                "path": out_path,
                "width": int(params.get("width", 960)),
                "height": int(params.get("height", 680)),
            }

        if action == "export_markdown":
            out_path = params.get("output_path")
            if not out_path:
                safe = re.sub(r"[^A-Za-z0-9_-]+", "_", self.spec.name.strip()).strip("_") or "Custom_Plasma6_Theme"
                base_dir = DOCUMENTS_DIR if os.path.isdir(DOCUMENTS_DIR) else os.path.expanduser("~")
                out_path = os.path.join(base_dir, f"{safe}_Theme_Spec.md")
            out_path = os.path.expanduser(out_path)
            os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
            md = export_markdown(self.spec)
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(md)
            return {"ok": True, "gui_connected": False, "path": out_path, "bytes": len(md.encode("utf-8"))}

        if action == "save_project":
            out_path = os.path.expanduser(params["path"])
            os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
            self.spec.save_json(out_path)
            return {"ok": True, "gui_connected": False, "path": out_path}

        if action == "load_project":
            in_path = os.path.expanduser(params["path"])
            self.spec = ThemeSpec.load_json(in_path)
            self._save_state()
            return {"ok": True, "gui_connected": False, "path": in_path, "spec": self.spec.to_dict()}

        return {"ok": False, "error": f"Unknown action '{action}'"}


HEADLESS = HeadlessController()


def dispatch(action: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Try live GUI via IPC first; fall back cleanly to headless controller."""
    params = params or {}
    live = send_ipc_command(action, params)
    if live is not None:
        live.setdefault("gui_connected", True)
        return live
    return HEADLESS.handle(action, params)


# ---------- MCP Tool Definitions ----------
TOOLS = [
    {
        "name": "get_theme_state",
        "description": "Get the complete current KDE Plasma 6 theme specification, currently selected UI element, wallpaper backdrop, live GUI connection status, and WCAG contrast report.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "list_presets",
        "description": "List all built-in KDE Plasma 6 starter theme presets.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "apply_preset",
        "description": "Apply a built-in starter preset (updates the live Theme Designer window immediately if open).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Preset name (e.g., 'Obsidian Glass (Dark)', 'Tokyo Night (Neon Slate)', 'Breeze Light (Crisp)', 'Warm Espresso & Brass', 'Twilight Studio (Hybrid)')."}
            },
            "required": ["name"],
        },
    },
    {
        "name": "list_ui_elements",
        "description": "List all interactive UI elements selectable on the desktop preview canvas and the exact color/radius/opacity fields that control each element.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "select_ui_element",
        "description": "Highlight and select a specific UI element on the live preview canvas and inspector panel.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "element": {
                    "type": "string",
                    "enum": list(ELEMENT_DEFINITIONS.keys()),
                    "description": "UI element key to select on the canvas.",
                }
            },
            "required": ["element"],
        },
    },
    {
        "name": "update_theme",
        "description": (
            "Update one or more theme parameters (colors, corner radii, opacity, borders, titlebar/window buttons, "
            "panel layout, fonts, metadata, etc.) in real time. Returns updated fields and a fresh WCAG contrast check."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "updates": {
                    "type": "object",
                    "description": (
                        "Map of ThemeSpec field names to new values. Colors must be 6-digit hex (e.g. '#3DAEE9'). "
                        "Radii are integers in px (0-28, or 999 for pill scrollbars). Call get_theme_state or "
                        "list_ui_elements first to see all valid field names."
                    ),
                }
            },
            "required": ["updates"],
        },
    },
    {
        "name": "set_concentric_radii",
        "description": "Harmoniously scale all 14 UI element corner radii (windows, panels, popups, menus, buttons, inputs, tabs, checkboxes, scrollbars) from a single base window corner radius.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "base_radius": {
                    "type": "integer",
                    "minimum": 0,
                    "maximum": 22,
                    "description": "Base window corner radius in px (0=sharp, 6=balanced Breeze, 12=soft modern, 16=expressive).",
                }
            },
            "required": ["base_radius"],
        },
    },
    {
        "name": "set_wallpaper_backdrop",
        "description": "Switch the simulated desktop wallpaper backdrop behind the preview canvas to test panel and popup translucency.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "wallpaper": {
                    "type": "string",
                    "enum": WALLPAPER_NAMES,
                    "description": "Wallpaper mood preset.",
                }
            },
            "required": ["wallpaper"],
        },
    },
    {
        "name": "check_contrast",
        "description": "Run a full WCAG AA/AAA accessibility contrast audit across all text-on-surface pairs in the current theme.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "capture_preview_screenshot",
        "description": "Capture a PNG screenshot of the live Plasma 6 desktop preview canvas so an AI assistant can visually inspect the theme design.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "output_path": {"type": "string", "description": "Optional output PNG path (defaults to ~/.cache/plasma-theme-preview.png)."},
                "show_overlays": {"type": "boolean", "description": "Whether to show the cyan selection guide box on the screenshot (default false for clean inspection)."},
                "width": {"type": "integer", "description": "Screenshot width in pixels (used in headless mode, default 960)."},
                "height": {"type": "integer", "description": "Screenshot height in pixels (used in headless mode, default 680)."},
            },
        },
    },
    {
        "name": "export_markdown_spec",
        "description": "Generate and save the filled-out KDE Plasma 6 Markdown Theme Specification file (defaults to ~/Documents/<ThemeName>_Theme_Spec.md).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "output_path": {"type": "string", "description": "Optional custom output .md path."}
            },
        },
    },
    {
        "name": "save_project",
        "description": "Save the current theme designer state as a reloadable .json project file.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Destination .json file path."}
            },
            "required": ["path"],
        },
    },
    {
        "name": "load_project",
        "description": "Load a previously saved .json theme project file into the designer.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Source .json file path."}
            },
            "required": ["path"],
        },
    },
]

RESOURCES = [
    {
        "uri": "plasmadesign://current/state.json",
        "name": "PlasmaDesign Current Theme State (JSON)",
        "description": "Live JSON state of the theme currently open in PlasmaDesign.",
        "mimeType": "application/json",
    },
    {
        "uri": "plasmadesign://current/spec.md",
        "name": "PlasmaDesign Current Theme Specification (Markdown)",
        "description": "Live generated Markdown specification template ready for building the KDE Plasma 6 theme.",
        "mimeType": "text/markdown",
    },
]


def call_tool(name: str, args: Dict[str, Any]) -> Tuple[bool, Any]:
    if name == "get_theme_state":
        res = dispatch("get_state")
        return (not res.get("ok", False), res)

    if name == "list_presets":
        presets = build_presets()
        out = {
            "presets": [
                {"name": k, "polarity": v.polarity, "description": v.description, "accent_primary": v.accent_primary}
                for k, v in presets.items()
            ]
        }
        return (False, out)

    if name == "apply_preset":
        res = dispatch("apply_preset", {"name": args.get("name", "")})
        return (not res.get("ok", False), res)

    if name == "list_ui_elements":
        return (False, {"elements": ELEMENT_DEFINITIONS})

    if name == "select_ui_element":
        res = dispatch("select_element", {"element": args.get("element", "")})
        return (not res.get("ok", False), res)

    if name == "update_theme":
        res = dispatch("update_theme", {"updates": args.get("updates", {})})
        return (not res.get("ok", False), res)

    if name == "set_concentric_radii":
        res = dispatch("set_concentric_radii", {"base_radius": args.get("base_radius", 10)})
        return (not res.get("ok", False), res)

    if name == "set_wallpaper_backdrop":
        res = dispatch("set_wallpaper", {"wallpaper": args.get("wallpaper", "Dark Nebula")})
        return (not res.get("ok", False), res)

    if name == "check_contrast":
        st = dispatch("get_state")
        if not st.get("ok"):
            return (True, st)
        spec = ThemeSpec.from_dict(st["spec"])
        report = compute_contrast_report(spec)
        failing = [r for r in report if not r["passes_aa"]]
        return (False, {
            "gui_connected": st.get("gui_connected", False),
            "all_pass_wcag_aa": len(failing) == 0,
            "failing_pairs": failing,
            "report": report,
        })

    if name == "capture_preview_screenshot":
        res = dispatch("capture_screenshot", {
            "output_path": args.get("output_path"),
            "show_overlays": args.get("show_overlays", False),
            "width": args.get("width", 960),
            "height": args.get("height", 680),
        })
        return (not res.get("ok", False), res)

    if name == "export_markdown_spec":
        res = dispatch("export_markdown", {"output_path": args.get("output_path")})
        return (not res.get("ok", False), res)

    if name == "save_project":
        res = dispatch("save_project", {"path": args.get("path", "")})
        return (not res.get("ok", False), res)

    if name == "load_project":
        res = dispatch("load_project", {"path": args.get("path", "")})
        return (not res.get("ok", False), res)

    return (True, {"error": f"Unknown tool '{name}'"})


def read_resource(uri: str) -> Dict[str, Any]:
    st = dispatch("get_state")
    spec = ThemeSpec.from_dict(st.get("spec", {}))
    if uri == "plasmadesign://current/state.json":
        return {
            "contents": [{
                "uri": uri,
                "mimeType": "application/json",
                "text": json.dumps(st, indent=2),
            }]
        }
    if uri == "plasmadesign://current/spec.md":
        return {
            "contents": [{
                "uri": uri,
                "mimeType": "text/markdown",
                "text": export_markdown(spec),
            }]
        }
    raise KeyError(f"Unknown resource URI: {uri}")


def handle_rpc(msg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    method = msg.get("method")
    req_id = msg.get("id")
    params = msg.get("params") or {}

    # Notifications (no id) require no response
    if req_id is None:
        return None

    try:
        if method == "initialize":
            client_ver = params.get("protocolVersion", PROTOCOL_VERSION)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": client_ver,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"subscribe": False, "listChanged": False},
                    },
                    "serverInfo": SERVER_INFO,
                },
            }

        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}

        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}

        if method == "tools/call":
            tool_name = params.get("name", "")
            tool_args = params.get("arguments") or {}
            is_err, payload = call_tool(tool_name, tool_args)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "isError": is_err,
                    "content": [{"type": "text", "text": json.dumps(payload, indent=2)}],
                },
            }

        if method == "resources/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"resources": RESOURCES}}

        if method == "resources/read":
            uri = params.get("uri", "")
            res = read_resource(uri)
            return {"jsonrpc": "2.0", "id": req_id, "result": res}

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }
    except Exception as exc:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32603, "message": str(exc)},
        }


def run_stdio_loop():
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as exc:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}}
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
            continue

        resp = handle_rpc(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    run_stdio_loop()
