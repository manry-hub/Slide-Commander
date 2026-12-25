"""
Click-through laser pointer overlay module — Layer 1 of the dependency DAG.

Renders a vivid red laser dot with a smooth tapering trail (like Google Slides /
Canva) that follows the OS cursor across all applications (PowerPoint, Google
Slides, PDF viewers, browsers, desktop).
Uses only Python stdlib (`tkinter` + `ctypes` on Windows) — zero extra deps.
"""

from __future__ import annotations

import atexit
import shutil
import subprocess
import sys
import threading
import time
from typing import Optional

_GNOME_DBUS_DEST = "org.gnome.Shell"
_GNOME_DBUS_PATH = "/org/slidecommander/Laser"
_GNOME_DBUS_IFACE = "org.slidecommander.Laser"
_GNOME_EXT_UUID = "slidecommander-laser@slidecommander"
_gnome_warned = False

_BG_KEY = "#010101"
_POLL_MS = 16             # ~60 Hz
_TRAIL_MAX_AGE_S = 0.38   # how long the laser tail lingers
_HEAD_RADIUS = 7          # head dot radius in px
_MAX_STROKE_W = 12.0      # thickest segment right behind the head
_MIN_STROKE_W = 1.5       # thinnest segment at the tail tip

# Win32 window style / SetWindowPos / GetSystemMetrics constants
_GWL_EXSTYLE = -20
_WS_EX_LAYERED = 0x00080000
_WS_EX_TRANSPARENT = 0x00000020
_WS_EX_TOPMOST = 0x00000008
_WS_EX_TOOLWINDOW = 0x00000080
_WS_EX_NOACTIVATE = 0x08000000

_HWND_TOPMOST = -1
_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_NOACTIVATE = 0x0010
_SWP_SHOWWINDOW = 0x0040
_SWP_HIDEWINDOW = 0x0080

_SM_XVIRTUALSCREEN = 76
_SM_YVIRTUALSCREEN = 77
_SM_CXVIRTUALSCREEN = 78
_SM_CYVIRTUALSCREEN = 79

_lock = threading.Lock()
_enabled = False
_stop_event = threading.Event()
_thread: Optional[threading.Thread] = None
_ready_event = threading.Event()
_available = True


def _win32_user32():
    """Return user32 with explicit 64-bit-safe argtypes for window calls."""
    import ctypes
    import ctypes.wintypes as wt

    user32 = ctypes.windll.user32
    user32.GetWindowLongW.argtypes = [wt.HWND, wt.INT]
    user32.GetWindowLongW.restype = ctypes.c_long
    user32.SetWindowLongW.argtypes = [wt.HWND, wt.INT, ctypes.c_long]
    user32.SetWindowLongW.restype = ctypes.c_long
    user32.SetWindowPos.argtypes = [
        wt.HWND, wt.HWND, wt.INT, wt.INT, wt.INT, wt.INT, wt.UINT
    ]
    user32.SetWindowPos.restype = wt.BOOL
    return user32


def _get_cursor_pos_win() -> tuple[int, int]:
    import ctypes
    import ctypes.wintypes as wt

    pt = wt.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def _get_virtual_screen_win() -> tuple[int, int, int, int]:
    """Return (left, top, width, height) covering all monitors."""
    import ctypes

    user32 = ctypes.windll.user32
    x = user32.GetSystemMetrics(_SM_XVIRTUALSCREEN)
    y = user32.GetSystemMetrics(_SM_YVIRTUALSCREEN)
    w = user32.GetSystemMetrics(_SM_CXVIRTUALSCREEN)
    h = user32.GetSystemMetrics(_SM_CYVIRTUALSCREEN)
    if w <= 0 or h <= 0:
        w = user32.GetSystemMetrics(0)
        h = user32.GetSystemMetrics(1)
        x = 0
        y = 0
    return x, y, w, h


def _apply_win32_styles(hwnd: int) -> None:
    import ctypes.wintypes as wt

    user32 = _win32_user32()
    ex_style = user32.GetWindowLongW(hwnd, _GWL_EXSTYLE)
    new_style = (
        ex_style
        | _WS_EX_LAYERED
        | _WS_EX_TRANSPARENT
        | _WS_EX_TOPMOST
        | _WS_EX_TOOLWINDOW
        | _WS_EX_NOACTIVATE
    )
    user32.SetWindowLongW(hwnd, _GWL_EXSTYLE, new_style)
    user32.SetWindowPos(
        hwnd, wt.HWND(_HWND_TOPMOST), 0, 0, 0, 0,
        _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOACTIVATE,
    )


def _trail_color(t: float) -> str:
    """Interpolate from soft pink-red at tail (t=0) to vivid red at head (t=1)."""
    t = max(0.0, min(1.0, t))
    r = 255
    g = int(145 * (1.0 - t) + 12 * t)
    b = int(155 * (1.0 - t) + 28 * t)
    return f"#{r:02X}{g:02X}{b:02X}"


def _overlay_worker() -> None:
    global _available
    try:
        import tkinter as tk

        root = tk.Tk()
    except Exception as exc:
        _available = False
        _ready_event.set()
        print(f"  [LASER][WARN] Overlay unavailable ({type(exc).__name__}: {exc})")
        return

    is_win = sys.platform == "win32"
    if is_win:
        scr_x, scr_y, scr_w, scr_h = _get_virtual_screen_win()
    else:
        scr_x, scr_y = 0, 0
        scr_w = root.winfo_screenwidth()
        scr_h = root.winfo_screenheight()

    root.overrideredirect(True)
    root.attributes("-topmost", True)
    root.configure(bg=_BG_KEY)
    root.geometry(f"{scr_w}x{scr_h}+{scr_x}+{scr_y}")

    if is_win:
        try:
            root.wm_attributes("-transparentcolor", _BG_KEY)
        except Exception:
            pass
    else:
        try:
            root.wm_attributes("-alpha", 0.9)
        except Exception:
            pass

    canvas = tk.Canvas(
        root,
        width=scr_w,
        height=scr_h,
        bg=_BG_KEY,
        highlightthickness=0,
        bd=0,
    )
    canvas.pack(fill="both", expand=True)

    root.update_idletasks()
    hwnd = 0
    user32 = None
    if is_win:
        try:
            user32 = _win32_user32()
            hwnd = int(root.wm_frame(), 16)
            _apply_win32_styles(hwnd)
        except Exception as exc:
            print(f"  [LASER][WARN] Win32 click-through setup failed ({exc})")
            hwnd = 0
            user32 = None

    visible = False
    trail: list[tuple[int, int, float]] = []
    root.withdraw()
    _ready_event.set()

    def _draw_trail(cx: int, cy: int, now: float) -> None:
        canvas.delete("all")
        cutoff = now - _TRAIL_MAX_AGE_S
        while trail and trail[0][2] < cutoff:
            trail.pop(0)

        if len(trail) >= 2:
            for i in range(1, len(trail)):
                x0, y0, _ = trail[i - 1]
                x1, y1, ts1 = trail[i]
                age = now - ts1
                life = max(0.0, 1.0 - age / _TRAIL_MAX_AGE_S)
                width = _MIN_STROKE_W + (_MAX_STROKE_W - _MIN_STROKE_W) * life
                color = _trail_color(life)
                canvas.create_line(
                    x0 - scr_x, y0 - scr_y,
                    x1 - scr_x, y1 - scr_y,
                    fill=color,
                    width=width,
                    capstyle="round",
                    joinstyle="round",
                )

        # Vivid red head dot at the cursor tip
        lx = cx - scr_x
        ly = cy - scr_y
        canvas.create_oval(
            lx - _HEAD_RADIUS, ly - _HEAD_RADIUS,
            lx + _HEAD_RADIUS, ly + _HEAD_RADIUS,
            fill="#FF0015",
            outline="#CC0010",
            width=1,
        )

    def _tick() -> None:
        nonlocal visible
        if _stop_event.is_set():
            try:
                root.destroy()
            except Exception:
                pass
            return

        if _enabled:
            now = time.monotonic()
            if is_win and hwnd and user32 is not None:
                import ctypes.wintypes as wt

                cx, cy = _get_cursor_pos_win()
                if not visible:
                    user32.SetWindowPos(
                        hwnd, wt.HWND(_HWND_TOPMOST),
                        scr_x, scr_y, scr_w, scr_h,
                        _SWP_NOACTIVATE | _SWP_SHOWWINDOW,
                    )
                    visible = True
            else:
                cx, cy = root.winfo_pointerxy()
                if not visible:
                    root.deiconify()
                    root.attributes("-topmost", True)
                    visible = True

            if not trail or (trail[-1][0] != cx or trail[-1][1] != cy):
                trail.append((cx, cy, now))
            _draw_trail(cx, cy, now)
        elif visible:
            trail.clear()
            canvas.delete("all")
            if is_win and hwnd and user32 is not None:
                import ctypes.wintypes as wt

                user32.SetWindowPos(
                    hwnd, wt.HWND(_HWND_TOPMOST), 0, 0, 0, 0,
                    _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOACTIVATE | _SWP_HIDEWINDOW,
                )
            else:
                root.withdraw()
            visible = False

        root.after(_POLL_MS, _tick)

    root.after(_POLL_MS, _tick)
    try:
        root.mainloop()
    except Exception:
        pass


def _gnome_laser_call(method: str, arg: Optional[str] = None) -> Optional[bool]:
    """Call the SlideCommander GNOME Shell extension over session D-Bus via gdbus."""
    global _gnome_warned
    gdbus = shutil.which("gdbus")
    if not gdbus:
        if not _gnome_warned:
            _gnome_warned = True
            print("  [LASER][WARN] 'gdbus' not found; laser overlay unavailable on Linux.")
        return None

    cmd = [
        gdbus, "call", "--session",
        "--dest", _GNOME_DBUS_DEST,
        "--object-path", _GNOME_DBUS_PATH,
        "--method", f"{_GNOME_DBUS_IFACE}.{method}",
    ]
    if arg is not None:
        cmd.append(arg)

    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=2.0)
    except Exception as exc:
        if not _gnome_warned:
            _gnome_warned = True
            print(f"  [LASER][WARN] D-Bus call failed ({type(exc).__name__}: {exc})")
        return None

    if res.returncode != 0:
        if not _gnome_warned:
            _gnome_warned = True
            print(
                f"  [LASER][WARN] GNOME extension '{_GNOME_EXT_UUID}' is not active. "
                "Run ./install_debian_shortcuts.sh and log out/in once, then enable it."
            )
        return None

    out = res.stdout.strip().lower()
    if "true" in out:
        return True
    if "false" in out:
        return False
    return None


def _ensure_thread() -> bool:
    global _thread, _available
    if sys.platform != "win32":
        return False
    with _lock:
        if _thread is not None and _thread.is_alive():
            return _available
        if not _available:
            return False
        _stop_event.clear()
        _ready_event.clear()
        _thread = threading.Thread(target=_overlay_worker, daemon=True, name="laser-overlay")
        _thread.start()
    _ready_event.wait(timeout=2.0)
    return _available


def is_enabled() -> bool:
    """Return whether the laser pointer overlay is currently active."""
    return _enabled


def set_enabled(enabled: bool) -> bool:
    """Enable or disable the laser pointer overlay and return the resulting state."""
    global _enabled
    target = bool(enabled)
    if sys.platform == "linux":
        result = _gnome_laser_call("SetEnabled", "true" if target else "false")
        if result is None:
            _enabled = False
            return False
        _enabled = result
        return _enabled
    if target and not _ensure_thread():
        _enabled = False
        return False
    _enabled = target
    return _enabled


def toggle() -> bool:
    """Toggle the laser pointer overlay and return the new state."""
    return set_enabled(not _enabled)


def stop() -> None:
    """Hide and terminate the overlay thread cleanly."""
    global _enabled
    was_enabled = _enabled
    _enabled = False
    if sys.platform == "linux" and was_enabled:
        _gnome_laser_call("SetEnabled", "false")
    _stop_event.set()


atexit.register(stop)
