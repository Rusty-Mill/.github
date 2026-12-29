"""Disposable synthetic state, delivery and readback. No operational adapter."""
from dataclasses import dataclass
from enum import Enum
import json
from pathlib import Path
import sqlite3

from offline.receipts import incident as r8
from offline.containment.workflow import Request, Delivery, steps


class Fault(Enum):
    LOST_BEFORE = "no completion, response lost"
    LOST_AFTER = "completed, response lost"
    DEFERRED = "acknowledged, no completion"
    INTERRUPT = "interrupted after completion"


class Quality(Enum):
    COMPLETE = "complete"
    PARTIAL = "incomplete"
    CONFLICT = "conflicting"
    TIME = "out of time"
    INVALID = "invalid binding or shape"
    MISSING = "no readback"


@dataclass(frozen=True)
class Sample:
    request: Request
    resource: str
    source: str
    sampled: int
    fields: tuple


@dataclass(frozen=True)
class Outcome:
    delivery: Delivery
    quality: Quality = Quality.MISSING
    received: tuple = ()
    state: r8.State = r8.State.UNKNOWN


def assess(req, now, samples):
    """Two synthetic reports must agree in full. Never union partial readings."""
    if not samples:
        return Quality.MISSING, {}
    seen = {}
    for s in samples:
        if type(s) is not Sample or type(s.request) is not Request:
            return Quality.INVALID, {}
        try:
            s.request.validate()
            r8.check(s.request == req and s.resource == req.resource)
            r8.check(type(s.source) is str and s.source in ("primary", "audit"))
            r8.check(s.source not in seen and type(s.fields) is tuple)
            r8.check(all(type(e) is tuple and len(e) == 2 and type(e[0]) is str
                         for e in s.fields))
            values = r8.unique(s.fields)
            r8.classify(values, req.kind)
        except (ValueError, TypeError):
            return Quality.INVALID, {}
        if type(s.sampled) is not int or s.sampled != now or now < req.issued:
            return Quality.TIME, {}
        seen[s.source] = values
    if len(seen) != 2:
        return Quality.PARTIAL, {}
    a,b = seen["primary"], seen["audit"]
    if any(a[k] != b[k] for k in a.keys() & b.keys()):
        return Quality.CONFLICT, {}
    if a != b or a.keys() != r8.SCHEMAS[req.kind].keys():
        return Quality.PARTIAL, {}
    return Quality.COMPLETE, a


def create_provider(path):
    Path(path).touch(exist_ok=False)
    db = sqlite3.connect(path)
    try:
        with db:
            db.execute("CREATE TABLE resources(id TEXT PRIMARY KEY, body TEXT NOT NULL)")
            db.execute("""CREATE TABLE events(
                attempt TEXT, resource TEXT, step TEXT, done INTEGER, tick INTEGER,
                PRIMARY KEY(attempt,step))""")
            db.execute("CREATE TABLE proofs(raw BLOB PRIMARY KEY, samples TEXT NOT NULL)")
            for role in r8.DOMAINS.values():
                for kind, rules in r8.SCHEMAS.items():
                    fields = {k: 1 if rule == 0 else rule[1] for k,rule in rules.items()}
                    # Start with one ordinary running task and no external obstruction.
                    if kind == "service":
                        fields.update(protected=0, pending=0, deployments=0)
                    if kind == "network":
                        fields.update(alternatePaths="excluded")
                    db.execute("INSERT INTO resources VALUES (?,?)",
                               (role+"/"+kind,json.dumps(fields)))
    finally:
        db.close()


class Simulator:
    def __init__(self, paths, provider_path, approvals):
        self.allowed = {}
        for req in approvals:
            r8.check(type(req) is Request)
            req.validate()
            slot = (req.key, req.cycle)
            r8.check(slot not in self.allowed)
            self.allowed[slot] = req
        self.tick = 0
        self.pending = None
        self.ledger = r8.Ledger(*paths, self._verify, lambda:self.tick, self._authorize)
        try:
            self.db = sqlite3.connect(Path(provider_path).resolve().as_uri()+"?mode=rw", uri=True)
        except BaseException:
            self.ledger.db.close()
            raise

    def close(self):
        self.ledger.db.close()
        self.db.close()

    def _authorize(self, key, attempt, cycle, raw, now):
        return self.pending == (key, attempt, cycle, raw, now)

    def _verify(self, domain, kind, raw):
        e = json.loads(raw)
        return (domain, kind) == (e["domain"], e["kind"]) and bool(
            self.db.execute("SELECT 1 FROM proofs WHERE raw=?", (raw,)).fetchone())

    def fields(self, req):
        return json.loads(self.db.execute("SELECT body FROM resources WHERE id=?",
                                          (req.resource,)).fetchone()[0])

    def seed(self, req, **changes):
        """Fixture setup or independent external drift, never called by run()."""
        fields = self.fields(req) | changes
        r8.classify(fields, req.kind)
        with self.db:
            self._store(req, fields)

    def _store(self, req, fields):
        self.db.execute("UPDATE resources SET body=? WHERE id=?",
                        (json.dumps(fields),req.resource))

    def _send(self, req, fault):
        for step in steps(req):
            mode = fault[1] if fault and fault[0] == step else None
            done = mode not in (Fault.LOST_BEFORE, Fault.DEFERRED)
            with self.db:
                self.db.execute("INSERT INTO events VALUES(?,?,?,?,?)",
                                (req.attempt,req.resource,step,int(done),self.tick))
                if done:
                    values = self.fields(req)
                    if step == "disable":
                        values["state"] = "disabled"
                    elif step == "fence-writers":
                        values["writers"] = "fenced"
                    elif step == "suspend-scaling":
                        values["autoscaling"] = "fenced"
                    elif step == "set-desired-zero":
                        values["desired"] = 0
                    elif step == "stop-tasks":
                        values["running"] = values["protected"]
                    elif step in ("associate-deny-only-A","associate-deny-only-B"):
                        values["subnet"+step[-1]] = "quarantine"
                        if values["subnetA"] == values["subnetB"] == "quarantine":
                            values.update(ipv4="blocked",ipv6="blocked")
                    elif step != "fence-subnet-writers":
                        raise ValueError("unsupported fixture step")
                    self._store(req,values)
            if mode is Fault.INTERRUPT:
                raise InterruptedError(step)
            if mode is Fault.DEFERRED:
                return Delivery.ACK
            if mode in (Fault.LOST_BEFORE, Fault.LOST_AFTER):
                return Delivery.UNCERTAIN
        return Delivery.ACK if steps(req) else Delivery.READ_ONLY

    def run(self, req, *, start, read_at, fault=None, samples=None):
        if type(req) is not Request:
            return Outcome(Delivery.REFUSED)
        req.validate()
        if (self.allowed.get((req.key,req.cycle)) != req or type(start) is not int
                or start != req.issued or type(read_at) is not int or not start <= read_at < 2**63):
            return Outcome(Delivery.REFUSED)
        if fault is not None:
            r8.check(type(fault) is tuple and len(fault)==2 and fault[0] in steps(req)
                     and type(fault[1]) is Fault)
        r8.check(samples is None or type(samples) is tuple)
        self.tick = start
        try:
            delivery = Delivery.READ_ONLY
            if req.cycle == 1:
                if not self.ledger.reserve(*req.key, req.attempt):
                    return Outcome(Delivery.REFUSED)
                delivery = self._send(req, fault)
            else:
                # The single-writer fixture must retain exclusive scheduling
                # through observe(). No proof staging for unrelated cycles.
                with self.ledger.locked():
                    binding = self.ledger.db.execute(
                        "SELECT attempt FROM operations WHERE domain=? AND incident=? AND kind=?",
                        req.key).fetchone()
                    if binding != (req.attempt,):
                        return Outcome(Delivery.REFUSED)
                    last = self.ledger.db.execute(
                        "SELECT coalesce(max(cycle),0) FROM cycles WHERE attempt=?",
                        (req.attempt,)).fetchone()[0]
                    if req.cycle <= last:
                        return Outcome(Delivery.REFUSED,state=r8.State.DUPLICATE)
            self.tick = read_at
            if samples is None:
                samples = tuple(Sample(req,req.resource,source,read_at,
                                      tuple(self.fields(req).items()))
                                for source in ("primary","audit"))
            quality,fields = assess(req,read_at,samples)
            if quality is Quality.COMPLETE and fields != self.fields(req):
                quality,fields = Quality.CONFLICT,{}
            # Empty evidence consumes the authorized cycle without reviving old status.
            raw = json.dumps(dict(v=1, domain=req.domain, incident=req.incident,
                kind=req.kind, attempt=req.attempt, seq=req.sequence, action=r8.ACTIONS[req.kind],
                resource=req.resource, time=read_at, fields=fields),sort_keys=True).encode()
            self.pending = (req.key,req.attempt,req.cycle,raw,read_at)
            with self.db:
                self.db.execute("INSERT OR IGNORE INTO proofs VALUES(?,?)",(raw,repr(samples)))
            state = self.ledger.observe(*req.key,raw,cycle=req.cycle)
            if state is r8.State.DUPLICATE:
                return Outcome(Delivery.REFUSED,quality,samples,state)
            if state in (r8.State.CONFIRMED,r8.State.INVALIDATED):
                state = self.ledger.status(*req.key,cycle=req.cycle)
            return Outcome(delivery,quality,samples,state)
        except r8.ReservationConflict:
            return Outcome(Delivery.REFUSED)
        finally:
            self.pending = None
