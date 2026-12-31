"""Offline composition of retained history and synthetic provenance."""
from dataclasses import asdict, dataclass
from hashlib import sha256
import json

from offline.custody import anchor, provenance, review


@dataclass(frozen=True, slots=True)
class Checkpoint:
    domain: str
    generation: int
    revision: int
    prefix: str


def _checkpoint(scope, rows):
    # Include every previous version, observation and review clock in order.
    receipts = [anchor.receipt(scope, row).decode("ascii") for row in rows]
    return Checkpoint(scope.domain, scope.generation, len(rows),
                      sha256(json.dumps(receipts).encode("ascii")).hexdigest())


def checkpoint(scope):
    """Read a verified prefix for fixture preparation. Rechecked under lock."""
    with anchor.locked(scope) as (_, _, rows, _):
        return _checkpoint(scope, rows)


def fixture_binding(point, side, now, evidence, reading, statement, proof, before, after):
    """Public simulated boundary receipt. Anyone can reproduce these bytes."""
    header = dict(schema="offline-composition-v1", checkpoint=asdict(point),
                  boundary=side, review_at=now, clock_revision=point.revision + 1,
                  evidence=[asdict(item) for item in evidence],
                  observed=reading.observed, expires=reading.expires)
    parts = (json.dumps(header, sort_keys=True, separators=(",", ":")).encode("ascii"),
             before, after, reading.body, statement, proof.authority, proof.status,
             proof.sources, proof.publication, proof.observation)
    digest = sha256()
    for part in parts:
        digest.update(len(part).to_bytes(8, "big"))
        digest.update(part)
    return digest.digest()


def assess(scope, revision, *, now, evidence, launcher, service, before, after,
           statements, proofs, bindings):
    """Only release a favorable result if both observations cover this prefix."""
    def confirm(rows, state, expected):
        result = provenance.assess(
            state.plan, evidence, state.history, prior=state.prior,
            now=now, watermark=state.watermark, launcher=launcher, service=service,
            before=before, after=after, statements=statements, proofs=proofs)
        if result is review.Result.DEFER:
            return expected is review.Result.DEFER
        if result is not expected or type(bindings) is not tuple or len(bindings) != 2:
            return False

        # Provenance and custody have validated all fields used by the encoder.
        point = _checkpoint(scope, rows)
        for i, (side, reading) in enumerate((("launcher", launcher), ("service", service))):
            required = fixture_binding(point, side, now, evidence, reading,
                                       statements[i], proofs[i], before, after)
            if type(bindings[i]) is not bytes or bindings[i] != required:
                return False
        return True

    return anchor._advance(scope, revision, "clock", now,
                           inputs=(evidence, launcher, service), confirm=confirm)
