"""Synthetic organization webhook replay. No network calls or live payloads."""
import hashlib
import hmac
import io
import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import UUID
from wsgiref.util import setup_testing_defaults
from wsgiref.validate import validator

from scripts import dottius_webhook as hook

SECRET = b"only for offline tests"
MILL = "rusty_mill"
REMIND = "rusty-remind-me"


def event(name=MILL):
    return {"organization": {"id": 308844696},
            "repository": {"name": name, "id": {MILL: 1347460591, REMIND: 1315457231}.get(name, 1),
                           "full_name": "Rusty-Mill/" + name, "owner": {"id": 308844696}},
            "action": "opened", "pull_request": {"number": 42}}


class Replay(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "inbox.db"
        self.inbox = hook.Inbox(self.path)
        self.now = 100
        self.app = hook.Receiver(SECRET, self.inbox, lambda: self.now)
        self.seq = 0

    def send(self, kind="pull_request", data=None, delivery=None, raw=None, **changes):
        self.seq += 1
        body = raw if raw is not None else json.dumps(event() if data is None else data).encode()
        signature = hmac.new(SECRET, body, hashlib.sha256).hexdigest()
        env = {"REQUEST_METHOD": "POST", "CONTENT_TYPE": "application/json; charset=utf-8",
               "CONTENT_LENGTH": str(len(body)), "wsgi.input": io.BytesIO(body),
               "HTTP_X_GITHUB_DELIVERY": str(UUID(int=delivery or self.seq)),
               "HTTP_X_GITHUB_EVENT": kind, "HTTP_X_HUB_SIGNATURE_256": "sha256=" + signature}
        status = []
        self.assertEqual(self.app(dict(env, **changes), lambda s, h: status.append(s)), [])
        return int(status[0][:3])

    def test_wsgi_response_contract(self):
        body = json.dumps(event()).encode()
        env = {"REQUEST_METHOD": "POST", "CONTENT_TYPE": "application/json",
               "QUERY_STRING": "", "CONTENT_LENGTH": str(len(body)),
               "HTTP_X_GITHUB_DELIVERY": str(UUID(int=1)), "HTTP_X_GITHUB_EVENT": "pull_request",
               "HTTP_X_HUB_SIGNATURE_256": "sha256=" + hmac.digest(SECRET, body, "sha256").hex()}
        setup_testing_defaults(env)
        app = validator(self.app)
        for method, code in (("POST", 202), ("POST", 204), ("GET", 405)):
            response = []
            request = dict(env, REQUEST_METHOD=method)
            request["wsgi.input"] = io.BytesIO(body)
            result = app(request, lambda status, headers: response.append((status, dict(headers))))
            try:
                self.assertEqual(b"".join(result), b"")
            finally:
                result.close()
            status, headers = response[0]
            self.assertEqual(int(status[:3]), code)
            if code == 204:
                self.assertEqual(headers, {})
            else:
                self.assertEqual(headers["Content-Length"], "0")
                self.assertEqual(headers["Content-Type"], "text/plain")
            if code == 405:
                self.assertEqual(headers["Allow"], "POST")
        self.assertEqual(self.inbox.ready(115), [(MILL, 1)])

    def test_authentication_before_parsing(self):
        for signature in ("", "sha256=" + "0"*64, "sha1=abc", "é"):
            self.assertEqual(self.send(raw=b"{", HTTP_X_HUB_SIGNATURE_256=signature), 403)
        with self.assertRaises(ValueError):
            hook.Receiver(b"", self.inbox)
        self.assertFalse(self.inbox.ready(999))

    def test_request_limits(self):
        self.assertEqual(self.send(REQUEST_METHOD="GET"), 405)
        self.assertEqual(self.send(CONTENT_TYPE="text/plain"), 415)
        self.assertEqual(self.send(CONTENT_LENGTH=""), 411)
        self.assertEqual(self.send(CONTENT_LENGTH=str(hook.MAX_BODY+1)), 413)
        self.assertEqual(self.send(CONTENT_LENGTH="9000"), 400)
        self.assertEqual(self.send(HTTP_X_GITHUB_DELIVERY="bad"), 400)
        for raw in (b"{", b"[]", b'{"action":"edited","action":"opened"}', b"\xff"):
            self.assertEqual(self.send(raw=raw), 400)
        self.assertFalse(self.inbox.ready(999))

    def test_non_json_constants_are_rejected(self):
        for value in ("NaN", "Infinity", "-Infinity"):
            self.assertEqual(self.send(data=dict(event(), extra=float(value))), 400)
        self.assertFalse(self.inbox.ready(999))

    def test_identity_and_host_exclusion(self):
        for name in (".github", "not_enrolled"):
            self.assertEqual(self.send(data=event(name)), 204)
        for path in ("id", "owner", "full_name", "organization"):
            data = event()
            if path == "organization":
                data[path]["id"] += 1
            else:
                data["repository"][path] = {"id": 1} if path == "owner" else 1
            self.assertEqual(self.send(data=data), 400)
        self.assertFalse(self.inbox.ready(999))

    def test_review_and_hold_changes(self):
        for kind, action in (("pull_request", "labeled"), ("pull_request", "unlabeled"),
                             ("pull_request", "synchronize"), ("pull_request_review", "dismissed"),
                             ("pull_request_review_thread", "unresolved"),
                             ("pull_request_review_comment", "deleted")):
            self.assertEqual(self.send(kind, dict(event(), action=action)), 202)
        comment = dict(event(), action="edited", issue={"number": 42}, comment={"body": "/hold"})
        del comment["pull_request"]
        self.assertEqual(self.send("issue_comment", comment), 204)
        comment["issue"]["pull_request"] = {"url": "ignored"}
        self.assertEqual(self.send("issue_comment", comment), 202)
        self.assertEqual(self.send("ping", {}), 204)
        self.assertEqual(self.send(data=dict(event(), action="unknown")), 204)

    def test_ci_pin_and_loop_filter(self):
        run = {"workflow_id": 343040942, "event": "pull_request", "status": "completed",
               "conclusion": "failure"}
        data = dict(event(), action="completed", workflow_run=run)
        self.assertEqual(self.send("workflow_run", data), 202)
        for change in ({"workflow_id": 322622440}, {"event": "schedule"}, {"event": "repository_dispatch"},
                       {"status": "in_progress"}):
            self.assertEqual(self.send("workflow_run", dict(data, workflow_run=dict(run, **change))), 204)

    def test_base_events(self):
        for branch, status in (("refs/heads/main", 202), ("refs/heads/topic", 204)):
            self.assertEqual(self.send("push", dict(event(), ref=branch, deleted=False)), status)
            self.assertEqual(self.send("merge_group", dict(event(), action="checks_requested",
                                                           merge_group={"base_ref": branch})), status)

    def test_restart_and_redelivery(self):
        self.assertEqual(self.send(delivery=1), 202)
        self.inbox = hook.Inbox(self.path)
        self.app = hook.Receiver(SECRET, self.inbox, lambda: self.now)
        self.assertEqual(self.send(delivery=1), 204)
        self.assertEqual(self.send(data=event(REMIND), delivery=1), 400)
        self.assertEqual(self.inbox.ready(115), [(MILL, 1)])
        self.assertTrue(self.inbox.acknowledge(*self.inbox.ready(115)[0]))
        self.assertEqual(self.send(delivery=1), 204)
        self.assertFalse(self.inbox.ready(115))

    def test_burst_does_not_postpone_or_overwrite_inflight_changes(self):
        self.send()
        self.send(data=event(REMIND))
        self.now = 114
        for _ in range(50):
            self.send()
        self.assertEqual(self.inbox.ready(114), [])
        work = dict(self.inbox.ready(115))
        self.assertEqual(work, {MILL: 52, REMIND: 2})
        self.now = 117
        self.send()
        self.assertFalse(self.inbox.acknowledge(MILL, work[MILL]))
        self.assertTrue(self.inbox.acknowledge(REMIND, work[REMIND]))
        self.assertEqual(self.inbox.ready(117), [(MILL, 53)])

    def test_payload_cannot_authorize_or_redirect(self):
        payload = dict(event(), mode="enqueue", secret="never-store-this", target_repo=REMIND,
                       approval=True, ref="malicious", command="anything")
        self.assertEqual(self.send(data=payload), 202)
        self.assertEqual(self.inbox.ready(115), [(MILL, 1)])
        self.assertNotIn(b"never-store-this", self.path.read_bytes())

    def test_concurrent_duplicate(self):
        def record(_):
            return self.inbox.record(str(UUID(int=1)), b"body", MILL, self.now)

        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(pool.map(record, range(8))), 1)
        self.assertEqual(self.inbox.ready(115), [(MILL, 1)])

    def test_expired_delivery_cannot_reuse_inflight_generation(self):
        self.assertEqual(self.send(delivery=1), 202)
        work = self.inbox.ready(115)[0]
        self.now += hook.RETENTION + 1
        self.assertEqual(self.send(delivery=1), 202)
        self.assertFalse(self.inbox.acknowledge(*work))
        self.assertEqual(self.inbox.ready(self.now), [(MILL, 2)])

    def test_storage_failure_is_not_acknowledged(self):
        with sqlite3.connect(self.path) as db:
            db.execute("DROP TABLE pending")
        self.assertEqual(self.send(), 503)
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM deliveries").fetchone(), (0,))


if __name__ == "__main__":
    unittest.main()
