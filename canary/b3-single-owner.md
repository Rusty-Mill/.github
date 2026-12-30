# B3-SO · Administrative authority under one human owner

**Decision recorded.** Nano is the sole trusted human root across GitHub,
AWS and Hive. Codex implements changes. Dottius independently reviews the
exact source revision. No second human administrator is assumed.

**Qualification is open.** This proposed profile describes what would have
to be demonstrated under that decision. It does not amend the existing
[authority worksheet](authority-custody.md) or [qualification contract](qualification.md).
The original dual-human criteria remain unmet. Report any future B3-SO
verdict separately. No source review approves a risk exception, deployment
or live admission.

## Trust boundary

Protect against one mistaken or compromised agent, routine administrative
session, workload or release process acting alone. Treat agent output as
untrusted input to enforcement. A shared owner, account recovery, device,
identity provider or session may defeat nominally separate roles. Neither
agent is a second custodian. Two accounts controlled through one ordinary
session are a single authority for this assessment.

Nano retains ultimate override and recovery capability. This model cannot
exclude deliberate owner override, total owner compromise, correlated
agent compromise or prolonged owner unavailability. Record each residual
risk, compensating control, evidence and owner disposition privately. If
owner compromise must be covered, this profile is insufficient. Keep the
original independence requirement and defer operation.

## Required separation

| Actor or function | Allowed responsibility | Required exclusion in ordinary operation |
| --- | --- | --- |
| Nano | Policy, exceptional recovery, scope, risk decisions and separately authorized activation | Keep privileged recovery access separate from daily sessions and agent environments. Require hardware-backed authentication and independent recovery alerts. |
| Codex | Implement, test, open source PRs | No self-approval, authority to change enforcement directly, recovery access or production issuance. |
| Dottius | Review immutable source and CI as dottiusmaximus, record the decision | No source substitution, control of execution or expansion of permissions. Never count approval from the implementation identity. |
| Protected validator and writer | Enforce the reviewed policy and a single authorized operation | Cannot modify policy, issue their own authority, reset reservations or waive native gates. |
| Host reader and target broker | Separately bound services, roles and channels | Neither can administer the other. Keep observer, dispatcher, PR code and agent sessions outside both boundaries. |
| Emergency stop and audit | Contain a domain and retain independently protected evidence | Stop authority cannot restore or edit the controller. Audit readers cannot mutate the system or its history. |

These are proposed enforceable limits, not a claim about current access.
If a connector currently acts as an owner, a promise to use fewer powers
does not establish separation. Require evidence of reduced effective access
before admitting that route. Keep emergency stop available immediately.
Recovery must be a distinct owner decision after reconciliation, fresh
technical review and release verification. Never auto-restore on timeout.
If Nano is unavailable, suspend new writes and preserve observation and
evidence. Do not elevate either agent as a substitute.

## Evidence and tests for each domain

Apply separately to Host Reader (.github, 1311273707) and Target Broker
(rusty_mill, 1347460591). Reuse the worksheet's authority inventory.
Record actual controlling identities in a restricted register only.

1. Trace routine and exceptional access through organization ownership,
   groups, delegated roles, root recovery, device and session sharing,
   repository and App administration, trusted workflows, release artifacts,
   runner administration, Hive privileged access, emergency controls and
   log retention. Record human control of every machine principal. Include
   the AWS management account explicitly. [Service control policies](https://docs.aws.amazon.com/organizations/latest/userguide/orgs_manage_policies_scps.html)
   do not constrain principals there. Retain all existing preparation holds.
2. Document who can change each enforcement point, replace validators or
   recover either App. Identify the sole-owner paths explicitly. Reject
   any routine path that can perform both implementation and independent
   approval, rewrite the decision record, restore after a stop, issue outside
   the approved release or control both services.
3. Require evidence that changes to trusted code, identity policy, audit
   settings and recovery paths are independently reviewed, attributable and
   visible outside the changed component. Privilege expansion requires a
   separate explicit owner decision bound to the exact change. An alert or
   a delay alone cannot prevent a prohibited action.
4. Demonstrate refusal of wrong actors, stale reviews, modified releases,
   expired authority, competing writers and incomplete evidence. Show that
   loss of either agent or the audit destination cannot authorize new work.
   Test containment without the release executor and verify observer
   independence. Reuse prior offline evidence only for the properties it
   demonstrates. Live checks require separate authorization.
5. Keep the [one-use canary](README.md), [broker boundary](broker-boundary.md)
   and [recurring admission gates](../queue/recurring-admission.md) in force.
   Neither human ownership nor an AI review supplies an admission permit.

## Acceptance record

For each domain record the profile revision, protected source and policy
digests, scope, evidence references, tested denials, unresolved dependencies,
Dottius review, Nano's explicit residual-risk decision, UTC validity and
next review. Reopen on changes in effective access, recovery, custody,
trusted release or identity policy. Missing or expired evidence means defer.

Current result for both domains is **owner model selected, implementation
and qualification pending**. A future SO acceptance requires a separately
reviewed change reconciling every conflicting dual-human clause. No implicit
waiver, operational authority or change to the observer follows here.
