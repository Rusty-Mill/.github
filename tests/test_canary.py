import hashlib
import json
import sqlite3
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from canary import admission as c
from canary.target_broker import TargetBroker
from scripts import dottius_observe
from test_dottius_queue import Fake, HEAD, TIP, NAME, FULL, PROFILES, WORKFLOW

GROUP = "f" * 40


class CanaryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name) / "ledger"
        config = Path(tmp.name) / "registry"
        config.write_text(json.dumps(PROFILES))
        self.db = c.reports.ledger(folder, initialize=True)
        self.addCleanup(self.db.close)
        self.db.execute(c.SCHEMA)
        self.p = c.Permit("e"*40, hashlib.sha256(config.read_bytes()).hexdigest(), 10, 42, HEAD, 1, "g"*24, int(time.time())+180)
        self.report = (1, 2, "schedule", self.p.revision, 10, 42, HEAD, "eligible")
        self.assertEqual(c.reports.record(self.db, self.report, lambda: True), "would_enqueue")
        self.fake = Fake()
        self.grant = self.p
        self.controls = dict(DOTTIUS_APP_QUEUE="observe", DOTTIUS_ORG_QUEUE_ENABLED="false",
                             DOTTIUS_OBSERVE_REVISION=self.p.revision,
                             DOTTIUS_ADMISSION_MODE="report",
                             DOTTIUS_ADMISSION_TARGET=f"{self.p.revision}:10:42:{HEAD}")
        self.branch = dict(name=c.BRANCH, protected=True, commit=dict(sha=self.p.revision))
        self.receipt = dict(clientMutationId=self.p.grant_id, mergeQueueEntry=dict(id="ENTRY"))
        self.mints, self.posts, self.deletes, self.probes = [], [], [], []
        self.extra = {}
        self.jwt_events = []
        self.installation_edit = {}
        self.signatures = iter(["target-read", "target-write"] + [f"follow-{i}" for i in range(15)])
        self.enterContext(patch.multiple(c, HOST_IDENTITY=c.AppIdentity(100, 45, "host-test", c.HOST_ID),
                                         TARGET_IDENTITY=c.AppIdentity(200, 46, "target-test", 10)))
        self.enterContext(patch.multiple(c, HOST_PROVIDER=c.Provider("reader", "one", "v1"),
                                         TARGET_PROVIDER=c.Provider("writer", "two", "v2")))
        private = c.AppSigner(200, 46, c.TARGET_PROVIDER, self.p.revision,
                                  lambda req: c.SigningReply(req, int(time.time())+90, next(self.signatures)))
        self.expiry = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time()+900))
        # Independent fixture authorization per call for negative retry tests.
        def exchange(message):
            return TargetBroker(private, NAME, self.p.grant_id, lambda _: True).exchange(message)
        self.signer = c.TargetClient(200, 46, c.TARGET_PROVIDER, self.p.revision,
                                     self.p.grant_id, exchange)
        for obj, key, value in [(c.reports, "DIRECTORY", folder), (c.policy, "CONFIG", config),
                                (c, "request", self.api), (dottius_observe, "request", self.cleanup)]:
            mock = patch.object(obj, key, value)
            mock.start()
            self.addCleanup(mock.stop)

    def cleanup(self, method, path, bearer, *, status_only):
        self.assertTrue(status_only)
        if method == "DELETE":
            self.deletes.append(bearer)
            return 204, None
        self.probes.append(bearer)
        return 401, None

    def api(self, method, path, bearer, body=None):
        if path.startswith("/app/installations/"):
            self.jwt_events.append((method, path, bearer))
            host = bearer == "host-jwt"
            if method == "GET":
                return 200, dict(id=45 if host else self.signer.installation,
                                 app_id=100 if host else self.signer.app_id,
                                 target_type="Organization", target_id=c.policy.OWNER_ID,
                                 account=dict(login=c.policy.OWNER, id=c.policy.OWNER_ID),
                                 repository_selection="selected", suspended_at=None,
                                 permissions=c.HOST_READ if host else c.READ | c.WRITE,
                                 app_slug="host-test" if host else "target-test") | self.installation_edit
            if host:
                self.assertEqual(body, dict(repository_ids=[c.HOST_ID], permissions=c.HOST_READ))
                return 201, dict(expires_at=self.expiry, token="host", permissions=c.HOST_READ, repositories=[
                    dict(id=c.HOST_ID, full_name="Rusty-Mill/.github")])
        if method == "GET":
            self.assertEqual(bearer, "read")
            if path in self.extra:
                return 200, self.extra[path]
            return 200, self.fake(path if path.startswith("/installation") else path[1:])
        self.assertEqual(method, "POST")
        if path.startswith("/app/"):
            self.assertEqual(body["repository_ids"], [10])
            permissions = body["permissions"]
            self.mints.append(permissions)
            return 201, dict(expires_at=self.expiry, token=permissions["merge_queues"], permissions=permissions,
                             repositories=self.fake.data["scope"]["repositories"])
        self.assertEqual(path, "/graphql")
        if body["query"] == c.policy.READ_QUERY:
            self.assertEqual(body["variables"], dict(name=NAME, number=42))
            return 200, self.fake.data["state"]
        self.assertEqual(bearer, "write")
        self.posts.append(body)
        if isinstance(self.receipt, Exception):
            raise self.receipt
        return 200, {"data": {"enqueuePullRequest": self.receipt}}

    def host_get(self, path):
        if path == c.ROOT:
            return dict(id=c.HOST_ID, full_name="Rusty-Mill/.github", default_branch=c.BRANCH)
        if path == f"{c.ROOT}/branches/{c.BRANCH}":
            return self.branch
        key = path.split("/")[-1]
        return dict(name=key, value=self.controls[key])

    def submit(self, authority=None):
        return c.submit(self.p, host_get=self.host_get, read_exclusive_grant=authority or (lambda: self.grant),
                        signer=self.signer, finish_host=lambda: None)

    def row(self):
        return self.db.execute("SELECT entry, revoked, outcome FROM canary").fetchone()

    def test_unconfigured_or_missing_cleanup_cannot_consume_slot(self):
        with self.assertRaises(ValueError):
            c.submit(self.p, host_get=self.host_get, read_exclusive_grant=lambda: self.grant,
                     signer=self.signer)
        with patch.object(c, "TARGET_IDENTITY", None), self.assertRaises(ValueError):
            self.submit()
        self.assertIsNone(self.row())
        self.assertFalse(self.jwt_events)

    def test_no_default_or_stale_grant(self):
        with self.assertRaises(ValueError):
            c.submit()
        for grant in [None, replace(self.p, revision=TIP), replace(self.p, head=TIP)]:
            with self.assertRaises(ValueError):
                self.submit(lambda: grant)
        for key in self.controls:
            with patch.dict(self.controls, {key: "wrong"}), self.assertRaises(ValueError):
                self.submit()
        with patch.dict(self.branch, protected=False), self.assertRaises(ValueError):
            self.submit()
        self.p = replace(self.p, expires=1)
        with self.assertRaises(ValueError):
            self.submit(lambda: self.p)
        self.assertIsNone(self.row())
        self.assertFalse(self.mints)

    def test_historical_report_cannot_consume_slot(self):
        with self.db:
            self.db.execute("UPDATE reports SET revision=?", ("d"*40,))
        self.assertEqual(c.reports.record(self.db, (3, 4, *self.report[2:]), lambda: True),
                         "duplicate")
        for run in (1, 3):
            self.p = self.grant = replace(self.p, report=run)
            with self.assertRaises(ValueError):
                self.submit()
        self.assertIsNone(self.row())
        self.assertFalse(self.mints)
        self.assertFalse(self.posts)

    def test_report_target_bound_to_head_and_host(self):
        for target in (f"{TIP}:10:42:{HEAD}", f"{self.p.revision}:10:43:{HEAD}",
                       f"{self.p.revision}:11:42:{HEAD}", f"{self.p.revision}:10:42:{TIP}"):
            with patch.dict(self.controls, DOTTIUS_ADMISSION_TARGET=target), self.assertRaises(ValueError):
                self.submit()
        self.assertIsNone(self.row())
        self.assertFalse(self.mints)

    def test_no_promotion_of_unconfirmed_report(self):
        with self.db:
            self.db.execute("UPDATE reservations SET state='reserved'")
        with self.assertRaises(ValueError):
            self.submit()
        self.assertFalse(self.mints)

    def test_exact_one_across_connections(self):
        self.assertEqual(self.submit(), "ENTRY")
        with self.assertRaises(sqlite3.IntegrityError):
            self.submit()
        self.assertEqual(self.mints, [c.READ, c.WRITE])
        self.assertEqual(self.posts, [dict(query=c.MUTATION, variables=dict(input=dict(
            pullRequestId="PR_42", expectedHeadOid=HEAD, clientMutationId=self.p.grant_id)))])
        self.assertEqual(self.deletes, ["write", "read"])
        self.assertEqual(self.probes, self.deletes)
        self.assertTrue(self.row()[1])

    def test_competing_process(self):
        def concurrent():
            if self.row():
                with self.assertRaises(sqlite3.IntegrityError):
                    self.submit()
            return self.grant
        self.submit(concurrent)
        self.assertEqual(len(self.posts), 1)

    def test_late_hold(self):
        def change():
            if self.mints:
                self.fake.data["pr"]["body"] = "/hold"
            return self.grant
        with self.assertRaises(c.policy.Refused):
            self.submit(change)
        self.assertFalse(self.posts)
        self.assertEqual(self.deletes, ["write", "read"])

    def test_grant_withdrawn(self):
        with self.assertRaises(ValueError):
            self.submit(iter([self.grant]*5 + [None]).__next__)
        self.assertFalse(self.posts)
        self.assertEqual(self.deletes, ["write", "read"])

    def test_ambiguous_no_retry(self):
        self.receipt = TimeoutError()
        with self.assertRaises(TimeoutError):
            self.submit()
        self.assertEqual(self.row(), (None, None, None))
        with self.assertRaises(sqlite3.IntegrityError):
            self.submit()
        self.assertEqual(len(self.posts), 1)

    def test_wrong_echo(self):
        self.receipt["clientMutationId"] = "other"
        with self.assertRaises(ValueError):
            self.submit()
        self.assertEqual(self.row(), (None, None, None))

    def test_cleanup_failure_preserves_receipt(self):
        with patch.object(dottius_observe, "request", return_value=(403, None)):
            with self.assertRaises(ValueError):
                self.submit()
        self.assertEqual(self.row(), ("ENTRY", None, None))
        with self.assertRaises(sqlite3.IntegrityError):
            self.submit()
        self.assertEqual(len(self.posts), 1)

    def landed(self):
        self.submit()
        self.fake.data["pr"].update(merged=True, state="closed", merge_commit_sha=GROUP, node_id="PR_42")
        check = self.fake.data["check"]
        check["check_runs"][0]["head_sha"] = GROUP
        run = self.fake.data["run"]
        run.update(head_sha=GROUP, event="merge_group", head_branch="gh-readonly-queue/trunk/pr-42-abc",
                   run_attempt=1, created_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        job = self.fake.data["jobs"]["jobs"][0]
        job.update(head_sha=GROUP)
        paths = {f"git/commits/{GROUP}": dict(sha=GROUP, parents=[dict(sha=TIP), dict(sha=HEAD)]),
                 f"commits/{GROUP}/check-runs?check_name=ci+beta&filter=latest&per_page=2": check,
                 "actions/runs/11/attempts/1/jobs?per_page=100": dict(total_count=1, jobs=[job]), f"contents/{WORKFLOW}?ref={GROUP}": self.fake.data["file"]}
        self.extra = {f"/repos/{FULL}/" + k: v for k, v in paths.items()}

    def test_follow_up_refuses_unqualified_credentials_before_post(self):
        self.landed()
        self.jwt_events.clear()
        for edit in (dict(app_id=123), dict(suspended_at="now"),
                     dict(permissions=dict(c.READ | c.WRITE, administration="write"))):
            self.installation_edit = edit
            with self.assertRaises(ValueError):
                c.verify_merge(signer=self.signer)
        with self.assertRaises(ValueError):
            c.verify_merge(signer=lambda: "raw")
        self.assertEqual([e[0] for e in self.jwt_events], ["GET"] * 3)
        self.assertEqual(self.mints, [c.READ, c.WRITE])
        self.assertIsNone(self.row()[2])

    def test_followup_clock_rollback_stops_before_second_read(self):
        self.landed()
        self.expiry = "1970-01-01T01:16:40Z"
        reads = []

        def transport(method, path, bearer, body=None):
            result = self.api(method, path, bearer, body)
            if method == "POST" and path.endswith("/access_tokens"):
                mono.return_value = 18
            elif bearer == "read":
                reads.append(path)
                mono.return_value, wall.return_value = 28, 1003
            return result

        original = c.installation_lease
        def receive(*args):
            lease = original(*args)
            if not getattr(receive, "broker_checked", False):
                receive.broker_checked = True
            else:
                mono.return_value, wall.return_value = 20, 4593
            return lease

        with patch.object(time, "time", return_value=1000) as wall, \
                patch.object(time, "perf_counter", return_value=10) as mono, \
                patch.object(c, "installation_lease", receive), patch.object(c, "request", transport):
            with self.assertRaises(ValueError):
                c.verify_merge(signer=self.signer)
        self.assertEqual(reads, ["/installation/repositories?per_page=2"])
        self.assertEqual(self.probes, ["write", "read", "read"])
        self.assertIsNone(self.row()[2])

    def test_verified_outcome(self):
        self.landed()
        result = c.verify_merge(signer=self.signer)
        self.assertEqual(result["merged_commit"], GROUP)
        self.assertEqual(json.loads(self.row()[2])["gates"], [dict(run=11, job=12, check=14)])
        self.assertEqual(self.mints, [c.READ, c.WRITE, c.READ])
        path = f"/app/installations/{self.signer.installation}"
        self.assertEqual(self.jwt_events, [event for jwt in ("target-read", "target-write", "follow-0")
                         for event in (("GET", path, jwt), ("POST", path + "/access_tokens", jwt))])

    def test_unrelated_or_failed_ci(self):
        self.landed()
        for field, value in dict(event="pull_request", workflow_id=99, run_attempt=2,
                                 head_sha=HEAD, conclusion="failure", head_branch="main").items():
            with patch.dict(self.fake.data["run"], {field: value}), self.assertRaises(ValueError):
                c.verify_merge(signer=self.signer)
        self.assertIsNone(self.row()[2])
        self.assertEqual(len(self.posts), 1)

    def test_registry_changed_before_submission(self):
        c.policy.CONFIG.write_bytes(c.policy.CONFIG.read_bytes() + b" ")
        with self.assertRaises(ValueError):
            self.submit()
        self.assertIsNone(self.row())
        self.assertFalse(self.mints)

    def test_registry_changed_after_submission(self):
        self.landed()
        c.policy.CONFIG.write_bytes(c.policy.CONFIG.read_bytes() + b" ")
        with self.assertRaises(ValueError):
            c.verify_merge(signer=self.signer)
        self.assertIsNone(self.row()[2])

    def test_attempt_or_membership_mismatch(self):
        self.landed()
        batch = self.extra[f"/repos/{FULL}/actions/runs/11/attempts/1/jobs?per_page=100"]
        job = batch["jobs"][0]
        for change in (dict(run_attempt=2), dict(id=99), dict(run_attempt=None)):
            with patch.dict(job, change), self.assertRaises(ValueError):
                c.verify_merge(signer=self.signer)
        batch["total_count"] = 2
        with self.assertRaises(ValueError):
            c.verify_merge(signer=self.signer)
        self.assertIsNone(self.row()[2])

    def test_stale_final_control_check(self):
        with patch.object(c.time, "monotonic", side_effect=[0, 6]), self.assertRaises(ValueError):
            self.submit()
        self.assertFalse(self.posts)

    def test_broader_write_token_revoked(self):
        original = self.api
        def broad(*args):
            code, doc = original(*args)
            if isinstance(doc, dict) and doc.get("token") == "write":
                doc["permissions"] = dict(c.WRITE, contents="write")
            return code, doc
        with patch.object(c, "request", broad), self.assertRaises(ValueError):
            self.submit()
        self.assertFalse(self.posts)
        self.assertEqual(self.probes, ["write", "read"])

    def test_wrong_release_before_reservation(self):
        self.signer = replace(self.signer, revision="f"*40)
        with self.assertRaises(ValueError):
            self.submit()
        self.assertIsNone(self.row())
        self.assertFalse(self.jwt_events)

    def test_invalid_read_expiry_revokes(self):
        self.expiry = None
        with self.assertRaises(ValueError):
            self.submit()
        self.assertEqual(self.probes, ["read"])
        self.assertFalse(self.posts)

    def test_invalid_write_expiry_revokes_both(self):
        def change():
            if self.mints:
                self.expiry = "2000-01-01T00:00:00Z"
            return self.grant
        with self.assertRaises(ValueError):
            self.submit(change)
        self.assertEqual(self.probes, ["write", "read"])
        self.assertFalse(self.posts)

    def test_invalid_followup_expiry_revokes(self):
        self.submit()
        self.expiry = "invalid"
        with self.assertRaises(ValueError):
            c.verify_merge(signer=self.signer)
        self.assertEqual(self.probes, ["write", "read", "read"])
        self.assertIsNone(self.row()[2])

    def test_changed_head_before_write(self):
        def change():
            if self.mints:
                self.fake.data["state"]["data"]["repository"]["pullRequest"]["headRefOid"] = TIP
            return self.grant
        with self.assertRaises(c.policy.Refused):
            self.submit(change)
        self.assertFalse(self.posts)

    def test_host_cleanup_failure_after_entry(self):
        from canary import hive
        from types import SimpleNamespace
        from contextlib import nullcontext
        def host(method, path, bearer, body=None):
            self.assertEqual((method, bearer), ("GET", "host"))
            return 200, self.host_get(path)
        fake_os = SimpleNamespace(uname=lambda: SimpleNamespace(nodename="hive"), getgroups=lambda: [],
                                  **{key: lambda: 1012 for key in ("getuid", "geteuid", "getgid", "getegid")})
        flags = SimpleNamespace(isolated=True, dont_write_bytecode=True)
        with patch.multiple(hive, LIVE_ENABLED=True, os=fake_os, sys=SimpleNamespace(flags=flags), LEDGER=c.reports.DIRECTORY,
                            request=host, attest=lambda *args: None,
                            exclusive=lambda: nullcontext((lambda: self.grant, 45))), \
                patch.object(hive, "revoke", side_effect=ValueError) as revoke:
            with self.assertRaises(ValueError):
                host_tokens = iter(["host-jwt"])
                host_sign = c.AppSigner(100, 45, c.HOST_PROVIDER, self.p.revision,
                                        lambda req: c.SigningReply(req, int(time.time())+90, next(host_tokens)))
                hive.launch(host_sign=host_sign, target_sign=self.signer)
            revoke.assert_called_once_with("host")
        self.assertEqual(self.row(), ("ENTRY", None, None))
        self.assertEqual(self.jwt_events[:2], [
            ("GET", "/app/installations/45", "host-jwt"),
            ("POST", "/app/installations/45/access_tokens", "host-jwt")])
        self.assertEqual(self.probes, ["write", "read"])
        with self.assertRaises(ValueError):
            c.verify_merge(signer=self.fail)
