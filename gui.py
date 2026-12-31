"""
SlideCommander — lightweight desktop launcher GUI (Tkinter + Pillow + qrcode).

Unifies all three connection modes in one compact window:
  1. Wi-Fi LAN   — same Wi-Fi network (scan QR from phone browser)
  2. Hotspot     — phone/laptop mobile hotspot (works offline without data)
  3. USB Android — direct cable via `adb reverse` (no Wi-Fi needed)

Zero extra dependencies beyond requirements.txt (Tkinter is Python stdlib).
"""

from __future__ import annotations

import threading
import webbrowser
from typing import Optional

from config import Config
from gui_helpers import (
    MODE_LABELS as _MODE_LABELS,
    build_mode_hint,
    format_device_option,
    format_interface_option,
    make_qr_image,
    parse_device_option,
    parse_interface_option,
)
import keyboard
import server
import usb_adb

# Dark palette aligned with static/index.html
_BG_BASE = "#1E222A"
_BG_SURFACE = "#232832"
_BG_RECESSED = "#181B22"
_TEXT_PRIMARY = "#F5E0E8"
_TEXT_SECONDARY = "#E8E8E8"
_TEXT_MUTED = "#9AA3B2"
_ACCENT = "#C8E0F4"
_ACCENT_DARK = "#1E222A"
_ONLINE = "#7DD3A8"
_OFFLINE = "#E88B8B"
_WARN = "#F2C97D"
_BORDER = "#313846"


class SlideCommanderGUI:
    """Desktop launcher window managing Wi-Fi LAN, Hotspot, and USB modes."""

    def __init__(
        self,
        root,
        initial_mode: str = "wifi",
        initial_port: int = 5000,
        initial_serial: Optional[str] = None,
    ) -> None:
        import tkinter as tk
        from tkinter import ttk

        self.tk = tk
        self.ttk = ttk
        self.root = root

        self.mode_var = tk.StringVar(value=initial_mode if initial_mode in _MODE_LABELS else "wifi")
        self.port_var = tk.StringVar(value=str(initial_port))
        self.iface_var = tk.StringVar(value="")
        self.device_var = tk.StringVar(value="")
        self.status_var = tk.StringVar(value="STOPPED")
        self.url_var = tk.StringVar(value="—")
        self.message_var = tk.StringVar(value="")
        self.hint_var = tk.StringVar(value=build_mode_hint(self.mode_var.get()))
        self._initial_serial = initial_serial

        self._server_thread: Optional[threading.Thread] = None
        self._running = False
        self._active_url = ""
        self._active_mode: Optional[str] = None
        self._active_port: Optional[int] = None
        self._active_adb: Optional[usb_adb.AdbReverseResult] = None
        self._qr_photo = None
        self._mode_buttons: dict[str, tk.Button] = {}
        self._closing = False
        self._restart_after_stop = False
        self._op_busy = False

        self._configure_window()
        self._build_ui()
        self._sync_mode_ui()
        self.refresh_targets()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _configure_window(self) -> None:
        self.root.title("SlideCommander")
        self.root.configure(bg=_BG_BASE)
        self.root.minsize(420, 620)
        self.root.geometry("440x650")

        style = self.ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure(
            "SC.TCombobox",
            fieldbackground=_BG_RECESSED,
            background=_BG_SURFACE,
            foreground=_TEXT_SECONDARY,
            arrowcolor=_ACCENT,
            bordercolor=_BORDER,
            lightcolor=_BORDER,
            darkcolor=_BORDER,
            padding=6,
        )
        style.map(
            "SC.TCombobox",
            fieldbackground=[("readonly", _BG_RECESSED)],
            foreground=[("readonly", _TEXT_SECONDARY)],
            selectbackground=[("readonly", _BG_RECESSED)],
            selectforeground=[("readonly", _TEXT_SECONDARY)],
        )

    def _build_ui(self) -> None:
        tk = self.tk
        ttk = self.ttk

        outer = tk.Frame(self.root, bg=_BG_BASE, padx=18, pady=16)
        outer.pack(fill="both", expand=True)

        # ── Header ──────────────────────────────────────────────────────────
        header = tk.Frame(outer, bg=_BG_SURFACE, highlightbackground=_BORDER, highlightthickness=1)
        header.pack(fill="x", pady=(0, 12))
        hdr_inner = tk.Frame(header, bg=_BG_SURFACE, padx=14, pady=10)
        hdr_inner.pack(fill="x")

        tk.Label(
            hdr_inner,
            text="SlideCommander",
            bg=_BG_SURFACE,
            fg=_TEXT_PRIMARY,
            font=("TkDefaultFont", 13, "bold"),
        ).pack(side="left")

        status_pill = tk.Frame(hdr_inner, bg=_BG_RECESSED, highlightbackground=_BORDER, highlightthickness=1, padx=10, pady=4)
        status_pill.pack(side="right")
        self._status_dot = tk.Canvas(status_pill, width=8, height=8, bg=_BG_RECESSED, highlightthickness=0)
        self._status_dot.pack(side="left", padx=(0, 6))
        self._status_oval = self._status_dot.create_oval(1, 1, 7, 7, fill=_OFFLINE, outline="")
        self._status_lbl = tk.Label(
            status_pill,
            textvariable=self.status_var,
            bg=_BG_RECESSED,
            fg=_TEXT_MUTED,
            font=("TkDefaultFont", 8, "bold"),
        )
        self._status_lbl.pack(side="left")

        # ── Mode selector (3 unified options) ───────────────────────────────
        mode_frame = tk.Frame(outer, bg=_BG_RECESSED, highlightbackground=_BORDER, highlightthickness=1, padx=4, pady=4)
        mode_frame.pack(fill="x", pady=(0, 10))
        for col, key in enumerate(("wifi", "hotspot", "usb")):
            mode_frame.columnconfigure(col, weight=1, uniform="modes")
            btn = tk.Button(
                mode_frame,
                text=_MODE_LABELS[key],
                command=lambda m=key: self._select_mode(m),
                relief="flat",
                bd=0,
                cursor="hand2",
                font=("TkDefaultFont", 9, "bold"),
                pady=8,
                activebackground=_ACCENT,
                activeforeground=_ACCENT_DARK,
            )
            btn.grid(row=0, column=col, sticky="ew", padx=2)
            self._mode_buttons[key] = btn

        # ── Mode Options Card ───────────────────────────────────────────────
        opts_card = tk.Frame(outer, bg=_BG_SURFACE, highlightbackground=_BORDER, highlightthickness=1)
        opts_card.pack(fill="x", pady=(0, 10))
        opts = tk.Frame(opts_card, bg=_BG_SURFACE, padx=14, pady=12)
        opts.pack(fill="x")

        tk.Label(
            opts,
            textvariable=self.hint_var,
            bg=_BG_SURFACE,
            fg=_TEXT_MUTED,
            font=("TkDefaultFont", 8),
            justify="left",
            wraplength=370,
            anchor="w",
        ).pack(fill="x", pady=(0, 10))

        # Target row (Network interface OR ADB device)
        self._target_label = tk.Label(
            opts,
            text="Network Interface / IP",
            bg=_BG_SURFACE,
            fg=_TEXT_SECONDARY,
            font=("TkDefaultFont", 9, "bold"),
            anchor="w",
        )
        self._target_label.pack(fill="x", pady=(0, 4))

        target_row = tk.Frame(opts, bg=_BG_SURFACE)
        target_row.pack(fill="x", pady=(0, 10))
        self._iface_combo = ttk.Combobox(target_row, textvariable=self.iface_var, state="readonly", style="SC.TCombobox")
        self._iface_combo.bind("<<ComboboxSelected>>", self._on_iface_selected)
        self._device_combo = ttk.Combobox(target_row, textvariable=self.device_var, state="readonly", style="SC.TCombobox")
        self._iface_combo.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self._refresh_btn = tk.Button(
            target_row,
            text="Refresh",
            command=self.refresh_targets,
            bg=_BG_RECESSED,
            fg=_TEXT_SECONDARY,
            activebackground=_BORDER,
            activeforeground=_TEXT_PRIMARY,
            relief="flat",
            bd=0,
            padx=12,
            pady=6,
            cursor="hand2",
            font=("TkDefaultFont", 9),
            highlightbackground=_BORDER,
            highlightthickness=1,
        )
        self._refresh_btn.pack(side="right")

        # Port + Start/Stop row
        ctrl_row = tk.Frame(opts, bg=_BG_SURFACE)
        ctrl_row.pack(fill="x")

        port_box = tk.Frame(ctrl_row, bg=_BG_SURFACE)
        port_box.pack(side="left")
        tk.Label(
            port_box,
            text="Port",
            bg=_BG_SURFACE,
            fg=_TEXT_MUTED,
            font=("TkDefaultFont", 8, "bold"),
        ).pack(side="left", padx=(0, 6))
        self._port_entry = tk.Entry(
            port_box,
            textvariable=self.port_var,
            width=7,
            bg=_BG_RECESSED,
            fg=_TEXT_PRIMARY,
            insertbackground=_ACCENT,
            relief="flat",
            highlightbackground=_BORDER,
            highlightthickness=1,
            font=("TkFixedFont", 10),
        )
        self._port_entry.pack(side="left", ipady=4)

        self._toggle_btn = tk.Button(
            ctrl_row,
            text="Start Server",
            command=self.toggle_server,
            bg=_ACCENT,
            fg=_ACCENT_DARK,
            activebackground="#B4D3EE",
            activeforeground=_ACCENT_DARK,
            relief="flat",
            bd=0,
            padx=18,
            pady=7,
            cursor="hand2",
            font=("TkDefaultFont", 9, "bold"),
        )
        self._toggle_btn.pack(side="right")

        # ── Inline feedback banner ──────────────────────────────────────────
        self._msg_label = tk.Label(
            outer,
            textvariable=self.message_var,
            bg=_BG_BASE,
            fg=_WARN,
            font=("TkDefaultFont", 8),
            justify="left",
            wraplength=390,
            anchor="w",
        )
        self._msg_label.pack(fill="x", pady=(0, 6))

        # ── QR Code Card ────────────────────────────────────────────────────
        qr_card = tk.Frame(outer, bg=_BG_SURFACE, highlightbackground=_BORDER, highlightthickness=1)
        qr_card.pack(fill="both", expand=True)
        qr_inner = tk.Frame(qr_card, bg=_BG_SURFACE, padx=14, pady=14)
        qr_inner.pack(fill="both", expand=True)

        self._qr_holder = tk.Label(
            qr_inner,
            text="Start the server to generate\na scannable QR code",
            bg=_BG_RECESSED,
            fg=_TEXT_MUTED,
            font=("TkDefaultFont", 9),
            width=28,
            height=12,
            relief="flat",
            highlightbackground=_BORDER,
            highlightthickness=1,
        )
        self._qr_holder.pack(pady=(0, 10))

        self._url_label = tk.Label(
            qr_inner,
            textvariable=self.url_var,
            bg=_BG_SURFACE,
            fg=_ACCENT,
            font=("TkFixedFont", 10, "bold"),
        )
        self._url_label.pack(pady=(0, 8))

        url_btns = tk.Frame(qr_inner, bg=_BG_SURFACE)
        url_btns.pack()
        self._copy_btn = tk.Button(
            url_btns,
            text="Copy URL",
            command=self._copy_url,
            state="disabled",
            bg=_BG_RECESSED,
            fg=_TEXT_SECONDARY,
            disabledforeground=_TEXT_MUTED,
            activebackground=_BORDER,
            activeforeground=_TEXT_PRIMARY,
            relief="flat",
            bd=0,
            padx=14,
            pady=6,
            cursor="hand2",
            font=("TkDefaultFont", 9),
            highlightbackground=_BORDER,
            highlightthickness=1,
        )
        self._copy_btn.pack(side="left", padx=4)

        self._open_btn = tk.Button(
            url_btns,
            text="Open in Browser",
            command=self._open_url,
            state="disabled",
            bg=_BG_RECESSED,
            fg=_TEXT_SECONDARY,
            disabledforeground=_TEXT_MUTED,
            activebackground=_BORDER,
            activeforeground=_TEXT_PRIMARY,
            relief="flat",
            bd=0,
            padx=14,
            pady=6,
            cursor="hand2",
            font=("TkDefaultFont", 9),
            highlightbackground=_BORDER,
            highlightthickness=1,
        )
        self._open_btn.pack(side="left", padx=4)

        # ── Footer ──────────────────────────────────────────────────────────
        backend_name = "evdev UInput" if keyboard._select_backend() == "uinput" else "PyAutoGUI"
        tk.Label(
            outer,
            text=f"Input backend: {backend_name}   •   Local & offline only",
            bg=_BG_BASE,
            fg=_TEXT_MUTED,
            font=("TkDefaultFont", 8),
        ).pack(pady=(8, 0))

    # ── UI State Helpers ────────────────────────────────────────────────────

    def _set_status(self, text: str, color: str) -> None:
        self.status_var.set(text)
        self._status_lbl.configure(fg=color)
        self._status_dot.itemconfigure(self._status_oval, fill=color)

    def _set_message(self, text: str, color: str = _WARN) -> None:
        self.message_var.set(text)
        self._msg_label.configure(fg=color)

    def _sync_mode_ui(self) -> None:
        mode = self.mode_var.get()
        self.hint_var.set(build_mode_hint(mode))
        for key, btn in self._mode_buttons.items():
            if key == mode:
                btn.configure(bg=_ACCENT, fg=_ACCENT_DARK)
            else:
                btn.configure(bg=_BG_RECESSED, fg=_TEXT_SECONDARY)

        if mode == "usb":
            self._target_label.configure(text="Android Device (ADB)")
            self._iface_combo.pack_forget()
            if not self._device_combo.winfo_ismapped():
                self._device_combo.pack(side="left", fill="x", expand=True, padx=(0, 8), before=self._refresh_btn)
        else:
            self._target_label.configure(
                text="Hotspot Interface / IP" if mode == "hotspot" else "Network Interface / IP"
            )
            self._device_combo.pack_forget()
            if not self._iface_combo.winfo_ismapped():
                self._iface_combo.pack(side="left", fill="x", expand=True, padx=(0, 8), before=self._refresh_btn)

    def _on_iface_selected(self, _event=None) -> None:
        if not self._running or self._active_mode == "usb" or not self._active_port:
            return
        ip = parse_interface_option(self.iface_var.get())
        if not ip:
            return
        self._active_url = f"http://{ip}:{self._active_port}"
        if server._config is not None:
            server._config.host_ip = ip
        self._render_qr(self._active_url)

    def _select_mode(self, mode: str) -> None:
        if mode == self.mode_var.get() or self._op_busy:
            return
        self.mode_var.set(mode)
        self._sync_mode_ui()
        self.refresh_targets()
        if self._running:
            self._set_message(f"Switching to {_MODE_LABELS[mode]}…", _ACCENT)
            self._restart_after_stop = True
            self.stop_server()
        else:
            self._set_message("")

    def refresh_targets(self) -> None:
        """Refresh the list of local IPv4 interfaces or attached ADB devices."""
        mode = self.mode_var.get()
        if mode == "usb":
            adb_path = usb_adb.find_adb()
            if not adb_path:
                self._device_combo.configure(values=[])
                self.device_var.set("")
                self._set_message("adb not found. Install Android Platform Tools to use USB mode.", _OFFLINE)
                return
            try:
                devices = usb_adb.list_devices(adb_path)
            except Exception as exc:
                self._device_combo.configure(values=[])
                self.device_var.set("")
                self._set_message(str(exc), _OFFLINE)
                return
            values = [format_device_option(serial, state) for serial, state in devices]
            self._device_combo.configure(values=values)
            if not values:
                self.device_var.set("")
                self._set_message("No Android device detected. Plug in USB and enable USB Debugging.", _WARN)
                return
            selected = None
            if self._initial_serial:
                for val in values:
                    if parse_device_option(val) == self._initial_serial:
                        selected = val
                        break
                self._initial_serial = None
            if selected is None:
                for val in values:
                    if "(device)" in val:
                        selected = val
                        break
            self.device_var.set(selected or values[0])
            if "(device)" in self.device_var.get():
                if not self._running:
                    self._set_message("")
            else:
                self._set_message("Unlock your phone and tap 'Allow' on the USB Debugging prompt.", _WARN)
        else:
            pairs = server.list_local_ips()
            if mode == "hotspot":
                pairs.sort(key=lambda p: (0 if server.is_hotspot_candidate(p[0], p[1]) else 1, p[0]))
            values = [format_interface_option(iface, ip, mark_hotspot=(mode == "hotspot")) for iface, ip in pairs]
            self._iface_combo.configure(values=values)
            if values:
                self.iface_var.set(values[0])
                if not self._running:
                    self._set_message("")
            else:
                self.iface_var.set("127.0.0.1  (no LAN/Hotspot detected)")
                self._set_message("No active Wi-Fi or Hotspot IPv4 detected yet. Connect and click Refresh.", _WARN)

    # ── Server Lifecycle ────────────────────────────────────────────────────

    def _parse_port(self) -> Optional[int]:
        raw = self.port_var.get().strip()
        try:
            port = int(raw)
        except ValueError:
            self._set_message("Port must be a number between 1024 and 65535.", _OFFLINE)
            return None
        if not (1024 <= port <= 65535):
            self._set_message("Port must be between 1024 and 65535.", _OFFLINE)
            return None
        return port

    def toggle_server(self) -> None:
        if self._op_busy:
            return
        if self._running:
            self.stop_server()
        else:
            self.start_server()

    def start_server(self) -> None:
        if self._running or self._op_busy:
            return
        port = self._parse_port()
        if port is None:
            return

        mode = self.mode_var.get()
        host_ip: Optional[str] = None
        serial: Optional[str] = None
        adb_result: Optional[usb_adb.AdbReverseResult] = None

        if mode == "usb":
            serial = parse_device_option(self.device_var.get())
            self._set_status("SETTING UP USB", _WARN)
            self._set_message("Configuring adb reverse…", _ACCENT)
            self.root.update_idletasks()
            adb_result = usb_adb.setup_reverse(port, serial=serial)
            if not adb_result.ok:
                self._set_status("STOPPED", _OFFLINE)
                self._set_message(adb_result.message, _OFFLINE)
                return
            host_ip = "127.0.0.1"
            serial = adb_result.serial
            url = adb_result.url
        else:
            selected_ip = parse_interface_option(self.iface_var.get())
            host_ip = selected_ip or server.get_local_ip(prefer_hotspot=(mode == "hotspot"))
            if host_ip == "127.0.0.1":
                self._set_message("Warning: only 127.0.0.1 detected. Connect Wi-Fi/Hotspot and Refresh.", _WARN)
            else:
                self._set_message("")
            url = f"http://{host_ip}:{port}"

        cfg = Config(port=port, usb=(mode == "usb"), serial=serial, mode=mode, host_ip=host_ip)

        self._running = True
        self._active_mode = mode
        self._active_port = port
        self._active_adb = adb_result
        self._active_url = url
        self._port_entry.configure(state="disabled")
        self._toggle_btn.configure(text="Stop Server", bg=_OFFLINE, fg=_ACCENT_DARK, activebackground="#DF7A7A")
        self._set_status("STARTING", _WARN)
        self._render_qr(url)

        def _on_ready(_info: dict) -> None:
            if not self._closing:
                self.root.after(0, lambda: self._set_status("WAITING FOR PHONE", _ACCENT))

        def _on_clients(count: int) -> None:
            if self._closing:
                return
            if count > 0:
                label = f"CONNECTED ({count})" if count > 1 else "CONNECTED"
                self.root.after(0, lambda: self._set_status(label, _ONLINE))
            elif self._running:
                self.root.after(0, lambda: self._set_status("WAITING FOR PHONE", _ACCENT))

        def _worker() -> None:
            err_msg: Optional[str] = None
            try:
                server.start_server(
                    cfg,
                    keyboard_callback=keyboard.execute,
                    on_clients_change=_on_clients,
                    on_ready=_on_ready,
                )
            except OSError as exc:
                err_msg = f"Failed to bind port {port}: {exc}"
            except Exception as exc:
                err_msg = f"Server error: {exc}"
            finally:
                if adb_result is not None:
                    usb_adb.remove_reverse(port, serial=adb_result.serial, adb_path=adb_result.adb_path)
                if not self._closing:
                    self.root.after(0, lambda e=err_msg: self._on_server_stopped(e))

        self._server_thread = threading.Thread(target=_worker, daemon=True)
        self._server_thread.start()

    def stop_server(self) -> None:
        if not self._running:
            return
        self._op_busy = True
        self._set_status("STOPPING", _WARN)
        threading.Thread(target=server.stop_server, daemon=True).start()

    def _on_server_stopped(self, err_msg: Optional[str]) -> None:
        self._running = False
        self._op_busy = False
        self._active_adb = None
        self._active_mode = None
        self._active_port = None
        self._server_thread = None

        self._port_entry.configure(state="normal")
        self._toggle_btn.configure(text="Start Server", bg=_ACCENT, fg=_ACCENT_DARK, activebackground="#B4D3EE")
        self._set_status("STOPPED", _OFFLINE)

        if err_msg:
            self._set_message(err_msg, _OFFLINE)
            self._clear_qr()
            self._restart_after_stop = False
            return

        if self._restart_after_stop:
            self._restart_after_stop = False
            self.start_server()
        else:
            self._clear_qr()

    def _render_qr(self, url: str) -> None:
        from PIL import ImageTk

        self.url_var.set(url)
        self._copy_btn.configure(state="normal")
        self._open_btn.configure(state="normal")
        try:
            img = make_qr_image(url, size=212)
            self._qr_photo = ImageTk.PhotoImage(img)
            self._qr_holder.configure(image=self._qr_photo, text="", width=212, height=212, bg="#FFFFFF")
        except Exception as exc:
            self._qr_holder.configure(image="", text=f"QR unavailable:\n{exc}", bg=_BG_RECESSED, width=28, height=12)

    def _clear_qr(self) -> None:
        self._active_url = ""
        self._qr_photo = None
        self.url_var.set("—")
        self._copy_btn.configure(state="disabled")
        self._open_btn.configure(state="disabled")
        self._qr_holder.configure(
            image="",
            text="Start the server to generate\na scannable QR code",
            bg=_BG_RECESSED,
            width=28,
            height=12,
        )

    def _copy_url(self) -> None:
        if not self._active_url:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(self._active_url)
        self._set_message(f"Copied: {self._active_url}", _ONLINE)

    def _open_url(self) -> None:
        if self._active_url:
            webbrowser.open(self._active_url)

    def _on_close(self) -> None:
        self._closing = True
        if self._running:
            server.stop_server()
            if self._server_thread is not None:
                self._server_thread.join(timeout=2.0)
        if self._active_adb is not None and self._active_port is not None:
            usb_adb.remove_reverse(
                self._active_port,
                serial=self._active_adb.serial,
                adb_path=self._active_adb.adb_path,
            )
        self.root.destroy()


def run_gui(
    initial_mode: str = "wifi",
    initial_port: int = 5000,
    initial_serial: Optional[str] = None,
) -> None:
    """Launch the SlideCommander desktop GUI."""
    import tkinter as tk

    root = tk.Tk()
    SlideCommanderGUI(
        root,
        initial_mode=initial_mode,
        initial_port=initial_port,
        initial_serial=initial_serial,
    )
    root.mainloop()


if __name__ == "__main__":
    run_gui()
