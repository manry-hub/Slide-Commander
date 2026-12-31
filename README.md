# SlideCommander

**Control your laptop and presentations wirelessly from your phone — no app installation, no cloud, no internet required.**

Run SlideCommander on your laptop, scan the QR code in the terminal, and control slides, cursor, scrolling, pinch-to-zoom, and typing right from your phone browser on the same Wi-Fi.

---

## Features

- **Wireless Touchpad**: 1-finger move (60 Hz `requestAnimationFrame` batching + sub-pixel accumulator), 1-finger tap for left click, dedicated Right Click button.
- **2-Finger Scroll**: Smooth vertical wheel scrolling (automatically scaled with Windows `WHEEL_DELTA = 120`).
- **2-Finger Pinch-to-Zoom**: Disambiguated pinch gesture sends `Ctrl + Scroll` (works in browsers, Google Slides, Canva, PDF viewers, PowerPoint, VS Code, etc.).
- **Cursor Speed Slider**: Adjustable from `0.8x` to `5.0x` (default `3.0x`, persisted in `localStorage`).
- **Remote Keyboard**: Type text from your phone directly into the focused window on the laptop, plus Backspace / Enter / Arrow keys.
- **Quick Actions**: `ESC`, `WIN / SUPER`, `ALT + TAB`, collapsible bottom action rows.
- **Presentation Timer**: Built-in stopwatch (`START` / `PAUSE` / `RESET`) with optional screen wake lock.
- **Light / Dark Mode**: Automatic system preference with manual toggle.
- **Cross-Platform Backend**: `pyautogui` on Windows/X11 and `evdev.UInput` on Linux Wayland / headless.

---

## Requirements

- **Python** 3.9+ on the laptop/host machine
- Smartphone with a modern browser (Chrome, Safari, Firefox)
- Both devices on the **same Wi-Fi network**

### Python Dependencies

```
flask>=3.0
flask-socketio>=5.0
simple-websocket>=1.0
pyautogui>=0.9.54
qrcode>=7.0
Pillow>=10.0
```

---

## Quick Start

```powershell
# 1. Create and activate virtual environment
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # Linux / macOS

# 2. Install dependencies
pip install -r requirements.txt

# 3. Run SlideCommander
python main.py
```

Or use the launcher scripts:
- **Windows:** `start.bat` (create a Desktop shortcut with `install_windows_shortcuts.ps1`)
- **Linux:** `./start.sh` (create a Desktop shortcut with `./install_debian_shortcuts.sh`)

### CLI & Desktop Launcher Options

```
usage: slidecommander [--gui] [--mode {wifi,hotspot,usb}] [--port PORT] [--usb] [--serial SERIAL]

Options:
  --gui             Open the desktop launcher GUI (choose Wi-Fi LAN, Hotspot, or USB)
  --mode MODE       Connection mode: wifi (default), hotspot, or usb
  --port PORT       Port for the local web server (default: 5000, range: 1024–65535)
  --usb             Connect an Android phone over USB using `adb reverse` (no Wi-Fi needed)
  --serial SERIAL   ADB device serial to use with --usb / --mode usb (if multiple devices are connected)
  --help            Show this help message and exit
```

Examples:

```powershell
python main.py --gui
python main.py --mode hotspot
python main.py --port 8080
python main.py --usb
python main.py --usb --port 8080 --serial R58M123456A
```

For USB mode on Android, enable **USB Debugging**, connect the phone by cable, and open `http://127.0.0.1:5000` (or your chosen `--port`) in the phone browser. In `--usb` mode the server binds only to `127.0.0.1` and automatically removes the `adb reverse` rule on exit.

---

## Phone Remote Controls

| Control | Gesture / Action | Behavior |
|---|---|---|
| **Touchpad** | 1-finger drag | Move cursor |
| **Touchpad Tap** | Quick 1-finger tap | Left mouse click |
| **2-Finger Drag** | Parallel vertical drag | Scroll wheel up/down |
| **2-Finger Pinch** | Spread / pinch fingers | `Ctrl + Scroll` zoom in/out |
| **SPEED slider** | Drag (`0.8x`–`5.0x`) | Cursor sensitivity (default `3.0x`) |
| **Orientation** | Tap (`0°` / `90°` / `180°` / `270°`) | Rotate touchpad cursor & scroll axes only (persisted in `localStorage`) |
| **Full Touchpad** | Tap expand icon beside Orientation | Full-viewport touchpad with floating mini bar (`SELECT`, `RIGHT`, `LASER`, Exit) |
| **Arrows** | Tap ↑ ↓ ← → | Arrow keys |
| **`ESC` / `WIN / SUPER` / `ALT + TAB`** | Tap button | Corresponding OS hotkey |
| **`KEYBOARD`** | Tap button | Opens virtual keyboard input bar |
| **`RIGHT CLICK`** | Tap button | Right mouse click |
| **Timer** | `START` / `PAUSE` / `RESET` | Local presentation stopwatch |
| **Wake Lock** | Eye icon in header | Keep phone screen awake |
| **Fullscreen** | Expand icon in header | Hide browser chrome |

---

## Project Structure

```
slidecommander/
├── main.py                         # Entry point: CLI args, QR code, starts server
├── config.py                       # Config dataclass (port + validation)
├── server.py                       # Flask + Flask-SocketIO server & event handlers
├── keyboard.py                     # OS keyboard/mouse simulation (PyAutoGUI & evdev UInput)
├── qr_display.py                   # Terminal Unicode QR code generator
├── start.bat / start.sh            # Convenience launcher scripts
├── install_windows_shortcuts.ps1   # Creates Windows Desktop shortcut
├── install_debian_shortcuts.sh     # Creates Linux Desktop entry
├── requirements.txt                # Minimal Python dependencies
├── static/
│   ├── index.html                  # Mobile remote UI (self-contained, offline)
│   ├── socket.io.min.js            # Bundled Socket.IO client
│   └── wake.mp4                    # Silent video fallback for HTTP Wake Lock
├── docs/
│   └── ws_protocol.md              # WebSocket message protocol reference
└── tests/
    ├── test_config.py
    ├── test_keyboard.py
    ├── test_qr_display.py
    └── test_integration.py
```

---

## Running Tests

```powershell
pytest -v
```

---

## Troubleshooting

- **Phone cannot open the URL:** Make sure both phone and laptop are on the same Wi-Fi, allow inbound TCP on port `5000` (or your chosen `--port`) in Windows Firewall, or try `python main.py --port 8080`.
- **Slide keys do nothing:** Click the presentation window on your laptop so it has keyboard focus.

---

## License

See [LICENSE](LICENSE).
