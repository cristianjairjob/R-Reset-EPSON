"""R / Reset | interfaz independiente para EWR v1.6.2."""
from __future__ import annotations
import argparse
import datetime
from collections import deque
import json
import os
from pathlib import Path
import queue
import sys
import subprocess
import threading
import tempfile
import time
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
from backend import Ewr, EwrError, Request, Target, parse_targets, MODES
import ui
import updates
import printer_monitor
from print_window import PrintWindow
import webbrowser
from ui import RoundedSurface, RoundedButton, RoundedField, RoundedProgress, Badge, rounded

BASE = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
ASSETS = Path(getattr(sys, "_MEIPASS", BASE)) / "assets"
# Native Tk widgets and event-driven canvas surfaces; no web runtime.
BG, PANEL, SURFACE, LINE = ui.BG, ui.PANEL, ui.SURFACE, ui.LINE
WHITE, MUTED, DIM = ui.WHITE, ui.MUTED, ui.DIM
FONT, MONO = ui.FONT, ui.MONO

def val(x):
    return "—" if x is None or x == "" else str(x)

def label(parent, text="", **kwargs):
    args = dict(bg=ui.background(parent), fg=WHITE, font=(FONT, 10),
                anchor="w", justify="left", bd=0)
    args.update(kwargs)
    return tk.Label(parent, text=text, **args)

def card(parent, **kwargs):
    return RoundedSurface(parent, **kwargs)

def button(parent, text, action, primary=False, risk=False, small=False):
    variant = "primary" if primary else "risk" if risk else "quiet" if small else "secondary"
    return RoundedButton(parent, text, action, variant, small)

def separator(parent):
    return tk.Frame(parent, height=1, bg=LINE, bd=0)

def entry(parent, **kwargs):
    return RoundedField(parent, **kwargs)

def configure_styles(root):
    global FONT, MONO
    FONT, MONO = ui.choose_fonts(root)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", font=(FONT, 10), background=PANEL, foreground=WHITE,
                    bordercolor=LINE, lightcolor=PANEL, darkcolor=PANEL, troughcolor=BG)
    # The native combobox lives inside our rounded outline, so its own field
    # is flat and the system keeps keyboard, selection and popup behavior.
    style.configure("Flat.TCombobox", background=BG, fieldbackground=BG,
                    foreground=WHITE, arrowcolor=MUTED, bordercolor=BG,
                    lightcolor=BG, darkcolor=BG, padding=(4, 4), borderwidth=0,
                    relief="flat", arrowsize=12)
    style.map("Flat.TCombobox",
              background=[("active", BG), ("disabled", BG)],
              fieldbackground=[("disabled", BG), ("readonly", BG)],
              foreground=[("disabled", DIM), ("readonly", WHITE)],
              selectbackground=[("readonly", BG)], selectforeground=[("readonly", WHITE)])
    root.option_add("*TCombobox*Listbox.background", SURFACE)
    root.option_add("*TCombobox*Listbox.foreground", WHITE)
    root.option_add("*TCombobox*Listbox.selectBackground", "#3F3F46")
    root.option_add("*TCombobox*Listbox.selectForeground", WHITE)
    root.option_add("*TCombobox*Listbox.font", (FONT, 10))
    style.configure("Treeview", background=PANEL, fieldbackground=PANEL,
                    foreground=WHITE, borderwidth=0, relief="flat",
                    rowheight=max(29, ui.tkfont.Font(root=root, family=MONO, size=10).metrics("linespace")+10),
                    font=(MONO, 10))
    style.configure("Treeview.Heading", background=SURFACE, foreground=MUTED,
                    borderwidth=0, relief="flat", padding=(7, 7), font=(FONT, 9, "bold"))
    style.map("Treeview", background=[("selected", "#323238")], foreground=[("selected", WHITE)])
    style.map("Treeview.Heading", background=[("active", SURFACE)])
    for orientation in ("Vertical", "Horizontal"):
        name = orientation + ".TScrollbar"
        style.configure(name, background="#333338", troughcolor=PANEL,
                        bordercolor=PANEL, lightcolor="#333338", darkcolor="#333338",
                        arrowcolor=DIM, borderwidth=0, width=9, arrowsize=9, relief="flat")
        style.map(name, background=[("active", "#55555F"), ("pressed", "#66666F")])
    style.configure("TCheckbutton", background=PANEL, foreground=MUTED, padding=4,
                    indicatorbackground=BG, indicatorforeground=WHITE, focuscolor=LINE)
    style.map("TCheckbutton", background=[("active", PANEL)], foreground=[("active", WHITE)],
              indicatorbackground=[("selected", "#3F3F46"), ("!selected", BG)])

def dark_titlebar(win):
    # Keep the native resize/minimize/maximize controls, but request dark chrome.
    if os.name != "nt":
        return
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        user32.GetParent.argtypes = [wintypes.HWND]
        user32.GetParent.restype = wintypes.HWND
        hwnd = user32.GetParent(win.winfo_id())
        if not hwnd:
            return
        value = ctypes.c_int(1)
        for attr in (20, 19):
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    wintypes.HWND(hwnd), attr, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                break
    except Exception:
        # Purely cosmetic; older Windows versions keep their native title bar.
        pass

class App:
    def __init__(self, root, check_updates=True, auto_detect=True):
        self.root = root
        self.engine = Ewr(BASE / "engine")
        self.targets = []
        self.events = queue.Queue()
        self.busy = False
        self.callback = None
        self.buttons = []
        self.active_request = None
        self.connected = False
        self.exporting = False
        self.print_window = None
        self.auto_pending = auto_detect
        self.monitor_stop = threading.Event()
        # Only short tails are kept in RAM / Tk. The full log is streamed to disk.
        self.summary_tail = deque(maxlen=350)
        self.detail_tail = deque(maxlen=350)
        self.pending_log = deque(maxlen=350)
        self.flush_id = None
        self.log_dir = tempfile.TemporaryDirectory(prefix="r-reset-")
        self.log_path = Path(self.log_dir.name) / "session.log"
        self.log_file = self.log_path.open("w", encoding="utf-8", newline="\n")
        self.light_mode = tk.BooleanVar(root, value=False)
        root._light_mode = self.light_mode
        self.technical = tk.BooleanVar(root, value=False)
        self.activity_known = None
        self.animating = False
        root.title("R / Reset - EPSON")
        screen_w, screen_h = root.winfo_screenwidth(), root.winfo_screenheight()
        width, height = max(1, min(1240, screen_w - 32)), max(1, min(880, screen_h - 86))
        root.geometry(f"{width}x{height}")
        root.minsize(min(740, width), min(540, height))
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.close)
        try:
            root.iconbitmap(str(ASSETS / "app.ico"))
        except tk.TclError:
            pass
        configure_styles(root)
        self.build()
        self.controls()
        self.log("Motor original EWR 1.6.2 · Conecte su Epson por USB o red.")
        try:
            self.engine.check_files()
        except EwrError as e:
            self.set_badge("Error")
            self.banner.set(str(e))
            self.log(str(e), kind="error")
        root.after_idle(lambda: dark_titlebar(root))
        root.after(100, self.poll)
        if check_updates:
            self.check_updates()
        if auto_detect:
            threading.Thread(target=printer_monitor.watch, args=(self.monitor_stop, lambda: self.events.put(("printers_changed", None))), daemon=True).start()

    def printing_busy(self):
        return self.print_window is not None and self.print_window.busy

    def open_prints(self):
        if self.print_window is None:
            self.print_window = PrintWindow(self)
            dark_titlebar(self.print_window.win)
        else:
            self.print_window.win.deiconify()
            self.print_window.win.lift()

    def auto_detect(self):
        # Only read-only EWR list, serialized with all other operations.
        self.auto_pending = False
        self.busy = True
        self.active_request = Request("list")
        self.activity_known = None
        self.set_badge("Buscando")
        self.controls()
        self.banner.set("Comprobando impresoras…")
        self.update_activity()
        def worker():
            try:
                out = self.engine.run(Request("list"), lambda *_: None)
                targets = parse_targets(out.data) if out.ok else []
                self.events.put(("auto_detect_done", (targets, out.ok)))
            except Exception:
                self.events.put(("auto_detect_done", ([], False)))
        threading.Thread(target=worker, daemon=False).start()

    def finish_auto_detect(self, result):
        targets, ok = result
        previous = self.selected()
        changed = targets != self.targets
        self.busy = False
        self.active_request = None
        self.activity_known = None
        self.update_activity()
        if changed or not targets:
            self.set_targets(targets, confirmed=ok)
            if previous in targets:
                self.combo.current(targets.index(previous))
                self.select()
        else:
            self.connected = bool(targets) and ok
        self.controls()
        self.idle_badge()
        self.banner.set(f"{len(targets)} impresora(s) detectada(s)." if targets else "Listo · sin impresoras detectadas")
        if changed:
            self.log(f"Detección automática: {len(targets)} impresora(s) detectada(s).")

    def check_updates(self):
        # A daemon worker never touches Tk. Ignore results after the UI deadline.
        deadline = time.monotonic() + 5
        def worker():
            release = updates.check_latest()
            if release and time.monotonic() <= deadline:
                self.events.put(("update_available", release))
        threading.Thread(target=worker, daemon=True).start()

    def show_update(self, release):
        version, url = release
        self.update_text.set(f"EWR {version} disponible. Descarga manual recomendada.")
        self.update_url = url
        self.update_card.grid()

    def open_update(self):
        if self.update_url:
            threading.Thread(target=webbrowser.open, args=(self.update_url,), daemon=True).start()

    def set_badge(self, text):
        self.badge.set("●  " + text)
        self.badge_label.update_status(active=text in ("Conectado", "Buscando", "En curso"), error=text == "Error")

    def idle_badge(self):
        self.set_badge("Conectado" if self.connected and self.selected() else "Listo")

    def toggle_light(self):
        self.light_mode.set(not self.light_mode.get())
        self.light_button.set_text("Modo ligero: Sí" if self.light_mode.get() else "Modo ligero: No")
        self.update_activity()

    def toggle_detail(self):
        self.technical.set(not self.technical.get())
        self.redraw_log()

    def build(self):
        # One vertically scrollable dashboard. Nothing is squeezed into a fixed
        # footer or clipped to make room on a short display.
        self.viewport = tk.Canvas(self.root, bg=BG, bd=0, highlightthickness=0, width=1, height=1)
        self.viewport.pack(side="left", fill="both", expand=True)
        main_scroll = ttk.Scrollbar(self.root, orient="vertical", command=self.viewport.yview)
        main_scroll.pack(side="right", fill="y")
        self.viewport.configure(yscrollcommand=main_scroll.set)
        shell = self.shell = tk.Frame(self.viewport, bg=BG)
        window_id = self.viewport.create_window(20, 14, window=shell, anchor="nw")
        shell.columnconfigure(0, weight=1)

        # Brand and utilities use separate grid columns instead of competing
        # left/right pack calls. The utilities wrap on very narrow windows.
        header = tk.Frame(shell, bg=BG)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 15))
        header.columnconfigure(0, weight=1)
        brand = tk.Frame(header, bg=BG)
        brand.columnconfigure(1, weight=1)
        logo = tk.Canvas(brand, width=49, height=49, bg=BG, highlightthickness=0, bd=0)
        logo.grid(row=0, column=0, sticky="nw", padx=(0, 13))
        rounded(logo, 1, 1, 47, 47, 10, fill=WHITE, outline=WHITE, width=1)
        logo.create_polygon(12,36,12,12,29,12,37,20,37,25,30,32,38,37,29,37,21,28,20,28,20,37, fill=BG)
        logo.create_rectangle(20,18,28,23, fill=WHITE, outline=WHITE)
        identity = tk.Frame(brand, bg=BG)
        identity.grid(row=0, column=1, sticky="ew")
        label(identity, "R / RESET", font=(FONT, 22, "bold")).pack(anchor="w")
        subtitle = label(identity, "Servicio Epson · EWR 1.6.2", fg=MUTED, font=(FONT, 10))
        subtitle.pack(anchor="w")
        tools = tk.Frame(header, bg=BG)
        self.badge = tk.StringVar(value="●  Listo")
        self.badge_label = Badge(tools, self.badge)
        self.badge_label.grid(row=0, column=0, padx=(0, 8))
        self.light_button = button(tools, "Modo ligero: No", self.toggle_light, small=True)
        self.light_button.grid(row=0, column=1, sticky="e", padx=(0, 8))
        self.prints_btn = button(tools, "Impresiones", self.open_prints, small=True)
        self.prints_btn.grid(row=0, column=2, sticky="e")
        brand.grid(row=0, column=0, sticky="ew")
        tools.grid(row=0, column=1, sticky="e")

        self.update_url = None
        self.update_text = tk.StringVar()
        self.update_card = card(shell)
        self.update_card.grid(row=1, column=0, sticky="ew", pady=(0, 13))
        self.update_card.columnconfigure(0, weight=1)
        self.update_label = label(self.update_card, textvariable=self.update_text,
                                  font=(FONT, 10), wraplength=340)
        self.update_label.grid(row=0, column=0, sticky="ew", padx=16, pady=(10, 5))
        update_tools = tk.Frame(self.update_card, bg=PANEL)
        update_tools.grid(row=1, column=0, sticky="w", padx=16, pady=(0, 12))
        self.update_btn = button(update_tools, "Ver release oficial", self.open_update, small=True)
        self.update_btn.pack(side="left")
        button(update_tools, "Cerrar", self.update_card.grid_remove, small=True).pack(side="left", padx=8)
        self.update_card.grid_remove()

        conn = card(shell)
        conn.grid(row=2, column=0, sticky="ew", pady=(0, 13))
        conn.columnconfigure(0, weight=1)
        label(conn, "01  /  CONEXIÓN", fg=MUTED, font=(FONT, 9, "bold")).grid(row=0, column=0, columnspan=2, sticky="w", padx=18, pady=(14, 5))
        selector = tk.Frame(conn, bg=PANEL)
        selector.columnconfigure(0, weight=1)
        self.combo = RoundedField(selector, combo=True, state="readonly", width=15)
        self.combo.set("Seleccione una impresora")
        self.combo.grid(row=0, column=0, sticky="ew")
        self.combo.bind("<<ComboboxSelected>>", self.select)
        selector.grid(row=1, column=0, sticky="ew", padx=(18, 10), pady=(0, 15))
        connection_buttons = tk.Frame(conn, bg=PANEL)
        self.detect_btn = button(connection_buttons, "Detectar USB / red", self.detect, primary=True)
        self.detect_btn.grid(row=0, column=0, sticky="ew", padx=(0, 7))
        self.ip_btn = button(connection_buttons, "Conectar IP", self.manual)
        self.ip_btn.grid(row=0, column=1, sticky="ew", padx=(0, 7))
        self.advanced_btn = button(connection_buttons, "Avanzado", self.advanced)
        self.advanced_btn.grid(row=0, column=2, sticky="ew")
        connection_buttons.grid(row=1, column=1, sticky="e", padx=(0, 18), pady=(0, 15))

        body = tk.Frame(shell, bg=BG)
        body.grid(row=3, column=0, sticky="ew", pady=(0, 13))
        body.columnconfigure(0, weight=5)
        body.columnconfigure(1, weight=4)
        status = card(body)
        status.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        status.columnconfigure(0, weight=1)
        label(status, "02  /  DISPOSITIVO", fg=MUTED, font=(FONT, 9, "bold")).grid(row=0, column=0, sticky="w", padx=18, pady=(15, 3))
        self.model = tk.StringVar(value="Sin lectura")
        self.model_label = label(status, textvariable=self.model, font=(FONT, 22, "bold"))
        self.model_label.grid(row=1, column=0, sticky="ew", padx=18)
        self.details = tk.StringVar(value="Serie: —   Firmware: —   Estado: —")
        self.detail_label = label(status, textvariable=self.details, fg=MUTED, font=(MONO, 9), wraplength=380)
        self.detail_label.grid(row=2, column=0, sticky="ew", padx=18, pady=(5, 13))
        separator(status).grid(row=3, column=0, sticky="ew", padx=18)
        gauge = tk.Frame(status, bg=PANEL)
        gauge.grid(row=4, column=0, sticky="ew", padx=18, pady=(12, 15))
        gauge.columnconfigure(1, weight=1)
        self.pct_value = tk.StringVar(value="—")
        label(gauge, textvariable=self.pct_value, font=(MONO, 29, "bold")).grid(row=0, column=0, rowspan=2, sticky="w", padx=(0, 14))
        self.max_pct = tk.StringVar(value="Ocupación máxima · sin lectura")
        self.gauge_label = label(gauge, textvariable=self.max_pct, fg=MUTED, font=(FONT, 10), wraplength=265)
        self.gauge_label.grid(row=0, column=1, sticky="ew")
        self.meter = RoundedProgress(gauge, maximum=100, thickness=10)
        self.meter.grid(row=1, column=1, sticky="ew", pady=(5, 3))

        table_area = card(status, fill=PANEL, outline=LINE, radius=8)
        table_area.grid(row=5, column=0, sticky="nsew", padx=18, pady=(0, 18))
        table_area.columnconfigure(0, weight=1)
        table_area.rowconfigure(0, weight=1)
        status.rowconfigure(5, weight=1)
        self.table = ttk.Treeview(table_area, columns=("name", "used", "limit", "pct"), show="headings", height=4)
        for name, caption, width, minimum in (("name","CONTADOR",164,130),("used","VALOR",65,54),("limit","LÍMITE",65,54),("pct","USO / EST.",86,75)):
            self.table.heading(name, text=caption)
            self.table.column(name, width=width, minwidth=minimum, stretch=name=="name", anchor="w" if name=="name" else "e")
        self.table.tag_configure("even", background=PANEL)
        self.table.tag_configure("odd", background="#18181B")
        bar = ttk.Scrollbar(table_area, orient="vertical", command=self.table.yview)
        hbar = ttk.Scrollbar(table_area, orient="horizontal", command=self.table.xview)
        self.table.configure(yscrollcommand=bar.set, xscrollcommand=hbar.set)
        self.table.grid(row=0, column=0, sticky="nsew", padx=(5, 0), pady=(5, 0))
        bar.grid(row=0, column=1, sticky="ns", padx=(2, 5), pady=(5, 0))
        hbar.grid(row=1, column=0, sticky="ew", padx=(5, 0), pady=(2, 5))
        self.table.insert("", "end", values=("Sin datos de EWR", "—", "—", "—"), tags=("even",))

        actions = card(body)
        actions.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
        actions.columnconfigure(0, weight=1)
        label(actions, "03  /  ACCIONES", fg=MUTED, font=(FONT, 9, "bold")).grid(row=0, column=0, sticky="w", padx=18, pady=(15, 8))
        controls = tk.Frame(actions, bg=PANEL)
        controls.grid(row=1, column=0, sticky="ew", padx=18)
        controls.columnconfigure(0, weight=1, uniform="action")
        controls.columnconfigure(1, weight=1, uniform="action")
        def act(row, col, text, fn, primary=False, risk=False, span=1):
            b = button(controls, text, fn, primary=primary, risk=risk)
            b.grid(row=row, column=col, columnspan=span, sticky="ew",
                   padx=(0 if col==0 else 4, 0 if col==1 or span==2 else 4), pady=3)
            self.buttons.append(b)
        act(0, 0, "Consultar estado e información", self.read, primary=True, span=2)
        label(controls, "Almohadillas y respaldos", fg=MUTED, font=(FONT, 10, "bold")).grid(row=1, column=0, columnspan=2, sticky="w", pady=(12, 4))
        act(2, 0, "Simular reset", lambda: self.prepare(False))
        act(2, 1, "Restablecer", lambda: self.prepare(True), risk=True)
        act(3, 0, "Restaurar respaldo / dump", self.restore, span=2)
        separator(controls).grid(row=4, column=0, columnspan=2, sticky="ew", pady=(11, 9))
        label(controls, "Mantenimiento de cabezales", fg=MUTED, font=(FONT, 10, "bold")).grid(row=5, column=0, columnspan=2, sticky="w", pady=(0, 4))
        act(6, 0, "Prueba inyectores", lambda: self.advanced("nozzle-check"))
        act(6, 1, "Limpiar cabezal", lambda: self.advanced("head-clean"))
        act(7, 0, "Power Cleaning · Alto consumo", lambda: self.advanced("power-clean"), risk=True, span=2)
        self.action_hint = tk.StringVar(value="Seleccione una impresora para habilitar las acciones.")
        self.warning = label(actions, textvariable=self.action_hint, fg=MUTED, font=(FONT, 9), wraplength=310)
        self.warning.grid(row=2, column=0, sticky="ew", padx=18, pady=(9, 15))

        logs = card(shell)
        logs.grid(row=4, column=0, sticky="ew")
        top = tk.Frame(logs, bg=PANEL)
        top.pack(fill="x", padx=16, pady=(12, 9))
        top.columnconfigure(0, weight=1)
        log_title = label(top, "04  /  REGISTRO EN VIVO", fg=MUTED, font=(FONT, 9, "bold"))
        log_title.grid(row=0, column=0, sticky="w")
        log_tools = tk.Frame(top, bg=PANEL)
        self.detail_button = button(log_tools, "Detalle JSON: No", self.toggle_detail, small=True)
        self.detail_button.grid(row=0, column=0, padx=(0, 7))
        self.export_btn = button(log_tools, "Exportar completo", self.export, small=True)
        self.export_btn.grid(row=0, column=1)
        log_tools.grid(row=0, column=1, sticky="e")
        lf = card(logs, fill=BG, outline=LINE, radius=8)
        lf.pack(fill="both", expand=True, padx=16)
        self.console = tk.Text(lf, height=4 if self.root.winfo_screenheight() < 800 else 5,
                               wrap="word", bg=BG, fg=WHITE, font=(MONO, 9),
                               state="disabled", relief="flat", bd=0, padx=7, pady=4,
                               spacing1=2, spacing3=1, selectbackground="#3F3F46", selectforeground=WHITE)
        self.console.tag_configure("meta", foreground=MUTED)
        self.console.tag_configure("raw", foreground=MUTED)
        self.console.tag_configure("event", foreground=WHITE)
        self.console.tag_configure("error", foreground=WHITE, background="#27272A")
        scroll = ttk.Scrollbar(lf, command=self.console.yview)
        self.console.configure(yscrollcommand=scroll.set)
        self.console.pack(side="left", fill="both", expand=True, padx=(5, 0), pady=5)
        scroll.pack(side="right", fill="y", padx=(2, 5), pady=5)
        self.native_row = tk.Frame(logs, bg=PANEL)
        self.native_row.columnconfigure(1, weight=1)
        label(self.native_row, "Entrada EWR:", fg=MUTED).grid(row=0, column=0, sticky="w", padx=(0, 6))
        self.native_input = entry(self.native_row)
        self.native_input.grid(row=0, column=1, sticky="ew", padx=(0, 6))
        self.native_input.bind("<Return>", lambda _: self.send_native())
        self.send_btn = button(self.native_row, "Enviar", self.send_native, small=True)
        self.send_btn.grid(row=0, column=2)
        self.stop_btn = button(self.native_row, "Detener búsqueda", self.stop_search, small=True)
        self.stop_btn.grid(row=0, column=3, padx=(6, 0))
        self.progress = RoundedProgress(logs, maximum=100, thickness=4)
        self.progress.pack(fill="x", padx=16, pady=(11, 6))
        self.banner = tk.StringVar(value="Listo · sin operación activa")
        self.banner_label = label(logs, textvariable=self.banner, fg=MUTED, font=(FONT, 9), wraplength=760)
        self.banner_label.pack(fill="x", padx=16, pady=(0, 12))

        footer = tk.Frame(shell, bg=BG)
        footer.grid(row=5, column=0, sticky="ew", pady=(10, 0))
        footer.columnconfigure(0, weight=1)
        footer_text = label(footer, "R / Reset · Interfaz independiente de Epson", fg=DIM, font=(FONT, 9))
        footer_text.grid(row=0, column=0, sticky="w")
        self.backup_btn = button(footer, "Carpeta de respaldos", self.open_backups, small=True)
        self.backup_btn.grid(row=0, column=1, sticky="e", padx=(8, 0))

        self.layout_probe = (brand, self.badge_label, self.light_button, self.prints_btn, self.combo,
                             self.detect_btn, self.ip_btn, self.advanced_btn,
                             *self.buttons, self.detail_button, self.export_btn, self.backup_btn)
        layout_mode = {"width": None, "columns": None, "connection": None, "header": None, "logs": None}
        scale = max(1.0, float(self.root.tk.call("tk", "scaling")) / 1.3333)
        def wrap(widget, pixels):
            pixels = max(70, int(pixels))
            if int(widget.cget("wraplength")) != pixels:
                widget.configure(wraplength=pixels)
        def responsive(_=None):
            vw = self.viewport.winfo_width()
            if vw < 60:
                return
            margin = 22 if vw >= 1000 else 13
            width = max(1, vw - margin*2)
            if layout_mode["width"] != width:
                layout_mode["width"] = width
                self.viewport.coords(window_id, margin, 14)
                self.viewport.itemconfigure(window_id, width=width)
            # Stack by measured width / DPI, not a fixed desktop assumption.
            two = width >= max(880, int(900*scale))
            if layout_mode["columns"] != two:
                layout_mode["columns"] = two
                status.grid_configure(row=0, column=0, padx=(0, 7) if two else 0, pady=0 if two else (0, 12))
                actions.grid_configure(row=0 if two else 1, column=1 if two else 0, padx=(7, 0) if two else 0)
                body.columnconfigure(0, weight=5 if two else 1)
                body.columnconfigure(1, weight=4 if two else 0)
            single_connection = width < connection_buttons.winfo_reqwidth() + max(270, int(250*scale)) + 48
            if layout_mode["connection"] != single_connection:
                layout_mode["connection"] = single_connection
                selector.grid_configure(columnspan=2 if single_connection else 1,
                                        padx=(18, 18) if single_connection else (18, 10),
                                        pady=(0, 8) if single_connection else (0, 15))
                connection_buttons.grid_configure(row=2 if single_connection else 1, column=0 if single_connection else 1,
                                                  columnspan=2 if single_connection else 1,
                                                  sticky="ew" if single_connection else "e",
                                                  padx=18 if single_connection else (0, 18))
                for col in range(3):
                    connection_buttons.columnconfigure(col, weight=1 if single_connection else 0)
            stack_header = width < brand.winfo_reqwidth() + tools.winfo_reqwidth() + 24
            if layout_mode["header"] != stack_header:
                layout_mode["header"] = stack_header
                tools.grid_configure(row=1 if stack_header else 0, column=0 if stack_header else 1,
                                     sticky="w" if stack_header else "e",
                                     pady=(9, 0) if stack_header else 0)
            stack_logs = width < log_title.winfo_reqwidth() + log_tools.winfo_reqwidth() + 64
            if layout_mode["logs"] != stack_logs:
                layout_mode["logs"] = stack_logs
                log_tools.grid_configure(row=1 if stack_logs else 0, column=0 if stack_logs else 1,
                                         sticky="w" if stack_logs else "e",
                                         pady=(7, 0) if stack_logs else 0)
            wrap(self.update_label, width - 36)
            wrap(footer_text, width - self.backup_btn.winfo_reqwidth() - 15)
            wrap(self.banner_label, width - 36)
            wrap(self.model_label, max(120, status.winfo_width()-38))
            wrap(self.detail_label, max(120, status.winfo_width()-38))
            wrap(self.gauge_label, max(120, gauge.winfo_width()-int(120*scale)))
            wrap(self.warning, max(120, actions.winfo_width()-38))
            self.viewport.configure(scrollregion=(0, 0, vw, max(self.viewport.winfo_height(), shell.winfo_reqheight()+28)))
        self.viewport.bind("<Configure>", responsive)
        shell.bind("<Configure>", responsive)
        status.bind("<Configure>", responsive, add="+")
        actions.bind("<Configure>", responsive, add="+")
        tools.bind("<Configure>", responsive, add="+")
        log_tools.bind("<Configure>", responsive, add="+")
        self.root.after_idle(responsive)
        def dashboard_wheel(event):
            if event.widget.winfo_toplevel() != self.root:
                return
            if isinstance(event.widget, (tk.Text, tk.Entry, ttk.Combobox, ttk.Treeview, ttk.Scrollbar)):
                return
            self.viewport.yview_scroll(-1 if event.delta > 0 else 1, "units")
        self.root.bind_all("<MouseWheel>", dashboard_wheel, add="+")

    def selected(self):
        i = self.combo.current()
        return self.targets[i] if 0 <= i < len(self.targets) else None
    def controls(self):
        ready = not self.busy and not self.printing_busy()
        self.combo.configure(state="readonly" if ready and self.targets else "disabled")
        for b in (self.detect_btn, self.ip_btn, self.advanced_btn):
            b.configure(state="normal" if ready else "disabled")
        selected = self.selected()
        for b in self.buttons:
            b.configure(state="normal" if ready and selected else "disabled")
        self.action_hint.set("Impresión en curso. Espere antes de usar EWR." if self.printing_busy() else
                             "Operación en curso. No desconecte la impresora." if self.busy else
                             "Realice el mantenimiento físico de las almohadillas antes de restablecer." if selected else
                             "Seleccione una impresora para habilitar las acciones.")
        native = self.busy and self.active_request is not None and self.active_request.interactive
        for w in (self.native_input, self.send_btn):
            w.configure(state="normal" if native else "disabled")
        can_stop = self.busy and self.active_request and self.active_request.can_stop
        self.stop_btn.configure(state="normal" if can_stop else "disabled")
        if native or can_stop:
            if not self.native_row.winfo_manager():
                self.native_row.pack(fill="x", padx=12, pady=(5, 0), before=self.progress)
            if native:
                self.native_input.configure(state="normal")
        elif self.native_row.winfo_manager():
            self.native_row.pack_forget()
        self.export_btn.configure(state="disabled" if self.exporting else "normal")
        if self.print_window is not None:
            self.print_window.controls()

    def clear_status(self):
        t = self.selected()
        self.model.set(t.model if t and t.model else "Sin lectura")
        self.details.set("Serie: —   Firmware: —   Estado: —")
        self.max_pct.set("Ocupación máxima · sin lectura")
        self.pct_value.set("—")
        self.meter["value"] = 0
        self.table.delete(*self.table.get_children())
        self.table.insert("", "end", values=("Sin datos de EWR", "—", "—", "—"), tags=("even",))
    def select(self, event=None):
        self.clear_status()
        self.controls()
        self.idle_badge()
    def set_targets(self, targets, confirmed=True):
        self.targets = targets
        self.connected = bool(targets) and confirmed
        self.combo.configure(values=[t.label for t in targets])
        if targets:
            self.combo.current(0)
        else:
            self.combo.set("No se encontraron impresoras")
        self.select()
        self.banner.set(f"{len(targets)} impresora(s) detectada(s).")
    def target_request(self, mode, **options):
        t = self.selected()
        if t is None:
            raise EwrError("Seleccione una impresora o use Avanzado.")
        return Request(mode, "usb" if t.transport == "USB" else "ip",
                       str(t.index) if t.transport == "USB" else t.locator, t.model, **options)

    def detect(self):
        def done(out):
            self.set_targets(parse_targets(out.data), confirmed=out.ok)
            self.show_outcome(out, "list")
            if not out.ok:
                self.banner.set(out.error or f"EWR: código {out.code}")
        self.launch(Request("list"), callback=done)

    def manual(self):
        ip = simpledialog.askstring("Conexión IP", "Dirección IP de la Epson:", parent=self.root)
        if ip and ip.strip():
            self.set_targets([Target("IP", ip.strip())], confirmed=False)
            self.read()

    def read(self):
        status = self.target_request("status")
        info = self.target_request("info")
        def done(pair):
            first, second = pair
            self.connected = bool(first.ok or second.ok)
            self.render(first.data, second.data)
            self.show_outcome(first, "status", popup=False)
            self.show_outcome(second, "info", popup=False)
            if not first.ok or not second.ok:
                errors = [out.error or f"EWR: código {out.code}" for out in pair if not out.ok]
                self.set_badge("Error")
                self.banner.set(" | ".join(errors))
                messagebox.showwarning("EWR", "\n".join(errors), parent=self.root)
        self.clear_status()
        self.active_request = status
        self.start("Consultando estado e información", lambda emit: (self.engine.run(status, emit), self.engine.run(info, emit)), done)

    def render(self, data, info=None):
        info = info or {}
        self.clear_status()
        self.table.delete(*self.table.get_children())
        p = data.get("printer") or {}
        self.model.set(data.get("model") or info.get("model") or "Sin modelo")
        self.details.set(f"Serie: {val(info.get('serial') or p.get('serial'))}   |   Firmware: {val(info.get('firmware'))}\nEstado: {val(p.get('state'))}   {val(p.get('error'))}")
        percentages = []
        pads = data.get("pads") or []
        for pad in pads:
            pct = pad.get("percent")
            if type(pct) in (int, float):
                percentages.append(pct)
            self.table.insert("", "end", values=(val(pad.get("name")), val(pad.get("used")), val(pad.get("max")), val(pct) + "%" if pct is not None else "—"))
        if percentages:
            m = max(percentages)
            self.meter["value"] = min(100, max(0, m))
            self.pct_value.set(f"{m:g}%")
            self.max_pct.set(f"Ocupación máxima · {len(pads)}/{val(data.get('pads_total'))} contadores")
        else:
            self.max_pct.set(f"Ocupación no informada | {len(pads)}/{val(data.get('pads_total'))} contadores")
        self.table.insert("", "end", values=("Caja mantenimiento (libre)", val(p.get("maintenance_box")), "100", val(p.get("maintenance_box")) + "%" if p.get("maintenance_box") is not None else "—"))
        for c in info.get("counters") or []:
            key = str(c.get("key") or "Contador")
            name = {"total_print_page_counter":"Páginas impresas (total)"}.get(key, key.replace("_"," "))
            self.table.insert("", "end", values=(name, val(c.get("value")), "—", "—"))
        for ink in p.get("inks") or []:
            self.table.insert("", "end", values=("Tinta " + val(ink.get("color")), val(ink.get("level")), "100", val(ink.get("status"))))
        for error in info.get("fatal_errors") or []:
            self.table.insert("", "end", values=("Error " + val(error.get("kind")) + " / " + val(error.get("slot")), val(error.get("code")), "—", "—"))
        for i, row_id in enumerate(self.table.get_children()):
            self.table.item(row_id, tags=("odd" if i % 2 else "even",))
        self.log("Información técnica: " + json.dumps(info, ensure_ascii=False), detail=True)
        if data.get("reset_covers") is not None:
            self.log("Cobertura de reset (EWR): " + json.dumps(data["reset_covers"], ensure_ascii=False), detail=True)
        if info.get("first_use") is not None:
            self.log("Primer uso (valor bruto EWR): " + str(info["first_use"]), detail=True)
        self.banner.set("Lectura recibida · — significa dato no informado por EWR.")
    def prepare(self, confirm):
        self.launch(self.target_request("reset" if confirm else "dry-run"))

    def restore(self):
        path = filedialog.askopenfilename(parent=self.root, title="Respaldo o dump original de EWR",
                                          initialdir=str(self.backup_folder()),
                                          filetypes=[("Archivos EWR", "*.json *.txt"), ("Todos", "*")])
        if path:
            self.advanced("restore", path)

    def launch(self, req, callback=None):
        if self.busy or self.printing_busy():
            return False
        try:
            args = req.flags()
        except Exception as exc:
            messagebox.showerror("Parámetros", str(exc), parent=self.root)
            return False
        if req.changes or req.soft_reset or req.consent == "force":
            notice = {
                "reset": "Realice primero el mantenimiento físico de las almohadillas. El motor determina qué escribe y guarda su respaldo según sus capacidades.",
                "restore": "Se devolverán los bytes que EWR determine desde el archivo. Podría reaparecer el bloqueo; use el archivo de esta impresora.",
                "restore-all": "Esta función experimental escribe más que contadores. NO está habilitada en la distribución oficial 1.6.2; se mostrará la respuesta real del motor.",
                "nozzle-check": "Cargue papel común.",
                "head-clean": "La limpieza consume tinta y llena las almohadillas; utilice el nivel necesario.",
                "power-clean": "La carga de tinta consume mucha tinta y puede llenar rápidamente las almohadillas o la caja de mantenimiento. Úsela solo si la limpieza normal no resolvió el problema.",
                "find-addresses": "EWR realiza tres lecturas alrededor de dos limpiezas, con consumo real de tinta. No es una simulación."
            }.get(req.mode, "")
            if req.cartridge and not req.dry:
                notice += "\nReset de niveles de cartucho: no añade tinta física."
            if req.soft_reset:
                notice += "\nDiagnóstico: EWR reinicializará el canal USB."
            if req.consent == "force":
                notice += "\nPELIGRO: --force-yes omite protecciones de EWR, incluido modelo/errores/respaldo. Puede dañar la configuración de la impresora. Nunca se activa automáticamente."
            if req.route == "factory-as-print-data":
                notice += "\nRuta experimental no documentada en --help."
            preview = subprocess.list2cmdline(["ewr.exe", *args])
            if not messagebox.askyesno("Confirmación EWR", notice + "\n\n" + preview + "\n\n¿Ejecutar?", icon="warning", default="no", parent=self.root):
                return False
            if req.consent == "force" or req.mode == "power-clean" or (req.mode == "head-clean" and req.level == "strong") or req.mode == "restore-all":
                token = "FORZAR" if req.consent == "force" else "CONFIRMAR"
                if simpledialog.askstring("Confirmación adicional", f"Escriba {token}:", parent=self.root) != token:
                    return False
        self.active_request = req
        self.start("EWR / " + req.mode, lambda emit: self.engine.run(req, emit),
                   callback or (lambda out: self.finish_request(req, out)))
        return True

    def show_outcome(self, out, mode, popup=True):
        if out.native:
            self.banner.set(f"EWR (texto nativo): código de salida {out.code}. Consulte el registro.")
            if out.code:
                self.set_badge("Error")
            else:
                self.idle_badge()
            if out.code and popup:
                messagebox.showwarning("EWR", f"Código de salida {out.code}. Lea el error original en el registro.", parent=self.root)
            return
        if out.ok:
            self.idle_badge()
            self.banner.set(f"EWR: {mode} · ok=true · salida {out.code}")
            self.log(f"EWR · {mode} · ok=true · salida {out.code}", kind="event")
        else:
            error = out.error or f"EWR: código de salida {out.code}"
            self.set_badge("Error")
            self.banner.set(error)
            self.log(error, kind="error")
            if popup:
                messagebox.showwarning("EWR", error, parent=self.root)
        backup = out.data.get("backup") or {}
        if backup.get("file"):
            self.log("Respaldo informado por EWR: " + str(backup["file"]))

    def finish_request(self, req, out):
        if not out.native:
            if req.mode == "list":
                self.set_targets(parse_targets(out.data), confirmed=out.ok)
            elif req.mode in ("status", "dry-run"):
                self.render(out.data)
            elif req.mode == "info":
                self.render({"model": out.data.get("model"), "printer": out.data.get("printer")}, out.data)
            elif req.mode == "help":
                self.log(out.data.get("usage") or json.dumps(out.data, ensure_ascii=False))
            if out.data.get("file"):
                self.log("Archivo generado por EWR: " + str(out.data["file"]))
        self.show_outcome(out, req.mode)
        if req.mode in ("reset", "restore", "restore-all") and not req.dry and (out.ok or (out.native and out.code == 0)):
            messagebox.showinfo("EWR", "Consulte el resultado del motor. Si la escritura finalizó, apague y encienda la impresora y vuelva a consultar su estado.", parent=self.root)

    def advanced(self, initial="status", source=""):
        if self.busy or self.printing_busy():
            return
        win = tk.Toplevel(self.root)
        win.title("R / EWR · Todos los comandos")
        win.configure(bg=BG)
        win.transient(self.root)
        win.geometry(f"{min(760, win.winfo_screenwidth()-40)}x{min(680, win.winfo_screenheight()-90)}")
        win.minsize(min(620, win.winfo_screenwidth()-40), min(460, win.winfo_screenheight()-90))
        win.grab_set()
        win.after_idle(lambda: dark_titlebar(win))
        panel = card(win)
        panel.pack(fill="both", expand=True, padx=12, pady=12)
        label(panel, "Comandos del motor EWR", font=(FONT, 18, "bold")).pack(anchor="w", padx=16, pady=(14, 4))
        label(panel, "Los parámetros se envían a ewr.exe; el motor valida las combinaciones y el modelo.", fg=MUTED, wraplength=690).pack(anchor="w", padx=12, pady=(0, 8))
        scroll_area = tk.Frame(panel, bg=PANEL)
        scroll_area.pack(fill="both", expand=True, padx=12)
        canvas = tk.Canvas(scroll_area, bg=PANEL, highlightthickness=0)
        sb = ttk.Scrollbar(scroll_area, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        form = tk.Frame(canvas, bg=PANEL)
        frame_id = canvas.create_window((0, 0), window=form, anchor="nw")
        form.bind("<Configure>", lambda _: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(frame_id, width=e.width))
        form.columnconfigure(1, weight=1)
        t = self.selected()
        transport = "usb" if t and t.transport == "USB" else "ip" if t else "auto"
        locator = str(t.index) if t and t.transport == "USB" else t.locator if t else ""
        fields = {}
        def row(i, key, caption, value, choices=None):
            label(form, caption).grid(row=i, column=0, sticky="w", pady=2, padx=(0, 8))
            var = tk.StringVar(value=value)
            fields[key] = var
            if choices:
                w = RoundedField(form, combo=True, textvariable=var, values=choices, state="readonly", width=18)
            else:
                w = entry(form, textvariable=var)
            w.grid(row=i, column=1, sticky="ew", pady=4)
            return w
        row(0, "mode", "Acción", initial, MODES)
        row(1, "transport", "Conexión", transport, ("auto", "usb", "ip", "ip-auto"))
        row(2, "locator", "N.º USB / dirección IP", locator)
        row(3, "model", "Modelo o alias (opcional)", t.model if t else "")
        row(4, "source", "Archivo restore / dump", source)
        button(form, "Examinar", lambda: fields["source"].set(filedialog.askopenfilename(parent=win, filetypes=[("Archivos EWR", "*.json *.txt"), ("Todos", "*")]) or fields["source"].get())).grid(row=4, column=2, padx=4)
        row(5, "pattern", "Patrón de inyectores", "normal", ("normal", "alt"))
        row(6, "level", "Nivel de limpieza", "normal", ("gentle", "normal", "medium", "strong"))
        row(7, "group", "Grupo de limpieza", "all", ("all", "black", "color"))
        row(8, "route", "Ruta de mantenimiento", "auto", ("auto", "print-data", "factory-as-print-data"))
        row(9, "consent", "Confirmación", "yes", ("yes", "ask", "force"))
        flags = tk.Frame(form, bg=PANEL)
        flags.grid(row=10, column=0, columnspan=3, sticky="ew", pady=5)
        checks = {}
        for i, (key, caption, default) in enumerate((
            ("dry", "--dry-run", False), ("cartridge", "--cartridge", False),
            ("full", "--full", False), ("all_keys", "--all-keys", False),
            ("soft_reset", "--usb-soft-reset", False), ("offline", "--no-update", True),
            ("native", "Texto / preguntas nativas", False))):
            v = tk.BooleanVar(value=default)
            checks[key] = v
            check = ttk.Checkbutton(flags, text=caption, variable=v)
            check.grid(row=i//2, column=i%2, sticky="w", padx=(0, 12))
            if key == "offline":
                check.state(["disabled"])
        preview = tk.StringVar()
        label(form, "Comando a ejecutar", fg=MUTED).grid(row=11, column=0, sticky="nw", pady=(5, 2))
        preview_box = card(form, fill=BG, radius=8)
        preview_box.grid(row=11, column=1, columnspan=2, sticky="ew", pady=5)
        preview_label = label(preview_box, textvariable=preview, bg=BG, font=(MONO, 9), wraplength=320)
        preview_label.pack(fill="x", padx=10, pady=9)
        preview_box.bind("<Configure>", lambda e: preview_label.configure(wraplength=max(120, e.width-22)), add="+")
        hint = tk.StringVar()
        hint_label = label(form, textvariable=hint, fg=MUTED, wraplength=530, font=(FONT, 9))
        hint_label.grid(row=12, column=0, columnspan=3, sticky="ew", pady=(5, 8))
        form.bind("<Configure>", lambda e: hint_label.configure(wraplength=max(150, e.width-12)), add="+")
        win.bind("<MouseWheel>", lambda e: canvas.yview_scroll(-1 if e.delta > 0 else 1, "units") if not isinstance(e.widget, (tk.Entry, ttk.Combobox)) else None, add="+")
        def request():
            params = {k: v.get() for k, v in fields.items()}
            params.update({k: v.get() for k, v in checks.items()})
            if params["consent"] == "ask":
                params["native"] = True
            if params["mode"] in ("list", "help"):
                params.update(transport="auto", locator="", model="")
            if params["mode"] == "find-key":
                params["model"] = ""
            return Request(**params)
        def update(*_):
            try:
                req = request()
                preview.set(subprocess.list2cmdline(["ewr.exe", *req.flags()]))
                hint.set(("Modo texto: responda a las preguntas originales en Entrada EWR. " if req.interactive else "JSON Lines v1: resultados y errores originales en Registro. ")
                         + ("USB requerido para dump, cartridge y búsquedas. " if req.mode in ("dump", "find-key", "find-addresses") or req.cartridge else "")
                         + ("restore-all: deshabilitado en release oficial. " if req.mode == "restore-all" else "")
                         + ("all-keys puede tardar horas. " if req.all_keys else "")
                         + ("force omite protecciones. " if req.consent == "force" else "")
                         + "EWR se ejecuta siempre con --no-update.")
            except Exception as exc:
                preview.set(str(exc))
        for v in (*fields.values(), *checks.values()):
            v.trace_add("write", update)
        update()
        actions = tk.Frame(panel, bg=PANEL)
        actions.pack(fill="x", padx=12, pady=10)
        def execute():
            req = request()
            try:
                req.flags()
            except Exception as exc:
                messagebox.showerror("Parámetros", str(exc), parent=win)
                return
            win.destroy()
            self.launch(req)
        button(actions, "Ejecutar comando", execute, True).pack(side="right")
        button(actions, "Cerrar", win.destroy).pack(side="right", padx=6)

    def send_native(self):
        value = self.native_input.get()
        if len(value) > 2048:
            messagebox.showwarning("EWR", "Respuesta demasiado larga.", parent=self.root)
            return
        self.native_input.delete(0, "end")
        def send():
            try:
                self.engine.send(value)
                self.events.put(("log", "[stdin EWR] " + value))
            except Exception as exc:
                self.events.put(("log", str(exc)))
        threading.Thread(target=send, daemon=True).start()

    def stop_search(self):
        if messagebox.askyesno("EWR", "¿Detener la búsqueda de claves de lectura?", default="no", parent=self.root):
            try:
                self.engine.stop_read()
            except Exception as exc:
                self.log(str(exc))

    def stop_animation(self):
        if self.animating:
            self.progress.stop()
            self.animating = False

    def update_activity(self):
        if not self.busy:
            self.stop_animation()
            self.progress.configure(mode="determinate", maximum=100, value=0)
        elif self.activity_known is not None:
            self.stop_animation()
            index, total = self.activity_known
            self.progress.configure(mode="determinate", maximum=total, value=min(total, max(0, index)))
        elif self.light_mode.get():
            self.stop_animation()
            self.progress.configure(mode="determinate", maximum=100, value=0)
        elif not self.animating:
            self.progress.configure(mode="indeterminate", maximum=100, value=0)
            self.progress.start(95)
            self.animating = True

    def start(self, title, work, done):
        if self.busy or self.printing_busy():
            return
        self.busy = True
        self.callback = done
        self.activity_known = None
        self.set_badge("Buscando" if self.active_request and self.active_request.mode in ("list", "find-key", "find-addresses") else "En curso")
        self.controls()
        self.banner.set(title + " · En curso")
        self.update_activity()
        def worker():
            try:
                result = work(lambda kind, value: self.events.put((kind, value)))
                self.events.put(("done", result))
            except Exception as exc:
                self.events.put(("error", str(exc)))
        threading.Thread(target=worker, daemon=False).start()

    def poll(self):
        deadline = time.monotonic() + 0.014
        last_event = None
        for _ in range(100):
            if time.monotonic() >= deadline:
                break
            try:
                kind, item = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "printers_changed":
                self.auto_pending = True
                if self.print_window is not None and not self.print_window.busy:
                    self.print_window.refresh()
            elif kind == "auto_detect_done":
                self.finish_auto_detect(item)
            elif kind == "print_event":
                window, event, value = item
                if window is self.print_window:
                    window.receive(event, value)
            elif kind == "update_available":
                self.show_update(item)
            elif kind == "log":
                self.log(str(item))
            elif kind == "raw":
                self.log(str(item), detail=True, kind="raw")
            elif kind == "text":
                tag, chunk = item
                self.log("[" + tag + "] " + chunk, kind="error" if tag == "stderr" else "event")
            elif kind == "event":
                level = str(item.get("level") or "info").upper()
                self.log(f"[{level}] {item.get('code')}: {item.get('message') or ''}",
                         kind="error" if level == "ERROR" else "event")
                last_event = item
            elif kind in ("export_done", "export_error"):
                self.exporting = False
                self.controls()
                if kind == "export_error":
                    messagebox.showerror("Exportación", str(item), parent=self.root)
                else:
                    self.log("Registro completo exportado: " + str(item))
            elif kind in ("done", "error"):
                last_event = None
                callback, self.callback = self.callback, None
                self.busy = False
                self.active_request = None
                self.activity_known = None
                self.update_activity()
                self.controls()
                self.flush_log()
                if kind == "error":
                    self.set_badge("Error")
                    self.banner.set("Operación detenida / no confirmada")
                    self.log("ERROR: " + str(item), kind="error")
                    messagebox.showerror("EWR", str(item), parent=self.root)
                else:
                    self.idle_badge()
                    self.banner.set("Operación finalizada. Consulte el registro.")
                    try:
                        callback(item)
                    except Exception as exc:
                        self.set_badge("Error")
                        self.log("ERROR interfaz: " + str(exc), kind="error")
                        messagebox.showerror("R / Reset", str(exc), parent=self.root)
        if last_event is not None and self.busy:
            i, n = last_event.get("index"), last_event.get("total")
            self.activity_known = (i, n) if type(i) is int and type(n) is int and n > 0 else None
            self.update_activity()
            self.banner.set(str(last_event.get("message") or "En curso"))
        self.flush_log()
        if self.auto_pending and not self.busy and not self.printing_busy() and self.root.grab_current() is None:
            self.auto_detect()
        self.root.after(12 if not self.events.empty() else (85 if self.busy or self.printing_busy() else 140), self.poll)

    def log(self, text, detail=False, kind="meta"):
        s = datetime.datetime.now().strftime("%H:%M:%S") + "  " + text
        self.log_file.write(s + "\n")
        visible = s if len(s) <= 1600 else s[:1600] + " … [completo en Exportar]"
        row = (visible, kind)
        self.detail_tail.append(row)
        if not detail:
            self.summary_tail.append(row)
        if self.technical.get() or not detail:
            self.pending_log.append(row)
        if self.flush_id is None and self.pending_log:
            self.flush_id = self.root.after_idle(self.on_log_idle)

    def on_log_idle(self):
        self.flush_id = None
        self.flush_log()

    def flush_log(self):
        if self.flush_id is not None:
            self.root.after_cancel(self.flush_id)
            self.flush_id = None
        if not self.pending_log:
            return
        follow = self.console.yview()[1] >= 0.98
        pieces = []
        for value, tag in self.pending_log:
            pieces.extend((value + "\n", (tag,)))
        self.pending_log.clear()
        self.console.configure(state="normal")
        self.console.insert("end", *pieces)
        lines = int(self.console.index("end-1c").split(".")[0])
        if lines > 550:
            self.console.delete("1.0", f"{lines-350}.0")
        if follow:
            self.console.see("end")
        self.console.configure(state="disabled")

    def redraw_log(self):
        self.detail_button.set_text("Detalle JSON: Sí" if self.technical.get() else "Detalle JSON: No")
        tail = self.detail_tail if self.technical.get() else self.summary_tail
        self.pending_log.clear()
        self.console.configure(state="normal")
        self.console.delete("1.0", "end")
        self.console.configure(state="disabled")
        self.pending_log.extend(tail)
        self.flush_log()
        self.console.see("end")

    def export(self):
        if self.exporting:
            return
        path = filedialog.asksaveasfilename(parent=self.root, defaultextension=".txt",
                                            filetypes=[("Registro de texto", "*.txt"), ("Todos", "*")])
        if not path:
            return
        try:
            if Path(path).resolve() == self.log_path.resolve():
                raise OSError("Seleccione una ruta diferente al registro temporal.")
            self.log_file.flush()
            size = self.log_path.stat().st_size
        except OSError as exc:
            messagebox.showerror("Exportación", str(exc), parent=self.root)
            return
        self.exporting = True
        self.controls()
        def copy_log():
            try:
                remaining = size
                with self.log_path.open("rb") as src, open(path, "wb") as dst:
                    while remaining:
                        data = src.read(min(256 * 1024, remaining))
                        if not data:
                            raise OSError("El registro temporal se interrumpió.")
                        dst.write(data)
                        remaining -= len(data)
                self.events.put(("export_done", path))
            except Exception as exc:
                self.events.put(("export_error", str(exc)))
        threading.Thread(target=copy_log, daemon=False).start()

    def backup_folder(self):
        local = BASE / "engine" / "backups"
        if local.is_dir():
            return local
        fallback = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "EWR" / "backups"
        return fallback if fallback.is_dir() else BASE / "engine"
    def open_backups(self):
        try:
            os.startfile(str(self.backup_folder()))
        except (OSError, AttributeError) as exc:
            messagebox.showerror("Respaldos", str(exc), parent=self.root)
    def close(self):
        if self.busy or self.exporting or self.printing_busy():
            messagebox.showwarning("Operación en curso", "Espere a que termine la operación o exportación antes de cerrar.", parent=self.root)
        else:
            self.monitor_stop.set()
            self.stop_animation()
            if self.flush_id is not None:
                self.root.after_cancel(self.flush_id)
                self.flush_id = None
            self.log_file.close()
            self.log_dir.cleanup()
            self.root.destroy()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        try:
            engine = Ewr(BASE / "engine")
            engine.check_files()
            out = engine.run(Request("help"), lambda *_: None)
            advertised = ("--status", "--list", "--model", "--interface", "--ip", "--dry-run",
                          "--dump", "--full", "--restore", "--info", "--nozzle-check", "--head-clean",
                          "--power-clean", "--clean-group", "--print-data", "--find-addresses", "--find-key",
                          "--all-keys", "--yes", "--force-yes", "--cartridge", "--no-update", "--usb-soft-reset",
                          "--json", "--json-version", "--help")
            missing = [flag for flag in advertised if flag not in out.data.get("usage", "")]
            if not out.ok or missing:
                raise RuntimeError("EWR real no devolvió la ayuda esperada: " + str(missing))
            if not (ASSETS / "app.ico").is_file():
                raise RuntimeError("Icono no incluido")
            # Smoke-test the real UI without connecting a printer or sending writes.
            root = tk.Tk()
            root.withdraw()
            app = App(root, check_updates=False, auto_detect=False)
            root.deiconify()
            root.update_idletasks()
            try:
                # Exercise the real widgets at desktop and compact widths.
                # No printer command is invoked by these layout checks.
                app.set_badge("Conectado")  # longest common status, UI fixture only
                for requested in (1160, 790):
                    width = max(root.minsize()[0], min(requested, root.winfo_screenwidth()-32))
                    height = max(root.minsize()[1], min(780, root.winfo_screenheight()-86))
                    root.geometry(f"{width}x{height}")
                    root.update()
                    for _ in range(3):
                        root.update_idletasks()
                    left = app.viewport.winfo_rootx()
                    right = left + app.viewport.winfo_width()
                    for widget in app.layout_probe:
                        assert widget.winfo_width() > 2, str(widget)
                        assert widget.winfo_rootx() >= left-2, str(widget)
                        assert widget.winfo_rootx() + widget.winfo_width() <= right+2, str(widget)
                app.set_badge("Listo")
                assert not app.update_card.winfo_manager()
                app.show_update(("1.7.0", updates.RELEASES + "v1.7.0"))
                root.update_idletasks()
                assert app.update_card.winfo_manager() == "grid"
                assert app.update_btn.winfo_rootx() + app.update_btn.winfo_width() <= app.viewport.winfo_rootx() + app.viewport.winfo_width()
                app.update_card.grid_remove()
                assert not app.update_card.winfo_manager()
                assert all(b.cget("state") == "disabled" and b.shape is not None for b in app.buttons)
                for b in app.buttons:
                    assert b.itemcget(b.shape, "fill") == ui.DISABLED[0]
                    assert b.itemcget(b.shape, "outline") == ui.DISABLED[1]
                calls = []
                probe = button(app.shell, "UI test", lambda: calls.append(True))
                probe.configure(state="disabled")
                probe.invoke()
                assert not calls
                probe.configure(state="normal")
                probe.invoke()
                assert calls == [True]
                app.light_mode.set(False)
                probe._enter(None)
                assert probe.animation is not None
                app.light_mode.set(True)
                probe._leave(None)
                assert probe.animation is None
                probe.destroy()
                app.log("UI smoke test", detail=True, kind="raw")
                app.flush_log()
                assert "UI smoke test" not in app.console.get("1.0", "end")
                app.technical.set(True)
                app.redraw_log()
                assert "UI smoke test" in app.console.get("1.0", "end")
                app.technical.set(False)
                app.redraw_log()
                app.busy = True
                app.light_mode.set(True)
                app.update_activity()
                assert not app.animating
                app.light_mode.set(False)
                app.update_activity()
                assert app.animating
                app.busy = False
                app.update_activity()
                assert not app.animating
                assert len(app.buttons) == 7
                import win32print, win32gui, win32con, pywintypes, fitz
                from PIL import Image, ImageWin
                import printing
                with tempfile.TemporaryDirectory() as tmp:
                    path = Path(tmp) / "test.pdf"
                    with fitz.open() as doc:
                        doc.new_page().insert_text((20, 40), "R / Reset")
                        doc.save(str(path))
                    with Image.new("RGB", (32, 48), "white") as img:
                        img.save(Path(tmp) / "test.png")
                    (Path(tmp) / "test.txt").write_text("R / Reset\nPrueba", encoding="utf-8")
                    for ext in ("pdf", "png", "txt"):
                        count = 0
                        for image in printing.pages(Path(tmp) / ("test." + ext), 120, (600, 800)):
                            assert image.width > 0 and image.height > 0
                            count += 1
                        assert count == 1
                import print_queue, print_preview, word_support
                from docx import Document
                from PIL import ImageTk
                with tempfile.TemporaryDirectory() as tmp:
                    folder = Path(tmp)
                    path = folder / "prueba.docx"
                    doc = Document()
                    doc.add_paragraph("R / Reset - Word")
                    doc.save(str(path))
                    assert "R / Reset - Word" in print_preview.docx_excerpt(path)
                    preview = print_preview.render(path, prefer_word=False)
                    assert preview[0] == "image" and preview[1].startswith(b"\x89PNG")
                    import olefile
                    queue_file = folder / "print_queue.json"
                    app.print_window = PrintWindow(app, refresh=False, queue_file=queue_file)
                    window = app.print_window
                    root.update_idletasks()
                    assert window.print_btn.cget("state") == "disabled"
                    window.paths = [str(path)]
                    window.render_files()
                    assert window.file_list.rows[str(path)][1].cget("text") == path.name
                    assert window.file_list.rows[str(path)][2].cget("state") == "normal"
                    root.update_idletasks()
                    from unittest.mock import patch
                    with patch.object(window.file_list, "name_at_pointer", return_value=str(path)):
                        window.preview_path = str(path)
                        window.receive_preview((window.preview_serial, preview))
                        root.update_idletasks()
                        assert window.preview_popup is not None
                        assert window.preview_popup.winfo_children()[0].cget("image")
                        window.hide_preview()
                    window.file_list.selected = {str(path)}
                    window.file_list.paint_selection()
                    assert window.file_list.selected_paths() == [str(path)]
                    window.persist()
                    assert print_queue.load(queue_file, printing.EXTENSIONS) == [str(path)]
                    window.preview_path = str(path)
                    app.light_mode.set(True)
                    assert window.preview_path is None
                    app.light_mode.set(False)
                    window.file_list.rows[str(path)][2].invoke()
                    assert not window.file_list.rows
                    assert print_queue.load(queue_file, printing.EXTENSIONS) == []
                    window.close()
                app.log_file.flush()
                assert "UI smoke test" in app.log_path.read_text(encoding="utf-8")
            finally:
                app.busy = False
                app.close()
            return
        except Exception:
            # A windowed PyInstaller process must report failures to CI, not
            # block on an unhandled-exception dialog.
            import traceback
            try:
                (BASE / "self-test-error.txt").write_text(traceback.format_exc(), encoding="utf-8")
            except OSError:
                pass
            raise SystemExit(1)

    root = tk.Tk()
    App(root)
    root.mainloop()

if __name__ == "__main__":
    main()
