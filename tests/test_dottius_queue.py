import copy
import io
import json
import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("queue_impl", Path(__file__).resolve().parents[1] / "scripts/dottius_queue.py")
q = importlib.util.module_from_spec(spec)
spec.loader.exec_module(q)
HEAD = "a" * 40
NAME = "example"
FULL = f"Rusty-Mill/{NAME}"
BASE = "b" * 40
TIP = "d" * 40
WORKFLOW = ".github/workflows/test.yml"
PIN = {"workflow_id": 8, "workflow_path": WORKFLOW, "workflow_blob": "c" * 40}
PROFILE = {"id": 10, "default_branch": "trunk", "ruleset_id": 20,
           "required_checks": [{"context": "ci beta", "integration_id": 30, **PIN}]}
PROFILES = {NAME: PROFILE}
RULES = [{"type": "merge_queue", "parameters": {"merge_method": "MERGE"}},
         {"type": "required_status_checks", "parameters": {"required_status_checks": PROFILE["required_checks"]}}]
ENV = {"TARGET_REPO": NAME, "MODE": "preflight", "PR_NUMBER": "42", "REVIEWED_HEAD": HEAD,
       "INSTALLATION_ID": q.INSTALLATION_ID, "APP_SLUG": q.APP_SLUG}


class Fake:
    def __init__(self):
        self.calls = []
        self.mutations = 0
        self.data = {
            "scope": {"total_count": 1, "repositories": [{"full_name": FULL, "id": 10}]},
            "repo": {"full_name": FULL, "id": 10, "owner": {"id": q.OWNER_ID},
                     "default_branch": "trunk", "archived": False, "disabled": False},
            "branch": {"name": "trunk", "commit": {"sha": TIP}},
            "comments": [],
            "reviews": [{"state": "APPROVED", "commit_id": HEAD, "id": 9, "user": {"type": "User", "id": 2},
                         "author_association": "MEMBER", "body": ""}],
            "pr": {"title": "Change", "number": 42, "body": "", "labels": [], "user": {"id": 1}, "state": "open", "draft": False, "mergeable_state": "clean",
                   "head": {"sha": HEAD, "repo": {"full_name": FULL}},
                   "base": {"sha": BASE, "ref": "trunk", "repo": {"id": 10}}},
            "rules": {"enforcement": "active", "target": "branch",
                      "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
                      "rules": copy.deepcopy(RULES)},
            "effective": [dict(r, ruleset_id=20) for r in copy.deepcopy(RULES)],
            "run": {"id": 11, "workflow_id": 8, "path": WORKFLOW, "run_attempt": 2,
                    "repository": {"id": 10}, "head_repository": {"id": 10}, "event": "pull_request",
                    "head_sha": HEAD, "check_suite_id": 13, "status": "completed", "conclusion": "success",
                    "pull_requests": [{"number": 42, "head": {"sha": HEAD}, "base": {"ref": "trunk", "sha": BASE}}]},
            "jobs": {"jobs": [{"id": 12, "run_id": 11, "name": "ci beta", "head_sha": HEAD,
                               "status": "completed", "conclusion": "success",
                               "check_run_url": f"https://api.github.com/repos/{FULL}/check-runs/14"}]},
            "file": {"type": "file", "path": WORKFLOW, "sha": PIN["workflow_blob"]},
            "check": {"total_count": 1, "check_runs": [{"name": "ci beta", "id": 14, "check_suite": {"id": 13},
                      "details_url": f"https://github.com/{FULL}/actions/runs/11/job/12", "app": {"id": 30},
                      "head_sha": HEAD, "status": "completed", "conclusion": "success"}]},
            "state": {"data": {"repository": {
                "defaultBranchRef": {"name": "trunk", "target": {"oid": TIP}},
                "pullRequest": {"id": "PR_42",
                                "queueHistory": {"pageCount": 0, "nodes": [],
                                                 "pageInfo": {"hasPreviousPage": False, "hasNextPage": False}}, "labels": {"totalCount": 0},
                                "reviewThreads": {"pageInfo": {"hasNextPage": False}, "nodes": []}, "headRefOid": HEAD,
                                "state": "OPEN", "isDraft": False, "baseRefName": "trunk", "isMergeQueueEnabled": True,
                                "isInMergeQueue": False, "reviewDecision": None, "autoMergeRequest": None}}}},
            "mutation": {"data": {"enqueuePullRequest": {"mergeQueueEntry": {"id": "ENTRY"}}}}
        }

    def __call__(self, path, *args):
        self.calls.append((path, args))
        if path == "/installation/repositories?per_page=2":
            key = "scope"
        elif path == f"repos/{FULL}":
            key = "repo"
        elif path.startswith(f"repos/{FULL}/pulls?"):
            return [self.data["pr"]]
        elif path in (f"repos/{FULL}/issues/42/comments?per_page=100", f"repos/{FULL}/pulls/42/reviews?per_page=100"):
            key = path.split("?")[0].split("/")[-1]
        elif path == f"repos/{FULL}/pulls/42":
            key = "pr"
        elif path == f"repos/{FULL}/branches/trunk":
            key = "branch"
        elif path == f"repos/{FULL}/contents/{WORKFLOW}?ref={TIP}":
            return self.data.get("tip_file", self.data["file"])
        elif path == f"repos/{FULL}/rulesets/20":
            key = "rules"
        elif path == f"repos/{FULL}/rules/branches/trunk?per_page=100":
            key = "effective"
        elif path == f"repos/{FULL}/commits/{HEAD}/check-runs?check_name=ci+beta&filter=latest&per_page=2":
            key = "check"
        elif path == f"repos/{FULL}/actions/runs/11":
            key = "run"
        elif path == f"repos/{FULL}/actions/runs/11/attempts/2/jobs?per_page=100&page=1":
            key = "jobs"
        elif path in (f"repos/{FULL}/contents/{WORKFLOW}?ref={HEAD}", f"repos/{FULL}/contents/{WORKFLOW}?ref={BASE}"):
            key = "file"
        elif path == "graphql" and any("mutation" in a for a in args):
            self.mutations += 1
            key = "mutation"
            assert f"head={HEAD}" in args and "id=PR_42" in args
        elif path == "graphql" and any(q.READ_QUERY in a for a in args):
            key = "state"
        else:
            raise AssertionError(path)
        return self.data[key]


class QueueTests(unittest.TestCase):
    def test_generalized_target(self):
        f = Fake()
        receipt = q.execute(f, ENV, PROFILES)
        self.assertEqual(receipt["head"], HEAD)
        self.assertNotIn("queue_entry", receipt)
        self.assertEqual(f.mutations, 0)

    def test_live_workflow_drift_blocks_preflight_and_report(self):
        # The PR and its CI run still report the same historical base (#545).
        f = Fake()
        f.data["tip_file"] = dict(f.data["file"], sha="e" * 40)
        with self.assertRaisesRegex(q.Refused, "Workflow definition"):
            q.execute(f, ENV, PROFILES)
        with patch("sys.stdout", new_callable=io.StringIO) as log:
            q.scan(f, self.report_env(), PROFILES)
        self.assertIn(f"dottius-report-v1 10 42 {HEAD} blocked", log.getvalue())
        self.assertEqual(f.mutations, 0)

    def test_refreshing_pin_does_not_admit_old_ci(self):
        f = Fake()
        profiles = copy.deepcopy(PROFILES)
        profiles[NAME]["required_checks"][0]["workflow_blob"] = "e" * 40
        f.data["tip_file"] = dict(f.data["file"], sha="e" * 40)
        with self.assertRaisesRegex(q.Refused, "Workflow definition"):
            q.execute(f, ENV, profiles)
        self.assertEqual(f.mutations, 0)

    def test_untrusted_live_branch(self):
        for branch in (None, {}, {"name": "other", "commit": {"sha": TIP}},
                       {"name": "trunk", "commit": None}, {"name": "trunk", "commit": {"sha": "bad"}}):
            with self.subTest(branch=branch):
                f = Fake()
                f.data["branch"] = branch
                with self.assertRaises(q.Refused):
                    q.execute(f, ENV, PROFILES)
                self.assertEqual(f.mutations, 0)

    def test_default_branch_changed_during_checks(self):
        for ref in (None, {"name": "other", "target": {"oid": TIP}},
                    {"name": "trunk", "target": None}, {"name": "trunk", "target": {"oid": BASE}}):
            with self.subTest(ref=ref):
                f = Fake()
                f.data["state"]["data"]["repository"]["defaultBranchRef"] = ref
                with self.assertRaises(q.Refused):
                    q.execute(f, ENV, PROFILES)
                self.assertEqual(f.mutations, 0)

    def test_same_name_does_not_establish_provenance(self):
        for key, changes in [
            ("run", {"workflow_id": 99}), ("run", {"path": ".github/workflows/other.yml"}),
            ("run", {"event": "push"}), ("run", {"check_suite_id": 999}),
            ("run", {"head_repository": {"id": 99}}), ("run", {"pull_requests": []}),
            ("run", {"head_sha": BASE}), ("run", {"status": "in_progress"}),
            ("jobs", {"jobs": []}), ("file", {"sha": "d" * 40}),
        ]:
            with self.subTest(changes=changes):
                f = Fake()
                f.data[key].update(changes)
                with self.assertRaises(q.Refused):
                    q.execute(f, ENV, PROFILES)
                self.assertEqual(f.mutations, 0)

    def test_stale_attempt_and_wrong_check(self):
        for kind in ("attempt", "check", "pr", "head_file", "base_file"):
            with self.subTest(kind=kind):
                f = Fake()
                if kind == "check":
                    f.data["jobs"]["jobs"][0]["check_run_url"] += "5"
                if kind == "pr":
                    f.data["run"]["pull_requests"][0]["number"] = 43

                def changing(path, *args):
                    result = f(path, *args)
                    if kind == "attempt" and path.endswith("/runs/11") and f.calls.count((path, args)) == 2:
                        return dict(result, run_attempt=3)
                    if (kind == "head_file" and path.endswith("ref=" + HEAD)
                            or kind == "base_file" and path.endswith("ref=" + BASE)):
                        return dict(result, sha="e" * 40)
                    return result

                with self.assertRaises(q.Refused):
                    q.execute(changing, ENV, PROFILES)
                self.assertEqual(f.mutations, 0)

    def test_unpinned_gate_refused_before_api(self):
        profiles = copy.deepcopy(PROFILES)
        del profiles[NAME]["required_checks"][0]["workflow_blob"]
        f = Fake()
        with self.assertRaises(q.Refused):
            q.execute(f, ENV, profiles)
        self.assertEqual(f.calls, [])

    def test_dry_run(self):
        f = Fake()
        receipt = q.execute(f, dict(ENV, MODE="preflight"), PROFILES)
        self.assertNotIn("queue_entry", receipt)
        self.assertEqual(receipt["default_branch_sha"], TIP)
        self.assertEqual(f.mutations, 0)

    def test_verify_only(self):
        f = Fake()
        env = dict(ENV, MODE="verify_installation", PR_NUMBER="", REVIEWED_HEAD="")
        self.assertEqual(q.execute(f, env, PROFILES)["mode"], "verify_installation")
        self.assertEqual(len(f.calls), 2)

    def test_invalid_inputs(self):
        for changes in ({"TARGET_REPO": "Other/example"}, {"TARGET_REPO": "missing"}, {"REVIEWED_HEAD": "bad"},
                        {"MODE": "verify_installation"}, {"MODE": "force"}, {"PR_NUMBER": "0"}):
            with self.subTest(changes=changes):
                f = Fake()
                with self.assertRaises(q.Refused):
                    q.execute(f, dict(ENV, **changes), PROFILES)
                self.assertEqual(f.calls, [])

    def test_blockers(self):
        for key, update in (("scope", {"total_count": 2}), ("repo", {"id": 9}), ("repo", {"default_branch": "main"}),
                            ("pr", {"draft": True}), ("pr", {"mergeable_state": "dirty"}),
                            ("pr", {"head": {"sha": "b"*40}}), ("rules", {"enforcement": "disabled"}),
                            ("check", {"total_count": 0})):
            with self.subTest(key=key, update=update):
                f = Fake()
                f.data[key].update(update)
                with self.assertRaises(q.Refused):
                    q.execute(f, ENV, PROFILES)
                self.assertEqual(f.mutations, 0)

    def test_effective_rules_drift(self):
        f = Fake()
        f.data["effective"].append({"type": "required_status_checks", "parameters": {
            "required_status_checks": [{"context": "extra", "integration_id": 99}]}})
        with self.assertRaises(q.Refused):
            q.execute(f, ENV, PROFILES)
        self.assertEqual(f.mutations, 0)

    def test_stale_queue_state(self):
        for change in ({"headRefOid": "b"*40}, {"isInMergeQueue": True}, {"reviewDecision": "CHANGES_REQUESTED"},
                       {"reviewDecision": "REVIEW_REQUIRED"}, {"isMergeQueueEnabled": False}):
            f = Fake()
            f.data["state"]["data"]["repository"]["pullRequest"].update(change)
            with self.assertRaises(q.Refused):
                q.execute(f, ENV, PROFILES)
            self.assertEqual(f.mutations, 0)

    def test_no_writer(self):
        f = Fake()
        with self.assertRaises(q.Refused):
            q.execute(f, dict(ENV, MODE="enqueue"), PROFILES)
        self.assertFalse(f.calls)

    def test_scheduled_failure_stops_following_run(self):
        def history(path):
            return {"total_count": 2, "workflow_runs": [{"id": 103, "run_number": 3, "status": "in_progress"},
                    {"id": 102, "run_number": 2, "status": "completed", "conclusion": "failure"}]}
        for run in ("", "101"):
            with self.assertRaises(q.Refused):
                q.check_history(history, {"GITHUB_RUN_ID": "103", "GITHUB_RUN_NUMBER": "3", "RECONCILED_RUN": run})
        q.check_history(history, {"GITHUB_RUN_ID": "103", "GITHUB_RUN_NUMBER": "3", "RECONCILED_RUN": "102"})

    def test_rerun_success_cannot_hide_unknown_first_attempt(self):
        env = {"GITHUB_RUN_ID": "103", "GITHUB_RUN_NUMBER": "3"}
        predecessor = {"id": 102, "run_number": 2, "status": "completed", "conclusion": "success"}
        rows = [predecessor, {"id": 103, "run_number": 3, "status": "in_progress"}]

        def history(path):
            return {"total_count": 2, "workflow_runs": rows}

        for attempt in (None, 2, 0, True, "1"):
            if attempt is not None:
                predecessor["run_attempt"] = attempt
            with self.subTest(attempt=attempt), self.assertRaisesRegex(q.Refused, "Reconcile"):
                q.check_history(history, env)
        predecessor["run_attempt"] = 2
        q.check_history(history, dict(env, RECONCILED_RUN="102"))
        predecessor["run_attempt"] = 1
        q.check_history(history, env)

    def test_delayed_schedule_cannot_skip_newer_failure(self):
        rows = [{"id": 101, "run_number": 1, "status": "completed", "conclusion": "success"},
                {"id": 103, "run_number": 3, "status": "completed", "conclusion": "failure"},
                {"id": 102, "run_number": 2, "status": "in_progress"}]
        for ack in ("", "101", "103"):
            with self.assertRaisesRegex(q.Refused, "Superseded"):
                q.check_history(lambda _: {"total_count": 3, "workflow_runs": rows},
                                {"GITHUB_RUN_ID": "102", "GITHUB_RUN_NUMBER": "2", "RECONCILED_RUN": ack})

    def test_missing_predecessor(self):
        rows = [{"id": 103, "run_number": 3, "status": "in_progress"},
                {"id": 101, "run_number": 1, "status": "completed", "conclusion": "success"}]
        with self.assertRaisesRegex(q.Refused, "Missing previous"):
            q.check_history(lambda _: {"total_count": 2, "workflow_runs": rows},
                            {"GITHUB_RUN_ID": "103", "GITHUB_RUN_NUMBER": "3"})

    def test_manual_canary_cannot_write(self):
        f = Fake()
        env = dict(ENV, MODE="enqueue", ELIGIBILITY_CONFIRMED="true",
                   REVIEW_EVIDENCE="review", AUTHORIZATION_EVIDENCE="decision")
        for command in ("validate", "execute"):
            with self.assertRaises(q.Refused):
                q.manual(f, env, PROFILES, command)
        self.assertFalse(f.calls)

    def scan_exit(self, case, event="repository_dispatch"):
        fake = Fake()
        env = {key: ENV[key] for key in ("INSTALLATION_ID", "APP_SLUG", "TARGET_REPO")}
        env.update(QUEUE_MODE="observe", GITHUB_EVENT_NAME=event)
        state = fake.data["state"]["data"]["repository"]["pullRequest"]
        if case in ("threads", "visible_open", "visible_label", "resolved"):
            threads = state["reviewThreads"]
            threads["pageInfo"]["hasNextPage"] = case != "resolved"
            threads["nodes"] = [{"isResolved": True} for _ in range(100)]
            if case == "visible_open":
                threads["nodes"][-1]["isResolved"] = False
            if case == "visible_label":
                state["labels"]["totalCount"] = 1
        if case in ("history_next", "history_previous", "visible_removal"):
            history = state["queueHistory"]
            history["pageInfo"]["hasPreviousPage" if case == "history_previous" else "hasNextPage"] = True
            if case == "visible_removal":
                history.update(pageCount=1, nodes=[{"__typename": "RemovedFromMergeQueueEvent"}])
        if case == "history_count":
            state["queueHistory"]["pageCount"] = 1
        if case == "short_checks":
            fake.data["check"]["check_runs"] = []
        if case == "job_limit":
            fake.data["jobs"] = {"total_count": 1001, "jobs": [{"id": 99}] * 100}
        if case == "short_jobs":
            fake.data["jobs"] = {"total_count": 3, "jobs": []}
        if case == "graphql":
            fake.data["state"]["errors"] = [{"message": "partial data"}]
        if case == "missing":
            fake.data["state"]["data"]["repository"]["pullRequest"] = None
        if case == "partial":
            del fake.data["state"]["data"]["repository"]["pullRequest"]["reviewDecision"]
        if case == "hold":
            fake.data["pr"]["body"] = "/hold"
        if case == "red":
            fake.data["check"]["check_runs"][0]["conclusion"] = "failure"
        if case == "truncated":
            fake.data["comments"] = [{"body": ""}] * 100

        def gh(command, **kwargs):
            self.assertEqual(command[:2], ["gh", "api"])
            path = command[2]
            if case == "rest" and path == f"repos/{FULL}/pulls/42":
                return q.subprocess.CompletedProcess(command, 1, "", "API unavailable")
            if case == "job_limit" and "/attempts/2/jobs?" in path:
                data = fake.data["jobs"]
            else:
                data = fake(path, *command[3:])
            return q.subprocess.CompletedProcess(command, 0, json.dumps(data), "")

        with patch.object(q.sys, "argv", ["dottius_queue.py", "scan"]), \
                patch.dict(q.os.environ, env, clear=True), \
                patch.object(q.CONFIG.__class__, "read_text", return_value=json.dumps(PROFILES)), \
                patch.object(q.subprocess, "run", side_effect=gh):
            code = q.main()
        self.assertEqual(fake.mutations, 0)
        return code

    def test_event_scan_fails_on_unavailable_evidence(self):
        for case in ("rest", "graphql", "missing", "partial", "truncated"):
            with self.subTest(case=case):
                self.assertEqual(self.scan_exit(case), 1)

    def test_incomplete_pages_preserve_event_claim_and_scheduled_behavior(self):
        for case in ("threads", "history_next", "history_previous", "history_count",
                     "short_checks", "job_limit", "short_jobs"):
            with self.subTest(case=case):
                self.assertEqual(self.scan_exit(case), 1)
                self.assertEqual(self.scan_exit(case, "schedule"), 0)

    def test_decisive_evidence_on_partial_pages(self):
        for case in ("visible_open", "visible_label", "visible_removal", "resolved"):
            with self.subTest(case=case):
                self.assertEqual(self.scan_exit(case), 0)

    def test_partial_threads_never_authorize_enqueue(self):
        fake = Fake()
        state = fake.data["state"]["data"]["repository"]["pullRequest"]
        threads = state["reviewThreads"]
        threads.update(nodes=[{"isResolved": True}], pageInfo={"hasNextPage": True})
        with self.assertRaises(q.EvidenceUnavailable):
            q.execute(fake, ENV, PROFILES)
        threads["nodes"].append({"isResolved": False})
        with self.assertRaises(q.Refused) as error:
            q.execute(fake, ENV, PROFILES)
        self.assertNotIsInstance(error.exception, q.EvidenceUnavailable)
        self.assertEqual(fake.mutations, 0)

    def test_event_scan_cannot_use_a_write_grant(self):
        fake = Fake()
        with self.assertRaises(q.Refused):
            q.scan(fake, dict(ENV, GITHUB_EVENT_NAME="repository_dispatch", QUEUE_MODE="enqueue",
                              GITHUB_SHA=TIP, POLICY_GRANT="github-pr-v1:" + TIP), PROFILES)
        self.assertFalse(fake.calls)

    def test_event_scan_accepts_evaluated_blocks(self):
        for case in ("green", "hold", "red"):
            with self.subTest(case=case):
                self.assertEqual(self.scan_exit(case), 0)

    def test_scheduled_scan_retains_per_pr_refusals(self):
        for case in ("rest", "graphql", "truncated"):
            with self.subTest(case=case):
                self.assertEqual(self.scan_exit(case, "schedule"), 0)

    def report_env(self, trigger="schedule"):
        return dict(INSTALLATION_ID=q.INSTALLATION_ID, APP_SLUG=q.APP_SLUG, TARGET_REPO=NAME,
                    GITHUB_EVENT_NAME=trigger, QUEUE_MODE="observe", GITHUB_SHA=TIP,
                    ADMISSION_MODE="report", ADMISSION_TARGET=f"{TIP}:10:42:{HEAD}",
                    POLICY_GRANT="github-pr-v1:" + TIP)

    def test_both_triggers_are_read_only_even_with_matching_old_grant(self):
        for trigger in ("schedule", "repository_dispatch"):
            f = Fake()
            env = self.report_env(trigger)
            with patch("sys.stdout", new_callable=io.StringIO) as log:
                q.scan(f, env, PROFILES)
            self.assertIn(f"dottius-report-v1 10 42 {HEAD} eligible", log.getvalue())
            with self.assertRaises(q.Refused):
                q.scan(f, dict(env, QUEUE_MODE="enqueue"), PROFILES)
            self.assertEqual(f.mutations, 0)

    def test_independent_report_controls(self):
        for changes in ({"ADMISSION_MODE": ""}, {"ADMISSION_MODE": "enqueue"},
                        {"ADMISSION_TARGET": ""}, {"ADMISSION_TARGET": f"{BASE}:10:42:{HEAD}"},
                        {"ADMISSION_TARGET": f"{TIP}:11:42:{HEAD}"}, {"ADMISSION_TARGET": "*"}):
            f = Fake()
            with patch("sys.stdout", new_callable=io.StringIO) as log:
                q.scan(f, dict(self.report_env(), **changes), PROFILES)
            self.assertNotIn("dottius-report-v1", log.getvalue())
            self.assertIn("preflight", log.getvalue())
            self.assertEqual(f.mutations, 0)
        for scope in (f"{TIP}:10:43:{HEAD}", f"{TIP}:10:42:{BASE}"):
            with patch("sys.stdout", new_callable=io.StringIO) as log:
                q.scan(Fake(), dict(self.report_env(), ADMISSION_TARGET=scope), PROFILES)
            self.assertIn(" absent", log.getvalue())

    def test_hold_added_after_clean_preflight(self):
        f = Fake()
        reads = 0

        def change(path, *args):
            nonlocal reads
            if path == "graphql" and any(q.READ_QUERY in arg for arg in args):
                reads += 1
                if reads == 2:
                    # GitHub reports a hold label even though the earlier REST snapshot is clean.
                    f.data["state"]["data"]["repository"]["pullRequest"]["labels"]["totalCount"] = 1
            return f(path, *args)

        with patch("sys.stdout", new_callable=io.StringIO) as log:
            q.scan(change, self.report_env(), PROFILES)
        self.assertIn(f"dottius-report-v1 10 42 {HEAD} blocked", log.getvalue())
        self.assertEqual(reads, 2)
        self.assertEqual(f.mutations, 0)

    def test_github_holds(self):
        for change in ({"labels": [{"name": "hold"}]}, {"body": "Depends on #42"}, {"title": "[HOLD] fix"}):
            f = Fake()
            f.data["pr"].update(change)
            with self.assertRaises(q.Refused):
                q.execute(f, ENV, PROFILES)
            self.assertEqual(f.mutations, 0)

    def test_graphql_history_query(self):
        for token in ("queueHistory: timelineItems", "ADDED_TO_MERGE_QUEUE_EVENT",
                      "REMOVED_FROM_MERGE_QUEUE_EVENT", "pageCount", "hasPreviousPage"):
            self.assertIn(token, q.READ_QUERY)

    def test_manual_preflight_cannot_write(self):
        f = Fake()
        env = dict(ENV, MODE="preflight", ELIGIBILITY_CONFIRMED="false")
        q.manual(f, env, PROFILES, "execute")
        self.assertEqual(f.mutations, 0)
        with self.assertRaises(q.Refused):
            q.manual(f, dict(env, ELIGIBILITY_CONFIRMED="true"), PROFILES, "validate")

    def test_history_must_be_complete(self):
        for item in (None, {}, {"pageCount": 1}, {"nodes": [None]}, {"pageInfo": None},
                     {"pageInfo": {"hasPreviousPage": False, "hasNextPage": True}}):
            f = Fake()
            pr = f.data["state"]["data"]["repository"]["pullRequest"]
            if item is None:
                del pr["queueHistory"]
            elif not item:
                pr["queueHistory"] = item
            else:
                pr["queueHistory"].update(item)
            with self.assertRaisesRegex(q.Refused, "queue history"):
                q.execute(f, ENV, PROFILES)
            self.assertEqual(f.mutations, 0)

    def test_no_requeue_or_unresolved_thread(self):
        for field in ("RemovedFromMergeQueueEvent", "AddedToMergeQueueEvent", "thread", "comment"):
            f = Fake()
            if field == "thread":
                f.data["state"]["data"]["repository"]["pullRequest"]["reviewThreads"]["nodes"] = [{"isResolved": False}]
            elif field == "comment":
                f.data["comments"] = [{"body": "/hold"}]
            else:
                history = f.data["state"]["data"]["repository"]["pullRequest"]["queueHistory"]
                history.update(pageCount=1, nodes=[{"__typename": field}])
            with self.assertRaises(q.Refused):
                q.execute(f, ENV, PROFILES)
            self.assertEqual(f.mutations, 0)

    def test_untrusted_review(self):
        for change in ({"user": {"id": 1}}, {"state": "DISMISSED"}, {"state": "CHANGES_REQUESTED"},
                       {"commit_id": BASE}, {"author_association": "NONE"}):
            f = Fake()
            f.data["reviews"][0].update(change)
            with self.assertRaises(q.Refused):
                q.execute(f, ENV, PROFILES)
            self.assertEqual(f.mutations, 0)

    def test_codex(self):
        for case in ("ok", "spoof", "stale", "findings", "wrong_app"):
            f = Fake()
            f.data["reviews"] = []
            state = {"code_review": {"commit_sha": BASE if case == "stale" else HEAD, "status": "completed",
                                    "has_any_findings": case == "findings", "has_unresolved_findings": False},
                     "security_review": {"status": None}}
            f.data["comments"] = [{"user": {"id": 0 if case == "spoof" else 199175422}, "id": 1,
                                   "performed_via_github_app": {"id": 0 if case == "wrong_app" else 1144995},
                                   "body": q.SUMMARY + json.dumps(state) + " -->"}]
            if case == "ok":
                self.assertEqual(q.execute(f, ENV, PROFILES)["review"], {"codex_comment": 1})
            else:
                with self.assertRaises(q.Refused):
                    q.execute(f, ENV, PROFILES)
                self.assertEqual(f.mutations, 0)


if __name__ == "__main__":
    unittest.main()
