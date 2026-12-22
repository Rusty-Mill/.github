import base64
import copy
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from scripts import dottius_admission as a

REV = "b" * 40
HEAD = "a" * 40
KEY = (1347460591, 42, HEAD)


def sample(run=1, trigger="schedule", key=KEY, verdict="eligible"):
    return (run, 100 + run, trigger, REV, *key, verdict)


class LedgerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name) / "reports"
        self.db = a.ledger(self.directory, initialize=True)
        self.addCleanup(self.db.close)

    def test_restart_and_overlapping_triggers(self):
        # A concurrent collector arrives while the first checks final evidence.
        event = sample(2, "repository_dispatch")

        def confirm():
            with closing(a.ledger(self.directory)) as other:
                self.assertEqual(a.record(other, event, self.fail), "reconcile")
            return True

        self.assertEqual(a.record(self.db, sample(), confirm), "would_enqueue")
        self.db.close()
        with closing(a.ledger(self.directory)) as other:
            self.assertEqual(a.record(other, event, self.fail), "duplicate")
            self.assertEqual(a.record(other, sample(), self.fail), "duplicate")
            self.assertEqual(other.execute("SELECT count(*) FROM reports").fetchone(), (2,))
            self.assertEqual(other.execute("SELECT run_id,state FROM reservations").fetchall(),
                             [(1, "reported")])

    def test_interruption_never_retries_or_expires(self):
        with self.assertRaises(TimeoutError):
            a.record(self.db, sample(), self.fail_timeout)
        with closing(a.ledger(self.directory)) as other:
            self.assertEqual(a.record(other, sample(), self.fail), "reconcile")
            self.assertEqual(a.record(other, sample(2, "repository_dispatch"), self.fail), "reconcile")
            self.assertEqual(other.execute("SELECT state FROM reservations").fetchall(), [("reserved",)])

    @staticmethod
    def fail_timeout():
        raise TimeoutError

    def test_final_evidence_changed(self):
        with self.assertRaises(ValueError):
            a.record(self.db, sample(), lambda: False)
        self.assertEqual(a.record(self.db, sample(2), self.fail), "reconcile")

    def test_key_and_evidence_identity(self):
        for i, key in enumerate([KEY, (1315457231, 42, HEAD), (KEY[0], 43, HEAD),
                                 (KEY[0], 42, "c" * 40)], 1):
            self.assertEqual(a.record(self.db, sample(i, key=key), lambda: True), "would_enqueue")
        with self.assertRaises(ValueError):
            a.record(self.db, sample(verdict="blocked"), self.fail)
        self.assertEqual(self.db.execute("SELECT count(*) FROM reservations").fetchone(), (4,))

    def test_no_reservation_for_refusals(self):
        for run, verdict in enumerate(("blocked", "absent", "incomplete"), 1):
            self.assertEqual(a.record(self.db, sample(run, verdict=verdict), self.fail), verdict)
        self.assertEqual(self.db.execute("SELECT count(*) FROM reservations").fetchone(), (0,))

    def test_rollback_before_reservation(self):
        self.db.execute("""CREATE TRIGGER fail BEFORE INSERT ON reservations
                           BEGIN SELECT RAISE(ABORT,'test'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            a.record(self.db, sample(), self.fail)
        self.assertEqual(self.db.execute("SELECT count(*) FROM reports").fetchone(), (0,))

    def test_no_reinitialization_or_fallback(self):
        with self.assertRaises(FileExistsError):
            a.ledger(self.directory, initialize=True)
        with self.assertRaises(FileNotFoundError):
            a.ledger(self.directory / "missing")
        (self.directory / "reports.db").chmod(0o644)
        with self.assertRaises(ValueError):
            a.ledger(self.directory)


class EvidenceTests(unittest.TestCase):
    def setup_run(self, trigger="repository_dispatch"):
        workflow, filename = a.WORKFLOWS[trigger]
        bot = dict(id=a.BOT, type="Bot")
        self.run = dict(id=1, run_attempt=1, event=trigger, head_sha=REV, head_branch=a.BRANCH,
                        workflow_id=workflow, path=filename, status="completed", conclusion="success",
                        repository=dict(id=a.HOST_ID, full_name="Rusty-Mill/.github"), actor=bot,
                        triggering_actor=bot, display_title=f"dottius-observe-v1 {KEY[0]} 748")
        name = "observe" if trigger == "repository_dispatch" else "queue (rusty_mill)"
        steps = (a.STEPS if trigger == "repository_dispatch" else
                 ("Mint token limited to the enrolled target", a.SCAN, a.CLEANUP))
        self.job = dict(id=101, run_id=1, head_sha=REV, name=name, status="completed",
                        conclusion="success", steps=[dict(name=n, status="completed", conclusion="success")
                                                     for n in steps])
        self.logs = f"2026-12-22T17:15:46.2644459Z dottius-report-v1 {KEY[0]} 42 {HEAD} eligible\r\n"

    def get(self, path):
        return copy.deepcopy({
            "/actions/runs/1": self.run,
            "/actions/runs/1/attempts/1/jobs?per_page=100": dict(total_count=1, jobs=[self.job]),
            "/actions/jobs/101/logs": self.logs,
        }[path])

    def read(self):
        return a.evidence(self.get, 1, REV, "rusty_mill", KEY)

    def test_only_first_attempt_on_approved_trigger(self):
        for trigger in a.WORKFLOWS:
            self.setup_run(trigger)
            row, confirm = self.read()
            self.assertEqual(row, sample(trigger=trigger))
            self.assertTrue(confirm())
            self.run["run_attempt"] = 2
            self.assertFalse(confirm())

    def test_untrusted_or_failed_evidence(self):
        for update in (dict(run_attempt=2), dict(conclusion="failure"), dict(head_sha=HEAD),
                       dict(actor={}), dict(triggering_actor={}), dict(display_title="wrong"),
                       dict(workflow_id=3), dict(path="wrong"), dict(repository={})):
            self.setup_run()
            self.run.update(update)
            with self.assertRaises(ValueError):
                self.read()
        self.setup_run()
        self.job["steps"][-1]["conclusion"] = "skipped"
        with self.assertRaises(ValueError):
            self.read()

    def test_missing_duplicate_or_wrong_report(self):
        self.setup_run()
        for logs in ("", self.logs * 2, self.logs.replace(HEAD, REV), self.logs.replace("42 ", "43 ")):
            self.logs = logs
            with self.assertRaises(ValueError):
                self.read()

    def test_cli_json_get_never_allows_escape_sequences(self):
        with patch.object(a.subprocess, "check_output", return_value=b'{"id":1}') as call:
            self.assertEqual(a.get("/actions/runs/1"), {"id": 1})
            call.assert_called_once_with(
                ["gh", "api", "--hostname", "github.com", "--method", "GET", a.ROOT + "/actions/runs/1"],
                timeout=30, stderr=a.subprocess.DEVNULL)

    def test_cli_captured_logs_on_legacy_and_current_clients(self):
        path = "/actions/jobs/101/logs"
        data = b"\x1b[32mline\r\n"
        for help_text, flags in [(b"--method GET", []),
                                 (b"  --allow-escape-sequences  Allow", ["--allow-escape-sequences"])]:
            with patch.object(a.subprocess, "check_output", side_effect=[help_text, data]) as call:
                self.assertEqual(a.get(path), data.decode())
                self.assertEqual(call.call_count, 2)
                self.assertEqual(call.call_args_list[0].args[0], ["gh", "api", "--help"])
                call.assert_called_with(
                    ["gh", "api", "--hostname", "github.com", "--method", "GET", *flags, a.ROOT + path],
                    timeout=30, stderr=a.subprocess.DEVNULL)

    def test_requires_named_protected_branch(self):
        for fields in [dict(name="other", protected=True), dict(name=a.BRANCH, protected=False),
                       dict(name=a.BRANCH, protected=1), {}]:
            with patch.object(a, "get", return_value=dict(commit=dict(sha=REV), **fields)):
                with self.assertRaises(ValueError):
                    a.protected_tip()

    def test_rejects_mismatched_enrollment(self):
        document = dict(type="file", path="queue/repositories.json", encoding="base64",
                        content=base64.b64encode(a.CONFIG.read_bytes() + b" ").decode())
        with patch.object(a, "get", return_value=document) as get:
            with self.assertRaises(ValueError):
                a.enrolled_profiles(REV)
            get.assert_called_once_with(f"/contents/queue/repositories.json?ref={REV}")

    def test_job_attempt_must_be_integer_one_if_present(self):
        self.setup_run()
        for attempt in (True, 2, None, "1"):
            self.job["run_attempt"] = attempt
            with self.assertRaises(ValueError):
                self.read()

    def test_collect_end_to_end(self):
        self.setup_run()
        target = f"{REV}:{KEY[0]}:42:{HEAD}"
        with tempfile.TemporaryDirectory() as tmp, patch.object(a, "DIRECTORY", Path(tmp) / "ledger"):
            with patch.object(a.sys, "argv", ["collector", "init"]):
                a.main()

            def fetch(path):
                if path == f"/branches/{a.BRANCH}":
                    return dict(name=a.BRANCH, protected=True, commit=dict(sha=REV))
                if path == f"/contents/queue/repositories.json?ref={REV}":
                    return dict(type="file", path="queue/repositories.json", encoding="base64",
                                content=base64.encodebytes(a.CONFIG.read_bytes()).decode())
                return self.get(path)

            with patch.object(a.sys, "argv", ["collector", "collect", "1", target]), \
                    patch.object(a, "get", side_effect=fetch), patch("builtins.print") as output:
                a.main()
                self.assertIn('"decision": "would_enqueue"', output.call_args.args[0])
                a.main()
                self.assertIn('"decision": "duplicate"', output.call_args.args[0])

    def test_read_only_workflows(self):
        root = a.CONFIG.parents[1]
        for path in [w[1] for w in a.WORKFLOWS.values()] + [".github/workflows/dottius-queue.yml"]:
            text = (root / path).read_text()
            for forbidden in ("write", "POLICY_GRANT", "enqueue"):
                self.assertNotIn(forbidden, text)
            for scope in ("contents", "pull-requests", "merge-queues", "checks", "actions"):
                self.assertIn(f"permission-{scope}: read", text)
            if path.endswith("-queue.yml"):
                continue
            for required in ("QUEUE_MODE: observe", "vars.DOTTIUS_ADMISSION_MODE",
                             "vars.DOTTIUS_ADMISSION_TARGET", "python3 -m scripts.dottius_observe revoke",
                             "if: always() && steps.app.outputs.token != ''"):
                self.assertIn(required, text)
