# Stage 6 single-PR canary library

**Source review only. Live admission is disabled.** Neither the pod image nor
an Actions workflow loads this writer. There is no command, scheduled task,
secret lookup, grant, database migration at startup or activation variable.
Keep observation on and automatic queueing off. Do not move the production
pins or repurpose the dispatcher key for this code.

## Integration contract for a separately authorized experiment

Use a trusted process running the exact reviewed protected host revision on
one machine, under the existing dedicated collector account. No PR checkout,
workflow input or webhook may provide code, authority or credentials.
Before any experiment, pause competing submitters and verify the ledger and
a fresh SQLite backup. Provision SCHEMA once in the existing reports.db
using the collector's ledger connection. Never replace it with a new copy.
No experiment has been authorized by this change.

The [disabled Hive launcher](hive.md) isolates four capabilities for submit.

* host_get reads live GitHub host metadata, branch protection and Actions
  variables with an authenticated read-only host App. No caching. It returns
  parsed successful responses only. Errors must stop execution.
* read_exclusive_grant returns a Permit only while the separate owner's
  authorization is valid and this process holds exclusive control over all
  submission routes. Require an independently protected source, a unique
  nonsecret grant ID, absolute UTC expiry within ten minutes, verified host
  checkout SHA, SHA-256 of queue/repositories.json at that revision, numeric
  repository, PR, full head and original reported run ID. Check the running
  checkout against that revision. Return no permit on revocation, lost lock
  or uncertainty. Never derive the grant from arguments or an eligible report.
* finish_host closes the launcher's host reader and verifies revocation
  before recording cleanup. The library requires this callback. Only a
  separately reviewed launcher can establish its provenance.
* signer is a TargetClient for the isolated broker. Keep the target JWT and
  key outside this module, the observer and dispatcher. Validate permission
  support before a live experiment. Only merge_queues write is requested for
  the mutation. If insufficient, stop for review. Never widen access on retry.

Production signers, credentials and provisioning are deliberately absent. The
module checks host identity, protected tip, observation revision, observe
mode, manual route off and permit continuity. One globally unique SQLite
slot commits before token acquisition. Historical reports establish prior
eligibility only. Two fresh matching preflights use the normal policy and
a separate read token. After the final check the writer sends one
enqueuePullRequest with expectedHeadOid. GitHub can atomically check the
head. Other evidence may change after the last read. Preserve native gates.

## Inspection and recovery

Read the single canary row without changing it. A row consumes the entire
experiment even if a check, token request or network operation failed.

* Missing entry means admission is unconfirmed. Inspect native queue history,
  App activity and token expiry. Never retry the mutation or delete the row.
* An entry without revoked means the native receipt survived but cleanup
  is uncertain. Reconcile separately. A successful return requires explicit
  revocation and verification of both target tokens and the launcher host token.
* An entry with revoked permits read-only verify_merge using the same
  trusted checkout and operation-bound broker client. It accepts only a landed merge with the
  original base and head as its two ordered parents, exact landed SHA tested
  by first-attempt merge_group CI, enrolled workflow blobs, providers and
  successful jobs. It stores the verified result after read-token cleanup.
  Pending, failed, rebased, batched, over 100 jobs, changed base, missing
  evidence or a different landed SHA requires inspection. A missing outcome
  never means the PR failed to merge. Verify token cleanup before repeating
  any uncertain follow-up. No direct queue-entry-to-group ID link is claimed.
* After a crash, storage rollback, incomplete token cleanup or suspected
  competing submission, withdraw the grant and reconcile externally. Never
  restore an older database to rearm the canary.

Run offline tests with `python3 -m unittest discover -s tests -v`.
