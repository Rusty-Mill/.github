"""Read-only historical reconstruction. No writer or composition imports."""
from contextlib import ExitStack, closing
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import sqlite3

from offline.custody import history, manifest, provenance, review


@dataclass(frozen=True, slots=True)
class Historical:
    operation: int
    revision: int
    result: review.Result
    reason: str

    def __bool__(self):
        raise TypeError("historical evidence cannot grant eligibility")


def _check(ok, reason):
    if not ok:
        raise history.Halt(reason)


def _canonical(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True,
                      ensure_ascii=True, allow_nan=False).encode("ascii")


def _receipts(scope, rows):
    return [json.dumps(["custody-history-v1", scope.domain, scope.generation, *row],
                       separators=(",", ":")) for row in rows]


def _point(scope, rows):
    prefix = sha256(json.dumps(_receipts(scope, rows)).encode("ascii")).hexdigest()
    return dict(domain=scope.domain, generation=scope.generation,
                revision=len(rows), prefix=prefix)


def _bytes(value):
    if value is None:
        return None
    _check(type(value) is str, "expected hex")
    raw = bytes.fromhex(value)
    _check(raw.hex() == value, "noncanonical hex")
    return raw


def _reading(item):
    if item is None:
        return None
    return manifest.Reading(**(item | {"body": _bytes(item["body"])}))


def _proof(item):
    if item is None:
        return None
    return provenance.Proof(**{k: _bytes(v) for k, v in item.items()})


def _reports(items):
    for item in items:
        yield review.Evidence(**(item | {"plan": review.Plan(**item["plan"])}))


def decode(scope, rows, operation, raw):
    """Validate wire representation and restore the fixed public input types."""
    try:
        doc = json.loads(raw)
        _check(_canonical(doc) == raw, "intent encoding")
        state = history.replay(scope.domain, rows)
        data = doc.pop("inputs")
        expected = dict(schema="custody-intent-v1", operation=operation,
                        evaluator="007ce0c3bb31d5a2f7550df6607e1c3d7e7d69ae",
                        checkpoint=_point(scope, rows), successor=len(rows) + 1,
                        plan=asdict(state.plan))
        _check(_canonical(doc) == _canonical(expected), "intent identity or predecessor")
        _check(set(data) == {"evidence", "launcher", "service", "now", "before",
                             "after", "bindings", "proofs", "statements"}, "input schema")
        _check(type(data["now"]) is int and state.watermark <= data["now"] < 2**63,
               "review clock")
        for key in ("before", "after"):
            data[key] = _bytes(data[key])
        for key in ("launcher", "service"):
            data[key] = _reading(data[key])
        for key in ("bindings", "statements", "proofs", "evidence"):
            items = data[key]
            if items is None:
                continue
            _check(type(items) is list, "input sequence")
            if key == "evidence":
                data[key] = tuple(_reports(items))
            else:
                data[key] = tuple(map(_proof if key == "proofs" else _bytes, items))
        return data
    except (TypeError, ValueError, KeyError, AttributeError, RecursionError) as exc:
        raise history.Halt("malformed intent") from exc


def _bound(point, data):
    bindings = data["bindings"]
    if bindings is None or len(bindings) != 2:
        return False
    for i, name in enumerate(("launcher", "service")):
        reading = data[name]
        proof = data["proofs"][i]
        header = {"schema": "offline-composition-v1", "checkpoint": point,
                  "boundary": name, "review_at": data["now"],
                  "clock_revision": point["revision"] + 1,
                  "observed": reading.observed, "expires": reading.expires,
                  "evidence": [asdict(report) for report in data["evidence"]]}
        fields = [_canonical(header), data["before"], data["after"], reading.body,
                  data["statements"][i], proof.authority, proof.status, proof.sources,
                  proof.publication, proof.observation]
        framed = b"".join(len(field).to_bytes(8, "big") + field for field in fields)
        if bindings[i] != sha256(framed).digest():
            return False
    return True


def _decision(state, point, inputs):
    # Share accepted policy engines. Independently reconstruct the join.
    args = (state.plan, inputs["evidence"], state.history)
    shared = dict(prior=state.prior, now=state.watermark, watermark=state.watermark,
                  launcher=inputs["launcher"], service=inputs["service"])
    base = manifest.assess(*args, **shared)
    result = review.Result
    if base in (result.RETIRE_VERSION, result.STOP_AND_RECONCILE):
        return base
    proof = provenance.assess(*args, **shared, before=inputs["before"], after=inputs["after"],
                              statements=inputs["statements"], proofs=inputs["proofs"])
    if proof is base and (base is result.DEFER or _bound(point, inputs)):
        return base
    return result.STOP_AND_RECONCILE


def validate(scope, stores, rows):
    """Check every slot, including omitted or pending attempts, in one snapshot."""
    history.replay(scope.domain, rows)
    expected = [(i, value.encode("ascii")) for i, value in enumerate(_receipts(scope, rows), 1)]
    _check(stores[0].execute("SELECT seq,body FROM receipts ORDER BY seq").fetchall()
           == expected, "retained prefix")
    for db in stores[1:]:
        _check(history.read(db) == rows, "local history mismatch")
    query = "SELECT slot,operation,intent,completion FROM decisions ORDER BY slot"
    copies = [db.execute(query).fetchall() for db in stores]
    _check(copies[0] == copies[1] == copies[2], "receipt copies disagree")
    records = copies[0]
    _check(all(row[3] is not None for row in records), "pending intent")
    _check([r[0] for r in records] == [r[0] - 1 for r in rows if r[3] == "clock"],
           "clock coverage")
    _check(len({r[1] for r in records}) == len(records), "operation reused")
    inventory = []
    for slot, operation, raw, completed in records:
        _check(type(operation) is int and operation > 0, "operation identity")
        prefix = rows[:slot]
        data = decode(scope, prefix, operation, raw)
        state = history.replay(scope.domain, rows[:slot + 1])
        _check(data["now"] == state.watermark, "successor time")
        result = _decision(state, _point(scope, prefix), data)
        reason = {
            review.Result.OWNER_REVIEW_ONLY: "complete-before-exposure",
            review.Result.DISPOSAL_REVIEW_ONLY: "complete-disposal-trace",
            review.Result.RETIRE_VERSION: "loss-or-material-expiry",
            review.Result.DEFER: "insufficient-pre-exposure-evidence",
            review.Result.STOP_AND_RECONCILE: "review-or-binding-refused",
        }[result]
        final = dict(schema="custody-result-v1", operation=operation, intent_bytes=len(raw),
                     intent_digest=sha256(raw).hexdigest(), result=result.name,
                     reason=reason, checkpoint=_point(scope, rows[:slot + 1]))
        _check(completed == _canonical(final), "completion disagrees with replay")
        inventory.append(Historical(operation, slot + 1, result, reason))
    return tuple(inventory)


def inspect(scope):
    scope.validate()
    paths = (scope.retained / "checkpoint", scope.local / "journal", scope.local / "witness")
    with ExitStack() as stack:
        stores = []
        for path in paths:
            db = stack.enter_context(closing(sqlite3.connect(
                path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0)))
            db.execute("BEGIN")
            db.execute("SELECT count(*) FROM decisions").fetchone()
            stores.append(db)
        return validate(scope, stores, history.read(stores[1]))
