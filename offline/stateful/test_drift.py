"""Cross-check independent observations against state after an apparent success."""
import unittest
from dataclasses import replace

from offline.receipts import incident as r8
from offline.containment.workflow import Delivery
from offline.stateful.readback import Sample, Quality
from offline.stateful import test_readback as fixtures
from offline.stateful.test_readback import request, positive


class Drift(unittest.TestCase):
    setUp = fixtures.Cases.setUp
    open = fixtures.Cases.open


def drift_case(domain, kind, field):
    def run(self):
        first = request(domain, kind)
        second = replace(first, issued=104, cycle=2, sequence=2)
        third = replace(first, issued=110, cycle=3, sequence=3)
        sim = self.open(first, second, third)
        if kind == "bearer":
            sim.seed(first, **positive(first))
        result = sim.run(first, start=100, read_at=102)
        self.assertIs(result.state, r8.State.CONFIRMED)
        before = sim.db.execute("SELECT count(*) FROM events").fetchone()
        rule = r8.SCHEMAS[kind][field]
        sim.seed(first, **{field: 1 if rule == 0 else rule[1]})
        # Even two agreeing optimistic observations cannot override contrary state.
        stale = tuple(Sample(second, second.resource, source, 106,
                             tuple(positive(second).items()))
                      for source in ("primary", "audit"))
        result = sim.run(second, start=104, read_at=106, samples=stale)
        self.assertIs(result.delivery, Delivery.READ_ONLY)
        self.assertIs(result.quality, Quality.CONFLICT)
        self.assertIs(result.state, r8.State.UNKNOWN)
        self.assertIs(sim.ledger.status(*first.key, cycle=1), r8.State.UNKNOWN)
        result = sim.run(third, start=110, read_at=111)
        self.assertIs(result.state, r8.State.INVALIDATED)
        self.assertEqual(sim.db.execute("SELECT count(*) FROM events").fetchone(), before)
    return run


for role in r8.DOMAINS:
    for kind, rules in r8.SCHEMAS.items():
        for field in rules:
            setattr(Drift, f"test_{role}_{kind}_{field}", drift_case(role, kind, field))

