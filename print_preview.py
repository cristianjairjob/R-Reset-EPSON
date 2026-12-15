"""Generate only a small first-page/image/text preview, off the Tk thread."""
from pathlib import Path
from io import BytesIO
import zipfile

SIZE = (288, 360)

def excerpt(value):
    lines = value.replace("\r\n", "\n").replace("\r", "\n").replace("\x07", " ").expandtabs(4).splitlines()
    result = "\n".join(line[:150] for line in lines[:15]).strip()
    return result[:1000] or "Sin texto visible."

def png(image):
    from PIL import Image
    image.thumbnail(SIZE, Image.Resampling.LANCZOS)
    with BytesIO() as out:
        image.save(out, format="PNG")
        return "image", out.getvalue()

def render(path):
    from PIL import Image, ImageOps
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix == ".pdf":
        import fitz
        with fitz.open(str(p)) as doc:
            if doc.needs_pass or len(doc) == 0:
                return "text", "PDF protegido o sin páginas."
            page = doc[0]
            rect = page.rect
            scale = min(SIZE[0]/rect.width, SIZE[1]/rect.height)
            pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csRGB, alpha=False)
            with Image.frombytes("RGB", (pix.width,pix.height), pix.samples) as im:
                return png(im)
    if suffix == ".txt":
        with p.open("rb") as f:
            raw = f.read(8192)
        enc = "utf-16" if raw.startswith((b"\xff\xfe",b"\xfe\xff")) else "utf-8-sig"
        return "text", excerpt(raw.decode(enc, errors="replace"))
    if suffix == ".docx":
        from docx import Document
        # Avoid decompressing unusually large archives just to show a tooltip.
        with zipfile.ZipFile(p) as archive:
            if sum(item.file_size for item in archive.infolist()) > 32 * 1024 * 1024:
                return "text", "Documento demasiado grande para la vista rápida."
        doc = Document(str(p))
        parts = []
        size = 0
        for para in doc.paragraphs:
            text = para.text
            if text.strip():
                parts.append(text[:1000])
                size += len(text)
            if len(parts) >= 15 or size >= 1200:
                break
        if not parts:
            for table in doc.tables[:2]:
                for row in table.rows[:5]:
                    parts.append(" | ".join(c.text[:120] for c in row.cells[:4]))
        return "text", excerpt("\n".join(parts))
    if suffix == ".doc":
        from word_support import legacy_excerpt
        return "text", excerpt(legacy_excerpt(p))
    with Image.open(p) as source:
        if source.width * source.height > 32000000:
            return "text", "Imagen demasiado grande para la vista rápida."
        source.draft("RGB", SIZE)
        source.thumbnail(SIZE, Image.Resampling.LANCZOS)
        with ImageOps.exif_transpose(source) as oriented, oriented.convert("RGBA") as rgba:
            with Image.new("RGB", rgba.size, "white") as im:
                im.paste(rgba, mask=rgba.getchannel("A"))
                return png(im)
