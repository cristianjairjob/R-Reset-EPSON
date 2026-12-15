import unittest
from unittest.mock import patch
from printer_monitor import Debounce
from printing import validate, fit_rect, raster_scale

class PrinterTests(unittest.TestCase):
    def test_printer_only_debounce(self):
        d = Debounce()
        empty = (frozenset(), frozenset({"pdf"}))
        plugged = (frozenset({"usbprint#epson"}), frozenset({"pdf", "epson"}))
        self.assertFalse(d.sample(empty))
        self.assertFalse(d.sample(empty))  # unrelated device does not change snapshot
        self.assertFalse(d.sample(plugged))
        self.assertFalse(d.sample(None))
        self.assertFalse(d.sample(plugged))
        self.assertTrue(d.sample(plugged))
        self.assertFalse(d.sample(plugged))
        self.assertFalse(d.sample(empty))
        self.assertTrue(d.sample(empty))

    def test_validation(self):
        validate("EPSON", ["x.pdf", "x.PNG", "x.txt"], "Alta", "Color", 99)
        for count in (0, 100):
            with self.assertRaises(ValueError):
                validate("EPSON", ["x.pdf"], "Alta", "Color", count)
        with self.assertRaises(ValueError):
            validate("EPSON", ["x.exe"], "Normal", "Color", 1)

    def test_raster_bounds(self):
        self.assertEqual(fit_rect(100, 200, 600, 600), (150, 0, 450, 600))
        scale = raster_scale(20000, 20000, 4)
        self.assertLessEqual((20000*scale)**2, 6500001)
