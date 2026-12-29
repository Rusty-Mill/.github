"""Real child exits against disposable files. No provider or host access."""
from dataclasses import replace
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from offline.containment.workflow import Delivery, steps
from offline.receipts import incident as r8
from offline.recovery.coordinator import Fenced, Writer, initialize
from offline.stateful.readback import Fault, Simulator
from offline.stateful.test_readback import request


CHILD = """
import os
import sys
from dataclasses import replace
from offline.receipts import incident as r8
from offline.recovery.coordinator import Writer, _TrackedSimulator
from offline.stateful.test_readback import request

root, point = sys.argv[1:]
req = request("Host", "key")
if point == "higher":
    req = replace(req, cycle=2, sequence=2, issued=105)
def die(*args, **kwargs):
    os._exit(73)

if point == "reserved":
    _TrackedSimulator._send = die
elif point == "effect":
    _TrackedSimulator.fields_original = _TrackedSimulator.fields
    def fields(self, q):
        if not self.db.in_transaction:
            die()
        return self.fields_original(q)
    _TrackedSimulator.fields = fields
elif point in ("proof", "higher"):
    r8.Ledger.observe = die
elif point == "opened":
    original = r8.Ledger._history
    def history(self, key, now):
        if self._latest(req.attempt):
            die()
        return original(self, key, now)
    r8.Ledger._history = history
elif point == "uncommitted":
    original = r8.Ledger._append
    def append(self, table, row):
        original(self, table, row)
        if table == "links":
            die()
    r8.Ledger._append = append
elif point == "linked":
    r8.Ledger.status = die
Writer(root, [req]).run(req, read_at=req.issued + 1)
"""


class Cases(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "fixture"
        initialize(self.root)
        self.q = request("Host", "key")

    def crash(self, point):
        child = subprocess.run([sys.executable, "-B", "-c", CHILD, str(self.root), point],
                               cwd=Path(__file__).resolve().parents[2], timeout=30)
        self.assertEqual(child.returncode, 73)

    def test_takeover_before_run_and_before_inspection(self):
        old = Writer(self.root, [self.q])
        new = Writer(self.root, [self.q])
        with self.assertRaises(Fenced):
            old.run(self.q, read_at=101)
        with self.assertRaises(Fenced):
            old.inspect(self.q, now=200)
        self.assertIsNone(new.inspect(self.q, now=100))
        self.assertIs(new.run(self.q, read_at=101).state, r8.State.CONFIRMED)

    def test_busy_until_final_status(self):
        w = Writer(self.root, [self.q])
        original = r8.Ledger.status
        def contested(ledger, *args, **kwargs):
            with self.assertRaisesRegex(sqlite3.OperationalError, "locked"):
                Writer(self.root, [])
            return original(ledger, *args, **kwargs)
        with patch.object(r8.Ledger, "status", contested):
            self.assertIs(w.run(self.q, read_at=102).state, r8.State.CONFIRMED)
        Writer(self.root, [])
        with self.assertRaises(Fenced):
            w.inspect(self.q, now=103)

    def test_other_process_cannot_take_over_after_effect(self):
        contender = """
import sqlite3
import sys
from offline.recovery.coordinator import Writer
try:
    Writer(sys.argv[1], [])
except sqlite3.OperationalError as exc:
    if exc.sqlite_errorcode == sqlite3.SQLITE_BUSY:
        sys.exit(0)
    raise
sys.exit(1)
"""
        original = Simulator._send
        def contested(sim, req, fault):
            delivery = original(sim, req, fault)
            subprocess.run([sys.executable, "-B", "-c", contender, str(self.root)],
                           cwd=Path(__file__).resolve().parents[2], timeout=30, check=True)
            return delivery
        with patch.object(Simulator, "_send", contested):
            result = Writer(self.root, [self.q]).run(self.q, read_at=101)
        self.assertIs(result.state, r8.State.CONFIRMED)

    def test_recovery_observes_drift_after_committed_receipt(self):
        self.crash("linked")
        # External fixture change while there is no active writer.
        sim = Simulator((self.root / "ledger", self.root / "witness"),
                        self.root / "provider", [])
        try:
            sim.seed(self.q, state="enabled")
        finally:
            sim.close()
        q = replace(self.q, cycle=2, sequence=2, issued=102)
        w = Writer(self.root, [q])
        result = w.run(q, read_at=103)
        self.assertIs(result.delivery, Delivery.READ_ONLY)
        self.assertIs(result.state, r8.State.INVALIDATED)
        self.assertEqual(w.inspect(q, now=104).events, (("disable", 1),))

    def test_higher_marker_survives_before_ledger(self):
        Writer(self.root, [self.q]).run(self.q, read_at=101)
        self.crash("higher")
        second = replace(self.q, cycle=2, sequence=2, issued=107)
        third = replace(second, cycle=3)
        progress = Writer(self.root, []).inspect(self.q, now=107)
        self.assertEqual((progress.attempted_cycle, progress.linked_cycle,
                          progress.next_sequence), (2, 1, 2))
        with self.assertRaises(ValueError):
            Writer(self.root, [second]).run(second, read_at=108)
        result = Writer(self.root, [third]).run(third, read_at=108)
        self.assertIs(result.delivery, Delivery.READ_ONLY)
        self.assertIs(result.state, r8.State.CONFIRMED)

    def test_unapproved_or_misbound(self):
        Writer(self.root, [self.q]).run(self.q, read_at=101)
        q = replace(self.q, cycle=2, sequence=2, issued=102)
        for other in (replace(q, domain="Target"), replace(q, attempt="Other"),
                      replace(q, incident="Other"), replace(q, kind="network")):
            with self.assertRaises(ValueError):
                Writer(self.root, [q]).run(other, read_at=102)
            with self.assertRaises(ValueError):
                Writer(self.root, [other]).run(other, read_at=102)
        self.assertEqual(Writer(self.root, []).inspect(q, now=102).attempted_cycle, 1)

    def test_clock_and_verification_faults(self):
        self.crash("proof")
        w = Writer(self.root, [])
        with self.assertRaises(ValueError):
            w.inspect(self.q, now=100)
        with self.assertRaises(Fenced):
            w.inspect(self.q, now=101)
        q = replace(self.q, cycle=2, issued=102)
        w = Writer(self.root, [q])
        w.run(q, read_at=102)
        with patch.object(Simulator, "_verify", side_effect=OSError):
            with self.assertRaises(OSError):
                w.inspect(q, now=103)
        with self.assertRaises(Fenced):
            w.inspect(q, now=104)

    def test_witness_divergence(self):
        Writer(self.root, [self.q]).run(self.q, read_at=101)
        db = sqlite3.connect(self.root / "witness")
        try:
            with db:
                db.execute("INSERT INTO ticks VALUES(102)")
        finally:
            db.close()
        with self.assertRaises(ValueError):
            Writer(self.root, []).inspect(self.q, now=103)

    def test_rejected_sequence_consumes_cycle(self):
        Writer(self.root, [self.q]).run(self.q, read_at=101)
        bad = replace(self.q, cycle=2, issued=102)
        result = Writer(self.root, [bad]).run(bad, read_at=102)
        self.assertIs(result.state, r8.State.UNKNOWN)
        p = Writer(self.root, []).inspect(bad, now=103)
        self.assertEqual((p.attempted_cycle, p.linked_cycle, p.next_sequence), (2, 1, 2))

    def test_interrupted_partial_plan(self):
        q = request("Target", "service")
        w = Writer(self.root, [q])
        send = Simulator._send
        def interrupt(sim, req, fault):
            return send(sim, req, (steps(req)[0], Fault.INTERRUPT))
        with patch.object(Simulator, "_send", interrupt):
            with self.assertRaises(InterruptedError):
                w.run(q, read_at=101)
        with self.assertRaises(Fenced):
            w.inspect(q, now=102)
        later = replace(q, cycle=2, issued=103)
        w = Writer(self.root, [later])
        result = w.run(later, read_at=103)
        self.assertIs(result.state, r8.State.INVALIDATED)
        self.assertEqual(w.inspect(q, now=104).events, ((steps(q)[0], 1),))


def crash_case(point):
    def test(self):
        self.crash(point)
        progress = Writer(self.root, []).inspect(self.q, now=102)
        linked = int(point == "linked")
        self.assertEqual((progress.attempted_cycle, progress.linked_cycle,
                          progress.next_sequence), (1, linked, linked + 1))
        self.assertEqual(progress.events, () if point == "reserved" else (("disable", 1),))
        replay = replace(self.q, issued=103)
        with self.assertRaises(ValueError):
            Writer(self.root, [replay]).run(replay, read_at=104)
        later = replace(replay, cycle=2, sequence=linked+1)
        w = Writer(self.root, [later])
        result = w.run(later, read_at=105)
        self.assertIs(result.delivery, Delivery.READ_ONLY)
        expected = r8.State.INVALIDATED if point == "reserved" else r8.State.CONFIRMED
        self.assertIs(result.state, expected)
        self.assertEqual(w.inspect(later, now=106).events, progress.events)
    return test


def binding_case(domain, kind):
    def test(self):
        q = request(domain, kind)
        first = Writer(self.root, [q]).run(q, read_at=101)
        later = replace(q, cycle=2, sequence=2, issued=102)
        w = Writer(self.root, [later])
        before = w.inspect(q, now=102)
        result = w.run(later, read_at=103)
        self.assertIs(result.delivery, Delivery.READ_ONLY)
        self.assertIs(result.state, first.state)
        self.assertEqual(w.inspect(q, now=104).events, before.events)
    return test


for point in ("reserved", "effect", "proof", "opened", "uncommitted", "linked"):
    setattr(Cases, "test_crash_" + point, crash_case(point))
for domain in r8.DOMAINS:
    for kind in r8.ACTIONS:
        setattr(Cases, f"test_{domain}_{kind}", binding_case(domain, kind))
