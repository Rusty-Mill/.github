"""Exercise only disposable broker stores. Stop at the issuance boundary."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import asdict, replace
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import Mock, patch

from canary import admission as c
from canary import broker_boundary as b


class BrokerCases(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.multiple(
            c, HOST_IDENTITY=c.AppIdentity(100, 45, "fixture-reader", c.HOST_ID),
            TARGET_IDENTITY=c.AppIdentity(200, 46, "fixture-target", 10),
            HOST_PROVIDER=c.Provider("left", "first", "v1"),
            TARGET_PROVIDER=c.Provider("right", "second", "v2")))
        self.path = Path(self.enterContext(TemporaryDirectory())) / "spend.db"
        self.permit = c.Permit("a"*40, "b"*64, 10, 1, "c"*40, 22, "d"*24, 1100)
        self.binding = b.Binding(self.permit, "fixture", "launcher", "right", "generation1")
        self.signer = c.AppSigner(200, 46, c.TARGET_PROVIDER, "a"*40, Mock())
        self.msg = c.BrokerRequest(c.TARGET_IDENTITY, c.TARGET_PROVIDER,
                                   "a"*40, "d"*24, "read", "1"*64)
        self.now = 1000
        self.issue = self.enterContext(patch.object(c, "_exchange", side_effect=RuntimeError("private")))
        b.initialize(self.path, self.binding)

    def tearDown(self):
        self.signer.sign.assert_not_called()

    def authority(self, message):
        phase, prev = {"read": ("reserved", None), "write": ("preflight", "1"*64),
                       "verify": ("revoked", "2"*64)}[message.role]
        return b.Evidence(self.binding, message, phase, prev, self.now, self.now+60,
                          True, True, True, True, True)

    def service(self, authority=None, binding=None, utc=None):
        return b.Boundary(self.path, binding or self.binding, self.signer,
                          authority or self.authority, utc or (lambda: self.now))

    @staticmethod
    def frame(message):
        return json.dumps(asdict(message), sort_keys=True, separators=(",", ":")).encode("ascii")

    def refusal(self, service, frame=None):
        with self.assertRaisesRegex(ValueError, "^Broker refused or outcome unknown$") as result:
            service.exchange(self.frame(self.msg) if frame is None else frame)
        self.assertIsNone(result.exception.__context__)

    def count(self):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("SELECT count(*) FROM spent").fetchone()[0]

    def test_commit_before_issuance_and_ambiguous_failure(self):
        seen = []
        def stop(*args):
            seen.append(self.count())
            raise RuntimeError("ambiguous")
        self.issue.side_effect = stop
        self.refusal(self.service())
        self.refusal(self.service(), self.frame(replace(self.msg, nonce="e"*64)))
        self.assertEqual(seen, [1])
        self.assertEqual(self.count(), 1)

    def test_strict_request_shape(self):
        data = self.frame(self.msg)
        for raw in (data + b" ", data[:-1] + b',"extra":0}', b"[]", b"{",
                    b"x"*2049, data.replace(b'"read"', b'"other"'), data.decode(),
                    data.replace(b'"app_id":200', b'"app_id":200.0'),
                    data[:-1] + b',"role":"read"}', data.replace(b"right", b"other"),
                    data.replace(b"a"*40, b"b"*40), data.replace(b"d"*24, b"e"*24)):
            with self.subTest(size=len(raw)):
                self.refusal(self.service(), raw)
        self.issue.assert_not_called()
        self.assertEqual(self.count(), 0)

    def test_pinned_policy_after_restart(self):
        for changes in (dict(caller="other"), dict(fence="different"), dict(repository="other"),
                        dict(permit=replace(self.permit, head="e"*40)),
                        dict(permit=replace(self.permit, report=23))):
            binding = replace(self.binding, **changes)
            self.refusal(self.service(lambda m: replace(self.authority(m), binding=binding), binding))
        self.assertEqual(self.count(), 0)
        self.issue.assert_not_called()

    def test_missing_or_invalid_authority(self):
        for key in ("peer_verified", "release_verified", "exclusive",
                    "reservation_current", "reconciled"):
            for value in (False, 1, None):
                self.refusal(self.service(lambda m: replace(self.authority(m), **{key: value})))
        for changes in (dict(phase="preflight"), dict(predecessor="1"*64),
                        dict(issued=1001), dict(expires=1000), dict(expires=1601),
                        dict(binding=replace(self.binding, fence="new")),
                        dict(request=replace(self.msg, nonce="3"*64))):
            self.refusal(self.service(lambda m: replace(self.authority(m), **changes)))
        self.assertEqual(self.count(), 0)
        self.issue.assert_not_called()

    def test_stale_permit(self):
        for tick in (499, 1100, True):
            self.now = tick
            self.refusal(self.service())
        self.assertEqual(self.count(), 0)
        self.issue.assert_not_called()

    def test_post_commit_revocation_burns_role(self):
        responses = iter([self.authority(self.msg), replace(self.authority(self.msg), exclusive=False)])
        self.refusal(self.service(lambda m: next(responses)))
        self.assertEqual(self.count(), 1)
        self.refusal(self.service())
        self.issue.assert_not_called()

    def test_clock_regression_after_commit(self):
        clock = iter([1001, 1000])
        self.refusal(self.service(utc=lambda: next(clock)))
        self.assertEqual(self.count(), 1)
        self.issue.assert_not_called()

    def test_restart_and_followup(self):
        write = replace(self.msg, role="write", nonce="2"*64)
        verify = replace(self.msg, role="verify", nonce="3"*64)
        for msg in (write, verify):
            self.refusal(self.service(), self.frame(msg))
        self.assertTrue(self.service()._consume(self.msg))
        self.refusal(self.service(), self.frame(verify))
        self.refusal(self.service(), self.frame(replace(write, nonce=self.msg.nonce)))
        self.refusal(self.service(lambda m: replace(self.authority(m), predecessor="9"*64)),
                     self.frame(write))
        self.assertTrue(self.service()._consume(write))
        self.now = 1200  # fresh follow-up only, original submission window closed
        self.refusal(self.service(lambda m: replace(self.authority(m), phase="preflight")),
                     self.frame(verify))
        self.assertTrue(self.service()._consume(verify))
        self.refusal(self.service(), self.frame(replace(verify, nonce="4"*64)))
        self.assertEqual(self.count(), 3)
        self.issue.assert_not_called()

    def test_no_race_between_distinct_brokers(self):
        gate = Barrier(2)
        def compete(n):
            service = self.service()
            gate.wait(timeout=10)
            self.refusal(service, self.frame(replace(self.msg, nonce=str(n)*64)))
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(compete, [1, 2]))
        self.assertEqual(self.count(), 1)
        self.issue.assert_called_once()

    def test_missing_or_locked_store(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("BEGIN IMMEDIATE")
            self.refusal(self.service())
        self.assertEqual(self.count(), 0)
        service = self.service()
        self.path.unlink()
        self.refusal(service)
        self.assertFalse(self.path.exists())
        self.issue.assert_not_called()

    def test_no_reinitialization_or_rearming(self):
        self.assertTrue(self.service()._consume(self.msg))
        with self.assertRaises(FileExistsError):
            b.initialize(self.path, self.binding)
        with closing(sqlite3.connect(self.path)) as db:
            for statement in ("DELETE FROM spent", "UPDATE spent SET tick=9", "DELETE FROM policy"):
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute(statement)
                db.rollback()
        self.assertEqual(self.count(), 1)

    def test_commit_error_prevents_issuance(self):
        connect = sqlite3.connect
        class FailedCommit(sqlite3.Connection):
            def __exit__(self, *args):
                self.rollback()
                raise sqlite3.OperationalError("offline commit failure")
        with patch.object(sqlite3, "connect", lambda *a, **kw:
                          connect(*a, **kw, factory=FailedCommit)):
            self.refusal(self.service())
        self.issue.assert_not_called()
        self.assertEqual(self.count(), 0)

    def test_process_recreation_still_rejects_spent_role(self):
        self.assertTrue(self.service()._consume(self.msg))
        code = """
import sys
sys.path[:0] = sys.argv[2:]
from test_broker_boundary import BrokerCases, replace, Path
case = BrokerCases()
try:
    case.setUp()
    case.path = Path(sys.argv[1])
    case.refusal(case.service(), case.frame(replace(case.msg, nonce="f"*64)))
    case.issue.assert_not_called()
    case.assertEqual(case.count(), 1)
finally:
    case.doCleanups()
"""
        subprocess.run([sys.executable, "-IB", "-c", code, str(self.path),
                        str(Path(__file__).resolve().parent),
                        str(Path(b.__file__).resolve().parents[1]),
                        str(Path(c.__file__).resolve().parents[1])],
                       check=True, timeout=20)
