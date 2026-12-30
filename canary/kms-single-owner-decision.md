# D4 · Single-owner KMS decision and remaining evidence

**Host and Target remain deferred.** Nano is the sole trusted human root.
The [original worksheet](authority-custody.md) still requires controls that
one person cannot satisfy. [B3-SO](b3-single-owner.md) and
[B5-SO](b5-single-owner.md) describe a possible replacement standard.
Source approval changes none of those requirements.

## Decide whether the route is viable before spending on implementation

Prefer eliminating persistent private keys wherever the existing contract
can be met. For the existing Host signer and Target broker, the narrowest
import candidate evaluated here is one owner-only handling window per
approved version, no retained recovery copy and replacement on loss.
No such exception has been accepted. Apply each row separately per domain.

| Question for Nano | If required | Otherwise, the minimum proposed exception |
| --- | --- | --- |
| Must the system withstand compromise of its sole human root? | Stop. Separate ordinary roles cannot bound that root. | Acknowledge common recovery control. Demonstrate that no ordinary session or agent connector can control both services or bypass review. |
| Is non-exportability from creation, prevention of unilateral plaintext access or a second human witness mandatory? | Stop the PEM import route. | Accept that Nano could have sole access and an undisclosed copy could survive. Require isolated handling and separately reviewed public identity and disposal evidence. |
| Must the same signing version be recoverable after material loss or expiry? | Defer for separate custody review. | Accept loss of service until a fresh App key, KMS ARN, release manifest and independent review are separately authorized and qualified. |

Record unanswered decisions as deferred. Codex implements and Dottius
independently reviews technical evidence. Neither can witness physical
handling or accept residual risk. Before any adoption, reconcile the
original clauses on shared administration, alternates, recovery, import
lead, witness and disposal with the exact replacement controls. Record
remaining gaps explicitly. A favorable answer for Host cannot clear Target.

## Three failure cases that determine the decision

1. **Material expires while Nano is unavailable.** [AWS KMS](https://docs.aws.amazon.com/kms/latest/developerguide/importing-keys-import-key-material.html)
   permits optional material expiry up to 365 days after import. Changing
   expiration requires reimport. [Asymmetric material](https://docs.aws.amazon.com/kms/latest/developerguide/importing-keys-considerations.html)
   cannot be replaced with different material on the same key. Without
   an original copy, treat expiry as permanent retirement of that version.
   Accept downtime. Never promote a backup identity or auto-renew.
2. **A prior copy cannot be excluded.** [GitHub App keys](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/managing-private-keys-for-github-apps)
   have no automatic expiration. KMS disablement cannot revoke copies
   outside KMS. GitHub [restricts deletion of the last key](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/workload-federation-in-github-apps).
   Require a reviewed means to contain GitHub access even if replacement
   and owner recovery are unavailable. Until evidenced, containment is
   unknown. Reconcile outstanding bearers separately.
3. **A signing service is isolated but installation scope drifts.**
   KMS cannot prove which repositories an installation can access.
   The [inventory tests](../tests/test_host_scope_inventory.py) demonstrate
   that two filtered views can agree. Require independent complete scope
   evidence and control over alternate issuance before trusting either role.

## Qualification order and stop rules

- **Before an exception decision**, require effective authority and
  recovery graphs, agent access limits, protected audit evidence, verified
  isolation design and a disposition for the three cases above. Preserve
  the key-policy, member-account SCP and resource-side RCP signing holds.
- **Before a separately authorized ceremony**, require compatibility
  evidence for the formats and services, independent manifest validation
  by launcher and service, a disposal plan and an independently operable
  stop path. Retain all [qualification gates](qualification.md).
- **Before a release**, require redacted custody records, public fingerprint
  comparison, policy readback, denial tests, and separate evidence for
  key disablement, task stop, network isolation and bearer reconciliation.
  Preserve exclusive Target broker control of read, write and verify.

For each domain keep a private dated record of the handling deadline,
owner review deadline, exception end, release end, material expiry mode
and replacement decision date. Propose finite material validity only if
the availability cost is accepted. Review before the earliest applicable
expiry. Stop on expiry, unconfirmed disposal, changed evidence or uncertain
time. No deadline establishes disposal or GitHub revocation.

No provisioning, credentials, grants, pin or operational changes follow.
Keep observation running and admission disabled.
