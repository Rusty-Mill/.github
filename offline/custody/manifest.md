# D4 · Offline launcher and service manifest comparison

This companion to the [custody rehearsal](README.md) tests the content
of two manifest readings behind the existing evidence claims. It adds
no production dependency. The original evaluator and callers are unchanged.

Run from the repository root with Python 3.11 or later.

    python3 -B -m unittest discover -s tests -p 'test_offline_custody*.py' -v

## Comparison contract

The caller supplies a trusted current exercise plan, prior history,
watermark and time as in #48. There are exactly two fixture versions
for each R8 domain. Version two requires the pinned first plan. The
two domains have distinct service, issuer, account, key and public
identity labels. Host has one read role. Target has separate read,
write and verify entries. Verify uses the read permission map. These
maps express requested role scope, with implicit metadata omitted.

Each boundary supplies its own labeled byte reading. Both must match
the canonical fixture independently. Agreement with one another is
insufficient. The reference includes the full plan, public App,
installation and repository IDs, version, policy, permissions, domain,
service, issuer, region, account, immutable fixture key identity,
specification, usage, origin, public identity label and release digest.
The plan carries separate handling, review, replacement, exception,
release and material deadlines. The provider-safe version is separate
from the key identity.

The fixture encodes sorted compact ASCII JSON without a trailing newline.
No candidate is parsed, normalized or executed. This deliberately rejects
alternate encodings, duplicate fields and unknown fields even when a
permissive decoder might return equivalent objects. The four SHA-256
constants pin reference bytes against accidental drift. Review any
change to the reference and those constants together.

Each reading must fall within the plan, precede or coincide with the
earliest corresponding control or audit report and remain unexpired
at review. Logical time ties are allowed. The original evidence checks
still apply. A missing or mismatched reading defers a proposed review
and stops a simulated exposure history for reconciliation. A reference
mismatch against its pin stops evaluation of an otherwise reviewable
case. The wrapper never upgrades any #48 result. Retirement still takes
precedence. No result is permission to handle material.

## Explicit limits

- The labels are synthetic. The exercise uses no real KMS ARN, public
  key, signing material or deployment manifest. The fingerprint is a
  digest of a fixture label. It does not exercise the required public
  DER identity comparison or establish format compatibility.
- Both readings are simulated in one process. Their labels cannot
  establish separate administration, authentic provenance, honest
  observation times or independent verification by deployed services.
  The reference generator and digests share one repository trust root.
- A caller that falsely declares an old plan current can replay the
  matching fixture. The exercise cannot establish the latest version,
  enforce durable retirement or authenticate its history. Loss of
  authoritative state remains a production stop.
- [The owner worksheet](../../canary/authority-custody.md) and
  [the single-owner decision](../../canary/kms-single-owner-decision.md)
  remain controlling. Neither custody exception is accepted. No service
  starts, key handling, grant, provisioning, pin update or activation.
  Observation remains separate and admission disabled.
