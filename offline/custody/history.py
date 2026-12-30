"""Local synthetic custody journal. No operational authority or automatic repair."""
from contextlib import ExitStack, closing, contextmanager
from dataclasses import dataclass
import sqlite3

from offline.custody import manifest, review


class Halt(Exception):
    """Stop and reconcile externally. Never substitute empty history."""


def require(condition):
    if not condition:
        raise Halt("invalid or inconsistent custody history")


@dataclass(frozen=True)
class Snapshot:
    revision: int
    plan: review.Plan
    prior: tuple
    history: tuple
    watermark: int

    @property
    def retired(self):
        return (self.watermark >= self.plan.material_end or
                any(item.event is review.Event.MATERIAL_LOST for item in self.history))


def replay(domain, rows):
    review.controls(domain)
    first = manifest.exercise(domain, 1)
    require(rows and rows[0] == (1, domain, 1, "start", "", first.start))
    state = Snapshot(1, first, (), (), first.start)
    for seq, scope, version, kind, actor, tick in rows[1:]:
        plan, prior, history = state.plan, state.prior, state.history
        require(seq == state.revision + 1 and scope == domain and version == plan.version)
        require(review.tick(tick) and tick >= state.watermark)
        if kind == "replace":
            require(actor == "" and state.retired and version == 1)
            prior = (plan,)
            plan = manifest.exercise(domain, 2)
            require(plan.start <= tick < plan.handling_end and review.fresh_identity(plan, prior))
            history = ()
        elif kind == "clock":
            require(actor == "")
        else:
            require(kind in review.Event.__members__ and type(actor) is str)
            # Keep adverse, duplicate, out-of-order and unknown observations.
            # Only the accepted evaluator decides whether a trace is sufficient.
            history += (review.Record(plan, review.Event[kind], actor, tick),)
        state = Snapshot(seq, plan, prior, history, tick)
    return state


def connect(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=0)


def initialize(root, domain):
    review.controls(domain)
    root.mkdir()
    for role in ("journal", "witness"):
        path = root / role
        path.touch(exist_ok=False)
        with closing(connect(path)) as db:
            db.execute("CREATE TABLE log(seq INTEGER PRIMARY KEY, domain TEXT, "
                       "version INTEGER, kind TEXT, actor TEXT, tick INTEGER) STRICT")
            db.execute("INSERT INTO log VALUES(1, ?, 1, 'start', '', ?)",
                       (domain, manifest.exercise(domain, 1).start))
            db.commit()


def read(db):
    return db.execute("SELECT * FROM log ORDER BY seq").fetchall()


@contextmanager
def locked(root, domain):
    with ExitStack() as stack:
        stores = []
        for role in ("journal", "witness"):
            db = stack.enter_context(closing(connect(root / role)))
            db.execute("BEGIN IMMEDIATE")
            stores.append(db)
        rows = read(stores[0])
        require(rows == read(stores[1]))
        yield stores, rows, replay(domain, rows)


def inspect(root, domain):
    with locked(root, domain) as (_, _, state):
        return state


def _commit(db):
    db.commit()


def _append(root, domain, revision, kind, actor, now, record=None, evaluate=None):
    require(review.tick(revision) and review.tick(now))
    with locked(root, domain) as (stores, rows, state):
        require(revision == state.revision)
        if record is not None:
            require(review.valid(record.plan) and record.plan == state.plan)
        row = (revision + 1, domain, state.plan.version, kind, actor, now)
        expected = rows + [row]
        updated = replay(domain, expected)
        for db in stores:
            db.execute("INSERT INTO log VALUES(?,?,?,?,?,?)", row)
            require(read(db) == expected)
        result = updated if evaluate is None else evaluate(updated)
        for db in stores:
            _commit(db)
        return result


def record(root, domain, revision, item):
    require(type(item) is review.Record and type(item.event) is review.Event)
    return _append(root, domain, revision, item.event.name, item.actor, item.tick, item)


def replace_retired(root, domain, revision, now):
    return _append(root, domain, revision, "replace", "", now)


def assess(root, domain, revision, *, now, evidence, launcher, service):
    # Commit even a deferred review's time before exposing any result.
    def evaluate(state):
        return manifest.assess(state.plan, evidence, state.history, prior=state.prior,
                               now=now, watermark=state.watermark,
                               launcher=launcher, service=service)

    return _append(root, domain, revision, "clock", "", now, evaluate=evaluate)
