use std::sync::atomic::{AtomicBool, Ordering};

static LASER_ENABLED: AtomicBool = AtomicBool::new(false);

pub fn is_enabled() -> bool {
    LASER_ENABLED.load(Ordering::Relaxed)
}

#[cfg(target_os = "linux")]
fn gnome_set_enabled(enabled: bool) -> Option<bool> {
    let out = std::process::Command::new("gdbus")
        .args([
            "call",
            "--session",
            "--dest",
            "org.gnome.Shell",
            "--object-path",
            "/org/slidecommander/Laser",
            "--method",
            "org.slidecommander.Laser.SetEnabled",
            if enabled { "true" } else { "false" },
        ])
        .output()
        .ok()?;
    if !out.status.success() {
        return None;
    }
    let s = String::from_utf8_lossy(&out.stdout).to_lowercase();
    if s.contains("true") {
        Some(true)
    } else if s.contains("false") {
        Some(false)
    } else {
        None
    }
}

#[cfg(target_os = "windows")]
mod win_overlay {
    use std::collections::VecDeque;
    use std::mem::zeroed;
    use std::sync::atomic::{AtomicBool, Ordering};
    use std::sync::{Mutex, OnceLock};
    use std::time::{Duration, Instant};
    use windows_sys::Win32::Foundation::{COLORREF, HWND, LPARAM, LRESULT, POINT, WPARAM};
    use windows_sys::Win32::Graphics::Gdi::{
        BeginPaint, BitBlt, CreateCompatibleBitmap, CreateCompatibleDC, CreatePen,
        CreateSolidBrush, DeleteDC, DeleteObject, Ellipse, EndPaint, FillRect, GetStockObject,
        InvalidateRect, LineTo, MoveToEx, SelectObject, NULL_PEN, PAINTSTRUCT, PS_SOLID, SRCCOPY,
    };
    use windows_sys::Win32::System::LibraryLoader::GetModuleHandleW;
    use windows_sys::Win32::UI::WindowsAndMessaging::{
        CreateWindowExW, DefWindowProcW, DestroyWindow, DispatchMessageW, GetCursorPos,
        GetSystemMetrics, PeekMessageW, RegisterClassW, SetLayeredWindowAttributes, SetWindowPos,
        TranslateMessage, HWND_TOPMOST, LWA_COLORKEY, MSG, PM_REMOVE, SM_CXSCREEN,
        SM_CXVIRTUALSCREEN, SM_CYSCREEN, SM_CYVIRTUALSCREEN, SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN,
        SWP_HIDEWINDOW, SWP_NOACTIVATE, SWP_NOMOVE, SWP_NOSIZE, SWP_SHOWWINDOW, WM_ERASEBKGND,
        WM_PAINT, WNDCLASSW, WS_EX_LAYERED, WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW, WS_EX_TOPMOST,
        WS_EX_TRANSPARENT, WS_POPUP,
    };

    const POLL_MS: u64 = 16;
    const TRAIL_MAX_AGE_S: f64 = 0.38;
    const HEAD_RADIUS: i32 = 7;
    const MAX_STROKE_W: f64 = 12.0;
    const MIN_STROKE_W: f64 = 1.5;

    // COLORREF is 0x00BBGGRR
    const fn rgb(r: u8, g: u8, b: u8) -> COLORREF {
        (r as u32) | ((g as u32) << 8) | ((b as u32) << 16)
    }
    const BG_KEY: COLORREF = rgb(1, 1, 1);

    struct TrailPoint {
        x: i32,
        y: i32,
        ts: Instant,
    }

    struct OverlayData {
        origin_x: i32,
        origin_y: i32,
        width: i32,
        height: i32,
        cursor_x: i32,
        cursor_y: i32,
        trail: VecDeque<TrailPoint>,
    }

    static THREAD_STARTED: AtomicBool = AtomicBool::new(false);
    static STOP_FLAG: AtomicBool = AtomicBool::new(false);
    static STATE: OnceLock<Mutex<OverlayData>> = OnceLock::new();

    fn state() -> &'static Mutex<OverlayData> {
        STATE.get_or_init(|| {
            Mutex::new(OverlayData {
                origin_x: 0,
                origin_y: 0,
                width: 1,
                height: 1,
                cursor_x: 0,
                cursor_y: 0,
                trail: VecDeque::new(),
            })
        })
    }

    fn virtual_screen() -> (i32, i32, i32, i32) {
        unsafe {
            let mut x = GetSystemMetrics(SM_XVIRTUALSCREEN);
            let mut y = GetSystemMetrics(SM_YVIRTUALSCREEN);
            let mut w = GetSystemMetrics(SM_CXVIRTUALSCREEN);
            let mut h = GetSystemMetrics(SM_CYVIRTUALSCREEN);
            if w <= 0 || h <= 0 {
                w = GetSystemMetrics(SM_CXSCREEN).max(1);
                h = GetSystemMetrics(SM_CYSCREEN).max(1);
                x = 0;
                y = 0;
            }
            (x, y, w, h)
        }
    }

    unsafe extern "system" fn wnd_proc(
        hwnd: HWND,
        msg: u32,
        wparam: WPARAM,
        lparam: LPARAM,
    ) -> LRESULT {
        match msg {
            WM_ERASEBKGND => 1,
            WM_PAINT => {
                let mut ps: PAINTSTRUCT = zeroed();
                let hdc = BeginPaint(hwnd, &mut ps);
                if let Ok(data) = state().lock() {
                    let w = data.width.max(1);
                    let h = data.height.max(1);
                    let mem_dc = CreateCompatibleDC(hdc);
                    let mem_bmp = CreateCompatibleBitmap(hdc, w, h);
                    let old_bmp = SelectObject(mem_dc, mem_bmp);

                    let bg_brush = CreateSolidBrush(BG_KEY);
                    let rc = windows_sys::Win32::Foundation::RECT {
                        left: 0,
                        top: 0,
                        right: w,
                        bottom: h,
                    };
                    FillRect(mem_dc, &rc, bg_brush);
                    DeleteObject(bg_brush);

                    if super::is_enabled() {
                        let now = Instant::now();
                        if data.trail.len() >= 2 {
                            for i in 1..data.trail.len() {
                                let p0 = &data.trail[i - 1];
                                let p1 = &data.trail[i];
                                let age = now.duration_since(p1.ts).as_secs_f64();
                                let life = (1.0 - age / TRAIL_MAX_AGE_S).clamp(0.0, 1.0);
                                let stroke_w =
                                    (MIN_STROKE_W + (MAX_STROKE_W - MIN_STROKE_W) * life)
                                        .round()
                                        .max(1.0) as i32;
                                let g = (145.0 * (1.0 - life) + 12.0 * life).round() as u8;
                                let b = (155.0 * (1.0 - life) + 28.0 * life).round() as u8;
                                let pen = CreatePen(PS_SOLID, stroke_w, rgb(255, g, b));
                                let old_pen = SelectObject(mem_dc, pen);
                                MoveToEx(
                                    mem_dc,
                                    p0.x - data.origin_x,
                                    p0.y - data.origin_y,
                                    std::ptr::null_mut(),
                                );
                                LineTo(mem_dc, p1.x - data.origin_x, p1.y - data.origin_y);
                                SelectObject(mem_dc, old_pen);
                                DeleteObject(pen);
                            }
                        }

                        // Vivid red head dot centered on cursor tip
                        let hx = data.cursor_x - data.origin_x;
                        let hy = data.cursor_y - data.origin_y;
                        let head_brush = CreateSolidBrush(rgb(255, 0, 21));
                        let old_brush = SelectObject(mem_dc, head_brush);
                        let old_pen = SelectObject(mem_dc, GetStockObject(NULL_PEN));
                        Ellipse(
                            mem_dc,
                            hx - HEAD_RADIUS,
                            hy - HEAD_RADIUS,
                            hx + HEAD_RADIUS,
                            hy + HEAD_RADIUS,
                        );
                        SelectObject(mem_dc, old_pen);
                        SelectObject(mem_dc, old_brush);
                        DeleteObject(head_brush);
                    }

                    BitBlt(hdc, 0, 0, w, h, mem_dc, 0, 0, SRCCOPY);
                    SelectObject(mem_dc, old_bmp);
                    DeleteObject(mem_bmp);
                    DeleteDC(mem_dc);
                }
                EndPaint(hwnd, &ps);
                0
            }
            _ => DefWindowProcW(hwnd, msg, wparam, lparam),
        }
    }

    pub fn ensure_started() {
        if THREAD_STARTED.swap(true, Ordering::SeqCst) {
            return;
        }
        STOP_FLAG.store(false, Ordering::SeqCst);
        std::thread::Builder::new()
            .name("laser-overlay-win".into())
            .spawn(|| unsafe {
                let hinstance = GetModuleHandleW(std::ptr::null());
                let class_name: Vec<u16> = "SlideCommanderLaserOverlay\0".encode_utf16().collect();
                let mut wc: WNDCLASSW = zeroed();
                wc.lpfnWndProc = Some(wnd_proc);
                wc.hInstance = hinstance;
                wc.lpszClassName = class_name.as_ptr();
                RegisterClassW(&wc);

                let (vx, vy, vw, vh) = virtual_screen();
                if let Ok(mut data) = state().lock() {
                    data.origin_x = vx;
                    data.origin_y = vy;
                    data.width = vw;
                    data.height = vh;
                }

                let ex_style = WS_EX_LAYERED
                    | WS_EX_TRANSPARENT
                    | WS_EX_TOPMOST
                    | WS_EX_TOOLWINDOW
                    | WS_EX_NOACTIVATE;
                let hwnd = CreateWindowExW(
                    ex_style,
                    class_name.as_ptr(),
                    class_name.as_ptr(),
                    WS_POPUP,
                    vx,
                    vy,
                    vw,
                    vh,
                    std::ptr::null_mut(),
                    std::ptr::null_mut(),
                    hinstance,
                    std::ptr::null(),
                );
                if hwnd.is_null() {
                    THREAD_STARTED.store(false, Ordering::SeqCst);
                    return;
                }
                SetLayeredWindowAttributes(hwnd, BG_KEY, 255, LWA_COLORKEY);

                let mut visible = false;
                let mut msg: MSG = zeroed();

                while !STOP_FLAG.load(Ordering::Relaxed) {
                    while PeekMessageW(&mut msg, std::ptr::null_mut(), 0, 0, PM_REMOVE) != 0 {
                        TranslateMessage(&msg);
                        DispatchMessageW(&msg);
                    }

                    let enabled = super::is_enabled();
                    if enabled {
                        let (vx, vy, vw, vh) = virtual_screen();
                        let mut pt: POINT = zeroed();
                        GetCursorPos(&mut pt);
                        let now = Instant::now();

                        let mut needs_resize = false;
                        if let Ok(mut data) = state().lock() {
                            if data.origin_x != vx
                                || data.origin_y != vy
                                || data.width != vw
                                || data.height != vh
                            {
                                data.origin_x = vx;
                                data.origin_y = vy;
                                data.width = vw;
                                data.height = vh;
                                needs_resize = true;
                            }
                            data.cursor_x = pt.x;
                            data.cursor_y = pt.y;
                            let push = match data.trail.back() {
                                Some(last) => last.x != pt.x || last.y != pt.y,
                                None => true,
                            };
                            if push {
                                data.trail.push_back(TrailPoint {
                                    x: pt.x,
                                    y: pt.y,
                                    ts: now,
                                });
                            }
                            while let Some(front) = data.trail.front() {
                                if now.duration_since(front.ts).as_secs_f64() > TRAIL_MAX_AGE_S {
                                    data.trail.pop_front();
                                } else {
                                    break;
                                }
                            }
                        }

                        if needs_resize || !visible {
                            SetWindowPos(
                                hwnd,
                                HWND_TOPMOST,
                                vx,
                                vy,
                                vw,
                                vh,
                                SWP_NOACTIVATE | SWP_SHOWWINDOW,
                            );
                            visible = true;
                        }
                        InvalidateRect(hwnd, std::ptr::null(), 0);
                    } else if visible {
                        if let Ok(mut data) = state().lock() {
                            data.trail.clear();
                        }
                        SetWindowPos(
                            hwnd,
                            HWND_TOPMOST,
                            0,
                            0,
                            0,
                            0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_HIDEWINDOW,
                        );
                        visible = false;
                    }

                    std::thread::sleep(Duration::from_millis(POLL_MS));
                }

                DestroyWindow(hwnd);
                THREAD_STARTED.store(false, Ordering::SeqCst);
            })
            .ok();
    }

    pub fn stop() {
        STOP_FLAG.store(true, Ordering::SeqCst);
    }
}

pub fn set_enabled(enabled: bool) -> bool {
    #[cfg(target_os = "linux")]
    {
        match gnome_set_enabled(enabled) {
            Some(state) => {
                LASER_ENABLED.store(state, Ordering::Relaxed);
                state
            }
            None => {
                LASER_ENABLED.store(false, Ordering::Relaxed);
                false
            }
        }
    }
    #[cfg(target_os = "windows")]
    {
        LASER_ENABLED.store(enabled, Ordering::Relaxed);
        if enabled {
            win_overlay::ensure_started();
        }
        enabled
    }
    #[cfg(not(any(target_os = "linux", target_os = "windows")))]
    {
        LASER_ENABLED.store(enabled, Ordering::Relaxed);
        enabled
    }
}

pub fn toggle() -> bool {
    set_enabled(!is_enabled())
}

pub fn stop() {
    if is_enabled() {
        let _ = set_enabled(false);
    }
}

pub fn shutdown() {
    stop();
    #[cfg(target_os = "windows")]
    win_overlay::stop();
}
