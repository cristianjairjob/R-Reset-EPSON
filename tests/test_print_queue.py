import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, MagicMock

import print_queue
import print_preview
import printing
import word_support

class QueuePreviewTests(unittest.TestCase):
    def test_queue_roundtrip_and_missing_paths(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            a = root / "niño.docx"
            b = root / "second.txt"
            a.touch()
            b.touch()
            q = root / "settings" / "print_queue.json"
            self.assertEqual(print_queue.load(q, printing.EXTENSIONS), [])
            print_queue.save(q, [str(a), str(b), str(a)])
            self.assertEqual(print_queue.load(q, printing.EXTENSIONS), [str(a), str(b)])
            b.unlink()
            self.assertEqual(print_queue.load(q, printing.EXTENSIONS), [str(a)])
            print_queue.save(q, [])
            self.assertEqual(print_queue.load(q, printing.EXTENSIONS), [])
            self.assertTrue(q.exists())
            self.assertEqual(list(q.parent.glob("*.tmp")), [])

    def test_bad_history(self):
        with tempfile.TemporaryDirectory() as root:
            q = Path(root) / "print_queue.json"
            q.write_text('{"version": 0, "files":[]}', encoding="utf-8")
            with self.assertRaises(ValueError):
                print_queue.load(q, printing.EXTENSIONS)

    def test_preview_formats(self):
        from docx import Document
        from PIL import Image
        from io import BytesIO
        import fitz
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            text = root / "text.txt"
            text.write_text("Hola R / Reset", encoding="utf-8")
            self.assertEqual(print_preview.render(text)[0], "image")
            word = root / "word.docx"
            doc = Document()
            doc.add_paragraph("Documento de prueba")
            doc.save(str(word))
            self.assertIn("Documento de prueba", print_preview.docx_excerpt(word))
            kind, data = print_preview.render(word, prefer_word=False)
            self.assertEqual(kind, "image")
            with Image.open(BytesIO(data)) as im:
                self.assertNotEqual(im.getextrema()[0], (255,255))
            image = root / "image.png"
            with Image.new("RGB", (1024, 768), "white") as im:
                im.save(image)
            pdf = root / "page.pdf"
            with fitz.open() as doc:
                doc.new_page().insert_text((20,40), "PDF")
                doc.save(str(pdf))
            for path in (image, pdf):
                kind, data = print_preview.render(path)
                self.assertEqual(kind, "image")
                with Image.open(BytesIO(data)) as im:
                    self.assertLessEqual(im.width, print_preview.SIZE[0])
                    self.assertLessEqual(im.height, print_preview.SIZE[1])

    def test_word_pdf_lifetime(self):
        printing.validate("EPSON", ["a.doc", "b.docx"], "Alta", "Blanco y negro", 3)
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "word.docx"
            def export(source, destination):
                destination.write_bytes(b"fixture")
            with patch("word_support.export_pdf", side_effect=export) as convert:
                with printing.printable(path, lambda _: None) as pdf:
                    self.assertTrue(pdf.is_file())
                    self.assertEqual(pdf.suffix, ".pdf")
                    convert.assert_called_once_with(path, pdf)
                self.assertFalse(pdf.exists())
            with patch("word_support.export_pdf", side_effect=word_support.WordUnavailable("Word no disponible")):
                with self.assertRaisesRegex(word_support.WordUnavailable, "Word no disponible"):
                    with printing.printable(path, lambda _: None):
                        self.fail("No debe imprimir si Word no está disponible")

    @unittest.skipUnless(__import__("os").name == "nt", "COM de Windows")
    def test_word_com_not_installed(self):
        with patch("win32com.client.DispatchEx", side_effect=OSError("COM not installed")):
            with self.assertRaisesRegex(word_support.WordUnavailable, "Microsoft Word"):
                with word_support.document("x.doc"):
                    self.fail("No debe abrir documento")


    def test_word_cache_invalidation_and_fallback(self):
        import os
        from docx import Document
        from PIL import Image
        from io import BytesIO
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "cached.docx"
            doc = Document()
            doc.add_paragraph("Vista de Word")
            doc.save(str(path))
            with patch("print_preview.try_word", return_value=None) as attempt:
                result = print_preview.render(path)
                self.assertEqual(result[0], "image")
                with Image.open(BytesIO(result[1])) as im:
                    self.assertNotEqual(im.getextrema()[0], (255,255))
                self.assertEqual(print_preview.render(path), result)
                self.assertEqual(attempt.call_count, 1)
                stamp = path.stat().st_mtime_ns + 2000000000
                os.utime(path, ns=(stamp,stamp))
                print_preview.render(path)
                self.assertEqual(attempt.call_count, 2)
            with patch("print_preview.try_word", return_value=("image",b"fixture")) as attempt:
                stamp += 2000000000
                os.utime(path, ns=(stamp,stamp))
                self.assertEqual(print_preview.render(path), ("image",b"fixture"))
                self.assertEqual(print_preview.render(path), ("image",b"fixture"))
                self.assertEqual(attempt.call_count, 1)

    def test_legacy_doc_piece_table(self):
        import struct
        from legacy_doc import extract_streams
        # Synthetic unencrypted Word 97 streams with one Unicode text piece.
        text = "Hola Word"
        word = bytearray(1024)
        for offset, value in ((0,0xa5ec),(2,0xc1),(32,14),(62,22),(152,93)):
            struct.pack_into("<H",word,offset,value)
        struct.pack_into("<I",word,76,len(text))
        word[512:512+len(text)*2] = text.encode("utf-16-le")
        plc = struct.pack("<IIHIH",0,len(text),0,512,0)
        table = b"\x02"+struct.pack("<I",len(plc))+plc
        struct.pack_into("<II",word,0x1a2,0,len(table))
        self.assertEqual(extract_streams(word,table),text)
        struct.pack_into("<H",word,10,0x100)
        with self.assertRaises(ValueError):
            extract_streams(word,table)

    @unittest.skipUnless(__import__("os").name == "nt", "COM de Windows")
    def test_word_preview_deadline(self):
        import threading
        release = threading.Event()
        entered = threading.Event()
        def blocked(*args):
            entered.set()
            release.wait(2)
            raise RuntimeError("COM fixture")
        try:
            with patch("word_support.export_preview_pdf",side_effect=blocked):
                with patch("print_preview.WORD_TIMEOUT",0.08):
                    self.assertIsNone(print_preview.try_word(Path("x.doc")))
                    self.assertTrue(entered.wait(1))
                    self.assertIsNone(print_preview.try_word(Path("y.doc")))
        finally:
            release.set()
            if print_preview._word_gate.acquire(timeout=3):
                print_preview._word_gate.release()
            else:
                self.fail("La sesión de prueba no liberó el bloqueo")
