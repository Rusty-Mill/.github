import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from scripts.dottius_dispatcher import Dispatcher
from scripts.dottius_webhook import Inbox
from scripts import dottius_transport as t

TARGET = 1347460591
REV = "a" * 40
PIN = dict(actor=52, workflow=73, revision=REV)
HOST = dict(id=1311273707, full_name="Rusty-Mill/.github")


class Transport(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.inbox = Inbox(Path(tmp.name) / "db")
        self.inbox.record("event", b"ignored", "rusty_mill", 0)
        self.api = Mock()
        self.app = t.AppTransport(77, lambda: "signed", api=self.api)
        self.worker = Dispatcher(self.inbox, self.app.post)
        self.run = dict(created_at="1970-01-01T00:00:15Z", id=31, run_attempt=1, event="repository_dispatch", head_sha=REV,
                        head_branch="add-profile-readme", workflow_id=73, path=t.WORKFLOW,
                        status="completed", conclusion="success", repository=HOST,
                        actor=dict(id=52, type="Bot"), triggering_actor=dict(id=52, type="Bot"),
                        display_title="dottius-observe-v1 1347460591 1")
        self.job = dict(name="observe", run_id=31, run_attempt=1, head_sha=REV,
                        status="completed", conclusion="success",
                        steps=[dict(name=s, status="completed", conclusion="success", number=i)
                               for i, s in enumerate(t.STEPS, 2)])

    def mint(self, **permissions):
        return 201, dict(token="temporary", repositories=[HOST], permissions=permissions)

    def send(self):
        self.api.side_effect = [self.mint(contents="write"), (204, None), (204, None)]
        return self.worker.dispatch(15, mode="observe", manual="false")

    def verify(self, *, after=None, revoke=204, count=1):
        reads = iter([self.run, after or self.run])

        def respond(method, path, bearer, body=None):
            if method == "POST":
                return self.mint(actions="read", metadata="read")
            if method == "DELETE":
                self.assertEqual((path, bearer), ("/installation/token", "temporary"))
                return revoke, None
            self.assertEqual((method, bearer), ("GET", "temporary"))
            if path == "/repos/Rusty-Mill/.github/actions/runs/31/attempts/1/jobs":
                return 200, dict(jobs=[self.job], total_count=count)
            self.assertEqual(path, "/repos/Rusty-Mill/.github/actions/runs/31")
            return 200, next(reads)

        self.api.side_effect = respond
        result = self.app.verify(self.worker, 31, TARGET, 1, **PIN)
        self.assertEqual(self.api.call_args.args[0], "DELETE")
        return result

    def test_reject_untrusted_identifiers_before_token_request(self):
        for ids in ((True, TARGET, 1), (31, TARGET, 0), (31, 999, 1), ("31/jobs", TARGET, 1)):
            self.assertFalse(self.app.verify(self.worker, *ids, **PIN))
        self.api.assert_not_called()

    def test_accepted_dispatch_with_failed_cleanup_keeps_claim(self):
        self.api.side_effect = [self.mint(contents="write"), (204, None), (500, None)]
        self.assertEqual(self.worker.dispatch(15, mode="observe", manual="false"),
                         [("rusty_mill", 1, "reconcile")])
        self.assertFalse(self.send())
        self.assertTrue(self.inbox.ready(15))

        self.worker = Dispatcher(Inbox(self.inbox.path), self.app.post)
        self.assertFalse(self.verify())
        self.assertTrue(self.inbox.ready(15))
        self.assertFalse(self.send())

    def test_completion_racing_dispatch_cleanup(self):
        def in_flight(path, payload):
            self.assertFalse(self.verify())
            self.assertTrue(self.inbox.ready(15))
            return 204

        self.worker.post = in_flight
        self.assertEqual(self.worker.dispatch(15, mode="observe", manual="false")[0][-1], "accepted")
        self.assertTrue(self.verify())

    def test_run_must_not_predate_claim(self):
        self.send()
        for value in (None, "bad", "1970-01-01T00:00:14Z"):
            with patch.dict(self.run, created_at=value):
                self.assertFalse(self.verify())
        self.assertTrue(self.inbox.ready(15))
        self.assertTrue(self.verify())

    def test_host_only_distinct_scopes_and_acks(self):
        self.assertEqual(self.send(), [("rusty_mill", 1, "accepted")])
        self.assertTrue(self.inbox.ready(15))
        self.assertTrue(self.verify())
        self.assertFalse(self.inbox.ready(15))
        calls = [c.args for c in self.api.call_args_list]
        self.assertEqual(calls[0], ("POST", "/app/installations/77/access_tokens", "signed",
                                    {"repository_ids": [1311273707], "permissions": {"contents": "write"}}))
        self.assertEqual(calls[1][1], "/repos/Rusty-Mill/.github/dispatches")
        self.assertEqual(calls[3][3]["permissions"], {"actions": "read"})
        self.assertEqual(calls[5][1], "/repos/Rusty-Mill/.github/actions/runs/31/attempts/1/jobs")
        for i in (2, 7):
            self.assertEqual(calls[i], ("DELETE", "/installation/token", "temporary"))
        self.assertFalse(self.verify())

    def test_reject_wrong_scope_and_revoke(self):
        for change in (dict(permissions={"contents":"write","actions":"write"}),
                       dict(repositories=[]), dict(repositories=[HOST, HOST])):
            self.api.side_effect = [(201, dict(self.mint(contents="write")[1], **change)), (204, None)]
            self.assertIsNone(self.app.post(t.PATH, dict(event_type=t.EVENT,
                                client_payload=dict(repository_id=TARGET, generation=1))))
            self.assertEqual(self.api.call_args.args[0], "DELETE")

    def test_bad_request_never_mints(self):
        with self.assertRaises(ValueError):
            t.AppTransport(int(t.INSTALLATION_ID), lambda: "unused")
        for path, extra in (("/other", {}), (t.PATH, {"mode":"enqueue"}), (t.PATH, {"generation":True})):
            fields = {"repository_id": TARGET, "generation": 1, **extra}
            with self.assertRaises(ValueError):
                self.app.post(path, dict(event_type=t.EVENT, client_payload=fields))
        self.api.assert_not_called()

    def test_timeout_and_revoke_failure_leave_claim(self):
        self.api.side_effect = [self.mint(contents="write"), TimeoutError(), (500, None)]
        self.assertEqual(self.worker.dispatch(15, mode="observe", manual="false")[0][-1], "reconcile")
        self.assertEqual(self.api.call_args.args[0], "DELETE")
        self.assertFalse(self.send())
        self.assertFalse(self.verify(revoke=500))
        self.assertTrue(self.inbox.ready(15))

    def test_wrong_run_or_mutated_attempt(self):
        self.send()
        for change in (dict(actor={"id":52,"type":"User"}), dict(triggering_actor={}),
                       dict(repository={}), dict(run_attempt=2), dict(head_sha="b"*40),
                       dict(head_branch="other"), dict(event="schedule"), dict(workflow_id=12),
                       dict(display_title="dottius-observe-v1 1347460591 2"), dict(conclusion="failure")):
            with patch.dict(self.run, change):
                self.assertFalse(self.verify())
        self.assertFalse(self.verify(after=dict(self.run, run_attempt=2)))
        self.assertTrue(self.inbox.ready(15))

    def test_documented_attempt_jobs_without_job_attempt(self):
        self.send()
        # GitHub's attempt-specific jobs example omits the redundant job run_attempt.
        self.job = dict(id=71, run_id=31, head_sha=REV, name="observe",
                        status="completed", conclusion="success",
                        steps=[dict(name="Set up job", number=1, status="completed",
                                    conclusion="success"), *self.job["steps"]])
        self.assertNotIn("run_attempt", self.job)
        self.assertTrue(self.verify())
        self.assertFalse(self.inbox.ready(15))

    def test_optional_job_attempt_must_be_integer_one_when_present(self):
        self.send()
        for attempt in (None, True, False, 1.0, "1", 0, 2, [], {}):
            with self.subTest(attempt=attempt), patch.dict(self.job, run_attempt=attempt):
                self.assertFalse(self.verify())
                self.assertTrue(self.inbox.ready(15))
        self.assertTrue(self.verify())

    def test_missing_job_attempt_does_not_relax_other_checks(self):
        self.send()
        del self.job["run_attempt"]
        for field, value in (("run_id", 32), ("head_sha", "b"*40), ("steps", [])):
            with patch.dict(self.job, {field: value}):
                self.assertFalse(self.verify())
        for attempt in (None, 2, True):
            with patch.dict(self.run, run_attempt=attempt):
                self.assertFalse(self.verify())
        with patch.dict(self.run):
            del self.run["run_attempt"]
            self.assertFalse(self.verify())
        self.assertFalse(self.verify(after=dict(self.run, run_attempt=2)))
        self.assertTrue(self.inbox.ready(15))

    def test_incomplete_evidence(self):
        self.send()
        steps = self.job["steps"]
        for change in (dict(run_attempt=2), dict(run_id=1), dict(steps=steps[:-1]),
                       dict(steps=steps[::-1]), dict(steps=steps+steps),
                       dict(steps=steps[:-1]+[dict(steps[-1], conclusion="skipped")])):
            with patch.dict(self.job, change):
                self.assertFalse(self.verify())
        self.assertFalse(self.verify(count=2))
        self.assertTrue(self.inbox.ready(15))

    def test_no_redirect_following(self):
        with patch.object(t.http.client, "HTTPSConnection") as connect:
            connect.return_value.getresponse.return_value.status = 307
            self.assertEqual(t.request("POST", t.PATH, "fake", {}), (307, None))
            connect.assert_called_once_with("api.github.com", timeout=10)
            connect.return_value.request.assert_called_once()
