import hmac
import io
import json
import tempfile
import unittest
from pathlib import Path

from uuid import UUID

from scripts.dottius_worker import cycle
from scripts.dottius_webhook import Inbox, Receiver
from scripts.dottius_transport import AppTransport, STEPS, PATH, BRANCH, ROOT
from test_dottius_webhook import event, SECRET, MILL, REMIND

ENV = dict(QUEUE_MODE="observe", MANUAL="false", BOT_ID="52", WORKFLOW_ID="73", HOST_REVISION="a"*40)


class WorkerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "db"
        self.receiver = Receiver(SECRET, Inbox(self.path), lambda: 0)
        self.sent = []
        self.minted = []
        self.revoked = []
        self.run = dict(id=31, run_attempt=1, created_at="1970-01-01T00:00:16Z",
                        head_sha="a"*40, head_branch=BRANCH, workflow_id=73,
                        status="completed", conclusion="success", event="repository_dispatch",
                        repository=dict(id=1311273707, full_name="Rusty-Mill/.github"),
                        path=".github/workflows/dottius-observe.yml", actor=dict(id=52, type="Bot"),
                        triggering_actor=dict(id=52, type="Bot"))
        self.app = AppTransport(77, lambda: "fake", api=self.api)

    def api(self, method, url, token, body=None):
        if url == "/app/installations/77/access_tokens":
            credential = f"fake{len(self.minted)}"
            self.minted.append(credential)
            return 201, dict(token=credential, repositories=[self.run["repository"]],
                             permissions=body["permissions"])
        if method == "DELETE":
            self.revoked.append(token)
            return 204, None
        if url == PATH:
            self.sent.append(body)
            return 204, None
        if url == ROOT + "/actions/workflows/73/runs?event=repository_dispatch&per_page=50":
            return 200, dict(workflow_runs=[self.run])
        if url == ROOT + "/actions/runs/31":
            return 200, self.run
        if url == ROOT + "/actions/runs/31/attempts/1/jobs":
            job = dict(run_id=31, name="observe", head_sha="a"*40, status="completed",
                       conclusion="success", steps=[dict(name=s, number=i, status="completed",
                       conclusion="success") for i, s in enumerate(STEPS, 1)])
            return 200, dict(total_count=1, jobs=[job])
        self.fail(url)

    def deliver(self, name):
        data = json.dumps(event(name)).encode()
        env = {"REQUEST_METHOD":"POST", "CONTENT_TYPE":"application/json",
               "CONTENT_LENGTH":str(len(data)), "wsgi.input":io.BytesIO(data),
               "HTTP_X_GITHUB_DELIVERY":str(UUID(int=1)), "HTTP_X_GITHUB_EVENT":"pull_request",
               "HTTP_X_HUB_SIGNATURE_256":"sha256="+hmac.digest(SECRET, data, "sha256").hex()}
        status = []
        self.receiver(env, lambda code, headers: status.append(code))
        return status[0]

    def test_mill(self):
        self.check_delivery(MILL)

    def test_remind(self):
        self.check_delivery(REMIND)

    def check_delivery(self, name):
        repo = event(name)["repository"]["id"]
        self.assertEqual(self.deliver(name), "202 Accepted")
        self.assertEqual(self.deliver(name), "204 No Content")
        self.assertFalse(cycle(Inbox(self.path), self.app, ENV, 14))
        self.assertEqual(cycle(Inbox(self.path), self.app, ENV, 15), [(name, 1, "accepted")])
        self.assertEqual(self.sent[0]["client_payload"], dict(repository_id=repo, generation=1))
        self.run["display_title"] = f"dottius-observe-v1 {repo} 1"
        self.assertEqual(cycle(Inbox(self.path), self.app, ENV, 20), [(repo, 1, "verified")])
        self.assertFalse(Inbox(self.path).ready(30))
        self.assertEqual(self.minted, self.revoked)
        self.assertEqual(len(self.sent), 1)

    def test_automatic_controls_fail_closed(self):
        self.deliver(MILL)
        for mode in ({}, dict(ENV, QUEUE_MODE="enqueue"), dict(ENV, MANUAL="true")):
            self.assertFalse(cycle(Inbox(self.path), self.app, mode, 15))
        self.assertFalse(self.minted)

    def test_unrelated_run_preserves_claim(self):
        self.deliver(MILL)
        cycle(Inbox(self.path), self.app, ENV, 15)
        self.run["display_title"] = "unrelated"
        self.assertFalse(cycle(Inbox(self.path), self.app, ENV, 20))
        self.assertEqual(cycle(Inbox(self.path), self.app, ENV, 930)[0][-1], "reconcile")
        self.assertEqual(len(self.sent), 1)
        self.assertTrue(Inbox(self.path).ready(930))
