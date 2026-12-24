# Dottius queue observation

The event observer and scheduled sweep evaluate enrolled PRs with read-only
tokens. The schedule requests a scan every ten minutes on the protected
default branch. GitHub can delay it. No target code runs.

See [reporting-only admission](admission.md) for independent controls,
durable duplicate suppression, evidence collection and recovery. Reporting
is off by default. This revision removes both the scheduled and manual
enqueue paths and ignores the former standing grant. Keep the manual gate
off and the shared queue in observe mode. There is no activation switch for
writes. Existing native entries and older in-flight runs are independent.

The scheduled predecessor guard remains in effect. A missing, failed,
cancelled, skipped or rerun predecessor requires explicit reconciliation.
Review outstanding holds and native entries before acknowledging a specific
completed schedule ID with `DOTTIUS_RECONCILED_RUN`. Do not rerun historical
jobs to bypass this check.

## GitHub is authoritative

Before granting writes, transfer all existing holds, pending scope decisions and unresolved dependencies to the affected GitHub PRs. From cutover onward, record new restrictions in GitHub first. Anyone awaiting a scope decision must mark the PR draft or apply a hold before it becomes eligible. Keep it blocked until the decision or dependency is resolved. Mill Board and chat are informational for this policy. A restriction recorded only there cannot prevent admission. If the team cannot maintain this rule, leave the grant unset.

* **Hold** a PR by marking it draft, adding a label such as `hold`, or putting `/hold` on its own line in the description or conversation. All labels conservatively block admission. Remove the label or edit away the marker to release it.
* **Dependencies** use a line such as `Depends on #123` in the PR description or a comment. Keep it until the dependency merges, then remove it. Use a hold for any pending scope decision. External notes, linked issue relationships and unstructured prose are not evaluated. Use a label for urgent holds and check whether the PR has already entered GitHub's queue.
* Independent review requires a clean, completed full-SHA Codex summary from the pinned bot and App, or an exact-head independent member, owner or collaborator approval. A stale or adverse Codex summary, requested changes, unresolved threads or prior queue activity blocks automatic submission. Short SHA comments alone are insufficient.
* An eligible report requires two matching preflights. A future writer must bind the exact head atomically. Labels, reviews, holds and the base can change after the last read. Native merge-group CI remains mandatory. The queue entry ID proves admission only.
* Each scan supports fewer than 100 open PRs per repository and fewer than 100 reviews and 100 comments per PR. Only an explicitly empty, complete GraphQL timeline filtered to queue additions and removals permits admission. Over-limit evidence fails closed. Reconcile previous queue activity separately. Do not infer a merge from the scan result.

## Enrollment

The tool works for enrolled, non-archived repositories owned by the Rusty-Mill organization. Each profile pins immutable repository ID, expected default branch, active default-branch queue ruleset ID and exact required check contexts with trusted GitHub App integration IDs. Profile enrollment is a source PR, not a grant. Check the repo's complete existing policies, independent review, owners, dependencies and holds; do not weaken them. The script tests both the pinned ruleset and the effective branch rules including organization-level rules. Additional or unknown check requirements, unregistered targets, fork heads, status-only checks, unsupported queue methods and incomplete evidence fail closed; do not waive them. Legacy branch protections are not independently queried by this source; repositories with such additional requirements must be assessed before enrollment, and the native queue continues to enforce them.

The registry includes `rusty_mill` and `rusty-remind-me`. Installation access alone does not enroll a repository. Future repositories can be enrolled without changes to workflow logic. The central host is intentionally not enrolled for self-enqueue.

### Trusted CI for each required check

Enroll the numeric Actions workflow ID, workflow path and reviewed Git blob SHA of the YAML file alongside each context and provider. See the pinned definitions for [rusty_mill](https://github.com/Rusty-Mill/rusty_mill/blob/b01f2ebfed38c0445b687a287293a44cf85742fa/.github/workflows/ci.yml) and [rusty-remind-me](https://github.com/Rusty-Mill/rusty-remind-me/blob/5d396d391ec63a903ceb3652308e3257e7ac7b1e/.github/workflows/ci.yml). Review the pin independently before activation.

The gate follows the canonical check details link to a job in the current run attempt, verifies its check-run URL and suite, and requires a successful pull_request run for this repository, PR, target branch and head. It requires the enrolled workflow blob at the PR head, the run's recorded base, the PR's reported base and the live default-branch tip. The PR base may lag behind the branch. An older base is acceptable if the workflow is unchanged. A changed CI file, missing PR association, ambiguous evidence or job outside the first 1,000 records blocks admission. Review policy updates separately when CI changes. Use the repository's existing protected process for CI-changing PRs.

Both preflights resolve the default branch independently of the PR, then recheck its name and tip with the final queue-state query. Missing evidence or a branch change during validation stops the operation. The receipt records the observed tip as `default_branch_sha`. Preflight never reserves a place in the native queue. Native merge-group CI remains required if the base advances after the last read.

These checks cover the top-level workflow file only. They do not attest to every script, action, dependency or checkout used by its jobs. No target content is executed. Keep independent review and native merge-group CI in place.

## Validation

Run `python3 -m unittest discover -s tests -v`. The offline test workflow has no App key and cannot enqueue.

See the [offline webhook receiver and proposed integration](webhooks.md).
