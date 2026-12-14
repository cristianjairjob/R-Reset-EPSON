import json
import tempfile
import unittest
from pathlib import Path
from backend import (Target, EwrError, Outcome, command_flags, parse_targets, check_outcome,
                     writes, load_backup, verified_write, verified_maintenance)

class BackendTests(unittest.TestCase):
    def setUp(self):
        self.t = Target("USB", "usb-path", "L3150", "MFG:EPSON", 1)
    def test_detect(self):
        data = {"interfaces": [{"index":1,"path":"usb-path","model_match":"L3150","device_id":"MFG:EPSON"}],
                "network_printers":[{"address":"192.168.1.3","model_match":"L3150"},{"address":"--yes"}]}
        out = parse_targets(data)
        self.assertEqual(len(out),2)
        self.assertEqual(out[0],self.t)
        self.assertEqual(out[1].args(),["--ip","192.168.1.3","--model","L3150"])
    def test_authorization(self):
        for cmd in ["reset","nozzle-check","head-clean","power-clean","restore"]:
            with self.assertRaises(EwrError):
                command_flags(cmd,self.t)
        for cmd in ["reset","head-clean","power-clean","nozzle-check"]:
            args = command_flags(cmd,self.t,authorized=True)
            self.assertIn("--yes",args)
            self.assertNotIn("--force-yes",args)
    def test_restore_dry_run(self):
        args = command_flags("restore", self.t, backup="backup.json", dry=True)
        self.assertIn("--dry-run",args)
        self.assertNotIn("--yes",args)
    def test_result_validation(self):
        h = {"ewr":"1.6.2","command":"status"}
        r = {"command":"status","ok":True,"exit":0,"data":{}}
        self.assertTrue(check_outcome("status",0,h,r).ok)
        with self.assertRaises(EwrError):
            check_outcome("status",1,h,r)
        with self.assertRaises(EwrError):
            check_outcome("status",0,dict(h,ewr="1.5.0"),r)
    def test_plan(self):
        self.assertEqual(writes({"planned_writes":[{"address":12,"value":0}]}),((12,0),))
        for invalid in (None, [], [{"address":12,"value":256}], [{"address":12,"value":0},{"address":12,"value":1}]):
            with self.assertRaises(EwrError):
                writes({"planned_writes":invalid})
    def test_backup(self):
        data = {"format":"ewr-backup","version":1,"complete":True,"model":"L3150","target":"waste",
                "printer":{"serial":"ABC123"},"bytes":[{"address":12,"value":80}]}
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"backup.json"
            p.write_text(json.dumps(data))
            obj,h = load_backup(p)
            self.assertEqual(obj,data)
            self.assertEqual(len(h),64)
            data["printer"]["serial"] = None
            p.write_text(json.dumps(data))
            with self.assertRaises(EwrError):
                load_backup(p)
    def test_reset_verified(self):
        d = dict(target="waste",phase="done",writes=dict(total=2,verified=2),verification=dict(ran=True,mismatches=0,unread=0),
                 overrides=[],backup=dict(complete=True,file="backups/a.json"))
        o = Outcome("reset","1.6.2",0,{"ok":True,"data":d})
        self.assertTrue(verified_write(o))
        d["backup"]["complete"] = False
        self.assertFalse(verified_write(o))
        d["backup"]["complete"] = True
        d["verification"]["unread"] = 1
        self.assertFalse(verified_write(o))
    def test_maintenance(self):
        d = dict(action="head-clean",phase="done",sent=True,started=True,overrides=[])
        o = Outcome("head-clean","1.6.2",0,{"ok":True,"data":d})
        self.assertTrue(verified_maintenance(o))
        d["phase"] = "timed_out"
        self.assertFalse(verified_maintenance(o))

if __name__ == "__main__":
    unittest.main()
