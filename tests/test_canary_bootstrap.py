from pathlib import Path
import os
from types import SimpleNamespace
from unittest.mock import patch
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

        # Only the temporary directory's ancestors (e.g. /tmp) are outside our fixture.
        original = Path.lstat
        ancestors = set(stage.parents)
        uid = os.getuid()

        def metadata(path):
            info = original(path)
            if path in ancestors:
                return SimpleNamespace(st_uid=uid, st_mode=info.st_mode & ~0o022)
            return info
        self.enterContext(patch.object(Path, "lstat", metadata))

    def read(self, path):
        return b.read(path, owner=os.getuid())

    def capture(self):
        return b.capture(self.root, self.receipt, self.read)

    def isolated(self, replace=False):
        code = """
import os, pathlib, runpy, sys, types
from unittest.mock import patch
ns = runpy.run_path(sys.argv[1])
verify = ns['verify']
root = pathlib.Path(sys.argv[2])
verify.__globals__.update(RELEASES=root.parent, MANIFESTS=root.parent)
lstat, fstat = pathlib.Path.lstat, os.fstat
victim = root / 'canary/hive.py'
swapped = False

def metadata(path):
    info = lstat(path)
    if path in root.parent.parents:
        return types.SimpleNamespace(st_uid=0, st_mode=info.st_mode & ~0o022)
    return types.SimpleNamespace(st_uid=0, st_mode=info.st_mode, st_dev=info.st_dev,
                                 st_ino=info.st_ino)

def opened(fd):
    global swapped
    info = fstat(fd)
    if sys.argv[3]=='race' and not swapped and os.path.samestat(info, lstat(victim)):
        other = victim.with_suffix('.replacement')
        other.write_bytes(victim.read_bytes())
        other.replace(victim)
        swapped = True
    return types.SimpleNamespace(st_uid=0, st_mode=info.st_mode, st_ino=info.st_ino,
                                 st_dev=info.st_dev, st_ctime_ns=info.st_ctime_ns,
                                 st_nlink=info.st_nlink, st_size=info.st_size)

with patch.object(pathlib.Path, 'lstat', metadata), patch.multiple(os, fstat=opened,
        uname=lambda: types.SimpleNamespace(nodename='hive'), getgroups=lambda: [1012],
        **{key: lambda: 1012 for key in ('getuid','geteuid','getgid','getegid')}):
    if sys.argv[3]=='race':
        try: verify(root.name)
        except ValueError:
            assert swapped and 'canary.hive' not in sys.modules
        else: raise AssertionError('accepted replaced inode')
    else:
        verify(root.name)
        hive = sys.modules['canary.hive']
        assert hive.LIVE_ENABLED is False and hive.admission.policy.CONFIG == root / 'queue/repositories.json'
        try: hive.launch()
        except PermissionError: pass
        else: raise AssertionError
"""
        subprocess.run([sys.executable, "-ISB", "-c", code, b.__file__, str(self.root),
                        "race" if replace else "ok"], check=True, timeout=20)

    def test_isolated_import(self):
        self.isolated()

    def test_replaced_during_capture(self):
        self.isolated(replace=True)

    def test_real_reader_links_and_fifo(self):
        path = self.root / "canary/hive.py"
        self.assertEqual(self.read(path), path.read_bytes())
        link = self.root / "link"
        link.symlink_to(path)
        with self.assertRaises(OSError):
            self.read(link)
        link.unlink()
        link.symlink_to(path.parent, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.read(link / path.name)
        link.unlink()
        os.link(path, link)
        with self.assertRaises(ValueError):
            self.read(path)
        fifo = self.root / "pipe"
        os.mkfifo(fifo)
        with self.assertRaises(ValueError):
            self.read(fifo)

    def test_unsafe_modes_and_owner(self):
        path = self.root / "canary/hive.py"
        for item in (path, path.parent):
            original = item.stat().st_mode
            for bit in (0o020, 0o002):
                item.chmod(original | bit)
                with self.assertRaises(ValueError):
                    self.read(path)
                item.chmod(original)
        info = path.stat()
        wrong = SimpleNamespace(st_mode=info.st_mode, st_nlink=1,
                                st_uid=os.getuid()+1, st_size=info.st_size)
        with patch.object(os, "fstat", return_value=wrong), self.assertRaises(ValueError):
            self.read(path)

    def test_ctime_race(self):
        path = self.root / "canary/hive.py"
        info = path.stat()
        changed = SimpleNamespace(st_ctime_ns=info.st_ctime_ns+1)
        with patch.object(os, "fstat", side_effect=[info, changed]), self.assertRaises(ValueError):
            self.read(path)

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
