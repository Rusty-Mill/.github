# D4 provider evidence under a single owner

**Read-only assessment after #54. All operational gates remain open.**
The next test is whether an independent reader can distinguish a complete
current history from a valid old prefix after a workload restore. Model the
failures below with disposable fixtures. No product selection or change
to live settings, custody or authority follows.

Preserve the [single-owner profile](../../canary/b5-single-owner.md),
[qualification contract](../../canary/qualification.md) and
[composition](composition.md). Nano is the sole human root. Codex
implements and Dottius independently reviews redacted evidence. Neither
agent can serve as a second administrator or witness physical disposal.
Assess Host and Target separately. Neither custody exception is accepted.

## GitHub scope and authority

- [Installation listings](https://docs.github.com/en/rest/apps/installations)
  distinguish the App installation view from the user's accessible subset.
  [Issuance](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-an-installation-access-token-for-a-github-app)
  can narrow repositories and permissions. Successful restricted access
  cannot prove the entire installation is restricted. Do not issue a
  broader credential to resolve this gap.
- The [federation preview](https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/creating-a-workload-federation-policy-for-a-github-app)
  currently trusts only GitHub Actions. A matching run can request full
  installation scope. Policy cannot enforce a narrower request. External
  Host issuance and exclusive Target broker control remain unproved.
  Preserve the existing service separation and same-JWT checks.
- Require an authenticated independent inventory of every installation,
  selected repository ID, effective role, registered key, policy, alternate
  issuer and administrative recovery path in scope. Require complete
  pagination and a revision tied to the decision, or complete ordered
  changes through that point. The reviewed interfaces establish no such
  end-to-end guarantee. [Webhook delivery can be reordered](https://docs.github.com/en/webhooks/testing-and-troubleshooting-webhooks/troubleshooting-webhooks).
  Equal snapshots cannot exclude temporary expansion and reversal.

## AWS identity and audit

| Candidate evidence | What a verifier still needs |
| --- | --- |
| [DescribeKey](https://docs.aws.amazon.com/kms/latest/APIReference/API_DescribeKey.html) and [key metadata](https://docs.aws.amazon.com/kms/latest/APIReference/API_KeyMetadata.html) identify account, ARN, state, origin, usage, specification and conditional expiry. KMS reads are eventually consistent. | Bind exact account, region and immutable key ARN. Require the reviewed signing profile, EXTERNAL origin, expiring material and verified ValidTo. Stop on missing expiry, stale state or disagreement. Check effective policies, grants, alternate signers and recovery rights independently. |
| [GetPublicKey](https://docs.aws.amazon.com/kms/latest/APIReference/API_GetPublicKey.html) provides DER SubjectPublicKeyInfo. [GitHub registration](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/managing-private-keys-for-github-apps) exposes a SHA-256 fingerprint. | Independently bind the same public bytes and encoding to the App, registration and release. A match cannot establish sole custody, lack of copies or disposal. |
| CurrentKeyMaterialId is documented for symmetric encryption keys. An [imported asymmetric key](https://docs.aws.amazon.com/kms/latest/developerguide/importing-keys-considerations.html) can accept the same material again. | Do not derive an asymmetric generation from that field or an alias. Require a distinct reviewed version with fresh registration and key identity per replacement. Persist retirement outside the restore set. On loss or expiry accept service loss, never restore a private backup or reactivate a retired version. |
| [CloudTrail integrity validation](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-validation-intro.html) supplies hourly signed digests over delivered logs. [Selectors can exclude KMS](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/logging-management-events-with-cloudtrail.html) and [delivery time has no guaranteed bound](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/get-and-view-cloudtrail-log-files.html). | Use for retrospective corroboration. Check coverage by account, region, event class, selector revision, interval and chain continuity. Validate the files and record pending gaps. An empty digest cannot prove no invocation occurred through decision time. Never use delayed audit as a synchronous authorization or shutdown signal. |

For each source preserve a redacted, independently verifiable statement
of issuer, audience, operation, revision, observation window, source
reference and exact evidence digest. Bind both launcher and service
observations to the same retained prefix. A copied API response cannot
on its own authenticate an archived fact. Establish trusted capture and
independently retrievable verification material without storing secrets.
Separate proof that issuance stopped from proof that every outstanding
authority was contained.

## Trustworthy time

[Fargate v4 ClockDrift](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/task-metadata-endpoint-v4-fargate-response.html)
offers reference time, error in milliseconds and last synchronization
status. Treat these as candidate health signals. Establish availability,
source integrity, sample age and a conservative bound at the actual
decision point. [EC2 ClockBound](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/compare-timestamps-with-clockbound.html)
describes Linux instances. Do not transfer that assurance to a task.
Account for [leap handling](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/set-time.html)
before comparing clocks using different time scales.

Require a qualified UTC interval including sampling error, age, drift
and transport delay. For an inclusive start and exclusive end, the earliest
possible instant must be at least the start and the latest strictly before
the end. Use the latest instant for minimum remaining lifetime and the
earliest for maximum allowed lifetime. Preserve all existing stricter
deadlines and hard I/O timeouts. Check monotonic elapsed time independently.
Persist the highest trusted time reached and earliest expiry outside the
workload restore set. A reboot requires fresh trusted UTC, a new boot
identity and reconciliation with that retained history. A high-water mark
alone cannot establish current time. Stop on uncertainty crossing any
deadline, loss of synchronization, regressing counters or restored lifetime.

## Independent retention

[S3 Object Lock compliance mode](https://docs.aws.amazon.com/AmazonS3/latest/userguide/object-lock.html)
can protect a particular version from deletion or replacement even by
account root during retention. New versions and delete markers remain
possible. Account deletion and [loss of encryption key access](https://docs.aws.amazon.com/AmazonS3/latest/userguide/object-lock-managing.html)
remain relevant. A [conditional write](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html)
can constrain one object update. It cannot establish atomicity across
local stores, evidence objects and a separately retained checkpoint.

Evaluate an archive outside the workload's write, deletion and restore
authority. Pin archive identity, object version, content digest, retention
mode and horizon for every dependency. Independently read back protected
versions and test recovery. Require a separate trusted current checkpoint
with a non-reused generation, sequence, prior link, full prefix digest
and completeness through a named final revision. Reject forks, truncation,
stale valid checkpoints, unprotected successors and unreadable references.
A surviving locked object alone cannot tell a restored reader whether a
later decision exists.

Distinguish ordinary writer isolation from compromise of Nano's root.
Inventory who can redirect the verifier, suppress publication, disable
audit or deny recovery. If one restore or administrator can silently
replace both facts and the trusted view of current state, independent
retention remains unqualified. Do not infer a second trust root from a
second account or directory.

## Next evidence exercises

1. **Scope and identity.** Hide a second repository, omit a page, expand
   and reverse selection, swap domains, substitute a prior release and
   supply a matching fingerprint after retirement. Require refusal.
2. **Time and audit.** Delay a valid observation past expiry, inject a
   frozen reference and a reboot, omit KMS coverage and delay a digest.
   Preserve the earliest deadline. Record an audit gap as unresolved.
3. **Recovery.** Interrupt each commit, lose the reply, restore the
   workload, hide a version behind a marker and replay a valid prefix.
   Recover exactly one historical outcome or stop for reconciliation.
   Never repeat an external action. Show explicitly where coordinated
   rollback remains indistinguishable.
4. **Independent review.** Dottius reconstructs expected results without
   using the producer's verdict. Require zero false favorable decisions,
   no duplicate committed operation and no revived authority. Software
   tests qualify only the model. Real evidence collection, custody
   exceptions, a canary and activation need separate owner gates.

[Final queue membership](../../queue/native-attribution-assessment.md)
remains a separate question. No receipt can establish a missing native
link. Preserve observation and keep live admission disabled.
