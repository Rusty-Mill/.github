# B5-SO · Credential custody under one human owner

Nano is the sole human root. Codex implements. Dottius independently reviews
source and redacted evidence. Neither agent may handle private material,
exercise workload authority or attest physical disposal. No human alternate
or witness is assumed.

**Host and Target remain deferred.** This proposal leaves the
[original worksheet](authority-custody.md) and [qualification gates](qualification.md)
intact. Its single-owner alternatives need an explicit decision on each
changed assurance before adoption. B5-SO cannot certify the original
two-person exception. No exception, retention choice or ceremony is approved.

## Decision order

| Domain | First choice to investigate | Current disposition |
| --- | --- | --- |
| Host Reader, .github | Eliminate persistent App key custody if read scope, release identity, isolation and containment hold | Offline comparison only |
| Target Broker, rusty_mill | Eliminate persistent App key custody only with exclusive broker control over issuance and use | Defer while a workflow could obtain write authority outside the broker |

Review the [registration references](authority-custody.md#scope-to-verify)
independently for each domain. Reconfirm private ownership, client and App
identities, installation, selected repository, all effective permissions,
every credential path and its administrators. A historical pin or a
successful request proves too little. Preserve the dispatcher and observer.

1. Prefer a workload identity that requires no long-lived private key.
   Prove the full set of effective issuers and fallback paths. Distinguish
   no key in routine operation, no active registered key and no exportable
   key ever created. Never infer the latter two from federation support.
2. If continuous non-exportability is required, exclude any GitHub PEM
   import. If federation fails any required gate, defer. No automatic
   fallback to a private key, shared identity or broader installation.
3. Only Nano may later consider a separately scoped, expiring exception
   for one domain. A single-owner exception would accept the possibility
   of unilateral plaintext access and undetected copies. Independent
   technical review cannot remove that risk. If unacceptable, stop.

## Evidence required for either route

Require an accepted B3-SO authority graph, documented reconciliation with
the existing controls, independent review and a protected, authenticated
decision record. Bind domain, responsible service, distinct issuer, role,
provider-safe version, App, installation, repository, permissions, release
digest, policy revision, validity interval and evidence references.
Require independent verification by the launcher and corresponding service.
Reject stale or conflicting records, aliases, unexpected authority, domain
substitution and recovery through a previous version.

For federation also bind the immutable workload, repository and owner IDs,
issuer, audience, event, environment, workflow and dependency identities,
execution attempt, time bounds and reservation. Prove enforcement of the
maximum authority obtainable, including repeat issuance. Preserve same-proof
installation validation, narrowed issuance, time checks, cleanup and
independent containment. A new proof format would require separate design
acceptance and negative tests. Do not silently omit key-related checks.

## Conditional import alternative

These criteria describe a possible future review only. They confer no
authority to acquire, handle, import, sign with or dispose of a key.

- Require a domain-specific decision identifying the precise exception,
  exposure window, isolated owner-controlled environment, hardware-backed
  access, stop conditions, expiry, review date and recovery choice.
  Exclude agents, shared sessions, sync, backups, telemetry and capture
  of private data. Require protected evidence outside the environment.
- Preserve the [custody checklist](authority-custody.md#b5-custody-evidence)
  for compatibility, public fingerprint and DER SPKI comparison, exact
  account, region, immutable key ARN, specification, external origin,
  usage and manifest validation. Keep all three signing holds. Require
  an independent public identity comparison and evidence of policy state.
- Record owner disposal attestation and independent review of non-secret
  lifecycle evidence separately. Label the missing human witness and
  residual copy risk explicitly. Unconfirmed disposal still blocks use.
  Keep raw responses, recovery identifiers and secrets out of reviews.
- Prefer no retained reimport copy if explicitly accepted. AWS requires
  [the original material for reimport](https://docs.aws.amazon.com/kms/latest/developerguide/importing-keys-considerations.html)
  for this asymmetric key. Loss then requires a separately authorized new
  App key, new ARN, new manifest and requalification. Any escrow or backup
  proposal requires its own review. Separate material expiry, release
  expiry, exception end, rotation deadline and review deadline.

## Refusal and recovery

Missing evidence, an unexplained key or policy, ambiguous issuance,
owner loss, expiry or identity drift blocks new authority. Require a
tested independent stop path for each issuer. Reconcile outstanding
proofs and bearers separately from key disablement, service stop and
network isolation. Preserve unknown outcomes until fresh authenticated
readback. No automatic retry, substitution, reactivation or action replay.

For each domain record separate verdicts for design equivalence, owner
risk disposition, implemented checks and operational evidence. Include
UTC review time, expiry, evidence references, reviewer and blockers.
Exercise missing and extra issuers, cross-domain proofs, invalid clocks,
expired exceptions, unavailable audit, lost material and incomplete
containment offline before considering production evidence. Reopen on
authority, workflow, key, recovery or provider changes.

Observation stays running and admission disabled. No provisioning,
credentials, grants, pin changes, canary or live activity are authorized.
