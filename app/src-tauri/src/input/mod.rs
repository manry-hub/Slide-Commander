mod enigo_backend;
#[cfg(target_os = "linux")]
mod uinput;

use std::sync::Mutex;

/// Convert SlideCommander scroll delta (`dy > 0` = scroll up / zoom in)
/// to Enigo's vertical axis convention (`length > 0` = scroll down).
pub fn enigo_scroll_delta(dy: i32) -> i32 {
    -dy
}

pub fn backend_name() -> &'static str {
    if use_uinput() {
        "evdev UInput"
    } else {
        "Enigo (OS native)"
    }
}

pub fn use_uinput() -> bool {
    #[cfg(target_os = "linux")]
    {
        if let Ok(v) = std::env::var("SLIDECOMMANDER_KEYBOARD_BACKEND") {
            let low = v.trim().to_lowercase();
            if low == "uinput" {
                return true;
            }
            if low == "enigo" || low == "x11" {
                return false;
            }
        }
        let session = std::env::var("XDG_SESSION_TYPE")
            .unwrap_or_default()
            .to_lowercase();
        session == "wayland"
            || std::env::var_os("WAYLAND_DISPLAY").is_some()
            || std::env::var_os("DISPLAY").is_none()
    }
    #[cfg(not(target_os = "linux"))]
    {
        false
    }
}

pub struct InputController {
    #[cfg(target_os = "linux")]
    uinput: uinput::UInputBackend,
    enigo: enigo_backend::EnigoBackend,
}

// Both backends are guarded by a Mutex and only accessed one thread at a time.
unsafe impl Send for InputController {}

impl InputController {
    pub fn new() -> Self {
        Self {
            #[cfg(target_os = "linux")]
            uinput: uinput::UInputBackend::new(),
            enigo: enigo_backend::EnigoBackend::new(),
        }
    }

    pub fn warmup(&mut self) {
        if use_uinput() {
            #[cfg(target_os = "linux")]
            self.uinput.warmup();
        } else {
            self.enigo.warmup();
        }
    }

    pub fn execute_command(&mut self, action: &str) -> Result<(), String> {
        if action == "pause" {
            return Ok(());
        }
        if use_uinput() {
            #[cfg(target_os = "linux")]
            return self.uinput.execute_command(action);
        }
        self.enigo.execute_command(action)
    }

    pub fn move_mouse(&mut self, dx: i32, dy: i32) {
        if dx == 0 && dy == 0 {
            return;
        }
        if use_uinput() {
            #[cfg(target_os = "linux")]
            {
                self.uinput.move_mouse(dx, dy);
                return;
            }
        }
        self.enigo.move_mouse(dx, dy);
    }

    pub fn click_mouse(&mut self, button: &str) {
        if use_uinput() {
            #[cfg(target_os = "linux")]
            {
                self.uinput.click_mouse(button);
                return;
            }
        }
        self.enigo.click_mouse(button);
    }

    pub fn set_mouse_button(&mut self, button: &str, down: bool) {
        if use_uinput() {
            #[cfg(target_os = "linux")]
            {
                self.uinput.set_mouse_button(button, down);
                return;
            }
        }
        self.enigo.set_mouse_button(button, down);
    }

    pub fn scroll_mouse(&mut self, dy: i32) {
        if dy == 0 {
            return;
        }
        if use_uinput() {
            #[cfg(target_os = "linux")]
            {
                self.uinput.scroll_mouse(dy);
                return;
            }
        }
        self.enigo.scroll_mouse(dy);
    }

    pub fn zoom_mouse(&mut self, dy: i32) {
        if dy == 0 {
            return;
        }
        if use_uinput() {
            #[cfg(target_os = "linux")]
            {
                self.uinput.zoom_mouse(dy);
                return;
            }
        }
        self.enigo.zoom_mouse(dy);
    }

    pub fn press_key(&mut self, key: &str) {
        if use_uinput() {
            #[cfg(target_os = "linux")]
            {
                self.uinput.press_key(key);
                return;
            }
        }
        self.enigo.press_key(key);
    }

    pub fn type_text(&mut self, text: &str) {
        if text.is_empty() {
            return;
        }
        if use_uinput() {
            #[cfg(target_os = "linux")]
            {
                self.uinput.type_text(text);
                return;
            }
        }
        self.enigo.type_text(text);
    }
}

pub struct SharedInput(pub Mutex<InputController>);

impl Default for SharedInput {
    fn default() -> Self {
        Self(Mutex::new(InputController::new()))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn enigo_scroll_inverts_dy_for_up_and_zoom_in() {
        assert_eq!(enigo_scroll_delta(3), -3);
        assert_eq!(enigo_scroll_delta(-2), 2);
        assert_eq!(enigo_scroll_delta(0), 0);
    }
}
