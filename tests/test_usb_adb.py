"""Unit tests for usb_adb.py (ADB reverse USB mode)."""

from __future__ import annotations

import subprocess
from unittest.mock import patch

import usb_adb


def _cp(stdout: str = "", stderr: str = "", returncode: int = 0) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)


def test_parse_devices_output_basic():
    raw = (
        "* daemon not running; starting now at tcp:5037\n"
        "* daemon started successfully\n"
        "List of devices attached\n"
        "R58M123456A\tdevice\n"
        "emulator-5554\toffline\n"
        "\n"
    )
    assert usb_adb.parse_devices_output(raw) == [
        ("R58M123456A", "device"),
        ("emulator-5554", "offline"),
    ]


def test_setup_reverse_no_adb():
    with patch.object(usb_adb, "find_adb", return_value=None):
        res = usb_adb.setup_reverse(5000)
    assert not res.ok
    assert "adb not found" in res.message.lower()


def test_setup_reverse_no_devices():
    with patch.object(usb_adb, "_run_adb", return_value=_cp("List of devices attached\n")):
        res = usb_adb.setup_reverse(5000, adb_path="/usr/bin/adb")
    assert not res.ok
    assert "no android device" in res.message.lower()


def test_setup_reverse_unauthorized():
    raw = "List of devices attached\nABC123\tunauthorized\n"
    with patch.object(usb_adb, "_run_adb", return_value=_cp(raw)):
        res = usb_adb.setup_reverse(5000, adb_path="/usr/bin/adb")
    assert not res.ok
    assert "unauthorized" in res.message.lower()


def test_setup_reverse_offline():
    raw = "List of devices attached\nABC123\toffline\n"
    with patch.object(usb_adb, "_run_adb", return_value=_cp(raw)):
        res = usb_adb.setup_reverse(5000, adb_path="/usr/bin/adb")
    assert not res.ok
    assert "offline" in res.message.lower()


def test_setup_reverse_multiple_devices_requires_serial():
    raw = "List of devices attached\nDEV1\tdevice\nDEV2\tdevice\n"
    with patch.object(usb_adb, "_run_adb", return_value=_cp(raw)):
        res = usb_adb.setup_reverse(5000, adb_path="/usr/bin/adb")
    assert not res.ok
    assert "--serial" in res.message
    assert "DEV1" in res.message and "DEV2" in res.message


def test_setup_reverse_success_single_device():
    raw = "List of devices attached\nDEV1\tdevice\n"
    with patch.object(usb_adb, "_run_adb", side_effect=[_cp(raw), _cp("")]) as mock_run:
        res = usb_adb.setup_reverse(8080, adb_path="/usr/bin/adb")
    assert res.ok
    assert res.url == "http://127.0.0.1:8080"
    assert res.serial == "DEV1"
    assert res.adb_path == "/usr/bin/adb"
    assert mock_run.call_args_list[1].args == (
        "/usr/bin/adb",
        ["-s", "DEV1", "reverse", "tcp:8080", "tcp:8080"],
    )


def test_setup_reverse_success_with_explicit_serial():
    raw = "List of devices attached\nDEV1\tdevice\nDEV2\tdevice\n"
    with patch.object(usb_adb, "_run_adb", side_effect=[_cp(raw), _cp("")]) as mock_run:
        res = usb_adb.setup_reverse(5000, serial="DEV2", adb_path="/usr/bin/adb")
    assert res.ok
    assert res.serial == "DEV2"
    assert mock_run.call_args_list[1].args == (
        "/usr/bin/adb",
        ["-s", "DEV2", "reverse", "tcp:5000", "tcp:5000"],
    )


def test_setup_reverse_explicit_serial_missing():
    raw = "List of devices attached\nDEV1\tdevice\n"
    with patch.object(usb_adb, "_run_adb", return_value=_cp(raw)):
        res = usb_adb.setup_reverse(5000, serial="NOPE", adb_path="/usr/bin/adb")
    assert not res.ok
    assert "NOPE" in res.message


def test_setup_reverse_command_failure():
    raw = "List of devices attached\nDEV1\tdevice\n"
    with patch.object(usb_adb, "_run_adb", side_effect=[_cp(raw), _cp(stderr="adb: error: closed", returncode=1)]):
        res = usb_adb.setup_reverse(5000, adb_path="/usr/bin/adb")
    assert not res.ok
    assert "closed" in res.message


def test_remove_reverse_calls_adb_and_swallows_errors():
    with patch.object(usb_adb, "_run_adb", return_value=_cp("")) as mock_run:
        usb_adb.remove_reverse(5000, serial="DEV1", adb_path="/usr/bin/adb")
    mock_run.assert_called_once_with(
        "/usr/bin/adb",
        ["-s", "DEV1", "reverse", "--remove", "tcp:5000"],
        timeout=5,
    )

    with patch.object(usb_adb, "_run_adb", side_effect=OSError("gone")):
        usb_adb.remove_reverse(5000, serial="DEV1", adb_path="/usr/bin/adb")


def test_run_adb_uses_create_no_window_on_windows():
    with patch.object(usb_adb.os, "name", "nt"), \
         patch.object(usb_adb.subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True), \
         patch.object(usb_adb.subprocess, "run", return_value=_cp("ok")) as mock_run:
        usb_adb._run_adb("adb.exe", ["devices"])
    assert mock_run.call_args.kwargs.get("creationflags") == 0x08000000
