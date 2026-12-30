"""Cooperative local fencing for a new disposable B4 fixture only."""
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
import sqlite3

from offline.containment.workflow import Request
from offline.receipts import incident as r8
from offline.stateful.readback import Simulator, create_provider


class Fenced(RuntimeError):
    """The claim was superseded or its owner must reopen after a fault."""


@dataclass(frozen=True)
class Progress:
    # Historical facts only. There is deliberately no current receipt here.
    attempted_cycle: int
    linked_cycle: int
    next_sequence: int
    events: tuple


def _connect(path):
    return sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=0)


def initialize(directory):
    root = Path(directory).resolve()
    root.mkdir()
    r8.initialize(root / "ledger", root / "witness")
    create_provider(root / "provider")
    with closing(_connect(root / "provider")) as db:
        db.execute("""CREATE TABLE intents(
            attempt TEXT, cycle INTEGER, read_at INTEGER,
            PRIMARY KEY(attempt, cycle)) STRICT""")
    # Publish the guard last. An incomplete directory is never reinitialized.
    with closing(sqlite3.connect(root / "guard")) as db, db:
        db.execute("CREATE TABLE fence(epoch INTEGER NOT NULL) STRICT")
        db.execute("INSERT INTO fence VALUES(0)")


@contextmanager
def _exclusive(root):
    # Never release the SQLite writer lock between checking ownership and
    # closing the simulator. A busy claimant fails instead of stealing a lease.
    with closing(_connect(root / "guard")) as db, db:
        db.execute("PRAGMA synchronous=FULL")
        db.execute("BEGIN IMMEDIATE")
        (row,) = db.execute("SELECT epoch FROM fence").fetchall()
        yield db, row[0]


class _TrackedSimulator(Simulator):
    def mark(self, req):
        with self.db:
            self.db.execute("INSERT INTO intents VALUES(?,?,?)",
                            (req.attempt, req.cycle, self.read_at))

    def _send(self, req, fault):
        # Only reached after R8's reservation commit, including for bearer.
        self.mark(req)
        return super()._send(req, fault)


class Writer:
    _profile = 0

    def _samples(self, req, read_at):
        # Only the original fixture uses the simulator's paired defaults.
        return None

    def __init__(self, directory, approvals):
        self._root = Path(directory).resolve()
        self._allowed = {}
        for req in approvals:
            r8.check(type(req) is Request)
            req.validate()
            slot = req.key, req.cycle
            r8.check(slot not in self._allowed)
            self._allowed[slot] = req
        with _exclusive(self._root) as (db, epoch):
            r8.check(db.execute("PRAGMA user_version").fetchone() == (self._profile,))
            self._epoch = epoch + 1
            db.execute("UPDATE fence SET epoch=?", (self._epoch,))

    @contextmanager
    def _session(self):
        try:
            with _exclusive(self._root) as (_, epoch):
                if self._epoch != epoch:
                    raise Fenced("claim a new generation")
                paths = self._root / "ledger", self._root / "witness"
                with closing(_TrackedSimulator(
                        paths, self._root / "provider", self._allowed.values())) as sim:
                    sim.db.execute("PRAGMA synchronous=FULL")
                    yield sim
        except BaseException:
            self._epoch = None
            raise

    @staticmethod
    def _progress(sim, req, now):
        r8.check(type(now) is int and 0 <= now < 2**63)
        high = sim.db.execute("SELECT max(read_at) FROM intents").fetchone()[0]
        r8.check(high is None or now >= high)
        ledger = sim.ledger
        sim.tick = now
        with ledger.locked():
            history = ledger._history(req.key, now)
            if not history:
                return None
            attempt, last = history
            if attempt != req.attempt:
                return None
            # R8 commits the reservation before any action. A reservation alone
            # consumes cycle one, even if the process died before _send.
            marker = sim.db.execute(
                "SELECT max(cycle) FROM intents WHERE attempt=?", (attempt,)
            ).fetchone()[0]
            linked = ledger.db.execute(
                "SELECT max(cycle) FROM links WHERE attempt=?", (attempt,)
            ).fetchone()[0]
            events = sim.db.execute(
                "SELECT step,done FROM events WHERE attempt=? ORDER BY rowid",
                (attempt,)).fetchall()
            return Progress(max(1, marker or 0, ledger._latest(attempt)),
                            linked or 0, last[0] + 1, tuple(events))

    def inspect(self, req, *, now):
        """Validate history and advance the R8 clock, without issuing a receipt."""
        r8.check(type(req) is Request)
        req.validate()
        with self._session() as sim:
            return self._progress(sim, req, now)

    def run(self, req, *, read_at):
        r8.check(type(req) is Request)
        req.validate()
        r8.check(self._allowed.get((req.key, req.cycle)) == req)
        r8.check(type(read_at) is int and req.issued <= read_at < 2**63)
        with self._session() as sim:
            prior = self._progress(sim, req, req.issued)
            sim.read_at = read_at
            if req.cycle == 1:
                r8.check(prior is None)
            else:
                r8.check(prior is not None and req.cycle > prior.attempted_cycle)
                # Even death before proof staging burns this readback cycle.
                sim.mark(req)
            samples = self._samples(req, read_at)
            if self._profile:
                r8.check(type(samples) is tuple)
            return sim.run(req, start=req.issued, read_at=read_at, samples=samples)
