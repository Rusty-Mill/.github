# Canary qualification contract

The launcher remains disabled. No production credentials, permissions or
report selectors are changed. This contract adds no grant creation route.

## D1. Existing dependencies and reuse decision

At host base `cdd397e260f265709ca2c9545f1de8860d34630d`, the workflows
`dottius-queue.yml`, `dottius-scheduled.yml` and `dottius-observe.yml`
reference App 5980572 and DOTTIUS_QUEUE_PILOT_PRIVATE_KEY. The queue policy
pins installation 187201990 and slug dottius-queue-pilot. Rusty Mill's
[dottius-queue-pilot workflow](https://github.com/Rusty-Mill/rusty_mill/blob/9743aebbc102cfaf38a45001ba3958885e98d6ae/.github/workflows/dottius-queue-pilot.yml)
also references this identity. These references establish dependencies.
They do not establish that workflows are active or exhaust external users.

The supplied inventory of 13 installations found no qualifying host reader.
The pilot lacks selected-only scope and reports contents and pull_requests
write access. Preserve it and dispatcher App 6312250 (installation 195236441
in scripts/dottius_worker.py). Exclude both identities from both canary roles.
Changing the pilot could interrupt observation. Narrowing its issued tokens
would leave its signing authority overprivileged.

## D2. Independent custody design

Use two separately administered signing services with distinct non-exportable
keys and separate access policies. Each service must authenticate the isolated
launcher, restrict its caller to the reviewed release and role, and bind
issuer, key version and short expiry internally. Deny generic payload signing.
Keep keys and signing access away from the receiver, worker, repository
workflows and ordinary collector processes. UID 1012 alone cannot distinguish
the launcher from those processes. Require independently verified process
isolation and negative access tests for each role before provisioning.
Different Python callbacks alone cannot demonstrate isolation.

Record only public identities, provider version, approved revision, time,
scope checks and cleanup outcome. Never log a JWT, bearer, key or response
body. Stop on ambiguous issuance and reconcile possible outstanding tokens
even if no ledger entry exists. Require DELETE 204 and subsequent GET 401
for each issued token. Block further attempts on uncertain cleanup.

## D3. Proposed configuration and source boundary

Both AppIdentity pins ship unset. A future reviewed release must bind each
App ID, installation ID, exact slug and numeric repository ID together.
No runtime input can enroll a signer. Keep LIVE_ENABLED false throughout
qualification. Use two private organization Apps for Rusty-Mill (308844696)
with selected repositories, no webhook or event subscriptions, and no
additional permissions beyond implicit metadata read.

| Role | Sole repository | Repository permissions |
| --- | --- | --- |
| Host | .github (1311273707) | contents and variables read |
| Target | One independently chosen enrolled repository | actions, checks, contents and pull_requests read, merge_queues write |

Verify the complete installation repository list independently. A narrowed
token cannot prove the installation has only one repository. Require evidence
of actual role permissions, token expiry, isolation, and revocation before
any activation decision. Effective enqueue rights remain unproven. Do not
broaden permissions to work around a failed check. App registration, key
creation, provider deployment, credential probes, grants and queue operations
are outside this source change.

## Qualification and remaining gates

The launcher receives a host AppSigner and a TargetClient. Only the isolated
target broker receives the target AppSigner. Never accept a user token,
a raw key, or signer configuration from a PR, report or event. Each token
request first checks the installation with that same App JWT. Installation
metadata must match the configured App, installation, organization, selected
repository policy and exact permissions. The target installation must cover
the union of READ and WRITE. Tokens are still issued separately and limited
to one repository and role. The existing host and target token validators
check actual token scope. No retries or permission escalation are provided.
This check does not prove key custody, effective GraphQL authorization or
exclusion of competing submitters. Verify these independently before use.

The current protected revision, report mode and exact report selector must
match the permit at every authority check. An eligible report must own the
original reported reservation on that revision. A duplicate or a historical
report cannot qualify. Preserve historical rows. If a head already belongs
to an older revision, select a fresh, independently reviewed head. Never
reset reservations to reuse one. A successful check still requires both
fresh preflights, native gates, original receipt and verified cleanup.

Production bootstrap, system permission checks, live activation and any
change to reporting configuration require separate authorization.

## Target broker boundary

The launcher passes a fixed BrokerRequest through TargetClient.exchange.
The operation must match the permit or the original ledger grant ID.
Only read, write and verify are defined. The broker maps verify to read
permissions. No caller-supplied URL, token, permission map or signing
payload is accepted. The trusted broker constructor receives the enrolled
repository name, authorized operation and private signer independently.
The shared exchange routine runs inside the broker for target requests.
It checks the installation and issues one scoped request with the same
JWT. The host reader continues to use admission.mint for host access only.

Deploy nothing from this change. target_broker.py is separate source,
excluded from the Hive runtime. No listener, key lookup, service unit,
transport implementation or durable authorization store is provided.
An in-process bound method is for offline fixtures only. It offers no
isolation. A production adapter must authenticate both endpoints, confine
the caller to the reviewed release, decode only the exact typed schema,
enforce timeouts and redact every error. Never deserialize Python objects
from the network. Never give the launcher a handle to the private signer.

The required consume callback must independently authenticate the caller,
check operation, role, expiry, phase, reservation and writer fencing,
and atomically spend that role before signing. It must reject duplicates
across processes and restarts even with fresh nonces. The local spent set
only guards one broker instance. An ambiguous failure burns the role.
Reconcile independently before any further action. No automatic retries.

The broker verifies scope and expiry, then returns only the bound request,
expiration, remaining lifetime and scoped installation bearer. The client
charges the whole exchange against that budget. The broker revokes a known
bearer on validation failure. After handoff the launcher owns cleanup.
Lost delivery requires separate reconciliation. The App JWT stays inside
the broker. A compromised launcher could still reuse an issued write
bearer within its scope until revocation or expiry. Single-use issuance
cannot enforce one mutation. A mutation proxy would require separate review.

See the [registration walkthrough](app-registration.md) for future planning.

## D4 provider integration and expiry policy

Both Provider pins ship unset alongside the unset App identities. A trusted
launcher and broker must independently authenticate the approved release. The host
permit, target submission and follow-up ledger revision must agree with
their signer's release. Each fixed request binds role, provider service,
issuer, key version, repository, installation, App, revision and a fresh
nonce. The injected channel returns a SigningReply for exactly that request.
The provider must construct RS256 claims internally, enforce clock health
and replay protection, and authenticate the confined caller. Never expose
a generic signing endpoint. No production transport or key is included.

Require independently authenticated, separately administered channels
with provider-enforced key isolation and hard I/O timeouts. Reject a reply
after five seconds and abandon qualification after ten seconds total
before the token POST. Elapsed checks alone cannot interrupt blocked I/O.
The provider reports JWT expiry in UTC epoch seconds, at most 120 seconds
ahead with more than five seconds remaining. The JWT stays opaque here.
GitHub authenticates the same JWT during installation inspection. An echo
of a challenge cannot establish custody or independently verify JWT claims.

Every usable installation bearer enters cleanup protection before scope
and expiry checks. Require whole-second UTC expires_at ending in Z with
more than 30 seconds and at most one hour remaining at receipt. Before
each use require more than five seconds by wall and monotonic deadlines.
Cleanup still runs on expiry. Never retry an ambiguous issuance. External
incident reconciliation, actual scope, isolation, token revocation and
a mandatory trusted caller remain prerequisites. No activation authority.

Sample UTC and the monotonic counter before signing. Immediately before
the installation GET, the scoped POST and at bearer validation, carry
forward the later of observed UTC and the previous UTC plus elapsed time.
A backward step cannot restore lifetime spent in transit. Anchor the
bearer's monotonic deadline to that conservative receipt time and retain
the independent wall check on use. Reject a regressing counter during
qualification. These checks still require a trusted initial clock.

During synchronous use each lease retains its last monotonic sample and
the earliest deadline seen so far. A wall-clock advance can shorten the
deadline. A subsequent rollback cannot extend it. Reject a regressing
monotonic sample or five seconds or less remaining. Exit the token context
and run cleanup on rejection. Never share a lease across callers.
