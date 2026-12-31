"""
Central configuration dataclass for SlideCommander.

All runtime settings are held in a single Config instance created by main.py
from CLI arguments and passed to every module. No module mutates Config after
startup; it is effectively immutable once constructed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


VALID_MODES: tuple[str, ...] = ("wifi", "hotspot", "usb")


@dataclass
class Config:
    """Runtime configuration for SlideCommander (FR-06, NFR-05)."""

    port: int = 5000
    usb: bool = False
    serial: Optional[str] = None
    mode: str = "wifi"
    host_ip: Optional[str] = None

    def __post_init__(self) -> None:
        if not isinstance(self.port, int) or isinstance(self.port, bool):
            raise ValueError(
                f"port must be an integer, got {type(self.port).__name__!r}"
            )
        if not (1024 <= self.port <= 65535):
            raise ValueError(
                f"port must be between 1024 and 65535, got {self.port}"
            )
        if self.mode not in VALID_MODES:
            raise ValueError(
                f"mode must be one of {VALID_MODES}, got {self.mode!r}"
            )
        # Keep `usb` and `mode` synchronized for backward compatibility.
        if self.usb and self.mode != "usb":
            self.mode = "usb"
        elif self.mode == "usb" and not self.usb:
            self.usb = True
        if self.serial is not None and (not isinstance(self.serial, str) or not self.serial.strip()):
            raise ValueError("serial must be a non-empty string or None")
        if self.host_ip is not None and (not isinstance(self.host_ip, str) or not self.host_ip.strip()):
            raise ValueError("host_ip must be a non-empty string or None")

    @property
    def server_url(self) -> str:
        """Return the base URL the server will bind to (port only; IP resolved at runtime)."""
        host = "127.0.0.1" if self.usb else "0.0.0.0"
        return f"http://{host}:{self.port}"
