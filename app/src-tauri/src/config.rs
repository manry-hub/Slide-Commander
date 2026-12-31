use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum ConnectionMode {
    Wifi,
    Hotspot,
    Usb,
}

impl ConnectionMode {
    pub fn as_str(&self) -> &'static str {
        match self {
            ConnectionMode::Wifi => "wifi",
            ConnectionMode::Hotspot => "hotspot",
            ConnectionMode::Usb => "usb",
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AppConfig {
    pub mode: ConnectionMode,
    pub port: u16,
    pub host_ip: Option<String>,
    pub serial: Option<String>,
}

impl Default for AppConfig {
    fn default() -> Self {
        Self {
            mode: ConnectionMode::Wifi,
            port: 5000,
            host_ip: None,
            serial: None,
        }
    }
}

impl AppConfig {
    pub fn validate(&self) -> Result<(), String> {
        if !(1024..=65535).contains(&self.port) {
            return Err(format!(
                "Port must be between 1024 and 65535 (got {})",
                self.port
            ));
        }
        if let Some(ref s) = self.serial {
            if s.trim().is_empty() {
                return Err("ADB device serial must not be blank".to_string());
            }
        }
        if let Some(ref ip) = self.host_ip {
            if ip.trim().is_empty() {
                return Err("Host IP must not be blank".to_string());
            }
        }
        Ok(())
    }

    pub fn bind_host(&self) -> &'static str {
        match self.mode {
            ConnectionMode::Usb => "127.0.0.1",
            ConnectionMode::Wifi | ConnectionMode::Hotspot => "0.0.0.0",
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn default_config_is_valid() {
        let cfg = AppConfig::default();
        assert_eq!(cfg.mode, ConnectionMode::Wifi);
        assert_eq!(cfg.port, 5000);
        assert_eq!(cfg.bind_host(), "0.0.0.0");
        assert!(cfg.validate().is_ok());
    }

    #[test]
    fn usb_binds_loopback_only() {
        let cfg = AppConfig {
            mode: ConnectionMode::Usb,
            port: 8080,
            host_ip: Some("127.0.0.1".into()),
            serial: Some("ABC123".into()),
        };
        assert_eq!(cfg.bind_host(), "127.0.0.1");
        assert!(cfg.validate().is_ok());
    }

    #[test]
    fn rejects_invalid_port() {
        let cfg = AppConfig {
            port: 80,
            ..Default::default()
        };
        assert!(cfg.validate().is_err());
    }
}
