use enigo::{Axis, Button, Coordinate, Direction, Enigo, Key as EKey, Keyboard, Mouse, Settings};

use super::enigo_scroll_delta;

pub struct EnigoBackend {
    inner: Option<Enigo>,
}

impl EnigoBackend {
    pub fn new() -> Self {
        Self { inner: None }
    }

    pub fn warmup(&mut self) {
        let _ = self.ensure();
    }

    fn ensure(&mut self) -> Result<&mut Enigo, String> {
        if self.inner.is_none() {
            // Enable native relative MOUSEEVENTF_MOVE on Windows so cursor movement
            // crosses multi-monitor setups instead of clamping to primary SM_CXSCREEN.
            let settings = Settings {
                windows_subject_to_mouse_speed_and_acceleration_level: true,
                ..Settings::default()
            };
            let e = Enigo::new(&settings)
                .map_err(|e| format!("Failed to initialize Enigo: {}", e))?;
            self.inner = Some(e);
        }
        Ok(self.inner.as_mut().unwrap())
    }

    pub fn execute_command(&mut self, action: &str) -> Result<(), String> {
        let e = self.ensure()?;
        match action {
            "next" => e.key(EKey::RightArrow, Direction::Click),
            "back" => e.key(EKey::LeftArrow, Direction::Click),
            "first" => e.key(EKey::Home, Direction::Click),
            "last" => e.key(EKey::End, Direction::Click),
            "open" => e.key(EKey::F5, Direction::Click),
            "open_ctrl_f5" => {
                let _ = e.key(EKey::Control, Direction::Press);
                let res = e.key(EKey::F5, Direction::Click);
                let _ = e.key(EKey::Control, Direction::Release);
                res
            }
            "open_canva" => {
                let _ = e.key(EKey::Control, Direction::Press);
                let _ = e.key(EKey::Alt, Direction::Press);
                #[cfg(target_os = "windows")]
                let res = e.key(EKey::P, Direction::Click);
                #[cfg(not(target_os = "windows"))]
                let res = e.key(EKey::Unicode('p'), Direction::Click);
                let _ = e.key(EKey::Alt, Direction::Release);
                let _ = e.key(EKey::Control, Direction::Release);
                res
            }
            "close" => e.key(EKey::Escape, Direction::Click),
            "super" => e.key(EKey::Meta, Direction::Click),
            "alt_tab" => {
                let _ = e.key(EKey::Alt, Direction::Press);
                let res = e.key(EKey::Tab, Direction::Click);
                let _ = e.key(EKey::Alt, Direction::Release);
                res
            }
            _ => return Err(format!("Unknown action '{}'", action)),
        }
        .map_err(|err| err.to_string())
    }

    pub fn move_mouse(&mut self, dx: i32, dy: i32) {
        if let Ok(e) = self.ensure() {
            let _ = e.move_mouse(dx, dy, Coordinate::Rel);
        }
    }

    pub fn click_mouse(&mut self, button: &str) {
        let btn = if button == "right" {
            Button::Right
        } else {
            Button::Left
        };
        if let Ok(e) = self.ensure() {
            let _ = e.button(btn, Direction::Click);
        }
    }

    pub fn set_mouse_button(&mut self, button: &str, down: bool) {
        let btn = if button == "right" {
            Button::Right
        } else {
            Button::Left
        };
        let dir = if down {
            Direction::Press
        } else {
            Direction::Release
        };
        if let Ok(e) = self.ensure() {
            let _ = e.button(btn, dir);
        }
    }

    pub fn scroll_mouse(&mut self, dy: i32) {
        if let Ok(e) = self.ensure() {
            let _ = e.scroll(enigo_scroll_delta(dy), Axis::Vertical);
        }
    }

    pub fn zoom_mouse(&mut self, dy: i32) {
        if let Ok(e) = self.ensure() {
            let _ = e.key(EKey::Control, Direction::Press);
            let _ = e.scroll(enigo_scroll_delta(dy), Axis::Vertical);
            let _ = e.key(EKey::Control, Direction::Release);
        }
    }

    pub fn press_key(&mut self, key: &str) {
        let ek = match key {
            "backspace" => EKey::Backspace,
            "enter" => EKey::Return,
            "tab" => EKey::Tab,
            "escape" => EKey::Escape,
            "space" => EKey::Space,
            "up" => EKey::UpArrow,
            "down" => EKey::DownArrow,
            "left" => EKey::LeftArrow,
            "right" => EKey::RightArrow,
            _ => return,
        };
        if let Ok(e) = self.ensure() {
            let _ = e.key(ek, Direction::Click);
        }
    }

    pub fn type_text(&mut self, text: &str) {
        if let Ok(e) = self.ensure() {
            let _ = e.text(text);
        }
    }
}
