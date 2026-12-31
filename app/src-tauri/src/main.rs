// Prevents additional console window on Windows in release builds.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod config;
mod input;
mod laser;
mod network;
mod server;
mod usb_adb;
mod ws_handlers;

use config::{AppConfig, ConnectionMode};
use input::SharedInput;
use network::NetworkInterface;
use qrcode::{render::svg, QrCode};
use serde::Serialize;
use server::{RunningServer, ServerInfo};
use std::path::PathBuf;
use std::sync::Arc;
use tauri::{
    menu::{Menu, MenuItem},
    tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent},
    AppHandle, Emitter, Manager, State, WindowEvent,
};
use tokio::sync::Mutex as AsyncMutex;
use usb_adb::{AdbDevice, AdbReverseResult};

struct AppState {
    running: AsyncMutex<Option<RunningServer>>,
    active_adb: AsyncMutex<Option<(u16, AdbReverseResult)>>,
    input: Arc<SharedInput>,
}

#[derive(Serialize)]
struct InitialState {
    backend: &'static str,
    adb_available: bool,
    interfaces: Vec<NetworkInterface>,
}

fn resource_dir(app: &AppHandle) -> Option<PathBuf> {
    app.path().resource_dir().ok()
}

#[tauri::command]
fn get_initial_state(app: AppHandle) -> InitialState {
    let res = resource_dir(&app);
    let adb = usb_adb::find_adb(res.as_deref());
    InitialState {
        backend: input::backend_name(),
        adb_available: adb.is_some(),
        interfaces: network::list_local_ips(),
    }
}

#[tauri::command]
fn list_interfaces(mode: ConnectionMode) -> Vec<NetworkInterface> {
    let mut list = network::list_local_ips();
    if mode == ConnectionMode::Hotspot {
        list.sort_by_key(|i| (!i.is_hotspot, i.iface.to_lowercase()));
    }
    list
}

#[tauri::command]
async fn list_adb_devices(app: AppHandle) -> Result<Vec<AdbDevice>, String> {
    let res = resource_dir(&app);
    tokio::task::spawn_blocking(move || usb_adb::list_devices(res.as_deref()))
        .await
        .map_err(|e| format!("ADB task failed: {}", e))?
}

#[tauri::command]
fn get_qr_svg(url: String) -> Result<String, String> {
    let code = QrCode::new(url.as_bytes()).map_err(|e| format!("QR error: {}", e))?;
    Ok(code
        .render::<svg::Color>()
        .min_dimensions(212, 212)
        .quiet_zone(true)
        .dark_color(svg::Color("#111318"))
        .light_color(svg::Color("#FFFFFF"))
        .build())
}

#[tauri::command]
fn open_url(url: String) -> Result<(), String> {
    if !url.starts_with("http://") && !url.starts_with("https://") {
        return Err("Only http/https URLs are allowed".to_string());
    }
    open::that(&url).map_err(|e| format!("Failed to open browser: {}", e))
}

async fn stop_internal(state: &AppState) {
    if let Some(running) = state.running.lock().await.take() {
        running.stop().await;
    }
    if let Some((port, adb)) = state.active_adb.lock().await.take() {
        let _ = tokio::task::spawn_blocking(move || {
            usb_adb::remove_reverse(port, adb.serial.as_deref(), adb.adb_path.as_deref());
        })
        .await;
    }
    laser::stop();
}

#[tauri::command]
async fn start_server(
    app: AppHandle,
    state: State<'_, Arc<AppState>>,
    mode: ConnectionMode,
    port: u16,
    host_ip: Option<String>,
    serial: Option<String>,
) -> Result<ServerInfo, String> {
    stop_internal(state.inner()).await;

    let res_dir = resource_dir(&app);
    let (resolved_ip, adb_opt) = match mode {
        ConnectionMode::Usb => {
            let res = tokio::task::spawn_blocking(move || {
                usb_adb::setup_reverse(port, serial.as_deref(), res_dir.as_deref())
            })
            .await
            .map_err(|e| format!("ADB reverse task failed: {}", e))?;
            if !res.ok {
                return Err(res.message);
            }
            ("127.0.0.1".to_string(), Some(res))
        }
        ConnectionMode::Hotspot | ConnectionMode::Wifi => {
            let ip = host_ip
                .filter(|s| !s.trim().is_empty())
                .unwrap_or_else(|| network::get_local_ip(mode == ConnectionMode::Hotspot));
            (ip, None)
        }
    };

    let cfg = AppConfig {
        mode,
        port,
        host_ip: Some(resolved_ip.clone()),
        serial: adb_opt.as_ref().and_then(|a| a.serial.clone()),
    };

    let app_clients = app.clone();
    let on_clients = Arc::new(move |count: usize| {
        let _ = app_clients.emit("sc-clients", count);
    });
    let app_err = app.clone();
    let on_error = Arc::new(move |msg: String| {
        let _ = app_err.emit("sc-server-error", msg);
    });

    match server::start(cfg, resolved_ip, state.input.clone(), on_clients, on_error).await {
        Ok(running) => {
            let info = running.info.clone();
            *state.running.lock().await = Some(running);
            if let Some(adb) = adb_opt {
                *state.active_adb.lock().await = Some((port, adb));
            }
            Ok(info)
        }
        Err(e) => {
            if let Some(adb) = adb_opt {
                let _ = tokio::task::spawn_blocking(move || {
                    usb_adb::remove_reverse(port, adb.serial.as_deref(), adb.adb_path.as_deref());
                })
                .await;
            }
            Err(e)
        }
    }
}

#[tauri::command]
async fn set_display_ip(state: State<'_, Arc<AppState>>, ip: String) -> Result<(), String> {
    if ip.trim().is_empty() {
        return Err("IP must not be blank".to_string());
    }
    if let Some(running) = state.running.lock().await.as_ref() {
        running.set_display_ip(ip);
    }
    Ok(())
}

#[tauri::command]
async fn stop_server(app: AppHandle, state: State<'_, Arc<AppState>>) -> Result<(), String> {
    stop_internal(state.inner()).await;
    let _ = app.emit("sc-clients", 0usize);
    Ok(())
}

fn show_main_window(app: &AppHandle) {
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.unminimize();
        let _ = win.show();
        let _ = win.set_focus();
    }
}

fn main() {
    let shared_state = Arc::new(AppState {
        running: AsyncMutex::new(None),
        active_adb: AsyncMutex::new(None),
        input: Arc::new(SharedInput::default()),
    });

    let exit_state = shared_state.clone();

    tauri::Builder::default()
        .manage(shared_state)
        .setup(|app| {
            let show_i = MenuItem::with_id(app, "show", "Show SlideCommander", true, None::<&str>)?;
            let quit_i = MenuItem::with_id(app, "quit", "Quit", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&show_i, &quit_i])?;

            let _tray = TrayIconBuilder::new()
                .icon(app.default_window_icon().unwrap().clone())
                .tooltip("SlideCommander")
                .menu(&menu)
                .on_menu_event(|app, event| match event.id.as_ref() {
                    "show" => show_main_window(app),
                    "quit" => {
                        app.exit(0);
                    }
                    _ => {}
                })
                .on_tray_icon_event(|tray, event| {
                    if let TrayIconEvent::Click {
                        button: MouseButton::Left,
                        button_state: MouseButtonState::Up,
                        ..
                    } = event
                    {
                        show_main_window(tray.app_handle());
                    }
                })
                .build(app)?;
            Ok(())
        })
        .on_window_event(|win, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                let _ = win.hide();
                api.prevent_close();
            }
        })
        .invoke_handler(tauri::generate_handler![
            get_initial_state,
            list_interfaces,
            list_adb_devices,
            get_qr_svg,
            open_url,
            start_server,
            set_display_ip,
            stop_server,
        ])
        .build(tauri::generate_context!())
        .expect("error while building SlideCommander")
        .run(move |_app, event| {
            if let tauri::RunEvent::Exit = event {
                tauri::async_runtime::block_on(stop_internal(&exit_state));
                laser::shutdown();
            }
        });
}
