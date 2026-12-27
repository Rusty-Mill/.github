# Hive launch boundary

Live admission is disabled in source. No command, service, workflow,
secret lookup, grant generator or installation step is included. Neither
the public receiver nor the dispatcher image contains this package.
Only offline tests simulate authorization. The existing reporting and
observation controls remain independent.

## Trust boundary for future operator review

A future independently reviewed bootstrap must start an isolated Python
interpreter on Hive as the dedicated collector account (UID and GID 1012).
Use a clean, root-owned, immutable source bundle at
`/opt/dottius-canary/<full protected host commit>`. Before **any** import,
verify its provenance independently, limit imports to trusted system modules
and the exact source files in FILES, and exclude bytecode caches, package
initializers, symlinks, writeable parents and extra loaders. Disable bytecode
writes. The launcher's authenticated GitHub tree comparison checks runtime
files again before requesting target credentials. A running Python module
cannot establish trust in its own loader.

The caller supplies a host signer and an authenticated TargetClient. A dedicated
host installation needs read-only contents, variables and metadata for
Rusty-Mill/.github alone. Neither the existing dispatcher nor the target
installation is accepted as that reader. The separate broker holds the target signer for the
dedicated single-repository canary App described in [qualification](qualification.md). Never expose a raw key to PR code or pass a personal
access token. Provisioning, verifying the available permissions and
authorizing a live test remain separate decisions.

## Exclusive authorization

The trusted operator must fence all competing writers, confirm a current
ledger backup and independently check the one-slot schema before granting
access. The host lock only serializes cooperating processes on Hive. It
cannot prevent unrelated accounts from queueing through GitHub. Withhold
the grant if that exclusion cannot be maintained.

Under the root-controlled directory `/etc/dottius-canary`, the launcher
expects a permanent regular file `writer.lock` and an independently
provisioned `grant.json`. Both must be root-owned, single-link and
readable by the dedicated account. No group or other writes. Never replace
the lock. The owner publishes or withdraws the grant atomically. Its only
allowed fields are purpose (single-protected-enqueue-v1), exclusive (true),
host_installation (numeric), issued (UTC Unix seconds) and permit (exact
Permit fields in admission.py). Use a fresh grant ID and a lifetime of at
most 600 seconds. The registry digest covers the raw enrollment file at
the authorized revision. Changes to the grant, loss of lock identity,
expiry or a host control mismatch abort the attempt. Withdrawal cannot
recall an in-flight request. Keep all other writers fenced through
reconciliation.

The private ledger is fixed at the dedicated account's existing location.
Retain the native receipt even if cleanup fails. The revoked field remains
empty until both target tokens and the host token pass verified cleanup.
An exception before reservation may still require host-token reconciliation.
Never assume an absent ledger row proves no token was minted. Review
independent audit evidence and expiry before proceeding. The launcher
never retries, deletes a slot, restores a backup or changes GitHub settings.
