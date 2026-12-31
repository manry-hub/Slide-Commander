# SlideCommander — Acceptance Test Checklist (Tauri v2)

Quick manual QA checklist before tagging a `v3.*` release on **Windows**, **Linux (Wayland)**, and optionally **macOS**.

---

## 1. Installation & OS Integration

### Windows (NSIS `.exe`)
- [ ] Installer launches and installs without requiring Python or Android SDK.
- [ ] Windows Firewall rule `SlideCommander` is created pointing to `$INSTDIR\slidecommander.exe`.
- [ ] Launching starts cleanly with no background console window.
- [ ] Closing the window hides to system tray; **Quit** exits cleanly and releases `adb reverse`.
- [ ] Uninstalling removes the Windows Firewall rule.

### Linux (`.deb`)
- [ ] `sudo dpkg -i SlideCommander_*_amd64.deb` succeeds cleanly.
- [ ] `/etc/udev/rules.d/99-slidecommander-uinput.rules` is installed and Wayland input works without manual `sg uinput`.
- [ ] GNOME laser extension (`slidecommander-laser@slidecommander`) is installed in `/usr/share/gnome-shell/extensions/`.

---

## 2. Connection Modes

- [ ] **Wi-Fi LAN:** Phone scans QR code and connects; status pill updates `WAITING FOR PHONE` → `CONNECTED` (and `WIFI` on phone).
- [ ] **Hotspot (offline):** Phone hotspot connected to laptop (mobile data off); app selects hotspot IP, skips virtual adapters, QR opens cleanly.
- [ ] **USB (Android):** With USB Debugging enabled and cable plugged in, bundled `adb` sets up `adb reverse`, phone opens `http://127.0.0.1:<port>`, and rule is removed on Stop / Quit.
- [ ] Switching modes while running stops the previous server cleanly and restarts in the new mode.
- [ ] Changing the IP dropdown while running updates both the QR code and `GET /api/info` / `server_info`.
- [ ] Connection Mode modal on phone jumps cleanly between Wi-Fi / Hotspot / USB and remembers LAN URLs via `#wifi=...&hotspot=...`.

---

## 3. Remote Controls & Features

- [ ] **Touchpad:** 1-finger move is smooth (no jitter/jumps); tap triggers left click.
- [ ] **2-Finger Scroll:** Dragging up/down matches natural direction on both Linux Wayland and Windows.
- [ ] **2-Finger Pinch-to-Zoom:** Spread zooms in, pinch zooms out (`Ctrl + Scroll`).
- [ ] **Orientation & Full Touchpad:** `0°`/`90°`/`180°`/`270°` rotates axes correctly; floating mini bar works.
- [ ] **SELECT drag toggle:** Holds left mouse button cleanly and auto-releases if phone disconnects or server stops.
- [ ] **RIGHT CLICK & Arrows:** All trigger reliably without double-firing on mobile.
- [ ] **Keyboard typing & Enter/Backspace:** Types into focused window cleanly.
- [ ] **Hotkeys:** `ESC`, `WIN / SUPER`, `ALT + TAB`, and `open_canva` (`Ctrl+Alt+P`) work on target OS.
- [ ] **Laser Pointer Overlay:** First tap turns overlay ON, second tap turns overlay OFF; button state stays synced on phone; red dot + tapering trail are click-through and do not steal focus.
- [ ] **Timer & Wake Lock:** Stopwatch runs/pauses/resets; Wake Lock keeps screen awake on phone.

---

## 4. Automated Checks

```bash
cargo test --manifest-path app/src-tauri/Cargo.toml
node --check app/desktop-ui/main.js
npm --prefix app run build -- --bundles deb   # Linux
npm --prefix app run build -- --bundles nsis  # Windows
```

---

## Sign-Off

| Platform | Tester | Date | Result | Notes |
|---|---|---|---|---|
| Linux (Wayland) | | | PASS / FAIL | |
| Windows 10/11 | | | PASS / FAIL | |
| macOS (optional) | | | PASS / FAIL | |
