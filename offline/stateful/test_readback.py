import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from offline.receipts import incident as r8
from offline.containment.workflow import Request, Delivery, steps
from offline.stateful.readback import Simulator, Sample, Fault, Quality, create_provider


def request(domain,kind):
    return Request(domain,"Incident",kind,domain+kind,1,1,100)


def positive(req):
    return {name:0 if rule==0 else rule[0] for name,rule in r8.SCHEMAS[req.kind].items()}


class Cases(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.paths=[Path(tmp.name)/n for n in ("ledger","mirror")]
        self.provider=Path(tmp.name)/"provider"
        r8.initialize(*self.paths)
        create_provider(self.provider)

    def open(self,*approvals):
        sim=Simulator(self.paths,self.provider,approvals)
        self.addCleanup(sim.close)
        return sim

    def test_independent(self):
        reqs=[request(d,k) for d in r8.DOMAINS for k in r8.ACTIONS]
        sim=self.open(*reqs)
        sim.seed(reqs[1],protected=1)
        sim.seed(reqs[2],alternatePaths="present")
        sim.seed(reqs[-1],**positive(reqs[-1]))
        states=[sim.run(q,start=100,read_at=100).state.value for q in reqs]
        self.assertEqual(states,["confirmed","invalidated","invalidated","invalidated"]+["confirmed"]*4)
        self.assertEqual(sim.db.execute("SELECT count(*) FROM events WHERE resource LIKE '%/bearer'").fetchone(),(0,))

    def test_binding(self):
        q=request("Host","service")
        sim=self.open(q)
        for alt in (replace(q,attempt="wrong"),replace(q,incident="Other"),
                    replace(q,domain="Target"),replace(q,kind="network")):
            self.assertIs(sim.run(alt,start=100,read_at=101).delivery,Delivery.REFUSED)
        self.assertEqual(sim.db.execute("SELECT count(*) FROM events").fetchone(),(0,))

    def test_unbound_and_duplicates(self):
        q=request("Host","network")
        later=replace(q,issued=101,cycle=2,sequence=2)
        wrong=replace(later,attempt="Other",cycle=3)
        sim=self.open(q,later,wrong)
        def count():
            return sim.db.execute("SELECT count(*) FROM proofs").fetchone()[0]
        self.assertIs(sim.run(later,start=101,read_at=101).delivery,Delivery.REFUSED)
        self.assertEqual(count(),0)
        q=replace(q,issued=101)
        sim.close()
        sim=self.open(q,later,wrong)
        for item in (q,later):
            self.assertIs(sim.run(item,start=101,read_at=101).state,r8.State.CONFIRMED)
        for item in (q,later,wrong):
            result=sim.run(item,start=101,read_at=102)
            self.assertIs(result.delivery,Delivery.REFUSED)
            self.assertEqual(result.received,())
        self.assertEqual(count(),2)


def fault_case(req,step,mode):
    def test(self):
        follow=replace(req,cycle=2,sequence=1 if mode is Fault.INTERRUPT else 2,issued=105)
        sim=self.open(req,follow)
        def send():
            return sim.run(req,start=100,read_at=103,fault=(step,mode))
        if mode is Fault.INTERRUPT:
            with self.assertRaises(InterruptedError):
                send()
        else:
            result=send()
            self.assertIs(result.delivery,Delivery.ACK if mode is Fault.DEFERRED else Delivery.UNCERTAIN)
            self.assertEqual(result.received[0].sampled,103)
        sim.close()
        sim=self.open(req,follow)
        events=sim.db.execute("SELECT step,done FROM events ORDER BY rowid").fetchall()
        done=mode in (Fault.LOST_AFTER,Fault.INTERRUPT)
        self.assertEqual(events[-1],(step,done))
        self.assertEqual([x for x,_ in events],list(steps(req)[:steps(req).index(step)+1]))
        self.assertIs(sim.run(req,start=103,read_at=103).delivery,Delivery.REFUSED)
        outcome=sim.run(follow,start=105,read_at=107)
        self.assertIs(outcome.delivery,Delivery.READ_ONLY)
        expected=r8.State.CONFIRMED if done and step==steps(req)[-1] else r8.State.INVALIDATED
        self.assertIs(outcome.state,expected)
        if mode is not Fault.INTERRUPT:
            self.assertIs(result.state,expected)
        self.assertEqual(sim.db.execute("SELECT count(*) FROM events").fetchone(),(len(events),))
    return test


def samples_case(req):
    def test(self):
        series=[replace(req,cycle=n,sequence=n,issued=100+3*n) for n in range(1,11)]
        sim=self.open(*series)
        sim.seed(req,**positive(req))
        for n,q in enumerate(series):
            when=q.issued+2
            a=Sample(q,q.resource,"primary",when,tuple(positive(q).items()))
            b=replace(a,source="audit")
            name=next(iter(positive(q)))
            rule=r8.SCHEMAS[q.kind][name]
            bad=tuple((positive(q)|{name:1 if rule==0 else rule[1]}).items())
            samples,quality=[
                ((a,b),Quality.COMPLETE),
                ((a,replace(b,sampled=when-1)),Quality.TIME),
                ((a,replace(b,sampled=when+1)),Quality.TIME),
                ((a,replace(b,fields=bad)),Quality.CONFLICT),
                ((a,),Quality.PARTIAL),
                ((),Quality.MISSING),
                ((a,replace(b,resource="other")),Quality.INVALID),
                ((a,a),Quality.INVALID),
                ((a,replace(b,fields=b.fields+b.fields)),Quality.INVALID),
                ((a,b),Quality.COMPLETE)
            ][n]
            result=sim.run(q,start=q.issued,read_at=when,samples=samples)
            self.assertIs(result.quality,quality)
            self.assertIs(result.state,r8.State.CONFIRMED if n in (0,9) else r8.State.UNKNOWN)
            if n:
                self.assertIs(sim.ledger.status(*q.key,cycle=1),r8.State.UNKNOWN)
        sim.tick+=31
        self.assertIs(sim.ledger.status(*q.key,cycle=10),r8.State.UNKNOWN)
    return test


for d in r8.DOMAINS:
    for k in r8.ACTIONS:
        q=request(d,k)
        setattr(Cases,f"test_{d}_{k}_samples",samples_case(q))
        for step in steps(q):
            for mode in Fault:
                setattr(Cases,f"test_{d}_{k}_{step}_{mode.name}",fault_case(q,step,mode))
