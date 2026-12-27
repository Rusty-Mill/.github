"""Single-use protected queue canary. No process entry point or credential discovery."""
import hashlib
import secrets
from datetime import datetime
import json
import re
import time
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from typing import Callable

from scripts import dottius_admission as reports, dottius_queue as policy
from scripts.dottius_dispatcher import positive
from scripts.dottius_observe import revoke
from scripts.dottius_transport import BRANCH, HOST_ID, ROOT, matches, request, require
from scripts.dottius_webhook import unique_object

# No production workflow or pod imports this package. Provision separately, once.
SCHEMA = """
CREATE TABLE canary(
 slot INTEGER PRIMARY KEY CHECK(slot=1),
 revision TEXT NOT NULL, registry TEXT NOT NULL, repo_id INTEGER NOT NULL, pr INTEGER NOT NULL,
 head TEXT NOT NULL, report INTEGER NOT NULL, grant_id TEXT NOT NULL,
 expires INTEGER NOT NULL, started INTEGER NOT NULL,
 node TEXT, base TEXT, review TEXT, entry TEXT, revoked INTEGER, outcome TEXT,
 FOREIGN KEY(report,repo_id,pr,head) REFERENCES reports(run_id,repo_id,pr,head)
)
"""
MUTATION = """mutation($input:EnqueuePullRequestInput!) {
 enqueuePullRequest(input:$input) { clientMutationId mergeQueueEntry { id } }
}"""
READ = dict(actions="read", checks="read", contents="read", pull_requests="read", merge_queues="read")
WRITE = dict(merge_queues="write")
SHA = re.compile("[0-9a-f]{40}")


HOST_READ = {"contents": "read", "variables": "read"}


@dataclass(frozen=True)
class AppIdentity:
    app_id: int
    installation: int
    slug: str
    repository: int


# Enroll both dedicated Apps together in a separately reviewed release.
HOST_IDENTITY = None
TARGET_IDENTITY = None


@dataclass(frozen=True)
class Provider:
    service: str
    issuer: str
    key_version: str


HOST_PROVIDER = None
TARGET_PROVIDER = None


@dataclass(frozen=True)
class SigningRequest:
    provider: Provider
    identity: AppIdentity
    role: str
    revision: str
    nonce: str


@dataclass(frozen=True)
class SigningReply:
    request: SigningRequest
    expires: int
    jwt: str = field(repr=False)


@dataclass(frozen=True)
class AppSigner:
    """The trusted launcher supplies a separately authenticated provider channel."""
    app_id: int
    installation: int
    provider: Provider
    revision: str
    sign: Callable[[SigningRequest], SigningReply] = field(repr=False)


def provider(host):
    for item in (HOST_PROVIDER, TARGET_PROVIDER):
        require(type(item) is Provider and all(
            type(value) is str and re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", value)
            for value in (item.service, item.issuer, item.key_version)))
    require(HOST_PROVIDER.service != TARGET_PROVIDER.service
            and HOST_PROVIDER.issuer != TARGET_PROVIDER.issuer)
    return HOST_PROVIDER if host else TARGET_PROVIDER


@dataclass(frozen=True)
class Clock:
    """Carry the latest observed or elapsed-projected UTC across blocking calls."""
    tick: float
    utc: float

    @classmethod
    def sample(cls):
        return cls(time.perf_counter(), time.time())

    def advance(self, expires, maximum):
        now = Clock.sample()
        elapsed = now.tick - self.tick
        require(elapsed >= 0 and expires - now.utc <= maximum)
        return Clock(now.tick, max(now.utc, self.utc + elapsed))

    def jwt_check(self, expires, start, budget):
        now = self.advance(expires, 120)
        require(now.tick - start <= budget and 5 < expires - now.utc <= 120)
        return now


@dataclass
class Lease:
    """One synchronous borrower. Each observation can only shorten the lease."""
    secret: str = field(repr=False)
    expires: float
    deadline: float
    last_tick: float

    def current(self):
        now = Clock.sample()
        remaining = self.expires - now.utc
        require(now.tick >= self.last_tick and 5 < remaining <= 3600)
        self.last_tick = now.tick
        self.deadline = min(self.deadline, now.tick + remaining)
        require(self.deadline - now.tick > 5)
        return self.secret


def installation_lease(bearer, doc, issued):
    stamp = doc.get("expires_at")
    require(type(stamp) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", stamp))
    expires = datetime.fromisoformat(stamp).timestamp()
    received = issued.advance(expires, 3600)
    remaining = expires - received.utc
    require(30 < remaining <= 3600)
    return Lease(bearer, expires, received.tick + remaining, received.tick)


def identity(host):
    reader, target = HOST_IDENTITY, TARGET_IDENTITY
    for pin in (reader, target):
        require(type(pin) is AppIdentity and positive(pin.app_id)
                and positive(pin.installation) and positive(pin.repository)
                and type(pin.slug) is str and re.fullmatch("[a-z0-9]+(?:-[a-z0-9]+)*", pin.slug)
                and pin.app_id not in (5980572, 6312250)
                and pin.installation not in (int(policy.INSTALLATION_ID), 195236441)
                and pin.slug != policy.APP_SLUG)
    require(reader.app_id != target.app_id and reader.installation != target.installation
            and reader.slug != target.slug and reader.repository == HOST_ID
            and target.repository != HOST_ID)
    return reader if host else target


@dataclass(frozen=True)
class BrokerRequest:
    identity: AppIdentity
    provider: Provider
    revision: str
    operation: str
    role: str
    nonce: str


@dataclass(frozen=True)
class BrokerReply:
    request: BrokerRequest
    repository_name: str
    expires_at: str
    remaining: float
    bearer: str = field(repr=False)


@dataclass(frozen=True)
class TargetClient:
    """Only the authenticated exchange capability crosses into the launcher."""
    app_id: int
    installation: int
    provider: Provider
    revision: str
    operation: str
    exchange: Callable[[BrokerRequest], BrokerReply] = field(repr=False)


def validate_client(item):
    pin = identity(False)
    require(type(item) is TargetClient and positive(item.app_id) and item.app_id == pin.app_id
            and positive(item.installation) and item.installation == pin.installation
            and type(item.provider) is Provider and item.provider == provider(False)
            and type(item.revision) is str and SHA.fullmatch(item.revision)
            and type(item.operation) is str and re.fullmatch("[a-zA-Z0-9_-]{16,80}", item.operation)
            and callable(item.exchange))
    return pin


def validate_signer(item, installation, host):
    pin = identity(host)
    require(type(item) is AppSigner and positive(item.app_id) and positive(item.installation)
            and type(item.provider) is Provider and item.provider == provider(host)
            and type(item.revision) is str and SHA.fullmatch(item.revision)
            and callable(item.sign) and positive(installation) and item.app_id == pin.app_id
            and item.installation == installation == pin.installation)
    return pin


def mint(item, repo_id, permissions, *, host_installation=None):
    """Qualify the very same JWT used for this one installation-token POST."""
    require(host_installation is not None)
    return _exchange(item, repo_id, permissions, host_installation)


def _exchange(item, repo_id, permissions, host_installation):
    """Run only where the corresponding signing capability is held."""
    host = host_installation is not None
    installation = host_installation if host else identity(False).installation
    pin = validate_signer(item, installation, host)
    require(positive(repo_id) and repo_id == pin.repository)
    require(permissions == HOST_READ if host else permissions in (READ, WRITE))
    expected = HOST_READ if host else READ | WRITE
    path = f"/app/installations/{installation}"
    try:
        role = "host" if host else ("target-read" if permissions == READ else "target-write")
        challenge = SigningRequest(item.provider, pin, role, item.revision, secrets.token_hex(32))
        start = Clock.sample()
        reply = item.sign(challenge)
        require(type(reply) is SigningReply and type(reply.request) is SigningRequest
                and reply.request == challenge and positive(reply.expires))
        jwt = reply.jwt
        require(type(jwt) is str and jwt.isascii() and jwt.isprintable()
                and jwt.strip() == jwt and 0 < len(jwt) <= 8192)
        signed = start.jwt_check(reply.expires, start.tick, 5)
        code, doc = request("GET", path, jwt)
        require(code == 200 and matches(doc, id=installation, app_id=item.app_id,
                                        target_type="Organization", target_id=policy.OWNER_ID,
                                        repository_selection="selected")
                and matches(doc["account"], id=policy.OWNER_ID, login=policy.OWNER)
                and doc["suspended_at"] is None)
        require(doc["app_slug"] == pin.slug)
        require(doc["permissions"] in (expected, dict(expected, metadata="read")))
        issued = signed.jwt_check(reply.expires, start.tick, 10)
    except Exception:
        raise ValueError("App signer qualification failed") from None
    status, result = request("POST", path + "/access_tokens", jwt,
                             {"repository_ids": [repo_id], "permissions": permissions})
    require(type(result) is dict and result.get("token") != jwt)
    return status, result, issued


@dataclass(frozen=True)
class Permit:
    revision: str
    registry: str
    repo_id: int
    pr: int
    head: str
    report: int
    grant_id: str
    expires: int


def protected_authority(host_get, read_exclusive_grant):
    """Bind an independently issued permit to current protected host state."""
    def read():
        grant = read_exclusive_grant()
        require(type(grant) is Permit)
        host = host_get(ROOT)
        require(matches(host, id=HOST_ID, full_name=ROOT.removeprefix("/repos/"), default_branch=BRANCH))
        for key, value in (("DOTTIUS_APP_QUEUE", "observe"), ("DOTTIUS_ORG_QUEUE_ENABLED", "false"),
                           ("DOTTIUS_OBSERVE_REVISION", grant.revision)):
            require(matches(host_get(f"{ROOT}/actions/variables/{key}"), name=key, value=value))
        env = {"GITHUB_SHA": grant.revision}
        for name in ("ADMISSION_MODE", "ADMISSION_TARGET"):
            key = "DOTTIUS_" + name
            row = host_get(f"{ROOT}/actions/variables/{key}")
            require(matches(row, name=key))
            env[name] = row["value"]
        require(policy.report_target(env, {"id": grant.repo_id}) == (grant.pr, grant.head))
        branch = host_get(f"{ROOT}/branches/{BRANCH}")
        require(matches(branch, name=BRANCH, protected=True) and matches(branch["commit"], sha=grant.revision))
        require(read_exclusive_grant() == grant)
        return grant
    return read


def check(permit, authority):
    # The independent protected authority must re-read the live controls each time.
    require(type(permit) is Permit and SHA.fullmatch(permit.revision) and SHA.fullmatch(permit.head)
            and re.fullmatch("[0-9a-f]{64}", permit.registry)
            and all(positive(n) for n in (permit.repo_id, permit.pr, permit.report, permit.expires))
            and re.fullmatch("[a-zA-Z0-9_-]{16,80}", permit.grant_id))
    require(authority() == permit)
    require(0 < permit.expires - time.time() <= 600)


def profile_for(repo_id, pr, head, registry):
    raw = policy.CONFIG.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == registry)
    profiles = json.loads(raw, object_pairs_hook=unique_object)
    name, = [k for k, v in profiles.items() if matches(v, id=repo_id)]
    return policy.read_inputs(dict(MODE="preflight", TARGET_REPO=name,
                                   PR_NUMBER=str(pr), REVIEWED_HEAD=head), profiles)


@contextmanager
def token(signer, name, repo_id, permissions, *, followup=False):
    pin = validate_client(signer)
    require(positive(repo_id) and pin.repository == repo_id and permissions in (READ, WRITE))
    require(not followup or permissions == READ)
    role = "verify" if followup else ("read" if permissions == READ else "write")
    message = BrokerRequest(pin, signer.provider, signer.revision, signer.operation,
                            role, secrets.token_hex(32))
    start = Clock.sample()
    try:
        reply = signer.exchange(message)
    except Exception:
        raise ValueError("Target broker refused or outcome unknown") from None
    require(type(reply) is BrokerReply)
    bearer = reply.bearer
    require(type(bearer) is str and bearer.isascii() and bearer.isprintable() and bearer)
    try:
        require(type(reply.request) is BrokerRequest and reply.request == message
                and reply.repository_name == name)
        lease = installation_lease(bearer, {"expires_at": reply.expires_at}, start)
        # Monotonic clocks are local. Charge the full RPC against the remote budget.
        require(type(reply.remaining) is float and 0 < reply.remaining <= 3600)
        lease.deadline = min(lease.deadline, start.tick + reply.remaining)
        require(lease.deadline - lease.last_tick > 30)
        yield lease
    finally:
        revoke(bearer)


def reader(bearer, name, number):
    def call(path, *fields):
        if path == "graphql":
            require(fields == ("-f", f"name={name}", "-F", f"number={number}",
                               "-f", "query=" + policy.READ_QUERY))
            status, doc = request("POST", "/graphql", bearer.current(), {
                "query": policy.READ_QUERY, "variables": {"name": name, "number": int(number)}})
            require("errors" not in doc)
        else:
            require(not fields and (path == "/installation/repositories?per_page=2"
                    or path.split("?")[0].split("/")[:3] == ["repos", policy.OWNER, name]))
            status, doc = request("GET", "/" + path.lstrip("/"), bearer.current())
        require(status == 200)
        return doc
    return call


def reserve(db, p):
    with db:
        db.execute("BEGIN IMMEDIATE")
        require(not db.execute("SELECT 1 FROM reservations WHERE state='reserved'").fetchone())
        require(db.execute("""SELECT state,verdict FROM reservations JOIN reports
            USING(repo_id,pr,head,run_id) WHERE repo_id=? AND pr=? AND head=? AND run_id=?
            AND reports.revision=?""",
                           (p.repo_id, p.pr, p.head, p.report, p.revision)).fetchall() == [("reported", "eligible")])
        db.execute("""INSERT INTO canary(slot,revision,registry,repo_id,pr,head,report,grant_id,expires,started)
                      VALUES(1,?,?,?,?,?,?,?,?,?)""", (p.revision, p.registry, p.repo_id, p.pr, p.head, p.report,
                                                     p.grant_id, p.expires, int(time.time())))


def update(db, clause, *values):
    with db:
        require(db.execute("UPDATE canary SET " + clause, values).rowcount == 1)


def submit(permit=None, *, host_get=None, read_exclusive_grant=None, signer=None,
           finish_host=None):
    """Caller supplies a trusted authority and target broker client. No replay, even on failure."""
    require(callable(finish_host) and type(permit) is Permit)
    pin = validate_client(signer)
    require(signer.operation == permit.grant_id)
    require(permit.repo_id == pin.repository and signer.revision == permit.revision)
    authority = protected_authority(host_get, read_exclusive_grant)
    check(permit, authority)
    p = permit
    name, _, number, head, profile = profile_for(p.repo_id, p.pr, p.head, p.registry)
    with closing(reports.ledger(reports.DIRECTORY)) as db:
        reserve(db, p)
        with token(signer, name, p.repo_id, READ) as read:
            call = reader(read, name, number)
            policy.verify_repository_scope(call, name, profile)
            first = policy.preflight(call, name, number, head, profile)
            node, base, review = first
            update(db, "node=?,base=?,review=? WHERE slot=1 AND node IS NULL",
                   node, base, json.dumps(review, sort_keys=True))
            check(p, authority)
            with token(signer, name, p.repo_id, WRITE) as write:
                require(policy.preflight(call, name, number, head, profile) == first)
                finished = time.monotonic()
                check(p, authority)
                require(time.monotonic() - finished <= 5)
                payload = dict(pullRequestId=node, expectedHeadOid=head, clientMutationId=p.grant_id)
                code, result = request("POST", "/graphql", write.current(),
                                       {"query": MUTATION, "variables": {"input": payload}})
                require(code == 200 and "errors" not in result)
                receipt = result["data"]["enqueuePullRequest"]
                entry = receipt["mergeQueueEntry"]["id"]
                require(matches(receipt, clientMutationId=p.grant_id)
                        and re.fullmatch("[A-Za-z0-9_-]{1,256}", entry))
                update(db, "entry=? WHERE slot=1 AND entry IS NULL", entry)
        finish_host()
        update(db, "revoked=? WHERE slot=1 AND entry=? AND revoked IS NULL", int(time.time()), entry)
        return entry


def group_gate(call, repo, profile, pin, sha, pr, started):
    from datetime import datetime
    from urllib.parse import urlencode
    query = urlencode(dict(check_name=pin["context"], filter="latest", per_page=2))
    checks = call(f"{repo}/commits/{sha}/check-runs?{query}")
    check_run, = checks["check_runs"]
    success = dict(status="completed", conclusion="success", head_sha=sha)
    require(matches(checks, total_count=1) and matches(check_run, name=pin["context"], **success)
            and matches(check_run["app"], id=pin["integration_id"]) and positive(check_run["id"]))
    link = re.fullmatch("https://github.com/" + re.escape(repo[6:]) +
                        r"/actions/runs/([1-9][0-9]*)/job/([1-9][0-9]*)", check_run["details_url"])
    require(link)
    run_id, job_id = map(int, link.groups())
    path = f"{repo}/actions/runs/{run_id}"
    run = call(path)
    branch = f"gh-readonly-queue/{profile['default_branch']}/pr-{pr}-"
    require(matches(run, id=run_id, run_attempt=1, event="merge_group", workflow_id=pin["workflow_id"],
                    path=pin["workflow_path"], check_suite_id=check_run["check_suite"]["id"], **success)
            and positive(run["check_suite_id"]) and run["head_branch"].startswith(branch)
            and all(matches(run[k], id=profile["id"]) for k in ("repository", "head_repository"))
            and run["created_at"].endswith("Z")
            and datetime.fromisoformat(run["created_at"].replace("Z", "+00:00")).timestamp() >= started)
    batch = call(path + "/attempts/1/jobs?per_page=100")
    jobs = batch["jobs"]
    require(isinstance(jobs, list) and len(jobs) <= 100 and matches(batch, total_count=len(jobs)))
    job, = [item for item in jobs if matches(item, id=job_id)]
    require("run_attempt" not in job or matches(job, run_attempt=1))
    require(matches(job, id=job_id, run_id=run_id, name=pin["context"],
                    check_run_url=f"https://api.github.com/{repo}/check-runs/{check_run['id']}", **success))
    file = call(f"{repo}/contents/{pin['workflow_path']}?ref={sha}")
    require(matches(file, type="file", path=pin["workflow_path"], sha=pin["workflow_blob"]))
    require(call(path) == run)
    return dict(run=run_id, job=job_id, check=check_run["id"])


def verify_merge(*, signer):
    """Independent read-only follow-up. Never enqueue or infer a direct entry-to-group link."""
    with closing(reports.ledger(reports.DIRECTORY)) as db:
        row, = db.execute("""SELECT repo_id,pr,head,node,base,entry,started,registry,revision,grant_id FROM canary
            WHERE slot=1 AND entry IS NOT NULL AND revoked IS NOT NULL AND outcome IS NULL""")
        repo_id, pr, head, node, base, entry, started, registry, revision, operation = row
        validate_client(signer)
        require(signer.revision == revision and signer.operation == operation)
        name, _, number, _, profile = profile_for(repo_id, pr, head, registry)
        repo = f"repos/{policy.OWNER}/{name}"
        with token(signer, name, repo_id, READ, followup=True) as read:
            call = reader(read, name, number)
            policy.verify_repository_scope(call, name, profile)
            landed = call(f"{repo}/pulls/{pr}")
            sha = landed["merge_commit_sha"]
            require(matches(landed, node_id=node, number=pr, state="closed", merged=True)
                    and matches(landed["head"], sha=head) and matches(landed["base"], ref=profile["default_branch"])
                    and matches(landed["base"]["repo"], id=repo_id) and SHA.fullmatch(sha))
            commit = call(f"{repo}/git/commits/{sha}")
            require(matches(commit, sha=sha) and [parent["sha"] for parent in commit["parents"]] == [base, head])
            gates = [group_gate(call, repo, profile, pin, sha, pr, started) for pin in profile["required_checks"]]
        evidence = dict(merged_commit=sha, gates=gates, verified=int(time.time()))
        update(db, "outcome=? WHERE slot=1 AND entry=? AND outcome IS NULL", json.dumps(evidence), entry)
        return evidence
