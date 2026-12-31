# SlideCommander — UI Wireframes (Desktop & Phone)

Both UIs share a consistent neumorphic palette (`#1E222A` base, `#232832` surface, `#181B22` recessed, `#C8E0F4` soft blue accent, `#7DD3A8` online, `#E88B8B` offline). The phone UI also supports automatic & manual **Light Mode**.

---

## 1. Desktop Launcher UI (`app/desktop-ui/`)

Compact ~440×680 Tauri v2 window. Closing hides to the system tray (`Show SlideCommander` / `Quit`).

```text
╔════════════════════════════════════════╗
║  SlideCommander        [● WAITING]     ║  ← Header + live connection pill
╠════════════════════════════════════════╣
║  [Wi-Fi LAN] [Hotspot] [USB (Android)] ║  ← 3 unified connection mode tabs
╠════════════════════════════════════════╣
║  Mode helper tip…                      ║
║  Network Interface / IP (or ADB dev)   ║
║  [ 192.168.43.10 (wlan0) ▾ ] [Refresh] ║
║  PORT [ 5000 ]        [ Start Server ] ║  ← Auto-restarts when switching mode
╠════════════════════════════════════════╣
║        ┌────────────────────┐          ║
║        │                    │          ║
║        │     QR CODE        │          ║  ← Crisp SVG QR (white quiet zone)
║        │                    │          ║
║        └────────────────────┘          ║
║         http://192.168.43.10:5000      ║
║      [ Copy URL ]  [ Open in Browser ] ║
╠════════════════════════════════════════╣
║   Input: evdev UInput  •  ADB: ready   ║  ← Footer status
╚════════════════════════════════════════╝
```

---

## 2. Phone Remote UI (`static/index.html`)

100% offline-ready (`socket.io.min.js` and `wake.mp4` embedded in the binary).

```text
╔════════════════════════════════════════╗
║  [☾] [👁 OFF] [● LASER]   [⛶] [● WIFI] ║  ← Theme, Wake Lock, Laser, Fullscreen,
╠════════════════════════════════════════╣    clickable Connection Mode pill
║  00:00              [START]   [RESET]  ║  ← Local presentation stopwatch
╠════════════════════════════════════════╣
║  SPEED  ───────●────  3.0x  [↻ 0°] [⤢] ║  ← Sensitivity, Orientation, Full Touchpad
╠════════════════════════════════════════╣
║  [ Type here…        ] [⌫] [↵] [×]     ║  ← Collapsible keyboard bar (hidden idle)
║                                        ║
║               TOUCHPAD                 ║  ← 1-finger move · tap left click
║              (60 Hz rAF)               ║    2-finger scroll · pinch Ctrl+Scroll
║                                        ║
╠════════════════════════════════════════╣
║  [⌄]   [↑]     [↓]     [←]     [→]     ║  ← Toggle bottom rows + Arrow keys
║  [ ESC ]  [ WIN / SUPER ]  [ ALT+TAB ] ║
║  [ KEYBOARD ] [ SELECT ] [RIGHT CLICK] ║
╚════════════════════════════════════════╝
```

### Full Touchpad Mode
Tapping `[⤢]` expands the touchpad across the entire viewport with a floating mini toolbar:
`[ SELECT ]  [ RIGHT ]  [ ● LASER ]  [ × ]`.

### Connection Mode Modal (tapping status pill)
Displays the active mode & host plus 3 quick-switch cards (**Wi-Fi LAN**, **Hotspot**, **USB (Android)**). Switching to USB (`http://127.0.0.1:<port>`) carries saved Wi-Fi/Hotspot URLs via URL hash fragment (`#wifi=...&hotspot=...`) so they remain available across origins.

---

## Interaction & Accessibility Notes
- Shared `bindTap(el, handler)` helper handles `touchstart` (immediate ripple), `touchend` (`preventDefault()` to suppress mobile ghost clicks), and desktop `click`.
- All buttons carry descriptive `title` / `aria-label` attributes; toggle buttons expose `aria-pressed`.
- `SELECT` button visually highlights while left mouse button is held and auto-releases on disconnect or server stop.
- Orientation toggle (`0°` / `90°` / `180°` / `270°`) rotates touchpad cursor & scroll axes only and persists in `localStorage`.
