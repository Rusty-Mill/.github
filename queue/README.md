# Scheduled organization queue

GitHub Actions scans the enrolled repositories every ten minutes on the protected default branch. Scheduling can be delayed. No interactive account, workflow_dispatch, external dispatcher, or Actions write grant is needed. The App is the queue writer. The host token only reads the host checkout and schedule history. No target code runs.

## Manual canary

The existing `dottius-queue.yml` dispatch remains available while `DOTTIUS_ORG_QUEUE_ENABLED=true` and `DOTTIUS_APP_QUEUE` is unset. Keep environment approval enabled for the canary. Both paths use the same eligibility checks. Select one enrolled repository and run preflight with its PR number and full reviewed SHA. Leave evidence blank and confirmation off. Installation verification also leaves the PR and SHA blank.

For a separately authorized single enqueue, supply both evidence references, confirm eligibility and obtain approval in the protected environment. Preserve the receipt, reconcile the native entry and check merge-group CI. Never retry an ambiguous result.

## Standing authorization for automatic admission

The owner chose GitHub as the authority for automatic queueing on 2026-12-19. Policy `github-pr-v1` covers all eligible PRs in the registry at one reviewed host revision. The manual canary and a passing review or CI run confer no scheduled authority.

Only after owner authorization for that revision, an environment administrator sets `DOTTIUS_GITHUB_POLICY_GRANT` in the protected `dottius-organization-queue` environment to `github-pr-v1:<full lowercase host commit SHA>`. Use the merged host default-branch SHA. Keep this setting exclusively in the environment and restrict its administration to trusted operators. The workflow trusts GitHub secret administration and cannot identify who set a secret or distinguish a same-name fallback. Do not create repository or organization copies.

Every host revision needs a matching grant, including changes to enrollment or policy. Without a match the scheduler requests read permissions and performs preflight only, even in enqueue mode. No per-PR owner click is required under the grant. To revoke, disable the scheduled workflow, cancel in-flight runs, remove the grant and reconcile any queued entries. Running jobs can retain their original inputs and tokens until stopped.

## Cutover

1. Stop the previous manual pilot and any competing enqueue writers. Finish or cancel pending jobs, set the old repository variable `DOTTIUS_ORG_QUEUE_ENABLED=false` and leave it false. Review outstanding holds and dependencies in chat and Mill Board and mark affected PRs in GitHub before enabling writes.
2. Merge this change through protected review and CI. Verify the manual workflow is disabled and only the scheduled workflow can enter the environment. Keep default branch protection, the environment restriction to `add-profile-readme`, the existing environment-only App key and all target rules. Remove the required reviewer on `dottius-organization-queue` only after the legacy route is disabled. Review future host workflow changes as privileged code.
3. Set the repository variable `DOTTIUS_APP_QUEUE` to `observe` for a read-only scan, then configure the standing grant and set `enqueue` for automatic admission. Missing or other values disable scanning. Check run logs for scope, preflights, queue entry IDs and token cleanup. To pause, disable the workflow and cancel active runs. Disabling future runs does not remove queued entries.
4. Superseded runs and missing predecessors stop before token creation. Only a completed successful first attempt of the immediate predecessor allows automatic continuation. A later successful rerun, missing attempt, failure, cancellation or skip requires explicit reconciliation. Reconcile actual queue entries and pending holds before setting `DOTTIUS_RECONCILED_RUN` to the latest completed schedule ID. An acknowledgement applies only to that ID. Never rerun a historical job to force admission.

## GitHub is authoritative

Before granting writes, transfer all existing holds, pending scope decisions and unresolved dependencies to the affected GitHub PRs. From cutover onward, record new restrictions in GitHub first. Anyone awaiting a scope decision must mark the PR draft or apply a hold before it becomes eligible. Keep it blocked until the decision or dependency is resolved. Mill Board and chat are informational for this policy. A restriction recorded only there cannot prevent admission. If the team cannot maintain this rule, leave the grant unset.

* **Hold** a PR by marking it draft, adding a label such as `hold`, or putting `/hold` on its own line in the description or conversation. All labels conservatively block admission. Remove the label or edit away the marker to release it.
* **Dependencies** use a line such as `Depends on #123` in the PR description or a comment. Keep it until the dependency merges, then remove it. Use a hold for any pending scope decision. External notes, linked issue relationships and unstructured prose are not evaluated. Use a label for urgent holds and check whether the PR has already entered GitHub's queue.
* Independent review requires a clean, completed full-SHA Codex summary from the pinned bot and App, or an exact-head independent member, owner or collaborator approval. A stale or adverse Codex summary, requested changes, unresolved threads or prior queue activity blocks automatic submission. Short SHA comments alone are insufficient.
* Every candidate gets a preflight and a fresh check before submission. GitHub enforces the expected head atomically. Labels, reviews, holds and the base can change after the last read. Native merge-group CI remains mandatory. The queue entry ID proves admission only.
* Each scan supports fewer than 100 open PRs per repository and fewer than 100 reviews and 100 comments per PR. Only an explicitly empty, complete GraphQL timeline filtered to queue additions and removals permits admission. Over-limit evidence fails closed. Reconcile previous queue activity separately. Do not infer a merge from the scan result.

## Enrollment

The tool works for enrolled, non-archived repositories owned by the Rusty-Mill organization. Each profile pins immutable repository ID, expected default branch, active default-branch queue ruleset ID and exact required check contexts with trusted GitHub App integration IDs. Profile enrollment is a source PR, not a grant. Check the repo's complete existing policies, independent review, owners, dependencies and holds; do not weaken them. The script tests both the pinned ruleset and the effective branch rules including organization-level rules. Additional or unknown check requirements, unregistered targets, fork heads, status-only checks, unsupported queue methods and incomplete evidence fail closed; do not waive them. Legacy branch protections are not independently queried by this source; repositories with such additional requirements must be assessed before enrollment, and the native queue continues to enforce them.

The registry includes `rusty_mill` and `rusty-remind-me`. Installation access alone does not enroll a repository. Future repositories can be enrolled without changes to workflow logic. The central host is intentionally not enrolled for self-enqueue.

### Trusted CI for each required check

Enroll the numeric Actions workflow ID, workflow path and reviewed Git blob SHA of the YAML file alongside each context and provider. See the pinned definitions for [rusty_mill](https://github.com/Rusty-Mill/rusty_mill/blob/1c7320b3591d6926fa1258222c491cf7dce838a9/.github/workflows/ci.yml) and [rusty-remind-me](https://github.com/Rusty-Mill/rusty-remind-me/blob/c6b0d2820001b847b5e19bb829f7360c7cf6c901/.github/workflows/ci.yml). Review the pin independently before activation.

The gate follows the canonical check details link to a job in the current run attempt, verifies its check-run URL and suite, and requires a successful pull_request run for this repository, PR, target branch and head. It requires the enrolled workflow blob at the PR head, the run's recorded base, the PR's reported base and the live default-branch tip. The PR base may lag behind the branch. An older base is acceptable if the workflow is unchanged. A changed CI file, missing PR association, ambiguous evidence or job outside the first 1,000 records blocks admission. Review policy updates separately when CI changes. Use the repository's existing protected process for CI-changing PRs.

Preflight and enqueue resolve the default branch independently of the PR, then recheck its name and tip with the final queue-state query. Missing evidence or a branch change during validation stops the operation. The receipt records the observed tip as `default_branch_sha`. Only the PR head is bound atomically at enqueue. Native merge-group CI remains required if the base advances after the last read.

These checks cover the top-level workflow file only. They do not attest to every script, action, dependency or checkout used by its jobs. No target content is executed. Keep independent review and native merge-group CI in place.

## Validation

Run `python3 -m unittest discover -s tests -v`. The offline test workflow has no App key and cannot enqueue.

See the [offline webhook receiver and proposed integration](webhooks.md).
