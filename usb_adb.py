"""
USB Android connectivity via ADB reverse port forwarding.

Uses only Python stdlib (no extra dependencies) to locate `adb`, verify an
authorized Android device is attached, forward `tcp:<port>` from the phone's
loopback interface to the host's loopback interface, and clean up the rule on
exit.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import subprocess
from typing import Optional

_ADB_TIMEOUT_S = 10


@dataclass(frozen=True)
class AdbReverseResult:
    """Outcome of setting up `adb reverse` for SlideCommander."""

    ok: bool
    url: str = ""
    serial: Optional[str] = None
    message: str = ""
    adb_path: Optional[str] = None


def find_adb() -> Optional[str]:
    """Return path to the `adb` executable, checking PATH and common SDK dirs."""
    found = shutil.which("adb")
    if found:
        return found

    exe = "adb.exe" if os.name == "nt" else "adb"
    candidates: list[Path] = []
    for env_var in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        val = os.environ.get(env_var)
        if val:
            candidates.append(Path(val) / "platform-tools" / exe)

    home = Path.home()
    candidates.append(home / "Android" / "Sdk" / "platform-tools" / exe)
    if os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            candidates.append(Path(local_app) / "Android" / "Sdk" / "platform-tools" / exe)
    else:
        candidates.append(home / "Library" / "Android" / "sdk" / "platform-tools" / exe)

    for path in candidates:
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return None


def _run_adb(adb_path: str, args: list[str], timeout: int = _ADB_TIMEOUT_S) -> subprocess.CompletedProcess[str]:
    kwargs: dict = {
        "capture_output": True,
        "text": True,
        "timeout": timeout,
        "check": False,
    }
    if os.name == "nt":
        create_no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        if create_no_window:
            kwargs["creationflags"] = create_no_window
    return subprocess.run([adb_path, *args], **kwargs)


def parse_devices_output(output: str) -> list[tuple[str, str]]:
    """Parse `adb devices` stdout into `(serial, state)` pairs."""
    devices: list[tuple[str, str]] = []
    in_list = False
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("*"):
            continue
        if line.lower().startswith("list of devices"):
            in_list = True
            continue
        if not in_list:
            continue
        parts = line.split()
        if len(parts) >= 2:
            devices.append((parts[0], parts[1]))
    return devices


def list_devices(adb_path: str) -> list[tuple[str, str]]:
    """Return connected ADB devices as `(serial, state)` tuples."""
    proc = _run_adb(adb_path, ["devices"])
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout).strip() or f"exit code {proc.returncode}"
        raise RuntimeError(f"adb devices failed: {err}")
    return parse_devices_output(proc.stdout)


def setup_reverse(
    port: int,
    serial: Optional[str] = None,
    adb_path: Optional[str] = None,
) -> AdbReverseResult:
    """Configure `adb reverse tcp:<port> tcp:<port>` on an attached Android device."""
    resolved_adb = adb_path or find_adb()
    if not resolved_adb:
        return AdbReverseResult(
            ok=False,
            message=(
                "adb not found. Install Android Platform Tools and ensure 'adb' is on PATH "
                "(or set ANDROID_HOME)."
            ),
        )

    try:
        devices = list_devices(resolved_adb)
    except FileNotFoundError:
        return AdbReverseResult(ok=False, message=f"adb executable not found: {resolved_adb}")
    except subprocess.TimeoutExpired:
        return AdbReverseResult(ok=False, message="Timed out waiting for 'adb devices'.")
    except (OSError, RuntimeError) as exc:
        return AdbReverseResult(ok=False, message=str(exc))

    target_serial: Optional[str]
    if serial:
        state_map = dict(devices)
        state = state_map.get(serial)
        if state is None:
            return AdbReverseResult(
                ok=False,
                adb_path=resolved_adb,
                message=f"Device '{serial}' not found. Check USB cable and USB Debugging.",
            )
        if state != "device":
            hint = " Accept the USB Debugging prompt on your phone." if state == "unauthorized" else ""
            return AdbReverseResult(
                ok=False,
                adb_path=resolved_adb,
                message=f"Device '{serial}' is '{state}'.{hint}",
            )
        target_serial = serial
    else:
        authorized = [s for s, st in devices if st == "device"]
        if not authorized:
            if any(st == "unauthorized" for _, st in devices):
                return AdbReverseResult(
                    ok=False,
                    adb_path=resolved_adb,
                    message="Android device is unauthorized. Unlock your phone and tap 'Allow' for USB Debugging.",
                )
            if any(st == "offline" for _, st in devices):
                return AdbReverseResult(
                    ok=False,
                    adb_path=resolved_adb,
                    message="Android device is offline. Unplug and reconnect the USB cable.",
                )
            return AdbReverseResult(
                ok=False,
                adb_path=resolved_adb,
                message="No Android device detected. Connect via USB and enable USB Debugging.",
            )
        if len(authorized) > 1:
            joined = ", ".join(authorized)
            return AdbReverseResult(
                ok=False,
                adb_path=resolved_adb,
                message=f"Multiple Android devices detected ({joined}). Re-run with --serial SERIAL.",
            )
        target_serial = authorized[0]

    mapping = f"tcp:{port}"
    try:
        proc = _run_adb(resolved_adb, ["-s", target_serial, "reverse", mapping, mapping])
    except subprocess.TimeoutExpired:
        return AdbReverseResult(
            ok=False,
            serial=target_serial,
            adb_path=resolved_adb,
            message="Timed out running 'adb reverse'.",
        )
    except OSError as exc:
        return AdbReverseResult(
            ok=False,
            serial=target_serial,
            adb_path=resolved_adb,
            message=f"Failed to run 'adb reverse': {exc}",
        )

    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout).strip() or f"exit code {proc.returncode}"
        return AdbReverseResult(
            ok=False,
            serial=target_serial,
            adb_path=resolved_adb,
            message=f"adb reverse failed for '{target_serial}': {err}",
        )

    return AdbReverseResult(
        ok=True,
        url=f"http://127.0.0.1:{port}",
        serial=target_serial,
        message=f"Forwarded {mapping} on device '{target_serial}'.",
        adb_path=resolved_adb,
    )


def remove_reverse(
    port: int,
    serial: Optional[str] = None,
    adb_path: Optional[str] = None,
) -> None:
    """Best-effort removal of `adb reverse tcp:<port>` when exiting."""
    resolved_adb = adb_path or find_adb()
    if not resolved_adb:
        return

    cmd = []
    if serial:
        cmd.extend(["-s", serial])
    cmd.extend(["reverse", "--remove", f"tcp:{port}"])

    try:
        _run_adb(resolved_adb, cmd, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        pass
