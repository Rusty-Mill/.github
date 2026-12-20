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
