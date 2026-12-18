import copy
import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("queue_impl", Path(__file__).resolve().parents[1] / "scripts/dottius_queue.py")
q = importlib.util.module_from_spec(spec)
spec.loader.exec_module(q)
HEAD = "a" * 40
NAME = "example"
FULL = f"Rusty-Mill/{NAME}"
PROFILE = {"id": 10, "default_branch": "trunk", "ruleset_id": 20,
           "required_checks": [{"context": "ci beta", "integration_id": 30}]}
PROFILES = {NAME: PROFILE}
RULES = [{"type": "merge_queue", "parameters": {"merge_method": "MERGE"}},
         {"type": "required_status_checks", "parameters": {"required_status_checks": PROFILE["required_checks"]}}]
ENV = {"TARGET_REPO": NAME, "MODE": "enqueue", "PR_NUMBER": "42", "REVIEWED_HEAD": HEAD,
       "REVIEW_EVIDENCE": "review ref", "AUTHORIZATION_EVIDENCE": "owner ref", "ELIGIBILITY_CONFIRMED": "true",
       "INSTALLATION_ID": q.INSTALLATION_ID, "APP_SLUG": q.APP_SLUG}


class Fake:
    def __init__(self):
        self.calls = []
        self.mutations = 0
        self.data = {
            "scope": {"total_count": 1, "repositories": [{"full_name": FULL, "id": 10}]},
            "repo": {"full_name": FULL, "id": 10, "owner": {"id": q.OWNER_ID},
                     "default_branch": "trunk", "archived": False, "disabled": False},
            "pr": {"state": "open", "draft": False, "mergeable_state": "clean",
                   "head": {"sha": HEAD, "repo": {"full_name": FULL}},
                   "base": {"ref": "trunk", "repo": {"id": 10}}},
            "rules": {"enforcement": "active", "target": "branch",
                      "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
                      "rules": copy.deepcopy(RULES)},
            "effective": [dict(r, ruleset_id=20) for r in copy.deepcopy(RULES)],
            "check": {"total_count": 1, "check_runs": [{"name": "ci beta", "app": {"id": 30},
                      "head_sha": HEAD, "status": "completed", "conclusion": "success"}]},
            "state": {"data": {"repository": {"pullRequest": {"id": "PR_42", "headRefOid": HEAD,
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
        elif path == f"repos/{FULL}/pulls/42":
            key = "pr"
        elif path == f"repos/{FULL}/rulesets/20":
            key = "rules"
        elif path == f"repos/{FULL}/rules/branches/trunk?per_page=100":
            key = "effective"
        elif path == f"repos/{FULL}/commits/{HEAD}/check-runs?check_name=ci+beta&filter=latest&per_page=2":
            key = "check"
        elif path == "graphql" and any(q.ENQUEUE_QUERY in a for a in args):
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
        self.assertEqual(receipt["queue_entry"], "ENTRY")
        self.assertEqual(receipt["protected_merge_group"], "UNVERIFIED")
        self.assertEqual(f.mutations, 1)

    def test_dry_run(self):
        f = Fake()
        receipt = q.execute(f, dict(ENV, MODE="preflight"), PROFILES)
        self.assertNotIn("queue_entry", receipt)
        self.assertEqual(f.mutations, 0)

    def test_verify_only(self):
        f = Fake()
        env = dict(ENV, MODE="verify_installation", PR_NUMBER="", REVIEWED_HEAD="", REVIEW_EVIDENCE="",
                   AUTHORIZATION_EVIDENCE="", ELIGIBILITY_CONFIRMED="false")
        self.assertEqual(q.execute(f, env, PROFILES)["mode"], "verify_installation")
        self.assertEqual(len(f.calls), 2)

    def test_invalid_inputs(self):
        for changes in ({"TARGET_REPO": "Other/example"}, {"TARGET_REPO": "missing"}, {"REVIEWED_HEAD": "bad"},
                        {"MODE": "verify_installation"}, {"ELIGIBILITY_CONFIRMED": "false"},
                        {"REVIEW_EVIDENCE": ""}, {"AUTHORIZATION_EVIDENCE": ""}):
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

    def test_unknown_acknowledgement_never_retries(self):
        f = Fake()
        f.data["mutation"] = {"errors": [{"message": "lost"}]}
        with self.assertRaisesRegex(q.Refused, "Do not retry"):
            q.execute(f, ENV, PROFILES)
        self.assertEqual(f.mutations, 1)


if __name__ == "__main__":
    unittest.main()
