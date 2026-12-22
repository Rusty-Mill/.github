import io
import json
import unittest
from pathlib import Path
from unittest.mock import call, patch

from scripts import dottius_observe as observe
from scripts.dottius_transport import STEPS, WORKFLOW


class ObserveTests(unittest.TestCase):
    def setUp(self):
        self.profiles = json.loads(observe.CONFIG.read_text())
        self.event = dict(action="dottius-observe-v1",
                          repository=dict(id=1311273707, full_name="Rusty-Mill/.github",
                                          default_branch="add-profile-readme"),
                          sender=dict(type="Bot", id=42),
                          client_payload=dict(repository_id=1347460591, generation=2))
        self.env = dict(BOT_ID="42", GITHUB_ACTOR_ID="42", GITHUB_RUN_ATTEMPT="1",
                        GITHUB_EVENT_NAME="repository_dispatch", GITHUB_REPOSITORY="Rusty-Mill/.github",
                        GITHUB_REF="refs/heads/add-profile-readme", HOST_REVISION="a"*40,
                        GITHUB_SHA="a"*40, QUEUE_MODE="observe", CONFIGURED_MODE="observe", MANUAL="false")

    def test_targets(self):
        for name, profile in self.profiles.items():
            self.event["client_payload"]["repository_id"] = profile["id"]
            self.assertEqual(observe.validate(self.event, self.env, self.profiles), name)

    def test_pins_and_controls(self):
        for key, value in dict(BOT_ID="", GITHUB_ACTOR_ID="43", GITHUB_RUN_ATTEMPT="2",
                               GITHUB_EVENT_NAME="schedule", GITHUB_REF="refs/heads/main",
                               HOST_REVISION="b"*40, CONFIGURED_MODE="enqueue",
                               QUEUE_MODE="enqueue", MANUAL="true").items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                observe.validate(self.event, {**self.env, key:value}, self.profiles)

    def test_no_untrusted_routing(self):
        for change in (dict(sender=dict(type="User", id=42)), dict(action="other"),
                       dict(client_payload=dict(repository_id=1347460591, generation=2, mode="enqueue")),
                       dict(client_payload=dict(repository_id=1347460591, generation=True)),
                       dict(client_payload=dict(repository_id=777, generation=2))):
            with self.assertRaises(ValueError):
                observe.validate({**self.event, **change}, self.env, self.profiles)

    @patch.object(observe, "request")
    def test_revoke(self, request):
        request.side_effect = [(204, None), (401, None)]
        observe.revoke("fake")
        self.assertEqual(request.call_args_list, [call("DELETE", "/installation/token", "fake", status_only=True),
                                                  call("GET", "/installation/repositories", "fake", status_only=True)])

    @patch.object(observe.time, "sleep")
    @patch.object(observe, "request")
    def test_uncertain_cleanup(self, request, sleep):
        for codes in ((500,), (401,), (204, 403), (204, 429), (204, 500),
                      (204, 200, 200, 200), (204, 502, 503, 504)):
            request.reset_mock()
            request.side_effect = [(code, None) for code in codes]
            with self.subTest(codes=codes), self.assertRaises(ValueError):
                observe.revoke("fake")
            self.assertEqual(request.call_count, len(codes))

    @patch.object(observe.time, "sleep")
    @patch.object(observe, "request")
    def test_delayed_verification(self, request, sleep):
        request.side_effect = [(204, None), (200, None), TimeoutError(), (401, None)]
        observe.revoke("fake")
        self.assertEqual([c.args[0] for c in request.call_args_list], ["DELETE", "GET", "GET", "GET"])
        self.assertEqual(sleep.call_args_list, [call(1), call(2)])

    @patch.object(observe, "request")
    def test_ambiguous_delete_never_retried(self, request):
        request.side_effect = [TimeoutError("sensitive"), (401, None)]
        with patch("sys.stdout", new_callable=io.StringIO) as log, self.assertRaises(ValueError):
            observe.revoke("sensitive")
        self.assertEqual(request.call_count, 1)
        self.assertEqual(log.getvalue(), "cleanup method=DELETE attempt=1 result=transport_error\n")

    @patch.object(observe, "request")
    def test_no_sensitive_diagnostics(self, request):
        request.side_effect = [(204, "sensitive"), ValueError("sensitive")]
        with patch("sys.stdout", new_callable=io.StringIO) as log, self.assertRaises(ValueError):
            observe.revoke("sensitive")
        self.assertEqual(log.getvalue(), "cleanup method=DELETE attempt=1 status=204\n"
                                        "cleanup method=GET attempt=1 result=internal_error\n")

    @patch("scripts.dottius_transport.http.client.HTTPSConnection")
    def test_status_only_skips_response_body(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        self.assertEqual(observe.request("GET", "/installation/repositories", "fake",
                                         status_only=True), (200, None))
        response.read.assert_not_called()

    def test_workflow_contract(self):
        workflow = (observe.CONFIG.parents[1] / WORKFLOW).read_text()
        steps = [line.strip()[8:] for line in workflow.splitlines() if line.strip().startswith("- name: ")]
        self.assertEqual(steps, list(STEPS))
        self.assertIn("QUEUE_MODE: observe", workflow)
        self.assertIn("if: always() && steps.app.outputs.token != ''", workflow)
        self.assertNotIn("POLICY_GRANT", workflow)
        self.assertNotIn("write", workflow)
        self.assertNotIn("schedule:", workflow)
        self.assertNotIn("workflow_dispatch:", workflow)
        for permission in ("actions", "checks", "contents", "pull-requests", "merge-queues"):
            self.assertIn(f"permission-{permission}: read", workflow)
