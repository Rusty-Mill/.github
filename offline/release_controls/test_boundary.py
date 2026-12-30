"""Independent-path controls using only disposable files and R3 snapshots."""
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from offline.release_controls import boundary as b


def evidence(domain, path, tick=100):
    return dict(b._contract(domain, path), observedAt=tick)


def decision(domain, path, snapshot):
    return b.Decision(domain, path, "Change", "Case", "Operator", "Reviewer",
                      90, 110, sha256(b.encode(snapshot)).hexdigest())


class Cases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "controls"
        b.initialize(self.root)

    def prepare(self, domain, path, snapshot, *, tick=100, approval=None):
        return b.Boundary(self.root, domain, path,
                          approval or decision(domain, path, snapshot)).prepare(
                              b.encode(snapshot), now=tick)


def guardrails(self, d):
    policy = b.controls(d)
    roles = policy["roles"]
    allowlist, scope, deny = policy["guardrails"]
    self.assertEqual(allowlist["Condition"]["ArnNotEquals"]["aws:PrincipalArn"],
                     [roles["release"], roles["service"]])
    self.assertEqual(scope["NotResource"], b.fixture(d)["a"]["service"])
    self.assertEqual(scope["Condition"]["ArnEquals"]["aws:PrincipalArn"], roles["service"])
    self.assertEqual(deny["Condition"], {"StringEquals": {"ecs:enable-execute-command": "true"}})
    self.assertEqual(deny["Effect"], "Deny")
    self.assertEqual(policy["service"][0]["Resource"], scope["NotResource"])
    self.assertEqual(policy["service"][1]["Condition"]["ArnEquals"]["ecs:cluster"],
                     b.fixture(d)["a"]["cluster"])
    self.assertEqual(len(policy["network"][0]["Resource"]), 3)
    self.assertNotIn("*", "".join(policy["network"][0]["Resource"]))
    for entry, path in zip(policy["operator"], ("service", "network"), strict=True):
        self.assertEqual(entry["Action"], "states:StartExecution")
        version = b.VERSIONS[path]
        self.assertEqual(entry["Resource"] + ":" + version, evidence(d, path)["workflow"])
        for op, value in (("Null", "false"), ("ForAnyValue:StringEquals", version),
                          ("ForAllValues:StringEquals", version)):
            self.assertEqual(entry["Condition"][op], {"states:StateMachineQualifier": value})


def release(self, d):
    item = evidence(d, "release")
    result = self.prepare(d, "release", item)
    self.assertEqual(result, (("UpdateService", b.encode(b.fixture(d)["proposed"])),))


def unsafe(self, d):
    for key in ("enableExecuteCommand", "networkConfiguration", "taskInventory"):
        item = evidence(d, "release")
        del item["current"][key]
        item["approval"]["before"] = sha256(b.encode(item["current"])).hexdigest()
        with self.assertRaises(ValueError):
            self.prepare(d, "release", item)
    for field, value in (("enableExecuteCommand", True), ("pendingCount", 1),
                         ("desiredCount", True), ("forceNewDeployment", True)):
        item = evidence(d, "release")
        item["current"][field] = value
        with self.assertRaises(ValueError):
            self.prepare(d, "release", item)
    for change in ("public", "image", "task", "role", "sidecar"):
        item = evidence(d, "release")
        current, definition = item["current"], item["definition"]
        if change == "public":
            current["networkConfiguration"]["awsvpcConfiguration"]["assignPublicIp"] = "ENABLED"
        elif change == "task":
            current["taskInventory"][0]["enableExecuteCommand"] = True
        elif change == "role":
            definition["executionRoleId"] = "other"
        elif change == "sidecar":
            definition["containerDefinitions"].append({})
        else:
            definition["containerDefinitions"][0]["image"] = "registry.invalid/name:latest"
        item["approval"]["before"] = sha256(b.encode(current)).hexdigest()
        item["approval"]["definition"] = sha256(b.encode(definition)).hexdigest()
        with self.assertRaises(ValueError):
            self.prepare(d, "release", item)


def stop(self, d):
    item = evidence(d, "service")
    (self.root / (d + "-release")).unlink()
    (self.root / (d + "-network")).unlink()
    for bad in (dict(item, scheduledScalingSuspended=False), dict(item, desiredCount=1),
                dict(item, ownedTasks=[]), dict(item, enableExecuteCommand=True),
                dict(item, rollbackFenced=False), dict(item, scaleOutSuspended=False)):
        with self.assertRaises(ValueError):
            self.prepare(d, "service", bad)
    result = self.prepare(d, "service", item)
    self.assertEqual([row[0] for row in result], ["UpdateService", "StopTask"])
    self.assertEqual(json.loads(result[0][1]),
                     dict(service=item["service"], cluster=item["cluster"], desiredCount=0))
    self.assertEqual(json.loads(result[1][1]), dict(cluster=item["cluster"], task="fixture-task"))


def quarantine(self, d):
    item = evidence(d, "network")
    (self.root / (d + "-release")).unlink()
    (self.root / (d + "-service")).unlink()
    for bad in (dict(item, associations=[]), dict(item, denyAcl="wrong"),
                dict(item, alternatePathsExcluded=False), dict(item, eniSubnets=[]),
                dict(item, vpc="other"), dict(item, denyEgressBothFamilies=False),
                dict(item, associations=list(reversed(item["associations"])))):
        with self.assertRaises(ValueError):
            self.prepare(d, "network", bad)
    result = self.prepare(d, "network", item)
    self.assertEqual(len(result), 2)
    for (action, body), assoc in zip(result, item["associations"]):
        self.assertEqual(action, "ReplaceNetworkAclAssociation")
        self.assertEqual(json.loads(body), dict(AssociationId=assoc["id"], NetworkAclId=item["denyAcl"]))


def refusal(self, d, path):
    item = evidence(d, path)
    other = "Host" if d == "Target" else "Target"
    for bad in (evidence(other, path), dict(item, version="latest"),
                dict(item, version=["1", "2"]), dict(item, workflow="alias"),
                dict(item, roleId="changed"), dict(item, complete=False),
                dict(item, writersFenced=False), dict(item, observedAt=99),
                dict(item, observedAt=101), dict(item, endpoint="elsewhere"),
                dict(item, policyDigest="a"*64), dict(item, installation=0),
                dict(item, executor=b.controls(other)["roles"][path])):
        with self.assertRaises(ValueError):
            self.prepare(d, path, bad)
    a = decision(d, path, item)
    for bad in (replace(a, requester=a.reviewer), replace(a, issued=101),
                replace(a, expires=100), replace(a, domain=other),
                replace(a, snapshot_digest="0"*64)):
        with self.assertRaises(ValueError):
            self.prepare(d, path, item, approval=bad)
    raw = b.encode(item).replace(b'"complete":true', b'"complete":false,"complete":true')
    with self.assertRaises(ValueError):
        b.Boundary(self.root, d, path, a).prepare(raw, now=100)


def durable(self, d, path):
    item = evidence(d, path)
    a = decision(d, path, item)
    with closing(sqlite3.connect(self.root / (d + "-" + path))) as db:
        db.execute("BEGIN IMMEDIATE")
        with self.assertRaises(sqlite3.OperationalError):
            self.prepare(d, path, item)
    self.prepare(d, path, item)
    for replay in (a, replace(a, incident="new"), replace(a, operation="new")):
        with self.assertRaises(sqlite3.IntegrityError):
            self.prepare(d, path, item, approval=replay)
    older = evidence(d, path, 99)
    retry = replace(decision(d, path, older), operation="other", incident="other")
    with self.assertRaises(ValueError):
        self.prepare(d, path, older, tick=99, approval=retry)


def case(fn, *args):
    def test(self):
        fn(self, *args)
    return test


for domain in ("Host", "Target"):
    for func in (guardrails, release, unsafe, stop, quarantine):
        setattr(Cases, f"test_{domain}_{func.__name__}", case(func, domain))
    for kind in b.VERSIONS:
        for func in (refusal, durable):
            setattr(Cases, f"test_{domain}_{kind}_{func.__name__}", case(func, domain, kind))
