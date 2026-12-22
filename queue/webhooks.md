# Event-driven queue scans

## Offline boundary

Only the WSGI receiver and local SQLite inbox exist in this change. Run
`python3 -m unittest discover -s tests -v` from the repository root.
Tests sign synthetic deliveries and use temporary databases. There is no
listener, dispatch client, workflow change, App key access or queue operation.

## Receiver contract

A future Rusty-Mill organization webhook would send JSON over HTTPS. Restrict
the ingress to one endpoint, reject duplicate routing headers, bound read
time and body size, and preserve the original bytes. Inject a separate random
webhook secret into Receiver. Never log payloads, signatures or secrets.
Use private persistent local storage with one inbox per deployment.

POST requires a content length up to 2 MiB and a UUID delivery ID.
Verify [GitHub's HMAC-SHA256 signature](https://docs.github.com/en/webhooks/using-webhooks/validating-webhook-deliveries)
before JSON parsing. Only the body is signed. Headers are routing hints.
Check the organization and owner IDs, full repository name and repository ID
against the host registry. A delivery can only request a fresh repository scan.

| Event | When to request a scan |
| --- | --- |
| pull_request | Open, reopen, synchronize, edit, label changes, draft transitions, close or dequeue |
| pull_request_review, pull_request_review_comment, pull_request_review_thread | Review changes, comment changes or thread resolution changes |
| issue_comment | Create, edit or delete on a PR, including hold changes |
| workflow_run | Completion of a pinned PR workflow, including failure |
| push, merge_group | Default branch update or merge group activity targeting that branch |

Return 202 after committing the delivery ID, body digest, timestamp and pending
scan together. Return 204 for duplicates and ignored events, including host
workflow activity. Reject invalid requests with 4xx and storage failures with
503. Never persist PR text. Keep delivery IDs for seven days, pruning on
receipt. Reusing an ID with changed accepted content during retention fails.
A replay under a different ID can cause a fresh scan.

The first event sets a 15-second deadline. Later events replace the generation
without pushing back the deadline. A single future consumer reads ready pairs
of registry name and generation. Acknowledge only after confirmed scan success
for that pair. A stale acknowledgement cannot erase later work, even after
delivery expiry. Reads do not lease work. Multiple consumers would need atomic
claims. Limit retries with backoff, alert on stale work and preserve unresolved
records. [GitHub does not automatically redeliver failures](https://docs.github.com/en/webhooks/using-webhooks/handling-failed-webhook-deliveries).
The scheduled scan covers missed events, oversized payloads and downtime.

## Proposed integration, pending separate authorization

1. Isolate the dispatcher from the public receiver. Give only the dispatcher
   a dedicated GitHub App installation on Rusty-Mill/.github. Keep the Dottius
   queue key inside its existing protected Actions environment. No user login
   is needed. [Repository dispatch](https://docs.github.com/en/rest/repos/repos#create-a-repository-dispatch-event)
   requires Contents write on the host. Review this risk, protect the host
   branch and deny bypass before provisioning. No target repository access
   is needed by the dispatcher.
2. Send event type `dottius-observe-v1` with only numeric repository ID and
   generation. Use a separate host workflow. Pin sender ID, verify the current
   host default branch and registry, reject extra inputs and require observe
   mode with the manual route off. Keep the schedule trigger separate.
   Its check_history reads schedule-only runs and requires consecutive run
   numbers. Adding a dispatch trigger there could leave a missing predecessor.
3. Reuse the existing scanner with QUEUE_MODE fixed to observe, no grant and
   a read-only token limited to the selected repository. Re-fetch the PR,
   exact head, independent review, pinned CI, GitHub holds and dependencies,
   queue history and branch state. Never execute target code. Revoke the
   token on exit. Correlate completion to the generation. Dispatch acceptance
   alone cannot acknowledge work.
4. Preserve the ten-minute scheduled sweep at minutes 7 through 57 in steps
   of ten. GitHub can delay it. Keep observation concurrency separate so
   neither path cancels the other. Compare decisions on identical snapshots,
   record event-to-scan latency, verify token scope and revocation, and test
   missed deliveries and restart recovery. To roll back, stop the dispatcher
   and webhook and retain the schedule.

## Before any write path

Keep event scans read-only. Any future writer must share one durable admission
record across both triggers keyed by repository ID, PR and head SHA. Serialize
claims before enqueue, revalidate all gates, bind the expected head and retain
the queue entry ID. Stop on uncertain results until reconciled. Preserve
first-attempt checks, block prior queue activity or incomplete history and
require native merge-group CI. A rerun cannot resolve an ambiguous write.

The [reporting ledger](admission.md) exercises cross-trigger reservations
without granting writes. The previous standing grant is unused. Leave the
observer in observe mode and reconcile outstanding work before pin changes.
