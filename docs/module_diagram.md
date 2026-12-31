# SlideCommander — Module Architecture (Tauri v2)

SlideCommander v3 is a single-binary **Tauri v2** desktop application written in **Rust** with vanilla HTML/CSS/JS frontends for both the laptop launcher (`app/desktop-ui/`) and the embedded offline phone remote (`static/index.html`).

---

## Module Summary

| Module | Path | Responsibility |
|---|---|---|
| Entry & tray | `app/src-tauri/src/main.rs` | Wires Tauri commands, system tray (`Show` / `Quit`), window close-to-tray, and clean shutdown (`stop_internal` + `laser::shutdown`). |
| Config | `app/src-tauri/src/config.rs` | `ConnectionMode` (`wifi` / `hotspot` / `usb`) and `AppConfig` validation (`1024–65535`, bind host `0.0.0.0` vs `127.0.0.1`). |
| Network | `app/src-tauri/src/network.rs` | Active IPv4 enumeration, hotspot subnet/interface detection, virtual adapter filtering (Linux & Windows descriptions), and offline fallback. |
| USB ADB | `app/src-tauri/src/usb_adb.rs` | Bundled/system `adb` discovery (with Windows verbatim `\\?\` stripping & `CREATE_NO_WINDOW`), device listing, `adb reverse` setup/cleanup. |
| HTTP server | `app/src-tauri/src/server.rs` | Axum server serving embedded `static/` assets (`index.html`, `socket.io.min.js`, `wake.mp4`), `GET /api/info`, live `set_display_ip`, and graceful shutdown releasing held mouse buttons. |
| Socket.IO handlers | `app/src-tauri/src/ws_handlers.rs` | `socketioxide` namespace `/` handlers matching `docs/ws_protocol.md`. |
| Input controller | `app/src-tauri/src/input/mod.rs` | Dispatches between Linux Wayland UInput and cross-platform Enigo behind a `Mutex`. |
| UInput backend | `app/src-tauri/src/input/uinput.rs` | Virtual keyboard & mouse via `evdev` (`/dev/uinput`) on Linux Wayland. |
| Enigo backend | `app/src-tauri/src/input/enigo_backend.rs` | Native OS input for Windows, macOS, and Linux X11 (with inverted vertical scroll delta and Windows `Key::P` for `Ctrl+Alt+P`). |
| Laser overlay | `app/src-tauri/src/laser.rs` | Click-through tapering red laser trail — double-buffered Win32 overlay on Windows and GNOME Shell extension D-Bus call on Linux. |
| Desktop UI | `app/desktop-ui/` | Compact launcher window: 3-mode tabs, IP/ADB selector, port input, SVG QR code, copy/open URL, live client status. |
| Phone UI | `static/` | Self-contained offline remote UI embedded into the binary via `include_str!` / `include_bytes!`. |
| GNOME extension | `gnome_extension/slidecommander-laser@slidecommander/` | Wayland-compatible transparent laser overlay exposed over session D-Bus (`org.slidecommander.Laser`). |

---

## Architecture Diagram

```mermaid
flowchart TD
  Phone["Phone Browser (static/index.html)"]
  DesktopUI["Desktop Launcher (app/desktop-ui)"]
  Main["main.rs (Tauri commands + tray)"]
  Config["config.rs"]
  Network["network.rs"]
  UsbAdb["usb_adb.rs"]
  Server["server.rs (Axum HTTP + embedded static/)"]
  Ws["ws_handlers.rs (socketioxide)"]
  Input["input/mod.rs"]
  UInput["input/uinput.rs (Linux Wayland)"]
  Enigo["input/enigo_backend.rs (Win/X11/macOS)"]
  Laser["laser.rs (Win32 / GNOME D-Bus)"]

  DesktopUI <-->|"invoke / events"| Main
  Phone <-->|"HTTP + Socket.IO v4"| Server
  Server --> Ws
  Main --> Config
  Main --> Network
  Main --> UsbAdb
  Main --> Server
  Main --> Laser
  Server --> Config
  Server --> Input
  Ws --> Input
  Ws --> Laser
  Input --> UInput
  Input --> Enigo
```

---

## Packaging & OS Integrations

- **Windows (NSIS):** `app/src-tauri/windows/hooks.nsh` adds/removes an inbound Windows Firewall rule scoped to `$INSTDIR\slidecommander.exe`.
- **Linux (`.deb`):** `app/src-tauri/linux/99-slidecommander-uinput.rules` + `postinst.sh` / `postrm.sh` configure `/dev/uinput` permissions (`TAG+="uaccess"`), and `tauri.conf.json` installs the GNOME Shell laser extension.
- **Bundled `adb`:** Placed in `app/src-tauri/resources/adb/` during CI builds (`.github/workflows/release.yml`) for true offline USB mode.
