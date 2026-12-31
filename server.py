"""
Flask + Flask-SocketIO server module — Layer 2 of the dependency DAG.

Serves static/index.html and handles WebSocket events from the phone
browser. Routes validated commands to keyboard.execute().

WebSocket protocol: docs/ws_protocol.md
"""

from __future__ import annotations

import ipaddress
import socket
import threading
import time
from typing import Callable, Optional

from flask import Flask, jsonify, request, send_from_directory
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

# Common mobile/OS hotspot IPv4 subnets for prioritizing Hotspot mode.
_HOTSPOT_PREFIXES: tuple[str, ...] = (
    "192.168.43.",   # Android hotspot (classic)
    "192.168.137.",  # Windows Mobile Hotspot
    "172.20.10.",    # iOS Personal Hotspot
    "10.42.0.",      # Linux NetworkManager hotspot
)
_VIRTUAL_IFACE_PREFIXES: tuple[str, ...] = (
    "lo", "docker", "br-", "veth", "vethernet", "virbr", "vmnet", "vmware",
    "vboxnet", "virtualbox", "hyper-v", "tailscale", "tun", "tap", "wg",
)

# Module-level config set by start_server()
_config: Optional[Config] = None
# Callback injected by main.py / gui.py — executes the requested OS keyboard action
_keyboard_callback: Optional[Callable[[str], None]] = None
# Optional callback notified with active Socket.IO client count changes
_on_clients_change: Optional[Callable[[int], None]] = None
# Connected Socket.IO session IDs
_connected_sids: set[str] = set()
# Active Werkzeug WSGI server instance for graceful stop/restart from GUI
_server_lock = threading.Lock()
_active_server = None
_stop_requested = threading.Event()
# Best-effort slide counter — updated on every navigation command.
# Exposed in every ack payload so the phone UI can display the current slide.
_slide_counter: int = 1
# Mouse buttons currently held down per Socket.IO session ID (for drag/select).
# Released automatically on disconnect so a dropped client never leaves a button stuck.
_held_buttons: dict[str, set[str]] = {}


def is_hotspot_candidate(iface: str, ip: str) -> bool:
    """Return True if an interface name or IPv4 address looks like a hotspot."""
    name = iface.lower()
    if name.startswith(("ap", "softap", "hotspot")) or "wi-fi direct" in name or "local area connection*" in name:
        return True
    return ip.startswith(_HOTSPOT_PREFIXES)


def _is_virtual_iface(iface: str) -> bool:
    return iface.lower().startswith(_VIRTUAL_IFACE_PREFIXES)


def _udp_probe_ip() -> Optional[str]:
    """Return the outbound LAN IPv4 selected by the OS routing table, or None."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except OSError:
        return None
    return None


def list_local_ips(include_virtual: bool = False) -> list[tuple[str, str]]:
    """
    Return active non-loopback IPv4 addresses as `(interface, ip)` tuples.

    Works offline (e.g. mobile hotspot with mobile data off) by enumerating
    interfaces via `psutil` when available, with stdlib socket fallbacks.
    """
    found: dict[str, str] = {}
    items: list[tuple[str, str]] = []

    try:
        import psutil  # type: ignore

        stats = {}
        try:
            stats = psutil.net_if_stats()
        except Exception:
            stats = {}

        for iface, addrs in psutil.net_if_addrs().items():
            st = stats.get(iface)
            if st is not None and not st.isup:
                continue
            if not include_virtual and _is_virtual_iface(iface):
                continue
            for addr in addrs:
                if addr.family != socket.AF_INET:
                    continue
                ip = addr.address
                try:
                    parsed = ipaddress.IPv4Address(ip)
                except ValueError:
                    continue
                if parsed.is_loopback or parsed.is_link_local or parsed.is_unspecified:
                    continue
                if ip not in found:
                    found[ip] = iface
                    items.append((iface, ip))
    except ImportError:
        pass
    except Exception:
        pass

    # Fallback via UDP routing probe (fast, zero packets sent).
    probe_ip = _udp_probe_ip()
    if probe_ip and probe_ip not in found:
        found[probe_ip] = "default"
        items.append(("default", probe_ip))

    # Additional stdlib hostname lookup fallback when psutil is missing.
    if not items:
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
                ip = info[4][0]
                parsed = ipaddress.IPv4Address(ip)
                if parsed.is_loopback or parsed.is_link_local or parsed.is_unspecified:
                    continue
                if ip not in found:
                    found[ip] = "lan"
                    items.append(("lan", ip))
        except (OSError, ValueError):
            pass

    def _sort_key(pair: tuple[str, str]) -> tuple[int, int, str, str]:
        iface, ip = pair
        name = iface.lower()
        is_hs = 0 if is_hotspot_candidate(iface, ip) else 1
        is_wifi = 0 if name.startswith(("wl", "wi-fi", "wifi", "airport")) else 1
        is_probe = 0 if (probe_ip and ip == probe_ip) else 1
        return (is_probe, is_hs, is_wifi, name)

    items.sort(key=_sort_key)
    return items


def get_local_ip(prefer_hotspot: bool = False) -> str:
    """
    Return the machine's best LAN/Hotspot IPv4 address (falls back to 127.0.0.1).

    Unlike a bare UDP `8.8.8.8` probe, this also works when connected to an
    offline mobile hotspot without internet/default gateway.
    """
    candidates = list_local_ips()
    if prefer_hotspot:
        for iface, ip in candidates:
            if is_hotspot_candidate(iface, ip):
                return ip

    probe_ip = _udp_probe_ip()
    if probe_ip:
        return probe_ip

    if candidates:
        return candidates[0][1]
    return "127.0.0.1"


def get_server_info() -> dict:
    """Return metadata about the active connection mode for the phone UI."""
    cfg = _config
    mode = cfg.mode if cfg else "wifi"
    port = cfg.port if cfg else 5000
    if mode == "usb":
        ip = "127.0.0.1"
    elif cfg and cfg.host_ip:
        ip = cfg.host_ip
    else:
        ip = get_local_ip(prefer_hotspot=(mode == "hotspot"))
    return {
        "mode": mode,
        "port": port,
        "ip": ip,
        "url": f"http://{ip}:{port}",
        "usb_url": f"http://127.0.0.1:{port}",
        "clients": len(_connected_sids),
    }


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


@app.route("/api/info")
def api_info():
    return jsonify(get_server_info())


# ── WebSocket event handlers ──────────────────────────────────────────────────

def _notify_clients() -> None:
    cb = _on_clients_change
    if cb is not None:
        try:
            cb(len(_connected_sids))
        except Exception:
            pass


@socketio.on("connect")
def handle_connect():
    sid = request.sid
    _connected_sids.add(sid)
    _notify_clients()
    print(f"  [WS] client connected    sid={sid}")
    emit("laser_state", {"enabled": laser.is_enabled()})
    emit("server_info", get_server_info())


@socketio.on("disconnect")
def handle_disconnect():
    sid = request.sid
    _connected_sids.discard(sid)
    held = _held_buttons.pop(sid, None)
    if held:
        for button in held:
            keyboard.mouse_button_up(button)
    _notify_clients()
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

def stop_server() -> None:
    """Stop the currently running Werkzeug server (safe to call from another thread)."""
    global _active_server
    _stop_requested.set()
    with _server_lock:
        srv = _active_server
        _active_server = None
    if srv is not None:
        try:
            srv.shutdown()
        except Exception:
            pass
        try:
            srv.server_close()
        except Exception:
            pass


def start_server(
    cfg: Config,
    keyboard_callback: Optional[Callable[[str], None]] = None,
    on_clients_change: Optional[Callable[[int], None]] = None,
    on_ready: Optional[Callable[[dict], None]] = None,
) -> None:
    """
    Initialise module state and start the Flask-SocketIO server.
    Binds to 0.0.0.0 for wifi/hotspot or 127.0.0.1 for usb.
    Blocks until stopped via Ctrl+C or `stop_server()`.
    """
    global _config, _keyboard_callback, _on_clients_change, _slide_counter, _active_server
    _stop_requested.clear()
    _config = cfg
    _keyboard_callback = keyboard_callback
    _on_clients_change = on_clients_change
    _slide_counter = 1
    _connected_sids.clear()
    _held_buttons.clear()

    bind_host = "127.0.0.1" if cfg.usb else "0.0.0.0"
    info = get_server_info()
    if cfg.usb:
        print("  [SERVER] mode: USB (adb reverse)")
    else:
        label = "Hotspot" if cfg.mode == "hotspot" else "Wi-Fi LAN"
        print(f"  [SERVER] mode: {label} ({info['ip']})")
    print(f"  [SERVER] listening on {bind_host}:{cfg.port}")
    keyboard.warmup()

    if _stop_requested.is_set():
        return

    from werkzeug.serving import make_server

    srv = make_server(bind_host, cfg.port, app, threaded=True)
    with _server_lock:
        if _stop_requested.is_set():
            try:
                srv.server_close()
            except Exception:
                pass
            return
        _active_server = srv
    if on_ready is not None:
        try:
            on_ready(info)
        except Exception:
            pass
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        with _server_lock:
            if _active_server is srv:
                _active_server = None
        try:
            srv.server_close()
        except Exception:
            pass
        _connected_sids.clear()
        _notify_clients()
