"""Scheduled, exact-head GitHub App queue admission."""
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote, urlencode

OWNER = "Rusty-Mill"
OWNER_ID = 308844696
INSTALLATION_ID = "187201990"
APP_SLUG = "dottius-queue-pilot"
CONFIG = Path(__file__).resolve().parents[1] / "queue/repositories.json"
READ_QUERY = """query($name:String!,$number:Int!) {
 repository(owner:"Rusty-Mill",name:$name) {
  defaultBranchRef { name target { oid } }
  pullRequest(number:$number) { id headRefOid state isDraft baseRefName
   queueHistory: timelineItems(first:1, itemTypes:[ADDED_TO_MERGE_QUEUE_EVENT, REMOVED_FROM_MERGE_QUEUE_EVENT]) {
    pageCount nodes { __typename } pageInfo { hasNextPage hasPreviousPage }
   }
   labels(first:1) { totalCount }
   reviewThreads(first:100) { pageInfo { hasNextPage } nodes { isResolved } }
   isMergeQueueEnabled isInMergeQueue reviewDecision autoMergeRequest { enabledAt } }
 }
}"""
ENQUEUE_QUERY = """mutation($id:ID!,$head:GitObjectID!) {
 enqueuePullRequest(input:{pullRequestId:$id,expectedHeadOid:$head,jump:false}) {
  mergeQueueEntry { id }
 }
}"""


class Refused(Exception):
    pass


class EvidenceUnavailable(Refused):
    """A scan could not collect evidence needed to evaluate a PR."""


def require_evidence(condition, message):
    if not condition:
        raise EvidenceUnavailable(message)


def require(condition, message):
    if not condition:
        raise Refused(message)


def read_inputs(env, profiles):
    name = env.get("TARGET_REPO", "")
    mode = env.get("MODE", "")
    number = env.get("PR_NUMBER", "")
    head = env.get("REVIEWED_HEAD", "")
    require(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}", name)
            and name in profiles and name.lower() != ".github", "Target not enrolled.")
    require(mode in {"verify_installation", "preflight", "enqueue"}, "Invalid mode.")
    if mode == "verify_installation":
        require(not number and not head, "Unexpected PR inputs.")
    else:
        require(re.fullmatch(r"[1-9][0-9]{0,8}", number) and re.fullmatch(r"[a-f0-9]{40}", head),
                "Expected PR number and full lower-case SHA.")
    profile = profiles[name]
    require(isinstance(profile.get("id"), int) and isinstance(profile.get("ruleset_id"), int)
            and isinstance(profile.get("default_branch"), str) and profile["default_branch"]
            and isinstance(profile.get("required_checks"), list) and profile["required_checks"],
            "Incomplete repository policy profile.")
    checks = profile["required_checks"]
    for pin in checks:
        require(type(pin.get("workflow_id")) is int and pin["workflow_id"] > 0
                and re.fullmatch(r"\.github/workflows/[A-Za-z0-9_.-]+\.ya?ml", pin.get("workflow_path", ""))
                and re.fullmatch(r"[0-9a-f]{40}", pin.get("workflow_blob", "")),
                "Missing trusted workflow identity.")
    require(len({(c["context"], c["integration_id"]) for c in checks}) == len(checks),
            "Ambiguous check policy.")
    return name, mode, number, head, profile


def api(path, *fields):
    # Never log API response bodies or subprocess stderr: both may contain untrusted data.
    result = subprocess.run(["gh", "api", path, *fields], capture_output=True, text=True, timeout=45)
    require_evidence(result.returncode == 0, "GitHub API request failed; inspect before attempting any new dispatch.")
    return json.loads(result.stdout)


def verify_scope(call, name, profile, env):
    require(env.get("INSTALLATION_ID") == INSTALLATION_ID and env.get("APP_SLUG") == APP_SLUG,
            "Unexpected App or installation identity.")
    full = f"{OWNER}/{name}"
    scope = call("/installation/repositories?per_page=2")
    repositories = scope.get("repositories", [])
    require(scope.get("total_count") == 1 and len(repositories) == 1
            and repositories[0].get("full_name") == full and repositories[0].get("id") == profile["id"],
            "Token scope is not exactly the enrolled repository.")
    repository = call(f"repos/{full}")
    require(repository.get("id") == profile["id"] and repository.get("full_name") == full
            and repository.get("owner", {}).get("id") == OWNER_ID
            and repository.get("default_branch") == profile["default_branch"]
            and repository.get("archived") is False and repository.get("disabled") is False,
            "Target identity, default branch, or availability changed.")


def verify_workflow(call, repo, pr, number, head, pin, check, tip):
    """Resolve a check back to its Actions job, current run attempt and approved file."""
    full = repo.removeprefix("repos/")
    match = re.fullmatch(r"https://github\.com/" + re.escape(full)
                         + r"/actions/runs/([1-9][0-9]*)/job/([1-9][0-9]*)(?:\?pr=[0-9]+)?",
                         check.get("details_url") or "")
    require(match, "Missing canonical Actions job link.")
    run_id, job_id = map(int, match.groups())
    run_path = f"{repo}/actions/runs/{run_id}"
    run = call(run_path)
    attempt = run.get("run_attempt")
    require(type(attempt) is int and attempt > 0, "Missing current attempt.")
    job = None
    for page in range(1, 11):
        batch = call(f"{run_path}/attempts/{attempt}/jobs?per_page=100&page={page}")
        jobs = batch.get("jobs")
        require_evidence(isinstance(jobs, list), "Missing job list.")
        job = next((item for item in jobs if item.get("id") == job_id), None)
        if job:
            break
        seen = (page - 1) * 100 + len(jobs)
        total = batch.get("total_count")
        if len(jobs) < 100 or page == 10:
            require_evidence((type(total) is int and total == seen)
                             or ("total_count" not in batch and len(jobs) < 100),
                             "Incomplete Actions job search.")
            break
    require(job, "Gate job absent from the current attempt.")
    check_id = check.get("id")
    suite = (check.get("check_suite") or {}).get("id")
    require(type(check_id) is int and check_id > 0 and type(suite) is int and suite > 0
            and job.get("check_run_url") == f"https://api.github.com/{repo}/check-runs/{check_id}"
            and job.get("id") == job_id and job.get("run_id") == run_id
            and job.get("head_sha") == head and job.get("name") == pin["context"]
            and job.get("status") == "completed" and job.get("conclusion") == "success",
            "Required check does not identify the successful job.")
    target_id = pr["base"]["repo"]["id"]
    require(run.get("id") == run_id and run.get("check_suite_id") == suite
            and run.get("workflow_id") == pin["workflow_id"] and run.get("path") == pin["workflow_path"]
            and run.get("event") == "pull_request" and run.get("head_sha") == head
            and run.get("repository", {}).get("id") == target_id
            and run.get("head_repository", {}).get("id") == target_id
            and run.get("status") == "completed" and run.get("conclusion") == "success",
            "Untrusted workflow, event or run attempt.")
    links = run.get("pull_requests") or []
    require(len(links) == 1 and links[0].get("number") == int(number)
            and links[0].get("head", {}).get("sha") == head
            and links[0].get("base", {}).get("ref") == pr["base"]["ref"],
            "Run lacks a unique link to this pull request.")
    # GitHub evaluates pull_request workflows on a synthetic merge. Require an
    # unchanged definition at the head, recorded bases and live branch tip.
    for ref in dict.fromkeys([head, links[0]["base"].get("sha"), pr["base"].get("sha"), tip]):
        require(re.fullmatch(r"[0-9a-f]{40}", ref or ""), "Missing workflow revision.")
        document = call(f"{repo}/contents/{pin['workflow_path']}?ref={ref}")
        require(document.get("type") == "file" and document.get("path") == pin["workflow_path"]
                and document.get("sha") == pin["workflow_blob"], "Workflow definition differs from enrollment.")
    latest = call(run_path)
    require(latest.get("run_attempt") == attempt and latest.get("status") == "completed"
            and latest.get("conclusion") == "success", "CI changed during verification.")


def preflight(call, name, number, head, profile):
    full = f"{OWNER}/{name}"
    repo = f"repos/{full}"
    pr = call(f"{repo}/pulls/{number}")
    require_evidence({"state", "draft", "mergeable_state", "head", "base"} <= pr.keys(),
                     "Missing PR details.")
    require(pr.get("state") == "open" and pr.get("draft") is False and pr.get("mergeable_state") == "clean"
            and pr.get("head", {}).get("sha") == head
            and (pr.get("head", {}).get("repo") or {}).get("full_name") == full
            and pr.get("base", {}).get("ref") == profile["default_branch"]
            and (pr.get("base", {}).get("repo") or {}).get("id") == profile["id"],
            "PR is not clean, same-repository, open, ready and at the reviewed head.")
    ruleset = call(f"{repo}/rulesets/{profile['ruleset_id']}")
    require(ruleset.get("enforcement") == "active" and ruleset.get("target") == "branch"
            and ruleset.get("conditions", {}).get("ref_name") == {"include": ["~DEFAULT_BRANCH"], "exclude": []},
            "Pinned default-branch ruleset changed.")
    rules = ruleset.get("rules", [])
    require(any(r.get("type") == "merge_queue" and r.get("parameters", {}).get("merge_method") == "MERGE" for r in rules),
            "Protected merge-commit queue is not configured.")
    checks = [c for r in rules if r.get("type") == "required_status_checks"
              for c in r.get("parameters", {}).get("required_status_checks", [])]
    expected = {(c["context"], c["integration_id"]) for c in profile["required_checks"]}
    observed = {(c.get("context"), c.get("integration_id")) for c in checks}
    require(len(checks) == len(expected) and observed == expected, "Required checks changed; re-enroll policy first.")
    # Compare all effective rules (including organization rules) before checking CI.
    # Refuse the page-size boundary rather than silently omitting later pages.
    branch = quote(profile["default_branch"], safe="")
    # PR base.sha may still identify an older commit after the branch advances.
    live = call(f"{repo}/branches/{branch}")
    require(isinstance(live, dict) and live.get("name") == profile["default_branch"]
            and isinstance(live.get("commit"), dict), "Missing or unexpected default branch.")
    tip = live["commit"].get("sha")
    require(isinstance(tip, str) and re.fullmatch(r"[0-9a-f]{40}", tip), "Invalid default branch SHA.")
    effective = call(f"{repo}/rules/branches/{branch}?per_page=100")
    require_evidence(isinstance(effective, list) and len(effective) < 100, "Effective branch rules incomplete.")
    require(any(r.get("ruleset_id") == profile["ruleset_id"] and r.get("type") == "merge_queue"
                and r.get("parameters", {}).get("merge_method") == "MERGE" for r in effective),
            "Pinned queue rule does not apply to the target branch.")
    effective_checks = {(c.get("context"), c.get("integration_id"))
                        for r in effective if r.get("type") == "required_status_checks"
                        for c in r.get("parameters", {}).get("required_status_checks", [])}
    require(effective_checks == expected, "Effective branch CI requirements changed.")
    for context, integration in sorted(expected):
        require(isinstance(context, str) and context and isinstance(integration, int), "Untrusted check provider.")
        query = urlencode({"check_name": context, "filter": "latest", "per_page": 2})
        result = call(f"{repo}/commits/{head}/check-runs?{query}")
        runs = result.get("check_runs")
        total = result.get("total_count")
        require_evidence(type(total) is int and total >= 0 and isinstance(runs, list)
                         and len(runs) == min(total, 2), "Incomplete required check results.")
        require(total == 1, "Required check missing or ambiguous.")
        check = runs[0]
        require(check.get("name") == context and check.get("app", {}).get("id") == integration
                and check.get("head_sha") == head and check.get("status") == "completed"
                and check.get("conclusion") == "success", "Required exact-head check not green.")
        pin = next(c for c in profile["required_checks"] if (c["context"], c["integration_id"]) == (context, integration))
        verify_workflow(call, repo, pr, number, head, pin, check, tip)
    review = github_clearance(call, repo, number, head)
    result = call("graphql", "-f", f"name={name}", "-F", f"number={number}", "-f", f"query={READ_QUERY}")
    require_evidence(not result.get("errors"), "PR queue state unavailable.")
    repository = (result.get("data") or {}).get("repository") or {}
    current = repository.get("defaultBranchRef") or {}
    require_evidence(current.get("name") and (current.get("target") or {}).get("oid")
                     and repository.get("pullRequest"), "Missing GraphQL branch or PR evidence.")
    require(current.get("name") == profile["default_branch"] and (current.get("target") or {}).get("oid") == tip,
            "Default branch changed or unavailable during verification.")
    state = repository.get("pullRequest") or {}
    require_evidence({"state", "isDraft", "headRefOid", "baseRefName", "isMergeQueueEnabled",
                      "isInMergeQueue", "autoMergeRequest", "reviewDecision", "id"} <= state.keys(),
                     "Missing PR queue state.")
    require(state.get("state") == "OPEN" and state.get("isDraft") is False and state.get("headRefOid") == head
            and state.get("baseRefName") == profile["default_branch"] and state.get("isMergeQueueEnabled") is True
            and state.get("isInMergeQueue") is False and "autoMergeRequest" in state and state["autoMergeRequest"] is None
            and "reviewDecision" in state and state["reviewDecision"] in (None, "APPROVED")
            and isinstance(state.get("id"), str) and state["id"], "PR queue state or review decision blocks admission.")
    verify_connections(state)
    return state["id"], tip, review


def verify_connections(state):
    # One observed blocker is decisive. Absence of blockers requires complete pages.
    label_info = state.get("labels")
    labels = label_info.get("totalCount") if isinstance(label_info, dict) else None
    threads = state.get("reviewThreads") or {}
    nodes = threads.get("nodes") if isinstance(threads, dict) else None
    history = state.get("queueHistory") or {}
    events = history.get("nodes") if isinstance(history, dict) else None
    if type(labels) is int and labels > 0:
        raise Refused("Labels or open review threads.")
    if isinstance(nodes, list) and any(isinstance(t, dict) and t.get("isResolved") is False for t in nodes):
        raise Refused("Labels or open review threads.")
    if isinstance(events, list) and any(isinstance(e, dict) and e.get("__typename") in
                                        ("AddedToMergeQueueEvent", "RemovedFromMergeQueueEvent")
                                        for e in events):
        raise Refused("Previous queue activity.")

    require_evidence(isinstance(history, dict), "Missing queue history.")
    page = history.get("pageInfo")
    require_evidence(type(history.get("pageCount")) is int and history["pageCount"] == 0
                     and events == [] and isinstance(page, dict)
                     and page.get("hasNextPage") is False and page.get("hasPreviousPage") is False,
                     "Incomplete queue history.")
    require_evidence(type(labels) is int and labels == 0, "Missing label count.")
    require_evidence(isinstance(threads, dict) and isinstance(threads.get("pageInfo"), dict)
                     and threads["pageInfo"].get("hasNextPage") is False
                     and isinstance(nodes, list)
                     and all(isinstance(t, dict) and t.get("isResolved") is True for t in nodes),
                     "Incomplete review threads.")


def execute(call, env, profiles):
    name, mode, number, head, profile = read_inputs(env, profiles)
    verify_scope(call, name, profile, env)
    if mode == "verify_installation":
        return {"mode": mode, "repository": f"{OWNER}/{name}", "installation": INSTALLATION_ID}
    node, tip, review = preflight(call, name, number, head, profile)
    receipt = {"mode": mode, "repository": f"{OWNER}/{name}", "pr": int(number), "head": head,
               "default_branch_sha": tip,
               "installation": INSTALLATION_ID, "app": APP_SLUG, "review": review}
    if mode == "preflight":
        return receipt
    # No retry: even a failed or missing acknowledgement may mean GitHub accepted the mutation.
    try:
        response = call("graphql", "-f", f"id={node}", "-f", f"head={head}", "-f", f"query={ENQUEUE_QUERY}")
        entry = ((response.get("data") or {}).get("enqueuePullRequest") or {}).get("mergeQueueEntry") or {}
        require(not response.get("errors") and isinstance(entry.get("id"), str) and entry["id"], "No native receipt.")
    except Exception:
        raise UnknownAdmission("Enqueue acknowledgement unknown; reconcile native queue before any new dispatch. Do not retry.") from None
    receipt["queue_entry"] = entry["id"]
    receipt["protected_merge_group"] = "UNVERIFIED"
    return receipt


class UnknownAdmission(Exception):
    """Stop this run on ambiguous mutation results."""


BLOCK = re.compile(r"(?im)(?:^\s*(?:[-*>#]\s*)*(?:/|\[)?(?:hold|blocked|depends[- ]on|dependency|dependencies|do not (?:merge|queue)|dnm|wip)\b|\[(?:hold|blocked|dnm|wip)\])")
SUMMARY = "<!-- codex-review-state:v1 "


def github_clearance(call, repo, number, head):
    issue = f"{repo}/issues/{number}"
    pr = f"{repo}/pulls/{number}"

    def records(path):
        rows = call(path + "?per_page=100")
        require_evidence(isinstance(rows, list) and len(rows) < 100, "Missing or truncated PR evidence.")
        return rows

    reviews = records(pr + "/reviews")
    require(not any(r["state"] == "CHANGES_REQUESTED" for r in reviews), "Changes requested.")
    comments = records(issue + "/comments")
    current = call(pr)
    require(current["head"]["sha"] == head and current["labels"] == [] and current["draft"] is False
            and current["mergeable_state"] == "clean", "Held, labeled or changed PR.")
    for body in [current["title"], current["body"]] + [r["body"] for r in reviews + comments]:
        require(not BLOCK.search(body or ""), "Hold or dependency on PR.")
    author = current["user"]["id"]
    summaries = []
    for c in comments:
        body = c["body"] or ""
        if (c["user"]["id"] == 199175422 and (c.get("performed_via_github_app") or {}).get("id") == 1144995
                and SUMMARY in body):
            require(body.count(SUMMARY) == 1 and author != 199175422, "Ambiguous or self review.")
            payload = body.split(SUMMARY, 1)[1].split(" -->", 1)[0]
            summary = json.loads(payload)
            code = summary["code_review"]
            require(code["commit_sha"] == head and code["status"] == "completed"
                    and code["has_any_findings"] is False and code["has_unresolved_findings"] is False,
                    "Codex review stale, incomplete or has findings.")
            security = summary["security_review"]
            if security["status"] is not None:
                require(security["commit_sha"] == head and security["status"] == "completed"
                        and security["has_any_findings"] is False and security["has_unresolved_findings"] is False,
                        "Security review not clear.")
            summaries.append(c["id"])
    require(len(summaries) <= 1, "Multiple Codex summaries.")
    if summaries:
        return {"codex_comment": summaries[0]}
    for r in reversed(reviews):
        if (r["state"] == "APPROVED" and r["commit_id"] == head and r["user"]["id"] != author
                and r["user"]["type"] == "User" and r["author_association"] in {"OWNER", "MEMBER", "COLLABORATOR"}):
            return {"approval": r["id"]}
    raise Refused("No trusted independent review on this head.")


def scheduled_mode(env):
    mode = env["QUEUE_MODE"]
    require(mode in {"observe", "enqueue"}, "Queue disabled.")
    sha = env.get("GITHUB_SHA", "")
    if (mode == "enqueue" and re.fullmatch(r"[a-f0-9]{40}", sha)
            and env.get("POLICY_GRANT") == "github-pr-v1:" + sha):
        return "enqueue"
    return "observe"


def scan(call, env, profiles):
    event_scan = env.get("GITHUB_EVENT_NAME") == "repository_dispatch"
    if event_scan:
        require(env["QUEUE_MODE"] == "observe", "Event scans are read-only.")
    mode = scheduled_mode(env)
    if mode != env["QUEUE_MODE"]:
        print("No matching GitHub policy grant. Read-only scan.", flush=True)
    name = env["TARGET_REPO"]
    execute(call, dict(env, MODE="verify_installation"), profiles)
    path = f"repos/{OWNER}/{name}/pulls?state=open&sort=created&direction=asc&per_page=100"
    candidates = call(path)
    require(isinstance(candidates, list) and len(candidates) < 100, "Incomplete PR list.")
    for pr in candidates:
        if pr["draft"] or pr["base"]["ref"] != profiles[name]["default_branch"]:
            continue
        number = str(pr["number"])
        params = dict(env, PR_NUMBER=number, REVIEWED_HEAD=pr["head"]["sha"], MODE="preflight")
        try:
            receipt = execute(call, params, profiles)
            print(json.dumps(receipt), flush=True)
            if mode == "enqueue":
                receipt = execute(call, dict(params, MODE="enqueue"), profiles)
                receipt["policy_revision"] = env["GITHUB_SHA"]
                print(json.dumps(receipt), flush=True)
        except Refused as error:
            # A successful event run releases durable work. An API failure must preserve it.
            if event_scan and isinstance(error, EvidenceUnavailable):
                raise
            print(json.dumps({"pr": int(number), "blocked": str(error)}))


def check_history(call, env):
    runs = call("repos/Rusty-Mill/.github/actions/workflows/dottius-scheduled.yml/runs?event=schedule&per_page=100")
    current = int(env["GITHUB_RUN_ID"])
    history = runs["workflow_runs"]
    number = int(env["GITHUB_RUN_NUMBER"])
    require(number > 0 and isinstance(history, list) and len(history) == min(100, runs["total_count"])
            and len({r["id"] for r in history}) == len(history)
            and len({r["run_number"] for r in history}) == len(history)
            and all(r["id"] <= current and r["run_number"] <= number for r in history)
            and any(r["id"] == current and r["run_number"] == number and r["status"] == "in_progress"
                    for r in history), "Superseded schedule or incomplete history.")
    if number > 1:
        prior = [r for r in history if r["run_number"] == number - 1]
        require(len(prior) == 1, "Missing previous schedule.")
        last = prior[0]
        # The list endpoint can report the latest rerun instead of the original result.
        attempt = last.get("run_attempt")
        original_success = type(attempt) is int and attempt == 1 and last.get("conclusion") == "success"
        require(last["status"] == "completed" and (original_success or
                str(last["id"]) == env.get("RECONCILED_RUN")),
                f"Reconcile prior schedule and acknowledge run {last['id']} before resuming.")


def manual(call, env, profiles, command):
    _, mode, _, _, _ = read_inputs(env, profiles)
    confirmed = env.get("ELIGIBILITY_CONFIRMED")
    refs = [env.get(k, "") for k in ("REVIEW_EVIDENCE", "AUTHORIZATION_EVIDENCE")]
    if mode == "enqueue":
        require(confirmed == "true" and all(0 < len(r) <= 512 and r.isprintable() and r.strip() == r for r in refs),
                "Operator confirmation and both evidence references required.")
    else:
        require(confirmed == "false" and not any(refs), "Read-only mode accepts no authorization inputs.")
    if command == "validate":
        return
    require(command == "execute", "Invalid manual command.")
    receipt = execute(call, env, profiles)
    receipt["operator_confirmation"] = confirmed == "true"
    if mode == "enqueue":
        for key, ref in zip(("review", "authorization"), refs):
            receipt[key + "_reference_sha256"] = hashlib.sha256(ref.encode()).hexdigest()
    print(json.dumps(receipt, sort_keys=True))


def main():
    try:
        profiles = json.loads(CONFIG.read_text())
        require(bool(profiles), "Empty registry.")
        for name in profiles:
            read_inputs({"TARGET_REPO": name, "MODE": "verify_installation"}, profiles)
        if sys.argv[1:] in (["validate"], ["execute"]):
            manual(api, os.environ, profiles, sys.argv[1])
        elif sys.argv[1:] == ["registry"]:
            print("targets=" + json.dumps(sorted(profiles)))
        elif sys.argv[1:] == ["history"]:
            check_history(api, os.environ)
        elif sys.argv[1:] == ["permissions"]:
            print("access=" + ("write" if scheduled_mode(os.environ) == "enqueue" else "read"))
        elif sys.argv[1:] == ["scan"]:
            scan(api, os.environ, profiles)
        else:
            raise Refused("Invalid command.")
    except (Refused, UnknownAdmission) as error:
        print(str(error), file=sys.stderr)
        return 1
    except (KeyError, AttributeError, TypeError, ValueError, OSError, subprocess.TimeoutExpired):
        print("Missing or invalid evidence. Admission stopped.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
