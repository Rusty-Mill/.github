"""Dormant target service boundary. No listener, signer or authority implementation."""
from contextlib import closing
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import sqlite3

from canary import admission as c
from canary.target_broker import TargetBroker
from scripts.dottius_transport import require
from scripts.dottius_webhook import unique_object


PHASE = {"read": "reserved", "write": "preflight", "verify": "revoked"}
PRIOR = {"read": set(), "write": {"read"}, "verify": {"read", "write"}}


@dataclass(frozen=True)
class Binding:
    """From protected broker configuration, never from a request."""
    permit: c.Permit
    repository: str
    caller: str
    service: str
    fence: str


@dataclass(frozen=True)
class Evidence:
    """Fresh out-of-band decision from the authenticated channel/authority adapter."""
    binding: Binding
    request: c.BrokerRequest
    phase: str
    predecessor: str | None
    issued: int
    expires: int
    peer_verified: bool
    release_verified: bool
    reservation_current: bool
    exclusive: bool
    reconciled: bool


def _json(value):
    return json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":"))


def _policy(binding):
    require(type(binding) is Binding and type(binding.permit) is c.Permit)
    p = binding.permit
    pin, provider = c.identity(False), c.provider(False)
    require(all(type(v) is int and 0 < v < 2**63
                for v in (p.repo_id, p.pr, p.report, p.expires)))
    require(p.repo_id == pin.repository and binding.service == provider.service)
    require(all(type(v) is str and c.SHA.fullmatch(v) for v in (p.revision, p.head)))
    require(type(p.registry) is str and re.fullmatch("[0-9a-f]{64}", p.registry))
    require(type(p.grant_id) is str and re.fullmatch("[a-zA-Z0-9_-]{16,80}", p.grant_id))
    require(all(type(v) is str and re.fullmatch("[a-zA-Z0-9_.-]{1,128}", v)
                for v in (binding.caller, binding.service, binding.repository, binding.fence)))
    require(binding.caller != binding.service)
    return _json([asdict(binding), asdict(pin), asdict(provider)])


def initialize(path, binding):
    """Create a new private test store once. Never call during request handling."""
    policy = _policy(binding)
    path = Path(path)
    path.touch(mode=0o600, exist_ok=False)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE policy(body TEXT PRIMARY KEY) STRICT")
        db.execute("INSERT INTO policy VALUES(?)", (policy,))
        db.execute("""CREATE TABLE spent(
            operation TEXT, role TEXT CHECK(role IN ('read','write','verify')),
            nonce TEXT UNIQUE NOT NULL, tick INTEGER NOT NULL,
            PRIMARY KEY(operation, role)) STRICT, WITHOUT ROWID""")
        for table in ("policy", "spent"):
            for verb in ("DELETE", "UPDATE"):
                db.execute(f"""CREATE TRIGGER freeze_{table}_{verb} BEFORE {verb} ON {table}
                               BEGIN SELECT RAISE(ABORT,'immutable'); END""")


def _decode(frame, permit):
    # Only one canonical JSON representation of a complete pinned BrokerRequest.
    require(type(frame) is bytes and 0 < len(frame) <= 2048)
    obj = json.loads(frame.decode("ascii"), object_pairs_hook=unique_object)
    role, nonce = obj["role"], obj["nonce"]
    require(type(role) is str and role in PHASE)
    require(type(nonce) is str and re.fullmatch("[0-9a-f]{64}", nonce))
    request = c.BrokerRequest(c.identity(False), c.provider(False), permit.revision,
                              permit.grant_id, role, nonce)
    require(_json(asdict(request)).encode("ascii") == frame)
    return request


class Boundary:
    """One instance per authenticated channel. All constructor inputs are trusted."""
    def __init__(self, path, binding, signer, authority, utc):
        self._policy = _policy(binding)
        self._binding = binding
        self._uri = Path(path).resolve(strict=True).as_uri() + "?mode=rw"
        self._authority = authority
        self._utc = utc
        require(callable(authority) and callable(utc))
        require(signer.revision == binding.permit.revision)
        self._broker = TargetBroker(signer, binding.repository, binding.permit.grant_id,
                                    self._consume)

    def _check(self, req, predecessor, floor):
        # Authority independently verifies both endpoints, the running release,
        # current ledger phase and fence. No authority claims come from the frame.
        evidence = self._authority(req)
        require(type(evidence) is Evidence and type(evidence.binding) is Binding
                and type(evidence.request) is c.BrokerRequest)
        require(_policy(evidence.binding) == self._policy
                and _json(asdict(evidence.request)) == _json(asdict(req)))
        require(evidence.phase == PHASE[req.role] and evidence.predecessor == predecessor)
        require(all(flag is True for flag in (
            evidence.peer_verified, evidence.release_verified, evidence.reservation_current,
            evidence.exclusive, evidence.reconciled)))
        now = self._utc()
        require(all(type(v) is int and 0 < v < 2**63
                    for v in (now, evidence.issued, evidence.expires)))
        require(floor <= now and evidence.issued <= now < evidence.expires <= evidence.issued + 600)
        # Read-only follow-up is separately authorized after verified cleanup.
        if req.role != "verify":
            require(now < self._binding.permit.expires <= now + 600)
        return now, evidence

    def _consume(self, req):
        with closing(sqlite3.connect(self._uri, uri=True, timeout=0)) as db, db:
            require(db.execute("PRAGMA journal_mode").fetchone() == ("delete",))
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            require(db.execute("SELECT body FROM policy").fetchall() == [(self._policy,)])
            rows = db.execute("SELECT operation,role,nonce,tick FROM spent").fetchall()
            require(all(row[0] == req.operation for row in rows))
            history = {role: (nonce, tick) for _, role, nonce, tick in rows}
            require(history.keys() == PRIOR[req.role])
            predecessor, floor = history.get("write", history.get("read", (None, 0)))
            tick, decision = self._check(req, predecessor, floor)
            db.execute("INSERT INTO spent VALUES(?,?,?,?)",
                       (req.operation, req.role, req.nonce, tick))
        # Commit returned before any issuance. Lost authority or clock rollback
        # here burns the role permanently, including across broker recreation.
        _, current = self._check(req, predecessor, tick)
        require(current == decision)
        return True

    def exchange(self, frame):
        """Called only by the service's trusted transport after peer validation."""
        try:
            return self._broker.exchange(_decode(frame, self._binding.permit))
        except Exception:
            pass
        raise ValueError("Broker refused or outcome unknown")
