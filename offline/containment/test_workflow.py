import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from offline.receipts import incident as r8
from offline.containment.workflow import (Delivery, OfflineWorkflow, Request, SyntheticAuthority,
                      SyntheticProvider, steps)


def request(kind, domain="Host"):
    return Request(domain, "Incident", kind, domain + kind, 1, 1, 100)


def good(kind):
    return {k: 0 if rule == 0 else rule[0] for k, rule in r8.SCHEMAS[kind].items()}


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.paths = [Path(tmp.name) / name for name in ("local", "mirror")]
        r8.initialize(*self.paths)

    def open(self, authority, provider):
        w = OfflineWorkflow(self.paths, authority, provider)
        self.addCleanup(w.ledger.db.close)
        return w

    def test_combined_outage(self):
        reqs = [request(k) for k in r8.ACTIONS]
        key, service, network, bearer = reqs
        a = SyntheticAuthority(reqs, {key: good("key"), network: good("network"),
                                     bearer: {"outstanding": 1}}, 100)
        p = SyntheticProvider(["fence-writers"])
        w = self.open(a, p)
        results = [w.run(r) for r in reqs]
        self.assertEqual([r.state.value for r in results],
                         ["confirmed", "unknown", "confirmed", "invalidated"])
        self.assertIs(results[1].delivery, Delivery.UNCERTAIN)
        self.assertIs(results[3].delivery, Delivery.READ_ONLY)
        self.assertEqual([x[2] for x in p.trace],
                         ["disable", "fence-writers", *steps(network)])
        self.assertFalse(results[1].observed)

    def test_binding(self):
        req = request("service")
        p = SyntheticProvider()
        a = SyntheticAuthority([req], {req: good("service")}, 100)
        w = self.open(a, p)
        for field, val in dict(incident="Else", attempt="Else", domain="Target",
                               kind="network", cycle=2, issued=99).items():
            self.assertIs(w.run(replace(req, **{field: val})).delivery, Delivery.REFUSED)
        a.now = 101
        self.assertIs(w.run(req).delivery, Delivery.REFUSED)
        self.assertFalse(p.trace)
        for bad in (replace(req, cycle=True), replace(req, version=2)):
            with self.assertRaises(ValueError):
                steps(bad)
        with self.assertRaises(ValueError):
            SyntheticAuthority([req, replace(req, attempt="New")], {}, 100)

    def test_interruption(self):
        req = request("network")
        later = replace(req, cycle=2, issued=101)
        a = SyntheticAuthority([req, later], {later: good("network")}, 100)
        p = SyntheticProvider(interrupt_after="associate-deny-only-A")
        w = self.open(a, p)
        with self.assertRaises(InterruptedError):
            w.run(req)
        w.ledger.db.close()
        reopened = self.open(a, p)
        self.assertIs(reopened.run(req).delivery, Delivery.REFUSED)
        self.assertIs(reopened.ledger.status(*req.key, cycle=1), r8.State.UNKNOWN)
        a.now = 101
        self.assertIs(reopened.run(later).state, r8.State.CONFIRMED)
        self.assertEqual(len(p.trace), 2)

    def test_mirror_failure(self):
        req = request("service")
        w = self.open(SyntheticAuthority([req], {}, 100), SyntheticProvider())
        w.ledger.db.execute("INSERT INTO witness.ticks VALUES(1)")
        for _ in range(2):
            self.assertIs(w.run(req).delivery, Delivery.RECOVERY)
        self.assertFalse(w.provider.trace)

    def test_two_handles(self):
        req = request("service")
        a = SyntheticAuthority([req], {req: good("service")}, 100)
        p = SyntheticProvider()
        first, second = self.open(a, p), self.open(a, p)
        self.assertIs(first.run(req).state, r8.State.CONFIRMED)
        self.assertIs(second.run(req).delivery, Delivery.REFUSED)
        self.assertIs(second.ledger.status(*req.key, cycle=1), r8.State.UNKNOWN)
        self.assertEqual(len(p.trace), len(steps(req)))


def lifecycle(domain, kind):
    def run(self):
        first = request(kind, domain)
        second = replace(first, issued=101, cycle=2, sequence=2)
        third = replace(first, issued=102, cycle=3, sequence=3)
        p = SyntheticProvider()
        a = SyntheticAuthority([first, second, third],
                               {first: good(kind), third: good(kind)}, 100)
        w = self.open(a, p)
        self.assertIs(w.run(first).state, r8.State.CONFIRMED)
        self.assertIs(w.run(first).delivery, Delivery.REFUSED)
        a.now = 101
        self.assertIs(w.run(second).state, r8.State.UNKNOWN)
        self.assertIs(w.ledger.status(*first.key, cycle=1), r8.State.UNKNOWN)
        self.assertIs(w.run(second).state, r8.State.DUPLICATE)
        a.now = 102
        self.assertIs(w.run(third).state, r8.State.CONFIRMED)
        self.assertEqual([x[1] for x in p.trace], [first.resource] * len(steps(first)))
    return run


def adverse(kind, field):
    def run(self):
        req = request(kind, "Target")
        rule = r8.SCHEMAS[kind][field]
        fields = good(kind) | {field: 1 if rule == 0 else rule[1]}
        w = self.open(SyntheticAuthority([req], {req: fields}, 100), SyntheticProvider())
        self.assertIs(w.run(req).state, r8.State.INVALIDATED)
    return run


def outage(domain, kind, step, interrupt):
    def run(self):
        req = request(kind, domain)
        # Interruption leaves no journal row. A lost reply with no evidence
        # records an incomplete observation, consuming the first sequence.
        later = replace(req, issued=101, cycle=2, sequence=1 if interrupt else 2)
        a = SyntheticAuthority([req, later], {later: good(kind)}, 100)
        p = SyntheticProvider(interrupt_after=step) if interrupt else SyntheticProvider([step])
        w = self.open(a, p)
        if interrupt:
            with self.assertRaises(InterruptedError):
                w.run(req)
        else:
            result = w.run(req)
            self.assertIs(result.delivery, Delivery.UNCERTAIN)
            self.assertIs(result.state, r8.State.UNKNOWN)
        trace = list(steps(req))
        expected = trace[:trace.index(step)+1]
        self.assertEqual([entry[2] for entry in p.trace], expected)
        w.ledger.db.close()
        w = self.open(a, p)
        self.assertIs(w.run(req).delivery, Delivery.REFUSED)
        a.now = 101
        result = w.run(later)
        self.assertIs(result.delivery, Delivery.READ_ONLY)
        self.assertIs(result.state, r8.State.CONFIRMED)
        self.assertEqual([entry[2] for entry in p.trace], expected)
    return run


for kind, rules in r8.SCHEMAS.items():
    for domain in r8.DOMAINS:
        setattr(Tests, f"test_{domain}_{kind}", lifecycle(domain, kind))
        for step in steps(request(kind, domain)):
            for interrupt in (False, True):
                setattr(Tests, f"test_{domain}_{kind}_{step}_{interrupt}",
                        outage(domain, kind, step, interrupt))
    for field in rules:
        setattr(Tests, f"test_{kind}_{field}", adverse(kind, field))
