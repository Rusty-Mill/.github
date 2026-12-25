from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from canary import bootstrap as b


class BundleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        stage = Path(temp.name) / "stage"
        self.rev = "a" * 40
        self.source = Path(__file__).resolve().parents[1]
        b.build(self.rev, self.source, stage)
        self.root = stage / self.rev
        self.receipt = (stage / (self.rev + ".json")).read_bytes()

    def capture(self):
        return b.capture(self.root, self.receipt, Path.read_bytes)

    def test_isolated_import(self):
        self.capture()
        code = """
import runpy, sys, pathlib
b=runpy.run_path(sys.argv[1])
root=pathlib.Path(sys.argv[2])
raw=b['capture'](root, bytes.fromhex(sys.argv[3]), pathlib.Path.read_bytes)
sys.meta_path.insert(0, b['Verified'](root,raw))
from canary import hive
assert hive.LIVE_ENABLED is False and set(hive.FILES)==set(raw)
assert hive.admission.policy.CONFIG == root / 'queue/repositories.json'
try: hive.launch()
except PermissionError: pass
else: raise AssertionError
"""
        subprocess.run([sys.executable, "-ISB", "-c", code, b.__file__, str(self.root),
                        self.receipt.hex()], check=True)

    def test_extra_and_missing(self):
        extra = self.root / "scripts/__init__.py"
        extra.write_text("raise AssertionError")
        with self.assertRaises(ValueError):
            self.capture()
        extra.unlink()
        (self.root / "scripts/dottius_queue.py").unlink()
        with self.assertRaises(ValueError):
            self.capture()

    def test_changed_registry_or_revision(self):
        original = self.receipt
        self.receipt = original.replace(self.rev.encode(), b"b"*40)
        with self.assertRaises(ValueError):
            self.capture()
        self.receipt = original
        path = self.root / "queue/repositories.json"
        path.chmod(0o600)
        path.write_bytes(b"{}")
        with self.assertRaises(ValueError):
            self.capture()

    def test_reject_traversal(self):
        with self.assertRaises(ValueError):
            b.layout(b"FILES=('canary/hive.py','canary/admission.py','queue/repositories.json','../escape.py')")

    def test_unisolated_refuses(self):
        with self.assertRaises(ValueError):
            b.verify(self.rev)
