# B4 offline containment orchestration

From the repository root with Python 3.11+ and SQLite 3.37+ run

    python3 -B -m unittest discover -s tests -p test_offline_containment.py

The existing offline suite discovers 61 cases. This integrates the reviewed
synthetic prototype from Hive-D4-B4-offline-workflows.zip (SHA-256
5087801bb0bb633211501f4cf39d797c3c6e1392615b7bafd4ddfa95497a4f3b).
The source and tests only change imports to use repository packages.
See [R8 receipt semantics](../receipts/README.md).

Only synthetic fixtures are accepted. Tests use new temporary databases.
No provider SDK, live control, network calls, credentials or admission path
are included. Keep this code off operational hosts.

## Execution boundary

One Request selects one incident, domain and outcome. Version 1 plans are
fixed in source. Run independently for service shutdown, network quarantine,
key disablement and bearer inventory. Never infer one from another.
The service plan fences writers and scaling before requesting zero desired
tasks and task shutdown. The independent network plan targets the two
symbolic subnet slots with a fixed deny-only association. The key plan is
a symbolic disable request. Bearer reconciliation only reads an inventory.

SyntheticAuthority preloads independently supplied decisions and readback
fixtures. Its clock is an integer logical tick. Decisions bind an exact request
to a tick. A provider ACK says only that a step was requested. A lost reply
interrupts remaining steps for that plan. Independent readback may still be
available. Missing or malformed evidence yields an incomplete receipt. Valid
negative observations follow R8 classification. Inspect delivery, observed and
state separately. Only explicit State.CONFIRMED on the requested current
cycle is positive evidence at the sample tick. Recheck ledger.status with
the explicit cycle for any subsequent use. Results never authorize action.

R8 reserve consumes the one action opportunity before step one. A duplicate
reservation cannot resend the action. The immutable operation binding survives
interruption. Higher independently approved cycles are readback only. A crash
after reservation leaves the action uncertain even when no receipt exists.
An operator must reconcile with fresh observations under a higher cycle.
Supply the next accepted sequence independently of the cycle. A marker without
an accepted observation consumes a cycle but no sequence. Discard the handle
on recovery-required results or unexpected exceptions. Never restore or reset
a ledger to replay an action.

## Review limits

The trace and transport ACKs are volatile. The receipt ledger persists the
operation, cycles and accepted evidence. The fixture assumes trusted
single-writer scheduling, one fixed trusted authority with complete historical
evidence across reopen, and authentic prebound readbacks. Neither the local
registry nor the synthetic action trace proves actual provider state. Timeouts
are deterministic injected exceptions. Real transport deadlines, independent
authorization and writer exclusion, provider resource identity, network reach,
service behavior and recovery controls remain unqualified. No production
workflow or policy activation is represented here.
