"""Unit tests for multi-mode network detection, /api/info, and gui.py helpers."""

from __future__ import annotations

import socket
import threading
import urllib.request
import json
from types import SimpleNamespace
from unittest.mock import patch

import config
import gui
import server


def _addr(ip: str, family=socket.AF_INET):
    return SimpleNamespace(family=family, address=ip)


def _stat(isup: bool = True):
    return SimpleNamespace(isup=isup)


def test_is_hotspot_candidate():
    assert server.is_hotspot_candidate("wlan0", "192.168.43.25")
    assert server.is_hotspot_candidate("wlp2s0", "172.20.10.4")
    assert server.is_hotspot_candidate("wlp2s0", "192.168.137.1")
    assert server.is_hotspot_candidate("wlp2s0", "10.42.0.1")
    assert server.is_hotspot_candidate("ap0", "192.168.50.1")
    assert not server.is_hotspot_candidate("wlan0", "192.168.1.42")


def test_get_local_ip_offline_hotspot_fallback():
    fake_addrs = {
        "lo": [_addr("127.0.0.1")],
        "docker0": [_addr("172.17.0.1")],
        "wlan0": [_addr("192.168.43.105")],
    }
    fake_stats = {k: _stat(True) for k in fake_addrs}
    fake_psutil = SimpleNamespace(
        net_if_addrs=lambda: fake_addrs,
        net_if_stats=lambda: fake_stats,
    )
    with patch.dict("sys.modules", {"psutil": fake_psutil}), \
         patch.object(server, "_udp_probe_ip", return_value=None):
        assert server.get_local_ip() == "192.168.43.105"
        assert server.list_local_ips() == [("wlan0", "192.168.43.105")]


def test_get_local_ip_prefers_hotspot_when_requested():
    fake_addrs = {
        "eth0": [_addr("192.168.1.20")],
        "wlan0": [_addr("192.168.43.88")],
    }
    fake_stats = {k: _stat(True) for k in fake_addrs}
    fake_psutil = SimpleNamespace(
        net_if_addrs=lambda: fake_addrs,
        net_if_stats=lambda: fake_stats,
    )
    with patch.dict("sys.modules", {"psutil": fake_psutil}), \
         patch.object(server, "_udp_probe_ip", return_value="192.168.1.20"):
        assert server.get_local_ip(prefer_hotspot=False) == "192.168.1.20"
        assert server.get_local_ip(prefer_hotspot=True) == "192.168.43.88"


def test_get_local_ip_skips_down_and_link_local():
    fake_addrs = {
        "eth0": [_addr("192.168.1.50")],
        "wlan0": [_addr("169.254.10.2")],
        "vEthernet (WSL)": [_addr("172.28.16.1")],
        "VMware Network Adapter VMnet8": [_addr("192.168.152.1")],
        "eth1": [_addr("10.0.0.5")],
    }
    fake_stats = {k: _stat(k != "eth0") for k in fake_addrs}
    fake_psutil = SimpleNamespace(
        net_if_addrs=lambda: fake_addrs,
        net_if_stats=lambda: fake_stats,
    )
    with patch.dict("sys.modules", {"psutil": fake_psutil}), \
         patch.object(server, "_udp_probe_ip", return_value=None):
        assert server.list_local_ips() == [("eth1", "10.0.0.5")]


def test_server_start_api_info_and_stop():
    # Pick an ephemeral free port in allowed range >= 1024.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    ready = threading.Event()
    ready_info: list[dict] = []
    cfg = config.Config(port=port, mode="usb", host_ip="127.0.0.1")

    def _run():
        with patch.object(server.keyboard, "warmup"):
            server.start_server(cfg, on_ready=lambda info: (ready_info.append(info), ready.set()))

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        assert ready.wait(timeout=3.0), "server did not become ready"
        assert ready_info[0]["mode"] == "usb"
        with opener.open(f"http://127.0.0.1:{port}/api/info", timeout=3) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        assert data["mode"] == "usb"
        assert data["port"] == port
        assert data["usb_url"] == f"http://127.0.0.1:{port}"
    finally:
        server.stop_server()
        t.join(timeout=3.0)
    assert not t.is_alive()

    # Verify clean restart on a new mode (e.g. GUI switching USB -> Hotspot)
    ready2 = threading.Event()
    cfg2 = config.Config(port=port, mode="hotspot", host_ip="192.168.43.10")

    def _run2():
        with patch.object(server.keyboard, "warmup"):
            server.start_server(cfg2, on_ready=lambda _info: ready2.set())

    t2 = threading.Thread(target=_run2, daemon=True)
    t2.start()
    try:
        assert ready2.wait(timeout=3.0), "restarted server did not become ready"
        assert server.get_server_info()["mode"] == "hotspot"
        assert server.get_server_info()["ip"] == "192.168.43.10"
    finally:
        server.stop_server()
        t2.join(timeout=3.0)
    assert not t2.is_alive()


def test_gui_helpers():
    assert "hotspot" in gui.build_mode_hint("hotspot").lower()
    assert "usb" in gui.build_mode_hint("usb").lower()

    iface_lbl = gui.format_interface_option("wlan0", "192.168.43.10", mark_hotspot=True)
    assert "[Hotspot]" in iface_lbl
    assert gui.parse_interface_option(iface_lbl) == "192.168.43.10"
    assert gui.parse_interface_option("no-ip-here") is None

    dev_lbl = gui.format_device_option("R58M123", "device")
    assert gui.parse_device_option(dev_lbl) == "R58M123"

    img = gui.make_qr_image("http://127.0.0.1:5000", size=180)
    assert img.size == (180, 180)
