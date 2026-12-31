# SlideCommander

**Control your laptop and presentations from your phone — no phone app installation, no cloud, no internet required.**

SlideCommander is a lightweight **Tauri v2** desktop app (Rust + WebView) with an embedded offline phone remote UI. Pick **Wi-Fi LAN**, **Hotspot**, or **USB (Android)** from the laptop launcher, scan the QR code (or open `http://127.0.0.1:5000` over USB), and control slides, cursor, scrolling, pinch-to-zoom, typing, and a laser pointer overlay right from your phone browser.

> **Looking for the legacy Python version?** It is archived under the git tag `legacy-python`.

---

## Features

- **3 Unified Connection Modes** (desktop launcher + phone mode switcher):
  - **Wi-Fi LAN** — same Wi-Fi network, scan QR from any phone browser (Android & iOS).
  - **Hotspot** — works offline over a phone/laptop mobile hotspot without mobile data (prioritizes hotspot subnets automatically and filters virtual adapters).
  - **USB (Android)** — direct cable via bundled `adb` (`adb reverse`), no Wi-Fi or Android SDK install required.
- **Wireless Touchpad**: 1-finger move (60 Hz `requestAnimationFrame` batching + sub-pixel accumulator), tap for left click, `SELECT` drag/hold toggle (auto-released on disconnect or server stop), dedicated Right Click button.
- **2-Finger Scroll & Pinch-to-Zoom**: Smooth vertical scrolling and `Ctrl + Scroll` zoom (works in PowerPoint, Google Slides, Canva, PDF viewers, browsers, VS Code, etc.).
- **Touchpad Orientation & Full Touchpad Mode**: Rotate axes (`0°`/`90°`/`180°`/`270°`) and expand to full-viewport touchpad with a floating mini toolbar.
- **Laser Pointer Overlay**: Click-through red tapering trail following the cursor — Win32 double-buffered overlay on Windows and GNOME Shell extension over D-Bus on Linux Wayland.
- **Remote Keyboard & Quick Actions**: Type text into the focused window, Backspace / Enter / Arrow keys, `ESC`, `WIN / SUPER`, `ALT + TAB`.
- **Presentation Timer & Wake Lock**: Local stopwatch with optional screen wake lock (native API + silent video fallback on HTTP).
- **System Tray & Tiny Installers**: Closes cleanly to system tray; Windows NSIS installer adds the firewall rule automatically and Linux `.deb` installs the `/dev/uinput` udev rule and GNOME laser extension automatically.

---

## Install

Download the installer for your OS from [GitHub Releases](../../releases):

- **Windows:** `SlideCommander_*_x64-setup.exe` (NSIS — adds Windows Firewall rule for `slidecommander.exe` automatically).
- **Linux (Debian/Ubuntu):** `SlideCommander_*_amd64.deb` (installs `/etc/udev/rules.d/99-slidecommander-uinput.rules` and the GNOME laser extension automatically):
  ```bash
  sudo dpkg -i SlideCommander_*_amd64.deb
  ```
- **macOS:** `SlideCommander_*.dmg`.

USB mode on Android requires **USB Debugging** enabled on the phone (`adb` is already bundled inside the installers).

---

## Phone Remote Controls

| Control | Gesture / Action | Behavior |
|---|---|---|
| **Connection Pill** | Tap status pill (`WIFI`/`HSPOT`/`USB`/`OFFLINE`) | Open Connection Mode switcher |
| **Touchpad** | 1-finger drag | Move cursor |
| **Touchpad Tap** | Quick 1-finger tap | Left mouse click |
| **2-Finger Drag** | Parallel vertical drag | Scroll wheel up/down |
| **2-Finger Pinch** | Spread / pinch fingers | `Ctrl + Scroll` zoom in/out |
| **SPEED slider** | Drag (`0.8x`–`5.0x`) | Cursor sensitivity (default `3.0x`) |
| **Orientation** | Tap (`0°` / `90°` / `180°` / `270°`) | Rotate touchpad axes only |
| **Full Touchpad** | Tap expand icon | Full-viewport touchpad + floating bar (`SELECT`, `RIGHT`, `LASER`, Exit) |
| **Arrows** | Tap ↑ ↓ ← → | Arrow keys |
| **`ESC` / `WIN / SUPER` / `ALT + TAB`** | Tap button | Corresponding OS hotkey |
| **`KEYBOARD`** | Tap button | Opens virtual keyboard input bar |
| **`SELECT`** | Toggle | Hold/release left mouse button for drag & select |
| **`RIGHT CLICK`** | Tap button | Right mouse click |
| **`LASER`** | Toggle | Toggle host click-through laser pointer overlay |
| **Timer** | `START` / `PAUSE` / `RESET` | Local presentation stopwatch |
| **Wake Lock** | Eye icon in header | Keep phone screen awake |
| **Fullscreen** | Expand icon in header | Hide browser chrome |

---

## Development

### Prerequisites

- **Rust** (`rustup`, stable toolchain)
- **Node.js** 18+ (for `@tauri-apps/cli`)
- **Linux system libraries** (Debian/Ubuntu):
  ```bash
  sudo apt install -y \
    libwebkit2gtk-4.1-dev \
    libayatana-appindicator3-dev \
    librsvg2-dev \
    libxdo-dev \
    libssl-dev
  ```

### Run & Build

```bash
cd app
npm install

# Development mode
npm run dev

# Build release bundle (Linux .deb / Windows NSIS)
npm run build -- --bundles deb
# or on Windows:
npm run build -- --bundles nsis

# Run Rust unit & integration tests
cargo test --manifest-path src-tauri/Cargo.toml
```

To bundle `adb` locally for offline USB mode, place the platform binary (plus `AdbWinApi.dll` and `AdbWinUsbApi.dll` on Windows) and `NOTICE.txt` inside `app/src-tauri/resources/adb/`. GitHub Actions (`.github/workflows/release.yml`) fetches these automatically on `v3.*` tags.

---

## Project Structure

```text
Slide-Commander/
├── app/
│   ├── package.json                # Tauri CLI scripts
│   ├── desktop-ui/                 # Laptop launcher UI (HTML/CSS/JS)
│   └── src-tauri/
│       ├── tauri.conf.json         # Tauri v2 & installer configuration
│       ├── windows/hooks.nsh       # NSIS firewall rule hooks
│       ├── linux/                  # udev rule & .deb maintainer scripts
│       ├── resources/adb/          # Bundled adb binaries staged during build
│       └── src/
│           ├── main.rs             # Tauri commands, lifecycle & system tray
│           ├── config.rs           # Mode & port configuration
│           ├── network.rs          # IPv4 / hotspot detection & virtual filter
│           ├── server.rs           # Axum HTTP server & embedded static assets
│           ├── ws_handlers.rs      # Socket.IO (socketioxide) event handlers
│           ├── input/              # evdev UInput (Linux) & Enigo (Win/X11/macOS)
│           ├── laser.rs            # Win32 overlay & GNOME Shell D-Bus client
│           └── usb_adb.rs          # adb reverse lifecycle manager
├── static/
│   ├── index.html                  # Phone remote UI (embedded in binary)
│   ├── socket.io.min.js            # Bundled Socket.IO client
│   └── wake.mp4                    # Silent video fallback for HTTP Wake Lock
├── gnome_extension/                # GNOME Shell laser overlay extension
├── docs/                           # WebSocket protocol & design docs
└── .github/workflows/release.yml   # Automated Windows/Linux/macOS releases
```

---

## Troubleshooting

- **Phone cannot open the URL:** Ensure both devices are on the same Wi-Fi (or use **Hotspot** / **USB** mode if the network uses client isolation). On Windows, allow `slidecommander.exe` through Windows Firewall (added automatically by the NSIS installer).
- **Slide keys do nothing:** Click the presentation window on your laptop so it has keyboard focus.
- **Laser overlay on Linux GNOME:** After installing the `.deb`, log out/in once if needed and enable `slidecommander-laser@slidecommander` in GNOME Extensions.

---

## License

See [LICENSE](LICENSE).
