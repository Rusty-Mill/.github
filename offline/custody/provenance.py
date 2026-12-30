"""Synthetic provenance exercise. All public labels are reproducible by anyone."""
from dataclasses import dataclass
from hashlib import sha256
import re

from offline.custody import manifest, review


# Independent public fixture inventory. No producer constants or JSON encoder.
_SCOPE = {
    "Host": (6422073, 198304298, 1311273707, "fixture-reader", "fixture-account-a"),
    "Target": (6422121, 198304596, 1347460591, "fixture-broker", "fixture-account-b"),
}
_REFS = {
    ("Host", 1): (101, 102, 103), ("Host", 2): (111, 112, 113),
    ("Target", 1): (201, 202, 203), ("Target", 2): (211, 212, 213),
}
_WINDOWS = {
    1: (2, 3, 10, 20, 30, 32, 40, 45, 50),
    2: (3, 4, 60, 70, 80, 82, 90, 95, 100),
}


def _encode(value):
    """Only the restricted alphabet and value types in our expected fixtures."""
    if type(value) is dict:
        pairs = (_encode(k) + b":" + _encode(value[k]) for k in sorted(value))
        return b"{" + b",".join(pairs) + b"}"
    if type(value) is int and value >= 0:
        return str(value).encode("ascii")
    if value is False:
        return b"false"
    if type(value) is str and re.fullmatch(r"[A-Za-z0-9_:/.-]+", value):
        return b'"' + value.encode("ascii") + b'"'
    raise ValueError("outside fixture alphabet")


def _digest(body):
    return sha256(body).hexdigest()


def inventory(domain, version):
    if (type(domain) is not str or type(version) is not int
            or (domain, version) not in _REFS):
        raise ValueError("unsupported inventory")
    app, installation, repo, service, account = _SCOPE[domain]
    public, kms, identifier = _REFS[domain, version]
    release, policy, start, handling, review_at, replace_at, end, expires, loss = _WINDOWS[version]
    plan = dict(domain=domain, version=version, owner="Nano", alternate=False, backup=False,
                release=release, policy=policy, start=start, handling_end=handling,
                review_due=review_at, replacement_due=replace_at, exception_end=end,
                release_end=expires, material_end=loss, app_key_ref=public,
                kms_ref=kms, manifest_ref=identifier)
    if domain == "Host":
        roles = {"host": {"contents": "read", "variables": "read"}}
    else:
        roles = {role: dict.fromkeys(("merge_queues", "contents", "pull_requests",
                                      "actions", "checks"), "read")
                 for role in ("read", "verify")}
        roles["write"] = {"merge_queues": "write"}
    return dict(schema="offline-custody-v1", plan=plan, app=app, installation=installation,
                repository=repo, service=service, issuer=service + "-issuer", roles=roles,
                provider_version=f"{service}-v{version}", account=account,
                region="fixture-region", origin="EXTERNAL", usage="SIGN_VERIFY",
                specification="fixture-rsa", key_identity=f"fixture:kms:fixture-region:{account}:key/{kms}",
                fingerprint=_digest(f"fixture-public-{public}".encode()),
                release_digest=_digest(f"fixture-release-{release}".encode()))


@dataclass(frozen=True, slots=True)
class Proof:
    """Separately supplied synthetic public records for one boundary."""
    authority: bytes
    status: bytes
    sources: bytes
    publication: bytes
    observation: bytes


def state(domain, version):
    plan = inventory(domain, version)["plan"]
    return _encode(dict(domain=domain, current=plan, revision=1000 + plan["manifest_ref"],
                        retirement="active", history="complete"))


def fixtures(domain, version, side, observed, expires):
    """Expected statement and simulated verifier outputs. Never authenticate real data."""
    doc = inventory(domain, version)
    plan = doc["plan"]
    start = plan["start"]
    scope = dict(domain=domain, policy=plan["policy"], publisher=domain + "-publisher",
                 purpose="fixture-custody", profile="offline-v1", anchor=domain + "-root")
    authority = _encode(dict(scope, boundary=side, valid_from=start, expires=start + 16))
    revision = _digest(state(domain, version))
    status = _encode(dict(scope, boundary=side, revocation="clear", supersession="current",
                          state=revision, observed=start, expires=start + 10))
    facts = {}
    for source, binding in (
            ("scope", {k: doc[k] for k in ("app", "installation", "repository",
                                           "service", "issuer", "roles")}),
            ("effective-permissions", doc["roles"]),
            ("release", dict(plan=plan, digest=doc["release_digest"])),
            ("registration", doc["fingerprint"]),
            ("provider", {k: doc[k] for k in ("account", "region", "key_identity", "origin",
                                              "usage", "specification", "provider_version",
                                              "fingerprint")})):
        ref = f"{domain}/{source}/{version}"
        facts[source] = dict(reference=ref, revision=_digest(ref.encode()), domain=domain,
                             observed=start, expires=start + 14, binding=binding)
    sources = _encode(dict(boundary=side, facts=facts))
    body = _digest(_encode(doc))
    statement = _encode(dict(scope, schema="statement-v1", manifest=plan["manifest_ref"],
                             release_revision=facts["release"]["revision"],
                             release_digest=doc["release_digest"], body=body,
                             evidence=_digest(_encode(facts)), issued=start,
                             valid_from=start, expires=start + 15))
    publication = _encode(dict(boundary=side, statement=_digest(statement),
                               authority=_digest(authority), status=_digest(status),
                               sources=_digest(sources), result="verified"))
    observation = _encode(dict(boundary=side, statement=_digest(statement), body=body,
                               state=revision, observed=observed, expires=expires,
                               result="verified"))
    return statement, Proof(authority, status, sources, publication, observation)


def _exact(actual, expected):
    return type(actual) is bytes and actual == expected


def assess(plan, evidence, history, *, prior, now, watermark, launcher, service,
           before, after, statements, proofs):
    """Trust the caller's independent plan, clock, history and verifier channels."""
    stop = review.Result.STOP_AND_RECONCILE
    result = review.assess(plan, evidence, history, prior=prior, now=now, watermark=watermark)
    if result in (review.Result.RETIRE_VERSION, stop):
        return result
    if (plan.domain, plan.version) not in _REFS:
        return stop
    domain, version = plan.domain, plan.version
    doc = inventory(domain, version)
    current = state(domain, version)
    previous = tuple(review.Plan(**inventory(domain, v)["plan"]) for v in range(1, version))
    if (prior != previous or plan != review.Plan(**doc["plan"]) or not _exact(before, current)
            or not _exact(after, current) or now >= plan.start + 10):
        return stop
    if (type(statements) is not tuple or len(statements) != 2
            or type(proofs) is not tuple or len(proofs) != 2):
        return stop
    for i, (side, reading) in enumerate((("launcher", launcher), ("service", service))):
        if (type(reading) is not manifest.Reading or type(reading.boundary) is not str
                or reading.boundary != side or not _exact(reading.body, _encode(doc))
                or not review.tick(reading.observed) or not review.tick(reading.expires)
                or not plan.start <= reading.observed <= now < reading.expires
                or reading.expires > 2**63 - 1):
            return stop
        statement, expected = fixtures(domain, version, side, reading.observed, reading.expires)
        proof = proofs[i]
        if (not _exact(statements[i], statement) or type(proof) is not Proof
                or any(not _exact(getattr(proof, key), getattr(expected, key))
                       for key in Proof.__slots__)):
            return stop
    # Retain both independent control/audit cutoffs even before exposure.
    outcome = manifest.assess(plan, evidence, history, prior=prior, now=now,
                              watermark=watermark, launcher=launcher, service=service)
    if outcome is review.Result.DEFER and result is not review.Result.DEFER:
        return stop
    return outcome
