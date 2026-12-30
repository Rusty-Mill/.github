"""Two separately populated evidence paths for disposable B4 fixtures."""
from contextlib import closing, contextmanager
from dataclasses import astuple
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from offline.containment.workflow import Request
from offline.receipts import incident as r8
from offline.recovery import coordinator
from offline.stateful.readback import Sample


def initialize(directory):
    """Create a new fixture. Never attach evidence to an existing history."""
    root = Path(directory).resolve()
    coordinator.initialize(root)
    fixture = uuid4().hex
    with coordinator._exclusive(root) as (guard, epoch):
        r8.check(epoch == 0)
        guard.execute("CREATE TABLE fixture(id TEXT PRIMARY KEY) STRICT")
        guard.execute("INSERT INTO fixture VALUES(?)", (fixture,))
        guard.execute("PRAGMA user_version=1")
        for source in ("primary", "audit"):
            path = root / source
            path.touch(exist_ok=False)
            with closing(coordinator._connect(path)) as db, db:
                db.execute("CREATE TABLE origin(fixture TEXT, source TEXT) STRICT")
                db.execute("INSERT INTO origin VALUES(?,?)", (fixture, source))
                db.execute("""CREATE TABLE reports(
                    binding TEXT PRIMARY KEY, sampled INTEGER NOT NULL,
                    delivered INTEGER NOT NULL, body TEXT NOT NULL) STRICT""")
                if source == "audit":
                    db.execute("""CREATE TABLE entries(
                        binding TEXT, name TEXT, value ANY NOT NULL,
                        PRIMARY KEY(binding, name)) STRICT""")


def _binding(req):
    r8.check(type(req) is Request)
    req.validate()
    return json.dumps((*astuple(req), req.resource))


@contextmanager
def _store(root, source, *, write=False):
    # Never create an absent file or accept another fixture's store.
    with closing(coordinator._connect(root / "guard")) as guard:
        (fixture,) = guard.execute("SELECT id FROM fixture").fetchall()
    with closing(coordinator._connect(root / source)) as db, db:
        if not write:
            db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        r8.check(db.execute("SELECT * FROM origin").fetchall() == [(fixture[0], source)])
        yield db


def _record(directory, source, req, sampled, delivered, fields):
    root = Path(directory).resolve()
    binding = _binding(req)
    r8.check(type(sampled) is int and type(delivered) is int)
    r8.check(0 <= sampled <= delivered < 2**63)
    r8.classify(fields, req.kind)
    with coordinator._exclusive(root), _store(root, source, write=True) as db:
        # The primary path stores a whole snapshot. The audit path reconstructs
        # a report from separately keyed observations and a committed row count.
        body = json.dumps(fields) if source == "primary" else str(len(fields))
        db.execute("INSERT INTO reports VALUES(?,?,?,?)",
                   (binding, sampled, delivered, body))
        if source == "audit":
            db.executemany("INSERT INTO entries VALUES(?,?,?)",
                           [(binding, k, v) for k, v in fields.items()])


def record_primary(directory, req, *, sampled, delivered, fields):
    _record(directory, "primary", req, sampled, delivered, fields)


def record_audit(directory, req, *, sampled, delivered, fields):
    _record(directory, "audit", req, sampled, delivered, fields)


def _read(root, source, req, read_at):
    binding = _binding(req)
    with _store(root, source) as db:
        row = db.execute("SELECT sampled, delivered, body FROM reports WHERE binding=?",
                         (binding,)).fetchone()
        if row is None:
            return None
        sampled, delivered, body = row
        r8.check(0 <= sampled <= delivered)
        if delivered > read_at:
            return None
        if source == "primary":
            fields = json.loads(body, object_pairs_hook=r8.unique)
        else:
            fields = r8.unique(db.execute(
                "SELECT name, value FROM entries WHERE binding=? ORDER BY name",
                (binding,)).fetchall())
            r8.check(body == str(len(fields)))
        r8.classify(fields, req.kind)
        return Sample(req, req.resource, source, sampled, tuple(fields.items()))


class EvidenceWriter(coordinator.Writer):
    """Read independent fixture inputs inside the existing writer fence."""
    _profile = 1

    def _samples(self, req, read_at):
        reports = (_read(self._root, source, req, read_at)
                   for source in ("primary", "audit"))
        # Empty tuple means no evidence. None would synthesize both reports.
        return tuple(report for report in reports if report is not None)
