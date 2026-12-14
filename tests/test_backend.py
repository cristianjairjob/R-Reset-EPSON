"""Unit tests of argument forwarding and subprocess protocol (no hardware)."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from backend import Ewr, EwrError, Request, parse_targets


class FakeProcess:
    def __init__(self, out, err=b"", code=0):
        self.stdout = io.BytesIO(out)
        self.stderr = io.BytesIO(err)
        self.stdin = io.BytesIO()
        self.code = code
    def __enter__(self):
        return self
    def __exit__(self, *_):
        return False
    def wait(self):
        return self.code
    def poll(self):
        return self.code


class FrontendTests(unittest.TestCase):
    def test_discovery(self):
        targets = parse_targets({"interfaces": [{"index": 2, "path": "usb", "model_match": None}],
                                 "network_printers": [{"address": "192.168.1.23", "model_match": "L3150"}]})
        self.assertEqual([x.args() for x in targets], [["--interface", "2"], ["--ip", "192.168.1.23"]])

    def test_reset_and_preview(self):
        flags = Request("reset", "usb", "2", "L3150").flags()
        self.assertIn("--yes", flags)
        self.assertNotIn("--force-yes", flags)
        self.assertIn("--json-version", flags)
        self.assertEqual(flags[flags.index("--interface")+1], "2")
        self.assertNotIn("--yes", Request("dry-run", cartridge=True).flags())
        self.assertIn("--cartridge", Request("reset", cartridge=True).flags())

    def test_file_restore_and_dump(self):
        args = Request("restore", source="a file.txt", dry=True).flags()
        self.assertEqual(args[1], str(Path("a file.txt").resolve()))
        self.assertIn("--dry-run", args)
        self.assertNotIn("--yes", args)
        self.assertIn("--full", Request("dump", full=True).flags())
        self.assertNotIn("--yes", Request("restore-all", source="file.txt").flags())
        self.assertNotIn("--json", Request("restore-all", source="file.txt").flags())

    def test_maintenance_flags(self):
        self.assertEqual(Request("nozzle-check", pattern="alt").flags()[:2], ["--nozzle-check", "alt"])
        for level in ("gentle", "normal", "medium", "strong"):
            flags = Request("head-clean", level=level, group="black", route="print-data").flags()
            self.assertEqual(flags[:2], ["--head-clean", level])
            self.assertIn("--clean-group", flags)
            self.assertIn("--print-data", flags)
            self.assertIn("--yes", flags)
        self.assertIn("--power-clean", Request("power-clean").flags())
        self.assertIn("--factory-as-print-data", Request("power-clean", route="factory-as-print-data").flags())

    def test_discovery_and_diagnostics_flags(self):
        self.assertIn("--all-keys", Request("find-key", all_keys=True).flags())
        self.assertIn("--yes", Request("find-addresses", full=True).flags())
        self.assertIn("--usb-soft-reset", Request("status", soft_reset=True).flags())
        self.assertNotIn("--no-update", Request("list", offline=False).flags())
        self.assertTrue(Request("find-key").can_stop)
        self.assertFalse(Request("reset").can_stop)
        self.assertFalse(Request("find-key", soft_reset=True).can_stop)

    def test_native_options(self):
        flags = Request("status", "ip-auto").flags()
        self.assertEqual(flags[flags.index("--ip")+1], "auto")
        self.assertNotIn("--json", flags)
        self.assertNotIn("--yes", Request("find-addresses", native=True, consent="ask").flags())
        self.assertIn("--yes", Request("head-clean", native=True).flags())
        self.assertIn("--force-yes", Request("reset", consent="force").flags())
        with self.assertRaises(EwrError):
            Request("reset", "ip-auto", consent="force").flags()

    def test_engine_result_forwarding(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for name in ("ewr.exe", "database.json"):
                (root/name).write_bytes(b"test fixture")
            records = [
                {"v":1, "seq":0, "type":"hello", "ewr":"1.6.2", "command":"status"},
                {"v":1, "seq":1, "type":"event", "code":"read", "message":"original event"},
                {"v":1, "seq":2, "type":"result", "command":"status", "ok":False, "exit":1,
                 "error_code":"not_supported", "error":"Original motor error", "data":{"model":"R220"}}
            ]
            raw = ("\n".join(json.dumps(x) for x in records)+"\n").encode()
            events = []
            with patch("backend.subprocess.Popen", return_value=FakeProcess(raw, b"native stderr", 1)) as popen:
                out = Ewr(root).run(Request("status", "usb", "2"), lambda k,v: events.append((k,v)))
                self.assertFalse(out.ok)
                self.assertEqual(out.result, records[-1])
                self.assertIn("Original motor error", out.error)
                self.assertIn(("raw", json.dumps(records[-1])), events)
                self.assertIn(("text", ("stderr", "native stderr")), events)
                # Windows TEMP may use an 8.3 alias (e.g. RUNNER~1), while
                # Ewr resolves the directory to its long path. Compare file identity.
                executable = Path(popen.call_args.args[0][0])
                self.assertTrue(executable.samefile(root / "ewr.exe"))
                self.assertTrue(Path(popen.call_args.kwargs["cwd"]).samefile(root))
                self.assertFalse(popen.call_args.kwargs["shell"])

    def test_native_text_and_exit(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for name in ("ewr.exe", "database.json"):
                (root/name).write_bytes(b"test fixture")
            events = []
            with patch("backend.subprocess.Popen", return_value=FakeProcess(b"Native question? ", b"", 2)):
                out = Ewr(root).run(Request("status", native=True), lambda k,v: events.append((k,v)))
                self.assertTrue(out.native)
                self.assertEqual(out.code, 2)
                self.assertIn(("text", ("stdout", "Native question? ")), events)

if __name__ == "__main__":
    unittest.main()
