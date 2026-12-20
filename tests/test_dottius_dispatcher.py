import sqlite3
from contextlib import closing
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

from scripts.dottius_dispatcher import Dispatcher
from scripts.dottius_webhook import Inbox


class DispatchTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "inbox"
        self.inbox = Inbox(self.path)
        self.post = Mock(return_value=204)
        self.worker = Dispatcher(self.inbox, self.post)
        self.inbox.record("a", b"untrusted", "rusty_mill", 100)

    def poll(self, now=115):
        return self.worker.dispatch(now, mode="observe", manual="false")

    def test_controls_and_payload(self):
        for mode, manual in (("enqueue", "false"), ("observe", "true"), ("observe", None),
                             (None, "false"), ("off", "false")):
            self.assertEqual(self.worker.dispatch(115, mode=mode, manual=manual), [])
        self.assertEqual(self.poll(114), [])
        self.assertEqual(self.poll(), [("rusty_mill", 1, "accepted")])
        self.post.assert_called_once_with("/repos/Rusty-Mill/.github/dispatches", {
            "event_type": "dottius-observe-v1",
            "client_payload": {"repository_id": 1347460591, "generation": 1}})
        self.assertEqual(self.inbox.ready(115), [("rusty_mill", 1)])

    def test_restart_and_mismatched_receipts(self):
        self.poll()
        self.worker = Dispatcher(Inbox(self.path), self.post)
        for repo, generation, result in ((1315457231, 1, True), (1347460591, 2, True),
                                          (1347460591, True, True), (1347460591, 1, False)):
            self.assertFalse(self.worker.complete_verified(repo, generation, run_created=115, success=result))
        self.assertEqual(self.poll(), [])
        self.assertTrue(self.worker.complete_verified(1347460591, 1, run_created=115, success=True))
        self.assertFalse(self.worker.complete_verified(1347460591, 1, run_created=115, success=True))
        self.assertFalse(self.inbox.ready(115))
        self.assertEqual(self.post.call_count, 1)

    def test_new_generation_survives_completion(self):
        self.poll()
        self.inbox.record("b", b"hold", "rusty_mill", 116)
        self.assertFalse(self.poll(117))
        self.assertTrue(self.worker.complete_verified(1347460591, 1, run_created=115, success=True))
        self.assertEqual(self.poll(117), [("rusty_mill", 2, "accepted")])

    def test_uncertain_results_freeze_each_repo(self):
        self.inbox.record("b", b"body", "rusty-remind-me", 100)
        self.post.side_effect = [TimeoutError(), 503]
        self.assertEqual([item[2] for item in self.poll()], ["reconcile", "reconcile"])
        self.worker = Dispatcher(Inbox(self.path), self.post)
        self.assertFalse(self.poll(999))
        self.assertEqual(len(self.inbox.ready(999)), 2)

    def test_concurrent_claims(self):
        with ThreadPoolExecutor(6) as pool:
            results = list(pool.map(self.poll, [115] * 6))
        self.assertEqual(sum(map(len, results)), 1)
        self.post.assert_called_once()

    def test_unsupported_repository(self):
        self.inbox.record("b", b"body", ".github", 100)
        with self.assertRaises(ValueError):
            self.poll()
        self.post.assert_not_called()

    def test_stale_ready_snapshot_cannot_claim_new_generation(self):
        snapshot = self.inbox.ready(115)
        self.inbox.record("b", b"changed", "rusty_mill", 116)
        with patch.object(self.inbox, "ready", return_value=snapshot):
            self.assertFalse(self.poll(117))
        self.post.assert_not_called()
        self.assertEqual(self.poll(117), [("rusty_mill", 2, "accepted")])

    def test_completion_rolls_back_claim_on_storage_failure(self):
        self.poll()
        with closing(self.inbox.connect()) as db:
            db.execute("""CREATE TRIGGER fail_delete BEFORE DELETE ON pending
                          BEGIN SELECT RAISE(ABORT, 'storage failure'); END""")
            with self.assertRaises(sqlite3.IntegrityError):
                self.worker.complete_verified(1347460591, 1, run_created=115, success=True)
            db.execute("DROP TRIGGER fail_delete")
        self.worker = Dispatcher(Inbox(self.path), self.post)
        self.assertFalse(self.poll())
        self.post.assert_called_once()
        self.assertEqual(self.inbox.ready(115), [("rusty_mill", 1)])
        self.assertTrue(self.worker.complete_verified(1347460591, 1, run_created=115, success=True))

    def test_prior_schema_claim_requires_reconciliation(self):
        with closing(self.inbox.connect()) as db, db:
            db.execute("DROP TABLE observe_claims")
            db.execute("""CREATE TABLE observe_claims(
                repo TEXT PRIMARY KEY, repository_id INTEGER UNIQUE NOT NULL,
                generation INTEGER UNIQUE NOT NULL, claimed INTEGER NOT NULL)""")
            db.execute("INSERT INTO observe_claims VALUES ('rusty_mill',1347460591,1,115)")
        self.worker = Dispatcher(Inbox(self.path), self.post)
        self.assertFalse(self.worker.complete_verified(1347460591, 1, run_created=115, success=True))
        self.assertFalse(self.poll())
        self.assertTrue(self.inbox.ready(115))
