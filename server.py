"""
Flask + Flask-SocketIO server module — Layer 2 of the dependency DAG.

Serves static/index.html and handles WebSocket events from the phone
browser. Routes validated commands to keyboard.execute().

WebSocket protocol: docs/ws_protocol.md
"""

from __future__ import annotations

import socket
import time
from typing import Callable, Optional

from flask import Flask, request, send_from_directory
from flask_socketio import SocketIO, emit

import keyboard
import laser
from config import Config

app = Flask(__name__, static_folder="static")
app.config["SECRET_KEY"] = "slidecommander-dev"
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")

ALLOWED_ACTIONS: frozenset[str] = frozenset({
    "next", "back", "first", "last", "pause",
    "open", "open_ctrl_f5", "open_canva", "close", "super", "alt_tab",
})

# Module-level config set by start_server() before socketio.run()
_config: Optional[Config] = None
# Callback injected by main.py — executes the requested OS keyboard action
_keyboard_callback: Optional[Callable[[str], None]] = None
# Best-effort slide counter — updated on every navigation command.
# Exposed in every ack payload so the phone UI can display the current slide.
_slide_counter: int = 1
# Mouse buttons currently held down per Socket.IO session ID (for drag/select).
# Released automatically on disconnect so a dropped client never leaves a button stuck.
_held_buttons: dict[str, set[str]] = {}


def get_local_ip() -> str:
    """
    Return the machine's LAN IP address (never 127.0.0.1).

    Uses a UDP connect trick from Algorithm 10.3 in SlideCommander_Project_Plan.md:
    connecting a datagram socket to an external address forces the OS to select
    the correct outbound interface — no packet is actually sent.
    Falls back to 127.0.0.1 if no network is available.
    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def _now_ms() -> int:
    return int(time.time() * 1000)


def _update_slide_counter(action: str) -> Optional[int]:
    """Update the slide counter and return the new value.

    Returns None for 'last' (total slide count unknown) so the client
    can leave the display unchanged rather than show a wrong number.
    """
    global _slide_counter
    if action == "next":
        _slide_counter += 1
    elif action == "back":
        _slide_counter = max(1, _slide_counter - 1)
    elif action == "first":
        _slide_counter = 1
    elif action.startswith("goto:") and action[5:].isdigit():
        _slide_counter = int(action[5:])
    elif action == "last":
        return None  # total unknown — client keeps previous display
    return _slide_counter


# ── HTTP routes ───────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


# ── WebSocket event handlers ──────────────────────────────────────────────────

@socketio.on("connect")
def handle_connect():
    print(f"  [WS] client connected    sid={request.sid}")
    emit("laser_state", {"enabled": laser.is_enabled()})


@socketio.on("disconnect")
def handle_disconnect():
    sid = request.sid
    held = _held_buttons.pop(sid, None)
    if held:
        for button in held:
            keyboard.mouse_button_up(button)
    print(f"  [WS] client disconnected sid={sid}")


@socketio.on("command")
def handle_command(data: dict):
    """
    Client → Server.  Schema: docs/ws_protocol.md §1.
    Validates action, calls keyboard callback, emits ack.
    """
    action: str = data.get("action", "")
    source: str = data.get("source", "button")
    client_ts = data.get("ts")

    if action not in ALLOWED_ACTIONS:
        emit("error", {
            "code":    "unknown_action",
            "message": f"Unknown action {action!r}. Allowed: {', '.join(sorted(ALLOWED_ACTIONS))}.",
            "ts":      _now_ms(),
            "action":  action,
        })
        return

    if _keyboard_callback:
        _keyboard_callback(action)

    server_ts = _now_ms()
    ack_payload: dict = {"action": action, "source": source, "ts": server_ts}
    if client_ts is not None:
        ack_payload["latency_ms"] = server_ts - int(client_ts)
    slide = _update_slide_counter(action)
    if slide is not None:
        ack_payload["slide"] = slide

    emit("ack", ack_payload)
    print(f"  [CMD] {action:<6s}  source={source}  ts={server_ts}")


@socketio.on("mouse_move")
def handle_mouse_move(data: dict):
    """Relative cursor movement from phone touchpad (no ack/log for low latency)."""
    try:
        dx = max(-500, min(500, int(round(float(data.get("dx", 0))))))
        dy = max(-500, min(500, int(round(float(data.get("dy", 0))))))
    except (TypeError, ValueError):
        return
    if dx or dy:
        keyboard.move_mouse(dx, dy)


@socketio.on("mouse_click")
def handle_mouse_click(data: dict):
    """Left/right mouse click from phone touchpad."""
    button = data.get("button", "left")
    if button in ("left", "right"):
        keyboard.click_mouse(button)


@socketio.on("mouse_down")
def handle_mouse_down(data: dict):
    """Press and hold left/right mouse button (e.g. SELECT/DRAG toggle)."""
    button = data.get("button", "left")
    if button in ("left", "right"):
        _held_buttons.setdefault(request.sid, set()).add(button)
        keyboard.mouse_button_down(button)


@socketio.on("mouse_up")
def handle_mouse_up(data: dict):
    """Release left/right mouse button (e.g. end SELECT/DRAG toggle)."""
    button = data.get("button", "left")
    if button in ("left", "right"):
        held = _held_buttons.get(request.sid)
        if held is not None:
            held.discard(button)
            if not held:
                _held_buttons.pop(request.sid, None)
        keyboard.mouse_button_up(button)


@socketio.on("mouse_scroll")
def handle_mouse_scroll(data: dict):
    """Vertical wheel scroll from phone touchpad."""
    try:
        dy = max(-20, min(20, int(round(float(data.get("dy", 0))))))
    except (TypeError, ValueError):
        return
    if dy:
        keyboard.scroll_mouse(dy)


@socketio.on("mouse_zoom")
def handle_mouse_zoom(data: dict):
    """Ctrl+wheel zoom from two-finger pinch gesture on phone touchpad."""
    try:
        dy = max(-10, min(10, int(round(float(data.get("dy", 0))))))
    except (TypeError, ValueError):
        return
    if dy:
        keyboard.zoom_mouse(dy)


@socketio.on("type_text")
def handle_type_text(data: dict):
    """Type characters sent from the phone's virtual keyboard."""
    text = data.get("text", "")
    if isinstance(text, str) and 0 < len(text) <= 200:
        keyboard.type_text(text)


@socketio.on("key_press")
def handle_key_press(data: dict):
    """Press a special key (backspace, enter, tab, etc.) from phone keyboard."""
    key = data.get("key", "")
    if key in ("backspace", "enter", "tab", "escape", "space", "up", "down", "left", "right"):
        keyboard.press_key(key)


@socketio.on("laser_toggle")
def handle_laser_toggle(data: dict | None = None):
    """Toggle or set the click-through laser pointer overlay on the host."""
    if isinstance(data, dict) and "enabled" in data:
        enabled = laser.set_enabled(bool(data["enabled"]))
    else:
        enabled = laser.toggle()
    socketio.emit("laser_state", {"enabled": enabled})


# ── Public API ────────────────────────────────────────────────────────────────

def start_server(cfg: Config, keyboard_callback: Optional[Callable[[str], None]] = None) -> None:
    """
    Initialise module state and start the Flask-SocketIO server.
    Binds to 0.0.0.0 so LAN clients (phones) can reach it.
    This call blocks until the server is stopped (Ctrl+C).
    """
    global _config, _keyboard_callback, _slide_counter
    _config = cfg
    _keyboard_callback = keyboard_callback
    _slide_counter = 1

    local_ip = get_local_ip()
    print(f"  [SERVER] LAN IP detected: {local_ip}")
    print(f"  [SERVER] listening on 0.0.0.0:{cfg.port}")
    keyboard.warmup()
    socketio.run(
        app,
        host="0.0.0.0",
        port=cfg.port,
        use_reloader=False,
        log_output=False,
        allow_unsafe_werkzeug=True,
    )
