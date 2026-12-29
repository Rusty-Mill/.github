# D4 offline containment receipts

Run from the repository root with Python 3.11+ and SQLite 3.37+.

    python3 -B -m unittest discover -s tests -p test_offline_receipts.py
    python3 -B -m offline.receipts.targeted > receipt-results.csv

The existing test job discovers 208 unit tests. The second command runs
286 overlapping controls against disposable fixtures and exits nonzero for
a mismatch. No cloud access, production database or credential is needed.
Keep this fixture outside the runtime bundle. It has no deployment entry point.

## Consumer contract

Use two distinct new SQLite files. Reserve one operation per domain, incident
and outcome. Keep key disablement, service shutdown, network quarantine and
bearer reconciliation independent. The resource identifiers are fixture data.
An identical reservation returns False. A different binding raises
ReservationConflict only after a successful transaction. A missing reservation
returns State.UNKNOWN without consulting authorization or opening a cycle.

The trusted authorize callback binds the operation, attempt, increasing cycle,
exact bytes and start time. The separate verify callback authenticates evidence
on submission and historical readback. The tests use synthetic registries.
An unauthorized request cannot supersede the current cycle. An authorized
cycle commits its marker before receipt validation. Rejection consumes that
cycle. Reconcile with fresh evidence and a higher independently authorized cycle.
The fixture requires observation at the opening tick and at most 30 integer
clock units of age through verification.

Use status with the explicit requested cycle and compare by identity with
State.CONFIRMED. Never interpret enum truthiness as success. An older cycle,
a duplicate response or a reopened handle cannot establish current confirmation.
No receipt grants permission for admission or proves another outcome.

Clock, persistence, mirror, historical verification and unexpected callback
faults require discarding the affected handle. Treat exceptions as unresolved.
After independent storage and time qualification, reopen and reconcile afresh.
Never reset a failed handle or automatically replay an operation. Both local
files share trust. They cannot establish independent durability, recover
uncommitted observations or detect a coordinated restore.

## Review evidence

The accepted R8 incident.py is byte-identical. Test and harness imports are
package-qualified for repository discovery. Test files use LF line endings.

| Artifact | SHA-256 |
| --- | --- |
| Hive-D4-R8-offline-receipts.zip | 6bd2504e55655439acc8872bb311e854d23674c6c60c3cbb4afcf12e5efd0ca9 |
| incident.py | eb593d3eeb17b273d5ff4fc45afe74ba40350a898ee294ce0ec5a2ebc9d12a00 |
| Hive-D4-r8-independent-review.zip | 616951a6b0911457085e8df0c3ccdbaf6ce58f987b1d3bf2b20ddca79efe1bff |

The separate Linux review recorded 17,950 mapped and 2,552 additional cases
with expected outcomes, including all 74 prior adverse rows. The 286 controls
here cover the isolation and commit subset. Full B4 workflow qualification,
production custody and live admission remain outside this component.
