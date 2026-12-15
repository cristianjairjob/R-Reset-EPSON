"""Windows GDI printing with per-job DEVMODE; no changes to spooler defaults."""
from pathlib import Path
import os
import math
import textwrap
import tempfile
from contextlib import contextmanager

EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".bmp", ".txt", ".docx", ".doc"}
QUALITY = {"Borrador": (-1, 120), "Normal": (-3, 180), "Alta": (-4, 240)}
COLOR = {"Color": 2, "Blanco y negro": 1}

def validate(printer, paths, quality, color, copies):
    if not printer or not paths:
        raise ValueError("Seleccione impresora y archivos.")
    if quality not in QUALITY or color not in COLOR or not 1 <= copies <= 99:
        raise ValueError("Opciones de impresión inválidas.")
    for path in paths:
        if Path(path).suffix.lower() not in EXTENSIONS:
            raise ValueError("Formato no admitido: " + str(path))

def fit_rect(width, height, page_w, page_h):
    scale = min(page_w / width, page_h / height)
    w, h = max(1, round(width * scale)), max(1, round(height * scale))
    x, y = (page_w-w)//2, (page_h-h)//2
    return x, y, x+w, y+h

def raster_scale(w, h, requested):
    return min(requested, 3200/max(w,h), math.sqrt(6500000/(w*h)))

def pages(path, dpi, page_size):
    from PIL import Image, ImageOps, ImageDraw, ImageFont
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        import fitz
        with fitz.open(str(path)) as doc:
            if doc.needs_pass:
                raise ValueError("PDF protegido con contraseña.")
            if not len(doc):
                raise ValueError("PDF sin páginas.")
            for page in doc:
                r = page.rect
                scale = raster_scale(r.width, r.height, dpi/72)
                pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csRGB, alpha=False)
                with Image.frombytes("RGB", (pix.width, pix.height), pix.samples) as image:
                    yield image
                del pix
    elif suffix == ".txt":
        w, h = page_size
        scale = raster_scale(w, h, 1)
        w, h = max(160, int(w*scale)), max(200, int(h*scale))
        margin = max(12, round(min(w,h)*0.05))
        size = max(12, round(w/75))
        try:
            font = ImageFont.truetype(str(Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "consola.ttf"), size)
        except OSError:
            font = ImageFont.load_default(size=size)
        line_height = max(size+4, int(size*1.45))
        columns = max(1, int((w-2*margin)/max(1, font.getlength("M"))))
        lines_per_page = max(1, (h-2*margin)//line_height)
        with path.open("rb") as f:
            bom = f.read(4)
        encoding = "utf-16" if bom.startswith((b"\xff\xfe",b"\xfe\xff")) else "utf-8-sig"
        batch = []
        def image_for(lines):
            image = Image.new("RGB", (w,h), "white")
            draw = ImageDraw.Draw(image)
            for i, line in enumerate(lines):
                draw.text((margin, margin+i*line_height), line, font=font, fill="black")
            return image
        with path.open("r", encoding=encoding, errors="replace") as f:
            for raw in iter(lambda: f.readline(8192), ""):
                line = raw.rstrip("\r\n").expandtabs(4)
                for part in textwrap.wrap(line, width=columns, replace_whitespace=False, drop_whitespace=False) or [""]:
                    batch.append(part)
                    if len(batch) == lines_per_page:
                        with image_for(batch) as image:
                            yield image
                        batch = []
        if batch:
            with image_for(batch) as image:
                yield image
    else:
        with Image.open(path) as source:
            if source.width * source.height > 32000000:
                raise ValueError("Imagen superior a 32 megapíxeles; reduzca su tamaño.")
            source.draft("RGB", (3200, 3200))
            with ImageOps.exif_transpose(source) as image:
                scale = raster_scale(image.width, image.height, 1)
                if scale < 1:
                    image.thumbnail((max(1,int(image.width*scale)), max(1,int(image.height*scale))), Image.Resampling.LANCZOS)
                with image.convert("RGBA") as rgba, Image.new("RGB", rgba.size, "white") as output:
                    output.paste(rgba, mask=rgba.getchannel("A"))
                    yield output

def devmode(handle, printer, quality, color, copies, log):
    import win32print as wp
    import win32con as wc
    import pywintypes
    size = wp.DocumentProperties(0, handle, printer, None, None, 0)
    base = pywintypes.DEVMODEType().Size
    if size < base:
        raise RuntimeError("El driver no proporcionó DEVMODE.")
    dm = pywintypes.DEVMODEType(size-base)
    if wp.DocumentProperties(0, handle, printer, dm, None, wc.DM_OUT_BUFFER) != 1:
        raise RuntimeError("No se pudo leer DEVMODE.")
    dm.Fields |= wc.DM_COPIES | wc.DM_COLOR | wc.DM_PRINTQUALITY
    dm.Copies, dm.Color, dm.PrintQuality = copies, COLOR[color], QUALITY[quality][0]
    flags = wc.DM_IN_BUFFER | wc.DM_OUT_BUFFER
    if wp.DocumentProperties(0, handle, printer, dm, dm, flags) != 1:
        raise RuntimeError("El driver rechazó las preferencias.")
    repeats = 1
    if dm.Copies != copies or not dm.Fields & wc.DM_COPIES:
        dm.Fields |= wc.DM_COPIES
        dm.Copies = 1
        if wp.DocumentProperties(0, handle, printer, dm, dm, flags) != 1 or dm.Copies != 1:
            raise RuntimeError("No se pudo asegurar el número de copias.")
        repeats = copies
        log("Driver sin copias solicitadas: se enviarán trabajos individuales.")
    log(f"DEVMODE: copias={dm.Copies}, color={dm.Color}, calidad={dm.PrintQuality}.")
    if not dm.Fields & wc.DM_COLOR or dm.Color != COLOR[color]:
        log("El driver ajustó/no admite el modo de color solicitado.")
    if not dm.Fields & wc.DM_PRINTQUALITY or dm.PrintQuality != QUALITY[quality][0]:
        log("El driver ajustó la calidad solicitada (puede devolver DPI).")
    return dm, repeats

@contextmanager
def printable(path, log):
    if path.suffix.lower() not in (".doc", ".docx"):
        yield path
        return
    from word_support import export_pdf
    log(f"{path.name}: preparando páginas con Microsoft Word (COM).")
    with tempfile.TemporaryDirectory(prefix="r-reset-word-") as directory:
        pdf = Path(directory) / "word.pdf"
        export_pdf(path, pdf)
        yield pdf

def print_files(printer, paths, quality, color, copies, log):
    import win32print as wp
    import win32gui as wg
    import win32con as wc
    from PIL import ImageOps, ImageWin
    validate(printer, paths, quality, color, copies)
    handle = wp.OpenPrinter(printer)
    try:
        dm, repeats = devmode(handle, printer, quality, color, copies, log)
        for file in paths:
            path = Path(file)
            with printable(path, log) as source:
                for copy in range(repeats):
                    dc = wg.CreateDC("WINSPOOL", printer, dm)
                    started = False
                    try:
                        w = wp.GetDeviceCaps(dc, wc.HORZRES)
                        h = wp.GetDeviceCaps(dc, wc.VERTRES)
                        if min(w,h) <= 0:
                            raise RuntimeError("Área imprimible inválida.")
                        dpi = QUALITY[quality][1]
                        dx = max(1, wp.GetDeviceCaps(dc, wc.LOGPIXELSX))
                        dy = max(1, wp.GetDeviceCaps(dc, wc.LOGPIXELSY))
                        job = wp.StartDoc(dc, (path.name, None, None, 0))
                        started = True
                        log(f"{path.name}: trabajo #{job}, copia/lote {copy+1}/{repeats}.")
                        count = 0
                        for count, image in enumerate(pages(source, dpi, (round(w*dpi/dx), round(h*dpi/dy))), 1):
                            wp.StartPage(dc)
                            rect = fit_rect(image.width, image.height, w, h)
                            if color == "Blanco y negro":
                                with ImageOps.grayscale(image) as gray, gray.convert("RGB") as rgb:
                                    ImageWin.Dib(rgb).draw(int(dc), rect)
                            else:
                                ImageWin.Dib(image).draw(int(dc), rect)
                            wp.EndPage(dc)
                            log(f"{path.name}: página {count} enviada al spooler.")
                        if count == 0:
                            raise ValueError("Archivo sin páginas imprimibles.")
                        wp.EndDoc(dc)
                        started = False
                        log(f"Trabajo #{job} aceptado por Windows (no confirma impresión física).")
                    except Exception:
                        if started:
                            try:
                                wp.AbortDoc(dc)
                            except Exception:
                                pass
                        raise
                    finally:
                        wg.DeleteDC(dc)
    finally:
        wp.ClosePrinter(handle)
