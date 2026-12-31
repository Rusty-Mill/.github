"""Offline fixture receipts. No provider calls or recovery by replay."""
from dataclasses import asdict, is_dataclass
from hashlib import sha256
import json

from offline.custody import anchor, composition, history, receipt_reader


def initialize(scope):
    """Fresh scopes only. Never adopt a journal with unaccounted clocks."""
    anchor.initialize(scope)
    with anchor.locked(scope) as (retained, local, _, _):
        for db in (retained, *local):
            db.execute("CREATE TABLE decisions(slot INTEGER PRIMARY KEY, "
                       "operation INTEGER UNIQUE NOT NULL, intent BLOB NOT NULL, "
                       "completion BLOB) STRICT")
            db.commit()


def _public(value):
    if type(value) is bytes:
        return value.hex()
    if is_dataclass(value):
        value = asdict(value)
    if type(value) is dict:
        return {key: _public(item) for key, item in value.items()}
    if type(value) is tuple:
        return [_public(item) for item in value]
    if value is None or type(value) in (int, str, bool):
        return value
    raise history.Halt("unsupported fixture value")


def _wire(value):
    return json.dumps(_public(value), sort_keys=True, separators=(",", ":")).encode("ascii")


def _commit(db):
    db.commit()


def evaluate(scope, operation, revision, **inputs):
    """Reserve one operation, run the existing composition once and seal its result."""
    if any(type(v) is not int or not 0 < v < 2**63 for v in (operation, revision)):
        raise history.Halt("invalid operation or revision")
    with anchor.locked(scope) as (external, local, rows, state):
        stores = (external, *local)
        history.require(state.revision == revision)
        inventory = receipt_reader.validate(scope, stores, rows)
        if any(record.operation == operation for record in inventory):
            raise history.Halt("operation already consumed")
        point = composition._checkpoint(scope, rows)
        intent = _wire(dict(schema="custody-intent-v1", evaluator="007ce0c3bb31d5a2f7550df6607e1c3d7e7d69ae",
                            operation=operation, checkpoint=point, successor=revision + 1,
                            plan=state.plan, inputs=inputs))
        decoded = receipt_reader.decode(scope, rows, operation, intent)
        if inputs != decoded:
            raise history.Halt("unsupported input representation")
        for db in stores:
            db.execute("INSERT INTO decisions VALUES(?,?,?,NULL)", (revision, operation, intent))
        for db in stores:
            _commit(db)

    # A crash from here leaves a durable reservation. Never re-run to fill a gap.
    result = composition.assess(scope, revision, **decoded)
    with anchor.locked(scope) as (external, local, current, _):
        stores = (external, *local)
        history.require(current == rows + [(revision + 1, scope.domain, state.plan.version,
                                            "clock", "", decoded["now"])])
        completion = _wire(dict(schema="custody-result-v1", operation=operation,
                                intent_bytes=len(intent), intent_digest=sha256(intent).hexdigest(),
                                checkpoint=composition._checkpoint(scope, current),
                                result=result.name, reason={
                                    "OWNER_REVIEW_ONLY": "complete-before-exposure",
                                    "DISPOSAL_REVIEW_ONLY": "complete-disposal-trace",
                                    "RETIRE_VERSION": "loss-or-material-expiry",
                                    "DEFER": "insufficient-pre-exposure-evidence",
                                    "STOP_AND_RECONCILE": "review-or-binding-refused",
                                }[result.name]))
        sql = ("UPDATE decisions SET completion=? WHERE slot=? AND operation=? "
               "AND intent=? AND completion IS NULL")
        for db in stores:
            history.require(db.execute(sql, (completion, revision, operation, intent)).rowcount == 1)
        records = receipt_reader.validate(scope, stores, current)
        for db in stores:
            _commit(db)
        return records[-1]
