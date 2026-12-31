"""Unit tests for config.py — FR-06, NFR-05."""

import pytest
from config import Config


# ── defaults ──────────────────────────────────────────────────────────────────

def test_default_init():
    cfg = Config()
    assert cfg.port == 5000
    assert cfg.usb is False
    assert cfg.serial is None


# ── valid overrides ───────────────────────────────────────────────────────────

def test_valid_port_override():
    cfg = Config(port=8080)
    assert cfg.port == 8080


def test_valid_port_boundary_low():
    cfg = Config(port=1024)
    assert cfg.port == 1024


def test_valid_port_boundary_high():
    cfg = Config(port=65535)
    assert cfg.port == 65535


# ── port validation errors ────────────────────────────────────────────────────

def test_port_too_high():
    with pytest.raises(ValueError, match="65535"):
        Config(port=99999)


def test_port_too_low():
    with pytest.raises(ValueError, match="1024"):
        Config(port=80)


def test_port_zero():
    with pytest.raises(ValueError):
        Config(port=0)


def test_port_negative():
    with pytest.raises(ValueError):
        Config(port=-1)


def test_port_boundary_just_below_min():
    with pytest.raises(ValueError):
        Config(port=1023)


def test_port_boundary_just_above_max():
    with pytest.raises(ValueError):
        Config(port=65536)


def test_port_as_string_raises():
    with pytest.raises(ValueError, match="integer"):
        Config(port="5000")  # type: ignore[arg-type]


def test_port_as_float_raises():
    with pytest.raises(ValueError, match="integer"):
        Config(port=5000.0)  # type: ignore[arg-type]


def test_port_as_bool_raises():
    # bool is a subclass of int in Python; we explicitly reject it
    with pytest.raises(ValueError, match="integer"):
        Config(port=True)  # type: ignore[arg-type]


# ── property helpers ──────────────────────────────────────────────────────────

def test_server_url_default_port():
    cfg = Config()
    assert cfg.server_url == "http://0.0.0.0:5000"


def test_server_url_custom_port():
    cfg = Config(port=8888)
    assert cfg.server_url == "http://0.0.0.0:8888"


def test_server_url_usb_mode():
    cfg = Config(port=8888, usb=True, serial="ABC123")
    assert cfg.server_url == "http://127.0.0.1:8888"
    assert cfg.serial == "ABC123"
    assert cfg.mode == "usb"


def test_mode_usb_syncs_flag():
    cfg = Config(mode="usb", port=5050)
    assert cfg.usb is True
    assert cfg.server_url == "http://127.0.0.1:5050"


def test_mode_hotspot_and_host_ip():
    cfg = Config(mode="hotspot", host_ip="192.168.43.10")
    assert cfg.mode == "hotspot"
    assert cfg.usb is False
    assert cfg.host_ip == "192.168.43.10"


def test_invalid_mode_raises():
    with pytest.raises(ValueError, match="mode"):
        Config(mode="bluetooth")


def test_blank_host_ip_raises():
    with pytest.raises(ValueError, match="host_ip"):
        Config(host_ip="   ")


def test_serial_blank_raises():
    with pytest.raises(ValueError, match="serial"):
        Config(usb=True, serial="   ")
