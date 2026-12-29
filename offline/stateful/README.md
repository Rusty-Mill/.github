# B4 stateful synthetic readback

Run the 107 offline tests from the repository root with Python 3.11+ and SQLite 3.37+.

    python -B -m unittest discover -s tests -p test_offline_stateful.py

These tests use disposable local files and the existing [R8 ledger](../receipts/README.md)
and [B4 workflows](../containment/README.md). Only package imports differ from the
reviewed Python sources in Hive-D4-B4-stateful-readback.zip
(SHA-256 19231cf68d7f3d00ee7ffb29230b7bb478e8dc200e1972001bf6af14dfa2acd8).
Keep the simulator off operational hosts. It has no provider or admission interface.

## Execution

Initialize two R8 files and a third distinct synthetic provider file. The
tests show setup. Preload trusted Request approvals before execution.
Cycle one consumes R8 reservation before the fixed action plan. Each provider
step stores a completion event and resource mutation together in SQLite.
LOST_BEFORE and LOST_AFTER both return uncertain transport, with different
provider state. DEFERRED acknowledges the current step without applying it
and ends the plan. INTERRUPT raises after durable completion. There is no
automatic replay, completion scheduling or restoration. Reopen with the
same files and fresh explicit approval for a higher readback-only cycle.

Independent simulation fields model protected tasks, pending deployments,
alternate paths and inventory. Seed settings represent trusted external
state. Network writer fencing is a symbolic step with no independent field
in R8. Real task behavior and network coverage cannot be inferred. A key
change never modifies bearer inventory.

## Samples and results

The fixture clock uses integer ticks. Start must equal the approved request
tick. Provider readback can occur later. Each Sample carries a separate
timestamp and binding. Both synthetic reports must describe that read tick,
agree completely and match simulated resource state. No timestamp rounding
or freshness window permits earlier samples to be relabeled as fresh.
Unexpected time, missing evidence, invalid binding, conflicts or partial
reports produce empty fields for R8 and an unknown current result. Complete
adverse evidence can invalidate a receipt. A quality label describes the
reports only. Received samples do not prove journal acceptance. Recheck
ledger.status using the requested cycle and explicit State.CONFIRMED.
R8's subsequent 30-tick limit remains in force. Only advance supplied
clock values. Any unexpected exception requires discarding the handle and
independent recovery review.

Both sources are simulated from one provider store. Stored proofs are
synthetic registry entries, not a journal of accepted outcomes. No atomic
commit across provider, proofs and ledger is assumed. Proof staging may
precede a failed ledger operation. Single trusted writer scheduling must
span preflight through observation. The simulator reads the pinned R8
operation and cycle tables under its existing lock for higher-cycle
preflight. Simulated state and timestamps, transport, approvals, resource
identity and SQLite durability do not qualify any production boundary.
