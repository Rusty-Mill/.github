"""Disposable integration checks for the two accepted offline paths."""
from dataclasses import replace
from itertools import product
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from offline.custody import anchor, composition as c, history, provenance
from offline.custody.review import Event, Record, Result
from test_offline_custody_provenance import prepared


def bind(point, data):
    return tuple(c.fixture_binding(
        point, side, data["now"], data["evidence"], data[side],
        data["statements"][i], data["proofs"][i], data["before"], data["after"])
        for i, side in enumerate(("launcher", "service")))


class CompositionTests(unittest.TestCase):
    def fixture(self, domain="Host", version=1, exposed=False, generation=17):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        scope = anchor.Scope(root / "local", root / "external", domain, generation)
        anchor.initialize(scope)
        if version == 2:
            anchor.assess(scope, 1, now=50, evidence=(), launcher=None, service=None)
            anchor.replace_retired(scope, 2, 60)
        data = prepared(domain, version, exposed)
        for item in data.pop("history"):
            anchor.record(scope, anchor.inspect(scope).revision, item)
        for field in ("plan", "watermark", "prior"):
            data.pop(field)
        point = c.checkpoint(scope)
        return scope, point.revision, dict(data, bindings=bind(point, data))

    def test_fresh_and_reopened(self):
        for domain, version, exposed in product(("Host", "Target"), (1, 2), (False, True)):
            scope, rev, data = self.fixture(domain, version, exposed)
            wanted = Result.DISPOSAL_REVIEW_ONLY if exposed else Result.OWNER_REVIEW_ONLY
            self.assertIs(c.assess(scope, rev, **data), wanted)
            with self.assertRaises(history.Halt):
                c.assess(scope, rev, **data)
            self.assertIs(c.assess(scope, rev + 1, **data), Result.STOP_AND_RECONCILE)
            data["bindings"] = bind(c.checkpoint(scope), data)
            self.assertIs(c.assess(scope, rev + 2, **data), wanted)

    def test_same_tip_different_accepted_prefix(self):
        left, _, data = self.fixture()
        right, _, _ = self.fixture()
        for scope, tick in ((left, 12), (right, 13)):
            for revision, now in enumerate((tick, 14), 1):
                anchor.assess(scope, revision, now=now, evidence=(), launcher=None, service=None)
        self.assertEqual(anchor.inspect(left), anchor.inspect(right))
        self.assertNotEqual(c.checkpoint(left), c.checkpoint(right))
        data["bindings"] = bind(c.checkpoint(left), data)
        self.assertIs(c.assess(right, 3, **data), Result.STOP_AND_RECONCILE)

    def test_generation_and_scope(self):
        for other in (dict(generation=18), dict(domain="Target")):
            scope, rev, data = self.fixture()
            _, _, foreign = self.fixture(**other)
            data["bindings"] = foreign["bindings"]
            self.assertIs(c.assess(scope, rev, **data), Result.STOP_AND_RECONCILE)

    def test_missing_swapped_or_partial_bindings(self):
        for mode in range(6):
            scope, rev, data = self.fixture(exposed=True)
            left, right = data["bindings"]
            data["bindings"] = (None, (left,), (right, left), (left, None),
                                (bytearray(left), right), (left, right + b"x"))[mode]
            self.assertIs(c.assess(scope, rev, **data), Result.STOP_AND_RECONCILE)

    def test_otherwise_valid_inputs_must_be_bound(self):
        for change in ("now", "evidence", "launcher", "service"):
            scope, rev, data = self.fixture()
            if change == "now":
                data["now"] += 1
            elif change == "evidence":
                first, *others = data["evidence"]
                data["evidence"] = (replace(first, expires=first.expires - 1), *others)
            else:
                i = int(change == "service")
                reading = replace(data[change], expires=data[change].expires - 1)
                data[change] = reading
                proofs = list(data["proofs"])
                _, proofs[i] = provenance.fixtures("Host", 1, change, reading.observed, reading.expires)
                data["proofs"] = tuple(proofs)
            self.assertIs(c.assess(scope, rev, **data), Result.STOP_AND_RECONCILE)
            data["bindings"] = bind(c.checkpoint(scope), data)
            self.assertIs(c.assess(scope, rev + 1, **data), Result.OWNER_REVIEW_ONLY)

    def test_matching_receipts_do_not_override_provenance(self):
        for field in ("before", "after", "statements", "proofs"):
            scope, rev, data = self.fixture("Target", 2)
            if field == "proofs":
                left, right = data[field]
                data[field] = (left, replace(right, status=b"obsolete"))
            elif field == "statements":
                data[field] = (b"unknown", data[field][1])
            else:
                data[field] = provenance.state("Target", 1)
            data["bindings"] = bind(c.checkpoint(scope), data)
            self.assertIs(c.assess(scope, rev, **data), Result.STOP_AND_RECONCILE)

    def test_incomplete_evidence_and_retirement(self):
        for exposed in (False, True):
            scope, rev, data = self.fixture(exposed=exposed)
            data.update(evidence=(), bindings=None)
            self.assertIs(c.assess(scope, rev, **data),
                          Result.STOP_AND_RECONCILE if exposed else Result.DEFER)
            data["proofs"] = None
            self.assertIs(c.assess(scope, rev + 1, **data), Result.STOP_AND_RECONCILE)
            data["now"] = 50
            self.assertIs(c.assess(scope, rev + 2, **data), Result.RETIRE_VERSION)
            self.assertTrue(anchor.inspect(scope).retired)

    def test_loss_after_capture(self):
        scope, rev, data = self.fixture()
        plan = anchor.inspect(scope).plan
        anchor.record(scope, rev, Record(plan, Event.MATERIAL_LOST, "Nano", 13))
        with self.assertRaises(history.Halt):
            c.assess(scope, rev, **data)
        self.assertIs(c.assess(scope, rev + 1, **data), Result.RETIRE_VERSION)

    def test_evaluation_under_lock_and_interruption(self):
        scope, rev, data = self.fixture()

        def interrupted(*args, **kwargs):
            with self.assertRaises(sqlite3.OperationalError):
                anchor.inspect(scope)
            raise InterruptedError

        with patch.object(provenance, "assess", interrupted), self.assertRaises(InterruptedError):
            c.assess(scope, rev, **data)
        self.assertEqual(c.checkpoint(scope).revision, rev)

    def test_commit_interruption(self):
        for stop in (1, 2, 3):
            scope, rev, data = self.fixture()
            committed = []

            def interrupt(store):
                store.commit()
                committed.append(store)
                if len(committed) == stop:
                    raise InterruptedError

            with patch.object(anchor, "_commit", interrupt), self.assertRaises(InterruptedError):
                c.assess(scope, rev, **data)
            with self.assertRaises(history.Halt):
                c.assess(scope, rev, **data)
            if stop == 3:
                self.assertIs(c.assess(scope, rev + 1, **data), Result.STOP_AND_RECONCILE)
            else:
                with self.assertRaises(history.Halt):
                    c.checkpoint(scope)
