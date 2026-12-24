# CI enrollment maintenance

This standalone command is dormant. No workflow, timer, secret, App grant or
dispatcher change accompanies it. A future authorized scheduler can run a
single instance from a trusted checkout of the protected host default branch
with Python 3 and GitHub CLI. Never execute a proposal's checkout with credentials.

* For read-only detection run `python3 scripts/enrollment_refresh.py`.
  Exit zero means current. For drift the JSON maps each affected repository
  to its previous blob, live blob and immutable source commit, then exits
  nonzero. Treat missing evidence as a failure.
* For automated proposal generation use `python3 scripts/enrollment_refresh.py --propose`
  only after separate activation approval. It creates a single draft with all
  changed pins and immutable links. Existing enrollment PRs suppress creation.
  Close or supersede stale drafts through independent review. Never auto-merge.
* Immediately before merge run
  `python3 scripts/enrollment_refresh.py --verify-pr NUMBER REVIEWED_HEAD_SHA`
  from the trusted checker. This re-derives both files, checks the live workflow
  blobs twice, and requires a single commit on the current host base.
  Ordinary target commits that leave the workflow unchanged are allowed.
  Review the linked workflow delta, modes, exact tree, applicable holds,
  approvals and CI separately. Only use the protected merge path bound to
  the same head. This check does not enforce branch protection or grant approval.
* After merge and before operational use run
  `python3 scripts/enrollment_refresh.py --verify-base MERGED_SHA`.
  A cross-repository race is still possible. Stop on drift, including at
  cutover. Existing admission checks remain mandatory.

Use a Linux runner with a clean environment. Supply ENROLL_READ with metadata
and contents read access for the host and targets, target Actions read and
host PR read. Only the proposal invocation needs ENROLL_HOST_WRITE, a separate
short-lived host-only App token with contents and pull requests write, no
workflows permission or protection bypass. Restrict its writes to proposal
branches through repository policy before activation. The calling supervisor
owns token issuance, cleanup verification and exclusive scheduling. It must
stop on failures and require inspection before another attempt. Do not use
observer credentials or provide a write token to verification jobs.

A timeout can leave Git objects, a branch or a draft. Check the logged head
and deterministic branch, existing PRs and current protected base before
recovery. The command never rewrites or deletes refs. No automatic retry.
Changed identity, protected branch status, workflow status, ambiguous links,
unsupported multiple checks or incomplete lists require manual review.
