use serde::Serialize;
use std::io::Read;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

#[derive(Debug, Clone, Serialize)]
pub struct AdbDevice {
    pub serial: String,
    pub state: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct AdbReverseResult {
    pub ok: bool,
    pub url: String,
    pub serial: Option<String>,
    pub message: String,
    pub adb_path: Option<String>,
}

fn adb_exe_name() -> &'static str {
    if cfg!(windows) {
        "adb.exe"
    } else {
        "adb"
    }
}

fn is_usable_file(path: &Path) -> bool {
    path.is_file()
}

/// Strip Windows verbatim prefix (`\\?\`) so `adb.exe` reliably resolves sibling DLLs.
#[cfg(any(windows, test))]
fn strip_windows_verbatim(raw: &str) -> String {
    if let Some(rest) = raw.strip_prefix(r"\\?\UNC\") {
        format!(r"\\{}", rest)
    } else if let Some(rest) = raw.strip_prefix(r"\\?\") {
        rest.to_string()
    } else {
        raw.to_string()
    }
}

fn normalize_adb_path(path: PathBuf) -> PathBuf {
    #[cfg(windows)]
    {
        if let Some(s) = path.to_str() {
            return PathBuf::from(strip_windows_verbatim(s));
        }
    }
    path
}

pub fn find_adb(resource_dir: Option<&Path>) -> Option<PathBuf> {
    let exe = adb_exe_name();

    // 1. Bundled adb inside installer resources (Opsi 2B — true offline USB).
    if let Some(res) = resource_dir {
        let bundled = normalize_adb_path(res.join("adb").join(exe));
        if is_usable_file(&bundled) {
            return Some(bundled);
        }
        let bundled_flat = normalize_adb_path(res.join(exe));
        if is_usable_file(&bundled_flat) {
            return Some(bundled_flat);
        }
    }

    // 2. Adjacent to executable (portable / dev builds).
    if let Ok(cur_exe) = std::env::current_exe() {
        if let Some(parent) = cur_exe.parent() {
            let adj = parent.join("adb").join(exe);
            if is_usable_file(&adj) {
                return Some(adj);
            }
            let adj_res = parent.join("resources").join("adb").join(exe);
            if is_usable_file(&adj_res) {
                return Some(adj_res);
            }
        }
    }

    // 3. System PATH.
    if let Some(path_var) = std::env::var_os("PATH") {
        for dir in std::env::split_paths(&path_var) {
            let cand = dir.join(exe);
            if is_usable_file(&cand) {
                return Some(cand);
            }
        }
    }

    // 4. Common Android SDK locations.
    for env_key in ["ANDROID_HOME", "ANDROID_SDK_ROOT"] {
        if let Some(val) = std::env::var_os(env_key) {
            let cand = PathBuf::from(val).join("platform-tools").join(exe);
            if is_usable_file(&cand) {
                return Some(cand);
            }
        }
    }

    if let Some(home) = std::env::var_os("HOME").or_else(|| std::env::var_os("USERPROFILE")) {
        let home = PathBuf::from(home);
        for rel in [
            "Android/Sdk/platform-tools",
            "Library/Android/sdk/platform-tools",
        ] {
            let cand = home.join(rel).join(exe);
            if is_usable_file(&cand) {
                return Some(cand);
            }
        }
    }

    if let Some(local_app) = std::env::var_os("LOCALAPPDATA") {
        let cand = PathBuf::from(local_app)
            .join("Android")
            .join("Sdk")
            .join("platform-tools")
            .join(exe);
        if is_usable_file(&cand) {
            return Some(cand);
        }
    }

    None
}

const ADB_TIMEOUT: Duration = Duration::from_secs(8);

fn configure_adb_command(cmd: &mut Command) {
    cmd.stdin(Stdio::null());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
}

/// Start the ADB daemon with stdio detached from any pipes so `adb fork-server`
/// on Windows never holds our stdout/stderr handles open.
fn ensure_adb_server(adb_path: &Path) {
    if !cfg!(windows) {
        return;
    }
    let mut cmd = Command::new(adb_path);
    cmd.arg("start-server")
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    configure_adb_command(&mut cmd);
    if let Ok(mut child) = cmd.spawn() {
        let deadline = Instant::now() + ADB_TIMEOUT;
        loop {
            match child.try_wait() {
                Ok(Some(_)) => break,
                Ok(None) if Instant::now() < deadline => {
                    std::thread::sleep(Duration::from_millis(40));
                }
                _ => {
                    let _ = child.kill();
                    let _ = child.wait();
                    break;
                }
            }
        }
    }
}

fn run_adb(adb_path: &Path, args: &[&str]) -> Result<std::process::Output, String> {
    if !matches!(args.first().copied(), Some("start-server" | "kill-server")) {
        ensure_adb_server(adb_path);
    }

    let mut cmd = Command::new(adb_path);
    cmd.args(args)
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    configure_adb_command(&mut cmd);

    let mut child = cmd
        .spawn()
        .map_err(|e| format!("Failed to run adb ({}): {}", adb_path.display(), e))?;

    let stdout_pipe = child.stdout.take();
    let stderr_pipe = child.stderr.take();

    let stdout_reader = std::thread::spawn(move || {
        let mut buf = Vec::new();
        if let Some(mut out) = stdout_pipe {
            let _ = out.read_to_end(&mut buf);
        }
        buf
    });
    let stderr_reader = std::thread::spawn(move || {
        let mut buf = Vec::new();
        if let Some(mut err) = stderr_pipe {
            let _ = err.read_to_end(&mut buf);
        }
        buf
    });

    let deadline = Instant::now() + ADB_TIMEOUT;
    let status = loop {
        match child.try_wait() {
            Ok(Some(st)) => break st,
            Ok(None) if Instant::now() < deadline => {
                std::thread::sleep(Duration::from_millis(25));
            }
            Ok(None) => {
                let _ = child.kill();
                let _ = child.wait();
                let _ = stdout_reader.join();
                let _ = stderr_reader.join();
                return Err(format!(
                    "adb {} timed out after {}s",
                    args.join(" "),
                    ADB_TIMEOUT.as_secs()
                ));
            }
            Err(e) => {
                let _ = child.kill();
                let _ = child.wait();
                return Err(format!("Failed waiting for adb: {}", e));
            }
        }
    };

    let stdout = stdout_reader.join().unwrap_or_default();
    let stderr = stderr_reader.join().unwrap_or_default();
    Ok(std::process::Output {
        status,
        stdout,
        stderr,
    })
}

pub fn parse_devices_output(output: &str) -> Vec<AdbDevice> {
    let mut devices = Vec::new();
    let mut in_list = false;
    for raw in output.lines() {
        let line = raw.trim();
        if line.is_empty() || line.starts_with('*') {
            continue;
        }
        if line.to_lowercase().starts_with("list of devices") {
            in_list = true;
            continue;
        }
        if !in_list {
            continue;
        }
        let mut parts = line.split_whitespace();
        if let (Some(serial), Some(state)) = (parts.next(), parts.next()) {
            devices.push(AdbDevice {
                serial: serial.to_string(),
                state: state.to_string(),
            });
        }
    }
    devices
}

pub fn list_devices(resource_dir: Option<&Path>) -> Result<Vec<AdbDevice>, String> {
    let adb = find_adb(resource_dir).ok_or_else(|| {
        "adb not found. Bundle platform-tools adb or install Android Platform Tools.".to_string()
    })?;
    let out = run_adb(&adb, &["devices"])?;
    if !out.status.success() {
        let err = String::from_utf8_lossy(&out.stderr).trim().to_string();
        let fallback = String::from_utf8_lossy(&out.stdout).trim().to_string();
        let detail = if !err.is_empty() { err } else { fallback };
        return Err(format!("adb devices failed: {}", detail));
    }
    Ok(parse_devices_output(&String::from_utf8_lossy(&out.stdout)))
}

pub fn setup_reverse(
    port: u16,
    serial: Option<&str>,
    resource_dir: Option<&Path>,
) -> AdbReverseResult {
    let Some(adb) = find_adb(resource_dir) else {
        return AdbReverseResult {
            ok: false,
            url: String::new(),
            serial: None,
            message: "adb not found. Ensure adb is bundled or installed on PATH.".to_string(),
            adb_path: None,
        };
    };
    let adb_str = adb.to_string_lossy().to_string();

    let out = match run_adb(&adb, &["devices"]) {
        Ok(o) if o.status.success() => o,
        Ok(o) => {
            let msg = String::from_utf8_lossy(&o.stderr).trim().to_string();
            return AdbReverseResult {
                ok: false,
                url: String::new(),
                serial: None,
                message: format!("adb devices failed: {}", msg),
                adb_path: Some(adb_str),
            };
        }
        Err(e) => {
            return AdbReverseResult {
                ok: false,
                url: String::new(),
                serial: None,
                message: e,
                adb_path: Some(adb_str),
            };
        }
    };

    let devices = parse_devices_output(&String::from_utf8_lossy(&out.stdout));
    let target_serial = if let Some(req) = serial {
        match devices.iter().find(|d| d.serial == req) {
            None => {
                return AdbReverseResult {
                    ok: false,
                    url: String::new(),
                    serial: None,
                    message: format!(
                        "Device '{}' not found. Check USB cable and USB Debugging.",
                        req
                    ),
                    adb_path: Some(adb_str),
                };
            }
            Some(d) if d.state != "device" => {
                let hint = if d.state == "unauthorized" {
                    " Unlock phone and tap 'Allow' for USB Debugging."
                } else {
                    ""
                };
                return AdbReverseResult {
                    ok: false,
                    url: String::new(),
                    serial: None,
                    message: format!("Device '{}' is '{}'.{}", req, d.state, hint),
                    adb_path: Some(adb_str),
                };
            }
            Some(d) => d.serial.clone(),
        }
    } else {
        let authorized: Vec<&AdbDevice> = devices.iter().filter(|d| d.state == "device").collect();
        if authorized.is_empty() {
            let msg = if devices.iter().any(|d| d.state == "unauthorized") {
                "Android device is unauthorized. Unlock phone and tap 'Allow' for USB Debugging."
                    .to_string()
            } else if devices.iter().any(|d| d.state == "offline") {
                "Android device is offline. Unplug and reconnect the USB cable.".to_string()
            } else {
                "No Android device detected. Connect via USB and enable USB Debugging.".to_string()
            };
            return AdbReverseResult {
                ok: false,
                url: String::new(),
                serial: None,
                message: msg,
                adb_path: Some(adb_str),
            };
        }
        if authorized.len() > 1 {
            let joined = authorized
                .iter()
                .map(|d| d.serial.as_str())
                .collect::<Vec<_>>()
                .join(", ");
            return AdbReverseResult {
                ok: false,
                url: String::new(),
                serial: None,
                message: format!(
                    "Multiple Android devices detected ({}). Select one in the dropdown.",
                    joined
                ),
                adb_path: Some(adb_str),
            };
        }
        authorized[0].serial.clone()
    };

    let mapping = format!("tcp:{}", port);
    match run_adb(&adb, &["-s", &target_serial, "reverse", &mapping, &mapping]) {
        Ok(o) if o.status.success() => AdbReverseResult {
            ok: true,
            url: format!("http://127.0.0.1:{}", port),
            serial: Some(target_serial.clone()),
            message: format!("Forwarded {} on device '{}'.", mapping, target_serial),
            adb_path: Some(adb_str),
        },
        Ok(o) => {
            let err = String::from_utf8_lossy(&o.stderr).trim().to_string();
            let stdout = String::from_utf8_lossy(&o.stdout).trim().to_string();
            let detail = if !err.is_empty() { err } else { stdout };
            AdbReverseResult {
                ok: false,
                url: String::new(),
                serial: Some(target_serial.clone()),
                message: format!("adb reverse failed for '{}': {}", target_serial, detail),
                adb_path: Some(adb_str),
            }
        }
        Err(e) => AdbReverseResult {
            ok: false,
            url: String::new(),
            serial: Some(target_serial),
            message: e,
            adb_path: Some(adb_str),
        },
    }
}

pub fn remove_reverse(port: u16, serial: Option<&str>, adb_path: Option<&str>) {
    let resolved = adb_path
        .map(PathBuf::from)
        .filter(|p| p.is_file())
        .or_else(|| find_adb(None));
    let Some(adb) = resolved else {
        return;
    };
    let mapping = format!("tcp:{}", port);
    if let Some(s) = serial {
        let _ = run_adb(&adb, &["-s", s, "reverse", "--remove", &mapping]);
    } else {
        let _ = run_adb(&adb, &["reverse", "--remove", &mapping]);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_adb_devices_output() {
        let raw = "\
* daemon not running; starting now at tcp:5037
* daemon started successfully
List of devices attached
R58M123456A\tdevice
emulator-5554\toffline
";
        let list = parse_devices_output(raw);
        assert_eq!(list.len(), 2);
        assert_eq!(list[0].serial, "R58M123456A");
        assert_eq!(list[0].state, "device");
        assert_eq!(list[1].serial, "emulator-5554");
        assert_eq!(list[1].state, "offline");
    }

    #[test]
    fn strips_windows_verbatim_prefix() {
        assert_eq!(
            strip_windows_verbatim(r"\\?\C:\Program Files\SlideCommander\adb\adb.exe"),
            r"C:\Program Files\SlideCommander\adb\adb.exe"
        );
        assert_eq!(
            strip_windows_verbatim(r"\\?\UNC\server\share\adb.exe"),
            r"\\server\share\adb.exe"
        );
        assert_eq!(strip_windows_verbatim("/usr/bin/adb"), "/usr/bin/adb");
    }
}
