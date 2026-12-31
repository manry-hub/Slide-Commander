"""
SlideCommander — entry point.

Parses CLI arguments, builds Config, starts all subsystems, and blocks
until the user presses Ctrl+C.  This module is imported by nothing; it
is only ever run as __main__.
"""

from __future__ import annotations

import argparse
import sys

from config import Config, VALID_MODES
import keyboard
import server
import qr_display
import usb_adb


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="slidecommander",
        description="SlideCommander — phone presentation remote & touchpad",
    )
    p.add_argument("--gui", action="store_true",
                   help="Open the desktop launcher GUI to choose Wi-Fi, Hotspot, or USB.")
    p.add_argument("--mode", choices=VALID_MODES, default=None,
                   help="Connection mode: wifi (default), hotspot, or usb.")
    p.add_argument("--port", type=int, default=5000, metavar="PORT",
                   help="Specify the port for the local web server (default: 5000).")
    p.add_argument("--usb", action="store_true",
                   help="Connect an Android phone over USB using 'adb reverse' (no Wi-Fi needed).")
    p.add_argument("--serial", type=str, default=None, metavar="SERIAL",
                   help="ADB device serial to use with --usb / --mode usb (if multiple devices are connected).")
    return p


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    mode = args.mode or ("usb" if args.usb else "wifi")
    if args.usb:
        mode = "usb"
    if args.serial and mode != "usb":
        parser.error("--serial requires --usb or --mode usb.")

    if args.gui:
        import gui

        gui.run_gui(initial_mode=mode, initial_port=args.port, initial_serial=args.serial)
        return

    cfg = Config(port=args.port, usb=(mode == "usb"), serial=args.serial, mode=mode)

    adb_result = None
    if cfg.usb:
        adb_result = usb_adb.setup_reverse(cfg.port, serial=cfg.serial)
        if not adb_result.ok:
            print(f"\n  [USB ERROR] {adb_result.message}\n", file=sys.stderr)
            sys.exit(1)
        url = adb_result.url
    else:
        local_ip = server.get_local_ip(prefer_hotspot=(cfg.mode == "hotspot"))
        cfg.host_ip = local_ip
        url = f"http://{local_ip}:{cfg.port}"

    # ── Startup banner — printed before ANY blocking operation ───────────────
    print()
    print("=" * 34)
    print("  === SlideCommander ===")
    print("=" * 34)
    if cfg.usb and adb_result is not None:
        print(f"  Mode: USB (adb reverse) [{adb_result.serial}]")
        print(f"  URL:  {url}")
        print("=" * 34)
        print("  Open the URL in your Android phone browser.")
        print("  Press Ctrl+C to stop.")
    elif cfg.mode == "hotspot":
        print("  Mode: Hotspot")
        print(f"  URL:  {url}")
        print("=" * 34)
        print("  Open the URL on your phone (connected via hotspot).")
        print("  Press Ctrl+C to stop.")
    else:
        print("  Mode: Wi-Fi LAN")
        print(f"  URL:  {url}")
        print("=" * 34)
        print("  Open the URL on your phone (same Wi-Fi).")
        print("  Press Ctrl+C to stop.")
    print()
    sys.stdout.flush()   # guarantee banner appears before any blocking subsystem
    # ── End banner ────────────────────────────────────────────────────────────

    # QR code display
    qr_display.generate_and_print(url)

    # Start server — blocks until Ctrl+C
    try:
        server.start_server(cfg, keyboard_callback=keyboard.execute)
    finally:
        if cfg.usb and adb_result is not None:
            usb_adb.remove_reverse(
                cfg.port,
                serial=adb_result.serial,
                adb_path=adb_result.adb_path,
            )


if __name__ == "__main__":
    main()
