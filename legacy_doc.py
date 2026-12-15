"""Bounded text-only extraction for common unencrypted Word 97-2003 files.
No Office execution. MS-DOC 2.4.1, FibRgFcLcb97 and PlcPcd.
https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-doc/0c9df81f-98d0-454e-ad84-b612cd05b1a4
"""
import struct
from pathlib import Path

LIMIT = 16 * 1024 * 1024

def u16(data, offset):
    return struct.unpack_from("<H", data, offset)[0]

def u32(data, offset):
    return struct.unpack_from("<I", data, offset)[0]

def extract_streams(word, table, limit=1600):
    if len(word) < 0x1aa or u16(word, 0) != 0xa5ec or u16(word, 2) < 0xc1:
        raise ValueError("Formato DOC antiguo no reconocido.")
    flags = u16(word, 10)
    if flags & (0x0100 | 0x8000):
        raise ValueError("Documento DOC cifrado.")
    # Word 97+ FIB: validate the expected variable-length field positions.
    if u16(word, 32) != 14 or u16(word, 62) != 22 or u16(word, 152) < 34:
        raise ValueError("Estructura DOC no admitida.")
    chars = min(u32(word, 76), limit)
    start, size = struct.unpack_from("<II", word, 0x1a2)
    if size < 5 or start + size > len(table):
        raise ValueError("Tabla de texto inválida.")
    clx = table[start:start+size]
    pos = 0
    while pos < len(clx) and clx[pos] == 1:
        pos += 3 + u16(clx, pos+1)
    if pos+5 > len(clx) or clx[pos] != 2:
        raise ValueError("Tabla de piezas no reconocida.")
    size = u32(clx, pos+1)
    if size < 4 or (size-4)%12 or pos+5+size > len(clx):
        raise ValueError("Tabla de piezas inválida.")
    plc = clx[pos+5:pos+5+size]
    n = (size-4)//12
    if not n or u32(plc, 0) != 0:
        raise ValueError("Documento sin texto accesible.")
    pieces = []
    for i in range(n):
        first, last = struct.unpack_from("<II", plc, i*4)
        if first >= chars:
            break
        if last < first:
            raise ValueError("Posiciones DOC inválidas.")
        count = min(last, chars)-first
        fc = u32(plc, 4*(n+1)+8*i+2)
        compressed = bool(fc & 0x40000000)
        offset = fc & 0x3fffffff
        if compressed:
            offset //= 2
        length = count * (1 if compressed else 2)
        if offset+length > len(word):
            raise ValueError("Texto DOC fuera de límites.")
        pieces.append(word[offset:offset+length].decode("cp1252" if compressed else "utf-16-le", errors="replace"))
    return "".join(pieces)

def excerpt(path):
    import olefile
    if Path(path).stat().st_size > LIMIT:
        raise ValueError("Documento demasiado grande para vista rápida.")
    with olefile.OleFileIO(str(path)) as ole:
        if ole.get_size("WordDocument") > LIMIT:
            raise ValueError("Documento demasiado grande.")
        with ole.openstream("WordDocument") as stream:
            word = stream.read(LIMIT+1)
        name = "1Table" if u16(word, 10) & 0x0200 else "0Table"
        if ole.get_size(name) > LIMIT:
            raise ValueError("Tabla DOC demasiado grande.")
        with ole.openstream(name) as stream:
            table = stream.read(LIMIT+1)
    return extract_streams(word, table)
