"""
SlideCommander — entry point.

Parses CLI arguments, builds Config, starts all subsystems, and blocks
until the user presses Ctrl+C.  This module is imported by nothing; it
is only ever run as __main__.
"""

from __future__ import annotations

import argparse
import sys

from config import Config
import keyboard
import server
import qr_display


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="slidecommander",
        description="SlideCommander — phone presentation remote & touchpad",
    )
    p.add_argument("--port", type=int, default=5000, metavar="PORT",
                   help="Specify the port for the local web server (default: 5000).")
    return p


def main() -> None:
    args = build_parser().parse_args()

    cfg = Config(port=args.port)

    # ── Startup banner — printed before ANY blocking operation ───────────────
    # get_local_ip() is a fast stdlib socket call (<5ms); safe to call here.
    local_ip = server.get_local_ip()
    url = f"http://{local_ip}:{cfg.port}"

    print()
    print("=" * 34)
    print("  === SlideCommander ===")
    print("=" * 34)
    print(f"  URL: {url}")
    print("=" * 34)
    print("  Open the URL on your phone (same Wi-Fi).")
    print("  Press Ctrl+C to stop.")
    print()
    sys.stdout.flush()   # guarantee banner appears before any blocking subsystem
    # ── End banner ────────────────────────────────────────────────────────────

    # QR code display
    qr_display.generate_and_print(url)

    # Start server — blocks until Ctrl+C
    server.start_server(cfg, keyboard_callback=keyboard.execute)


if __name__ == "__main__":
    main()
