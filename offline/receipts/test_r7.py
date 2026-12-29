import json, sqlite3, tempfile, unittest
from pathlib import Path
from offline.receipts.incident import Ledger, initialize, DOMAINS, ACTIONS, SCHEMAS, State, RecoveryRequired

class Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.paths=[Path(tmp.name)/name for name in ("local","mirror")]
        initialize(*self.paths)
        self.now=100
        self.delay=0
        self.registry=set()
        self.allowed=set()
        self.open()

    def open(self):
        def verify(d,k,raw):
            self.now+=self.delay
            return (d,k,raw) in self.registry
        def authorize(key,attempt,cycle,raw,now):
            return (key,attempt,cycle,raw,now) in self.allowed
        self.l=Ledger(*self.paths,verify,lambda:self.now,authorize)
        self.addCleanup(self.l.db.close)

    def raw(self,key,sequence=1,**patch):
        d,i,k=key
        fields={n:0 if rule==0 else rule[0] for n,rule in SCHEMAS[k].items()}
        e=dict(v=1,domain=d,incident=i,kind=k,attempt=d+k,action=ACTIONS[k],
               resource=DOMAINS[d]+"/"+k,seq=sequence,time=self.now,fields=fields)
        raw=json.dumps(e|patch).encode()
        self.registry.add((d,k,raw))
        return raw

    def submit(self,key,raw,cycle):
        self.allowed.add((key,key[0]+key[2],cycle,raw,self.now))
        return self.l.observe(*key,raw,cycle=cycle)

    def start(self,key):
        d,i,k=key
        self.assertTrue(self.l.reserve(*key,d+k))
        self.assertFalse(self.l.reserve(*key,d+k))
        self.assertEqual(self.submit(key,self.raw(key),1),"confirmed")

def case(d,k,mode):
    def run(self):
        key=(d,"I",k)
        if mode=="slowWrite":
            self.l.reserve(*key,d+k)
            self.delay=31
            self.assertIs(self.submit(key,self.raw(key),1),State.UNKNOWN)
            self.assertEqual(self.l.status(*key),"unknown")
            return
        self.start(key)
        if mode=="rollback":
            self.now=130
            self.assertEqual(self.l.status(*key),"confirmed")
            self.now=131
            self.assertEqual(self.l.status(*key),"unknown")
            self.l.db.close()
            self.open()
            self.now=130
            with self.assertRaises(ValueError): self.l.status(*key)
        elif mode=="delay":
            self.delay=31
            self.assertEqual(self.l.status(*key),"unknown")
        elif mode=="reverse":
            self.now=131
            self.delay=-15
            with self.assertRaises(ValueError): self.l.status(*key)
            self.delay=0
            with self.assertRaises(RecoveryRequired): self.l.status(*key)
        elif mode=="lifecycle":
            for seq,fields,state in [(2,{},"unknown"),(3,None,"confirmed")]:
                raw=self.raw(key,seq,**({} if fields is None else {"fields":fields}))
                self.assertEqual(self.submit(key,raw,seq),state)
                self.assertEqual(self.l.status(*key),state)
            name,rule=next(iter(SCHEMAS[k].items()))
            raw=self.raw(key,4,fields={name:1 if rule==0 else rule[1]})
            self.assertEqual(self.submit(key,raw,4),"invalidated")
            self.assertEqual(self.l.status(*key),"invalidated")
            self.assertEqual(self.submit(key,raw,4),"duplicate")
        elif mode=="forged":
            raw=self.raw(key,2)
            self.registry.clear()
            with self.assertRaises(ValueError): self.l.status(*key)
            with self.assertRaises(RecoveryRequired): self.submit(key,raw,2)
        elif mode in ("commit","tick"):
            self.now=131
            if mode=="commit":
                self.l.db.set_authorizer(lambda code,a,*_: sqlite3.SQLITE_DENY
                    if code==sqlite3.SQLITE_TRANSACTION and a=="COMMIT" else sqlite3.SQLITE_OK)
            else:
                self.l.db.execute("CREATE TEMP TRIGGER fault BEFORE INSERT ON main.ticks BEGIN SELECT RAISE(ABORT,'fault'); END")
            with self.assertRaises(sqlite3.Error): self.l.status(*key)
            self.assertEqual(self.l.peak,131)
            self.l.db.set_authorizer(None)
            self.now=100
            with self.assertRaises(RecoveryRequired): self.l.status(*key)
            self.l.db.close()
            self.open()
            self.assertIs(self.l.status(*key),State.UNKNOWN)
            self.now=132
            self.assertIs(self.submit(key,self.raw(key,2),2),State.CONFIRMED)
        elif mode in ("reject","late","malformed","oversized","conflict","peer"):
            old=self.l
            if mode=="peer": self.open()
            self.now=101
            raw=self.raw(key,2)
            if mode=="reject": self.registry.remove((d,k,raw))
            if mode=="late": self.delay=31
            if mode in ("malformed","peer"): raw=b"{"
            if mode=="oversized": raw=b" "*8193
            if mode=="conflict": raw=self.raw(key,1,fields={})
            self.assertIs(self.l.observe(*key,b"x",cycle=2),State.UNKNOWN)
            self.assertIs(old.status(*key),State.CONFIRMED if mode!="late" else State.UNKNOWN)
            self.assertIs(self.submit(key,raw,2),State.UNKNOWN)
            self.delay=0
            self.assertIs(old.status(*key),State.UNKNOWN)
            self.assertIs(self.l.status(*key,cycle=2),State.UNKNOWN)
            self.assertIs(self.submit(key,self.raw(key,2),2),State.DUPLICATE)
            self.l.db.close()
            self.open()
            self.assertIs(self.l.status(*key),State.UNKNOWN)
            self.now+=1
            self.assertIs(self.submit(key,self.raw(key,2),3),State.CONFIRMED)
            self.assertIs(self.l.status(*key,cycle=2),State.UNKNOWN)
            self.assertIs(self.l.status(*key,cycle=3),State.CONFIRMED)
        else:
            bad={"domain":{"domain":"Other"},"attempt":{"attempt":"Wrong"},
                 "sequence":{"seq":12},"schema":{"extra":True},
                 "time":{"time":101},"outcome":{"fields":{}}}[mode]
            raw=self.raw(key,2,**bad)
            for schema in ("main","witness"):
                self.l.db.execute(f"INSERT INTO {schema}.cycles VALUES(?,2,100)",(d+k,))
                self.l.db.execute(f"INSERT INTO {schema}.journal VALUES(?,2,100,100,?,'confirmed')",(d+k,raw))
                self.l.db.execute(f"INSERT INTO {schema}.links VALUES(?,2,2)",(d+k,))
            with self.assertRaises(ValueError): self.l.status(*key)
    return run

for domain in DOMAINS:
    for kind in ACTIONS:
        for mode in "slowWrite rollback delay reverse lifecycle forged domain attempt sequence schema time outcome commit tick reject late malformed oversized conflict peer".split():
            setattr(Tests,f"test_{domain}_{kind}_{mode}",case(domain,kind,mode))
if __name__=="__main__":
    unittest.main()
