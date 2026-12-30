# D4 · Can GitHub App workload federation remove persistent key custody?

**Read-only assessment, 2026-12-29. No compatible direct replacement.**
Prioritize removal of persistent private keys, starting with an offline
Host comparison. Keep both existing implementations and all holds.
Neither domain qualifies for migration, a live experiment or activation.

Scope is the [qualification contract](qualification.md), [launcher](admission.py),
[broker boundary](broker-boundary.md) and [prior App references](authority-custody.md#scope-to-verify).
This is a documentation and source comparison. No App configuration,
private material, policy, workload identity or live exchange was tested.
Historical registrations do not prove current eligibility.

## Provider constraints

GitHub's [preview and endpoint list](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/workload-federation-in-github-apps)
limits federation to private organization-owned Apps and GitHub Actions
OIDC. Hive and the AWS services cannot act directly as accepted issuers.
Taking an Actions proof out of the runner would still leave the matching
workflow with App authority. Do not forward proofs or add a workflow bridge.

The [policy model](https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/creating-a-workload-federation-policy-for-a-github-app)
accepts any matching policy. Inspect every policy and every other App
authentication method. A workflow path, branch and allowed event do not
establish the exact reviewed release or the safety of executed inputs.
A matching run can request the full installation scope. Neither its
GITHUB_TOKEN permissions nor a narrower request in reviewed code can
enforce a lower ceiling for that run.

Federation can remove routine key handling. GitHub documents a restriction
on deleting the last existing App key. The public portion retained by
GitHub cannot establish whether private copies exist elsewhere. Assess
prior issuance, surviving copies, other consumers and key creation
authority independently. See [private-key lifecycle](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/managing-private-keys-for-github-apps).
Do not infer a key exists, retire one or claim continuous non-exportability.

## Compare the two domains

| Boundary | Maximum intended installation scope | Decision |
| --- | --- | --- |
| Host Reader · .github | Contents and variables read plus implicit metadata | First offline candidate. A matching run could read the full installation. Moving trusted reads to Actions changes isolation, freshness and who can influence preflight. No live pilot. |
| Target Broker · rusty_mill | Actions, checks, contents and pull requests read plus merge queues write and implicit metadata | Block. A matching run could obtain write authority independently of the broker's single-use role reservation, including during an intended read or verify phase. |

An independent broker cannot enforce exclusivity if another principal
can mint equivalent credentials directly. Short lifetime alone cannot
limit mutation count. Preserve read, write and verify separation, durable
consumption before issuance, fresh authority checks, fencing, both live
preflights, exact expected head, native queue attribution and landing
evidence. An identity change supplies none of the missing native links.

## Contract comparison

| Existing requirement | Preview evidence and unresolved proof |
| --- | --- |
| Isolated service per domain, exact release, trusted caller | Actions becomes an authority. Require a separately accepted trust boundary, immutable workflow and dependency provenance, trigger and input controls, runner isolation, protected environment, administrator and recovery graph. Exclude untrusted code and cross-domain control. |
| Same authenticated proof for installation inspection and issuance | The preview lists token creation and App, organization, repository and user lookups. It omits the current GET by installation ID. Organization or repository lookup is a comparison candidate only. Prove equivalent response checks and acceptance of the same proof on both calls, including required client ID and audience. Never replace validation with a caller assertion. |
| Exact installation and one repository, narrow role | Verify owner, App, installation ID, active state, entire selection and exact permission map. A successful lookup for one repository cannot prove sole selection. Verify returned bearer scope independently and bound every alternate issuance path. |
| Bounded issuance and use | No evidence of equivalent proof lifetime, hard I/O limits, trusted time or one-use enforcement. Preserve the 120-second proof ceiling, five-second response and ten-second pre-issuance budgets, conservative clock rules and bearer margins in the qualification contract. |
| Revocation and containment | Preserve cleanup on every usable bearer, revocation and rejection evidence, and reconciliation of ambiguous issuance without replay. Require independent fresh readback of issuer disablement, execution stop, network isolation and outstanding bearers. Disabling a policy alone cannot prove containment. |

## Shortest follow-up, offline only

1. Reuse the existing Host contract as the oracle. Compare synthetic
   organization and repository responses against installation-by-ID
   fixtures. Require a positive control and refusal on missing fields,
   wrong client or installation, extra repository, broader permissions,
   proof substitution, replay, timing drift and uncertain cleanup.
2. Model maximum authority across all matching policies. Include changed
   workflow bytes at the same path, unexpected events, untrusted inputs,
   reusable workflow changes, additional policies and alternate keys.
   Stop if a run can exceed its intended authority or supply stale reads.
3. Keep Target deferred until enforceable exclusive issuance is evidenced.
   Reassess if provider support changes for isolated issuers, constrained
   issuance or the missing endpoint. Record independent technical review
   and Nano's separate disposition of any changed trust assumption.

A passing fixture cannot qualify a provider. Preserve the existing design
without automatic fallback. No pin sync, provisioning, key, token, grant,
workflow, canary or production change. Observation stays on and admission off.
