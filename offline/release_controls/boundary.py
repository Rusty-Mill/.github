"""Source-only plan compiler. No AWS client, provider calls or execution route."""
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess

from offline.receipts.incident import check, identifier, unique

HERE = Path(__file__).resolve().parent
FIXTURES = "68cf90b6e8dfce76efd8e4b25750242a8204c11a0225050e3e18823482f810d2"
BUILDER = "c877eb1c3a6778031b9347d09ed7cdedf1a07b610d7484bf449a9f1554b33cfb"
VERSIONS = {"release": "1", "service": "2", "network": "3"}


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def checked_file(name, expected):
    raw = (HERE / name).read_bytes().replace(b"\r\n", b"\n")
    check(sha256(raw).hexdigest() == expected)
    return raw


def fixture(domain):
    check(type(domain) is str and domain in ("Host", "Target"))
    raw = checked_file("r3-builder-fixtures.json", FIXTURES)
    return json.loads(raw, object_pairs_hook=unique)[domain]


def controls(domain):
    """Review fragments only. No full IAM evaluation or new grants."""
    f = fixture(domain)
    a = f["a"]
    _, _, _, region, account, _ = a["cluster"].split(":")
    role = f"arn:aws:iam::{account}:role/Hive{domain}"
    stop = role + "ServiceStop"
    deploy = role + "ReleaseExecutor"
    service = a["service"]
    workflow = f"arn:aws:states:{region}:{account}:stateMachine:Hive{domain}"
    qualifier = "states:StateMachineQualifier"
    subnets = f["current"]["networkConfiguration"]["awsvpcConfiguration"]["subnets"]
    ec2 = f"arn:aws:ec2:{region}:{account}:"
    cluster = a["cluster"].split("/")[-1]
    return {
        "guardrails": [
            dict(Sid="ConstrainServiceUpdates", Effect="Deny", Action="ecs:UpdateService",
                 Resource="*", Condition={"ArnNotEquals": {"aws:PrincipalArn": [deploy, stop]}}),
            dict(Sid="ConstrainStopDestination", Effect="Deny", Action="ecs:UpdateService",
                 NotResource=service, Condition={"ArnEquals": {"aws:PrincipalArn": stop}}),
            dict(Sid="DenyEnablingExecForCustody", Effect="Deny",
                 Action=["ecs:CreateService", "ecs:UpdateService"], Resource="*",
                 Condition={"StringEquals": {"ecs:enable-execute-command": "true"}}),
        ],
        "operator": [
            dict(Effect="Allow", Action="states:StartExecution", Resource=workflow + name,
                 Condition={"Null": {qualifier: "false"},
                            "ForAnyValue:StringEquals": {qualifier: VERSIONS[name]},
                            "ForAllValues:StringEquals": {qualifier: VERSIONS[name]}})
            for name in ("service", "network")
        ],
        "roles": {"release": deploy, "service": stop, "network": role + "NetworkQuarantine"},
        "service": [
            dict(Effect="Allow", Action="ecs:UpdateService", Resource=service),
            dict(Effect="Allow", Action="ecs:StopTask",
                 Resource=f"arn:aws:ecs:{region}:{account}:task/{cluster}/*",
                 Condition={"ArnEquals": {"ecs:cluster": a["cluster"]}}),
        ],
        "network": [dict(Effect="Allow", Action="ec2:ReplaceNetworkAclAssociation",
                         Resource=[ec2 + "network-acl/acl-deny-" + domain] +
                                  [ec2 + "subnet/" + s for s in subnets])],
    }


def _contract(domain, path):
    f = fixture(domain)
    a = f["a"]
    check(type(path) is str and path in VERSIONS)
    policy = controls(domain)
    _, _, _, region, account, _ = a["cluster"].split(":")
    header = dict(schema=1, app=f["app"], installation=f["installation"],
                  repository=f["repository"], domain=domain, path=path,
                  version=VERSIONS[path], account=account, region=region,
                  workflow=f"arn:aws:states:{region}:{account}:stateMachine:Hive{domain}{path}:{VERSIONS[path]}",
                  executor=policy["roles"][path], roleId=f"fixture-{domain}-{path}",
                  policyDigest=sha256(encode(policy)).hexdigest(),
                  endpoint=f"{path}.{region}.invalid", complete=True,
                  writersFenced=True, observedAt=None)
    if path == "release":
        return dict(header, approval=f["a"], current=f["current"], definition=f["definition"])
    if path == "service":
        return dict(header, cluster=a["cluster"], service=a["service"],
                    dedicatedCluster=True, scheduledScalingSuspended=True,
                    scaleOutSuspended=True, rollbackFenced=True,
                    ownedTasks=[{"service": a["service"], "task": "fixture-task"}])
    subnets = f["current"]["networkConfiguration"]["awsvpcConfiguration"]["subnets"]
    return dict(header, vpc="fixture-vpc-" + domain, denyAcl="acl-deny-" + domain,
                denyIngressBothFamilies=True, denyEgressBothFamilies=True,
                dedicated=True, eniSubnets=subnets, alternatePathsExcluded=True,
                associations=[dict(subnet=s, id="association-" + s) for s in subnets])


def _commands(snapshot):
    path = snapshot["path"]
    if path == "release":
        # Run the reviewed R3 code on the pinned fixture only, never on caller code.
        code = checked_file("embedded-builder.cjs", BUILDER).decode("ascii")
        code += """
const f = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
process.stdout.write(releaseBody(f.a, f.current, f.definition, f.proposed));
"""
        f = fixture(snapshot["domain"])
        node = shutil.which("node")
        check(node is not None)
        env = {"SystemRoot": os.environ["SystemRoot"]} if os.name == "nt" else {}
        body = subprocess.run([node, "-e", code], input=encode(f), capture_output=True,
                              timeout=5, check=True, env=env).stdout
        check(body == encode(f["proposed"]))
        return (("UpdateService", body),)
    if path == "service":
        cluster = snapshot["cluster"]
        stop = dict(cluster=cluster, service=snapshot["service"], desiredCount=0)
        tasks = (("StopTask", encode(dict(cluster=cluster, task=t["task"])))
                 for t in snapshot["ownedTasks"])
        return (("UpdateService", encode(stop)), *tasks)
    return tuple(("ReplaceNetworkAclAssociation",
                  encode(dict(AssociationId=a["id"], NetworkAclId=snapshot["denyAcl"])))
                 for a in snapshot["associations"])


@dataclass(frozen=True)
class Decision:
    """Independent synthetic input. Authentication is outside this fixture."""
    domain: str
    path: str
    operation: str
    incident: str
    requester: str
    reviewer: str
    issued: int
    expires: int
    snapshot_digest: str


def initialize(directory):
    root = Path(directory).resolve()
    root.mkdir()
    for domain in ("Host", "Target"):
        for path in VERSIONS:
            with closing(sqlite3.connect(root / (domain + "-" + path))) as db:
                db.execute("CREATE TABLE scope(domain TEXT, path TEXT) STRICT")
                db.execute("""CREATE TABLE consumed(
                    operation TEXT PRIMARY KEY, incident TEXT UNIQUE NOT NULL,
                    tick INTEGER NOT NULL, snapshot TEXT NOT NULL) STRICT""")
                with db:
                    db.execute("INSERT INTO scope VALUES(?,?)", (domain, path))


class Boundary:
    """Trusted constructor inputs model a preloaded, independently reviewed decision."""
    def __init__(self, directory, domain, path, decision):
        _contract(domain, path)
        check(type(decision) is Decision and decision.domain == domain and decision.path == path)
        for value in (decision.operation, decision.incident, decision.requester, decision.reviewer):
            identifier(value)
        check(decision.requester != decision.reviewer)
        check(type(decision.issued) is int and type(decision.expires) is int)
        check(0 <= decision.issued < decision.expires < 2**63)
        self._file = Path(directory).resolve() / (domain + "-" + path)
        self._decision = decision

    def prepare(self, raw, *, now):
        d = self._decision
        check(type(now) is int and d.issued <= now < d.expires)
        check(type(raw) is bytes and len(raw) <= 16384)
        observed = json.loads(raw.decode("utf8"), object_pairs_hook=unique)
        expected = dict(_contract(d.domain, d.path), observedAt=now)
        # Compare canonical bytes to distinguish false from 0 and reject extra keys.
        check(encode(observed) == encode(expected))
        digest = sha256(encode(expected)).hexdigest()
        check(d.snapshot_digest == digest)
        commands = _commands(expected)
        # A crash after commit burns the operation, including lost output.
        with closing(sqlite3.connect(self._file.as_uri()+"?mode=rw", uri=True, timeout=0)) as db:
            db.execute("PRAGMA synchronous=FULL")
            with db:
                db.execute("BEGIN IMMEDIATE")
                check(db.execute("SELECT * FROM scope").fetchall() == [(d.domain, d.path)])
                high, = db.execute("SELECT max(tick) FROM consumed").fetchone()
                check(high is None or high <= now)
                db.execute("INSERT INTO consumed VALUES(?,?,?,?)",
                           (d.operation, d.incident, now, digest))
        return commands
