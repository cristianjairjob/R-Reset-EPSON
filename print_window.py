"""Separate native Tk print window; all spooler and rendering calls run off the UI thread."""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
import threading
import ui
import printer_monitor
import printing

class PrintWindow:
    def __init__(self, app, refresh=True):
        self.app = app
        self.paths = []
        self.busy = self.loading = False
        self.win = win = tk.Toplevel(app.root)
        win.title("R / Reset - Impresiones")
        win.configure(bg=ui.BG)
        width = min(780, win.winfo_screenwidth()-40)
        height = min(760, win.winfo_screenheight()-90)
        win.geometry(f"{width}x{height}")
        win.minsize(min(width, 520), min(height, 420))
        win.protocol("WM_DELETE_WINDOW", self.close)
        canvas = tk.Canvas(win, bg=ui.BG, highlightthickness=0, width=1, height=1)
        scroll = ttk.Scrollbar(win, orient="vertical", command=canvas.yview)
        scroll.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        canvas.configure(yscrollcommand=scroll.set)
        body = tk.Frame(canvas, bg=ui.BG)
        frame_id = canvas.create_window(14, 14, window=body, anchor="nw")
        body.bind("<Configure>", lambda e: canvas.configure(scrollregion=(0,0,canvas.winfo_width(),e.height+28)))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(frame_id, width=max(1,e.width-28)))
        def wheel(e):
            if not isinstance(e.widget, (tk.Text, tk.Listbox, ttk.Combobox, tk.Entry, ttk.Scrollbar)):
                canvas.yview_scroll(-1 if e.delta>0 else 1,"units")
        win.bind("<MouseWheel>", wheel, add="+")
        def label(parent, caption="", **kwargs):
            opts = dict(bg=ui.background(parent), fg=ui.WHITE, font=(ui.FONT,10), anchor="w", justify="left")
            opts.update(kwargs)
            return tk.Label(parent, text=caption, **opts)
        def section(title):
            panel = ui.RoundedSurface(body)
            panel.pack(fill="x", pady=(0,12))
            label(panel,title,fg=ui.MUTED,font=(ui.FONT,9,"bold")).pack(anchor="w",padx=16,pady=(12,6))
            return panel
        def btn(parent, title, fn, primary=False):
            return ui.RoundedButton(parent,title,fn,"primary" if primary else "secondary")
        label(body,"R / IMPRESIONES",font=(ui.FONT,22,"bold")).pack(anchor="w")
        note = label(body,"Impresión mediante el driver de Windows · independiente de EWR",fg=ui.MUTED,wraplength=400)
        note.pack(fill="x",pady=(0,14))
        body.bind("<Configure>",lambda e: note.configure(wraplength=max(100,e.width-12)),add="+")
        printer = section("01  /  IMPRESORA")
        self.printer = ui.RoundedField(printer,combo=True,state="readonly",width=16)
        self.printer.pack(fill="x",padx=16,pady=(0,8))
        self.refresh_btn = btn(printer,"Refrescar impresoras",self.refresh)
        self.refresh_btn.pack(anchor="w",padx=16,pady=(0,12))
        files = section("02  /  ARCHIVOS")
        filebox = tk.Frame(files,bg=ui.PANEL)
        filebox.pack(fill="x",padx=16)
        filebox.columnconfigure(0,weight=1)
        self.listbox = tk.Listbox(filebox,height=4,selectmode="extended",bg=ui.BG,fg=ui.WHITE,
                                  font=(ui.MONO,9),bd=0,highlightthickness=1,
                                  highlightbackground=ui.LINE,selectbackground="#3F3F46")
        y = ttk.Scrollbar(filebox,orient="vertical",command=self.listbox.yview)
        x = ttk.Scrollbar(filebox,orient="horizontal",command=self.listbox.xview)
        self.listbox.configure(xscrollcommand=x.set,yscrollcommand=y.set)
        self.listbox.grid(row=0,column=0,sticky="ew")
        y.grid(row=0,column=1,sticky="ns")
        x.grid(row=1,column=0,sticky="ew")
        tools = tk.Frame(files,bg=ui.PANEL)
        tools.pack(fill="x",padx=16,pady=(8,12))
        for c in range(3):
            tools.columnconfigure(c,weight=1)
        self.add_btn = btn(tools,"Agregar archivos",self.add)
        self.remove_btn = btn(tools,"Quitar",self.remove)
        self.clear_btn = btn(tools,"Limpiar lista",self.clear)
        for i,b in enumerate((self.add_btn,self.remove_btn,self.clear_btn)):
            b.grid(row=0,column=i,sticky="ew",padx=(0 if i==0 else 4,0 if i==2 else 4))
        options = section("03  /  PREFERENCIAS")
        form = tk.Frame(options,bg=ui.PANEL)
        form.pack(fill="x",padx=16,pady=(0,12))
        form.columnconfigure(1,weight=1)
        self.quality = ui.RoundedField(form,combo=True,state="readonly",values=tuple(printing.QUALITY),width=14)
        self.quality.set("Normal")
        self.color = ui.RoundedField(form,combo=True,state="readonly",values=tuple(printing.COLOR),width=14)
        self.color.set("Color")
        self.copies = ui.RoundedField(form,combo=True,state="readonly",values=tuple(str(n) for n in range(1,100)),width=10)
        self.copies.set("1")
        for i,(title,field) in enumerate((("Calidad",self.quality),("Color",self.color),("Copias",self.copies))):
            label(form,title).grid(row=i,column=0,sticky="w",padx=(0,12),pady=3)
            field.grid(row=i,column=1,sticky="ew",pady=3)
        logs = section("04  /  REGISTRO EN VIVO")
        self.logbox = tk.Text(logs,height=5,bg=ui.BG,fg=ui.WHITE,font=(ui.MONO,9),
                              wrap="word",bd=0,padx=8,pady=6,state="disabled")
        self.logbox.pack(fill="x",padx=16,pady=(0,12))
        self.status = tk.StringVar(win,value="Listo")
        status = label(logs,textvariable=self.status,fg=ui.MUTED,wraplength=400)
        status.pack(fill="x",padx=16,pady=(0,12))
        logs.bind("<Configure>",lambda e: status.configure(wraplength=max(80,e.width-32)),add="+")
        self.print_btn = btn(body,"Imprimir",self.start,True)
        self.print_btn.pack(fill="x",pady=(0,10))
        self.controls()
        if refresh:
            self.refresh()

    def controls(self):
        ready = not self.busy and not self.loading
        for b in (self.add_btn,self.remove_btn,self.clear_btn,self.refresh_btn):
            b.configure(state="normal" if ready else "disabled")
        for field in (self.printer,self.quality,self.color,self.copies):
            field.configure(state="readonly" if ready else "disabled")
        self.listbox.configure(state="normal" if ready else "disabled")
        self.print_btn.configure(state="normal" if ready and self.paths and self.printer.get() and not self.app.busy else "disabled")

    def emit(self, kind, value):
        self.app.events.put(("print_event",(self,kind,value)))

    def refresh(self):
        if self.loading or self.busy:
            return
        self.loading = True
        self.status.set("Consultando impresoras instaladas…")
        self.controls()
        def worker():
            try:
                self.emit("queues",printer_monitor.printer_queues())
            except Exception as exc:
                self.emit("queue_error",str(exc))
        threading.Thread(target=worker,daemon=True).start()

    def add(self):
        paths = filedialog.askopenfilenames(parent=self.win,filetypes=[
            ("Documentos e imágenes","*.pdf *.png *.jpg *.jpeg *.bmp *.txt")])
        for path in paths:
            if Path(path).suffix.lower() in printing.EXTENSIONS and path not in self.paths:
                self.paths.append(path)
        self.render_files()

    def remove(self):
        for i in reversed(self.listbox.curselection()):
            del self.paths[i]
        self.render_files()

    def clear(self):
        self.paths.clear()
        self.render_files()

    def render_files(self):
        self.listbox.delete(0,"end")
        for path in self.paths:
            self.listbox.insert("end",path)
        self.controls()

    def append(self,text):
        self.logbox.configure(state="normal")
        self.logbox.insert("end",text+"\n")
        if int(self.logbox.index("end-1c").split(".")[0])>350:
            self.logbox.delete("1.0","51.0")
        self.logbox.see("end")
        self.logbox.configure(state="disabled")
        self.app.log("Impresiones · "+text)

    def start(self):
        if self.busy or self.loading or self.app.busy:
            return
        printer, paths = self.printer.get(),tuple(self.paths)
        quality,color,copies = self.quality.get(),self.color.get(),int(self.copies.get())
        try:
            printing.validate(printer,paths,quality,color,copies)
        except ValueError as exc:
            self.status.set(str(exc))
            return
        if not messagebox.askyesno("Impresiones",f"Enviar {len(paths)} archivo(s), {copies} copia(s) por archivo a:\n{printer}?",parent=self.win,default="no"):
            return
        if self.app.busy:
            return
        self.busy = True
        self.status.set("Enviando trabajos a Windows…")
        self.app.controls()
        def worker():
            try:
                printing.print_files(printer,paths,quality,color,copies,lambda msg:self.emit("log",msg))
                self.emit("done",None)
            except Exception as exc:
                self.emit("error",str(exc))
        threading.Thread(target=worker,daemon=False).start()

    def receive(self,kind,value):
        if kind in ("queues","queue_error"):
            self.loading = False
            if kind=="queues":
                old = self.printer.get()
                self.printer.configure(values=value)
                self.printer.set(old if old in value else value[0] if value else "")
                self.status.set(f"{len(value)} impresora(s) instalada(s).")
            else:
                self.status.set("No se pudo enumerar impresoras: "+value)
        elif kind=="log":
            self.append(value)
        elif kind in ("done","error"):
            self.busy = False
            msg = "Trabajos enviados al spooler. Consulte la cola de Windows." if kind=="done" else "Impresión detenida: "+value
            self.status.set(msg)
            self.append(msg)
            self.app.controls()
        self.controls()

    def close(self):
        if self.busy:
            self.status.set("Espere a que termine el envío de trabajos.")
            return
        self.app.print_window = None
        self.win.destroy()
