"""Public fixtures only. Run via unittest discovery with -s tests."""
from dataclasses import replace
from hashlib import sha256
from itertools import product
import json
import unittest
from unittest.mock import patch

from offline.custody import manifest, provenance as p
from offline.custody.review import Event, Record, Result
from test_offline_custody_manifest import case, trace


def prepared(domain, version, exposed):
    data = case(domain, version)
    if exposed:
        data["history"] = trace(data["plan"])
    reports = [p.fixtures(domain, version, side, data[side].observed, data[side].expires)
               for side in ("launcher", "service")]
    statements, proofs = zip(*reports)
    current = p.state(domain, version)
    return dict(data, statements=statements, proofs=proofs, before=current, after=current)


def matrix():
    for domain, version, exposed in product(("Host", "Target"), (1, 2), (False, True)):
        yield prepared(domain, version, exposed)


def wire(doc):
    return json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()


def change(values, indices, edit):
    return tuple(edit(value) if i in indices else value for i, value in enumerate(values))


class ProvenanceTests(unittest.TestCase):
    def stop(self, data, **changes):
        self.assertIs(p.assess(**(data | changes)), Result.STOP_AND_RECONCILE)

    def test_reconstruction(self):
        for data in matrix():
            plan = data["plan"]
            with patch.object(manifest, "reference", side_effect=AssertionError), \
                    patch.object(manifest, "exercise", side_effect=AssertionError), \
                    patch.dict(manifest.DIGESTS, clear=True):
                doc = p.inventory(plan.domain, plan.version)
                expected = p._encode(doc)
            self.assertEqual(doc, json.loads(data["launcher"].body))
            self.assertEqual(expected, data["launcher"].body)
            self.assertEqual(expected, wire(doc))
            self.assertIs(p.assess(**data), Result.DISPOSAL_REVIEW_ONLY
                          if data["history"] else Result.OWNER_REVIEW_ONLY)

    def test_common_producer_and_pin_drift(self):
        for data in matrix():
            plan = data["plan"]
            doc = json.loads(data["service"].body)
            doc["roles"]["extra"] = {"contents": "write"}
            altered = wire(doc)
            for side in ("launcher", "service"):
                data[side] = replace(data[side], body=altered)
            original = {k: v for k, v in data.items()
                        if k not in ("before", "after", "statements", "proofs")}
            with patch.object(manifest, "reference", return_value=altered), \
                    patch.dict(manifest.DIGESTS, {(plan.domain, plan.version): sha256(altered).hexdigest()}):
                self.assertIs(manifest.assess(**original), Result.DISPOSAL_REVIEW_ONLY
                              if data["history"] else Result.OWNER_REVIEW_ONLY)
                self.stop(data)

    def test_statement_fields_and_encoding(self):
        for data in matrix():
            statements = data["statements"]
            raw = statements[0]
            doc = json.loads(raw)
            wrong = [None, raw.decode(), bytearray(raw), b"", raw + b" ", raw + raw,
                     b'{"issued":10,' + raw[1:], b"\xff", wire(doc | {"override": True})]
            for field in doc:
                wrong.append(wire(doc | {field: None}))
                wrong.append(wire({k: v for k, v in doc.items() if k != field}))
            for bad, indices in product(wrong, ((0,), (1,), (0, 1))):
                self.stop(data, statements=change(statements, indices, lambda _: bad))

    def test_independent_verification(self):
        for data in matrix():
            proofs = data["proofs"]
            self.stop(data, proofs=proofs[::-1])
            self.stop(data, proofs=proofs[:1])
            self.stop(data, proofs=proofs * 2)
            for field, indices in product(p.Proof.__slots__, ((0,), (1,), (0, 1))):
                def broken(proof):
                    return replace(proof, **{field: bytearray(getattr(proof, field))})
                self.stop(data, proofs=change(proofs, indices, broken))
                for key in json.loads(getattr(proofs[0], field)):
                    def corrupt(proof):
                        obj = json.loads(getattr(proof, field))
                        obj[key] = "wrong"
                        return replace(proof, **{field: wire(obj)})
                    self.stop(data, proofs=change(proofs, indices, corrupt))

    def test_revocation_supersession_and_effective_scope(self):
        for data in matrix():
            for indices in ((0,), (1,), (0, 1)):
                for update in ({"revocation": "revoked"}, {"supersession": "obsolete"},
                               {"expires": data["now"]}, {"observed": data["now"] + 1}):
                    def stale(proof):
                        return replace(proof, status=wire(json.loads(proof.status) | update))
                    self.stop(data, proofs=change(data["proofs"], indices, stale))

                def escalate(proof):
                    sources = json.loads(proof.sources)
                    sources["facts"]["effective-permissions"]["binding"]["extra"] = "write"
                    return replace(proof, sources=wire(sources))
                self.stop(data, proofs=change(data["proofs"], indices, escalate))

    def test_observation_binding_and_cutoffs(self):
        for data in matrix():
            plan = data["plan"]
            for i, side in enumerate(("launcher", "service")):
                reading = data[side]
                self.stop(data, **{side: replace(reading, expires=reading.expires + 1)})
                self.stop(data, **{side: replace(reading, boundary="other")})
                self.stop(data, **{side: None})
                for tick in (plan.start - 1, plan.start + 2, data["now"] + 1):
                    changed = replace(reading, observed=tick)
                    _, proof = p.fixtures(plan.domain, plan.version, side, tick, changed.expires)
                    changes = {side: changed, "proofs": change(data["proofs"], (i,), lambda _: proof)}
                    if tick != plan.start + 2:
                        self.stop(data, **changes)
                    else:
                        self.assertIs(p.assess(**(data | changes)), p.assess(**data))
                        for source in ("control", "audit"):
                            reports = tuple(replace(item, observed=tick - 1)
                                            if item.source == source and item.control == side + "-manifest"
                                            else item for item in data["evidence"])
                            self.stop(data, evidence=reports, **changes)

    def test_changed_state_and_wrong_domain(self):
        for data in matrix():
            plan = data["plan"]
            for other in (None, p.state(plan.domain, 3 - plan.version),
                          p.state("Host" if plan.domain == "Target" else "Target", plan.version),
                          wire(json.loads(data["before"]) | {"revision": 999})):
                self.stop(data, before=other)
                self.stop(data, after=other)
                self.stop(data, before=other, after=other)
            old = prepared(plan.domain, 3 - plan.version, bool(data["history"]))
            self.stop(data, proofs=old["proofs"], statements=old["statements"])

    def test_expiry_and_retirement(self):
        for data in matrix():
            plan = data["plan"]
            self.assertIs(p.assess(**(data | {"now": plan.start + 9})), p.assess(**data))
            self.stop(data, now=plan.start + 10)
            self.stop(data, watermark=data["now"] + 1)
            for retirement in (dict(now=plan.material_end), dict(watermark=plan.material_end),
                               dict(history=(Record(plan, Event.MATERIAL_LOST, "Nano", data["now"]),))):
                self.assertIs(p.assess(**(data | retirement | dict(proofs=None, before=None))),
                              Result.RETIRE_VERSION)

    def test_no_upgrade(self):
        for data in matrix():
            self.assertIs(p.assess(**(data | {"evidence": ()})), Result.STOP_AND_RECONCILE
                          if data["history"] else Result.DEFER)
            self.stop(data, history=trace(data["plan"])[:1])
            self.stop(data, statements=())
            if data["plan"].version == 2:
                self.stop(data, prior=())
                altered = (replace(data["prior"][0], policy=99),)
                self.stop(data, prior=altered, evidence=())
