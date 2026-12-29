"""Offline fixture contract. New databases only."""
import json
import re
import sqlite3
from enum import StrEnum
from contextlib import contextmanager
from pathlib import Path

DOMAINS = {"Host":"6422073/198304298/1311273707","Target":"6422121/198304596/1347460591"}
ACTIONS = {"key":"disable","service":"stop","network":"quarantine","bearer":"reconcile"}
SCHEMAS = {
    "key":{"state":("disabled","enabled")},
    "service":{**dict.fromkeys(("desired","pending","running","protected","deployments"),0),
               "autoscaling":("fenced","active"),"writers":("fenced","active")},
    "network":{"subnetA":("quarantine","other"),"subnetB":("quarantine","other"),
               "ipv4":("blocked","open"),"ipv6":("blocked","open"),
               "alternatePaths":("excluded","present")},
    "bearer":{"outstanding":0,"unresolved":0,"inventory":("complete","partial")}
}

def check(condition):
    if not condition:
        raise ValueError("fixture contract refused")

def identifier(value):
    check(type(value) is str and re.fullmatch("[A-Za-z0-9]{1,64}",value))

def identity(domain,incident,kind):
    identifier(incident)
    check(domain in DOMAINS and kind in ACTIONS)
    return domain,incident,kind

def unique(pairs):
    check(len(dict(pairs)) == len(pairs))
    return dict(pairs)

def classify(fields,kind):
    rules=SCHEMAS[kind]
    check(type(fields) is dict and fields.keys() <= rules.keys())
    adverse=False
    for name,value in fields.items():
        rule=rules[name]
        if rule==0:
            check(type(value) is int and 0<=value<=2147483647)
            adverse |= value!=0
        else:
            check(type(value) is str and value in rule)
            adverse |= value!=rule[0]
    if adverse:
        return "invalidated"
    return "confirmed" if fields.keys()==rules.keys() else "unknown"

def validate(raw,key,attempt,seq,lower):
    domain,incident,kind=key
    identifier(attempt)
    check(type(raw) is bytes and len(raw)<=8192)
    e=json.loads(raw.decode("utf8"),object_pairs_hook=unique)
    check(type(e) is dict and set(e)==set("v domain incident kind attempt action resource seq time fields".split()))
    check(type(e["v"]) is int and e["v"]==1)
    check((e["domain"],e["incident"],e["kind"])==key and e["attempt"]==attempt)
    check(e["resource"]==DOMAINS[domain]+"/"+kind and e["action"]==ACTIONS[kind])
    check(type(e["seq"]) is int and e["seq"]==seq)
    check(type(e["time"]) is int and lower<=e["time"]<2**63)
    return e["time"],classify(e["fields"],kind)

ID="TEXT NOT NULL CHECK(length({0}) BETWEEN 1 AND 64 AND {0} NOT GLOB '*[^A-Za-z0-9]*' AND instr({0},char(0))=0)"
class State(StrEnum):
    UNKNOWN="unknown"
    CONFIRMED="confirmed"
    INVALIDATED="invalidated"
    DUPLICATE="duplicate"

class RecoveryRequired(RuntimeError):
    pass

class ReservationConflict(ValueError):
    """A known binding conflict, reported only after a successful commit."""

TABLES={
    "cycles":"""attempt TEXT NOT NULL REFERENCES operations(attempt),cycle INTEGER NOT NULL CHECK(cycle>0),
        started INTEGER NOT NULL, PRIMARY KEY(attempt,cycle)""",
    "links":"""attempt TEXT NOT NULL,cycle INTEGER NOT NULL, seq INTEGER NOT NULL,
        PRIMARY KEY(attempt,cycle), UNIQUE(attempt,seq),
        FOREIGN KEY(attempt,cycle) REFERENCES cycles, FOREIGN KEY(attempt,seq) REFERENCES journal""",
    "incidents":"""domain TEXT NOT NULL CHECK(domain IN ('Host','Target')),incident %s,
                 PRIMARY KEY(domain,incident)"""%ID.format("incident"),
    "operations":"""domain TEXT NOT NULL, incident TEXT NOT NULL,
        kind TEXT NOT NULL CHECK(kind IN ('key','service','network','bearer')),
        attempt %s,started INTEGER NOT NULL CHECK(started>=0),
        PRIMARY KEY(domain,incident,kind),UNIQUE(attempt),
        FOREIGN KEY(domain,incident) REFERENCES incidents"""%ID.format("attempt"),
    "journal":"""attempt TEXT NOT NULL REFERENCES operations(attempt),seq INTEGER NOT NULL CHECK(seq>0),
        observed INTEGER NOT NULL,accepted INTEGER NOT NULL,raw BLOB NOT NULL,
        outcome TEXT NOT NULL CHECK(outcome IN ('confirmed','unknown','invalidated')),
        PRIMARY KEY(attempt,seq)""",
    "ticks":"wall INTEGER PRIMARY KEY NOT NULL CHECK(wall>=0)"
}

def initialize(local,witness):
    for path in (local,witness):
        Path(path).touch(exist_ok=False)
        db=sqlite3.connect(path)
        try:
            db.execute("BEGIN IMMEDIATE")
            for table,ddl in TABLES.items():
                db.execute(f"CREATE TABLE {table}({ddl}) STRICT, WITHOUT ROWID")
                for op in ("UPDATE","DELETE"):
                    db.execute(f"""CREATE TRIGGER freeze_{table}_{op} BEFORE {op} ON {table}
                        BEGIN SELECT RAISE(ABORT,'immutable'); END""")
            db.commit()
        finally:
            db.close()

class Ledger:
    def __init__(self,local,witness,verify,clock,authorize):
        self.authorize=authorize
        self.live={}
        self.peak=-1
        self.failed=False
        check(not Path(local).samefile(witness))
        self.clock,self.verify=clock,verify
        self.db=sqlite3.connect(Path(local).resolve().as_uri()+"?mode=rw",uri=True,isolation_level=None)
        self.db.execute("ATTACH DATABASE ? AS witness",(Path(witness).resolve().as_uri()+"?mode=rw",))
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA recursive_triggers=ON")
        for schema in ("main","witness"):
            check(self.db.execute(f"PRAGMA {schema}.journal_mode").fetchone()[0]=="delete")
            self.db.execute(f"PRAGMA {schema}.synchronous=FULL")

    def _append(self,table,row):
        for schema in ("main","witness"):
            self.db.execute(f"INSERT INTO {schema}.{table} VALUES ({','.join('?' for _ in row)})",row)

    def _time(self):
        try:
            now=self.clock()
            check(type(now) is int and self.peak<=now<2**63)
            self.peak=now
            high=self.db.execute("SELECT max(wall) FROM ticks").fetchone()[0]
            check(high is None or now>=high)
            if now!=high:
                self._append("ticks",(now,))
            return now
        except BaseException:
            self.failed=True
            raise

    def _verification(self,domain,kind,raw):
        try:
            ok=self.verify(domain,kind,raw)
        finally:
            end=self._time()
        return ok is True,end

    @contextmanager
    def locked(self):
        if self.failed:
            raise RecoveryRequired("discard handle and independently requalify")
        try:
            self.db.execute("BEGIN IMMEDIATE")
            for table in TABLES:
                for a,b in (("main","witness"),("witness","main")):
                    check(self.db.execute(f"SELECT * FROM {a}.{table} EXCEPT SELECT * FROM {b}.{table} LIMIT 1").fetchone() is None)
            start=self._time()
            yield start
            check(not self.failed)
            self.db.commit()
        except BaseException:
            self.failed=True
            self.db.rollback()
            raise

    def reserve(self,domain,incident,kind,attempt):
        key=identity(domain,incident,kind)
        identifier(attempt)
        with self.locked() as now:
            old=self.db.execute("SELECT attempt FROM operations WHERE domain=? AND incident=? AND kind=?",key).fetchone()
            owner=self.db.execute("SELECT domain,incident,kind FROM operations WHERE attempt=?",(attempt,)).fetchone()
            if old==(attempt,) and owner==key:
                return False
            if old is None and owner is None:
                if not self.db.execute("SELECT 1 FROM incidents WHERE domain=? AND incident=?",key[:2]).fetchone():
                    self._append("incidents",key[:2])
                self._append("operations",key+(attempt,now))
                return True
        # Let genuine clock, storage and commit failures take precedence.
        raise ReservationConflict("operation or attempt already bound")

    def _history(self,key,now):
        op=self.db.execute("SELECT attempt,started FROM operations WHERE domain=? AND incident=? AND kind=?",key).fetchone()
        if not op:
            return None
        attempt,started=op
        identifier(attempt)
        check(0<=started<=now)
        last=(0,started,started,None,"unknown")
        rows=self.db.execute("SELECT seq,observed,accepted,raw,outcome FROM journal WHERE attempt=? ORDER BY seq",(attempt,))
        prior=0
        for row in rows:
            seq,observed,accepted,raw,outcome=row
            link=self.db.execute("SELECT cycle,started FROM links JOIN cycles USING(attempt,cycle) WHERE attempt=? AND seq=?",(attempt,seq)).fetchone()
            check(link and prior<link[0] and last[2]<=link[1]<=observed)
            prior=link[0]
            check(seq==last[0]+1 and last[2]<=accepted<=now and 0<=accepted-observed<=30)
            check(validate(raw,key,attempt,seq,last[1])==(observed,outcome))
            valid,_=self._verification(key[0],key[2],raw)
            check(valid)
            last=row
        return attempt,last

    def _latest(self,attempt):
        return self.db.execute("SELECT coalesce(max(cycle),0) FROM cycles WHERE attempt=?",(attempt,)).fetchone()[0]

    def observe(self,domain,incident,kind,raw,*,cycle):
        key=identity(domain,incident,kind)
        check(type(cycle) is int and 0<cycle<2**63)
        check(type(raw) is bytes)
        with self.locked() as start:
            op=self.db.execute("SELECT attempt FROM operations WHERE domain=? AND incident=? AND kind=?",key).fetchone()
            if op is None:
                return State.UNKNOWN
            attempt=op[0]
            if self.authorize(key,attempt,cycle,raw,start) is not True:
                self._time()
                return State.UNKNOWN
            if cycle<=self._latest(attempt):
                self._time()
                return State.DUPLICATE
            self.live.pop(key,None)
            opened=start
            self._append("cycles",(attempt,cycle,start))
            self._time()
        with self.locked() as start:
            if cycle!=self._latest(attempt):
                return State.UNKNOWN
            history=self._history(key,start)
            check(history is not None)
            attempt,last=history
            if type(raw) is bytes and raw==last[3]:
                self._time()
                return State.UNKNOWN
            seq=last[0]+1
            try:
                observed,outcome=validate(raw,key,attempt,seq,last[1])
                check(opened<=observed<=start)
            except (ValueError,RecursionError):
                return State.UNKNOWN
            # Only parsing errors are routine. A callback exception is a fault.
            valid,accepted=self._verification(domain,kind,raw)
            if not valid or accepted-observed>30:
                return State.UNKNOWN
            self._append("journal",(attempt,seq,observed,accepted,raw,outcome))
            self._append("links",(attempt,cycle,seq))
        self.live[key]=cycle
        return State(outcome)

    def status(self,domain,incident,kind,*,cycle=None):
        key=identity(domain,incident,kind)
        check(cycle is None or type(cycle) is int and cycle>0)
        with self.locked() as start:
            history=self._history(key,start)
            if not history or not history[1][0]:
                return State.UNKNOWN
            attempt,(seq,observed,_,_,outcome)=history
            latest=self._latest(attempt)
            if latest!=self.live.get(key) or cycle not in (None,latest):
                return State.UNKNOWN
            check(self.db.execute("SELECT seq FROM links WHERE attempt=? AND cycle=?",(attempt,latest)).fetchone()==(seq,))
            return State(outcome) if self._time()-observed<=30 else State.UNKNOWN
