"""Disposable, synthetic reviews only. Run via unittest discovery."""
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from offline.custody import anchor, composition, history, receipt, receipt_reader
from offline.custody.review import Event, Record, Result
from test_offline_custody_composition import bind
from test_offline_custody_provenance import prepared


def wire(doc):
    return json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()


class ReceiptTests(unittest.TestCase):
    def setup_scope(self, domain="Host"):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        scope = anchor.Scope(root / "local", root / "external", domain, 17)
        receipt.initialize(scope)
        return scope

    def inputs(self, scope, version=1, exposed=False):
        data = prepared(scope.domain, version, exposed)
        for row in data.pop("history"):
            anchor.record(scope, anchor.inspect(scope).revision, row)
        for key in ("plan", "prior", "watermark"):
            data.pop(key)
        point = composition.checkpoint(scope)
        return point.revision, dict(data, bindings=bind(point, data))

    def paths(self, scope):
        return scope.retained / "checkpoint", scope.local / "journal", scope.local / "witness"

    def test_all_epochs_and_phases(self):
        for domain in ("Host", "Target"):
            for exposed in (False, True):
                scope = self.setup_scope(domain)
                for version in (1, 2):
                    slot, data = self.inputs(scope, version, exposed)
                    row = receipt.evaluate(scope, version, slot, **data)
                    self.assertIs(row.result, Result.DISPOSAL_REVIEW_ONLY if exposed
                                  else Result.OWNER_REVIEW_ONLY)
                    with self.assertRaises(TypeError):
                        bool(row)
                    if version == 1:
                        data.update(now=50, bindings=None, proofs=None)
                        self.assertIs(receipt.evaluate(scope, 3, slot + 1, **data).result,
                                      Result.RETIRE_VERSION)
                        anchor.replace_retired(scope, slot + 2, 60)
                self.assertEqual([item.operation for item in receipt_reader.inspect(scope)], [1, 3, 2])

    def test_review_refusals(self):
        scope = self.setup_scope()
        _, data = self.inputs(scope)
        for n, (change, result) in enumerate((
                (dict(evidence=()), Result.DEFER),
                (dict(before=None), Result.STOP_AND_RECONCILE),
                (dict(bindings=None), Result.STOP_AND_RECONCILE),
                (dict(now=30), Result.STOP_AND_RECONCILE)), 1):
            self.assertIs(receipt.evaluate(scope, n, n, **(data | change)).result, result)
        with self.assertRaises(history.Halt):
            receipt.evaluate(scope, 5, 5, **data)
        self.assertEqual(len(receipt_reader.inspect(scope)), 4)

    def test_retirement_is_historical(self):
        scope = self.setup_scope()
        _, data = self.inputs(scope)
        record = receipt.evaluate(scope, 1, 1, **data)
        loss = Record(anchor.inspect(scope).plan, Event.MATERIAL_LOST, "Nano", 17)
        anchor.record(scope, 2, loss)
        data.update(now=18, launcher=None, proofs=None)
        self.assertIs(receipt.evaluate(scope, 2, 3, **data).result, Result.RETIRE_VERSION)
        self.assertEqual(receipt_reader.inspect(scope)[0], record)

    def test_reuse_and_fencing(self):
        scope = self.setup_scope()
        _, data = self.inputs(scope)
        with anchor.locked(scope):
            with self.assertRaises(sqlite3.OperationalError):
                receipt.evaluate(scope, 1, 1, **data)
        receipt.evaluate(scope, 1, 1, **data)
        for op, slot in ((2, 1), (1, 2), (True, 2), (2, 2.0)):
            with self.assertRaises(history.Halt):
                receipt.evaluate(scope, op, slot, **(data | dict(now=17)))
        self.assertEqual(anchor.inspect(scope).revision, 2)

    def test_interrupted_at_each_commit(self):
        for cut in range(1, 10):
            scope = self.setup_scope()
            _, data = self.inputs(scope)
            committed = []

            def interrupt(db):
                db.commit()
                committed.append(db)
                if len(committed) == cut:
                    raise InterruptedError

            with patch.object(receipt, "_commit", interrupt), patch.object(anchor, "_commit", interrupt):
                with self.assertRaises(InterruptedError):
                    receipt.evaluate(scope, 1, 1, **data)
            if cut == 9:
                self.assertIs(receipt_reader.inspect(scope)[0].result, Result.OWNER_REVIEW_ONLY)
            else:
                with self.assertRaises(history.Halt):
                    receipt_reader.inspect(scope)
            with self.assertRaises(history.Halt):
                receipt.evaluate(scope, 1, 1, **data)

    def test_intent_blocks_competing_review(self):
        scope = self.setup_scope()
        _, data = self.inputs(scope)

        def intercepted(*args, **kwargs):
            with self.assertRaisesRegex(history.Halt, "pending"):
                receipt.evaluate(scope, 2, 1, **data)
            raise InterruptedError

        with patch.object(composition, "assess", intercepted), self.assertRaises(InterruptedError):
            receipt.evaluate(scope, 1, 1, **data)
        with self.assertRaisesRegex(history.Halt, "pending"):
            receipt_reader.inspect(scope)

    def test_writer_cannot_upgrade_a_refusal(self):
        scope = self.setup_scope()
        _, data = self.inputs(scope)
        data["bindings"] = None
        original = composition.assess

        def incorrect(*args, **kwargs):
            self.assertIs(original(*args, **kwargs), Result.STOP_AND_RECONCILE)
            return Result.OWNER_REVIEW_ONLY

        with patch.object(composition, "assess", incorrect):
            with self.assertRaisesRegex(history.Halt, "completion disagrees"):
                receipt.evaluate(scope, 1, 1, **data)
        with self.assertRaisesRegex(history.Halt, "pending"):
            receipt_reader.inspect(scope)

    def test_before_first_commit_and_generation_swap(self):
        scope = self.setup_scope()
        _, data = self.inputs(scope)
        with patch.object(receipt, "_commit", side_effect=InterruptedError):
            with self.assertRaises(InterruptedError):
                receipt.evaluate(scope, 1, 1, **data)
        self.assertEqual(receipt_reader.inspect(scope), ())
        self.assertEqual(anchor.inspect(scope).revision, 1)
        with self.assertRaises(history.Halt):
            receipt_reader.inspect(replace(scope, generation=18))

    def test_fresh_process_and_golden(self):
        scope = self.setup_scope()
        _, data = self.inputs(scope)
        receipt.evaluate(scope, 1, 1, **data)
        with closing(history.connect(self.paths(scope)[0])) as db:
            fields = db.execute("SELECT intent,completion FROM decisions").fetchone()
        self.assertEqual([sha256(field).hexdigest() for field in fields], GOLDEN)
        script = """from offline.custody import anchor, receipt_reader
from pathlib import Path
import sys
assert 'offline.custody.receipt' not in sys.modules
scope = anchor.Scope(Path(sys.argv[1]), Path(sys.argv[2]), 'Host', 17)
print(receipt_reader.inspect(scope)[0].result.name)
"""
        before = [path.read_bytes() for path in self.paths(scope)]
        result = subprocess.check_output([sys.executable, "-B", "-c", script,
                                          str(scope.local), str(scope.retained)], text=True)
        self.assertEqual(result.strip(), "OWNER_REVIEW_ONLY")
        self.assertEqual(before, [path.read_bytes() for path in self.paths(scope)])

    def test_recomputed_digests_and_bad_decision(self):
        for field in ("evidence", "policy", "decision", "binding", "reason"):
            scope = self.setup_scope()
            _, data = self.inputs(scope)
            receipt.evaluate(scope, 1, 1, **data)
            for path in self.paths(scope):
                with closing(history.connect(path)) as db:
                    doc, end = map(json.loads, db.execute(
                        "SELECT intent,completion FROM decisions").fetchone())
                    if field == "policy":
                        doc["plan"]["policy"] += 1
                    elif field == "evidence":
                        doc["inputs"]["evidence"][0]["expires"] += 1
                    elif field == "binding":
                        doc["inputs"]["bindings"][0] = "00"
                    elif field == "reason":
                        end["reason"] = "other"
                    else:
                        end["result"] = "DISPOSAL_REVIEW_ONLY"
                    raw = wire(doc)
                    end.update(intent_bytes=len(raw), intent_digest=sha256(raw).hexdigest())
                    db.execute("UPDATE decisions SET intent=?, completion=?", (raw, wire(end)))
                    db.commit()
            with self.assertRaises(history.Halt):
                receipt_reader.inspect(scope)

    def test_partial_restores_and_total_limit(self):
        scope = self.setup_scope()
        _, data = self.inputs(scope)
        saved = {path: path.read_bytes() for path in self.paths(scope)}
        receipt.evaluate(scope, 1, 1, **data)
        for i, (path, body) in enumerate(saved.items()):
            path.write_bytes(body)
            if i < 2:
                with self.assertRaises(history.Halt):
                    receipt_reader.inspect(scope)
        self.assertEqual(receipt_reader.inspect(scope), ())

    def test_omissions_and_missing_store(self):
        scope = self.setup_scope()
        _, data = self.inputs(scope)
        receipt.evaluate(scope, 1, 1, **data)
        for path in self.paths(scope):
            with closing(history.connect(path)) as db:
                db.execute("DELETE FROM decisions")
                db.commit()
        with self.assertRaisesRegex(history.Halt, "clock coverage"):
            receipt_reader.inspect(scope)
        path.unlink()
        with self.assertRaises(sqlite3.OperationalError):
            receipt_reader.inspect(scope)
        self.assertFalse(path.exists())


GOLDEN = [
    "5897bd6753a35390d0ccd30f4728f00b520601bb3b222c202e6ea1bd7d591d09",
    "9aa2d132d91f347d21d3891f03d30709aa47f07bf8ce4b63b09185f498ff8683",
]
