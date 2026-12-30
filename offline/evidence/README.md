# Independent synthetic evidence and reconciliation

Run from the repository root with Python 3.11+ and SQLite 3.37+.

    python -B -m unittest discover -s tests -p test_offline_evidence.py

Use only disposable files. This fixture takes two independent inputs instead
of deriving both reports from the simulator. It does not poll real providers.
See the [recovery contract](../recovery/README.md) for ownership, restart and
clock requirements and the [readback contract](../stateful/README.md) for the
four independent outcomes.

## Fixture contract

1. Call collection.initialize with a new directory. Discard the entire
   directory if creation fails. The new guard profile requires EvidenceWriter.
   Original fixtures continue to use the original Writer. No migrations.
2. Schedule each source separately with record_primary and record_audit.
   Each takes the directory, a Request, and keyword arguments sampled,
   delivered and fields. Supply trusted synthetic observations, never derive a
   missing source from its peer. Both clocks use integer ticks on the fixture
   timeline. A source may have no report. A second submission for the same
   full binding fails, even if the first report was incomplete.
3. Claim EvidenceWriter(directory, approvals) and run the approved request
   with read_at. Reports do not supply approval. A report binds the complete
   request including role, incident, kind, attempt, cycle, sequence, issue
   tick, version and resource. Both stores carry a fixture ID and source tag.
4. Inspect the returned state explicitly. Only State.CONFIRMED for the
   requested cycle indicates a current synthetic confirmation. Quality,
   delivery, stored reports and historical progress never grant admission.

The primary database holds JSON snapshots. The audit database assembles
field rows under a committed count. Collection reads each store separately
inside the recovery fence. Recording also takes this fence. Inputs are
preloaded for a logical tick, so their physical insertion order does not
establish post-action observation. The unchanged simulator compares complete
agreement with actual simulated state **after** the action plan. It cannot
substitute for either report.

| Input at the read tick | Result for a valid authorized cycle |
| --- | --- |
| Missing or delivered later | Unavailable for this cycle, unknown |
| Stale, partial, conflicting, or both disagree with simulated state | Unknown |
| Both sampled at the requested tick, complete, equal and matching simulated state | Existing R8 classification, including adverse invalidation |
| Missing database, broken storage or wrong origin | Exception, discard handle and review recovery |

A future sample cannot be delivered before sampling. Never wait for a late
report and relabel it. Use inspect, then fresh independent reports and a
separately approved higher read-only cycle with the correct next sequence.
A failed higher-cycle collection still consumes the durable intent. On cycle
one, collection faults precede reservation and action. A missing report is
different from a storage fault. It permits the approved plan but cannot
confirm completion. No action is automatically repeated.

## Scope

The two stores can diverge, fail or lag independently. They still share a
trusted fixture operator, local host, logical timeline and cooperative guard.
Origin labels detect accidental mix-ups and do not authenticate an external
authority. No cross-store atomicity, tamper resistance, independent live
provider, distributed fencing or production recovery is established.
