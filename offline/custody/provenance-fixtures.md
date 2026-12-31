# Synthetic provenance exercise

This implements the four examples in the [offline contract](provenance.md).
All labels and expected verification results can be fabricated by anyone.
Nothing here verifies signatures, authenticates a sender or issues a release.

## Inputs and trust

Use the same plan, prior, history, evidence, logical time and manifest readings
as the [comparison](manifest.md). Supply the following separately.

- The two current-state observations bracket the review. They must match
  the independently selected active fixture revision. The caller remains
  responsible for selecting the actual current plan and supplying complete
  history and trustworthy time. The fixed state labels cannot detect replay
  of all matching old inputs. No durable history adapter is included.
- Each boundary submits its own exact statement bytes and receives its own
  public verification records from simulated trusted channels. Supply tuples
  in launcher then service order. Never let the candidate provide the
  verifier's records or select the trusted inventory. This is a caller
  assumption. Both paths share one implementation.
- The inventory restates public scope, roles, identifiers and windows in
  separate tables. Its restricted encoder accepts only expected fixture
  values. Compare candidate bytes directly without interpreting arbitrary
  JSON. The separate publication and observation records model successful
  checks against those exact bytes. All expected records are public.
  Effective grants and requested roles are checked in separate fields.
  Simulated provider and registration fingerprints reuse a public label.
  No actual identity, DER, provider inventory or administrative isolation
  is established.

All issued facts and authority windows begin at the fixture start. Status
expires first at start plus ten ticks, before the inventory, statement and
authority expire at offsets 14, 15 and 16 respectively. Exact comparison
enforces those fixed windows. Observation expiry may shorten them. Preserve
the [original](README.md) retirement precedence and both boundary cutoffs.
Unknown or inconsistent verification stops review. Valid results are still
review only, including when disposal has been reported.

## Reproduction and limits

Run `python3 -B -m unittest discover -s tests -p 'test_offline_custody_provenance.py'`.
Exercise both domains and versions before and after synthetic exposure.
The common drift case changes both the producer and its digest pins. The old
comparison then accepts the altered role map and the independent inventory
rejects it. The fixture cannot detect coordinated changes to both codebases,
joint rollback, false trusted reports or withheld events.

Separate review remains required before any composition with history.
Neither custody exception is accepted. No real key, credentials, grants,
signing, provisioning, operational integration or live admission.
