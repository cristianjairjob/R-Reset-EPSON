"""R / Reset | interfaz independiente para EWR v1.6.2."""
from __future__ import annotations
import argparse
import datetime
import json
import os
from pathlib import Path
import queue
import sys
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
from backend import Ewr, EwrError, verified_write, verified_maintenance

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
            ("Restaurar respaldo", self.restore, False),
            ("Prueba de inyectores", lambda: self.maintenance("nozzle-check"), False),
            ("Limpieza de cabezal", lambda: self.maintenance("head-clean"), False),
            ("Power Cleaning", lambda: self.maintenance("power-clean"), False),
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
        for b in (self.detect_btn, self.ip_btn):
            b.configure(state="normal" if ready else "disabled")
        target = self.selected()
        for i, b in enumerate(self.buttons):
            allowed = ready and target and (i == 0 or (target.model and (target.device_id or target.serial)))
            b.configure(state="normal" if allowed else "disabled")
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
    def detect(self):
        self.set_targets([])
        self.start("Detectando impresoras", lambda emit: self.engine.discover(emit), self.set_targets)
    def manual(self):
        ip = simpledialog.askstring("Conexión IP", "Dirección IPv4 de la Epson:", parent=self.root)
        if ip:
            self.start("Conectando a la IP", lambda emit: self.engine.manual(ip.strip(), emit), lambda t: self.set_targets([t]))
    def read(self):
        t = self.selected()
        if t:
            self.clear_status()
            self.start("Consultando estado y firmware", lambda emit: self.engine.status(t, emit), lambda pair: self.render(*pair))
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
        self.log("Información técnica: " + json.dumps(info, ensure_ascii=False))
        self.banner.set("Lectura recibida · — significa dato no informado por EWR.")
    def prepare(self, confirm, source=""):
        t = self.selected()
        if not t:
            return
        def done(plan):
            if not source:
                self.render(plan.data)
            if not confirm:
                messagebox.showinfo("Simulación", f"{plan.target.label}\n{len(plan.pairs)} bytes previstos. No se escribió.", parent=self.root)
                return
            if source:
                prompt = f"Restaurar el respaldo de {plan.target.label}, serie {val(plan.serial)}.\nLos contadores volverán a su valor anterior; podría reaparecer el bloqueo.\n¿Confirmar?"
            else:
                prompt = f"{plan.target.label}\nSerie: {val(plan.serial)}\n{len(plan.pairs)} bytes previstos.\n\nConfirme que ya realizó el mantenimiento físico de las almohadillas. EWR guardará el respaldo antes de escribir. No desconecte la impresora.\n\n¿Restablecer?"
            if messagebox.askyesno("Confirmación de seguridad", prompt, icon="warning", parent=self.root, default="no"):
                self.start("Restaurando / verificando" if source else "Restableciendo / verificando", lambda emit: self.engine.execute(plan, emit), lambda out: self.write_done(out, bool(source)))
        self.start("Simulación sin escrituras", lambda emit: self.engine.prepare(t, emit, source), done)
    def restore(self):
        path = filedialog.askopenfilename(parent=self.root, title="Seleccione respaldo EWR de esta impresora", initialdir=str(self.backup_folder()), filetypes=[("Respaldo EWR JSON", "*.json")])
        if path:
            self.prepare(True, str(Path(path).resolve()))
    def write_done(self, out, restoring):
        backup = out.data.get("backup") or {}
        if backup.get("file"):
            self.log("Respaldo previo: " + str(backup["file"]))
        if verified_write(out, "restore" if restoring else "waste"):
            self.banner.set("Escritura verificada · Apague y encienda la impresora.")
            messagebox.showinfo("Operación verificada", "Apague y encienda la impresora con su botón físico. Consulte nuevamente el estado.", parent=self.root)
        else:
            self.banner.set("Resultado no confirmado. Revise el registro.")
            messagebox.showwarning("No confirmado", f"{out.result.get('error') or 'No se verificaron todos los bytes y el respaldo.'}\nPueden haberse aplicado cambios. No repita automáticamente.", parent=self.root)
    def maintenance(self, action):
        t = self.selected()
        if not t:
            return
        prompts = {
            "nozzle-check": ("Prueba de inyectores", "Cargue papel común. La impresora imprimirá el patrón de inyectores."),
            "head-clean": ("Limpieza de cabezal", "Consume tinta y aumenta los contadores de almohadillas. ¿Continuar?"),
            "power-clean": ("Power Cleaning", "ADVERTENCIA: la carga de tinta consume mucha tinta y puede llenar rápidamente las almohadillas o la caja de mantenimiento. Compruebe los niveles y utilícela solo si la limpieza normal no resolvió el problema. ¿Continuar?")
        }
        title, prompt = prompts[action]
        if not messagebox.askyesno(title, t.label + "\n\n" + prompt, icon="warning", default="no", parent=self.root):
            return
        if action == "power-clean" and simpledialog.askstring(title, "Escriba CARGA para confirmar:", parent=self.root) != "CARGA":
            return
        def done(out):
            if verified_maintenance(out):
                self.banner.set(title + " finalizada según EWR.")
                messagebox.showinfo(title, "EWR confirmó la finalización. Consulte el estado nuevamente.", parent=self.root)
            else:
                self.banner.set("Mantenimiento no confirmado.")
                messagebox.showwarning(title, str(out.result.get("error") or "EWR no confirmó que terminó. No repita automáticamente."), parent=self.root)
        self.start(title, lambda emit: self.engine.maintain(t, action, emit), done)
    def start(self, title, work, done):
        if self.busy:
            return
        self.busy = True
        self.callback = done
        self.controls()
        self.banner.set(title + " · En curso")
        self.progress.configure(mode="indeterminate")
        self.progress.start(15)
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
            elif kind == "event":
                self.log(f"[{item.get('level')}] {item.get('code')}: {item.get('message')} {item.get('fields') or ''}")
                i, n = item.get("index"), item.get("total")
                if type(i) is int and type(n) is int and n > 0:
                    self.progress.stop()
                    self.progress.configure(mode="determinate", maximum=n, value=min(n, max(0,i)))
                elif str(self.progress["mode"]) != "indeterminate":
                    self.progress.configure(mode="indeterminate")
                    self.progress.start(15)
                self.banner.set(str(item.get("message") or "En curso"))
            else:
                callback, self.callback = self.callback, None
                self.busy = False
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
        self.console.insert("end", s + "\n")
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
        Ewr(BASE / "engine").check_files()
        if not (ASSETS / "app.ico").is_file():
            raise RuntimeError("Icono no incluido")
        return
    root = tk.Tk()
    App(root)
    root.mainloop()

if __name__ == "__main__":
    main()
