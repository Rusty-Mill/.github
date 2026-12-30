# D4 · Single-owner custody evidence rehearsal

Nano accepts the sole-human-root trust model and loss of service on
loss or expiry of imported material. No retained private-key backup,
escrow, alternate signer or automatic recovery is part of this design.
An unavailable owner means the affected operation stops. Neither agent
may act as owner or handle material. Ordinary accounts still need proven
separation. Deliberate root override and total root compromise remain
outside the assurance this model can provide.

**Both custody exceptions remain deferred.** The owner-only handling
window is a proposal. Neither a successful test nor a source approval
accepts exposure, authorizes handling or establishes disposal. No real
dates, materials, fingerprints, service identities or permissions have
been selected. Continue to prefer a compatible keyless path.

## Run and interpret

From the repository root with Python 3.11 or later run

    python3 -B -m unittest discover -s tests -p test_offline_custody.py -v

The pure evaluator takes typed synthetic records in memory. It has no
provider client, file reader, credential field, issuance path, grant,
launcher integration or activation result. Never supply actual material
or raw provider records. A result cannot be used as a truth value.

| Result | Interpretation |
| --- | --- |
| DEFER | The proposed window is closed or required evidence is incomplete before any modeled exposure. |
| OWNER_REVIEW_ONLY | A synthetic dossier meets the modeled conditions for discussion with Nano. The exception is still pending. |
| STOP_AND_RECONCILE | Block further activity. Preserve uncertain history and investigate independently. |
| RETIRE_VERSION | The material is lost or expired. Keep service unavailable. Outstanding credentials and any possible outside copy still require reconciliation. |
| DISPOSAL_REVIEW_ONLY | A hypothetical record shows an owner report followed by technical review of public evidence. It cannot prove no copy survives. |

## Fixture assumptions and limits

- Host and Target use the existing [R8 domains and independent outcomes](../receipts/incident.py).
  Host read scope and exclusive Target broker roles are separate claims.
  A plan is bound to one domain, version, release, policy, proposed
  deadlines and synthetic identity references. Each control needs exactly
  one current report from each of two modeled sources. Missing, duplicate,
  stale, contradictory and substituted evidence cannot complete the set.
- The fixture uses positive integers as references for a proposed App
  identity version, KMS key identity and manifest. Replacement requires
  new references across the entire supplied domain history and fresh
  evidence. No recovery from a retained copy is modeled. Consecutive
  ordinals are local fixture conventions. They do not identify AWS or
  GitHub resources or authorize replacement. No cross-domain uniqueness,
  retirement, signature or manifest authentication is proven by labels.
- All deadlines are exclusive logical ticks. The proposed handling
  window ends no later than either review deadline. Both owner review
  and replacement planning precede exception, release and material expiry.
  A later disposal review result only describes a completed hypothetical
  trace. No window reopens through it. Material expiry never proves
  GitHub revocation. Unknown or regressing time stops evaluation.
- The caller supplies a trusted time watermark and complete histories.
  Replaying intact inputs is deterministic. This evaluator cannot
  detect deliberate omission, roll back a provider or durably prevent
  replay. Loss and expiry take precedence over ordinary evidence gaps.
  Any actual incident still needs separate verified containment.
- Control and audit labels model separate evidence, without authenticating
  a source or proving independence. A shared omission can fool both.
  An evidence record for a manifest check is a claim only. The fixture
  does not validate manifests, prove effective permissions or verify that
  signing holds are in force. Dottius reviews redacted evidence only.
  The simulated trace never counts Dottius as a physical witness.

## Remaining owner gates

Apply the [decision analysis](../../canary/kms-single-owner-decision.md),
[B3-SO](../../canary/b3-single-owner.md), [B5-SO](../../canary/b5-single-owner.md)
and [original worksheet](../../canary/authority-custody.md) separately to each
domain. The trust and downtime decisions above resolve design choices
only. The original dual-human requirements remain unmet. Before asking
Nano to consider exposure, independently verify effective authority,
isolation and audit controls, installation scope, the three signing holds,
and containment when the owner or replacement is unavailable. Demonstrate
that an outside copy could be contained even if KMS is disabled.

Any later exception, individual ceremony, release, canary and activation
require separate decisions and evidence. Preserve the [qualification
contract](../../canary/qualification.md), running observation and disabled
admission. No operational change follows from these tests.
