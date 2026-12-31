# Offline custody composition

This exercise asks whether each synthetic observation covers the same
retained history used for review. It keeps the separate [checkpoint](anchor.md)
and [provenance](provenance-fixtures.md) entry points available unchanged
to their existing callers. Use composition.assess for the combined exercise.

## Revision and observation contract

- The harness fixes a domain, generation and store paths. Read the verified
  checkpoint before assembling observations. It identifies revision N and
  a digest of the ordered list of every retained receipt through N. Prior
  versions, actor labels, observations and earlier review clocks all matter.
- Supply one simulated binding per boundary in launcher, service order.
  Each covers the same checkpoint, logical review time, intended clock
  revision N+1, ordered control and audit reports, both state labels and
  that boundary's reading, statement and complete verification records.
  Length framing separates byte fields. Reordering reports requires a new
  binding even if the underlying evidence set is identical.
- The fixture producer uses fixture_binding to prepare inputs.
  The evaluator recomputes the expected bytes from the
  locked prefix and supplied observations using that same implementation.
  These bytes are reproducible by anyone. The exercise assumes trusted
  delivery of both boundary records and models no real authentication.
- The checkpoint writer requires revision N under all three locks and
  stages exactly one clock advance. It derives the plan, prior plans,
  trace and watermark from replay. The added internal check can only
  narrow the existing result to a stop. A favorable outcome requires
  agreement with the provenance evaluator and both exact bindings.
  A deferred review stays deferred only if provenance also defers.
  A stop or retirement stands without consulting the bindings.

## Interruption and limits

A normal refusal consumes the clock revision too. A stale revision,
lock error or inconsistent store raises and produces no review. Stop and
reconcile on any exception. A pre-commit interruption can leave the old
revision intact. A split commit blocks reopening. Lost replies after all
commits leave the revision consumed. Never infer an outcome or retry
blindly. The history records a clock advance, not an audit copy of the
proofs or decision. Reopen and obtain fresh bound evidence for a new review.

Run `python3 -B -m unittest discover -s tests -p 'test_offline_custody*.py'`.
The tests cover both domains, both versions and both review phases.
Identical trusted inputs after coordinated total rollback remain
indistinguishable. Trusted time, complete reporting, actual independent
retention, authentic provenance and queue attribution remain unqualified.
No custody exception, signing, provisioning or admission is authorized.
