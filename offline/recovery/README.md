# Offline B4 crash recovery and writer fencing

Use only new disposable local directories with Python 3.11+ and SQLite 3.37+.
From the repository root run

    python -B -m unittest discover -s tests -p test_offline_recovery.py

This coordinator wraps the [stateful simulator](../stateful/README.md) and
[R8 ledger](../receipts/README.md). It adds no operational adapters. A receipt
describes one synthetic outcome and never grants admission.

## Ownership

Call initialize once with a nonexistent directory. It creates the two R8
databases, the synthetic provider with an intent table, and a guard database.
Discard an incomplete installation. Never recreate a missing component.

Constructing Writer(directory, approvals) takes ownership, even with an empty
approval list. Supply trusted Request fixtures. Claiming commits a monotonically
increasing generation. Each inspect or run checks its generation inside a
guard BEGIN IMMEDIATE transaction held through simulator close. Another
claim during the operation receives SQLITE_BUSY. Between operations a new
claim supersedes the previous handle. No time-based lease expires mid-action.
A process exit releases the lock through SQLite and the local OS. Discard the
writer after any session exception. Never retry an action on an ambiguous exit.

## Restart procedure

1. After an interruption, stop using the old handle. Independently check the
   fixture and clock. Take a new claim with no approvals for inspection.
2. Call inspect(original_request, now=tick). This advances the durable R8
   clock and checks both histories and registered proofs. It returns historical
   progress only. None means no matching reservation. Stop and check the
   binding in that case. Do not infer a fresh operation is safe.
3. For a matching reservation, obtain a new explicit approval with the same
   domain, incident, kind and attempt, a cycle above attempted_cycle, and
   next_sequence. Use a tick at least as high as all prior inspections,
   intents and R8 clocks. An intent conservatively reserves its read tick
   even if the process dies before sampling.
4. Claim with that approval and call run(request, read_at=tick). Only cycle
   one can send actions. A higher cycle collects fresh samples. Check the
   returned current state explicitly against State.CONFIRMED. Never promote
   progress, a staged proof, delivery, or an earlier confirmation.

| Last durable boundary | What survives |
| --- | --- |
| Before R8 reservation | No action can have been sent by this run |
| Reservation before intent | Cycle one consumed, zero effects possible at this boundary |
| Intent or partial provider plan | Cycle consumed, each recorded event describes its own step |
| Staged proof or opened R8 cycle | No new sequence until a journal entry and link commit |
| Committed link before return | Sequence consumed, current status still requires fresh readback |

Storage, clock, witness or verification faults require independent recovery
review. There is no automatic repair, action replay or resumption of a partial
plan. Orphan proofs remain in the fixture and cannot establish acceptance.
The coordinator relies on the pinned simulator's post-reservation _send hook
and R8's locked history and cycle queries. Recheck those contracts on changes.

## Limits

This is cooperative serialization of callers using the same intact directory
on a local filesystem with working SQLite locks. It assumes trusted approvals,
logical time, unmodified files and no out-of-band writers during operations.
Direct simulator access bypasses the guard. The two reports still share the
provider store. The guard does not make the stores atomic or protect against
snapshot rollback, database substitution, power loss, hostile writers or
multiple hosts. Child-process exit tests exercise process loss only. Neither
production fencing nor production recovery is qualified.
