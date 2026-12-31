use serde::Deserialize;
use serde_json::{json, Value};
use socketioxide::{
    extract::{Data, SocketRef},
    SocketIo,
};
use std::sync::Mutex;
use std::time::{SystemTime, UNIX_EPOCH};

use crate::laser;
use crate::server::ServerState;

const ALLOWED_ACTIONS: &[&str] = &[
    "next",
    "back",
    "first",
    "last",
    "pause",
    "open",
    "open_ctrl_f5",
    "open_canva",
    "close",
    "super",
    "alt_tab",
];

fn now_ms() -> i64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_millis() as i64)
        .unwrap_or(0)
}

fn update_slide_counter(counter: &Mutex<u32>, action: &str) -> Option<u32> {
    let mut c = counter.lock().ok()?;
    match action {
        "next" => *c += 1,
        "back" => *c = (*c).saturating_sub(1).max(1),
        "first" => *c = 1,
        "last" => return None,
        _ => {}
    }
    Some(*c)
}

#[derive(Deserialize)]
struct CommandPayload {
    action: Option<String>,
    source: Option<String>,
    ts: Option<i64>,
}

pub(crate) fn register_namespace(io: &SocketIo, state: ServerState) {
    let io_for_broadcast = io.clone();

    io.ns("/", move |socket: SocketRef| {
        let st = state.clone();
        let sid = socket.id.to_string();

        if let Ok(mut c) = st.clients.lock() {
            c.insert(sid.clone());
            (st.on_clients)(c.len());
        }

        let _ = socket.emit("laser_state", &json!({ "enabled": laser::is_enabled() }));
        let _ = socket.emit("server_info", &st.info());

        // command
        {
            let st = st.clone();
            socket.on("command", move |s: SocketRef, Data::<Value>(data)| {
                let parsed: CommandPayload = serde_json::from_value(data).unwrap_or(CommandPayload {
                    action: None,
                    source: None,
                    ts: None,
                });
                let action = parsed.action.unwrap_or_default();
                let source = parsed.source.unwrap_or_else(|| "button".to_string());

                if !ALLOWED_ACTIONS.contains(&action.as_str()) {
                    let _ = s.emit(
                        "error",
                        &json!({
                            "code": "unknown_action",
                            "message": format!("Unknown action '{}'.", action),
                            "ts": now_ms(),
                            "action": action,
                        }),
                    );
                    return;
                }

                if let Ok(mut guard) = st.input.0.lock() {
                    if let Err(e) = guard.execute_command(&action) {
                        let _ = s.emit(
                            "error",
                            &json!({
                                "code": "server_error",
                                "message": e,
                                "ts": now_ms(),
                                "action": action,
                            }),
                        );
                        return;
                    }
                }

                let server_ts = now_ms();
                let mut ack = json!({
                    "action": action,
                    "source": source,
                    "ts": server_ts,
                });
                if let Some(client_ts) = parsed.ts {
                    ack["latency_ms"] = json!(server_ts - client_ts);
                }
                if let Some(slide) = update_slide_counter(&st.slide_counter, &action) {
                    ack["slide"] = json!(slide);
                }
                let _ = s.emit("ack", &ack);
            });
        }

        // mouse_move
        {
            let st = st.clone();
            socket.on("mouse_move", move |Data::<Value>(data)| {
                let dx = data
                    .get("dx")
                    .and_then(|v| v.as_f64())
                    .unwrap_or(0.0)
                    .round()
                    .clamp(-500.0, 500.0) as i32;
                let dy = data
                    .get("dy")
                    .and_then(|v| v.as_f64())
                    .unwrap_or(0.0)
                    .round()
                    .clamp(-500.0, 500.0) as i32;
                if dx != 0 || dy != 0 {
                    if let Ok(mut guard) = st.input.0.lock() {
                        guard.move_mouse(dx, dy);
                    }
                }
            });
        }

        // mouse_click
        {
            let st = st.clone();
            socket.on("mouse_click", move |Data::<Value>(data)| {
                let btn = data
                    .get("button")
                    .and_then(|v| v.as_str())
                    .unwrap_or("left");
                if btn == "left" || btn == "right" {
                    if let Ok(mut guard) = st.input.0.lock() {
                        guard.click_mouse(btn);
                    }
                }
            });
        }

        // mouse_down
        {
            let st = st.clone();
            let sid = sid.clone();
            socket.on("mouse_down", move |Data::<Value>(data)| {
                let btn = data
                    .get("button")
                    .and_then(|v| v.as_str())
                    .unwrap_or("left");
                if btn == "left" || btn == "right" {
                    if let Ok(mut held) = st.held_buttons.lock() {
                        held.entry(sid.clone()).or_default().insert(btn.to_string());
                    }
                    if let Ok(mut guard) = st.input.0.lock() {
                        guard.set_mouse_button(btn, true);
                    }
                }
            });
        }

        // mouse_up
        {
            let st = st.clone();
            let sid = sid.clone();
            socket.on("mouse_up", move |Data::<Value>(data)| {
                let btn = data
                    .get("button")
                    .and_then(|v| v.as_str())
                    .unwrap_or("left");
                if btn == "left" || btn == "right" {
                    if let Ok(mut held) = st.held_buttons.lock() {
                        if let Some(set) = held.get_mut(&sid) {
                            set.remove(btn);
                            if set.is_empty() {
                                held.remove(&sid);
                            }
                        }
                    }
                    if let Ok(mut guard) = st.input.0.lock() {
                        guard.set_mouse_button(btn, false);
                    }
                }
            });
        }

        // mouse_scroll
        {
            let st = st.clone();
            socket.on("mouse_scroll", move |Data::<Value>(data)| {
                let dy = data
                    .get("dy")
                    .and_then(|v| v.as_f64())
                    .unwrap_or(0.0)
                    .round()
                    .clamp(-20.0, 20.0) as i32;
                if dy != 0 {
                    if let Ok(mut guard) = st.input.0.lock() {
                        guard.scroll_mouse(dy);
                    }
                }
            });
        }

        // mouse_zoom
        {
            let st = st.clone();
            socket.on("mouse_zoom", move |Data::<Value>(data)| {
                let dy = data
                    .get("dy")
                    .and_then(|v| v.as_f64())
                    .unwrap_or(0.0)
                    .round()
                    .clamp(-10.0, 10.0) as i32;
                if dy != 0 {
                    if let Ok(mut guard) = st.input.0.lock() {
                        guard.zoom_mouse(dy);
                    }
                }
            });
        }

        // type_text
        {
            let st = st.clone();
            socket.on("type_text", move |Data::<Value>(data)| {
                if let Some(text) = data.get("text").and_then(|v| v.as_str()) {
                    if !text.is_empty() && text.chars().count() <= 200 {
                        if let Ok(mut guard) = st.input.0.lock() {
                            guard.type_text(text);
                        }
                    }
                }
            });
        }

        // key_press
        {
            let st = st.clone();
            socket.on("key_press", move |Data::<Value>(data)| {
                if let Some(key) = data.get("key").and_then(|v| v.as_str()) {
                    if let Ok(mut guard) = st.input.0.lock() {
                        guard.press_key(key);
                    }
                }
            });
        }

        // laser_toggle
        {
            let io_b = io_for_broadcast.clone();
            socket.on("laser_toggle", move |Data::<Value>(data)| {
                let io_b = io_b.clone();
                async move {
                    let enabled = match data.get("enabled").and_then(|v| v.as_bool()) {
                        Some(v) => laser::set_enabled(v),
                        None => laser::toggle(),
                    };
                    let _ = io_b
                        .emit("laser_state", &json!({ "enabled": enabled }))
                        .await;
                }
            });
        }

        // on_disconnect: release held buttons + update client counter
        {
            let st = st.clone();
            socket.on_disconnect(move |s: SocketRef| {
                let dsid = s.id.to_string();
                let released = st
                    .held_buttons
                    .lock()
                    .ok()
                    .and_then(|mut h| h.remove(&dsid));
                if let Some(buttons) = released {
                    if let Ok(mut guard) = st.input.0.lock() {
                        for b in buttons {
                            guard.set_mouse_button(&b, false);
                        }
                    }
                }
                if let Ok(mut c) = st.clients.lock() {
                    c.remove(&dsid);
                    (st.on_clients)(c.len());
                }
            });
        }
    });
}
