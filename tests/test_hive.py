import hashlib
import json
import stat
import tempfile
import time
import unittest
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from canary import hive as h


class HiveTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.lock = self.root / "writer.lock"
        self.lock.touch()
        self.file = self.root / "grant.json"
        now = int(time.time())
        self.permit = h.admission.Permit("a"*40, "b"*64, 1, 2, "c"*40, 3, "d"*16, now+60)
        self.data = dict(purpose="single-protected-enqueue-v1", exclusive=True,
                         host_installation=45, issued=now, permit=asdict(self.permit))
        self.file.write_text(json.dumps(self.data))
        self.mock(h, "CONTROL", self.root)

    def mock(self, obj, key, value):
        mock = patch.object(obj, key, value)
        mock.start()
        self.addCleanup(mock.stop)

    def fixture_owner(self):
        # Real flock, O_NOFOLLOW and inode checks. Only the tempdir ownership policy is simulated.
        self.mock(h, "trusted", lambda info, kind: self.assertEqual(stat.S_IFMT(info.st_mode), kind))

    def test_disabled(self):
        with self.assertRaises(PermissionError):
            h.launch()

    def test_untrusted_paths(self):
        for owner, mode, links in [(1000, 0o400, 1), (0, 0o660, 1), (0, 0o400, 2)]:
            with self.assertRaises(ValueError):
                h.trusted(SimpleNamespace(st_mode=stat.S_IFREG | mode, st_uid=owner, st_nlink=links),
                          stat.S_IFREG)
        with self.assertRaises(ValueError), h.exclusive():
            self.fail()

    def test_lock_and_revocation(self):
        self.fixture_owner()
        with h.exclusive() as (read, installation):
            self.assertEqual(installation, 45)
            self.assertEqual(read(), self.permit)
            with self.assertRaises(BlockingIOError), h.exclusive():
                self.fail()
            self.file.write_text(json.dumps(dict(self.data, exclusive=False)))
            with self.assertRaises(ValueError):
                read()

    def test_lock_replaced(self):
        self.fixture_owner()
        with h.exclusive() as (read, _):
            self.lock.unlink()
            self.lock.touch()
            with self.assertRaises(ValueError):
                read()

    def test_no_symlink(self):
        self.fixture_owner()
        self.file.unlink()
        self.file.symlink_to(self.lock)
        with self.assertRaises(OSError), h.exclusive():
            self.fail()

    def test_invalid_document(self):
        self.fixture_owner()
        for change in (dict(exclusive=1), dict(issued=self.permit.expires-601),
                       dict(extra=True), dict(host_installation=195236441),
                       dict(host_installation=187201990), dict(purpose="report")):
            self.file.write_text(json.dumps(dict(self.data, **change)))
            with self.assertRaises(ValueError), h.exclusive():
                self.fail()
        self.file.write_text('{"permit":{}, "permit":{}}')
        with self.assertRaises(ValueError), h.exclusive():
            self.fail()

    def test_expiry_despite_wall_clock_rollback(self):
        self.fixture_owner()
        with h.exclusive() as (read, _), patch.object(time, "monotonic", return_value=time.monotonic()+601):
            with self.assertRaises(ValueError):
                read()

    def test_host_scope_and_paths(self):
        token = dict(token="host", expires_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time()+900)), repositories=[dict(id=h.HOST_ID, full_name="Rusty-Mill/.github")],
                     permissions=dict(h.HOST_READ))
        with patch.object(h.admission, "mint", return_value=(201, token, h.admission.Clock.sample())) as api, patch.object(h, "revoke") as revoke:
            with h.host_reader(45, lambda: "host-jwt", self.permit.revision) as get:
                with self.assertRaises(ValueError):
                    get("/other")
            self.assertEqual(api.call_count, 1)
            revoke.assert_called_once_with("host")
            with patch.dict(token, expires_at=None), self.assertRaises(ValueError):
                with h.host_reader(45, lambda: "host-jwt", self.permit.revision):
                    self.fail()
            self.assertEqual(revoke.call_count, 2)
            token["permissions"]["contents"] = "write"
            with self.assertRaises(ValueError), h.host_reader(45, lambda: "host-jwt", self.permit.revision):
                self.fail()
            self.assertEqual(revoke.call_count, 3)

    def test_authenticated_source(self):
        self.fixture_owner()
        root = Path(h.__file__).resolve().parents[1]
        self.mock(h, "RELEASES", root.parent)
        # Model the verified bundle under its actual temporary checkout name.
        permit = h.admission.Permit(root.name, hashlib.sha256(h.admission.policy.CONFIG.read_bytes()).hexdigest(),
                                    1, 2, "c"*40, 3, "d"*16, 99)
        entries = []
        for path in h.FILES:
            raw = (root / path).read_bytes()
            oid = hashlib.sha1(f"blob {len(raw)}\0".encode()+raw, usedforsecurity=False).hexdigest()
            entries.append(dict(path=path, type="blob", mode="100644", sha=oid, size=len(raw)))
        def get(path):
            return dict(tree=entries, truncated=False)
        h.attest(get, permit)
        entries[0]["sha"] = "0"*40
        with self.assertRaises(ValueError):
            h.attest(get, permit)
