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

BASE = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
ASSETS = Path(getattr(sys, "_MEIPASS", BASE)) / "assets"
# A small, native Tk UI: no webview, GPU effects, or extra dependencies.
BG = "#09090B"
PANEL = "#111114"
SURFACE = "#18181B"
LINE = "#28282D"
WHITE = "#FAFAFA"
MUTED = "#A1A1AA"
DIM = "#71717A"
FONT, MONO = "Segoe UI", "Consolas"

def val(x):
    return "—" if x is None or x == "" else str(x)

def label(parent, text="", **kwargs):
    args = dict(bg=parent.cget("bg"), fg=WHITE, font=(FONT, 10), anchor="w", justify="left", bd=0)
    args.update(kwargs)
    return tk.Label(parent, text=text, **args)

def card(parent):
    return tk.Frame(parent, bg=PANEL, highlightbackground=LINE, highlightthickness=1, bd=0)

def button(parent, text, action, primary=False, risk=False, small=False):
    style = "Primary.TButton" if primary else "Risk.TButton" if risk else "Quiet.TButton" if small else "TButton"
    return ttk.Button(parent, text=text, command=action, style=style, cursor="hand2")

def separator(parent):
    return tk.Frame(parent, height=1, bg=LINE, bd=0)

def entry(parent, **kwargs):
    return tk.Entry(parent, bg=BG, fg=WHITE, insertbackground=WHITE, disabledbackground=PANEL,
                    disabledforeground=DIM, selectbackground="#3F3F46", selectforeground=WHITE,
                    relief="flat", bd=0, highlightthickness=1, highlightbackground=LINE,
                    highlightcolor=MUTED, font=(MONO, 10), **kwargs)

def configure_styles(root):
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", font=(FONT, 10), background=PANEL, foreground=WHITE,
                    bordercolor=LINE, lightcolor=PANEL, darkcolor=PANEL, troughcolor=BG)
    for name, bg, fg, hover, down, border, padding in (
        ("TButton", SURFACE, WHITE, "#242429", "#303036", LINE, (11, 7)),
        ("Primary.TButton", WHITE, BG, "#E4E4E7", "#CFCFD4", WHITE, (12, 8)),
        ("Risk.TButton", PANEL, WHITE, "#27272A", "#34343A", "#52525B", (11, 7)),
        ("Quiet.TButton", PANEL, MUTED, SURFACE, "#27272A", LINE, (9, 5)),
    ):
        style.configure(name, background=bg, foreground=fg, bordercolor=border,
                        lightcolor=bg, darkcolor=bg, focuscolor="#77777F",
                        borderwidth=1, relief="flat", padding=padding,
                        font=(FONT, 10, "bold") if name == "Primary.TButton" else (FONT, 9))
        style.map(name,
                  background=[("disabled", PANEL), ("pressed", down), ("active", hover)],
                  foreground=[("disabled", DIM)],
                  bordercolor=[("disabled", LINE), ("focus", "#A1A1AA"), ("active", "#52525B")],
                  lightcolor=[("disabled", PANEL), ("pressed", down), ("active", hover)],
                  darkcolor=[("disabled", PANEL), ("pressed", down), ("active", hover)])
    style.configure("TCombobox", fieldbackground=BG, background=SURFACE, foreground=WHITE,
                    arrowcolor=MUTED, padding=(9, 7), borderwidth=1, relief="flat")
    style.map("TCombobox", fieldbackground=[("disabled", PANEL), ("readonly", BG)],
              foreground=[("disabled", DIM), ("readonly", WHITE)],
              selectbackground=[("readonly", BG)], selectforeground=[("readonly", WHITE)],
              bordercolor=[("focus", "#A1A1AA")])
    root.option_add("*TCombobox*Listbox.background", SURFACE)
    root.option_add("*TCombobox*Listbox.foreground", WHITE)
    root.option_add("*TCombobox*Listbox.selectBackground", "#3F3F46")
    root.option_add("*TCombobox*Listbox.selectForeground", WHITE)
    root.option_add("*TCombobox*Listbox.font", (FONT, 10))
    style.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=WHITE,
                    borderwidth=0, relief="flat", rowheight=28, font=(MONO, 10))
    style.configure("Treeview.Heading", background=SURFACE, foreground=MUTED,
                    borderwidth=0, relief="flat", padding=(6, 6), font=(FONT, 9, "bold"))
    style.map("Treeview", background=[("selected", "#323238")], foreground=[("selected", WHITE)])
    style.map("Treeview.Heading", background=[("active", SURFACE)])
    style.configure("Vertical.TScrollbar", background="#333338", troughcolor=PANEL,
                    bordercolor=PANEL, lightcolor="#333338", darkcolor="#333338",
                    arrowcolor=DIM, borderwidth=0, width=10, arrowsize=10, relief="flat")
    style.map("Vertical.TScrollbar", background=[("active", "#55555F"), ("pressed", "#66666F")])
    for name, thickness in (("Meter.Horizontal.TProgressbar", 10), ("Activity.Horizontal.TProgressbar", 3)):
        style.configure(name, background=WHITE, troughcolor="#27272A", bordercolor=PANEL,
                        lightcolor=WHITE, darkcolor=WHITE, borderwidth=0, thickness=thickness)
    style.configure("TCheckbutton", background=PANEL, foreground=MUTED, padding=3,
                    indicatorbackground=BG, indicatorforeground=WHITE, focuscolor=LINE)
    style.map("TCheckbutton", background=[("active", PANEL)], foreground=[("active", WHITE)],
              indicatorbackground=[("selected", "#3F3F46"), ("!selected", BG)])
    style.configure("Header.TCheckbutton", background=BG, foreground=MUTED)
    style.map("Header.TCheckbutton", background=[("active", BG)])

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
    def __init__(self, root):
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
        # Only short tails are kept in RAM / Tk. The full log is streamed to disk.
        self.summary_tail = deque(maxlen=350)
        self.detail_tail = deque(maxlen=350)
        self.pending_log = deque(maxlen=350)
        self.flush_id = None
        self.log_dir = tempfile.TemporaryDirectory(prefix="r-reset-")
        self.log_path = Path(self.log_dir.name) / "session.log"
        self.log_file = self.log_path.open("w", encoding="utf-8", newline="\n")
        self.light_mode = tk.BooleanVar(root, value=False)
        self.technical = tk.BooleanVar(root, value=False)
        self.activity_known = None
        self.animating = False
        root.title("R / Reset  ·  Epson service utility")
        screen_w, screen_h = root.winfo_screenwidth(), root.winfo_screenheight()
        width, height = min(1190, screen_w - 30), min(840, screen_h - 84)
        root.geometry(f"{width}x{height}")
        root.minsize(min(810, width), min(650, height))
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

    def set_badge(self, text):
        self.badge.set("●  " + text)
        self.badge_label.configure(fg=WHITE if text in ("Error", "Conectado", "Buscando", "En curso") else MUTED,
                                   highlightbackground="#52525B" if text == "Error" else LINE)

    def idle_badge(self):
        self.set_badge("Conectado" if self.connected and self.selected() else "Listo")

    def build(self):
        shell = tk.Frame(self.root, bg=BG)
        shell.pack(fill="both", expand=True, padx=20, pady=(14, 10))
        shell.columnconfigure(0, weight=1)
        shell.rowconfigure(2, weight=1)

        header = tk.Frame(shell, bg=BG)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        logo = tk.Canvas(header, width=46, height=46, bg=BG, highlightthickness=0)
        logo.pack(side="left")
        # Rounded white tile and the existing geometric R, drawn once.
        logo.create_rectangle(8, 1, 38, 45, fill=WHITE, outline=WHITE)
        logo.create_rectangle(1, 8, 45, 38, fill=WHITE, outline=WHITE)
        for x, y in ((1, 1), (31, 1), (1, 31), (31, 31)):
            logo.create_oval(x, y, x+14, y+14, fill=WHITE, outline=WHITE)
        logo.create_polygon(11,35,11,11,28,11,36,19,36,24,29,31,37,36,28,36,20,27,19,27,19,36, fill=BG)
        logo.create_rectangle(19,17,27,22, fill=WHITE, outline=WHITE)
        brand = tk.Frame(header, bg=BG)
        brand.pack(side="left", padx=12)
        label(brand, "R / RESET", font=(FONT, 20, "bold")).pack(anchor="w")
        label(brand, "Servicio y mantenimiento Epson", fg=MUTED, font=(FONT, 9)).pack(anchor="w")
        self.badge = tk.StringVar(value="●  Listo")
        self.badge_label = label(header, textvariable=self.badge, bg=PANEL, fg=MUTED,
                                 font=(FONT, 10, "bold"), padx=12, pady=6,
                                 highlightthickness=1, highlightbackground=LINE)
        self.badge_label.pack(side="right")
        ttk.Checkbutton(header, text="Modo ligero", variable=self.light_mode,
                        command=self.update_activity, style="Header.TCheckbutton").pack(side="right", padx=(5, 12))
        label(header, "EWR 1.6.2", fg=DIM, font=(MONO, 9)).pack(side="right", padx=(0, 8))

        conn = card(shell)
        conn.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        conn.columnconfigure(0, weight=1)
        label(conn, "01   CONEXIÓN", fg=MUTED, font=(FONT, 9, "bold")).grid(row=0, column=0, sticky="w", padx=16, pady=(9, 2))
        row = tk.Frame(conn, bg=PANEL)
        row.grid(row=1, column=0, sticky="ew", padx=16, pady=(2, 12))
        self.combo = ttk.Combobox(row, state="readonly", width=14)
        self.combo.set("Seleccione una impresora")
        self.combo.pack(side="left", fill="x", expand=True)
        self.combo.bind("<<ComboboxSelected>>", self.select)
        self.detect_btn = button(row, "Detectar USB / red", self.detect, primary=True)
        self.detect_btn.pack(side="left", padx=(8, 0))
        self.ip_btn = button(row, "Conectar IP", self.manual)
        self.ip_btn.pack(side="left", padx=(6, 0))
        self.advanced_btn = button(row, "Avanzado", self.advanced)
        self.advanced_btn.pack(side="left", padx=(6, 0))

        # The center can scroll on short displays; the connection and log stay visible.
        center = tk.Frame(shell, bg=BG)
        center.grid(row=2, column=0, sticky="nsew")
        center.columnconfigure(0, weight=1)
        center.rowconfigure(0, weight=1)
        view = tk.Canvas(center, bg=BG, highlightthickness=0, bd=0, height=1, width=1)
        view.grid(row=0, column=0, sticky="nsew")
        view_scroll = ttk.Scrollbar(center, orient="vertical", command=view.yview)
        view_scroll.grid(row=0, column=1, sticky="ns", padx=(4, 0))
        view.configure(yscrollcommand=view_scroll.set)
        body = tk.Frame(view, bg=BG)
        window_id = view.create_window(0, 0, window=body, anchor="nw")
        def sync_center(_=None):
            width = max(1, view.winfo_width())
            height = max(1, view.winfo_height(), body.winfo_reqheight())
            if (int(float(view.itemcget(window_id, "width"))) != width or
                    int(float(view.itemcget(window_id, "height"))) != height):
                view.itemconfigure(window_id, width=width, height=height)
            view.configure(scrollregion=(0, 0, width, height))
        view.bind("<Configure>", sync_center)
        body.bind("<Configure>", sync_center)
        view.bind("<MouseWheel>", lambda e: view.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        body.columnconfigure(0, weight=5, minsize=365)
        body.columnconfigure(1, weight=4, minsize=325)
        body.rowconfigure(0, weight=1)
        status = card(body)
        status.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        status.columnconfigure(0, weight=1)
        status.rowconfigure(5, weight=1)
        label(status, "02   DISPOSITIVO", fg=MUTED, font=(FONT, 9, "bold")).grid(row=0, column=0, sticky="w", padx=16, pady=(13, 2))
        self.model = tk.StringVar(value="Sin lectura")
        label(status, textvariable=self.model, font=(FONT, 20, "bold")).grid(row=1, column=0, sticky="ew", padx=16)
        self.details = tk.StringVar(value="Serie: —   Firmware: —   Estado: —")
        self.detail_label = label(status, textvariable=self.details, fg=MUTED, font=(MONO, 9), wraplength=380)
        self.detail_label.grid(row=2, column=0, sticky="ew", padx=16, pady=(3, 8))
        status.bind("<Configure>", lambda e: self.detail_label.configure(wraplength=max(220, e.width-34)))
        separator(status).grid(row=3, column=0, sticky="ew", padx=16)
        gauge = tk.Frame(status, bg=PANEL)
        gauge.grid(row=4, column=0, sticky="ew", padx=16, pady=(9, 10))
        gauge.columnconfigure(1, weight=1)
        self.pct_value = tk.StringVar(value="—")
        label(gauge, textvariable=self.pct_value, font=(MONO, 26, "bold")).grid(row=0, column=0, rowspan=2, sticky="w", padx=(0, 14))
        self.max_pct = tk.StringVar(value="Ocupación máxima · sin lectura")
        label(gauge, textvariable=self.max_pct, fg=MUTED, font=(FONT, 9)).grid(row=0, column=1, sticky="w")
        self.meter = ttk.Progressbar(gauge, maximum=100, style="Meter.Horizontal.TProgressbar")
        self.meter.grid(row=1, column=1, sticky="ew", pady=(3, 1))
        table_area = tk.Frame(status, bg=PANEL)
        table_area.grid(row=5, column=0, sticky="nsew", padx=16, pady=(0, 14))
        self.table = ttk.Treeview(table_area, columns=("name", "used", "limit", "pct"), show="headings", height=4)
        for name, caption, width in (("name","CONTADOR",150),("used","VALOR",65),("limit","LÍMITE",65),("pct","USO / EST.",65)):
            self.table.heading(name, text=caption)
            self.table.column(name, width=width, minwidth=45, stretch=name=="name", anchor="w" if name=="name" else "e")
        self.table.tag_configure("even", background=PANEL)
        self.table.tag_configure("odd", background="#161619")
        bar = ttk.Scrollbar(table_area, command=self.table.yview)
        self.table.configure(yscrollcommand=bar.set)
        self.table.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        self.table.insert("", "end", values=("Sin datos de EWR", "—", "—", "—"), tags=("even",))

        actions = card(body)
        actions.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        actions.columnconfigure(0, weight=1)
        label(actions, "03   ACCIONES", fg=MUTED, font=(FONT, 9, "bold")).grid(row=0, column=0, sticky="w", padx=16, pady=(13, 6))
        controls = tk.Frame(actions, bg=PANEL)
        controls.grid(row=1, column=0, sticky="nsew", padx=16)
        controls.columnconfigure(0, weight=1, uniform="action")
        controls.columnconfigure(1, weight=1, uniform="action")
        def act(row, col, text, fn, primary=False, risk=False, span=1):
            b = button(controls, text, fn, primary=primary, risk=risk)
            b.grid(row=row, column=col, columnspan=span, sticky="ew", padx=(0 if col==0 else 4, 0 if col==1 or span==2 else 4), pady=3)
            self.buttons.append(b)
        act(0, 0, "Consultar estado e información", self.read, primary=True, span=2)
        label(controls, "ALMOHADILLAS Y RESPALDOS", fg=MUTED, font=(FONT, 9, "bold")).grid(row=1, column=0, columnspan=2, sticky="w", pady=(8, 2))
        act(2, 0, "Simular reset", lambda: self.prepare(False))
        act(2, 1, "Restablecer", lambda: self.prepare(True), risk=True)
        act(3, 0, "Restaurar respaldo / dump", self.restore, span=2)
        separator(controls).grid(row=4, column=0, columnspan=2, sticky="ew", pady=(7, 5))
        label(controls, "MANTENIMIENTO", fg=MUTED, font=(FONT, 9, "bold")).grid(row=5, column=0, columnspan=2, sticky="w")
        act(6, 0, "Prueba inyectores", lambda: self.advanced("nozzle-check"))
        act(6, 1, "Limpiar cabezal", lambda: self.advanced("head-clean"))
        act(7, 0, "Power Cleaning  ·  Alto consumo", lambda: self.advanced("power-clean"), risk=True, span=2)
        warning = label(actions, "Antes del reset, realice el mantenimiento físico de las almohadillas.",
                        fg=MUTED, font=(FONT, 9), wraplength=280)
        warning.grid(row=2, column=0, sticky="ew", padx=16, pady=(6, 9))
        actions.bind("<Configure>", lambda e: warning.configure(wraplength=max(210, e.width-34)))

        logs = card(shell)
        logs.grid(row=3, column=0, sticky="ew", pady=(12, 0))
        top = tk.Frame(logs, bg=PANEL)
        top.pack(fill="x", padx=12, pady=(6, 4))
        label(top, "04   REGISTRO EN VIVO", fg=MUTED, font=(FONT, 9, "bold")).pack(side="left")
        self.export_btn = button(top, "Exportar completo", self.export, small=True)
        self.export_btn.pack(side="right")
        ttk.Checkbutton(top, text="Detalle técnico / JSON", variable=self.technical,
                        command=self.redraw_log).pack(side="right", padx=(0, 10))
        lf = tk.Frame(logs, bg=BG, highlightbackground=LINE, highlightthickness=1)
        lf.pack(fill="both", expand=True, padx=12)
        self.console = tk.Text(lf, height=3 if self.root.winfo_screenheight() < 720 else 4 if self.root.winfo_screenheight() < 800 else 6, wrap="word",
                               bg=BG, fg=WHITE, font=(MONO, 9), state="disabled", relief="flat",
                               bd=0, padx=9, pady=5, spacing1=1, spacing3=1,
                               selectbackground="#3F3F46", selectforeground=WHITE)
        self.console.tag_configure("meta", foreground=MUTED)
        self.console.tag_configure("raw", foreground=MUTED)
        self.console.tag_configure("event", foreground=WHITE)
        self.console.tag_configure("error", foreground=WHITE, background="#27272A")
        scroll = ttk.Scrollbar(lf, command=self.console.yview)
        self.console.configure(yscrollcommand=scroll.set)
        self.console.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.native_row = tk.Frame(logs, bg=PANEL)
        label(self.native_row, "Entrada EWR:", fg=MUTED).pack(side="left")
        self.native_input = entry(self.native_row)
        self.native_input.pack(side="left", fill="x", expand=True, padx=6, ipady=5)
        self.native_input.bind("<Return>", lambda _: self.send_native())
        self.send_btn = button(self.native_row, "Enviar", self.send_native, small=True)
        self.send_btn.pack(side="left")
        self.stop_btn = button(self.native_row, "Detener búsqueda", self.stop_search, small=True)
        self.stop_btn.pack(side="left", padx=(5, 0))
        self.progress = ttk.Progressbar(logs, mode="determinate", maximum=100, style="Activity.Horizontal.TProgressbar")
        self.progress.pack(fill="x", padx=12, pady=(7, 3))
        self.banner = tk.StringVar(value="Listo · sin operación activa")
        self.banner_label = label(logs, textvariable=self.banner, fg=MUTED, font=(FONT, 9), wraplength=790)
        self.banner_label.pack(fill="x", padx=12, pady=(0, 6))
        logs.bind("<Configure>", lambda e: self.banner_label.configure(wraplength=max(250, e.width-26)))

        footer = tk.Frame(shell, bg=BG)
        footer.grid(row=4, column=0, sticky="ew", pady=(7, 0))
        label(footer, "R / Reset  ·  Interfaz independiente", fg=DIM, font=(FONT, 9)).pack(side="left")
        button(footer, "Carpeta de respaldos", self.open_backups, small=True).pack(side="right")
        label(footer, "EWR original  /  Windows x64", fg=DIM, font=(MONO, 9)).pack(side="right", padx=12)

    def selected(self):
        i = self.combo.current()
        return self.targets[i] if 0 <= i < len(self.targets) else None
    def controls(self):
        ready = not self.busy
        self.combo.configure(state="readonly" if ready and self.targets else "disabled")
        for b in (self.detect_btn, self.ip_btn, self.advanced_btn):
            b.configure(state="normal" if ready else "disabled")
        for b in self.buttons:
            b.configure(state="normal" if ready and self.selected() else "disabled")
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
        if self.busy:
            return
        win = tk.Toplevel(self.root)
        win.title("R / EWR · Todos los comandos")
        win.configure(bg=BG)
        win.transient(self.root)
        win.geometry(f"{min(760, win.winfo_screenwidth()-40)}x{min(680, win.winfo_screenheight()-90)}")
        win.minsize(620, 460)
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
                w = ttk.Combobox(form, textvariable=var, values=choices, state="readonly")
            else:
                w = entry(form, textvariable=var)
            w.grid(row=i, column=1, sticky="ew", pady=3, ipady=3 if not choices else 0)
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
            ttk.Checkbutton(flags, text=caption, variable=v).grid(row=i//3, column=i%3, sticky="w", padx=(0, 12))
        preview = tk.StringVar()
        label(form, "Comando a ejecutar", fg=MUTED).grid(row=11, column=0, sticky="nw", pady=(5, 2))
        label(form, textvariable=preview, bg=BG, font=(MONO, 9), wraplength=450, padx=9, pady=8).grid(row=11, column=1, columnspan=2, sticky="ew")
        hint = tk.StringVar()
        label(form, textvariable=hint, fg=MUTED, wraplength=680, font=(FONT, 9)).grid(row=12, column=0, columnspan=3, sticky="ew", pady=(5, 0))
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
                         + "Desmarque no-update para permitir la actualización original de EWR.")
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
        if self.busy:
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
            if kind == "log":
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
        self.root.after(12 if not self.events.empty() else (85 if self.busy else 140), self.poll)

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
        if self.busy or self.exporting:
            messagebox.showwarning("Operación en curso", "Espere a que termine la operación o exportación antes de cerrar.", parent=self.root)
        else:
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
            app = App(root)
            root.update_idletasks()
            try:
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
