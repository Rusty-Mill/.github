# Organization queue: source-only preparation

This is one manual dispatch workflow hosted by Rusty-Mill/.github. It never checks out target PR code. It is not an unattended controller, queue watcher replacement, or deployment. The prior Rusty Mill pilot (#2464, #2467, #2466) remains unchanged.

## Activation (separate owner authorization)

The host currently uses default branch `add-profile-readme`, not main. Before enabling anything:

1. Protect the host default branch and review all source changes independently; ensure no untrusted actor can change the workflow, scripts or registry. Configure the named `dottius-organization-queue` environment to permit only the protected default branch and require human owner approval, with no self-approval or bypass.
2. Configure the existing App key **only** as the environment secret `DOTTIUS_QUEUE_PILOT_PRIVATE_KEY` in the new host. Do not create a same-name repository or organization secret. Do not copy secrets into PRs or logs. Leave the existing pilot's settings untouched.
3. Confirm the existing installation (187201990) and App (5980572, dottius-queue-pilot) already authorize the selected target. The token requests the pilot's permissions plus read-only Checks and Actions for cross-repository CI receipt verification. If either read permission is missing, stop for owner approval; do not change installation permissions as part of this PR. No App or key settings are changed by source.
4. Confirm each repository profile and effective branch policies, including legacy branch protection if applicable, under existing governance. The source registry contains the previously proven rusty_mill ruleset as a starting profile; it is not a claim that any central-hosted live dispatch has succeeded.
5. Only after source integration, configuration verification and separate activation authorization, set the host repository variable `DOTTIUS_ORG_QUEUE_ENABLED=true`. Missing/false remains disabled.

## Enrollment

The tool works for enrolled, non-archived repositories owned by the Rusty-Mill organization. Each profile pins immutable repository ID, expected default branch, active default-branch queue ruleset ID and exact required check contexts with trusted GitHub App integration IDs. Profile enrollment is a source PR, not a grant. Check the repo's complete existing policies, independent review, owners, dependencies and holds; do not weaken them. The script tests both the pinned ruleset and the effective branch rules including organization-level rules. Additional or unknown check requirements, unregistered targets, fork heads, status-only checks, unsupported queue methods and incomplete evidence fail closed; do not waive them. Legacy branch protections are not independently queried by this source; repositories with such additional requirements must be assessed before enrollment, and the native queue continues to enforce them.

Initial inventory from the connected GitHub account (not installation eligibility): rusty_mill (starting profile); rusty-remind-me, rusty_attest, rusty_jev, rusty_nexus, rusty_owl, rusty_knowledge, rusty_foundation_akb, Atlas_Engineering_Standards_Library, .github (not enrolled). Future repositories can be enrolled without changes to workflow logic. The central host is intentionally not enrolled for self-enqueue.

### Trusted CI for each required check

Enroll the numeric Actions workflow ID, workflow path and reviewed Git blob SHA of the YAML file alongside each context and provider. For rusty_mill the starting definition comes from [this CI revision](https://github.com/Rusty-Mill/rusty_mill/blob/aa96873f8d6f01b722bc487cefb98faf351132a8/.github/workflows/ci.yml). Review the pin independently before activation.

The gate follows the canonical check details link to a job in the current run attempt, verifies its check-run URL and suite, and requires a successful pull_request run for this repository, PR, target branch and head. It reads file metadata at the head, recorded base and current base and requires the enrolled blob at each. A changed CI file, missing PR association, ambiguous evidence or job outside the first 1,000 records blocks admission. Review policy updates separately when CI changes. Use the repository's existing protected process for CI-changing PRs.

These checks cover the top-level workflow file only. They do not attest to every script, action, dependency or checkout used by its jobs. No target content is executed. Keep independent review and native merge-group CI in place.

## Operator procedure

- verify_installation: select enrolled target; leave all PR/review/authorization inputs blank and confirmation off. No PR access or enqueue.
- preflight (default): select target, PR and full exact reviewed head. Checks machine-observable eligibility without mutation.
- enqueue: provide the exact PR/head, references to independent review and owner authorization, and confirm review findings, current holds, dependencies and authorization are clear. Protected environment approver must inspect these references and confirm freshness and scope immediately before approving the job. These inputs are **human attestations**, not authenticated automated review/Board evidence; a reference string alone does not constitute evidence. The job also refuses native review changes requested or required. Never use this route for unattended automation.
- PR state, trusted required checks and queue state are re-read in the write job. GitHub atomically enforces expectedHeadOid at submission. No claim is made that external review revocation or Board holds are atomically bound to the native mutation; operator authorization is mandatory.
- The receipt records target, head, App, installation, hashes of operator-provided references and native entry ID. Review and preserve the protected merge-group run separately. The authoritative entry-to-group linkage remains unknown; no controller admission claim follows from this receipt.
- Ambiguous acknowledgements stop; reconcile native queue and audit logs before any separately approved new attempt. Never retry a failed call blindly.

## Validation

Run `python3 -m unittest discover -s tests -v`. The separate offline test workflow has no key, no access to the App environment and no enqueue path. Tests use synthetic API responses and do not contact GitHub. Hosted dispatch, secret scope and installation authorization on the new host remain unverified. Existing live pilot validation need not be repeated merely to confirm the old route. A separately authorized read-only check on the new host may be needed to validate the changed credential context.
