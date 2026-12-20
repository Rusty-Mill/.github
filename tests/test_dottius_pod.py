import os
import tempfile
from unittest.mock import patch
from scripts.dottius_webhook import PodInbox
from scripts.dottius_dispatcher import Dispatcher
import configparser
import unittest
from pathlib import Path

DEPLOY = Path(__file__).resolve().parents[1] / "deploy"


def unit(name):
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read(DEPLOY / name)
    return cfg


class PodTests(unittest.TestCase):
    def test_single_rootless_pod(self):
        pod = unit("dottius-observe.pod")["Pod"]
        self.assertEqual(pod["PublishPort"], "127.0.0.1:9387:9387")
        self.assertEqual(pod["ExitPolicy"], "continue")
        for name in ("receiver", "worker"):
            container = unit(f"dottius-{name}.container")["Container"]
            self.assertEqual(container["Pod"], "dottius-observe.pod")
            self.assertNotIn("PublishPort", container)
            self.assertEqual(container["Volume"],
                             "%h/.local/share/dottius-inbox:/var/lib/dottius-observe:rw,z")
            self.assertTrue(container.getboolean("ReadOnly"))
            self.assertEqual(container["DropCapability"], "all")
            self.assertEqual(container["Group"], "10000")

    def test_credential_separation(self):
        for name, uid, key, target in (("worker", "10002", "dispatcher", "dispatcher.pem"),
                                      ("receiver", "10001", "webhook", "webhook.secret")):
            container = unit(f"dottius-{name}.container")["Container"]
            self.assertEqual(container["User"], uid)
            self.assertEqual(container["Secret"],
                             f"dottius-{key},target={target},uid={uid},gid=10000,mode=0400")
        self.assertFalse(unit("dottius-worker.container")["Container"].getboolean("StartWithPod"))
        self.assertEqual(unit("dottius-worker.timer")["Timer"]["OnUnitInactiveSec"], "15s")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "inbox.db"
        self.db.parent.chmod(0o2770)
        self.enterContext(patch.object(PodInbox, "path_on_disk", self.db))
        self.enterContext(patch.object(PodInbox, "owner", (os.getuid(), os.getgid())))

    def test_shared_inbox_survives_restart(self):
        self.db.touch()
        self.db.chmod(0o660)
        receiver = PodInbox()
        receiver.record("delivery", b"body", "rusty_mill", 0)
        worker = Dispatcher(PodInbox(), lambda *_: 204)
        self.assertEqual(worker.dispatch(15, mode="observe", manual="false"),
                         [("rusty_mill", 1, "accepted")])
        restarted = Dispatcher(PodInbox(), lambda *_: self.fail("duplicate dispatch"))
        self.assertEqual(restarted.dispatch(16, mode="observe", manual="false"), [])
        self.assertTrue(restarted.complete_verified(worker.ids["rusty_mill"], 1,
                                                    success=True, run_created=16))
        self.assertFalse(receiver.ready(17))
        self.assertEqual(self.db.stat().st_mode & 0o777, 0o660)

    def test_never_create_or_replace_shared_state(self):
        with self.assertRaises(FileNotFoundError):
            PodInbox()
        self.assertFalse(self.db.exists())
        self.db.touch()
        for mode in (0o640, 0o644, 0o666):
            self.db.chmod(mode)
            with self.assertRaises(PermissionError):
                PodInbox()
        self.db.chmod(0o660)
        with patch.object(PodInbox, "owner", (os.getuid(), os.getgid()+1)):
            with self.assertRaises(PermissionError):
                PodInbox()
        other = self.db.rename(self.db.with_suffix(".other"))
        self.db.symlink_to(other)
        with self.assertRaises(PermissionError):
            PodInbox()
        self.assertEqual(other.read_bytes(), b"")
