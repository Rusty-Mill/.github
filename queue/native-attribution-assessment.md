# D4 · Can a protected landing be attributed to one queue entry?

**Direct attribution remains UNKNOWN. Stop recurrence.** This assessment
applies the [recurring admission contract](recurring-admission.md) to the
retained December pilot. It does not qualify the pilot identity, change
the [one-slot verifier](../canary/admission.py) or accept a weaker rule.

## Reproducible read-only evidence

| Record | What to compare | Limit |
| --- | --- | --- |
| [Pilot job](https://github.com/Rusty-Mill/rusty_mill/actions/runs/50349640044) | The completed enqueue log at 2026-12-18 17:40:01 UTC names PR 2466, reviewed head `95e3570cdfd50fc2a9a4207a7766a2247452f11c` and entry `MQE_lQDOUFCd788AAAABYEgGTc4ABO2wzgUNYm0`. | Historical pilot receipt only. A log line cannot stand in for the canary's durable intent and authenticated mutation response. |
| [PR 2466](https://github.com/Rusty-Mill/rusty_mill/pull/2466) | Compare the PR head with the logged head. GitHub records the merge at 17:49:03 UTC with commit `9461cb19b0fa3a0285d7aba8f6f53969bc37da7e`. | Matching head and landing do not identify which admission survived. |
| [Group run 50351934152](https://github.com/Rusty-Mill/rusty_mill/actions/runs/50351934152/job/155331202974) | Filter runs on that landed SHA to the merge_group event. The successful run includes the affected-crates planning job whose log shows the same checkout SHA. | This comparison identifies a group checkout. It does not requalify all enrolled checks or prove membership of the recorded entry. |

If historical logs expire, record unavailable evidence. Never recreate an
enqueue to recover missing provenance. These observations establish no
new authorization.

## Where the native link ends

- [Enqueue and queue entry](https://docs.github.com/en/graphql/reference/pulls#mergequeueentry).
  The canary binds the PR node and expected head, checks the echoed
  operation ID and preserves the returned entry ID. An entry's nullable
  headCommit is described as the head of the entry. I found no documented
  guarantee it identifies the exact tested group through rebuilds.
  Queue ID, timeline event ID and entry ID identify different records.
- [Group event](https://docs.github.com/en/webhooks/webhook-events-and-payloads#merge_group)
  and [Actions event identity](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#merge_group).
  The group SHA and ref identify the requested checks. The documented
  contract does not establish a retained mapping of entry IDs to that SHA.
  [Queue jumps can cause rebuilds](https://docs.github.com/en/enterprise-cloud@latest/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue).
  A prior group association would need finality evidence too.
- **Landing.** The current verifier checks ordered parents, the original
  head and sampled base, then the pinned group gate on the landed commit.
  Reading an entry from the same local row as the verified outcome
  preserves correlation. It cannot create an authoritative provider link.

## Counterexample and acceptance cases

Suppose the retained evidence is a receipt for E1 and successful group
checks on landed commit G. In one history E1 survives to G. In another,
E1 is removed and E2 admits the same unchanged PR before G is built.
The retained receipt, PR identity, ordered parents and successful checks
can look identical. This is a hypothetical ambiguity, not a claim of
removal during the pilot.

| Additional observation | Strict disposition |
| --- | --- |
| Same PR, entry position, actor, time window or branch only | Unknown. Keep writes stopped. |
| E1 associated with an earlier group, later replaced by G | Unknown for G. Do not transfer success across SHAs or identical trees. |
| Authoritative membership names E2 instead of E1 | Conflict. Preserve both records for reconciliation. |
| Missing receipt, failed persistence, competing admission or incomplete history | Stop. Never retry the mutation or infer admission from landing. |
| Exact E1 explicitly bound to final G by retained provider evidence | Candidate direct evidence only. Still require full independent landing, single-PR, cleanup and authority gates. |

## Smallest remaining provider question

Can GitHub supply a documented, authenticated, retrievable record binding
the exact MergeQueueEntry node ID to a particular tested group commit,
including repository, base, all member identities, supersession and final
disposition after removal or landing? Request schema, retention, access
requirements and an example across a rebuild and re-entry. A documented
equivalent chain of immutable identifiers would also warrant review.

Until that evidence exists, keep the strict result unknown. The separate
isolated-PR alternative in the contract remains unapproved and could
never satisfy a consumer requiring a direct link. No provider request
has been sent. No enqueue, workflow change, pin sync or activation.
