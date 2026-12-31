"""
Pure helper functions for SlideCommander's desktop launcher GUI (`gui.py`).

Kept separate from Tkinter UI code so mode hints, dropdown formatting/parsing,
and QR image generation stay focused and independently testable.
"""

from __future__ import annotations

from typing import Optional

import server

MODE_LABELS: dict[str, str] = {
    "wifi": "Wi-Fi LAN",
    "hotspot": "Hotspot",
    "usb": "USB (Android)",
}

MODE_HINTS: dict[str, str] = {
    "wifi": "Connect phone & laptop to the same Wi-Fi, then scan the QR code.",
    "hotspot": "Turn on phone hotspot and connect laptop (works offline without mobile data).",
    "usb": "Enable USB Debugging on Android, plug in USB, and allow the prompt on phone.",
}


def build_mode_hint(mode: str) -> str:
    """Return a concise one-line helper tip for the selected connection mode."""
    return MODE_HINTS.get(mode, MODE_HINTS["wifi"])


def format_interface_option(iface: str, ip: str, mark_hotspot: bool = False) -> str:
    """Format a `(interface, ip)` entry for the dropdown selector."""
    tag = " [Hotspot]" if mark_hotspot and server.is_hotspot_candidate(iface, ip) else ""
    return f"{ip}  ({iface}){tag}"


def parse_interface_option(label: str) -> Optional[str]:
    """Extract the IPv4 address from a dropdown label created by `format_interface_option`."""
    token = label.strip().split(" ", 1)[0]
    if not token or "." not in token:
        return None
    return token


def format_device_option(serial: str, state: str) -> str:
    """Format an ADB `(serial, state)` tuple for the dropdown selector."""
    return f"{serial}  ({state})"


def parse_device_option(label: str) -> Optional[str]:
    """Extract the ADB serial from a dropdown label created by `format_device_option`."""
    token = label.strip().split(" ", 1)[0]
    return token or None


def make_qr_image(url: str, size: int = 216):
    """Return a crisp RGB Pillow Image containing the QR code for *url*."""
    import qrcode
    import qrcode.constants
    from PIL import Image

    qr = qrcode.QRCode(
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#111318", back_color="#FFFFFF").convert("RGB")
    if img.size != (size, size):
        img = img.resize((size, size), Image.Resampling.NEAREST)
    return img
