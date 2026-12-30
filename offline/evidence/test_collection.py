"""Disposable evidence collection, reconciliation and recovery tests."""
from contextlib import closing
from dataclasses import replace
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from offline.containment.workflow import Delivery
from offline.evidence import collection as evidence
from offline.receipts import incident as r8
from offline.recovery import coordinator
from offline.stateful.readback import Quality, Simulator
from offline.stateful.test_readback import positive, request


class Cases(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "fixture"
        evidence.initialize(self.root)
        self.q = request("Host", "key")

    def record(self, req, fn, fields=None, sampled=101, delivered=None):
        fn(self.root, req, sampled=sampled,
           delivered=sampled if delivered is None else delivered,
           fields=positive(req) if fields is None else fields)

    def pair(self, req, fields=None, at=101):
        self.record(req, evidence.record_primary, fields, at)
        self.record(req, evidence.record_audit, fields, at)

    def execute(self, req, at=101):
        return evidence.EvidenceWriter(self.root, [req]).run(req, read_at=at)

    def test_empty_has_no_fallback(self):
        result = self.execute(self.q)
        self.assertEqual(result.received, ())
        self.assertIs(result.quality, Quality.MISSING)
        self.assertIs(result.state, r8.State.UNKNOWN)

    def test_profiles_cannot_mix(self):
        with self.assertRaises(ValueError):
            coordinator.Writer(self.root, [self.q])
        other = self.root.parent / "original"
        coordinator.initialize(other)
        with self.assertRaises(ValueError):
            evidence.EvidenceWriter(other, [self.q])

    def test_both_agree_but_provider_differs(self):
        self.pair(self.q, {"state": "enabled"})
        result = self.execute(self.q)
        self.assertIs(result.quality, Quality.CONFLICT)
        self.assertIs(result.state, r8.State.UNKNOWN)

    def test_contradiction(self):
        self.record(self.q, evidence.record_primary)
        self.record(self.q, evidence.record_audit, {"state": "enabled"})
        result = self.execute(self.q)
        self.assertIs(result.quality, Quality.CONFLICT)
        self.assertIs(result.state, r8.State.UNKNOWN)

    def test_no_union_of_partial_reports(self):
        q = request("Target", "network")
        fields = positive(q)
        first = next(iter(fields))
        self.record(q, evidence.record_primary, {first: fields.pop(first)})
        self.record(q, evidence.record_audit, fields)
        result = self.execute(q)
        self.assertIs(result.quality, Quality.PARTIAL)
        self.assertIs(result.state, r8.State.UNKNOWN)

    def test_full_request_binding(self):
        self.record(self.q, evidence.record_primary)
        for changes in (dict(domain="Target"), dict(kind="network"), dict(incident="X"),
                        dict(attempt="Other"), dict(cycle=2), dict(issued=101)):
            self.record(replace(self.q, **changes), evidence.record_audit)
        result = self.execute(self.q)
        self.assertIs(result.state, r8.State.UNKNOWN)
        self.assertEqual([s.source for s in result.received], ["primary"])

    def test_timing_and_duplicate_refusal(self):
        for tick in (True, -1, 2**63, 101.0):
            with self.assertRaises(ValueError):
                self.record(self.q, evidence.record_primary, sampled=tick)
        with self.assertRaises(ValueError):
            self.record(self.q, evidence.record_audit, delivered=100)
        self.pair(self.q)
        for fn in (evidence.record_primary, evidence.record_audit):
            with self.assertRaises(sqlite3.IntegrityError):
                self.record(self.q, fn, {"state": "enabled"})
        self.assertIs(self.execute(self.q).state, r8.State.CONFIRMED)

    def test_cross_fixture(self):
        other = self.root.parent / "other"
        evidence.initialize(other)
        self.pair(self.q)
        evidence.record_audit(other, self.q, sampled=101, delivered=101,
                              fields=positive(self.q))
        (other / "audit").replace(self.root / "audit")
        with self.assertRaises(ValueError):
            self.execute(self.q)

    def test_swapped_source(self):
        self.pair(self.q)
        shutil.copyfile(self.root / "primary", self.root / "audit")
        with self.assertRaises(ValueError):
            self.execute(self.q)

    def test_store_fault_burns_higher_intent(self):
        self.pair(self.q)
        self.assertIs(self.execute(self.q).state, r8.State.CONFIRMED)
        later = replace(self.q, cycle=2, sequence=2, issued=102)
        self.pair(later, at=103)
        w = evidence.EvidenceWriter(self.root, [later])
        audit = self.root / "audit"
        backup = audit.rename(self.root / "detached")
        with self.assertRaises(sqlite3.OperationalError):
            w.run(later, read_at=103)
        self.assertFalse(audit.exists())
        backup.rename(audit)
        with self.assertRaises(coordinator.Fenced):
            w.inspect(later, now=104)
        p = evidence.EvidenceWriter(self.root, []).inspect(later, now=104)
        self.assertEqual((p.attempted_cycle, p.linked_cycle, p.next_sequence), (2, 1, 2))
        third = replace(later, cycle=3, issued=105)
        self.pair(third, at=106)
        result = self.execute(third, 106)
        self.assertIs(result.delivery, Delivery.READ_ONLY)
        self.assertIs(result.state, r8.State.CONFIRMED)

    def test_broken_audit_never_authorizes_actions(self):
        self.pair(self.q)
        with closing(sqlite3.connect(self.root / "audit")) as db, db:
            db.execute("DELETE FROM entries")
        with self.assertRaises(ValueError):
            self.execute(self.q)
        self.assertIsNone(evidence.EvidenceWriter(self.root, []).inspect(self.q, now=102))

    def test_fenced_collection(self):
        self.pair(self.q)
        old = evidence.EvidenceWriter(self.root, [self.q])
        current = evidence.EvidenceWriter(self.root, [self.q])
        with self.assertRaises(coordinator.Fenced):
            old.run(self.q, read_at=101)
        original = evidence._read
        def contested(*args):
            with self.assertRaises(sqlite3.OperationalError):
                evidence.EvidenceWriter(self.root, [])
            with self.assertRaises(sqlite3.OperationalError):
                self.record(replace(self.q, cycle=2), evidence.record_audit)
            return original(*args)
        with patch.object(evidence, "_read", contested):
            self.assertIs(current.run(self.q, read_at=101).state, r8.State.CONFIRMED)

    def test_evidence_does_not_confer_approval(self):
        self.pair(self.q)
        w = evidence.EvidenceWriter(self.root, [])
        with self.assertRaises(ValueError):
            w.run(self.q, read_at=101)

    def test_adverse_drift_is_independent(self):
        self.pair(self.q)
        self.assertIs(self.execute(self.q).state, r8.State.CONFIRMED)
        # External drift between operations in a quiescent fixture.
        with closing(Simulator((self.root / "ledger", self.root / "witness"),
                               self.root / "provider", [])) as sim:
            sim.seed(self.q, state="enabled")
        later = replace(self.q, cycle=2, sequence=2, issued=102)
        self.pair(later, {"state": "enabled"}, 103)
        result = self.execute(later, 103)
        self.assertIs(result.state, r8.State.INVALIDATED)
        self.assertIs(result.delivery, Delivery.READ_ONLY)


def interruption(source, mode):
    def test(self):
        q = self.q
        self.pair(q)
        self.assertIs(self.execute(q).state, r8.State.CONFIRMED)
        second = replace(q, cycle=2, sequence=2, issued=102)
        for name, fn in (("primary", evidence.record_primary), ("audit", evidence.record_audit)):
            if name != source:
                self.record(second, fn, sampled=103)
            elif mode == "stale":
                self.record(second, fn, sampled=102, delivered=103)
            elif mode == "late":
                self.record(second, fn, sampled=103, delivered=104)
            elif mode == "future":
                self.record(second, fn, sampled=104)
        result = self.execute(second, 103)
        self.assertIs(result.state, r8.State.UNKNOWN)
        self.assertIs(result.quality, Quality.TIME if mode == "stale" else Quality.PARTIAL)
        third = replace(q, cycle=3, sequence=3, issued=104)
        self.pair(third, at=105)
        writer = evidence.EvidenceWriter(self.root, [third])
        before = writer.inspect(q, now=104)
        self.assertEqual((before.attempted_cycle, before.linked_cycle), (2, 2))
        result = writer.run(third, read_at=105)
        self.assertIs(result.state, r8.State.CONFIRMED)
        self.assertIs(result.delivery, Delivery.READ_ONLY)
        self.assertEqual(writer.inspect(q, now=106).events, before.events)
    return test


def agreement(domain, kind):
    def test(self):
        q = request(domain, kind)
        if kind == "bearer":
            with closing(Simulator((self.root / "ledger", self.root / "witness"),
                                   self.root / "provider", [])) as sim:
                sim.seed(q, **positive(q))
        self.pair(q)
        result = self.execute(q)
        self.assertIs(result.state, r8.State.CONFIRMED)
        self.assertEqual([(s.source, s.sampled) for s in result.received],
                         [("primary", 101), ("audit", 101)])
    return test


for source in ("primary", "audit"):
    for mode in ("missing", "stale", "late", "future"):
        setattr(Cases, f"test_{source}_{mode}", interruption(source, mode))
for domain in r8.DOMAINS:
    for kind in r8.ACTIONS:
        setattr(Cases, f"test_{domain}_{kind}", agreement(domain, kind))
