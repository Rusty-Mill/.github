# Offline webhook dispatcher

This component consumes the [webhook inbox](webhooks.md) using SQLite 3.35 or later.

Run `python3 -m unittest discover -s tests -v`. There is no executable entry point,
network transport, credential, Actions trigger or live queue change here.

The dispatcher reads the receiver's private local SQLite inbox and the trusted
host registry. Only pass current trusted control values to dispatch. Missing
or conflicting controls stop new dispatches. The worker commits a per-repository
claim before calling the injected transport. The destination, event type and
two numeric fields are fixed by code and enrollment. A 204 response leaves
the claim outstanding until the scan finishes. A crash or ambiguous response
leaves the same claim in place. Inspect observe_claims.claimed for stale work.
Never automatically expire claims or retry ambiguous sends. A newer generation
survives completion of an older claim. The scheduled fallback is independent.

Before live integration, provide a separate host-only App transport, an
authenticated completion verifier and a procedure to reconcile stale claims.
Keep the receiver isolated from App credentials. Do not expose complete_verified
as an HTTP endpoint. The verifier must confirm the pinned sender, host, workflow,
revision, run attempt, successful read-only scan and token revocation for the
exact repository and generation before calling it. Quiesce and reconcile
outstanding runs before any database restore or enrollment change. Generation
numbers are local to one persistent inbox. No production activation is included.
