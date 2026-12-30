"""Offline comparison of two synthetic custody manifest readings.

No provider, credential, signature or authorization interface. Only the
fixed exercise below is supported. Neither reading supplies the pins.
"""
from dataclasses import asdict, dataclass
from hashlib import sha256
import json

from offline.custody import review
from offline.receipts.incident import DOMAINS, check


# Drift sentinels for the exercise, not signing roots or independent attestations.
DIGESTS = {
    ("Host", 1): "6614a4b023567fb5e91bcacd02ac1017634713bee4b3b09ca1d854ebc638de3e",
    ("Host", 2): "09858576d33e54c72f0fc8dfe619b8ea395ff26e904d39432fc0876ae8813249",
    ("Target", 1): "09dd44a616b529f52ea7a2354195c9095f1d053e510412eb38c1fd1329656fca",
    ("Target", 2): "000fe8e27549700bb030d5021ce17372d668000ecfeb5c94d665b7a850b06704",
}


@dataclass(frozen=True, slots=True)
class Reading:
    boundary: str
    body: bytes
    observed: int
    expires: int


def exercise(domain, version):
    """Two fixture epochs per domain. No live registration or KMS identifiers."""
    check(type(domain) is str and domain in ("Host", "Target"))
    check(type(version) is int and version in (1, 2))
    start = 10 + 50 * (version - 1)
    ref = (100 if domain == "Host" else 200) + 10 * (version - 1)
    return review.Plan(domain, version, version + 1, version + 2, start,
                       start + 10, start + 20, start + 22, start + 30,
                       start + 35, start + 40, ref + 1, ref + 2, ref + 3)


def reference(plan):
    """Canonical, public fixture bytes. All hashes are synthetic labels."""
    check(review.valid(plan) and plan == exercise(plan.domain, plan.version))
    app, installation, repo = map(int, DOMAINS[plan.domain].split("/"))
    host = plan.domain == "Host"
    service = "fixture-reader" if host else "fixture-broker"
    account = "fixture-account-a" if host else "fixture-account-b"
    region = "fixture-region"
    read = dict(actions="read", checks="read", contents="read",
                pull_requests="read", merge_queues="read")
    roles = ({"host": dict(contents="read", variables="read")} if host else
             {"read": read, "write": {"merge_queues": "write"}, "verify": read})
    manifest = dict(
        schema="offline-custody-v1", plan=asdict(plan),
        app=app, installation=installation, repository=repo,
        service=service, issuer=f"{service}-issuer",
        provider_version=f"{service}-v{plan.version}", roles=roles,
        account=account, region=region,
        key_identity=f"fixture:kms:{region}:{account}:key/{plan.kms_ref}",
        origin="EXTERNAL", usage="SIGN_VERIFY", specification="fixture-rsa",
        fingerprint=sha256(f"fixture-public-{plan.app_key_ref}".encode()).hexdigest(),
        release_digest=sha256(f"fixture-release-{plan.release}".encode()).hexdigest(),
    )
    return json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("ascii")


def matches(reading, boundary, expected, start, cutoff, now):
    return (type(reading) is Reading and type(reading.boundary) is str
            and reading.boundary == boundary and type(reading.body) is bytes
            and reading.body == expected and review.tick(reading.observed)
            and review.tick(reading.expires)
            and start <= reading.observed <= cutoff
            and reading.observed <= now < reading.expires)


def assess(plan, evidence, history, *, prior, now, watermark, launcher, service):
    """Only narrow #48 results. The caller pins the current plan and history."""
    result = review.assess(plan, evidence, history, prior=prior, now=now,
                           watermark=watermark)
    if result not in (review.Result.OWNER_REVIEW_ONLY, review.Result.DISPOSAL_REVIEW_ONLY):
        return result
    if (plan.version not in (1, 2) or plan != exercise(plan.domain, plan.version)
            or prior != tuple(exercise(plan.domain, i) for i in range(1, plan.version))):
        return review.Result.STOP_AND_RECONCILE

    expected = reference(plan)
    if sha256(expected).hexdigest() != DIGESTS.get((plan.domain, plan.version)):
        return review.Result.STOP_AND_RECONCILE
    # A manifest must be observed before its corresponding control and
    # audit reports. Both readings must still be current at evaluation.
    for label, reading in (("launcher", launcher), ("service", service)):
        cutoff = min(row.observed for row in evidence if row.control == label + "-manifest")
        if not matches(reading, label, expected, plan.start, cutoff, now):
            return review.Result.STOP_AND_RECONCILE if history else review.Result.DEFER
    return result
