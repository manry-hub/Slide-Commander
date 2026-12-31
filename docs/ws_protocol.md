# SlideCommander — WebSocket Message Protocol

SlideCommander uses **Socket.IO protocol v4** (`socketioxide` in `app/src-tauri/src/ws_handlers.rs`, bundled `static/socket.io.min.js` on the phone). Every message is a named event carrying a JSON object payload.

---

## HTTP Endpoints

| Method & Path | Purpose |
|---|---|
| `GET /` | Serves embedded `static/index.html` (phone remote UI). |
| `GET /static/socket.io.min.js` | Serves embedded Socket.IO v4 client library (offline). |
| `GET /static/wake.mp4` | Serves silent video fallback for HTTP Screen Wake Lock. |
| `GET /api/info` | Returns `{ mode, port, ip, url, usb_url, clients }` JSON describing the active server mode. |

---

## Socket.IO Events

| # | Event | Direction | Payload | Purpose |
|---|---|---|---|---|
| 1 | `server_info` | Server → Client | `{ mode, port, ip, url, usb_url, clients }` | Emitted on `connect` so the phone UI syncs mode badge & switcher URLs. |
| 2 | `laser_state` | Server → Client | `{ enabled: bool }` | Emitted on `connect` and broadcast (awaited) after every `laser_toggle`. |
| 3 | `command` | Client → Server | `{ action, source?, ts? }` | Dispatches a slide/OS hotkey command. |
| 4 | `ack` | Server → Client | `{ action, source, ts, latency_ms?, slide? }` | Confirms valid `command` execution. |
| 5 | `error` | Server → Client | `{ code, message, ts, action? }` | Reports unknown action or OS input failure. |
| 6 | `mouse_move` | Client → Server | `{ dx, dy }` | Relative cursor move, clamped to `[-500, 500]` (no `ack`). |
| 7 | `mouse_click` | Client → Server | `{ button: "left" \| "right" }` | Single mouse click (no `ack`). |
| 8 | `mouse_down` | Client → Server | `{ button: "left" \| "right" }` | Press & hold mouse button for `SELECT`/drag (tracked per session, auto-released on disconnect and server stop). |
| 9 | `mouse_up` | Client → Server | `{ button: "left" \| "right" }` | Release held mouse button. |
| 10 | `mouse_scroll` | Client → Server | `{ dy }` | Vertical scroll (`dy > 0` = scroll up), clamped to `[-20, 20]`. |
| 11 | `mouse_zoom` | Client → Server | `{ dy }` | `Ctrl + Scroll` zoom (`dy > 0` = zoom in), clamped to `[-10, 10]`. |
| 12 | `type_text` | Client → Server | `{ text }` | Types up to 200 characters into the focused window. |
| 13 | `key_press` | Client → Server | `{ key }` | Single key: `backspace`, `enter`, `tab`, `escape`, `space`, `up`, `down`, `left`, `right`. |
| 14 | `laser_toggle` | Client → Server | `{ enabled?: bool }` | Sets or toggles host click-through laser pointer overlay. |

---

## Allowed `command` Actions

| `action` | Key sent to OS | Notes |
|---|---|---|
| `"next"` | `RIGHT` | Next slide |
| `"back"` | `LEFT` | Previous slide |
| `"first"` | `HOME` | First slide |
| `"last"` | `END` | Last slide |
| `"pause"` | *(none)* | Client timer toggle |
| `"open"` | `F5` | Start presentation (PowerPoint / LibreOffice) |
| `"open_ctrl_f5"` | `CTRL+F5` | Start presentation (Google Slides / OnlyOffice) |
| `"open_canva"` | `CTRL+ALT+P` | Present in Canva (uses `Key::P` on Windows) |
| `"close"` | `ESC` | Exit slideshow |
| `"super"` | `WIN / SUPER` | OS launcher key |
| `"alt_tab"` | `ALT+TAB` | Switch active window |

---

## Error Codes

| `code` | Trigger |
|---|---|
| `"unknown_action"` | `action` is not in `ALLOWED_ACTIONS`. |
| `"server_error"` | OS input backend returned an error (e.g. `/dev/uinput` permission denied). |

---

## Implementation Notes

- Scroll direction is normalized across backends: `evdev REL_WHEEL` treats positive `dy` as scroll up; `enigo` (Windows & X11) negates `dy` via `input::enigo_scroll_delta`.
- In `socketioxide`, `io.emit(...)` is `async fn` and **must be `.await`ed** (see `laser_toggle` in `ws_handlers.rs`).
- All timestamps are Unix epoch milliseconds (`i64`). Unknown fields in payloads are ignored for forward compatibility.
