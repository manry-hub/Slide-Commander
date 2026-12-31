use evdev::{
    uinput::{VirtualDevice, VirtualDeviceBuilder},
    AttributeSet, EventType, InputEvent, Key, RelativeAxisType,
};

pub struct UInputBackend {
    kb: Option<VirtualDevice>,
    mouse: Option<VirtualDevice>,
}

impl UInputBackend {
    pub fn new() -> Self {
        Self {
            kb: None,
            mouse: None,
        }
    }

    pub fn warmup(&mut self) {
        let _ = self.ensure_kb();
        let _ = self.ensure_mouse();
    }

    fn ensure_kb(&mut self) -> Result<&mut VirtualDevice, String> {
        if self.kb.is_none() {
            let mut keys = AttributeSet::<Key>::new();
            for code in [
                Key::KEY_RIGHT,
                Key::KEY_LEFT,
                Key::KEY_UP,
                Key::KEY_DOWN,
                Key::KEY_HOME,
                Key::KEY_END,
                Key::KEY_F5,
                Key::KEY_ESC,
                Key::KEY_ENTER,
                Key::KEY_BACKSPACE,
                Key::KEY_TAB,
                Key::KEY_SPACE,
                Key::KEY_LEFTCTRL,
                Key::KEY_LEFTALT,
                Key::KEY_LEFTSHIFT,
                Key::KEY_LEFTMETA,
                Key::KEY_MINUS,
                Key::KEY_EQUAL,
                Key::KEY_LEFTBRACE,
                Key::KEY_RIGHTBRACE,
                Key::KEY_BACKSLASH,
                Key::KEY_SEMICOLON,
                Key::KEY_APOSTROPHE,
                Key::KEY_GRAVE,
                Key::KEY_COMMA,
                Key::KEY_DOT,
                Key::KEY_SLASH,
            ] {
                keys.insert(code);
            }
            for k in [
                Key::KEY_A, Key::KEY_B, Key::KEY_C, Key::KEY_D, Key::KEY_E, Key::KEY_F,
                Key::KEY_G, Key::KEY_H, Key::KEY_I, Key::KEY_J, Key::KEY_K, Key::KEY_L,
                Key::KEY_M, Key::KEY_N, Key::KEY_O, Key::KEY_P, Key::KEY_Q, Key::KEY_R,
                Key::KEY_S, Key::KEY_T, Key::KEY_U, Key::KEY_V, Key::KEY_W, Key::KEY_X,
                Key::KEY_Y, Key::KEY_Z, Key::KEY_0, Key::KEY_1, Key::KEY_2, Key::KEY_3,
                Key::KEY_4, Key::KEY_5, Key::KEY_6, Key::KEY_7, Key::KEY_8, Key::KEY_9,
            ] {
                keys.insert(k);
            }
            let dev = VirtualDeviceBuilder::new()
                .map_err(|e| format!("Failed to open /dev/uinput: {}", e))?
                .name("SlideCommander Virtual Keyboard")
                .with_keys(&keys)
                .map_err(|e| format!("uinput with_keys failed: {}", e))?
                .build()
                .map_err(|e| format!("uinput build failed: {}", e))?;
            std::thread::sleep(std::time::Duration::from_millis(120));
            self.kb = Some(dev);
        }
        Ok(self.kb.as_mut().unwrap())
    }

    fn ensure_mouse(&mut self) -> Result<&mut VirtualDevice, String> {
        if self.mouse.is_none() {
            let mut keys = AttributeSet::<Key>::new();
            keys.insert(Key::BTN_LEFT);
            keys.insert(Key::BTN_RIGHT);
            let mut rel = AttributeSet::<RelativeAxisType>::new();
            rel.insert(RelativeAxisType::REL_X);
            rel.insert(RelativeAxisType::REL_Y);
            rel.insert(RelativeAxisType::REL_WHEEL);
            let dev = VirtualDeviceBuilder::new()
                .map_err(|e| format!("Failed to open /dev/uinput: {}", e))?
                .name("SlideCommander Virtual Mouse")
                .with_keys(&keys)
                .map_err(|e| format!("uinput mouse keys failed: {}", e))?
                .with_relative_axes(&rel)
                .map_err(|e| format!("uinput mouse axes failed: {}", e))?
                .build()
                .map_err(|e| format!("uinput mouse build failed: {}", e))?;
            std::thread::sleep(std::time::Duration::from_millis(120));
            self.mouse = Some(dev);
        }
        Ok(self.mouse.as_mut().unwrap())
    }

    fn key_press(&mut self, key: Key) -> Result<(), String> {
        let dev = self.ensure_kb()?;
        dev.emit(&[InputEvent::new(EventType::KEY, key.code(), 1)])
            .map_err(|e| e.to_string())?;
        std::thread::sleep(std::time::Duration::from_millis(8));
        dev.emit(&[InputEvent::new(EventType::KEY, key.code(), 0)])
            .map_err(|e| e.to_string())?;
        Ok(())
    }

    fn hotkey(&mut self, mods: &[Key], key: Key) -> Result<(), String> {
        let dev = self.ensure_kb()?;
        for m in mods {
            dev.emit(&[InputEvent::new(EventType::KEY, m.code(), 1)])
                .map_err(|e| e.to_string())?;
        }
        std::thread::sleep(std::time::Duration::from_millis(10));
        dev.emit(&[InputEvent::new(EventType::KEY, key.code(), 1)])
            .map_err(|e| e.to_string())?;
        std::thread::sleep(std::time::Duration::from_millis(10));
        dev.emit(&[InputEvent::new(EventType::KEY, key.code(), 0)])
            .map_err(|e| e.to_string())?;
        for m in mods.iter().rev() {
            dev.emit(&[InputEvent::new(EventType::KEY, m.code(), 0)])
                .map_err(|e| e.to_string())?;
        }
        Ok(())
    }

    pub fn execute_command(&mut self, action: &str) -> Result<(), String> {
        match action {
            "next" => self.key_press(Key::KEY_RIGHT),
            "back" => self.key_press(Key::KEY_LEFT),
            "first" => self.key_press(Key::KEY_HOME),
            "last" => self.key_press(Key::KEY_END),
            "open" => self.key_press(Key::KEY_F5),
            "open_ctrl_f5" => self.hotkey(&[Key::KEY_LEFTCTRL], Key::KEY_F5),
            "open_canva" => self.hotkey(&[Key::KEY_LEFTCTRL, Key::KEY_LEFTALT], Key::KEY_P),
            "close" => self.key_press(Key::KEY_ESC),
            "super" => self.key_press(Key::KEY_LEFTMETA),
            "alt_tab" => self.hotkey(&[Key::KEY_LEFTALT], Key::KEY_TAB),
            _ => Err(format!("Unknown action '{}'", action)),
        }
    }

    pub fn move_mouse(&mut self, dx: i32, dy: i32) {
        if let Ok(dev) = self.ensure_mouse() {
            let mut events = Vec::with_capacity(2);
            if dx != 0 {
                events.push(InputEvent::new(
                    EventType::RELATIVE,
                    RelativeAxisType::REL_X.0,
                    dx,
                ));
            }
            if dy != 0 {
                events.push(InputEvent::new(
                    EventType::RELATIVE,
                    RelativeAxisType::REL_Y.0,
                    dy,
                ));
            }
            let _ = dev.emit(&events);
        }
    }

    pub fn click_mouse(&mut self, button: &str) {
        let code = if button == "right" {
            Key::BTN_RIGHT
        } else {
            Key::BTN_LEFT
        };
        if let Ok(dev) = self.ensure_mouse() {
            let _ = dev.emit(&[InputEvent::new(EventType::KEY, code.code(), 1)]);
            std::thread::sleep(std::time::Duration::from_millis(10));
            let _ = dev.emit(&[InputEvent::new(EventType::KEY, code.code(), 0)]);
        }
    }

    pub fn set_mouse_button(&mut self, button: &str, down: bool) {
        let code = if button == "right" {
            Key::BTN_RIGHT
        } else {
            Key::BTN_LEFT
        };
        if let Ok(dev) = self.ensure_mouse() {
            let _ = dev.emit(&[InputEvent::new(
                EventType::KEY,
                code.code(),
                if down { 1 } else { 0 },
            )]);
        }
    }

    pub fn scroll_mouse(&mut self, dy: i32) {
        if let Ok(dev) = self.ensure_mouse() {
            let _ = dev.emit(&[InputEvent::new(
                EventType::RELATIVE,
                RelativeAxisType::REL_WHEEL.0,
                dy,
            )]);
        }
    }

    pub fn zoom_mouse(&mut self, dy: i32) {
        if let Ok(kb) = self.ensure_kb() {
            let _ = kb.emit(&[InputEvent::new(EventType::KEY, Key::KEY_LEFTCTRL.code(), 1)]);
        }
        std::thread::sleep(std::time::Duration::from_millis(10));
        self.scroll_mouse(dy);
        std::thread::sleep(std::time::Duration::from_millis(10));
        if let Ok(kb) = self.ensure_kb() {
            let _ = kb.emit(&[InputEvent::new(EventType::KEY, Key::KEY_LEFTCTRL.code(), 0)]);
        }
    }

    pub fn press_key(&mut self, key: &str) {
        let k = match key {
            "backspace" => Key::KEY_BACKSPACE,
            "enter" => Key::KEY_ENTER,
            "tab" => Key::KEY_TAB,
            "escape" => Key::KEY_ESC,
            "space" => Key::KEY_SPACE,
            "up" => Key::KEY_UP,
            "down" => Key::KEY_DOWN,
            "left" => Key::KEY_LEFT,
            "right" => Key::KEY_RIGHT,
            _ => return,
        };
        let _ = self.key_press(k);
    }

    pub fn type_text(&mut self, text: &str) {
        for ch in text.chars() {
            if let Some((k, shifted)) = char_to_uinput(ch) {
                if shifted {
                    let _ = self.hotkey(&[Key::KEY_LEFTSHIFT], k);
                } else {
                    let _ = self.key_press(k);
                }
                std::thread::sleep(std::time::Duration::from_millis(4));
            }
        }
    }
}

fn char_to_uinput(ch: char) -> Option<(Key, bool)> {
    Some(match ch {
        'a' => (Key::KEY_A, false), 'A' => (Key::KEY_A, true),
        'b' => (Key::KEY_B, false), 'B' => (Key::KEY_B, true),
        'c' => (Key::KEY_C, false), 'C' => (Key::KEY_C, true),
        'd' => (Key::KEY_D, false), 'D' => (Key::KEY_D, true),
        'e' => (Key::KEY_E, false), 'E' => (Key::KEY_E, true),
        'f' => (Key::KEY_F, false), 'F' => (Key::KEY_F, true),
        'g' => (Key::KEY_G, false), 'G' => (Key::KEY_G, true),
        'h' => (Key::KEY_H, false), 'H' => (Key::KEY_H, true),
        'i' => (Key::KEY_I, false), 'I' => (Key::KEY_I, true),
        'j' => (Key::KEY_J, false), 'J' => (Key::KEY_J, true),
        'k' => (Key::KEY_K, false), 'K' => (Key::KEY_K, true),
        'l' => (Key::KEY_L, false), 'L' => (Key::KEY_L, true),
        'm' => (Key::KEY_M, false), 'M' => (Key::KEY_M, true),
        'n' => (Key::KEY_N, false), 'N' => (Key::KEY_N, true),
        'o' => (Key::KEY_O, false), 'O' => (Key::KEY_O, true),
        'p' => (Key::KEY_P, false), 'P' => (Key::KEY_P, true),
        'q' => (Key::KEY_Q, false), 'Q' => (Key::KEY_Q, true),
        'r' => (Key::KEY_R, false), 'R' => (Key::KEY_R, true),
        's' => (Key::KEY_S, false), 'S' => (Key::KEY_S, true),
        't' => (Key::KEY_T, false), 'T' => (Key::KEY_T, true),
        'u' => (Key::KEY_U, false), 'U' => (Key::KEY_U, true),
        'v' => (Key::KEY_V, false), 'V' => (Key::KEY_V, true),
        'w' => (Key::KEY_W, false), 'W' => (Key::KEY_W, true),
        'x' => (Key::KEY_X, false), 'X' => (Key::KEY_X, true),
        'y' => (Key::KEY_Y, false), 'Y' => (Key::KEY_Y, true),
        'z' => (Key::KEY_Z, false), 'Z' => (Key::KEY_Z, true),
        '0' => (Key::KEY_0, false), ')' => (Key::KEY_0, true),
        '1' => (Key::KEY_1, false), '!' => (Key::KEY_1, true),
        '2' => (Key::KEY_2, false), '@' => (Key::KEY_2, true),
        '3' => (Key::KEY_3, false), '#' => (Key::KEY_3, true),
        '4' => (Key::KEY_4, false), '$' => (Key::KEY_4, true),
        '5' => (Key::KEY_5, false), '%' => (Key::KEY_5, true),
        '6' => (Key::KEY_6, false), '^' => (Key::KEY_6, true),
        '7' => (Key::KEY_7, false), '&' => (Key::KEY_7, true),
        '8' => (Key::KEY_8, false), '*' => (Key::KEY_8, true),
        '9' => (Key::KEY_9, false), '(' => (Key::KEY_9, true),
        ' ' => (Key::KEY_SPACE, false),
        '\n' => (Key::KEY_ENTER, false),
        '\t' => (Key::KEY_TAB, false),
        '-' => (Key::KEY_MINUS, false), '_' => (Key::KEY_MINUS, true),
        '=' => (Key::KEY_EQUAL, false), '+' => (Key::KEY_EQUAL, true),
        '[' => (Key::KEY_LEFTBRACE, false), '{' => (Key::KEY_LEFTBRACE, true),
        ']' => (Key::KEY_RIGHTBRACE, false), '}' => (Key::KEY_RIGHTBRACE, true),
        '\\' => (Key::KEY_BACKSLASH, false), '|' => (Key::KEY_BACKSLASH, true),
        ';' => (Key::KEY_SEMICOLON, false), ':' => (Key::KEY_SEMICOLON, true),
        '\'' => (Key::KEY_APOSTROPHE, false), '"' => (Key::KEY_APOSTROPHE, true),
        '`' => (Key::KEY_GRAVE, false), '~' => (Key::KEY_GRAVE, true),
        ',' => (Key::KEY_COMMA, false), '<' => (Key::KEY_COMMA, true),
        '.' => (Key::KEY_DOT, false), '>' => (Key::KEY_DOT, true),
        '/' => (Key::KEY_SLASH, false), '?' => (Key::KEY_SLASH, true),
        _ => return None,
    })
}
