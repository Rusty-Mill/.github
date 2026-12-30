# Local custody history exercise

Use one fresh private temporary directory per domain. Only disposable
fixtures are in scope. No operational caller, credentials, signing,
backups of private material, service changes or authority are involved.

## Contract

- Initialize once at the first pinned plan. The caller fixes the directory
  and domain outside the candidate. Inspect returns a snapshot for planning
  a write. Every mutation supplies its exact revision. A snapshot cannot
  authorize a review. Use the journal's assess entry point for this exercise.
- An ordered local writer records each simulated observation as it occurs,
  including uncertain observations. Preserve partial and adverse traces.
  Require complete reporting, stable paths, trusted code and schema,
  and nondecreasing logical time. If a write fails or an event is missing,
  stop the exercise and reconcile externally. Never silently drop a rejected
  event, switch directories or resume from an earlier successful result.
- Reopen both SQLite stores in read/write mode without creation, lock each
  in fixed order and compare every row before deriving plan, prior versions,
  trace and time. A busy writer, stale revision, missing store, divergent
  rows, invalid sequence or regressed time prevents a result. All errors
  propagate and require a stop. There is no fallback to the pure evaluator.
- Record the review clock even for a normal refusal. Evaluate under both
  locks and return a point-in-time result only after both commits. A split
  commit leaves unequal histories and blocks reopening. There is no
  cross-store atomicity, automatic repair or claim of exactly-once delivery.
- Loss or material expiry persists across reviews of that version.
  Only a separate explicit synthetic transition after recorded retirement
  can select the second fixture during its handling window. Preserve the
  old rows. This models testing the next plan, without demonstrating
  containment, disposal or permission to replace anything.

## Limits and reproduction

An intact current copy detects single-store rollback. Both files share
the same administrative root. Joint restoration with an old clock can
reproduce an obsolete favorable review. The regression suite demonstrates
that limit. An independently retained non-rollbackable authority, trusted
time, authenticated event sources, completeness and production recovery
remain unqualified. The fixture assumes cooperative local writers and
SQLite 3.37 or later. Keep provenance design and qualification separate.

Run `python3 -B -m unittest discover -s tests -p 'test_offline_custody*.py'`.
All judgments retain the [review](README.md) and [manifest](manifest.md)
limits. Neither domain has an accepted custody exception. Observation
continues and admission stays disabled.
