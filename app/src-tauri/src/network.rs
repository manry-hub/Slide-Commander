use serde::Serialize;
use std::collections::HashSet;
use std::net::{IpAddr, Ipv4Addr, UdpSocket};

const HOTSPOT_PREFIXES: &[&str] = &[
    "192.168.43.",  // Android hotspot (classic)
    "192.168.137.", // Windows Mobile Hotspot
    "172.20.10.",   // iOS Personal Hotspot
    "10.42.0.",     // Linux NetworkManager hotspot
];

const VIRTUAL_IFACE_PREFIXES: &[&str] = &[
    "lo",
    "docker",
    "br-",
    "veth",
    "vethernet",
    "virbr",
    "vmnet",
    "vmware",
    "vboxnet",
    "virtualbox",
    "hyper-v",
    "tailscale",
    "tun",
    "tap",
    "wg",
];

#[cfg(any(target_os = "windows", test))]
const VIRTUAL_DESC_KEYWORDS: &[&str] = &[
    "virtualbox",
    "vmware",
    "hyper-v",
    "vethernet",
    "tap-windows",
    "wintun",
    "tailscale",
    "zerotier",
    "wireguard",
    "npcap",
    "km-test",
    "loopback",
    "tunnel",
];

#[derive(Debug, Clone, Serialize)]
pub struct NetworkInterface {
    pub iface: String,
    pub ip: String,
    pub is_hotspot: bool,
}

pub fn is_hotspot_candidate(iface: &str, ip: &str) -> bool {
    let lower = iface.to_lowercase();
    if lower.starts_with("ap")
        || lower.starts_with("softap")
        || lower.starts_with("hotspot")
        || lower.contains("wi-fi direct")
        || lower.contains("local area connection*")
    {
        return true;
    }
    HOTSPOT_PREFIXES.iter().any(|p| ip.starts_with(p))
}

pub fn is_virtual_iface(iface: &str) -> bool {
    let lower = iface.to_lowercase();
    VIRTUAL_IFACE_PREFIXES.iter().any(|p| lower.starts_with(p))
}

#[cfg(any(target_os = "windows", test))]
pub fn is_virtual_description(desc: &str) -> bool {
    let lower = desc.to_lowercase();
    // Windows Mobile Hotspot uses "Microsoft Wi-Fi Direct Virtual Adapter".
    if lower.contains("wi-fi direct") {
        return false;
    }
    VIRTUAL_DESC_KEYWORDS.iter().any(|kw| lower.contains(kw))
}

#[cfg(target_os = "windows")]
unsafe fn wide_ptr_to_string(ptr: *const u16) -> String {
    if ptr.is_null() {
        return String::new();
    }
    let mut len = 0usize;
    while *ptr.add(len) != 0 {
        len += 1;
    }
    String::from_utf16_lossy(std::slice::from_raw_parts(ptr, len))
}

#[cfg(target_os = "windows")]
fn windows_virtual_adapters() -> HashSet<String> {
    use windows_sys::Win32::Foundation::{ERROR_BUFFER_OVERFLOW, ERROR_SUCCESS};
    use windows_sys::Win32::NetworkManagement::IpHelper::{
        GetAdaptersAddresses, GAA_FLAG_SKIP_ANYCAST, GAA_FLAG_SKIP_DNS_SERVER,
        GAA_FLAG_SKIP_MULTICAST, IP_ADAPTER_ADDRESSES_LH,
    };
    use windows_sys::Win32::Networking::WinSock::AF_INET;

    const IF_TYPE_SOFTWARE_LOOPBACK: u32 = 24;
    const IF_TYPE_TUNNEL: u32 = 131;

    let flags =
        GAA_FLAG_SKIP_ANYCAST | GAA_FLAG_SKIP_MULTICAST | GAA_FLAG_SKIP_DNS_SERVER;
    let mut size: u32 = 16 * 1024;
    let mut buf = vec![0u8; size as usize];

    for _ in 0..3 {
        let rc = unsafe {
            GetAdaptersAddresses(
                AF_INET as u32,
                flags,
                std::ptr::null(),
                buf.as_mut_ptr() as *mut IP_ADAPTER_ADDRESSES_LH,
                &mut size,
            )
        };
        if rc == ERROR_BUFFER_OVERFLOW {
            buf.resize(size as usize, 0);
            continue;
        }
        if rc != ERROR_SUCCESS {
            return HashSet::new();
        }

        let mut out = HashSet::new();
        let mut ptr = buf.as_ptr() as *const IP_ADAPTER_ADDRESSES_LH;
        while !ptr.is_null() {
            let adapter = unsafe { &*ptr };
            let friendly = unsafe { wide_ptr_to_string(adapter.FriendlyName) };
            let desc = unsafe { wide_ptr_to_string(adapter.Description) };
            let is_virtual_type = matches!(
                adapter.IfType,
                IF_TYPE_SOFTWARE_LOOPBACK | IF_TYPE_TUNNEL
            );
            if !friendly.is_empty() && (is_virtual_type || is_virtual_description(&desc)) {
                out.insert(friendly.to_lowercase());
            }
            ptr = adapter.Next;
        }
        return out;
    }

    HashSet::new()
}

#[cfg(not(target_os = "windows"))]
fn windows_virtual_adapters() -> HashSet<String> {
    HashSet::new()
}

fn is_usable_ipv4(ip: Ipv4Addr) -> bool {
    !ip.is_loopback() && !ip.is_link_local() && !ip.is_unspecified()
}

fn udp_probe_ip() -> Option<String> {
    let sock = UdpSocket::bind("0.0.0.0:0").ok()?;
    sock.connect("8.8.8.8:80").ok()?;
    match sock.local_addr().ok()?.ip() {
        IpAddr::V4(v4) if is_usable_ipv4(v4) => Some(v4.to_string()),
        _ => None,
    }
}

pub fn list_local_ips() -> Vec<NetworkInterface> {
    let mut seen = HashSet::new();
    let mut out = Vec::new();
    let probe = udp_probe_ip();
    let win_virtual = windows_virtual_adapters();

    if let Ok(ifaces) = if_addrs::get_if_addrs() {
        for iface in ifaces {
            if is_virtual_iface(&iface.name)
                || win_virtual.contains(&iface.name.to_lowercase())
            {
                continue;
            }
            if let IpAddr::V4(v4) = iface.ip() {
                if !is_usable_ipv4(v4) {
                    continue;
                }
                let ip = v4.to_string();
                if seen.insert(ip.clone()) {
                    let is_hotspot = is_hotspot_candidate(&iface.name, &ip);
                    out.push(NetworkInterface {
                        iface: iface.name,
                        ip,
                        is_hotspot,
                    });
                }
            }
        }
    }

    if let Some(ref p) = probe {
        if seen.insert(p.clone()) {
            let is_hotspot = is_hotspot_candidate("default", p);
            out.push(NetworkInterface {
                iface: "default".to_string(),
                ip: p.clone(),
                is_hotspot,
            });
        }
    }

    out.sort_by_key(|item| {
        let lower = item.iface.to_lowercase();
        let is_probe = if probe.as_deref() == Some(item.ip.as_str()) {
            0
        } else {
            1
        };
        let is_hs = if item.is_hotspot { 0 } else { 1 };
        let is_wifi = if lower.starts_with("wl")
            || lower.starts_with("wi-fi")
            || lower.starts_with("wifi")
            || lower.starts_with("airport")
        {
            0
        } else {
            1
        };
        (is_probe, is_hs, is_wifi, lower)
    });

    out
}

pub fn get_local_ip(prefer_hotspot: bool) -> String {
    let candidates = list_local_ips();
    if prefer_hotspot {
        if let Some(hs) = candidates.iter().find(|c| c.is_hotspot) {
            return hs.ip.clone();
        }
    }
    if let Some(probe) = udp_probe_ip() {
        return probe;
    }
    candidates
        .first()
        .map(|c| c.ip.clone())
        .unwrap_or_else(|| "127.0.0.1".to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn detects_hotspot_candidates() {
        assert!(is_hotspot_candidate("wlan0", "192.168.43.10"));
        assert!(is_hotspot_candidate("Wi-Fi", "192.168.137.1"));
        assert!(is_hotspot_candidate("en0", "172.20.10.3"));
        assert!(is_hotspot_candidate("wlp2s0", "10.42.0.1"));
        assert!(is_hotspot_candidate("ap0", "192.168.50.1"));
        assert!(!is_hotspot_candidate("wlan0", "192.168.1.25"));
    }

    #[test]
    fn filters_virtual_ifaces() {
        assert!(is_virtual_iface("lo"));
        assert!(is_virtual_iface("docker0"));
        assert!(is_virtual_iface("vEthernet (WSL)"));
        assert!(is_virtual_iface("VMware Network Adapter VMnet8"));
        assert!(is_virtual_iface("tailscale0"));
        assert!(!is_virtual_iface("wlan0"));
        assert!(!is_virtual_iface("Wi-Fi"));
    }

    #[test]
    fn filters_windows_virtual_descriptions_but_keeps_hotspot() {
        assert!(is_virtual_description("VirtualBox Host-Only Ethernet Adapter"));
        assert!(is_virtual_description("Hyper-V Virtual Ethernet Adapter"));
        assert!(is_virtual_description("VMware Virtual Ethernet Adapter for VMnet8"));
        assert!(!is_virtual_description("Intel(R) Wi-Fi 6E AX210 160MHz"));
        assert!(!is_virtual_description("Microsoft Wi-Fi Direct Virtual Adapter"));
    }
}
