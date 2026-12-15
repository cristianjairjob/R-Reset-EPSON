"""Observe only Windows printer interfaces and installed print queues."""
import ctypes
import threading
import uuid

# USBPRINT device interface class, not the generic USB device class.
USBPRINT = uuid.UUID("28d78fad-5a12-11d1-ae5b-0000f803a8c2")

def usb_printers():
    dll = ctypes.WinDLL("cfgmgr32")
    guid = (ctypes.c_ubyte * 16).from_buffer_copy(USBPRINT.bytes_le)
    size = dll.CM_Get_Device_Interface_List_SizeW
    size.argtypes = (ctypes.POINTER(ctypes.c_ulong), ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_ulong)
    size.restype = ctypes.c_ulong
    read = dll.CM_Get_Device_Interface_ListW
    read.argtypes = (ctypes.c_void_p, ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_wchar), ctypes.c_ulong, ctypes.c_ulong)
    read.restype = ctypes.c_ulong
    for _ in range(3):
        count = ctypes.c_ulong()
        if size(ctypes.byref(count), ctypes.byref(guid), None, 0):
            raise OSError("No se pudo enumerar USBPRINT")
        buf = ctypes.create_unicode_buffer(max(2, count.value))
        code = read(ctypes.byref(guid), None, buf, len(buf), 0)
        if code == 0:
            return frozenset(s.casefold() for s in buf[:].split("\0") if s)
        if code != 0x1a:  # CR_BUFFER_SMALL
            break
    raise OSError("No se pudo leer USBPRINT")

def printer_queues():
    import win32print
    flags = win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
    # Level 4 reads the local spooler cache, without opening remote printers.
    rows = win32print.EnumPrinters(flags, None, 4)
    return tuple(sorted({row["pPrinterName"] for row in rows}, key=str.casefold))

def snapshot():
    return usb_printers(), frozenset(name.casefold() for name in printer_queues())

class Debounce:
    """Two consecutive identical printer-only samples; failed samples do not count."""
    def __init__(self):
        self.previous = self.candidate = None

    def sample(self, current):
        if current is None:
            self.candidate = None
            return False
        if self.previous is None:
            self.previous = current
            return False
        if current == self.previous:
            self.candidate = None
            return False
        if current != self.candidate:
            self.candidate = current
            return False
        self.previous, self.candidate = current, None
        return True

def watch(stop: threading.Event, notify):
    debouncer = Debounce()
    while not stop.is_set():
        try:
            value = snapshot()
        except Exception:
            value = None
        changed = debouncer.sample(value)
        if changed and not stop.is_set():
            notify()
        # No Tk calls, generic USB events or EWR scans from this worker.
        if stop.wait(1.0 if debouncer.candidate is not None else 2.5):
            return
