# Historical custody receipts for disposable fixtures

Use receipt.initialize on a fresh anchor scope. No migration. Fix the domain,
generation and exclusive stable paths externally. Assume the accepted cooperative
local writer, trusted code, SQLite schema, logical time and complete event stream.
Use only public synthetic #54 arguments. No input filter can identify every secret.
Never pass operational data, credentials, signing material or provider traffic.

## Protocol

Use receipt.evaluate(scope, operation, revision, **inputs) for every review clock.
The operation is a positive signed 64-bit integer unique within this generation
and domain. The revision is the exact positive predecessor N. Do not interleave
raw anchor operations with review. Record synthetic events and replacements via
the accepted anchor between completed reviews only.

The existing checkpoint, journal and witness each contain a STRICT decisions
table. The primary key slot is N. The unique operation and intent are mandatory.
A null completion means pending. Commit each phase in retained, journal, witness
order. Locks cover each phase separately. A durable pending intent blocks a
second cooperative reviewer across the unlocked intervals.

1. Check the complete inventory. Encode and decode the intent before persisting
   all three copies. No evaluation happens before the last intent commit.
2. Run the accepted composition once. Its normal review clock at N+1 consumes
   the slot even for refusal. The clock alone can never stand in for completion.
3. Match the exact predecessor and sole expected successor. Fill the pending
   operation once, verify all staged records by reconstruction, then commit.
   A lost response after all commits leaves one readable historical result.

Stop on **every** exception. No automatic repair, mutation replay or retry.
A crash before the first commit may leave no evidence of the attempt. A missing
operation is unknown. Split commits, absent stores and pending records prevent
a verified inventory. No cross-store atomicity or automatic recovery is claimed.

## Wire contract and verification

Both blobs use sorted compact ASCII JSON with escaped non-ASCII characters.
Tuples become ordered arrays, dataclasses become field maps and bytes become
lowercase hex in schema-defined positions. The decoder restores the accepted
public types. Unsupported representations can halt before evaluation.

- custody-intent-v1 fixes the operation, #54 evaluator commit, predecessor
  checkpoint (domain, generation, revision, ordered prefix digest), successor
  number, complete plan including release, manifest and policy, and inputs.
  These include review tick, evidence, launcher, service, before, after,
  statements, proofs and bindings. The complete synthetic evidence is inline.
- custody-result-v1 fixes the operation, SHA-256 and byte length of that intent,
  successor checkpoint, decision name and outcome category. Reasons classify
  the accepted result. They cannot identify a narrower cause than #54 exposes.

Run receipt_reader.inspect(scope) in a fresh process with read-only file access.
It returns a tuple of Historical records in clock order or raises on inconsistency.
Each record carries operation, successor revision, result and reason. No record
grants current eligibility. A later retirement never upgrades or erases history.
The reader checks coverage of every clock, compares all copies and reconstructs
the outcome and framed boundary digests without importing the writer or
composition. It shares the accepted history, manifest and provenance policies.
The writer also invokes the reader before publishing. Independent technical
review and a separate trusted retention boundary remain necessary.

Run `python3 -B -m unittest discover -s tests -p 'test_offline_custody*.py'`.
The golden pair in test_offline_custody_receipt.py pins the intent and completion
for Host v1, generation 17, operation 1 at revision 1, tick 16 before exposure.
The tests include first-commit failure, nine interruptions after commits,
a lost reply, an incorrect producer result and a new process reading unchanged files.

The simulation cannot detect coordinated deletion or rewriting of all trusted
state, guarantee input authenticity, establish a trustworthy clock after reboot,
or bind a GitHub queue entry to final group membership. It assumes small fixtures
and rechecks full prefixes. It is unsuitable for a live service. Keep both
custody exceptions deferred and admission disabled.
