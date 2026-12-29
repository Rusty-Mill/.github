"""Independent R7 adaptation of R6 time/evidence/recovery harness.
Runs exact candidate only, with synthetic authorization/verifier registries and disposable DBs.
No network, credentials, provider operations or existing ledger.
"""
import csv, json, itertools, sqlite3, tempfile, sys, os, multiprocessing as mp
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
from offline.receipts import incident as r
ROWS=[]
def cap(fn):
    try:return str(fn())
    except Exception as e:return "refused:"+type(e).__name__
def rec(d,k,case,want,fn,scope="contract"):
    got=cap(fn); want=str(want)
    ok=got.startswith("refused:") if want=="refused" else got==want
    ROWS.append(dict(domain=d,kind=k,case=case,expected=want,observed=got,scope=scope,result="PASS" if ok else "ADVERSE"))
    return got
class Harness:
    def __init__(self,d,k,td):
        self.d,self.k=d,k; self.p=[Path(td)/n for n in ("local","witness")]
        r.initialize(*self.p); self.clock=100; self.auth=set();self.allow=set();self.actions=[]
        self.k3=(d,"Incident",k);self.handles=[];self.l=self.open()
    def open(self):
        l=r.Ledger(*self.p,self.verify,lambda:self.clock,self.authorize);self.handles.append(l);return l
    def reopen(self):
        self.l.db.close();self.l=self.open()
    def authorize(self,key,attempt,cycle,raw,start):
        return (key,attempt,cycle,raw,start) in self.allow
    def verify(self,d,k,raw):
        if self.actions:
            change,mode=self.actions.pop(0);self.clock=change
            if mode=="raise":raise RuntimeError("synthetic verifier refusal")
            if mode!="registry":return mode
        return (d,k,raw) in self.auth
    def msg(self,seq=1,t=None,fields=None,key=None,attempt="Attempt",**kw):
        d,i,k=key or self.k3
        e=dict(v=1,domain=d,incident=i,kind=k,attempt=attempt,action=r.ACTIONS[k],
               resource=r.DOMAINS[d]+"/"+k,seq=seq,time=self.clock if t is None else t,
               fields={n:0 if v==0 else v[0] for n,v in r.SCHEMAS[k].items()} if fields is None else fields)
        e.update(kw); b=json.dumps(e,separators=(",",":")).encode();self.auth.add((d,k,b));return b
    def reserve(self,key=None,attempt="Attempt",l=None):
        return (l or self.l).reserve(*(key or self.k3),attempt)
    def observe(self,b,cycle,allow=True,key=None,attempt="Attempt",l=None):
        key=key or self.k3;l=l or self.l
        if allow:self.allow.add((key,attempt,cycle,b,self.clock))
        return l.observe(*key,b,cycle=cycle)
    def status(self,cycle=None,key=None,l=None):
        return (l or self.l).status(*(key or self.k3),cycle=cycle)
    def values(self,table,field="count(*)",where="",params=()):
        return tuple(self.l.db.execute(f"SELECT {field} FROM {s}.{table} {where}",params).fetchone()[0] for s in ("main","witness"))
    def ticks(self):return self.values("ticks","max(wall)")
    def start(self,n=1):
        assert self.reserve()
        for i in range(1,n+1):assert self.observe(self.msg(i),i)==r.State.CONFIRMED
    def close(self):
        for l in self.handles:l.db.close()
@contextmanager
def fixture(d,k):
    with tempfile.TemporaryDirectory() as td:
        h=Harness(d,k,td)
        try:yield h
        finally:h.close()
def pair(d,k):
    def q(label,want,fn,scope="contract"):return rec(d,k,label,want,fn,scope)
    # New concern: unreserved operation lookup escapes locked() before authorization and latches unrelated positive.
    for other in ((d,"Unreserved",k),(next(x for x in r.DOMAINS if x!=d),"Incident",k),(d,"Incident",next(x for x in r.ACTIONS if x!=k))):
        with fixture(d,k) as h:
            h.start();h.clock=101
            q("unrelated unreserved unauthorized "+"/".join(other),"unknown",lambda:h.observe(b"{}",2,False,key=other),"F2-unreserved")
            q("unrelated unreserved leaves accepted current "+"/".join(other),"confirmed",h.status,"F2-unreserved")
            q("unrelated unreserved history untouched "+"/".join(other),(1,1),lambda:h.values("journal"))
            q("unrelated unreserved marker untouched "+"/".join(other),(1,1),lambda:h.values("cycles"))
    # Deterministic expected reserve refusal, previous R6 semantics permit further operations.
    for conflict in ("same-operation","cross-operation"):
        with fixture(d,k) as h:
            h.start()
            key=h.k3 if conflict=="same-operation" else (d,"Different",k)
            att="Different" if conflict=="same-operation" else "Attempt"
            q("reserve conflict "+conflict,"refused",lambda:h.reserve(key,att))
            q("reserve conflict no journal change "+conflict,(1,1),lambda:h.values("journal"))
            q("reserve conflict leaves independent accepted current "+conflict,"confirmed",h.status,"availability-contract")
def ambiguous(d,k,phase):
    with fixture(d,k) as h:
        h.start();h.clock=101
        class LostAck:
            def __init__(self,db):self.db=db;self.n=0
            def __getattr__(self,name):return getattr(self.db,name)
            def commit(self):
                self.db.commit();self.n+=1
                if self.n==phase:raise sqlite3.OperationalError("synthetic lost successful commit acknowledgment")
        h.l.db=LostAck(h.l.db)
        rec(d,k,f"phase {phase} ambiguous committed transaction","refused:OperationalError",lambda:h.observe(h.msg(2),2))
        rec(d,k,f"phase {phase} affected handle latch","refused:RecoveryRequired",h.status)
        rec(d,k,f"phase {phase} marker durable",(2,2),lambda:h.values("cycles"))
        rec(d,k,f"phase {phase} journal durable",(1,1) if phase==1 else (2,2),lambda:h.values("journal"))
        rec(d,k,f"phase {phase} link durable",(1,1) if phase==1 else (2,2),lambda:h.values("links"))
        h.reopen()
        rec(d,k,f"phase {phase} reopened historical status not confirmation","unknown",h.status)
        rec(d,k,f"phase {phase} reopened explicit cycle not confirmation","unknown",lambda:h.status(2))
        h.clock=102
        rec(d,k,f"phase {phase} new independent cycle","confirmed",lambda:h.observe(h.msg(2 if phase==1 else 3),3))
def global_latch(d):
    with fixture(d,"key") as h:
        for j,k in enumerate(r.ACTIONS):
            key=(d,"SameIncident",k);att=f"A{j}"
            assert h.reserve(key,att);assert h.observe(h.msg(key=key,attempt=att),1,key=key,attempt=att)==r.State.CONFIRMED
        h.clock=101
        rec(d,"all","unrelated unknown incident submission","unknown",lambda:h.observe(b"{}",2,False,key=(d,"Unreserved","key")),"F2-unreserved")
        for k in r.ACTIONS:
            rec(d,k,"unrelated input must not poison separately confirmed outcomes","confirmed",lambda:h.status(key=(d,"SameIncident",k)),"F2-unreserved")
        rec(d,"all","all old journal rows intact",(4,4),lambda:h.values("journal"))
        rec(d,"all","all old cycle markers intact",(4,4),lambda:h.values("cycles"))

if __name__=="__main__":
    import concurrent.futures
    def run_one(args):
        d,k=args
        pair(d,k)
        for phase in (1,2):
            ambiguous(d,k,phase)
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        list(pool.map(run_one,itertools.product(r.DOMAINS,r.ACTIONS)))
    for d in r.DOMAINS:
        global_latch(d)
    ROWS.sort(key=lambda x:(x["domain"],x["kind"],x["case"]))
    print(r.__file__,Counter(row["result"] for row in ROWS),file=sys.stderr)
    writer=csv.DictWriter(sys.stdout,fieldnames=ROWS[0],lineterminator="\n")
    writer.writeheader()
    writer.writerows(ROWS)
    sys.exit(int(len(ROWS)!=286 or any(x["result"]!="PASS" for x in ROWS)))
