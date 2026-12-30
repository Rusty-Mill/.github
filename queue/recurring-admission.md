# Recurring protected queue admission

Proposed acceptance contract for Rusty-Mill/rusty_mill only. No activation,
grant, policy exception, deployment or change to observation is authorized.
Keep the [reporting controls](admission.md) and [one-slot canary](../canary/README.md)
intact. Approval of these requirements does not approve operating a writer.

## Evidence decisions

Record four separate facts. A later fact never fills in a missing earlier one.

| Fact | Minimum evidence | If incomplete |
| --- | --- | --- |
| Eligible at scan time | Original reported reservation, eligible verdict, exact host revision, registry digest, repository ID, PR, full head and run ID. | Reject stale, duplicate or incomplete imports. Never rearm a reservation. |
| Admitted by this operation | Durable prior intent, exclusive authority and one successful protected enqueue response for the bound PR node and expected head, matching operation ID and a persisted native entry ID. | Treat a timeout, lost response, malformed result or failed receipt commit as unknown. Freeze writes even if the PR later lands. |
| Protected landing verified | Same repository, PR node, base branch and original head. Merged PR with landed commit whose ordered parents are exactly the sampled base and approved head. Verify the landed SHA against the enrolled gate below. | A queued entry alone is pending. Removal, replacement, changed base, grouping with other PRs, incompatible parent order or conflicting history requires inspection. |
| Direct entry-to-group attribution | Authoritative retained evidence explicitly linking that exact entry ID to the tested group commit. | Record unknown. Never infer this link from time, a branch name, PR number, matching parents, entry position or a successful check. |

For the landing gate, require the canonical successful check and job on
the exact landed SHA, pinned context, App, workflow ID, path and blob,
matching suite and repository, first-attempt successful merge_group run
created no earlier than the operation, matching queue branch, complete
job list within the verifier limit and stable run readback. Preserve all
checks in [group_gate and verify_merge](../canary/admission.py). A successful
PR test merge, a later rerun or an identical tree at another SHA cannot
substitute. A bounded read-only follow-up may observe a still-pending merge.
Do not repeat a mutation to resolve an unknown.

The [December pilot](https://github.com/Rusty-Mill/rusty_mill/pull/2466)
illustrates the distinction. Its [enqueue run](https://github.com/Rusty-Mill/rusty_mill/actions/runs/50349640044)
and [merge-group CI](https://github.com/Rusty-Mill/rusty_mill/actions/runs/50351934152)
support separate claims. They do not demonstrate direct attribution or
qualify the dedicated canary identity. The [GitHub queue entry fields](https://docs.github.com/en/graphql/reference/pulls#mergequeueentry)
and [merge-group event](https://docs.github.com/en/webhooks/webhook-events-and-payloads#merge_group)
must be interpreted according to their own contracts.

**Decision before unattended rollout.** Preserve the direct-link result as
unknown unless independently proved. The existing canary can report admission
and verified landing separately. For recurrence, default to stop if the link
is unknown. The proposed narrower alternative requires explicit owner acceptance
and independent review of the following standard before activation. Allow
progress on separate proven admission and landing only for one isolated PR,
with an empty target queue at selection, demonstrably exclusive writers,
complete retained history excluding removal, re-entry or competing submissions,
no overlap through verification and verified cleanup. Record the direct link
as unknown even then. If any of those controls cannot be proved, stop. This
alternative never supplies a missing direct ID for another consumer such as
the integration controller. Do not relax its qualification criteria.

## Replace manual selection only under separate authority

1. **Qualify first.** Require accepted D4 evidence for the exact release,
   effective role separation and containment, verified launcher and broker,
   real writer exclusion, current private ledger and backup, and a separately
   authorized successful one-PR canary with cleanup and independent review.
   Retain its spent slot forever. Existing observation and manual-route-off
   settings stay independent of writer eligibility.
2. **Bound the policy.** Require a separately approved, revocable policy with
   immutable ID and digest, protected host revision and registry digest,
   exact target repository ID and default branch, allowed change scope,
   start and expiration, maximum submissions and accountable stop owner.
   Missing, unbounded, expired, changed or exhausted policy means no write.
   Begin with one outstanding operation globally and one enrolled target.
   Scope requiring a new owner decision remains held. Never infer permission
   from an event, report, label removal, contributor message or successful CI.
3. **Select one head.** Use the existing [GitHub clearance rules](README.md)
   and canonical preflight. Require complete GitHub evidence and exact-head
   independent review, resolved holds and dependencies, clean same-repository
   PR, no previous queue activity, enrolled checks and effective rules. Move
   outstanding restrictions into GitHub before cutover. A future trusted
   selector must bind one exact report tuple at a time without wildcarding
   the current selector or using historical reports as a backlog. Concurrent
   scans of the same head converge on the original durable reservation.
4. **Spend once.** Extend the canonical ledger through a reviewed migration.
   Bind a unique operation to the original report, policy, target, PR node,
   approved head, sampled base, review identity and expiry. Atomically reserve
   capacity and consume the operation before target issuance. Enforce
   uniqueness across policies, restarts and overlapping collectors for
   (repository ID, PR, head). Preserve all historical rows, including the
   canary. A changed head requires a fresh review, report and authority.
   Account for host access even if reservation never commits.
5. **Submit once.** Bind each broker role to that operation and phase with
   durable single-use consumption. Recheck authority, lock, expiry, protected
   revision and two matching live preflights immediately before the mutation.
   Send only the bound enqueue with expectedHeadOid. Review and base can
   still change after sampling. Keep GitHub protections authoritative.
   A client correlation ID is not a retry guarantee. A single issuance alone
   cannot restrict a bearer to one use. Require proven confinement and
   exclusion through reconciliation or a separately reviewed mutation proxy.
6. **Close before advancing.** Persist the native receipt before cleanup.
   Require verified cleanup of every issued credential including follow-up
   reads under the [qualification contract](../canary/qualification.md).
   Retain public evidence IDs and decisions only. Never store bearer material
   or raw service responses in the audit trail. Reconcile all ambiguous
   issuance externally. Only independently verifiable terminal success under
   the approved evidence standard permits the next selection. Fail closed on
   uncertainty, loss of custody, inconsistent storage, clock or fence, or a
   new hold. Stop new writes independently of observation. Preserve intent
   and available receipts, notify the stop owner and require a reviewed
   resolution. No automatic retry, dequeue, ledger reset or rollback to an
   unspent snapshot. Revocation cannot recall an in-flight submission.

## Required acceptance evidence before enabling recurrence

| Scenario | Required result |
| --- | --- |
| Two valid successive heads within an approved finite budget | Separate review, reservation, authority, receipt, cleanup and verified landing for each. Never overlap. Refuse the next operation at the cap. |
| Same head from two triggers, restart or policy replacement | One durable operation at most. No duplicate issuance or mutation. |
| Review revoked, dependency added, registry changed, base advanced, selector stale or policy withdrawn | No submission after detection. An in-flight outcome is reconciled under the original record. |
| Process loss before or after issuance, mutation, receipt persistence or cleanup | No replay. Unknown state stops subsequent writes. Preserve the native receipt if captured. |
| Native removal or re-entry, missing history, wrong provider, rerun, batching or mismatched SHA | No verified attribution or automatic progression. |
| Emergency stop or observation cutover | Demonstrate independent writer shutdown, protected evidence retention and continued observation. Never repurpose the observer token. |

Codex supplies bounded source and reproducible evidence. Dottius reviews the
exact revision, failure cases and CI independently. Nano retains authority
over merges, qualification, the evidence standard, activation and scope
expansion. No target beyond the first repository inherits this approval.
