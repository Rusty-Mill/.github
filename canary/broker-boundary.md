# B6 target broker boundary

This source-only adapter implements durable operation and role consumption for
the [target broker contract](qualification.md). It is outside Hive's runtime
bundle. Nothing installs or activates it. There is no network listener,
credential discovery, authorization issuer or authority default.

Run the disposable tests from the repository root with Python 3.11+ and
SQLite 3.37+.

    python -B -m unittest discover -s tests -p test_broker_boundary.py

## Contract for an isolated service

- A trusted operator must independently verify the release, both App and
  provider pins, repository name and numeric ID, reservation and fence before
  constructing Binding. The registry digest and original report must match
  the exact protected checkout. These values cannot come from the frame.
- Use one fixed, private, persistent database for the experiment. initialize
  is for new disposable stores only. Losing, restoring, replacing, or creating
  another store can rearm consumption. Stop on any such uncertainty. SQLite
  locking serializes cooperating processes on one intact local filesystem.
  A hostile filesystem, multiple hosts and administrative rollback are outside
  this guarantee. Protect the store and its parent independently of the caller.
- The service must authenticate both ends of the channel before dispatch.
  Construct Boundary per channel, binding authority to that authenticated
  session. No caller-provided Python objects, transport metadata or booleans
  may serve as authority. The frame contains only canonical ASCII JSON of
  the existing BrokerRequest, sorted keys and compact separators. The peer
  cannot choose paths, permissions, signer, policy, claims or callbacks.
- Supply a trusted rollback-resistant UTC seconds clock and a time-bounded
  independent authority. It must validate peer identity, service, caller
  release, signed-off operation, reservation, actual exclusive fence,
  reconciliation and phase for the exact request before and after commit.
  Both decisions must match. A process-local clock sample alone does not
  establish clock health. The authority must enforce revocation, continuity
  and a distinct expiring verification approval after submission.
- The broker keeps one immutable spend per role for this operation and
  rejects nonce reuse. Read requires a reserved operation. Write additionally
  requires independent confirmation of the read nonce and completed first
  preflight. Verify requires the write nonce, native entry and verified
  cleanup. The predecessor nonce is correlation only. A database row alone
  cannot establish success. Read and write remain bounded by the original
  permit. Read-only follow-up may occur later under a fresh authority window.
- Only the existing broker may issue a scoped reply. A spend commits before
  the exchange starts. On failure stop, never retry automatically, and
  independently reconcile before any other role. In particular a failed
  commit may have an unknown outcome and a reply may be lost after issuance.
  Do not infer no issuance from a missing local record. Return only the
  validated reply to its authenticated client. Redact transport errors and
  never log request bodies, responses or credential material.

The transport, authority, isolated execution, controlled storage, authenticated
release and real cleanup are still separate qualification requirements. No
live endpoint or identity is qualified here. One spend limits issuance, not
the number of mutations possible with a delivered bearer. Existing external
writer fencing and the single-use admission permit remain mandatory.
