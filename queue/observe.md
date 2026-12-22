# Dispatcher configuration and observer

The JSON file dispatcher-app.json describes a private Rusty-Mill GitHub App.
Register it separately from the queue App. Disable inbound App webhooks.
Only install on Rusty-Mill/.github with Contents write for repository dispatch
and Actions read for verification. No branch protection bypass, target access
or organization permissions. Keep the private key in an isolated signing
service, outside the webhook receiver and target repositories. Record the
installation ID and bot user ID separately. Never reuse the queue App signer.

The observation workflow stays disabled until the host repository variables
DOTTIUS_DISPATCHER_BOT_ID and DOTTIUS_OBSERVE_REVISION match the bot user ID
and reviewed full default branch SHA. Keep DOTTIUS_APP_QUEUE at observe and
DOTTIUS_ORG_QUEUE_ENABLED at false. Configure the trusted verifier separately
with the same bot ID and revision plus the numeric workflow ID. Do not accept
those pins from incoming events. The schedule remains independent.

Explicit cleanup replaces the token action's automatic post-job revocation so
the verifier can check its named step. Require DELETE 204 followed by GET 401.
A failed or interrupted cleanup requires reconciliation. Runner termination
can prevent cleanup. Treat an interrupted run as unresolved until verified.
The workflow never receives a write grant. Removing the revision pin stops
future event scans. Reconcile outstanding claims before rotating pins.

Before any live test, verify host protections, credential isolation, App
installation scope, and the verifier's run and job field contract. Test with
synthetic requests offline using python3 -W error -m unittest discover -s tests -v.

An event scan fails if a GitHub request fails, GraphQL returns errors, or
required PR evidence is truncated. Cleanup still runs. The verifier must
leave the claim pending for reconciliation. A valid decision to block a PR
because of a hold or failed CI is a completed evaluation. Scheduled scans
retain their existing per-PR refusal behavior.

A visible unresolved thread, label or prior queue event establishes a
blocker even if other pages remain. Without a confirmed blocker, partial
review threads, incomplete queue history, short check results or an
exhausted job search with unseen records leave the event claim pending.
A scheduled scan still refuses that PR and proceeds to the next candidate.

## Reconcile a failed cleanup

A successful scan with failed cleanup is a failed run. The observer sends
DELETE once and requires 204. Only then can a GET returning 401 prove
revocation. A 200, 502, 503, 504 or transport error on GET permits at most
two further checks after one and two seconds. Other responses stop the check.
The diagnostic fields contain no token, response body or exception text.

1. Pause only the worker timer and wait for the worker to exit. Keep the
   receiver available. Confirm no competing worker or in-flight dispatch.
2. Take a consistent SQLite backup using the online backup API. Record the
   repository ID, generation, accepted flag, claim time, current pending
   generation, workflow run ID, attempt, revision and cleanup evidence.
3. Never replay the historical run. Investigate revocation separately.
   Expiration limits exposure but cannot prove explicit revocation. If the
   evidence remains ambiguous, leave the claim in place pending an explicit
   owner decision covering this exact incident.
4. A separately authorized exception must preserve an audit record of the
   failed cleanup, evidence and decision. Never call complete_verified for
   a failed run. In a single write transaction recheck the exact claim,
   require a newer pending generation for that repository, and retire only
   the authorized claim. Roll back on any mismatch or unexpected row count.
   Leave pending and deliveries untouched. If there is no newer generation,
   stop for a separate recovery decision.
5. Confirm the latest pending generation survived and no unrelated claim
   changed. Resume only after validating the rollout and revision pins.
   Verify the next new run, token cleanup and local acknowledgement.
