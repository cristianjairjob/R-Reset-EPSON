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
            self.assertEqual(print_preview.render(text), ("text", "Hola R / Reset"))
            word = root / "word.docx"
            doc = Document()
            doc.add_paragraph("Documento de prueba")
            doc.save(str(word))
            self.assertIn("Documento de prueba", print_preview.render(word)[1])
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
