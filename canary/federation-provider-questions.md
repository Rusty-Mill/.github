# D4 · GitHub provider clarification draft

**Unsent.** For internal review against the [federation assessment](workload-federation-assessment.md).
Only the text between the rules is proposed for a future support request.
Sending it requires separate authority. No private identifiers, raw
responses or credentials are needed.

---

**Subject — GitHub.com App federation, complete installation scope and issuance controls**

We are evaluating a private organization-owned GitHub App restricted to
one selected repository with read-only contents and variables access
plus implicit metadata. Our existing service runs outside Actions. We
need to know which guarantees are supported today before considering a
migration. Please identify any plan, preview and API version dependencies.
For each answer, a documented guarantee, an explicit unsupported result
or confirmation that behavior is unspecified would help us decide.

1. **Issuer and authority ceiling.** The [preview](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/workload-federation-in-github-apps)
   lists Actions as the sole issuer. The [policy rules](https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/creating-a-workload-federation-policy-for-a-github-app)
   allow a matching run to request full installation permissions. Is there
   a supported mode for an isolated external service to remain the sole
   party able to obtain installation credentials without holding a long-lived
   App private key? Can GitHub enforce a maximum repository and permission
   set even when the installation expands, multiple policies match or a
   run requests less restrictive scope? Can it enforce one issuance per
   authorized operation across retries and reruns?
2. **Complete administrative inventory.** Which read-only source can
   attest the entire selected repository ID set for one installation
   independently of the workload, without issuing a broader installation
   credential? [User listings](https://docs.github.com/en/rest/apps/installations)
   reflect user visibility and [installation credentials](https://docs.github.com/en/rest/apps/apps)
   can be narrowed. How can a consumer distinguish a complete singleton
   from a filtered view when a second repository is invisible to the
   caller? Please specify principal requirements, completeness indicators,
   pagination consistency, omitted items and the behavior during updates.
3. **Changes during a read.** Does GitHub expose a non-repeating version
   tied to the authoritative selection that changes on every addition
   and removal, including A to A+B to A? Can that version be bound to
   issuance or checked atomically with a read? If an event stream is the
   supported alternative, what ordering, gap detection, retention, replay
   and completeness guarantees let a reader prove it has caught up through
   a specific decision time? [Webhook delivery](https://docs.github.com/en/webhooks/testing-and-troubleshooting-webhooks/troubleshooting-webhooks)
   can be delayed or reordered.
4. **Verification and shutdown.** The preview lists organization and
   repository lookups but omits installation-by-ID. Can the same bounded
   proof authorize an exact installation check and subsequent scoped
   issuance with guaranteed identity continuity? What invalidates that
   proof on policy changes? What separate evidence confirms that future
   issuance is blocked and outstanding installation credentials have
   been reconciled? Please distinguish existing App key registrations
   from federated authority.

Please provide references and synthetic examples where available. We
are requesting product clarification only. Please do not change settings,
access, installations or enrollments.

---

## How to evaluate a response

Start with question 1. If the trusted workflow retains independent
issuance authority, stop the direct replacement assessment even if
inventory improves. Answers to questions 2 and 3 still inform other
custody routes. Do not expand the Host role to test a provider claim.

| Evidence returned | Disposition |
| --- | --- |
| One visible repository or matching filtered lists | Insufficient. Reproduce the common omission in the [inventory fixture](../tests/test_host_scope_inventory.py). |
| Timestamp, cache validator or absence of notifications | Require proof of change history or equivalent enforced exclusion through the read. |
| A complete inventory with no binding to the decision interval | Useful for reconciliation only. Preserve the stop on uncertain scope. |
| Published enforceable controls covering all four questions | Candidate for independent source review and new offline comparison against the [Host contract](qualification.md). No live test follows. |
| Roadmap, undocumented behavior, unknown or conflicting answers | Keep the affected gate open and record the missing guarantee. |

Record product scope, documentation version, response date, available
redacted references, supported guarantees, residual assumptions, expiry
and reviewer. Reassess after changes to preview semantics. Preserve
Target isolation, existing implementations, observation and disabled
admission. This draft authorizes no migration or credential operation.
