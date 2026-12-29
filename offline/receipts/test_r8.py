"""R8 request isolation and fault precedence. Run with test_r7.py via unittest discovery."""
import sqlite3
import unittest
from offline.receipts import test_r7 as base
from offline.receipts.incident import ReservationConflict, RecoveryRequired, State, DOMAINS, ACTIONS



# Reuse fixture setup only, without duplicating the generated R7 tests.
class Requests(unittest.TestCase):
    setUp=base.Tests.setUp
    open=base.Tests.open
    start=base.Tests.start
    raw=base.Tests.raw
    submit=base.Tests.submit

def make(d,k,mode):
    def run(self):
        key=d,"I",k
        self.start(key)
        self.now=101
        other=d,"Missing",k
        if mode=="clean":
            self.l.authorize=lambda *_: self.fail("unreserved request reached authorization")
            self.assertIs(self.l.observe(*other,b"{}",cycle=1),State.UNKNOWN)
            for op,attempt in [(key,"Other"),(other,d+k)]:
                with self.assertRaises(ReservationConflict):
                    self.l.reserve(*op,attempt)
            self.assertFalse(self.l.reserve(*key,d+k))
            for schema in ("main","witness"):
                for table in ("incidents","operations","journal","links","cycles"):
                    self.assertEqual(self.l.db.execute(f"SELECT count(*) FROM {schema}.{table}").fetchone(),(1,))
                self.assertEqual(self.l.db.execute(f"SELECT max(wall) FROM {schema}.ticks").fetchone(),(101,))
            self.assertIs(self.l.status(*key),State.CONFIRMED)
            self.assertTrue(self.l.reserve(*other,"Other"))
            return
        if mode in ("commitMissing","commitConflict"):
            self.l.db.set_authorizer(lambda code,a,*_: sqlite3.SQLITE_DENY
                if code==sqlite3.SQLITE_TRANSACTION and a=="COMMIT" else sqlite3.SQLITE_OK)
            with self.assertRaises(sqlite3.Error):
                if mode=="commitMissing":
                    self.l.observe(*other,b"{}",cycle=1)
                else:
                    self.l.reserve(*other,d+k)
            self.l.db.set_authorizer(None)
        elif mode=="mirror":
            self.l.db.execute("INSERT INTO witness.ticks VALUES(99)")
            with self.assertRaises(ValueError):
                self.l.observe(*other,b"{}",cycle=1)
        elif mode=="callback":
            original=self.l.verify
            raw=self.raw(key,2)
            def verify(domain,kind,data):
                if data==raw:
                    raise ValueError("trusted callback failed")
                return original(domain,kind,data)
            self.l.verify=verify
            with self.assertRaisesRegex(ValueError,"trusted callback"):
                self.submit(key,raw,2)
        elif mode=="unexpectedSQL":
            self.l.db.execute("CREATE TEMP TRIGGER fault BEFORE INSERT ON main.operations BEGIN SELECT RAISE(ABORT,'unexpected'); END")
            with self.assertRaises(sqlite3.IntegrityError):
                self.l.reserve(*other,"Other")
        with self.assertRaises(RecoveryRequired):
            self.l.status(*key)
    return run

for d in DOMAINS:
    for k in ACTIONS:
        for mode in "clean commitMissing commitConflict mirror callback unexpectedSQL".split():
            setattr(Requests,f"test_{d}_{k}_{mode}",make(d,k,mode))
