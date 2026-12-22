# Reporting-only admission

Event observation and scheduled scans stay in observe mode. The manual workflow
only offers installation verification and preflight. None of these paths can
submit a PR. All three request a token limited to one target with read access.
Both scan workflows explicitly verify token cleanup. This revision no longer
passes the old standing grant to any job.

## Controls

Keep `DOTTIUS_APP_QUEUE=observe`, `DOTTIUS_ORG_QUEUE_ENABLED=false` and the
protected observation revision and bot pins aligned. Do not switch the shared
queue variable to enqueue. Doing so would skip observation and strand claims.
Reporting uses two independent, nonsecret repository variables.

| Variable | Meaning |
| --- | --- |
| `DOTTIUS_ADMISSION_MODE` | Only the exact value `report` requests a report. Unset, off, enqueue and unknown values cannot request one. |
| `DOTTIUS_ADMISSION_TARGET` | One exact `hostSHA:repositoryID:PR:headSHA` tuple. Both SHAs are full lowercase Git object IDs. No patterns, lists or all-repository default. |

Missing or stale settings leave normal observation running. The host SHA must
match the scheduled or event run, and the numeric repository ID must match
the enrolled target. The target comes from trusted configuration, never PR
text or a dispatch payload. The observation policy does not confer write
authority. A new head needs a new target.

When selected, the scanner evaluates the exact PR twice using the existing
read-only preflight. A fresh hold, incomplete evidence, changed receipt or
queue history prevents an eligible report. The scanner emits one bounded
marker with repository ID, PR, SHA and verdict. An absent head, a draft or a
blocked PR cannot reserve a key. Existing event error semantics still apply.
A failed scan or failed token cleanup cannot produce an accepted report.

## Collect on one trusted machine

This PR installs no service. A trusted operator runs the collector separately
from either Actions runner. Use the same dedicated account, home directory
and persistent local filesystem for every import. Use a reviewed checkout of
the current protected host revision and an authenticated GitHub CLI with
read access to host metadata, contents, Actions and job logs. No target token,
App key, webhook access or access to the receiver database is needed.

After separate authorization, initialize once and collect by GitHub Actions
run ID. Supply the same exact target for both runs. Do not run these commands
against the live webhook inbox.

```sh
python3 -m scripts.dottius_admission init
python3 -m scripts.dottius_admission collect "$EVENT_RUN_ID" "$TARGET"
python3 -m scripts.dottius_admission collect "$SCHEDULE_RUN_ID" "$TARGET"
```

The collector makes GET requests only. Before recording evidence, it verifies
the branch name and protection and compares local queue/repositories.json
byte for byte with the file at that tip. It rechecks branch protection and
the tip before finalizing a reservation. The operator remains responsible
for running the reviewed collector code. The collector also checks
host identity, workflow path and ID, trigger, successful first attempt, matching
target job, scan and cleanup. Event runs also require the pinned sender and
triggering bot and a matching repository and generation in the run name.
Only a single matching marker is accepted. Collect before GitHub log retention
expires. Missing evidence must be investigated. Never infer a report from a
successful workflow alone. Job logs are observations, never authorization.

The ledger is `~/.local/share/dottius-admission/reports.db` (0700 directory,
0600 file). It is separate from delivery and dispatch state. No per-runner
SQLite copies, cache restores or artifact merges are used for coordination.
Collection is explicit. Runs that are never collected have no ledger row.

- Each run and target gets an immutable report. A conflicting replay fails.
- One immediate SQLite transaction records the report and reserves the first
  eligible (repository ID, PR, head SHA) key across triggers. The key survives
  restarts and host revision changes. Blocked, absent and incomplete evidence
  remains visible without consuming that key.
- After commit the collector rechecks the GitHub run and protected tip. A
  conditional transition from reserved to reported returns `would_enqueue`
  once. A later eligible import returns `duplicate`. This describes historical
  eligibility at scan time. No entry ID is fabricated.
- A crash or uncertain final check leaves the key reserved. A competing import
  returns `reconcile` and exits unsuccessfully. Do not expire or automatically
  retry a reservation. A crash after commit may lose console output. Inspect
  the durable record before considering any recovery.

For inspection use a read-only connection on the collector host.

```sh
sqlite3 -readonly "$HOME/.local/share/dottius-admission/reports.db" \
  'SELECT repo_id,pr,head,run_id,state FROM reservations ORDER BY run_id;'
```

Stop reporting by unsetting the report mode and ceasing collection. Preserve
the ledger and account for in-flight reports. On storage loss, stop collection
and restore a verified SQLite online backup, then reconcile against retained
run evidence. Never initialize an empty replacement to bypass an unresolved
reservation. Changing reporting settings must not stop the receiver or
release an observation claim.

## Before any future writer

No configuration value activates a writer. A separate reviewed change must
provide an independently authorized writer with least privilege, coordinate
competing writers, check live eligibility again immediately before mutation,
bind the expected head, persist the actual native receipt and merge-group
outcome, and stop on uncertain outcomes. Never promote historical reports to
live queue work. Preserve prior queue activity checks and require native CI.
Coordinate any host revision cutover with a paused dispatcher and aligned
pins. Review policy, enrollment, canary scope and rollback separately.
