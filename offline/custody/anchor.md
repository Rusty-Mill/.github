# Retained history checkpoint exercise

This experiment changes one assumption of [the local journal](history.md).
Restoring both local files no longer restores the authority used to review
them. The harness places the checkpoint in a separate directory outside
the local restore set. The same operator still controls all three files.

## What is trusted

The harness fixes the two stable paths, domain and positive generation
before any inputs arrive. Use an exclusive, fresh pair of directories.
Never recycle a generation, enroll an existing history or allow a candidate
to select a scope. Assume a complete ordered writer, honest logical clock,
trusted code, schema and filesystem, and retention of the current checkpoint.
Generation labels are public fixture identifiers. They cannot establish
identity. Identical histories in a given scope are indistinguishable.

Use only the anchor entry points for this exercise. Calling the older
standalone simulator directly bypasses this additional check. There is
no migration, automatic bootstrap on missing data or operational caller.

## Commitment and recovery

1. Lock the checkpoint, then the local journal and witness. Require exact
   agreement on the complete ordered history, including every event,
   actor and time. Matching just the last row can hide a lost retirement.
2. Check the expected revision and apply the accepted replay rules.
   Stage the next receipt and both rows. Recheck all three and evaluate
   under lock using the existing manifest comparison.
3. Commit the checkpoint first, then each local copy. Release a result
   only after all three commits. A competing writer must obtain every
   lock and satisfy the same comparisons. There is no atomic commit
   across stores.
4. Any exception means stop and reconcile externally. A split leaves
   disagreement and blocks subsequent evaluation. An interruption after
   the last commit can lose the reply while preserving the advance.
   Inspect before reconciliation. Never replay a rejected request or
   infer success, disposal or permission from a committed row.

## Qualification boundary

Run `python3 -B -m unittest discover -s tests -p 'test_offline_custody_anchor.py'`.
Tests restore both local stores, restore the checkpoint alone, substitute
a prefix at equal revision, interrupt commits and exercise both domains.
A control deliberately restores all three files with an old clock and
reproduces the obsolete review. A separately administered monotonic
authority, authenticated completeness, trustworthy time, provider recovery
and production fencing remain open. The experiment models a retention
boundary only. It does not implement the separate provenance proposal,
approve a custody exception or change observation or admission.
