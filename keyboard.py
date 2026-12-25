"""
Keyboard simulation module — Layer 1 of the dependency DAG.

Translates command names into OS key-press events via PyAutoGUI (Windows,
macOS, Linux X11) or Linux evdev UInput (Wayland / headless X-less Linux).
This module has no knowledge of networking or the web layer.
All slide actions from server.py route through here.
"""

from __future__ import annotations

import atexit
import os
import sys
import threading
import time

_pyautogui_lock = threading.Lock()
# Hard cap on Right-arrow presses in edit-mode goto so an out-of-range
# command (e.g. "goto:40" on a 20-slide deck) completes in milliseconds
# rather than pressing Right dozens of extra times.  Presentations rarely
# exceed 500 slides, and Right-arrow stops naturally at the last slide anyway.
_MAX_EDIT_SLIDES = 500

_uinput_device = None
_mouse_uinput_device = None


def _select_backend() -> str:
    """Return 'uinput' on Linux Wayland/no-DISPLAY, otherwise 'pyautogui'."""
    override = os.environ.get("SLIDECOMMANDER_KEYBOARD_BACKEND", "").strip().lower()
    if override in {"uinput", "pyautogui"}:
        return override
    if sys.platform.startswith("linux"):
        session_type = os.environ.get("XDG_SESSION_TYPE", "").strip().lower()
        if session_type == "wayland" or os.environ.get("WAYLAND_DISPLAY") or not os.environ.get("DISPLAY"):
            return "uinput"
    return "pyautogui"


def _close_uinput() -> None:
    global _uinput_device, _mouse_uinput_device
    for dev in (_uinput_device, _mouse_uinput_device):
        if dev is not None:
            try:
                dev.close()
            except Exception:
                pass
    _uinput_device = None
    _mouse_uinput_device = None


atexit.register(_close_uinput)


def _uinput_code_map() -> dict[str, int]:
    from evdev import ecodes

    m: dict[str, int] = {
        "right": ecodes.KEY_RIGHT,
        "left": ecodes.KEY_LEFT,
        "up": ecodes.KEY_UP,
        "down": ecodes.KEY_DOWN,
        "home": ecodes.KEY_HOME,
        "end": ecodes.KEY_END,
        "f5": ecodes.KEY_F5,
        "escape": ecodes.KEY_ESC,
        "enter": ecodes.KEY_ENTER,
        "backspace": ecodes.KEY_BACKSPACE,
        "tab": ecodes.KEY_TAB,
        "space": ecodes.KEY_SPACE,
        "ctrl": ecodes.KEY_LEFTCTRL,
        "alt": ecodes.KEY_LEFTALT,
        "shift": ecodes.KEY_LEFTSHIFT,
        "win": ecodes.KEY_LEFTMETA,
    }
    for ch in "abcdefghijklmnopqrstuvwxyz":
        m[ch] = getattr(ecodes, f"KEY_{ch.upper()}")
    for d in "0123456789":
        m[d] = getattr(ecodes, f"KEY_{d}")
    return m


def _uinput_char_map() -> dict[str, tuple[int, bool]]:
    """Map printable US-ASCII characters to (evdev_keycode, needs_shift)."""
    from evdev import ecodes

    cmap: dict[str, tuple[int, bool]] = {
        " ": (ecodes.KEY_SPACE, False),
        "\n": (ecodes.KEY_ENTER, False),
        "\t": (ecodes.KEY_TAB, False),
        "-": (ecodes.KEY_MINUS, False), "_": (ecodes.KEY_MINUS, True),
        "=": (ecodes.KEY_EQUAL, False), "+": (ecodes.KEY_EQUAL, True),
        "[": (ecodes.KEY_LEFTBRACE, False), "{": (ecodes.KEY_LEFTBRACE, True),
        "]": (ecodes.KEY_RIGHTBRACE, False), "}": (ecodes.KEY_RIGHTBRACE, True),
        "\\": (ecodes.KEY_BACKSLASH, False), "|": (ecodes.KEY_BACKSLASH, True),
        ";": (ecodes.KEY_SEMICOLON, False), ":": (ecodes.KEY_SEMICOLON, True),
        "'": (ecodes.KEY_APOSTROPHE, False), '"': (ecodes.KEY_APOSTROPHE, True),
        "`": (ecodes.KEY_GRAVE, False), "~": (ecodes.KEY_GRAVE, True),
        ",": (ecodes.KEY_COMMA, False), "<": (ecodes.KEY_COMMA, True),
        ".": (ecodes.KEY_DOT, False), ">": (ecodes.KEY_DOT, True),
        "/": (ecodes.KEY_SLASH, False), "?": (ecodes.KEY_SLASH, True),
    }
    shifted_digits = ")!@#$%^&*("
    for i, sym in enumerate(shifted_digits):
        kc = getattr(ecodes, f"KEY_{i}")
        cmap[str(i)] = (kc, False)
        cmap[sym] = (kc, True)
    for ch in "abcdefghijklmnopqrstuvwxyz":
        kc = getattr(ecodes, f"KEY_{ch.upper()}")
        cmap[ch] = (kc, False)
        cmap[ch.upper()] = (kc, True)
    return cmap


def _get_uinput():
    """Lazily create and return a singleton evdev.UInput virtual keyboard."""
    global _uinput_device
    if _uinput_device is not None:
        return _uinput_device

    from evdev import UInput, ecodes

    all_codes = set(_uinput_code_map().values()) | {kc for kc, _ in _uinput_char_map().values()}
    _uinput_device = UInput(
        events={ecodes.EV_KEY: sorted(all_codes)},
        name="SlideCommander Virtual Keyboard",
    )
    # Give udev/libinput a brief moment to register the new virtual keyboard
    time.sleep(0.2)
    return _uinput_device


def _uinput_press(key_name: str) -> None:
    """Emit a single key press + release via Linux /dev/uinput."""
    from evdev import ecodes

    code = _uinput_code_map()[key_name]
    ui = _get_uinput()
    ui.write(ecodes.EV_KEY, code, 1)
    ui.syn()
    time.sleep(0.01)
    ui.write(ecodes.EV_KEY, code, 0)
    ui.syn()


def _uinput_hotkey(*key_names: str) -> None:
    """Emit a modifier+key chord (e.g. ctrl+f5, ctrl+alt+p) via Linux /dev/uinput."""
    from evdev import ecodes

    codes = [_uinput_code_map()[k] for k in key_names]
    ui = _get_uinput()
    for code in codes:
        ui.write(ecodes.EV_KEY, code, 1)
        ui.syn()
        time.sleep(0.01)
    for code in reversed(codes):
        ui.write(ecodes.EV_KEY, code, 0)
        ui.syn()
        time.sleep(0.01)


def _is_presentation_mode() -> bool:
    """Return True when the foreground window is fullscreen (presentation heuristic).

    Uses Windows ctypes with a 1-px tolerance to handle taskbar-less fullscreen.
    Falls back to False on non-Windows platforms or if detection raises.
    """
    try:
        import ctypes
        import ctypes.wintypes
        user32 = ctypes.windll.user32          # AttributeError on non-Windows — caught below
        hwnd = user32.GetForegroundWindow()
        rect = ctypes.wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        sw = user32.GetSystemMetrics(0)        # SM_CXSCREEN
        sh = user32.GetSystemMetrics(1)        # SM_CYSCREEN
        return rect.left <= 1 and rect.top <= 1 and rect.right >= sw - 1 and rect.bottom >= sh - 1
    except Exception:
        return False


# Command → key sequence mapping.  Empty tuple means no OS key sent.
_KEY_MAP: dict[str, tuple[str, ...]] = {
    "next":         ("right",),
    "back":         ("left",),
    "first":        ("home",),
    "last":         ("end",),
    "pause":        (),                     # pause is a timer toggle — no key sent to OS
    "open":         ("f5",),                # LibreOffice Impress / PowerPoint
    "open_ctrl_f5": ("ctrl", "f5"),         # Google Slides / OnlyOffice
    "open_canva":   ("ctrl", "alt", "p"),   # Canva
    "close":        ("escape",),            # exit slide-show mode
    "super":        ("win",),               # Windows / Super key
    "alt_tab":      ("alt", "tab"),         # switch active window
}


def _get_mouse_uinput():
    """Lazily create and return a singleton evdev.UInput virtual mouse."""
    global _mouse_uinput_device
    if _mouse_uinput_device is not None:
        return _mouse_uinput_device

    from evdev import UInput, ecodes

    _mouse_uinput_device = UInput(
        events={
            ecodes.EV_REL: [ecodes.REL_X, ecodes.REL_Y, ecodes.REL_WHEEL],
            ecodes.EV_KEY: [ecodes.BTN_LEFT, ecodes.BTN_RIGHT],
        },
        name="SlideCommander Virtual Mouse",
    )
    time.sleep(0.2)
    return _mouse_uinput_device


def warmup() -> None:
    """Pre-initialize UInput virtual devices at startup to avoid first-use delay."""
    if _select_backend() != "uinput":
        return
    try:
        with _pyautogui_lock:
            _get_uinput()
            _get_mouse_uinput()
    except Exception as exc:
        print(f"  [KEYBOARD][WARN] UInput warmup skipped ({type(exc).__name__}: {exc})")


_MOUSEEVENTF_MOVE = 0x0001
_MOUSEEVENTF_LEFTDOWN = 0x0002
_MOUSEEVENTF_LEFTUP = 0x0004
_MOUSEEVENTF_RIGHTDOWN = 0x0008
_MOUSEEVENTF_RIGHTUP = 0x0010


def move_mouse(dx: int, dy: int) -> None:
    """Move the OS cursor relatively by (*dx*, *dy*) pixels."""
    if dx == 0 and dy == 0:
        return
    backend = _select_backend()
    if backend == "uinput":
        from evdev import ecodes

        with _pyautogui_lock:
            ui = _get_mouse_uinput()
            if dx:
                ui.write(ecodes.EV_REL, ecodes.REL_X, int(dx))
            if dy:
                ui.write(ecodes.EV_REL, ecodes.REL_Y, int(dy))
            ui.syn()
        return

    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.mouse_event(_MOUSEEVENTF_MOVE, int(dx), int(dy), 0, 0)
        return

    import pyautogui
    pyautogui.FAILSAFE = False
    pyautogui.moveRel(int(dx), int(dy), _pause=False)


def click_mouse(button: str = "left") -> None:
    """Click the specified mouse *button* ('left' or 'right')."""
    if button not in ("left", "right"):
        raise ValueError(f"Unsupported mouse button {button!r}. Expected 'left' or 'right'.")

    backend = _select_backend()
    if backend == "uinput":
        from evdev import ecodes

        code = ecodes.BTN_LEFT if button == "left" else ecodes.BTN_RIGHT
        with _pyautogui_lock:
            ui = _get_mouse_uinput()
            ui.write(ecodes.EV_KEY, code, 1)
            ui.syn()
            time.sleep(0.01)
            ui.write(ecodes.EV_KEY, code, 0)
            ui.syn()
        return

    import pyautogui
    pyautogui.FAILSAFE = False
    pyautogui.click(button=button, _pause=False)


def mouse_button_down(button: str = "left") -> None:
    """Press and hold the specified mouse *button* ('left' or 'right')."""
    if button not in ("left", "right"):
        raise ValueError(f"Unsupported mouse button {button!r}. Expected 'left' or 'right'.")

    backend = _select_backend()
    if backend == "uinput":
        from evdev import ecodes

        code = ecodes.BTN_LEFT if button == "left" else ecodes.BTN_RIGHT
        with _pyautogui_lock:
            ui = _get_mouse_uinput()
            ui.write(ecodes.EV_KEY, code, 1)
            ui.syn()
        return

    if sys.platform == "win32":
        import ctypes
        flag = _MOUSEEVENTF_LEFTDOWN if button == "left" else _MOUSEEVENTF_RIGHTDOWN
        ctypes.windll.user32.mouse_event(flag, 0, 0, 0, 0)
        return

    import pyautogui
    pyautogui.FAILSAFE = False
    pyautogui.mouseDown(button=button, _pause=False)


def mouse_button_up(button: str = "left") -> None:
    """Release the specified mouse *button* ('left' or 'right')."""
    if button not in ("left", "right"):
        raise ValueError(f"Unsupported mouse button {button!r}. Expected 'left' or 'right'.")

    backend = _select_backend()
    if backend == "uinput":
        from evdev import ecodes

        code = ecodes.BTN_LEFT if button == "left" else ecodes.BTN_RIGHT
        with _pyautogui_lock:
            ui = _get_mouse_uinput()
            ui.write(ecodes.EV_KEY, code, 0)
            ui.syn()
        return

    if sys.platform == "win32":
        import ctypes
        flag = _MOUSEEVENTF_LEFTUP if button == "left" else _MOUSEEVENTF_RIGHTUP
        ctypes.windll.user32.mouse_event(flag, 0, 0, 0, 0)
        return

    import pyautogui
    pyautogui.FAILSAFE = False
    pyautogui.mouseUp(button=button, _pause=False)


_WIN_WHEEL_DELTA = 120


def _pyautogui_scroll_amount(dy: int) -> int:
    """Convert wheel ticks to PyAutoGUI scroll units (120 per notch on Windows)."""
    return int(dy) * _WIN_WHEEL_DELTA if sys.platform == "win32" else int(dy)


def scroll_mouse(dy: int) -> None:
    """Scroll vertically by *dy* wheel ticks (positive = up, negative = down)."""
    if dy == 0:
        return
    backend = _select_backend()
    if backend == "uinput":
        from evdev import ecodes

        with _pyautogui_lock:
            ui = _get_mouse_uinput()
            ui.write(ecodes.EV_REL, ecodes.REL_WHEEL, int(dy))
            ui.syn()
        return

    import pyautogui
    pyautogui.FAILSAFE = False
    pyautogui.scroll(_pyautogui_scroll_amount(dy), _pause=False)


def zoom_mouse(dy: int) -> None:
    """Zoom by holding Ctrl while scrolling *dy* wheel ticks (positive = zoom in)."""
    if dy == 0:
        return
    backend = _select_backend()
    if backend == "uinput":
        from evdev import ecodes

        with _pyautogui_lock:
            kb = _get_uinput()
            mouse = _get_mouse_uinput()
            kb.write(ecodes.EV_KEY, ecodes.KEY_LEFTCTRL, 1)
            kb.syn()
            try:
                time.sleep(0.01)
                mouse.write(ecodes.EV_REL, ecodes.REL_WHEEL, int(dy))
                mouse.syn()
                time.sleep(0.01)
            finally:
                kb.write(ecodes.EV_KEY, ecodes.KEY_LEFTCTRL, 0)
                kb.syn()
        return

    import pyautogui
    pyautogui.FAILSAFE = False
    amount = _pyautogui_scroll_amount(dy)
    with _pyautogui_lock:
        pyautogui.keyDown("ctrl", _pause=False)
        try:
            pyautogui.scroll(amount, _pause=False)
        finally:
            pyautogui.keyUp("ctrl", _pause=False)


def type_text(text: str) -> None:
    """Type *text* into the focused window."""
    if not text:
        return
    backend = _select_backend()
    if backend == "uinput":
        from evdev import ecodes

        cmap = _uinput_char_map()
        with _pyautogui_lock:
            ui = _get_uinput()
            for ch in text:
                entry = cmap.get(ch)
                if entry is None:
                    continue
                kc, shifted = entry
                if shifted:
                    ui.write(ecodes.EV_KEY, ecodes.KEY_LEFTSHIFT, 1)
                    ui.syn()
                ui.write(ecodes.EV_KEY, kc, 1)
                ui.syn()
                time.sleep(0.005)
                ui.write(ecodes.EV_KEY, kc, 0)
                ui.syn()
                if shifted:
                    ui.write(ecodes.EV_KEY, ecodes.KEY_LEFTSHIFT, 0)
                    ui.syn()
                time.sleep(0.005)
        return

    import pyautogui
    pyautogui.FAILSAFE = False
    pyautogui.write(text, interval=0.0, _pause=False)


def press_key(key_name: str) -> None:
    """Press a single named key (e.g. 'backspace', 'enter', 'tab', 'escape')."""
    allowed = {"backspace", "enter", "tab", "escape", "space", "up", "down", "left", "right"}
    if key_name not in allowed:
        raise ValueError(f"Unsupported key {key_name!r}")
    backend = _select_backend()
    if backend == "uinput":
        with _pyautogui_lock:
            _uinput_press(key_name)
        return

    import pyautogui
    pyautogui.FAILSAFE = False
    pyautogui.press(key_name, _pause=False)


def execute(action: str) -> None:
    """Press the OS key corresponding to *action*. Raises ValueError for unknown actions."""
    backend = _select_backend()

    if isinstance(action, str) and action.startswith("goto:"):
        _, slide_number = action.split(":", 1)
        if not slide_number.isdigit():
            raise ValueError(f"Invalid goto action {action!r}. Expected numeric slide number.")

        slide_num = int(slide_number)
        if backend == "uinput":
            with _pyautogui_lock:
                _uinput_press("home")
                time.sleep(0.05)
                for _ in range(min(slide_num - 1, _MAX_EDIT_SLIDES)):
                    _uinput_press("right")
            return

        import pyautogui
        pyautogui.PAUSE = 0         # disable pyautogui's default 0.1 s per-call pause
        pyautogui.FAILSAFE = False
        with _pyautogui_lock:
            if _is_presentation_mode():
                # Slide-show: type number + Enter.  Works in PowerPoint and Google
                # Slides; the app clamps silently to the last slide when N > total.
                pyautogui.typewrite(str(slide_num), interval=0.05)
                time.sleep(0.1)
                pyautogui.press("enter")
            else:
                # Edit mode: Home then Right × (N−1), capped at _MAX_EDIT_SLIDES.
                # The cap means "slide 40" on a 20-slide deck fires only 39 rapid
                # presses and completes in <100 ms — Right stops at the last slide
                # automatically, so the result is correct regardless of total slides.
                pyautogui.press("home")
                time.sleep(0.05)    # brief settle so the app registers Home first
                for _ in range(min(slide_num - 1, _MAX_EDIT_SLIDES)):
                    pyautogui.press("right")
        return

    if action not in _KEY_MAP:
        raise ValueError(f"Unknown action {action!r}. Allowed: {', '.join(sorted(_KEY_MAP))}.")

    keys = _KEY_MAP[action]

    if not keys:
        return  # pause has no OS key — handled by the UI timer

    if backend == "uinput":
        with _pyautogui_lock:
            if len(keys) == 1:
                _uinput_press(keys[0])
            else:
                _uinput_hotkey(*keys)
        return

    import pyautogui
    pyautogui.FAILSAFE = False
    if len(keys) == 1:
        pyautogui.press(keys[0])
    else:
        pyautogui.hotkey(*keys)
