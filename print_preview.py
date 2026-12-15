"""Small visual previews. Word COM is bounded and never runs on the Tk thread."""
from pathlib import Path
from io import BytesIO
from collections import OrderedDict
import os
import queue
import tempfile
import threading
import time
import zipfile

SIZE = (288, 360)
WORD_TIMEOUT = 6.0
CACHE_LIMIT = 24
FALLBACK_TTL = 90.0
_cache = OrderedDict()
_cache_lock = threading.Lock()
_word_gate = threading.Lock()

def excerpt(value):
    value = value.replace("\r\n", "\n").replace("\r", "\n").replace("\x07", " ")
    value = "".join(c if c.isprintable() or c in "\n\t" else " " for c in value)
    return value.expandtabs(4)[:1600].strip()

def png(image):
    from PIL import Image
    image.thumbnail(SIZE, Image.Resampling.LANCZOS)
    with BytesIO() as out:
        image.save(out, format="PNG")
        return "image", out.getvalue()

def pdf_preview(path):
    from PIL import Image
    import fitz
    with fitz.open(str(path)) as doc:
        if doc.needs_pass or not len(doc):
            raise ValueError("PDF protegido o sin páginas.")
        page = doc[0]
        rect = page.rect
        if rect.width <= 0 or rect.height <= 0:
            raise ValueError("Tamaño de página inválido.")
        scale = min(SIZE[0]/rect.width, SIZE[1]/rect.height)
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csRGB, alpha=False)
        with Image.frombytes("RGB", (pix.width,pix.height), pix.samples) as im:
            return png(im)

def visual_text(text, footer="Vista aproximada", title=""):
    from PIL import Image, ImageDraw, ImageFont
    def font(name, size):
        try:
            return ImageFont.truetype(str(Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / name), size)
        except OSError:
            return ImageFont.load_default(size=size)
    body = font("segoeui.ttf", 13)
    small = font("segoeui.ttf", 10)
    heading = font("segoeuib.ttf", 14)
    margin, width = 20, SIZE[0]-40
    def split_line(line):
        # Pixel wrapping including unbroken URLs and words.
        part = ""
        for word in line.split(" "):
            candidate = (part+" "+word).strip()
            if body.getlength(candidate) <= width:
                part = candidate
                continue
            if part:
                yield part
                part = ""
            for char in word:
                if part and body.getlength(part+char) > width:
                    yield part
                    part = ""
                part += char
        yield part
    with Image.new("RGB", SIZE, "#FFFFFF") as im:
        draw = ImageDraw.Draw(im)
        y = 20
        if title:
            draw.text((margin,y),title,font=heading,fill="#18181B")
            y += 26
        for paragraph in excerpt(text).split("\n"):
            for line in split_line(paragraph):
                if y+18 > SIZE[1]-38:
                    break
                draw.text((margin,y),line,font=body,fill="#27272A")
                y += 18
            if y+18 > SIZE[1]-38:
                draw.text((margin,SIZE[1]-35),"...",font=small,fill="#52525B")
                break
        if footer:
            draw.line((margin,SIZE[1]-22,SIZE[0]-margin,SIZE[1]-22),fill="#E4E4E7")
            draw.text((margin,SIZE[1]-17),footer,font=small,fill="#71717A")
        return png(im)

def docx_excerpt(path):
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    with zipfile.ZipFile(path) as archive:
        if sum(item.file_size for item in archive.infolist()) > 32*1024*1024:
            raise ValueError("Documento demasiado grande para la vista rápida.")
    doc = Document(str(path))
    parts, size = [], 0
    for block in doc.iter_inner_content():
        if isinstance(block, Paragraph):
            rows = [block.text[:1600]]
        elif isinstance(block, Table):
            rows = [" | ".join(c.text[:150] for c in row.cells[:5]) for row in block.rows[:8]]
        else:
            continue
        for text in rows:
            if text.strip():
                parts.append(text)
                size += len(text)
            if len(parts) >= 20 or size >= 1600:
                return excerpt("\n".join(parts))
    return excerpt("\n".join(parts))

def fallback_word(path):
    try:
        if path.suffix.lower() == ".docx":
            text = docx_excerpt(path)
        else:
            from legacy_doc import excerpt as doc_excerpt
            text = excerpt(doc_excerpt(path))
        if text:
            return visual_text(text)
        return visual_text("No se encontró texto legible para la vista rápida. Abra el archivo en Word para ver su contenido completo.",
                           footer="Vista no disponible", title="Documento Word")
    except Exception:
        return visual_text("No se pudo leer el contenido de este documento. Puede estar protegido, dañado o usar un formato no admitido. Abra el archivo en Word.",
                           footer="Vista no disponible", title="Documento Word")

def try_word(path):
    # One isolated COM session at a time even across window close/reopen.
    # A timed-out COM call cannot safely be killed inside a Python thread:
    # the caller falls back promptly and the private Word instance is cleaned
    # when COM returns. Do not launch another session while this one is stuck.
    if os.name != "nt" or not _word_gate.acquire(blocking=False):
        return None
    results = queue.Queue(maxsize=1)
    def worker():
        try:
            from word_support import export_preview_pdf
            with tempfile.TemporaryDirectory(prefix="r-reset-preview-") as directory:
                pdf = Path(directory) / "first-page.pdf"
                export_preview_pdf(path, pdf)
                result = pdf_preview(pdf)
            results.put_nowait(result)
        except Exception:
            results.put_nowait(None)
        finally:
            _word_gate.release()
    try:
        threading.Thread(target=worker, daemon=True).start()
    except Exception:
        _word_gate.release()
        return None
    try:
        return results.get(timeout=WORD_TIMEOUT)
    except queue.Empty:
        return None

def word_preview(path, prefer_word=True):
    if not prefer_word:
        return fallback_word(path)
    stat = path.stat()
    key = (os.path.normcase(str(path.resolve())), stat.st_mtime_ns, stat.st_size)
    now = time.monotonic()
    with _cache_lock:
        item = _cache.get(key)
        if item is not None and item[0] > now:
            _cache.move_to_end(key)
            return item[1]
        _cache.pop(key, None)
    real = try_word(path)
    result = real if real is not None else fallback_word(path)
    expires = float("inf") if real is not None else time.monotonic()+FALLBACK_TTL
    with _cache_lock:
        for old in list(_cache):
            if old[0] == key[0] and old != key:
                del _cache[old]
        _cache[key] = (expires,result)
        _cache.move_to_end(key)
        while len(_cache) > CACHE_LIMIT:
            _cache.popitem(last=False)
    return result

def render(path, prefer_word=True):
    from PIL import Image, ImageOps
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix in (".docx", ".doc"):
        try:
            return word_preview(p, prefer_word)
        except Exception:
            return fallback_word(p)
    if suffix == ".pdf":
        return pdf_preview(p)
    if suffix == ".txt":
        with p.open("rb") as f:
            raw = f.read(8192)
        enc = "utf-16" if raw.startswith((b"\xff\xfe",b"\xfe\xff")) else "utf-8-sig"
        return visual_text(raw.decode(enc, errors="replace") or "Archivo de texto vacío.", footer="")
    with Image.open(p) as source:
        if source.width * source.height > 32000000:
            return visual_text("Imagen demasiado grande para la vista rápida.", footer="")
        source.draft("RGB", SIZE)
        source.thumbnail(SIZE, Image.Resampling.LANCZOS)
        with ImageOps.exif_transpose(source) as oriented, oriented.convert("RGBA") as rgba:
            with Image.new("RGB", rgba.size, "white") as im:
                im.paste(rgba, mask=rgba.getchannel("A"))
                return png(im)
