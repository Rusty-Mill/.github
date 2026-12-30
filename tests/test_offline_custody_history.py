"""Disposable local history exercises for the four pinned custody fixtures."""
from contextlib import closing
from dataclasses import replace
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from offline.custody import history as h
from offline.custody.review import Event, Record, Result
from test_offline_custody_manifest import case, trace


class HistoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def init(self, domain="Host", name=None):
        root = self.root / (name or domain)
        h.initialize(root, domain)
        return root

    def assess(self, root, domain="Host", version=1, **updates):
        data = case(domain, version)
        args = {key: data[key] for key in ("evidence", "launcher", "service", "now")}
        rev = h.inspect(root, domain).revision
        return h.assess(root, domain, rev, **(args | updates))

    def test_reopen_and_trace(self):
        for domain in ("Host", "Target"):
            root = self.init(domain)
            for v in (1, 2):
                plan = case(domain, v)["plan"]
                self.assertIs(self.assess(root, domain, v, now=plan.start + 2),
                              Result.OWNER_REVIEW_ONLY)
                for i, item in enumerate(trace(plan)):
                    h.record(root, domain, h.inspect(root, domain).revision, item)
                    expected = Result.DISPOSAL_REVIEW_ONLY if i == 2 else Result.STOP_AND_RECONCILE
                    self.assertIs(self.assess(root, domain, v, now=item.tick), expected)
                self.assertEqual(h.inspect(root, domain).history, trace(plan))
                self.assertIs(self.assess(root, domain, v, now=plan.material_end),
                              Result.RETIRE_VERSION)
                if v == 1:
                    h.replace_retired(root, domain, h.inspect(root, domain).revision, 60)

    def test_loss_and_superseded_plan(self):
        for domain in ("Host", "Target"):
            root = self.init(domain)
            old = case(domain)["plan"]
            h.record(root, domain, 1, Record(old, Event.MATERIAL_LOST, "Nano", 12))
            self.assertIs(self.assess(root, domain, launcher=None), Result.RETIRE_VERSION)
            state = h.replace_retired(root, domain, 3, 60)
            self.assertEqual(state.prior, (old,))
            with self.assertRaises(h.Halt):
                self.assess(root, domain)
            self.assertIs(self.assess(root, domain, now=66), Result.DEFER)
            with self.assertRaises(h.Halt):
                h.record(root, domain, 5, replace(trace(old)[0], tick=67))
            self.assertIs(self.assess(root, domain, 2), Result.OWNER_REVIEW_ONLY)

    def test_replacement_guards(self):
        root = self.init()
        with self.assertRaises(h.Halt):
            h.replace_retired(root, "Host", 1, 60)
        self.assertIs(self.assess(root, now=50), Result.RETIRE_VERSION)
        for tick in (49, 59, 70):
            with self.assertRaises(h.Halt):
                h.replace_retired(root, "Host", 2, tick)
        h.replace_retired(root, "Host", 2, 60)
        self.assertIs(self.assess(root, version=2, now=100), Result.RETIRE_VERSION)
        with self.assertRaises(h.Halt):
            h.replace_retired(root, "Host", 4, 110)

    def test_watermark_survives_refusal(self):
        root = self.init()
        self.assertIs(self.assess(root, evidence=()), Result.DEFER)
        with self.assertRaises(h.Halt):
            self.assess(root, now=15)
        self.assertIs(self.assess(root, now=30), Result.STOP_AND_RECONCILE)
        with self.assertRaises(h.Halt):
            self.assess(root)

    def test_adverse_observations_preserved(self):
        item = trace(case()["plan"])[0]
        for i, bad in enumerate((replace(item, actor="other"), replace(item, event=Event.UNKNOWN),
                                 replace(item, event=Event.DISPOSAL_REPORTED), item)):
            root = self.init(name=str(i))
            h.record(root, "Host", 1, bad)
            for n, row in enumerate(trace(item.plan), 2):
                h.record(root, "Host", n, row)
            self.assertIs(self.assess(root), Result.STOP_AND_RECONCILE)

    def test_writer_fence(self):
        root = self.init()
        with h.locked(root, "Host"):
            with self.assertRaises(sqlite3.OperationalError):
                h.record(root, "Host", 1, trace(case()["plan"])[0])
        self.assess(root)
        for revision in (True, 1, 2.0, 3):
            with self.assertRaises(h.Halt):
                h.replace_retired(root, "Host", revision, 60)
        with self.assertRaises(h.Halt):
            h.record(root, "Host", 1, replace(trace(case()["plan"])[0], tick=17))
        self.assertEqual(h.inspect(root, "Host").revision, 2)

    def test_scope_and_types(self):
        root = self.init()
        with self.assertRaises(h.Halt):
            h.inspect(root, "Target")
        for tick in (True, 12.0, None):
            with self.assertRaises(h.Halt):
                self.assess(root, now=tick)
        for plan in (case("Target")["plan"], replace(case()["plan"], version=True)):
            with self.assertRaises(h.Halt):
                h.record(root, "Host", 1, trace(plan)[0])

    def test_one_store_rollback(self):
        for role in ("journal", "witness"):
            root = self.init(name=role)
            old = (root / role).read_bytes()
            self.assess(root, now=50)
            (root / role).write_bytes(old)
            with self.assertRaises(h.Halt):
                self.assess(root)

    def test_matching_revision_different_content(self):
        root = self.init()
        self.assess(root)
        with closing(h.connect(root / "journal")) as db:
            db.execute("UPDATE log SET tick=15 WHERE seq=2")
            db.commit()
        with self.assertRaises(h.Halt):
            self.assess(root)

    def test_commit_interruption(self):
        root = self.init()
        def interrupt(db):
            db.commit()
            raise InterruptedError
        with patch.object(h, "_commit", interrupt), self.assertRaises(InterruptedError):
            self.assess(root)
        with self.assertRaises(h.Halt):
            self.assess(root)

    def test_missing_and_reinitialization(self):
        root = self.init()
        (root / "witness").unlink()
        with self.assertRaises(sqlite3.OperationalError):
            self.assess(root)
        with self.assertRaises(FileExistsError):
            h.initialize(root, "Host")
        self.assertFalse((root / "witness").exists())

    def test_joint_restore_is_outside_model(self):
        root = self.init()
        saved = {path: path.read_bytes() for path in root.iterdir()}
        self.assertIs(self.assess(root, now=50), Result.RETIRE_VERSION)
        for path, data in saved.items():
            path.write_bytes(data)
        self.assertIs(self.assess(root), Result.OWNER_REVIEW_ONLY)
