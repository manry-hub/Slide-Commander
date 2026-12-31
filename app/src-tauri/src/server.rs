use axum::{
    extract::State,
    http::{header, StatusCode},
    response::{Html, IntoResponse},
    routing::get,
    Json, Router,
};
use serde::Serialize;
use socketioxide::SocketIo;
use std::collections::{HashMap, HashSet};
use std::sync::{Arc, Mutex};
use tokio::sync::watch;
use tower_http::cors::CorsLayer;

use crate::config::{AppConfig, ConnectionMode};
use crate::input::SharedInput;
use crate::ws_handlers;

// Embed the phone remote UI assets directly into the Tauri binary (100% offline, single-file).
const INDEX_HTML: &str = include_str!("../../../static/index.html");
const SOCKET_IO_JS: &str = include_str!("../../../static/socket.io.min.js");
const WAKE_MP4: &[u8] = include_bytes!("../../../static/wake.mp4");

#[derive(Debug, Clone, Serialize)]
pub struct ServerInfo {
    pub mode: String,
    pub port: u16,
    pub ip: String,
    pub url: String,
    pub usb_url: String,
    pub clients: usize,
}

#[derive(Clone)]
pub(crate) struct ServerState {
    pub(crate) cfg: AppConfig,
    pub(crate) ip: Arc<Mutex<String>>,
    pub(crate) input: Arc<SharedInput>,
    pub(crate) clients: Arc<Mutex<HashSet<String>>>,
    pub(crate) held_buttons: Arc<Mutex<HashMap<String, HashSet<String>>>>,
    pub(crate) slide_counter: Arc<Mutex<u32>>,
    pub(crate) on_clients: Arc<dyn Fn(usize) + Send + Sync>,
}

impl ServerState {
    pub(crate) fn info(&self) -> ServerInfo {
        let count = self.clients.lock().map(|c| c.len()).unwrap_or(0);
        let ip = self.ip.lock().map(|s| s.clone()).unwrap_or_default();
        ServerInfo {
            mode: self.cfg.mode.as_str().to_string(),
            port: self.cfg.port,
            url: format!("http://{}:{}", ip, self.cfg.port),
            ip,
            usb_url: format!("http://127.0.0.1:{}", self.cfg.port),
            clients: count,
        }
    }
}

pub struct RunningServer {
    shutdown_tx: watch::Sender<bool>,
    handle: tokio::task::JoinHandle<()>,
    ip: Arc<Mutex<String>>,
    input: Arc<SharedInput>,
    held_buttons: Arc<Mutex<HashMap<String, HashSet<String>>>>,
    pub info: ServerInfo,
}

impl RunningServer {
    pub fn set_display_ip(&self, new_ip: String) {
        if let Ok(mut ip) = self.ip.lock() {
            *ip = new_ip;
        }
    }

    pub async fn stop(self) {
        let _ = self.shutdown_tx.send(true);
        let _ = self.handle.await;
        // Guarantee no held mouse button remains stuck if graceful shutdown skips on_disconnect.
        let remaining: HashSet<String> = self
            .held_buttons
            .lock()
            .map(|mut h| h.drain().flat_map(|(_, set)| set).collect())
            .unwrap_or_default();
        if !remaining.is_empty() {
            if let Ok(mut guard) = self.input.0.lock() {
                for btn in remaining {
                    guard.set_mouse_button(&btn, false);
                }
            }
        }
    }
}

async fn index_handler() -> Html<&'static str> {
    Html(INDEX_HTML)
}

async fn socket_io_js_handler() -> impl IntoResponse {
    (
        StatusCode::OK,
        [(header::CONTENT_TYPE, "application/javascript; charset=utf-8")],
        SOCKET_IO_JS,
    )
}

async fn wake_mp4_handler() -> impl IntoResponse {
    (StatusCode::OK, [(header::CONTENT_TYPE, "video/mp4")], WAKE_MP4)
}

async fn api_info_handler(State(state): State<ServerState>) -> Json<ServerInfo> {
    Json(state.info())
}

pub async fn start(
    cfg: AppConfig,
    ip: String,
    input: Arc<SharedInput>,
    on_clients: Arc<dyn Fn(usize) + Send + Sync>,
    on_error: Arc<dyn Fn(String) + Send + Sync>,
) -> Result<RunningServer, String> {
    cfg.validate()?;

    let addr = format!("{}:{}", cfg.bind_host(), cfg.port);
    let listener = tokio::net::TcpListener::bind(&addr)
        .await
        .map_err(|e| format!("Failed to bind {}: {}", addr, e))?;

    let ip_cell = Arc::new(Mutex::new(ip));
    let held_buttons = Arc::new(Mutex::new(HashMap::new()));
    let state = ServerState {
        cfg: cfg.clone(),
        ip: ip_cell.clone(),
        input: input.clone(),
        clients: Arc::new(Mutex::new(HashSet::new())),
        held_buttons: held_buttons.clone(),
        slide_counter: Arc::new(Mutex::new(1)),
        on_clients,
    };

    // Warm up keyboard/mouse backend off the async worker thread.
    let warmup_input = state.input.clone();
    tokio::task::spawn_blocking(move || {
        if let Ok(mut guard) = warmup_input.0.lock() {
            guard.warmup();
        }
    });

    let (layer, io) = SocketIo::new_layer();
    ws_handlers::register_namespace(&io, state.clone());

    let app = Router::new()
        .route("/", get(index_handler))
        .route("/static/socket.io.min.js", get(socket_io_js_handler))
        .route("/static/wake.mp4", get(wake_mp4_handler))
        .route("/api/info", get(api_info_handler))
        .with_state(state.clone())
        .layer(CorsLayer::permissive())
        .layer(layer);

    let info = state.info();
    let (shutdown_tx, mut shutdown_rx) = watch::channel(false);
    let mode_label = match cfg.mode {
        ConnectionMode::Usb => "USB (adb reverse)",
        ConnectionMode::Hotspot => "Hotspot",
        ConnectionMode::Wifi => "Wi-Fi LAN",
    };
    println!("  [SERVER] mode: {}  listening on {}", mode_label, addr);

    let handle = tokio::spawn(async move {
        let srv = axum::serve(listener, app).with_graceful_shutdown(async move {
            let _ = shutdown_rx.changed().await;
        });
        if let Err(e) = srv.await {
            on_error(format!("Server error: {}", e));
        }
    });

    Ok(RunningServer {
        shutdown_tx,
        handle,
        ip: ip_cell,
        input,
        held_buttons,
        info,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use tokio::io::{AsyncReadExt, AsyncWriteExt};

    async fn http_get(port: u16, path: &str) -> String {
        let mut stream = tokio::net::TcpStream::connect(("127.0.0.1", port))
            .await
            .expect("connect");
        let req = format!(
            "GET {} HTTP/1.1\r\nHost: 127.0.0.1:{}\r\nConnection: close\r\n\r\n",
            path, port
        );
        stream.write_all(req.as_bytes()).await.unwrap();
        let mut buf = Vec::new();
        stream.read_to_end(&mut buf).await.unwrap();
        String::from_utf8_lossy(&buf).to_string()
    }

    async fn http_post(port: u16, path: &str, body: &str) -> String {
        let mut stream = tokio::net::TcpStream::connect(("127.0.0.1", port))
            .await
            .expect("connect");
        let req = format!(
            "POST {} HTTP/1.1\r\nHost: 127.0.0.1:{}\r\nContent-Type: text/plain;charset=UTF-8\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
            path,
            port,
            body.len(),
            body
        );
        stream.write_all(req.as_bytes()).await.unwrap();
        let mut buf = Vec::new();
        stream.read_to_end(&mut buf).await.unwrap();
        String::from_utf8_lossy(&buf).to_string()
    }

    #[tokio::test]
    async fn laser_toggle_emits_laser_state() {
        let probe = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
        let port = probe.local_addr().unwrap().port();
        drop(probe);

        let cfg = AppConfig {
            mode: ConnectionMode::Usb,
            port,
            host_ip: Some("127.0.0.1".into()),
            serial: None,
        };
        let running = start(
            cfg,
            "127.0.0.1".into(),
            Arc::new(SharedInput::default()),
            Arc::new(|_| {}),
            Arc::new(|_| {}),
        )
        .await
        .expect("start server");

        let hs = http_get(port, "/socket.io/?EIO=4&transport=polling").await;
        let body = hs.split("\r\n\r\n").nth(1).unwrap_or("");
        let json_part = body.trim_start_matches(|c: char| !c.eq(&'{'));
        let sid_val: serde_json::Value = serde_json::from_str(json_part).expect("handshake json");
        let sid = sid_val["sid"].as_str().expect("sid");

        let path = format!("/socket.io/?EIO=4&transport=polling&sid={}", sid);
        let _ = http_post(port, &path, "40").await;
        let _ = http_get(port, &path).await;

        let _ = http_post(port, &path, r#"42["laser_toggle",{"enabled":false}]"#).await;
        let poll = http_get(port, &path).await;
        assert!(
            poll.contains("laser_state"),
            "expected laser_state event after laser_toggle, got: {}",
            poll
        );

        running.stop().await;
    }

    #[tokio::test]
    async fn server_serves_routes_and_stops_cleanly() {
        let probe = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
        let port = probe.local_addr().unwrap().port();
        drop(probe);

        let cfg = AppConfig {
            mode: ConnectionMode::Usb,
            port,
            host_ip: Some("127.0.0.1".into()),
            serial: None,
        };
        let running = start(
            cfg,
            "127.0.0.1".into(),
            Arc::new(SharedInput::default()),
            Arc::new(|_| {}),
            Arc::new(|_| {}),
        )
        .await
        .expect("start server");

        let info_resp = http_get(port, "/api/info").await;
        assert!(info_resp.starts_with("HTTP/1.1 200 OK"), "{}", info_resp);
        assert!(info_resp.contains("\"mode\":\"usb\""), "{}", info_resp);

        let html_resp = http_get(port, "/").await;
        assert!(html_resp.starts_with("HTTP/1.1 200 OK"));
        assert!(html_resp.contains("SlideCommander"));

        let js_resp = http_get(port, "/static/socket.io.min.js").await;
        assert!(js_resp.starts_with("HTTP/1.1 200 OK"));

        running.stop().await;
    }
}
