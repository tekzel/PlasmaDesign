"""
Local Unix domain socket IPC bridge between the MCP server (stdio)
and the live running Qt GUI (QLocalServer).

- Private to the current user (0o600 permissions, no TCP ports opened)
- Shared state file (~/.cache/plasma-theme-designer-state.json) keeps
  headless MCP sessions and GUI sessions seamlessly synchronized.
"""

from __future__ import annotations

import json
import os
import socket
from typing import Any, Callable, Dict, Optional

CACHE_DIR = os.path.expanduser("~/.cache")
STATE_FILE = os.path.join(CACHE_DIR, "plasmadesign-state.json")
PREFS_FILE = os.path.join(CACHE_DIR, "plasmadesign-prefs.json")

DEFAULT_PREFS: Dict[str, Any] = {
    "auto_generate_wallpaper": True,
    "auto_wallpaper_style": "Fractured Glass",
    "auto_generate_menu_icon": True,
    "auto_menu_icon_style": "Faceted Prism",
    "auto_generate_on_preset": False,
}


def load_user_prefs() -> Dict[str, Any]:
    prefs = dict(DEFAULT_PREFS)
    if os.path.isfile(PREFS_FILE):
        try:
            with open(PREFS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                prefs.update(data)
        except Exception:
            pass
    return prefs


def save_user_prefs(prefs: Dict[str, Any]) -> None:
    os.makedirs(CACHE_DIR, exist_ok=True)
    merged = dict(DEFAULT_PREFS)
    merged.update(prefs or {})
    tmp = PREFS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(merged, f, indent=2)
    os.replace(tmp, PREFS_FILE)


def get_socket_path() -> str:
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR")
    if runtime_dir and os.path.isdir(runtime_dir) and os.access(runtime_dir, os.W_OK):
        return os.path.join(runtime_dir, "plasmadesign.sock")
    os.makedirs(CACHE_DIR, exist_ok=True)
    return os.path.join(CACHE_DIR, "plasmadesign.sock")


def save_shared_state(
    spec_dict: dict,
    selected_element: str = "button",
    wallpaper: str = "Dark Nebula",
    custom_wallpaper_path: str = "",
) -> None:
    os.makedirs(CACHE_DIR, exist_ok=True)
    payload = {
        "spec": spec_dict,
        "selected_element": selected_element,
        "wallpaper": wallpaper,
        "custom_wallpaper_path": custom_wallpaper_path,
    }
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    os.replace(tmp, STATE_FILE)


def load_shared_state() -> Optional[dict]:
    if not os.path.isfile(STATE_FILE):
        return None
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def send_ipc_command(action: str, params: Optional[Dict[str, Any]] = None, timeout: float = 5.0) -> Optional[Dict[str, Any]]:
    """
    Send a JSON command to the live GUI over the local Unix socket.
    Returns parsed JSON response dict, or None if the GUI is not running.
    """
    sock_path = get_socket_path()
    if not os.path.exists(sock_path):
        return None

    req = json.dumps({"action": action, "params": params or {}}) + "\n"
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect(sock_path)
        sock.sendall(req.encode("utf-8"))
        chunks = []
        while True:
            data = sock.recv(65536)
            if not data:
                break
            chunks.append(data)
            if b"\n" in data:
                break
        raw = b"".join(chunks).decode("utf-8", errors="replace").strip()
        if not raw:
            return None
        return json.loads(raw.splitlines()[0])
    except (FileNotFoundError, ConnectionRefusedError, TimeoutError, OSError):
        return None
    finally:
        sock.close()


def create_gui_ipc_server(handler: Callable[[str, Dict[str, Any]], Dict[str, Any]], parent=None):
    """
    Creates and starts a Qt QLocalServer listening on the user-private Unix socket.
    `handler(action, params) -> response_dict` is invoked on the Qt main thread.
    """
    from qt_compat import QtCore, QtNetwork

    class GuiIpcServer(QtCore.QObject):
        def __init__(self, cb, qparent=None):
            super().__init__(qparent)
            self._handler = cb
            self.sock_path = get_socket_path()
            self.server = QtNetwork.QLocalServer(self)
            self.server.setSocketOptions(QtNetwork.QLocalServer.UserAccessOption)
            self._active = False

        def start(self) -> bool:
            # Remove stale socket if no live server responds
            if os.path.exists(self.sock_path):
                probe = send_ipc_command("ping", timeout=0.3)
                if probe is None:
                    try:
                        os.unlink(self.sock_path)
                    except OSError:
                        pass
                else:
                    # Another GUI instance already owns the socket
                    return False

            QtNetwork.QLocalServer.removeServer(self.sock_path)
            ok = self.server.listen(self.sock_path)
            if ok:
                try:
                    os.chmod(self.sock_path, 0o600)
                except OSError:
                    pass
                self.server.newConnection.connect(self._on_new_connection)
                self._active = True
            return ok

        def stop(self):
            if self._active:
                self.server.close()
                try:
                    if os.path.exists(self.sock_path):
                        os.unlink(self.sock_path)
                except OSError:
                    pass
                self._active = False

        def _on_new_connection(self):
            while self.server.hasPendingConnections():
                client = self.server.nextPendingConnection()
                buf = bytearray()

                def on_ready_read(c=client, b=buf):
                    b.extend(bytes(c.readAll()))
                    if b"\n" not in b:
                        return
                    line = bytes(b).split(b"\n", 1)[0].decode("utf-8", errors="replace")
                    try:
                        req = json.loads(line)
                        action = req.get("action", "")
                        params = req.get("params", {}) or {}
                        if action == "ping":
                            resp = {"ok": True, "gui_connected": True}
                        else:
                            resp = self._handler(action, params)
                    except Exception as exc:
                        resp = {"ok": False, "error": str(exc)}
                    out = (json.dumps(resp) + "\n").encode("utf-8")
                    c.write(out)
                    c.flush()
                    c.disconnectFromServer()

                client.readyRead.connect(on_ready_read)
                client.disconnected.connect(client.deleteLater)

    srv = GuiIpcServer(handler, parent)
    srv.start()
    return srv
