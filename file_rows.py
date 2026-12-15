"""Small native scrollable file cards, with selection and per-file removal."""
import tkinter as tk
from tkinter import ttk
from pathlib import Path
import ui

class FileRows(tk.Frame):
    def __init__(self, parent, on_hover, on_leave, on_remove, on_remove_selected):
        super().__init__(parent, bg=ui.PANEL)
        self.on_hover = on_hover
        self.on_leave = on_leave
        self.on_remove = on_remove
        self.on_remove_selected = on_remove_selected
        self.paths = []
        self.rows = {}
        self.names = {}
        self.selected = set()
        self.anchor = None
        self.enabled = True
        self.canvas = tk.Canvas(self, bg=ui.PANEL, bd=0, highlightthickness=0,
                                width=1, height=218, takefocus=1)
        self.canvas.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(self, orient="vertical", command=self.scroll)
        scroll.pack(side="right", fill="y", padx=(5,0))
        self.canvas.configure(yscrollcommand=scroll.set)
        self.body = tk.Frame(self.canvas,bg=ui.PANEL)
        self.frame_id = self.canvas.create_window(0,0,window=self.body,anchor="nw")
        self.body.bind("<Configure>", self.update_region)
        self.canvas.bind("<Configure>", self.resize)
        for widget in (self.canvas, self.body):
            widget.bind("<MouseWheel>", self.wheel)
        self.canvas.bind("<Delete>", lambda _: self.remove_selected())
        self.canvas.bind("<Up>",lambda e:self.move(-1,e))
        self.canvas.bind("<Down>",lambda e:self.move(1,e))
        self.canvas.bind("<Control-a>",self.select_all)
        self.set_paths([])

    def update_region(self, _=None):
        self.canvas.configure(scrollregion=(0,0,self.canvas.winfo_width(),max(1,self.body.winfo_reqheight())))

    def resize(self, event):
        self.canvas.itemconfigure(self.frame_id,width=max(1,event.width))
        self.update_region()

    def scroll(self,*args):
        self.on_leave()
        self.canvas.yview(*args)

    def wheel(self,event):
        self.on_leave()
        if event.delta:
            self.canvas.yview_scroll(-max(1,abs(event.delta)//120) if event.delta>0 else max(1,abs(event.delta)//120),"units")
        return "break"

    def set_paths(self, paths):
        self.on_leave()
        self.paths = list(paths)
        self.selected.intersection_update(self.paths)
        if self.anchor not in self.paths:
            self.anchor = None
        for child in self.body.winfo_children():
            child.destroy()
        self.rows.clear()
        self.names.clear()
        if not self.paths:
            tk.Label(self.body,text="Sin archivos · agrega documentos para imprimir",
                     bg=ui.PANEL,fg=ui.MUTED,font=(ui.FONT,10),
                     wraplength=260,justify="left",padx=12,pady=20).pack(fill="x")
        for path in self.paths:
            self.add_row(path)
        self.paint_selection()
        self.update_region()

    def add_row(self,path):
        p = Path(path)
        row = ui.RoundedSurface(self.body,fill=ui.SURFACE,outline=ui.LINE,radius=9)
        row.pack(fill="x",pady=(0,6),padx=(1,1))
        row.columnconfigure(1,weight=1)
        badge = ui.RoundedSurface(row,fill=ui.BG,outline=ui.LINE,radius=6)
        badge.grid(row=0,column=0,sticky="w",padx=(10,10),pady=9)
        type_label = tk.Label(badge,text=p.suffix.lstrip(".").upper(),width=5,
                              bg=ui.BG,fg=ui.MUTED,font=(ui.FONT,9,"bold"))
        type_label.pack(padx=4,pady=5)
        name = tk.Label(row,text=p.name,bg=ui.SURFACE,fg=ui.WHITE,font=(ui.FONT,10),
                        anchor="w",justify="left",wraplength=180,bd=0,padx=0,pady=7)
        name.grid(row=0,column=1,sticky="ew",pady=4)
        remove = ui.RoundedButton(row,"Quitar",lambda:self.remove_one(path),"quiet",True)
        remove.grid(row=0,column=2,sticky="e",padx=(10,10),pady=7)
        def wrap(event):
            width=max(30,event.width-badge.winfo_reqwidth()-remove.winfo_reqwidth()-44)
            if int(name.cget("wraplength"))!=width:
                name.configure(wraplength=width)
        row.bind("<Configure>",wrap,add="+")
        for widget in (row,row.backdrop,badge,badge.backdrop,type_label,name):
            widget.bind("<Button-1>",lambda e,p=path:self.choose(p,e),add="+")
            widget.bind("<MouseWheel>",self.wheel,add="+")
        remove.bind("<MouseWheel>",self.wheel,add="+")
        name.bind("<Enter>",lambda e,p=path:self.on_hover(p),add="+")
        name.bind("<Motion>",lambda e,p=path:self.on_hover(p),add="+")
        name.bind("<Leave>",lambda _:self.on_leave(),add="+")
        name.bind("<Unmap>",lambda _:self.on_leave(),add="+")
        self.rows[path]=(row,name,remove)
        self.names[str(name)]=path
        remove.configure(state="normal" if self.enabled else "disabled")

    def name_at_pointer(self):
        x,y = self.winfo_pointerxy()
        widget = self.winfo_containing(x,y)
        return self.names.get(str(widget)) if widget is not None else None

    def paint_selection(self):
        for path,(row,name,_) in self.rows.items():
            selected=path in self.selected
            row.set_outline("#A1A1AA" if selected else ui.LINE)
            name.configure(fg=ui.WHITE if self.enabled else ui.DIM)

    def set_enabled(self, enabled):
        if self.enabled == enabled:
            return
        self.enabled = enabled
        for _,_,button in self.rows.values():
            button.configure(state="normal" if enabled else "disabled")
        self.paint_selection()

    def choose(self,path,event):
        if not self.enabled:
            return "break"
        self.on_leave()
        self.canvas.focus_set()
        state=event.state
        if state & 1 and self.anchor in self.paths:
            a,b=sorted((self.paths.index(self.anchor),self.paths.index(path)))
            group=set(self.paths[a:b+1])
            self.selected=self.selected|group if state&4 else group
        elif state & 4:
            if path in self.selected:
                self.selected.remove(path)
            else:
                self.selected.add(path)
            self.anchor=path
        else:
            self.selected={path}
            self.anchor=path
        self.paint_selection()
        return "break"

    def move(self,step,event):
        if self.enabled and self.paths:
            i=self.paths.index(self.anchor) if self.anchor in self.paths else (-1 if step>0 else len(self.paths))
            path=self.paths[max(0,min(len(self.paths)-1,i+step))]
            self.choose(path,event)
            row=self.rows[path][0]
            height=max(1,self.body.winfo_height())
            self.canvas.yview_moveto(max(0,row.winfo_y()/height))
        return "break"

    def select_all(self,_):
        if self.enabled:
            self.selected=set(self.paths)
            self.paint_selection()
        return "break"

    def remove_one(self,path):
        if self.enabled:
            self.on_leave()
            self.on_remove(path)

    def remove_selected(self):
        if self.enabled:
            self.on_remove_selected()
        return "break"

    def selected_paths(self):
        return [path for path in self.paths if path in self.selected]
