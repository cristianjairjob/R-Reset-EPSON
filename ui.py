"""Native, dependency-free rounded Tk widgets for the R / Reset frontend.

All animation is event-driven. The motor and its process handling are not
part of this module. Native combobox popups and text editing remain native.
"""
from __future__ import annotations
import tkinter as tk
from tkinter import ttk, font as tkfont

BG = "#09090B"
PANEL = "#111114"
SURFACE = "#19191D"
LINE = "#303035"
WHITE = "#FAFAFA"
MUTED = "#A1A1AA"
DIM = "#85858F"
FONT = "Segoe UI"
MONO = "Consolas"


def choose_fonts(root):
    global FONT, MONO
    families = {f.casefold(): f for f in tkfont.families(root)}
    def choose(names, fallback):
        return next((families[n.casefold()] for n in names if n.casefold() in families), fallback)
    FONT = choose(("Inter", "Segoe UI Variable Text", "Segoe UI Variable", "Segoe UI"),
                  tkfont.nametofont("TkDefaultFont", root=root).actual("family"))
    MONO = choose(("JetBrains Mono", "Cascadia Mono", "Consolas"),
                  tkfont.nametofont("TkFixedFont", root=root).actual("family"))
    return FONT, MONO


def rounded(canvas, x1, y1, x2, y2, radius, **options):
    """Canvas-native rounded rectangle; the duplicated points keep edges straight."""
    r = max(0, min(radius, (x2-x1)/2, (y2-y1)/2))
    points = (x1+r, y1, x1+r, y1, x2-r, y1, x2-r, y1,
              x2, y1, x2, y1+r, x2, y1+r, x2, y2-r,
              x2, y2-r, x2, y2, x2-r, y2, x2-r, y2,
              x1+r, y2, x1+r, y2, x1, y2, x1, y2-r,
              x1, y2-r, x1, y1+r, x1, y1+r, x1, y1)
    return canvas.create_polygon(*points, smooth=True, splinesteps=12, **options)


def background(parent):
    try:
        return parent.cget("bg")
    except tk.TclError:
        return PANEL


def blend(a, b, t):
    return "#" + "".join(f"{round(int(a[i:i+2], 16)*(1-t)+int(b[i:i+2], 16)*t):02x}"
                         for i in (1, 3, 5))


class RoundedSurface(tk.Frame):
    """A real frame with a rounded canvas behind its normally managed children."""
    def __init__(self, parent, *, fill=PANEL, outline=LINE, radius=12, **kwargs):
        super().__init__(parent, bg=fill, bd=0, highlightthickness=0, **kwargs)
        self.fill, self.outline, self.radius = fill, outline, radius
        self.backdrop = tk.Canvas(self, bg=background(parent), bd=0,
                                  highlightthickness=0, takefocus=0, width=1, height=1)
        self.backdrop.place(x=0, y=0, relwidth=1, relheight=1)
        self.tk.call("lower", self.backdrop._w)
        self.shape = None
        tk.Frame.bind(self, "<Configure>", self._paint, add="+")

    def _paint(self, event=None):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 3 or h < 3:
            return
        self.backdrop.delete("surface")
        self.shape = rounded(self.backdrop, 1, 1, w-2, h-2, self.radius,
                             fill=self.fill, outline=self.outline, width=1, tags="surface")

    def set_outline(self, color):
        self.outline = color
        if self.shape is not None:
            self.backdrop.itemconfigure(self.shape, outline=color)


# bg, outline, text; explicit disabled buttons remain recognizable as buttons.
PALETTES = {
    "primary": (("#FAFAFA", "#FAFAFA", BG), ("#E4E4E7", "#E4E4E7", BG), ("#CFCFD4", "#FAFAFA", BG)),
    "secondary": (("#1C1C20", "#414149", WHITE), ("#2B2B30", "#767680", WHITE), ("#34343A", "#91919B", WHITE)),
    "risk": (("#202024", "#686871", WHITE), ("#323238", "#A1A1AA", WHITE), ("#3A3A40", WHITE, WHITE)),
    "quiet": (("#17171A", "#37373D", "#D4D4D8"), ("#29292E", "#676771", WHITE), ("#34343A", "#91919B", WHITE)),
}
DISABLED = ("#17171B", "#36363E", "#878791")


class RoundedButton(tk.Canvas):
    """Mouse and keyboard-operable button with short cancellable hover transitions."""
    def __init__(self, parent, text, command, variant="secondary", small=False):
        self.font = tkfont.Font(root=parent, family=FONT, size=9 if small else 10,
                                weight="bold" if variant in ("primary", "risk") else "normal")
        self.caption, self.command, self.variant, self.small = text, command, variant, small
        h = max(32 if small else 40, self.font.metrics("linespace") + (14 if small else 18))
        w = self.font.measure(text) + (24 if small else 32)
        super().__init__(parent, bg=background(parent), bd=0, highlightthickness=0,
                         width=w, height=h, takefocus=1, cursor="hand2")
        self.enabled = True
        self.inside = self.pressed = self.focused = False
        self.colors = PALETTES[variant][0]
        self.animation = None
        self.shape = self.caption_id = None
        self.bind("<Configure>", self._paint)
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<FocusIn>", self._focus_in)
        self.bind("<FocusOut>", self._focus_out)
        self.bind("<KeyPress-space>", self._key_down)
        self.bind("<KeyRelease-space>", self._key_up)
        self.bind("<Return>", self._return)
        self.bind("<Destroy>", self._destroy, add="+")

    def _paint(self, event=None):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 3 or h < 3:
            return
        self.delete("all")
        self.shape = rounded(self, 1, 1, w-2, h-2, 8, fill=self.colors[0],
                             outline=self.colors[1], width=1)
        self.caption_id = self.create_text(w/2, h/2, text=self.caption,
                                           font=self.font, fill=self.colors[2], width=max(1, w-16))
        bounds = self.bbox(self.caption_id)
        if bounds:
            needed = max(32 if self.small else 40, bounds[3]-bounds[1] + (14 if self.small else 18))
            if int(super().cget("height")) != needed:
                super().configure(height=needed)

    def _cancel(self):
        if self.animation is not None:
            self.after_cancel(self.animation)
            self.animation = None

    def _destroy(self, event):
        if event.widget is self:
            self._cancel()

    def _apply(self, colors):
        self.colors = colors
        if self.shape is not None:
            self.itemconfigure(self.shape, fill=colors[0], outline=colors[1])
            self.itemconfigure(self.caption_id, fill=colors[2])

    def _light(self):
        v = getattr(self._root(), "_light_mode", None)
        return v is not None and v.get()

    def _refresh(self, animate=False):
        self._cancel()
        if not self.enabled:
            target = DISABLED
        else:
            target = PALETTES[self.variant][2 if self.pressed else 1 if self.inside else 0]
            if self.focused:
                target = (target[0], "#A1A1AA" if self.variant == "primary" else "#C4C4CC", target[2])
        if not animate or self._light() or target == self.colors:
            self._apply(target)
            return
        start = self.colors
        def tick(n=1):
            self.animation = None
            if self._light() or n >= 4:
                self._apply(target)
                return
            self._apply(tuple(blend(a, b, n/4) for a, b in zip(start, target)))
            self.animation = self.after(25, tick, n+1)
        self.animation = self.after(0, tick)

    def _enter(self, _):
        self.inside = True
        self._refresh(animate=self.enabled)

    def _leave(self, _):
        self.inside = False
        self.pressed = False
        self._refresh(animate=self.enabled)

    def _press(self, _):
        if self.enabled:
            self.focus_set()
            self.pressed = True
            self._refresh()
        return "break"

    def _release(self, event):
        execute = self.enabled and self.pressed and 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height()
        self.pressed = False
        self._refresh()
        if execute:
            self.invoke()
        return "break"

    def _focus_in(self, _):
        self.focused = True
        self._refresh()

    def _focus_out(self, _):
        self.focused = self.pressed = False
        self._refresh()

    def _key_down(self, _):
        if self.enabled:
            self.pressed = True
            self._refresh()
        return "break"

    def _key_up(self, _):
        execute = self.enabled and self.pressed
        self.pressed = False
        self._refresh()
        if execute:
            self.invoke()
        return "break"

    def _return(self, _):
        self.invoke()
        return "break"

    def set_text(self, text):
        if text == self.caption:
            return
        self.caption = text
        super().configure(width=self.font.measure(text) + (24 if self.small else 32))
        if self.caption_id is not None:
            self.itemconfigure(self.caption_id, text=text)

    def invoke(self):
        if self.enabled:
            return self.command()

    def configure(self, cnf=None, **kw):
        if isinstance(cnf, dict):
            kw = {**cnf, **kw}
            cnf = None
        if "state" in kw:
            enabled = kw.pop("state") != "disabled"
            if enabled != self.enabled:
                self.enabled = enabled
                self.pressed = False
                super().configure(takefocus=1 if enabled else 0, cursor="hand2" if enabled else "arrow")
                self._refresh()
        if cnf is not None or kw:
            return super().configure(cnf, **kw)

    config = configure

    def cget(self, key):
        if key == "state":
            return "normal" if self.enabled else "disabled"
        return super().cget(key)


class RoundedField(RoundedSurface):
    """Rounded border around native editing/selection; no custom dropdown protocol."""
    def __init__(self, parent, combo=False, **kwargs):
        super().__init__(parent, fill=BG, outline="#414149", radius=8)
        self.combo = combo
        if combo:
            self.control = ttk.Combobox(self, style="Flat.TCombobox", **kwargs)
        else:
            self.control = tk.Entry(self, bg=BG, fg=WHITE, insertbackground=WHITE,
                                    disabledbackground=BG, disabledforeground=DIM,
                                    selectbackground="#3F3F46", selectforeground=WHITE,
                                    relief="flat", bd=0, highlightthickness=0,
                                    font=(MONO, 10), **kwargs)
        self.control.pack(fill="both", expand=True, padx=8, pady=5)
        for seq, fn in (("<Enter>", self._hover), ("<Leave>", self._normal),
                        ("<FocusIn>", self._focus), ("<FocusOut>", self._normal)):
            self.control.bind(seq, fn, add="+")
        self._normal()

    def _disabled(self):
        return str(self.control.cget("state")) == "disabled"

    def _hover(self, _=None):
        self.set_outline("#767680" if not self._disabled() else LINE)

    def _focus(self, _=None):
        self.set_outline("#B0B0BA" if not self._disabled() else LINE)

    def _normal(self, _=None):
        self.set_outline(LINE if self._disabled() else "#414149")

    def configure(self, cnf=None, **kw):
        if isinstance(cnf, dict):
            kw = {**cnf, **kw}
            cnf = None
        result = self.control.configure(cnf, **kw)
        if "state" in kw:
            self._normal()
        return result

    config = configure

    def cget(self, key):
        if key in ("state", "values", "textvariable"):
            return self.control.cget(key)
        return super().cget(key)

    def bind(self, sequence=None, func=None, add=None):
        return self.control.bind(sequence, func, add)

    def get(self):
        return self.control.get()

    def set(self, value):
        return self.control.set(value)

    def current(self, *args):
        return self.control.current(*args)

    def delete(self, *args):
        return self.control.delete(*args)

    def insert(self, *args):
        return self.control.insert(*args)


class RoundedProgress(tk.Canvas):
    """Rounded track; only schedules redraws during indeterminate activity."""
    def __init__(self, parent, *, maximum=100, value=0, mode="determinate", thickness=10):
        super().__init__(parent, bg=background(parent), height=thickness+2, width=1,
                         bd=0, highlightthickness=0, takefocus=0)
        self.maximum, self.value, self.mode = maximum, value, mode
        self.thickness = thickness
        self.timer = None
        self.phase = 0.0
        self.bind("<Configure>", self._paint)
        self.bind("<Destroy>", lambda e: self.stop() if e.widget is self else None, add="+")

    def _paint(self, _=None):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 3 or h < 3:
            return
        self.delete("all")
        y1 = (h-self.thickness)/2
        y2 = y1+self.thickness
        x1, x2 = 1, w-2
        rounded(self, x1, y1, x2, y2, self.thickness/2,
                fill="#28282D", outline="", width=0)
        span = x2-x1
        if self.mode == "indeterminate":
            length = span*.27
            offset = (span-length)*self.phase
            a, b = x1+offset, x1+offset+length
        else:
            ratio = min(1.0, max(0.0, float(self.value)/max(1.0, float(self.maximum))))
            a, b = x1, x1+span*ratio
        if b > a:
            rounded(self, a, y1, b, y2, self.thickness/2, fill=WHITE, outline="", width=0)

    def configure(self, cnf=None, **kw):
        if isinstance(cnf, dict):
            kw = {**cnf, **kw}
            cnf = None
        for key in ("mode", "maximum", "value"):
            if key in kw:
                setattr(self, key, kw.pop(key))
        if self.mode != "indeterminate":
            self.stop()
        self._paint()
        if cnf is not None or kw:
            return super().configure(cnf, **kw)

    config = configure

    def cget(self, key):
        if key in ("mode", "maximum", "value"):
            return getattr(self, key)
        return super().cget(key)

    def start(self, interval=85):
        self.stop()
        direction = 1
        def tick():
            nonlocal direction
            self.timer = None
            if self.mode != "indeterminate":
                return
            self.phase += direction*.065
            if self.phase >= 1 or self.phase <= 0:
                self.phase = min(1, max(0, self.phase))
                direction *= -1
            self._paint()
            self.timer = self.after(interval, tick)
        tick()

    def stop(self):
        if self.timer is not None:
            self.after_cancel(self.timer)
            self.timer = None


class Badge(RoundedSurface):
    def __init__(self, parent, variable, **kwargs):
        super().__init__(parent, fill=PANEL, radius=10, **kwargs)
        self.label = tk.Label(self, textvariable=variable, bg=PANEL, fg=MUTED,
                              font=(FONT, 10, "bold"), bd=0, anchor="center")
        self.label.pack(padx=13, pady=8)

    def update_status(self, active=False, error=False):
        self.label.configure(fg=WHITE if active or error else MUTED)
        self.set_outline("#777780" if error else "#414149" if active else LINE)
