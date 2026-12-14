"""R / Reset | interfaz independiente para EWR v1.6.2."""
from __future__ import annotations
import argparse
import datetime
import json
import os
from pathlib import Path
import queue
import sys
import subprocess
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
from backend import Ewr, EwrError, Request, Target, parse_targets, MODES

BASE = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
ASSETS = Path(getattr(sys, "_MEIPASS", BASE)) / "assets"
BG, PANEL, LINE, WHITE, MUTED = "#080808", "#111111", "#343434", "#f5f5f5", "#a3a3a3"
FONT, MONO = "Segoe UI", "Consolas"

def val(x):
    return "—" if x is None or x == "" else str(x)

def label(parent, text="", **kwargs):
    args = dict(bg=PANEL, fg=WHITE, font=(FONT, 10), anchor="w", justify="left")
    args.update(kwargs)
    return tk.Label(parent, text=text, **args)

def card(parent):
    return tk.Frame(parent, bg=PANEL, highlightbackground=LINE, highlightthickness=1, bd=0)

def button(parent, text, action, primary=False):
    return tk.Button(parent, text=text, command=action, bg=WHITE if primary else "#222222",
                     fg=BG if primary else WHITE, activebackground="#cccccc" if primary else "#333333",
                     activeforeground=BG if primary else WHITE, disabledforeground="#777777",
                     font=(FONT, 10, "bold"), relief="flat", bd=0, highlightbackground=LINE,
                     highlightthickness=1, padx=9, pady=5, cursor="hand2")

class App:
    def __init__(self, root):
        self.root = root
        self.engine = Ewr(BASE / "engine")
        self.targets = []
        self.events = queue.Queue()
        self.busy = False
        self.callback = None
        self.buttons = []
        self.log_lines = []
        self.active_request = None
        root.title("R / Reset — Epson Waste Ink")
        root.geometry(f"{min(1120, root.winfo_screenwidth()-40)}x{min(850, root.winfo_screenheight()-90)}")
        root.minsize(850, 680)
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.close)
        try:
            root.iconbitmap(str(ASSETS / "app.ico"))
        except tk.TclError:
            pass
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("TCombobox", fieldbackground=PANEL, background="#252525", foreground=WHITE, arrowcolor=WHITE, padding=5)
        style.map("TCombobox", fieldbackground=[("readonly", PANEL)], foreground=[("readonly", WHITE)], selectbackground=[("readonly", PANEL)], selectforeground=[("readonly", WHITE)])
        style.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=WHITE, rowheight=25, font=(MONO, 10))
        style.configure("Treeview.Heading", background="#222222", foreground=WHITE, font=(FONT, 9, "bold"))
        style.map("Treeview", background=[("selected", "#444444")])
        style.configure("Horizontal.TProgressbar", background=WHITE, troughcolor="#292929", thickness=7)
        self.build()
        self.controls()
        self.log("Motor real EWR 1.6.2. Conecte la impresora por USB o red local.")
        try:
            self.engine.check_files()
        except EwrError as e:
            self.banner.set(str(e))
            self.log(str(e))
        root.after(50, self.poll)

    def build(self):
        shell = tk.Frame(self.root, bg=BG)
        shell.pack(fill="both", expand=True, padx=22, pady=14)
        header = tk.Frame(shell, bg=BG)
        header.pack(fill="x", pady=(0, 12))
        logo = tk.Canvas(header, width=47, height=47, bg=BG, highlightthickness=0)
        logo.pack(side="left")
        logo.create_rectangle(1, 1, 46, 46, fill=WHITE, outline=WHITE)
        logo.create_polygon(11,35,11,11,28,11,36,19,36,24,29,31,37,36,28,36,20,27,19,27,19,36, fill=BG)
        logo.create_rectangle(19,17,27,22, fill=WHITE, outline=WHITE)
        brand = tk.Frame(header, bg=BG)
        brand.pack(side="left", padx=12)
        label(brand, "R / RESET", bg=BG, font=(FONT, 21, "bold")).pack(anchor="w")
        label(brand, "EPSON  /  UTILIDAD DE SERVICIO", bg=BG, fg=MUTED, font=(MONO, 9)).pack(anchor="w")
        label(header, "LOCAL  /  EWR 1.6.2", bg=BG, fg=MUTED, font=(MONO, 10)).pack(side="right")
        conn = card(shell)
        conn.pack(fill="x", pady=(0, 10))
        label(conn, "01  /  CONEXIÓN", fg=MUTED, font=(FONT, 9, "bold")).pack(anchor="w", padx=12, pady=(8, 2))
        row = tk.Frame(conn, bg=PANEL)
        row.pack(fill="x", padx=12, pady=(3, 9))
        self.combo = ttk.Combobox(row, state="readonly")
        self.combo.set("Seleccione una impresora")
        self.combo.pack(side="left", fill="x", expand=True)
        self.combo.bind("<<ComboboxSelected>>", self.select)
        self.detect_btn = button(row, "Detectar USB / red", self.detect, True)
        self.detect_btn.pack(side="left", padx=6)
        self.ip_btn = button(row, "Conectar IP", self.manual)
        self.ip_btn.pack(side="left")
        self.advanced_btn = button(row, "Avanzado / todos los comandos", self.advanced)
        self.advanced_btn.pack(side="left", padx=(6, 0))
        # Reservar un área fija para acciones y un registro desplazable.
        footer = tk.Frame(shell, bg=BG)
        footer.pack(side="bottom", fill="x", pady=(7, 0))
        label(footer, "Interfaz independiente · No afiliada a Epson", bg=BG, fg=MUTED, font=(FONT, 9)).pack(side="left")
        button(footer, "Carpeta de respaldos", self.open_backups).pack(side="right")
        logs = card(shell)
        logs.pack(side="bottom", fill="both", expand=False, pady=(10, 0))
        row = tk.Frame(logs, bg=PANEL)
        row.pack(fill="x", padx=10, pady=(6, 3))
        label(row, "04  /  REGISTRO EN VIVO", fg=MUTED, font=(FONT, 9, "bold")).pack(side="left")
        button(row, "Exportar", self.export).pack(side="right")
        lf = tk.Frame(logs, bg=PANEL)
        lf.pack(fill="both", expand=True, padx=10)
        self.console = tk.Text(lf, height=6, wrap="word", bg=BG, fg=WHITE, font=(MONO, 9), state="disabled", relief="flat", padx=6)
        scroll = ttk.Scrollbar(lf, command=self.console.yview)
        self.console.configure(yscrollcommand=scroll.set)
        self.console.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        native_row = tk.Frame(logs, bg=PANEL)
        native_row.pack(fill="x", padx=10, pady=(4, 0))
        label(native_row, "Entrada EWR:", fg=MUTED).pack(side="left")
        self.native_input = tk.Entry(native_row, bg=BG, fg=WHITE, insertbackground=WHITE, font=(MONO, 10))
        self.native_input.pack(side="left", fill="x", expand=True, padx=5)
        self.native_input.bind("<Return>", lambda _: self.send_native())
        self.send_btn = button(native_row, "Enviar", self.send_native)
        self.send_btn.pack(side="left")
        self.stop_btn = button(native_row, "Detener búsqueda", self.stop_search)
        self.stop_btn.pack(side="left", padx=(5, 0))
        self.progress = ttk.Progressbar(logs, mode="indeterminate")
        self.progress.pack(fill="x", padx=10, pady=(6, 2))
        self.banner = tk.StringVar(value="Listo")
        label(logs, textvariable=self.banner, fg=MUTED, wraplength=800).pack(anchor="w", padx=10, pady=(0, 6))
        body = tk.Frame(shell, bg=BG)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=2)
        body.rowconfigure(0, weight=1)
        status = card(body)
        status.grid(row=0, column=0, sticky="nsew", padx=(0, 5))
        label(status, "02  /  ESTADO Y CONTADORES", fg=MUTED, font=(FONT, 9, "bold")).pack(anchor="w", padx=12, pady=(8, 3))
        self.model = tk.StringVar(value="Sin lectura")
        label(status, textvariable=self.model, font=(FONT, 19, "bold")).pack(anchor="w", padx=12)
        self.details = tk.StringVar(value="Serie: —   Firmware: —   Estado: —")
        label(status, textvariable=self.details, fg=MUTED, wraplength=480).pack(anchor="w", padx=12, pady=(3, 5))
        self.max_pct = tk.StringVar(value="Ocupación máxima: —")
        label(status, textvariable=self.max_pct, font=(MONO, 10)).pack(anchor="w", padx=12)
        self.meter = ttk.Progressbar(status, maximum=100)
        self.meter.pack(fill="x", padx=12, pady=(3, 5))
        table_area = tk.Frame(status, bg=PANEL)
        table_area.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        self.table = ttk.Treeview(table_area, columns=("name", "used", "limit", "pct"), show="headings", height=5)
        for name, caption, width in (("name","CONTADOR",170),("used","VALOR",65),("limit","LÍMITE",65),("pct","USO",55)):
            self.table.heading(name, text=caption)
            self.table.column(name, width=width, minwidth=45, stretch=name=="name", anchor="w" if name=="name" else "e")
        bar = ttk.Scrollbar(table_area, command=self.table.yview)
        self.table.configure(yscrollcommand=bar.set)
        self.table.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        actions = card(body)
        actions.grid(row=0, column=1, sticky="nsew", padx=(5, 0))
        label(actions, "03  /  ACCIONES", fg=MUTED, font=(FONT, 9, "bold")).pack(anchor="w", padx=12, pady=(8, 4))
        for text, fn, primary in (
            ("Consultar estado e información", self.read, False),
            ("Simular reset (solo lectura)", lambda: self.prepare(False), False),
            ("Restablecer almohadillas", lambda: self.prepare(True), True),
            ("Restaurar respaldo / dump", self.restore, False),
            ("Prueba de inyectores", lambda: self.advanced("nozzle-check"), False),
            ("Limpieza de cabezal", lambda: self.advanced("head-clean"), False),
            ("Power Cleaning", lambda: self.advanced("power-clean"), False),
        ):
            b = button(actions, text, fn, primary)
            b.pack(fill="x", padx=12, pady=2)
            self.buttons.append(b)
        label(actions, "El reset no retira tinta física. Realice primero el mantenimiento de las almohadillas.", fg=MUTED, font=(FONT, 9), wraplength=300).pack(anchor="w", padx=12, pady=5)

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
        self.stop_btn.configure(state="normal" if self.busy and self.active_request and self.active_request.can_stop else "disabled")

    def clear_status(self):
        t = self.selected()
        self.model.set(t.model if t and t.model else "Sin lectura")
        self.details.set("Serie: —   Firmware: —   Estado: —")
        self.max_pct.set("Ocupación máxima: —")
        self.meter["value"] = 0
        self.table.delete(*self.table.get_children())
    def select(self, event=None):
        self.clear_status()
        self.controls()
    def set_targets(self, targets):
        self.targets = targets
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
            self.show_outcome(out, "list")
            self.set_targets(parse_targets(out.data))
            if not out.ok:
                self.banner.set(out.error or f"EWR: código {out.code}")
        self.launch(Request("list"), callback=done)

    def manual(self):
        ip = simpledialog.askstring("Conexión IP", "Dirección IP de la Epson:", parent=self.root)
        if ip and ip.strip():
            self.set_targets([Target("IP", ip.strip())])
            self.read()

    def read(self):
        status = self.target_request("status")
        info = self.target_request("info")
        def done(pair):
            first, second = pair
            self.render(first.data, second.data)
            self.show_outcome(first, "status", popup=False)
            self.show_outcome(second, "info", popup=False)
            if not first.ok or not second.ok:
                errors = [out.error or f"EWR: código {out.code}" for out in pair if not out.ok]
                self.banner.set(" | ".join(errors))
                messagebox.showwarning("EWR", "\n".join(errors), parent=self.root)
        self.clear_status()
        self.active_request = status
        self.start("Consultando estado e información", lambda emit: (self.engine.run(status, emit), self.engine.run(info, emit)), done)

    def render(self, data, info=None):
        info = info or {}
        self.clear_status()
        p = data.get("printer") or {}
        self.model.set(data.get("model") or "Sin modelo")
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
            self.max_pct.set(f"Ocupación máxima: {m:g}%  |  {len(pads)}/{val(data.get('pads_total'))} contadores")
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
        self.log("Información técnica: " + json.dumps(info, ensure_ascii=False))
        if data.get("reset_covers") is not None:
            self.log("Cobertura de reset (EWR): " + json.dumps(data["reset_covers"], ensure_ascii=False))
        if info.get("first_use") is not None:
            self.log("Primer uso (valor bruto EWR): " + str(info["first_use"]))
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
            if out.code and popup:
                messagebox.showwarning("EWR", f"Código de salida {out.code}. Lea el error original en el registro.", parent=self.root)
            return
        if out.ok:
            self.banner.set(f"EWR: {mode} · ok=true · salida {out.code}")
        else:
            error = out.error or f"EWR: código de salida {out.code}"
            self.banner.set(error)
            if popup:
                messagebox.showwarning("EWR", error, parent=self.root)
        backup = out.data.get("backup") or {}
        if backup.get("file"):
            self.log("Respaldo informado por EWR: " + str(backup["file"]))

    def finish_request(self, req, out):
        if not out.native:
            if req.mode == "list":
                self.set_targets(parse_targets(out.data))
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
        panel = card(win)
        panel.pack(fill="both", expand=True, padx=12, pady=12)
        label(panel, "COMANDOS DEL MOTOR EWR", font=(FONT, 15, "bold")).pack(anchor="w", padx=12, pady=(9, 3))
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
                w = tk.Entry(form, textvariable=var, bg=BG, fg=WHITE, insertbackground=WHITE, font=(MONO, 10))
            w.grid(row=i, column=1, sticky="ew", pady=2)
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
            tk.Checkbutton(flags, text=caption, variable=v, bg=PANEL, fg=WHITE, selectcolor=BG,
                           activebackground=PANEL, activeforeground=WHITE, font=(FONT, 9)).grid(row=i//3, column=i%3, sticky="w", padx=(0, 12))
        preview = tk.StringVar()
        label(form, "Comando a ejecutar", fg=MUTED).grid(row=11, column=0, sticky="nw", pady=(5, 2))
        label(form, textvariable=preview, font=(MONO, 9), wraplength=510).grid(row=11, column=1, columnspan=2, sticky="ew")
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

    def start(self, title, work, done):
        if self.busy:
            return
        self.busy = True
        self.callback = done
        self.controls()
        self.banner.set(title + " · En curso")
        self.progress.configure(mode="indeterminate")
        self.progress.start(45)
        def worker():
            try:
                result = work(lambda kind, value: self.events.put((kind, value)))
                self.events.put(("done", result))
            except Exception as exc:
                self.events.put(("error", str(exc)))
        threading.Thread(target=worker, daemon=False).start()
    def poll(self):
        for _ in range(150):
            try:
                kind, item = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "log":
                self.log(str(item))
            elif kind == "raw":
                self.log(str(item))
            elif kind == "text":
                tag, chunk = item
                self.log("[" + tag + "] " + chunk)
            elif kind == "event":
                self.log(f"[{item.get('level')}] {item.get('code')}: {item.get('message')} {item.get('fields') or ''}")
                i, n = item.get("index"), item.get("total")
                if type(i) is int and type(n) is int and n > 0:
                    self.progress.stop()
                    self.progress.configure(mode="determinate", maximum=n, value=min(n, max(0,i)))
                elif str(self.progress["mode"]) != "indeterminate":
                    self.progress.configure(mode="indeterminate")
                    self.progress.start(45)
                self.banner.set(str(item.get("message") or "En curso"))
            else:
                callback, self.callback = self.callback, None
                self.busy = False
                self.active_request = None
                self.progress.stop()
                self.progress.configure(mode="determinate", value=0)
                self.controls()
                if kind == "error":
                    self.banner.set("Operación detenida / no confirmada")
                    self.log("ERROR: " + str(item))
                    messagebox.showerror("EWR", str(item), parent=self.root)
                else:
                    self.banner.set("Operación finalizada. Consulte el registro.")
                    try:
                        callback(item)
                    except Exception as exc:
                        self.log("ERROR interfaz: " + str(exc))
                        messagebox.showerror("R / Reset", str(exc), parent=self.root)
        self.root.after(50, self.poll)
    def log(self, text):
        s = datetime.datetime.now().strftime("%H:%M:%S") + "  " + text
        self.log_lines.append(s)
        self.console.configure(state="normal")
        display = s if len(s) <= 12000 else s[:12000] + "\n[Salida larga: el registro exportado conserva la línea completa.]"
        self.console.insert("end", display + "\n")
        if int(self.console.index("end-1c").split(".")[0]) > 4000:
            self.console.delete("1.0", "501.0")
        self.console.see("end")
        self.console.configure(state="disabled")
    def export(self):
        path = filedialog.asksaveasfilename(parent=self.root, defaultextension=".txt", filetypes=[("Texto","*.txt")])
        if path:
            try:
                Path(path).write_text("\n".join(self.log_lines) + "\n", encoding="utf-8")
            except OSError as exc:
                messagebox.showerror("Exportación", str(exc), parent=self.root)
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
        if self.busy:
            messagebox.showwarning("Operación en curso", "No desconecte ni cierre durante la operación.", parent=self.root)
        else:
            self.root.destroy()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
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
        return
    root = tk.Tk()
    App(root)
    root.mainloop()

if __name__ == "__main__":
    main()
