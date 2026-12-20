# Isolated App transport and completion contract

Run `python3 -W error -m unittest discover -s tests -v`.
All tests use synthetic responses. There is no active workflow, registered
webhook, key, signer or worker entry point in this change.

## Trust boundaries

An isolated worker supplies AppTransport with a dedicated host-only installation
ID and a trusted callable returning a fresh App JWT. Keep signing outside the
receiver. Never reuse the queue installation or expose the JWT to a request.
Pass AppTransport.post to Dispatcher. Only trusted configuration can supply
observe and manual-route controls. Dispatch needs host Contents write. Use an
installation limited to Rusty-Mill/.github without protection bypass. Approve
this permission separately before wiring credentials.

For verification, accept a candidate run ID as an untrusted hint. Select the
target and generation from the durable claim. Load the bot user ID, workflow
ID and full reviewed host SHA from protected configuration. Never derive pins
from the event. AppTransport.verify uses a separate Actions read token and
reads the run before and after fetching first-attempt jobs. It only completes
a matching claim after successful cleanup of the verification token.

## Required future workflow

The pinned dottius-observe.yml must validate the sender, event type, enrollment,
manual route and observe mode, with no write path. Set the run name to
`dottius-observe-v1 <repository_id> <generation>`. Provide one job named
`observe` with the four ordered step names in scripts/dottius_transport.py.
The last step must run on failure and independently verify target token
revocation, failing if uncertain. The adapter trusts the reviewed implementation
at the pinned SHA for what these steps prove. A step name alone cannot establish
token scope or revocation. Check actual GitHub response fields and skip behavior
in an authorized read-only canary before relying on the contract.

An ambiguous dispatch or rejected receipt leaves the claim pending. Alert on
reconciliation results and stale claims. Do not automatically resend. Preserve
the scheduled fallback, avoid restoring a reused generation namespace, and
reconcile outstanding work before changing pins or restoring storage.
