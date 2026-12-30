# D4 owner worksheet for authority and key custody

**B3 and B5 remain open in both domains.** A review of this template grants
no privileges. Leave observation running, admission disabled, both App and
provider pins unset and all three signing holds in place. No registration,
provisioning, import, signature, token, grant or live test follows from this PR.

Use this alongside the [qualification contract](qualification.md) and
[registration worksheet](app-registration.md). It carries forward the D4
custody review R1, R2 addendum and targeted R3 corrections. The offline
[recovery](../offline/recovery/README.md) and [evidence](../offline/evidence/README.md)
fixtures establish no production ownership or separation.

## Decisions for the owner

Record one answer per domain in a restricted decision record. Keep this file
blank. Do not attach personnel lists, recovery identifiers, credentials,
private key material or raw provider responses to a PR. Use redacted evidence
references for independent review.

| Decision | Choices | Open record |
| --- | --- | --- |
| B3 staffing | Nominate separate primary and alternate teams for authority review, or defer if independence is unavailable. | Host pending / Target pending |
| B3 shared control | Remove shared unilateral authority, require independently enforced joint control and demonstrate it, or defer. | Host pending / Target pending |
| B5 exception | Retain non-exportability from creation and stop the proposed import route, or consider a time-limited two-person exception for transient PEM handling. | Host pending / Target pending |
| B5 replacement | Accept verified disposal with no reimport backup and a fresh authorized replacement on loss, or defer for separate review of any retention requirement. | Host pending / Target pending |
| B5 lifetime | Nominate import expiry mode and date if applicable, independent release expiry, rotation owner and review deadline, or defer. | Host pending / Target pending |

**Default on silence or uncertainty is defer.** A transient PEM exists outside
KMS. Its disposal cannot establish that it was never exportable. Even an
approved exception design requires a separate authorization for each ceremony.

## Scope to verify

These are prior registration references for Rusty-Mill (308844696). They
do not attest current installation scope or effective authority.

| Domain | App / installation | Sole selected repository | Custody service |
| --- | --- | --- | --- |
| Host | rm-hive-host-reader · 6422073 / 198304298 | .github · 1311273707 | Host signer |
| Target | rm-hive-canary-rusty-mill · 6422121 / 198304596 | rusty_mill · 1347460591 | Target broker |

For each domain require independent confirmation of owner, slug, public
client ID, installation state, complete selected list and exact permissions
against the qualification contract. Record any additional keys or federation
arrangements. Stop on unexpected authority. Preserve the existing pilot and
dispatcher separately. Neither qualifies for a custody role.

## B3 effective authority

The proposed boundary uses separate accounts, each with one approved region.
Record the actual account, region and organization ancestry for each. For
every function below, create separate Host and Target rows in the private
record. Split combined functions into individual capabilities. Include named
primary and alternate, immutable workforce IDs, effective role IDs, evidence
reference, independent reviewer and review time in UTC. For a machine role
record the human chain that controls its code, trust, recovery and release.

| Function | Evidence to trace |
| --- | --- |
| Change proposer, independent approver, policy executor | Who controls the approved bytes, validator, change record and executor trust |
| Deployment, build and IAM | Registry and workflow maintainers, task and execution roles, delegation, service configuration and overrides |
| Guardrails and recovery | Key policy, account and resource controls, organization management, identity provider, root recovery and emergency access |
| Emergency operators | Separate authority to disable a key, stop a service or quarantine a network, plus independent recovery approval |
| GitHub administration | App and organization owners, installation control, key issuance, alternate authentication and account recovery |
| Import lead and independent witness | Access to the temporary environment, disposal verification and public fingerprint comparison |
| Independent audit | Read access to effective permissions, release evidence and protected logs without deployment or mutation rights |

Trace each person through nested memberships, delegated sessions, editable
policies, role passing, code ownership and recovery paths to **both** domains.
Check alternates and emergency paths with the same rigor. Record the control
that blocks each conflicting path, its evidence and any residual common
authority. Different role names or accounts alone cannot establish independence.

Reject a single person's ability to propose and approve the same change,
alter both signers, bypass the validator, gain sole plaintext access or
recover both credentials. An emergency operator must not unilaterally restore
service or alter containment logic. Require an independent audit reader unable
to manage groups, pass roles, deploy or change the evidence. Preserve the
key-policy, member-account SCP and resource-side RCP holds. Verify effective
coverage and who can change each of them.

**B3 exit.** Both account owners and an independent security reviewer attest
the complete effective authority graph and conflict checks. Record any
residual shared dependency and its owner disposition. A missing path, an
unresolved conflict or an unverified common administrator keeps B3 open.
Recheck after changes to membership, control planes or recovery arrangements.

## B5 custody evidence

Keep preparation review and later operational evidence separate. Use the
following checklist for each domain. Each item needs a dated evidence
reference, accountable owner, independent witness, verdict and expiry.

| Stage | Required evidence |
| --- | --- |
| Before considering an exception | B3 evidence, independent GitHub administration, import lead and witness, bounded window, approved temporary environment, prevention of unilateral plaintext access and exclusion of sync, backups, telemetry and retained copies |
| Before any separately authorized ceremony | Reviewed compatibility of the proposed RSA key size, source format and supported wrapped import format, exact approved account and region, single-region external-origin signing key, witnessed disposal plan and independent stop procedure |
| Public identity binding | Reuse the accepted public fixture. Require the independently compared GitHub fingerprint and SHA-256 of the same DER SubjectPublicKeyInfo in the agreed encoding. A fixture alone cannot attest either future key. |
| Authenticated release manifest | Bind the service, issuer, provider-safe version, immutable key ARN, key specification, origin, usage, fingerprint, account, region, App, installation, repository, domain, role, release digest and validity interval. Record material expiry separately. |
| Implementation acceptance | Require the launcher and corresponding service to verify authenticated bindings independently. Reject substitutions, aliases, conflicting expiry, stale releases and cross-domain reuse. Require distinct service and issuer values. A raw ARN does not fit the provider identifier contract in [admission.py](admission.py). |
| Later authorized evidence only | Independent public identity match, witnessed disposal of all temporary copies and media, policy readback, continued holds, protected audit record and confirmation of no unexpected key or federation path |

Stop on an uncertain import, loss of custody, mismatch, loss of a witness or
unconfirmed disposal. Preserve the audit trail for independent reconciliation.
Never infer success, retry automatically, relax a hold or reuse an ambiguous
version. Under the proposed no-backup choice, replacement requires a separately
authorized new App key, new key ARN, new manifest and renewed review.

**B5 exit.** Record separate verdicts for the exception decision, implemented
manifest verification and witnessed custody evidence. No earlier verdict
closes a later one. If the owner requires continuous non-exportability, keep
this import design blocked.

## Handoff

For each domain record the decision revision, reviewer, evidence references,
UTC time, next review date, remaining blockers and accountable party. Report
B3 and B5 independently. Neither clears release enforcement, emergency
containment, broker qualification, provisioning, the one-use canary or
unattended admission. Each requires its own applicable review and authority.
