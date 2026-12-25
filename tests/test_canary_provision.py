import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from contextlib import closing

from canary import provision as p


class Migration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        directory = root / "ledger"
        self.enterContext(patch.object(p.h, "LEDGER", directory))
        self.enterContext(patch.multiple(p, LOCK=root / "writer.lock", GRANT=root / "grant.json",
                                        DB=directory / "reports.db", BACKUP=directory / "backup.db"))
        p.LOCK.touch()
        uid = os.getuid()
        self.enterContext(patch.object(p.h, "directory", lambda path: None))
        self.enterContext(patch.object(p.h, "trusted", lambda info, kind: None))
        with closing(p.h.admission.reports.ledger(directory, initialize=True)) as db:
            p.h.admission.reports.record(db, (1, 2, "schedule", "a"*40, 10, 42, "b"*40,
                                             "eligible"), lambda: True)
        self.enterContext(patch.multiple(os, **{name: lambda: 1012 for name in
                                               ("getuid","geteuid","getgid","getegid")}))
        original = Path.lstat

        def lstat(path):
            value = original(path)
            if path in (directory, p.DB, p.BACKUP) and value.st_uid == uid:
                fields = list(value)
                fields[4] = 1012
                return os.stat_result(fields)
            return value
        self.enterContext(patch.object(Path, "lstat", lstat))

    def test_once(self):
        digest = p.migrate()
        self.assertEqual(digest, p.verify_backup())
        self.assertTrue(p.ready())
        with self.assertRaises(ValueError):
            p.migrate()
        with closing(p.open_db()) as db:
            self.assertEqual(db.execute("SELECT state FROM reservations").fetchall(), [("reported",)])
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("DELETE FROM reports")

    def test_existing_backup(self):
        p.BACKUP.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            p.migrate()
        self.assertEqual(p.BACKUP.read_bytes(), b"keep")
        with closing(p.open_db()) as db:
            p.validate(db, False)

    def test_rollback_after_ddl(self):
        with patch.object(p, "verify_backup", side_effect=["first", "different"]):
            with self.assertRaises(ValueError):
                p.migrate()
        with closing(p.open_db()) as db:
            p.validate(db, False)

    def test_unresolved(self):
        with closing(p.open_db(True)) as db, db:
            db.execute("UPDATE reservations SET state='reserved'")
        with self.assertRaises(ValueError):
            p.migrate()
        self.assertFalse(p.BACKUP.exists())

    def test_schema_drift(self):
        with closing(p.open_db(True)) as db:
            db.execute("CREATE TABLE unexpected(x)")
        with self.assertRaises(ValueError):
            p.migrate()

    def test_no_grant(self):
        p.GRANT.touch()
        with self.assertRaises(ValueError):
            p.migrate()

    def test_contention(self):
        with p.guarded():
            with self.assertRaises(BlockingIOError):
                p.migrate()

    def test_existing_lock_preserved(self):
        before = p.LOCK.stat()
        with patch.multiple(os, getuid=lambda: 0, geteuid=lambda: 0):
            with self.assertRaises(FileExistsError):
                p.create_lock()
        self.assertTrue(os.path.samestat(before, p.LOCK.stat()))
