"""Recovery exercises with a simulated separately retained authority."""
from contextlib import closing
from dataclasses import replace
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from offline.custody import anchor as a, history as h
from offline.custody.review import Event, Record, Result
from test_offline_custody_manifest import case, trace


def save(directory):
    return {path: path.read_bytes() for path in directory.iterdir()}


def restore(saved):
    for path, body in saved.items():
        path.write_bytes(body)


def assess(scope, revision, version=1, **updates):
    data = case(scope.domain, version)
    args = {key: data[key] for key in ("now", "launcher", "service", "evidence")}
    return a.assess(scope, revision, **(args | updates))


class AnchorTests(unittest.TestCase):
    def fixture(self, domain="Host"):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        scope = a.Scope(root / "local", root / "retained", domain, 71)
        a.initialize(scope)
        return scope

    def test_reopen_across_versions(self):
        for domain in ("Host", "Target"):
            scope = self.fixture(domain)
            for version in (1, 2):
                plan = case(domain, version)["plan"]
                rev = a.inspect(scope).revision
                self.assertIs(assess(scope, rev, version, now=plan.start + 2),
                              Result.OWNER_REVIEW_ONLY)
                for row in trace(plan):
                    a.record(scope, a.inspect(scope).revision, row)
                self.assertEqual(a.inspect(scope).history, trace(plan))
                self.assertIs(assess(scope, rev + 4, version), Result.DISPOSAL_REVIEW_ONLY)
                self.assertIs(assess(scope, rev + 5, version, now=plan.material_end),
                              Result.RETIRE_VERSION)
                if version == 1:
                    self.assertEqual(a.replace_retired(scope, rev + 6, 60).prior, (plan,))
                else:
                    with self.assertRaises(h.Halt):
                        a.replace_retired(scope, rev + 6, 120)

    def test_joint_local_rollback_after_loss_or_replacement(self):
        for domain in ("Host", "Target"):
            for replaced in (False, True):
                scope = self.fixture(domain)
                old = save(scope.local)
                plan = case(domain)["plan"]
                a.record(scope, 1, Record(plan, Event.MATERIAL_LOST, "Nano", 13))
                self.assertIs(assess(scope, 2, launcher=None), Result.RETIRE_VERSION)
                if replaced:
                    a.replace_retired(scope, 3, 60)
                restore(old)
                self.assertEqual(h.inspect(scope.local, domain).revision, 1)
                with self.assertRaises(h.Halt):
                    assess(scope, 1)
                with self.assertRaises(h.Halt):
                    a.inspect(scope)

    def test_restored_checkpoint_alone(self):
        scope = self.fixture()
        old = save(scope.retained)
        self.assertIs(assess(scope, 1, evidence=()), Result.DEFER)
        restore(old)
        with self.assertRaises(h.Halt):
            assess(scope, 2)

    def test_same_revision_watermark_and_tip_different_prefix(self):
        scope = self.fixture()
        plan = case()["plan"]
        a.record(scope, 1, Record(plan, Event.MATERIAL_LOST, "Nano", 13))
        self.assertIs(assess(scope, 2), Result.RETIRE_VERSION)
        for path in scope.local.iterdir():
            with closing(h.connect(path)) as db:
                db.execute("UPDATE log SET kind='clock', actor='' WHERE seq=2")
                db.commit()
        self.assertFalse(h.inspect(scope.local, "Host").retired)
        with self.assertRaises(h.Halt):
            assess(scope, 3)

    def test_scope_and_boundary_swap(self):
        scope = self.fixture()
        other = self.fixture("Target")
        for altered in (replace(scope, generation=72), replace(scope, generation=True),
                        replace(scope, retained=other.retained), replace(scope, local=other.local),
                        replace(scope, retained=scope.local / "sub"), replace(scope, local=scope.retained)):
            with self.assertRaises(h.Halt):
                a.inspect(altered)

    def test_missing_or_busy_authority(self):
        scope = self.fixture()
        path = scope.retained / "checkpoint"
        with closing(h.connect(path)) as db:
            db.execute("BEGIN IMMEDIATE")
            with self.assertRaises(sqlite3.OperationalError):
                assess(scope, 1)
        path.unlink()
        with self.assertRaises(sqlite3.OperationalError):
            assess(scope, 1)
        with self.assertRaises(FileExistsError):
            a.initialize(scope)
        self.assertFalse(path.exists())

    def test_commit_boundaries(self):
        for count in range(4):
            scope = self.fixture()
            calls = []

            def interrupt(store):
                if len(calls) == count:
                    raise InterruptedError
                store.commit()
                calls.append(store)
                if len(calls) == 3:
                    raise InterruptedError

            with patch.object(a, "_commit", interrupt), self.assertRaises(InterruptedError):
                assess(scope, 1, now=50)
            if count in (1, 2):
                with self.assertRaises(h.Halt):
                    a.inspect(scope)
                if count == 1:
                    self.assertEqual(h.inspect(scope.local, "Host").revision, 1)
            elif count == 0:
                self.assertEqual(a.inspect(scope).revision, 1)
            else:
                self.assertTrue(a.inspect(scope).retired)
                with self.assertRaises(h.Halt):
                    assess(scope, 1)

    def test_stale_and_invalid_inputs(self):
        scope = self.fixture()
        self.assertIs(assess(scope, 1, now=30), Result.STOP_AND_RECONCILE)
        for rev, tick in ((2, 16), (1, 31), (True, 31), (2.0, 31), (2, True)):
            with self.assertRaises(h.Halt):
                assess(scope, rev, now=tick)
        with self.assertRaises(h.Halt):
            a.replace_retired(scope, 2, 60)
        with self.assertRaises(h.Halt):
            a.record(scope, 2, Record(case("Target")["plan"], Event.UNKNOWN, "Nano", 31))
        self.assertEqual(a.inspect(scope).revision, 2)

    def test_total_rollback_remains_outside_contract(self):
        scope = self.fixture()
        old = save(scope.local) | save(scope.retained)
        self.assertIs(assess(scope, 1, now=50), Result.RETIRE_VERSION)
        restore(old)
        self.assertIs(assess(scope, 1), Result.OWNER_REVIEW_ONLY)
