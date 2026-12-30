# B2 release and B4 independent containment plan compiler

From the repository root with Python 3.11+, SQLite 3.37+ and a trusted Node.js
runtime on PATH, run

    python3 -B -m unittest discover -s tests -p test_offline_release_controls.py

Only disposable files are supported. This package has no provider SDK,
execution route, IAM installer, credentials, signing or admission interface.
The release path uses Node built-ins without dependency installation. Service
stop and network quarantine do not invoke Node or depend on a running release
executor or each other's spend databases.

## Review surface

The R3 independent review archive supplies the two synthetic snapshots and
the actual reviewed JS builder with its existing CommonJS export. Verify the
normalized LF bytes against FIXTURES and BUILDER in boundary.py. The original
R3 correction document digest was
`d48a72c816fb0f7a2d8f85df4bc931f509d7aa0daec75e0b4db17a127c843bab`.

Use initialize on a nonexistent directory. Construct Boundary separately for
each domain and path with an independently supplied fixture Decision. Pass
raw UTF-8 JSON from a separate fixture read to prepare with the logical tick.
The decision binds an operation and incident to a prior canonical snapshot
digest, domain, path, requester, reviewer and validity interval. The tests
construct decisions locally to exercise the contract. **Never accept a
caller-created Decision as authenticated approval.** B3 independence and
trusted current-time and evidence adapters remain external prerequisites.

The exact version-one fixture shapes are in _contract. A different snapshot,
even with a matching new digest, is out of scope. This is intentionally a
closed allowlist of both R3 examples and fixed emergency inventories. Real
task lists, network associations and deployment revisions must never be
inferred from these constants. Duplicate members, extra parameters, changed
types, partial evidence, unfenced writers and stale observations are refused.

Each successful call commits one spend before releasing a plan. The spend
key is unique per domain and path for both operation and incident. If output
is lost, inspect the original file and reconcile the uncertain outcome.
Never retry an ambiguous operation or restore a database to reopen it.
Separate files leave the other emergency path available. They do not exclude
competing cloud writers. No controller consumes these plans.

## Guardrail review

controls(domain) renders **candidate fragments** against the archived
synthetic account values. Never attach these fragments to an account.

- Replace only R1 ConstrainServiceUpdates with the returned restriction and
  ConstrainStopDestination. The existing release executor and exact service
  stop controller are the only exceptions. The stop controller is denied
  other services. Keep the R3 StringEquals Exec denial and all B1 holds.
  Preserve all other R1 restrictions. The release plan is still only the
  four-field R3 update with Exec explicitly disabled.
- Each emergency operator statement selects one workflow parent ARN and
  exactly one numeric version. Require present, nonempty, exclusively matching
  qualifiers. No release workflow invocation, raw updates, policy edits,
  role assumption, role passing or restore operation belongs to the operator.
- A dedicated service controller may request desired count zero and stop
  tasks only from the reviewed service inventory in its dedicated cluster.
  This fixture requires fencing, rollback exclusion and scale-out and
  scheduled suspension evidence before planning. The proposed IAM scope
  alone cannot restrict UpdateService to zero. A separately protected,
  immutable controller and independent fencing must enforce the body.
- A separate network controller targets two pinned subnets and one deny-only
  ACL. The association identifiers must match the exact observed fixture.
  A future adapter must independently inventory current ENIs, VPC, associations,
  alternative paths and both IP families. A subnet ACL cannot establish
  isolation of same-subnet or excluded traffic.

No workflow is deployed. Effective permissions and multi-resource policy
evaluation, trusted version and role provenance, administrator separation,
provider discovery and autoscaling control, fresh readback and convergence
remain unqualified. Shared local storage, immutable fixture data, clock and
operator are trusted. A real implementation must also account for shared
identity, region and control-plane outages. An emitted plan proves no effect.
Keep key disablement, task shutdown, network isolation and outstanding bearer
reconciliation independent under the existing [receipt](../receipts/README.md)
and [recovery](../recovery/README.md) contracts.
