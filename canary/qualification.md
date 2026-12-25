# Canary qualification contract

The launcher remains disabled. No production credentials, permissions or
report selectors are changed. This contract adds no grant creation route.

A trusted caller supplies two AppSigner descriptors from independently
authenticated configuration. Their callbacks must obtain short-lived App
JWTs from separate isolated signing providers. Never accept a user token,
a raw key, or signer configuration from a PR, report or event. Each token
request first checks the installation with that same App JWT. Installation
metadata must match the configured App, installation, organization, selected
repository policy and exact permissions. The target installation must cover
the union of READ and WRITE. Tokens are still issued separately and limited
to one repository and role. The existing host and target token validators
check actual token scope. No retries or permission escalation are provided.
This check does not prove key custody, effective GraphQL authorization or
exclusion of competing submitters. Verify these independently before use.

The current protected revision, report mode and exact report selector must
match the permit at every authority check. An eligible report must own the
original reported reservation on that revision. A duplicate or a historical
report cannot qualify. Preserve historical rows. If a head already belongs
to an older revision, select a fresh, independently reviewed head. Never
reset reservations to reuse one. A successful check still requires both
fresh preflights, native gates, original receipt and verified cleanup.

Production bootstrap, system permission checks, live activation and any
change to reporting configuration require separate authorization.

Standalone verify_merge requires the same target AppSigner descriptor as
submission. All host, target read, target write and follow-up mints use
admission.mint. It authenticates the installation and then presents that same
JWT exactly once for the scoped request. A raw callback cannot mint a token.
