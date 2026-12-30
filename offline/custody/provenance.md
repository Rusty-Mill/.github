# D4 offline proposal for manifest provenance and independent validation

**Design only.** The [comparison exercise](manifest.md) establishes byte
equality against four synthetic references. A shared generator error can
survive comparison, an unauthorized producer can copy the bytes, and a
previously valid release can be obsolete. Treat each as a separate gate.
Keep the [custody evaluator](README.md) and comparison unchanged.

## Trust inputs

For each domain, model three inputs acquired separately. Reject any
candidate that selects its own trust policy, evidence source or current
version. An absent input never falls back to a default branch or cached
success.

1. **Release authority.** A protected policy outside the candidate fixes
   the permitted publisher, purpose, domain, verification profile, trust
   anchors, policy revision and validity. Require current revocation and
   supersession evidence. A change of authority needs separate review.
   Neither a PR approval nor the manifest's service issuer supplies this
   authority. Nano remains the sole human root. Codex implements and
   Dottius reviews public evidence. Neither agent can issue a release.
2. **Expected content.** An independently reviewed inventory fixes the
   expected bindings from the sources below. Retain the source revision,
   evidence reference, scope, observation time and expiry for each fact.
   Reject gaps, conflicting facts and duplicate assignments. Exclude
   write access by the candidate producer and ordinary service sessions.
3. **Current state.** Require a separately qualified, complete domain
   history, current plan, retirement status and trustworthy time. A
   matching signature cannot establish freshness. Bind the evaluation
   to one state revision and discard the result if it changes before
   completion. This is a future dependency. No history adapter or
   combined acceptance is proposed here.

## Reconstruct the reference

| Independent source | Exact comparison |
| --- | --- |
| Reviewed scope and current installation evidence | Domain, App, installation, sole repository, service, issuer and full role maps. Host stays read-only. Target read and verify remain separate from broker-only queue write. Check effective scope separately from requested permissions. |
| Approved release record and independently verified build evidence | Full revision, release digest, policy revision, manifest identity, plan, validity interval and separate handling, review, replacement, exception and material deadlines. |
| Public registration and immutable provider inventory | Compare the GitHub fingerprint and SHA-256 of the same DER SubjectPublicKeyInfo in the agreed encoding. Bind account, region, immutable key ARN, origin, specification, usage, material expiry and distinct provider-safe version. Reject aliases and reused identities across domains. |

In the next synthetic test, derive all four expected bodies independently
from reviewed public fixture inputs. Do not import the producer's
generator, digest table, role builder or serializer for this derivation.
Compare every field and the exact bytes. Deliberately change the producer
and its pins together to demonstrate that an independent reference still
rejects the change. Fixture labels cannot demonstrate DER identity,
provider state, administrative isolation or physical disposal.

## Required verification at each boundary

The launcher and the corresponding service must each obtain their own
inputs and verify the complete binding locally. Neither may rely on the
other's verdict. Both must agree on the same release and state revision.

1. Require a bounded, unambiguous authenticated statement binding purpose,
   schema, domain, publisher, policy revision, release revision and digest,
   manifest identity and exact body digest, issue time, validity interval
   and evidence references. Verify against the external policy. Reject
   unsigned metadata overrides, unknown profiles, revoked authorities,
   ambiguous encodings, extra fields and trailing bytes. Preserve the
   exact #49 body format in fixtures. Keep additional provenance outside
   that body and inside the authenticated statement.
2. Compare the body to the independently reconstructed reference and
   verify the statement against the same inventory and current plan.
   Bind each boundary's own authenticated observation to its identity,
   statement digest, body digest, state revision, observation and expiry.
   Reject swapped observations even for identical bodies.
3. Require issuance by observation time and all relevant evidence valid
   at observation and review. Use inclusive starts and exclusive ends.
   Preserve each boundary's earliest control or audit cutoff and all
   existing exposure ordering checks. Stop on clock regression, unknown
   state, stale authority or inconsistent deadlines.

Preserve permanent retirement on established loss or material expiry.
Never upgrade an existing refusal. An absent candidate before exposure
may defer review. Any uncertain exposure, failed authentication,
reference conflict or lost authority requires stopping and reconciliation.
Even complete agreement yields at most the applicable review-only result.

## Separate acceptance gates

- First review this contract. A later offline implementation may use
  synthetic verification outcomes bound to exact inputs. Exercise each
  failure above at either boundary and both together, across both domains
  and versions, before and after modeled exposure. Include valid but
  superseded releases, stale revocation evidence and state changes between
  reads. Require independent expected results and review of test discovery.
- Separately qualify history and rollback behavior. Only after both
  workstreams pass independent review may a distinct integration change
  test their composition. Shared-root compromise and coordinated evidence
  loss remain outside a single-owner simulation.
- Real trust bootstrap, verifier selection, authenticated evidence,
  revocation availability and administrative separation remain open.
  Apply [B5-SO](../../canary/b5-single-owner.md), the
  [worksheet](../../canary/authority-custody.md) and
  [qualification contract](../../canary/qualification.md). Both custody
  exceptions remain deferred. No backup, alternate signer, key operation,
  provisioning, pin change or activation. Keep all signing holds,
  observation running and admission disabled.
