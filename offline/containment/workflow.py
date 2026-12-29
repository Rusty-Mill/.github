"""Synthetic containment only. No network, cloud, credential or production adapter."""
from dataclasses import dataclass
from enum import Enum
import json
import sqlite3

from offline.receipts import incident as r8


@dataclass(frozen=True)
class Request:
    domain: str
    incident: str
    kind: str
    attempt: str
    cycle: int
    sequence: int
    issued: int
    version: int = 1

    @property
    def key(self):
        return self.domain, self.incident, self.kind

    @property
    def resource(self):
        return r8.DOMAINS[self.domain] + "/" + self.kind

    def validate(self):
        if not all(type(x) is str for x in (*self.key, self.attempt)):
            raise ValueError("invalid identifier")
        r8.identity(*self.key)
        r8.identifier(self.attempt)
        for n in (self.cycle, self.sequence, self.issued, self.version):
            if type(n) is not int or not 0 < n < 2**63:
                raise ValueError("invalid number")
        if self.version != 1 or self.sequence > self.cycle:
            raise ValueError("invalid workflow revision or sequence")


class Delivery(Enum):
    REFUSED = "refused"
    ACK = "requested"
    UNCERTAIN = "request unresolved"
    READ_ONLY = "readback only"
    RECOVERY = "ledger recovery required"


@dataclass(frozen=True)
class Result:
    request: Request
    delivery: Delivery
    observed: bool = False
    state: r8.State = r8.State.UNKNOWN


def steps(request):
    """Fixed symbolic fixture actions. No arbitrary parameters or restore branch."""
    request.validate()
    if request.cycle != 1:
        return ()
    return {
        "service": ("fence-writers", "suspend-scaling", "set-desired-zero",
                    "stop-tasks"),
        "network": ("fence-subnet-writers", "associate-deny-only-A",
                    "associate-deny-only-B"),
        "key": ("disable",),
        "bearer": (),
    }[request.kind]


class SyntheticProvider:
    """Simulated command transport. Acknowledgments never supply evidence."""
    def __init__(self, unavailable=(), interrupt_after=None):
        self.unavailable = frozenset(unavailable)
        self.interrupt_after = interrupt_after
        self.trace = []

    def send(self, request):
        for step in steps(request):
            self.trace.append((request, request.resource, step))
            if step in self.unavailable:
                raise TimeoutError("lost response")
            if step == self.interrupt_after:
                raise InterruptedError("synthetic process interruption")


class SyntheticAuthority:
    """Offline independent operator decisions and exact readback fixtures."""
    def __init__(self, approvals, readings, now):
        self.now = now
        self.approvals = {}
        self.records = {}
        self.proven = set()
        for req in approvals:
            req.validate()
            identity = (req.key, req.cycle)
            if identity in self.approvals:
                raise ValueError("conflicting approval")
            self.approvals[identity] = req
            # Absent readback produces a genuinely incomplete observation.
            fields = readings.get(req, {})
            try:
                r8.classify(fields, req.kind)
            except ValueError:
                fields = {}
            raw = json.dumps(dict(
                v=1, domain=req.domain, incident=req.incident, kind=req.kind,
                attempt=req.attempt, seq=req.sequence, action=r8.ACTIONS[req.kind],
                resource=req.resource, time=req.issued, fields=fields,
            ), sort_keys=True, separators=(",", ":")).encode()
            self.records[req] = (raw, bool(fields))
            self.proven.add((req.domain, req.kind, raw))

    def approved(self, req):
        req.validate()
        return (self.approvals.get((req.key, req.cycle)) == req
                and type(self.now) is int and self.now == req.issued)

    def authorize(self, key, attempt, cycle, raw, start):
        req = self.approvals.get((key, cycle))
        return (req is not None and req.attempt == attempt and start == req.issued
                and self.records[req][0] == raw)

    def verify(self, domain, kind, raw):
        return (domain, kind, raw) in self.proven


class OfflineWorkflow:
    """Single-writer fixture. The first durable reservation spends the action."""
    def __init__(self, paths, authority, provider):
        if type(authority) is not SyntheticAuthority or type(provider) is not SyntheticProvider:
            raise TypeError("synthetic fixtures only")
        self.authority = authority
        self.provider = provider
        self.ledger = r8.Ledger(*paths, authority.verify, lambda: authority.now,
                                authority.authorize)

    def run(self, req):
        if type(req) is not Request or not self.authority.approved(req):
            return Result(req, Delivery.REFUSED)
        try:
            return self._run(req)
        except r8.ReservationConflict:
            return Result(req, Delivery.REFUSED)
        except (r8.RecoveryRequired, sqlite3.Error, ValueError):
            if not self.ledger.failed:
                raise
            return Result(req, Delivery.RECOVERY)

    def _run(self, req):
        delivery = Delivery.READ_ONLY
        if req.cycle == 1:
            if not self.ledger.reserve(*req.key, req.attempt):
                return Result(req, Delivery.REFUSED)
            if steps(req):
                try:
                    self.provider.send(req)
                    delivery = Delivery.ACK
                except TimeoutError:
                    delivery = Delivery.UNCERTAIN
        # Every higher cycle is observation-only. No automatic action replay.
        raw, observed = self.authority.records[req]
        submitted = self.ledger.observe(*req.key, raw, cycle=req.cycle)
        if submitted is r8.State.DUPLICATE:
            return Result(req, Delivery.REFUSED, False, submitted)
        if submitted is r8.State.UNKNOWN:
            return Result(req, delivery, observed)
        current = self.ledger.status(*req.key, cycle=req.cycle)
        return Result(req, delivery, observed,
                      current if current is submitted else r8.State.UNKNOWN)
