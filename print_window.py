"""Separate native Tk print window; all spooler and rendering calls run off the UI thread."""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
import threading
import os
from io import BytesIO
import print_queue
import print_preview
import ui
import printer_monitor
import printing

class PrintWindow:
    def __init__(self, app, refresh=True, queue_file=None):
        self.app = app
        self.paths = []
        self.queue_file = Path(queue_file) if queue_file is not None else print_queue.queue_path()
        self.queue_loading = refresh
        self.preview_serial = 0
        self.preview_path = None
        self.preview_after = None
        self.preview_popup = None
        self.preview_busy = self.preview_due = False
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
        self.listbox.bind("<Motion>", self.hover, add="+")
        for sequence in ("<Leave>", "<ButtonPress>", "<MouseWheel>", "<Unmap>"):
            self.listbox.bind(sequence, lambda _: self.hide_preview(), add="+")
        win.bind("<Destroy>", self.destroyed, add="+")
        self.light_trace = app.light_mode.trace_add("write", lambda *_: self.hide_preview())
        self.controls()
        if refresh:
            self.refresh()
            def read_queue():
                try:
                    self.emit("history", print_queue.load(self.queue_file, printing.EXTENSIONS))
                except Exception as exc:
                    self.emit("history_error", str(exc))
            threading.Thread(target=read_queue, daemon=True).start()

    def controls(self):
        ready = not self.busy and not self.loading and not self.queue_loading
        if not ready or self.app.busy:
            self.hide_preview()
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
        self.hide_preview()
        paths = filedialog.askopenfilenames(parent=self.win,filetypes=[
            ("Documentos e imágenes","*.pdf *.png *.jpg *.jpeg *.bmp *.txt *.docx *.doc"),
            ("Word","*.docx *.doc")])
        seen = {os.path.normcase(path) for path in self.paths}
        changed = False
        for path in paths:
            key = os.path.normcase(path)
            if Path(path).suffix.lower() in printing.EXTENSIONS and key not in seen:
                self.paths.append(path)
                seen.add(key)
                changed = True
        if changed:
            self.persist()
            self.render_files()

    def remove(self):
        for i in reversed(self.listbox.curselection()):
            del self.paths[i]
        self.persist()
        self.render_files()

    def clear(self):
        self.paths.clear()
        self.persist()
        self.render_files()

    def persist(self):
        try:
            print_queue.save(self.queue_file, self.paths)
        except Exception as exc:
            self.append("No se pudo guardar la lista local: " + str(exc))

    def render_files(self):
        self.hide_preview()
        self.listbox.configure(state="normal")
        self.listbox.delete(0,"end")
        for path in self.paths:
            self.listbox.insert("end",Path(path).name)
        self.controls()

    def hide_preview(self):
        self.preview_serial += 1
        self.preview_path = None
        self.preview_due = False
        if self.preview_after is not None:
            try:
                self.win.after_cancel(self.preview_after)
            except tk.TclError:
                pass
            self.preview_after = None
        if self.preview_popup is not None:
            try:
                self.preview_popup.destroy()
            except tk.TclError:
                pass
            self.preview_popup = None

    def destroyed(self, event):
        if event.widget is self.win:
            self.hide_preview()
            try:
                self.app.light_mode.trace_remove("write", self.light_trace)
            except tk.TclError:
                pass

    def path_at(self, x, y):
        if not self.paths:
            return None
        index = self.listbox.nearest(y)
        box = self.listbox.bbox(index)
        if box and 0 <= index < len(self.paths):
            bx, by, bw, bh = box
            if by <= y < by+bh and max(0,bx) <= x < bx+bw:
                return self.paths[index]
        return None

    def hover(self, event):
        if self.app.light_mode.get() or self.busy or self.loading or self.queue_loading or self.app.busy:
            return
        path = self.path_at(event.x,event.y)
        if path == self.preview_path:
            return
        self.hide_preview()
        if path:
            self.preview_path = path
            self.preview_after = self.win.after(500, self.begin_preview)

    def begin_preview(self):
        self.preview_after = None
        if not self.preview_path or self.app.light_mode.get():
            return
        self.preview_due = True
        if self.preview_busy:
            return
        self.preview_due = False
        self.preview_busy = True
        serial, path = self.preview_serial, self.preview_path
        def worker():
            try:
                result = print_preview.render(path)
            except Exception as exc:
                # A failed hover never raises a dialog or writes a log entry.
                from word_support import WordUnavailable
                result = ("text", str(exc) if isinstance(exc, WordUnavailable) else "Vista previa no disponible.")
            self.emit("preview", (serial, result))
        threading.Thread(target=worker, daemon=True).start()

    def receive_preview(self, value):
        self.preview_busy = False
        serial, (kind, payload) = value
        if serial == self.preview_serial and self.preview_path and not self.app.light_mode.get():
            x,y = self.listbox.winfo_pointerxy()
            if self.listbox.winfo_containing(x,y) is self.listbox and self.path_at(x-self.listbox.winfo_rootx(),y-self.listbox.winfo_rooty()) == self.preview_path:
                popup = tk.Toplevel(self.win)
                self.preview_popup = popup
                popup.withdraw()
                popup.overrideredirect(True)
                popup.attributes("-topmost",True)
                popup.configure(bg=ui.BG)
                if kind == "image":
                    from PIL import Image, ImageTk
                    with Image.open(BytesIO(payload)) as im:
                        photo = ImageTk.PhotoImage(im, master=popup)
                    preview = tk.Label(popup,image=photo,bg=ui.BG,bd=0,highlightthickness=0)
                    preview.image = photo
                else:
                    preview = tk.Label(popup,text=payload,font=(ui.FONT,10),fg=ui.WHITE,bg=ui.PANEL,
                                       wraplength=288,justify="left",anchor="nw",padx=10,pady=8,bd=0)
                preview.pack()
                popup.update_idletasks()
                pw,ph = popup.winfo_reqwidth(),popup.winfo_reqheight()
                left,top = popup.winfo_vrootx(),popup.winfo_vrooty()
                right,bottom = left+popup.winfo_vrootwidth(),top+popup.winfo_vrootheight()
                px = x+18 if x+18+pw <= right else x-pw-18
                py = y+18 if y+18+ph <= bottom else y-ph-18
                popup.geometry(f"+{max(left,min(px,right-pw))}+{max(top,min(py,bottom-ph))}")
                popup.deiconify()
        if self.preview_due and self.preview_path:
            self.begin_preview()

    def append(self,text):
        self.logbox.configure(state="normal")
        self.logbox.insert("end",text+"\n")
        if int(self.logbox.index("end-1c").split(".")[0])>350:
            self.logbox.delete("1.0","51.0")
        self.logbox.see("end")
        self.logbox.configure(state="disabled")
        self.app.log("Impresiones · "+text)

    def start(self):
        if self.busy or self.loading or self.queue_loading or self.app.busy:
            return
        self.hide_preview()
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
        if kind=="preview":
            self.receive_preview(value)
            return
        if kind in ("history","history_error"):
            self.queue_loading = False
            if kind=="history":
                self.paths = value
                self.render_files()
            else:
                self.append("No se pudo recuperar la lista local: " + value)
        elif kind in ("queues","queue_error"):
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
        self.hide_preview()
        self.app.print_window = None
        self.win.destroy()
