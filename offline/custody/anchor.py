"""Simulated retained checkpoint outside the local journal restore set."""
from contextlib import closing, contextmanager
from dataclasses import dataclass
import json
from pathlib import Path

from offline.custody import history, manifest, review
from offline.custody.history import require


@dataclass(frozen=True)
class Scope:
    local: Path
    retained: Path
    domain: str
    generation: int

    def validate(self):
        review.controls(self.domain)
        require(review.tick(self.generation) and self.generation > 0)
        local, retained = self.local.resolve(), self.retained.resolve()
        require(local != retained and local not in retained.parents
                and retained not in local.parents)


def receipt(scope, row):
    # Exact, unambiguous fixture bytes. No signature or authenticity claim.
    return json.dumps(["custody-history-v1", scope.domain, scope.generation, *row],
                      ensure_ascii=True, separators=(",", ":")).encode("ascii")


def initialize(scope):
    """New fixtures only. Never enroll an existing pair as its own authority."""
    scope.validate()
    scope.retained.mkdir()
    path = scope.retained / "checkpoint"
    path.touch(exist_ok=False)
    history.initialize(scope.local, scope.domain)
    with closing(history.connect(path)) as db:
        db.execute("CREATE TABLE receipts(seq INTEGER PRIMARY KEY, body BLOB NOT NULL) STRICT")
        start = manifest.exercise(scope.domain, 1).start
        initial = (1, scope.domain, 1, "start", "", start)
        db.execute("INSERT INTO receipts VALUES(1, ?)", (receipt(scope, initial),))
        db.commit()


def compare(db, scope, rows):
    retained = db.execute("SELECT seq, body FROM receipts ORDER BY seq").fetchall()
    require(retained == [(row[0], receipt(scope, row)) for row in rows])


@contextmanager
def locked(scope):
    scope.validate()
    with closing(history.connect(scope.retained / "checkpoint")) as db:
        db.execute("BEGIN IMMEDIATE")
        with history.locked(scope.local, scope.domain) as (stores, rows, state):
            compare(db, scope, rows)
            yield db, stores, rows, state


def inspect(scope):
    with locked(scope) as (_, _, _, state):
        return state


def _commit(store):
    store.commit()


def _advance(scope, revision, kind, now, *, item=None, inputs=None, confirm=None):
    require(review.tick(revision) and review.tick(now))
    with locked(scope) as (db, stores, rows, state):
        require(revision == state.revision)
        actor = ""
        if item is not None:
            require(review.valid(item.plan) and item.plan == state.plan)
            actor = item.actor
        row = (revision + 1, scope.domain, state.plan.version, kind, actor, now)
        expected = rows + [row]
        updated = history.replay(scope.domain, expected)

        db.execute("INSERT INTO receipts VALUES(?, ?)", (row[0], receipt(scope, row)))
        compare(db, scope, expected)
        for store in stores:
            store.execute("INSERT INTO log VALUES(?,?,?,?,?,?)", row)
            require(history.read(store) == expected)

        result = updated
        if inputs is not None:
            evidence, launcher, service = inputs
            result = manifest.assess(updated.plan, evidence, updated.history,
                                     prior=updated.prior, now=now, watermark=updated.watermark,
                                     launcher=launcher, service=service)

            # The internal composition may only narrow a result to a stop.
            if (confirm is not None and result not in (
                    review.Result.RETIRE_VERSION, review.Result.STOP_AND_RECONCILE)
                    and confirm(tuple(rows), updated, result) is not True):
                result = review.Result.STOP_AND_RECONCILE

        # The retained boundary must advance first. A split halts future reads.
        for store in (db, *stores):
            _commit(store)
        return result


def record(scope, revision, item):
    require(type(item) is review.Record and type(item.event) is review.Event)
    return _advance(scope, revision, item.event.name, item.tick, item=item)


def replace_retired(scope, revision, now):
    return _advance(scope, revision, "replace", now)


def assess(scope, revision, *, now, evidence, launcher, service):
    return _advance(scope, revision, "clock", now, inputs=(evidence, launcher, service))
