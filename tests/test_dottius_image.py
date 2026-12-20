"""Exercise the real preflight with a local fake Podman, without launching containers."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIGEST = "sha256:" + "a" * 64
IMAGE = "localhost/dottius-observe@" + DIGEST
TAG = "localhost/dottius-observe:reviewed"


class ImagePinTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        (self.home / ".local/share").mkdir(parents=True)
        self.out = self.home / "quadlets"
        self.tag = self.home / "tag"
        self.tag.write_text(DIGEST)
        for name, script in {
            "id": "echo 1000",
            "podman": """
case "$1" in
    info) echo true ;;
    image)
        test "$2" = inspect
        test "$5" = "$EXPECTED"
        echo "$INSPECT"
        # Move the old tag immediately after inspection, before any run.
        echo "$OTHER" > "$HOME/tag" ;;
    unshare) : ;;
    run)
        cat >/dev/null
        echo "$*" >> "$HOME/runs"
        test "$FAIL_RUN" = no ;;
    *) exit 1 ;;
esac"""
        }.items():
            path = self.home / name
            path.write_text("#!/bin/sh\nset -eu\n" + script + "\n")
            path.chmod(0o700)

    def preflight(self, digest=DIGEST, inspect=DIGEST, fail="no"):
        env = dict(HOME=str(self.home), PATH=f"{self.home}:/usr/bin:/bin",
                   EXPECTED=IMAGE, INSPECT=inspect, OTHER="sha256:" + "b"*64, FAIL_RUN=fail)
        return subprocess.run(["sh", "deploy/test-inbox.sh", digest, self.out],
                              cwd=ROOT, env=env, timeout=10, capture_output=True)

    def test_retag_between_inspection_and_launch(self):
        result = self.preflight()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotEqual(self.tag.read_text().strip(), DIGEST)
        runs = (self.home / "runs").read_text().splitlines()
        self.assertEqual(len(runs), 3)
        for run in runs:
            self.assertIn("--pull=never", run.split())
            self.assertEqual(run.split()[-3:], [IMAGE, "python3", "-"])
        for role in ("receiver", "worker"):
            lines = (self.out / f"dottius-{role}.container").read_text().splitlines()
            self.assertEqual([s for s in lines if s.startswith("Image=")], ["Image=" + IMAGE])
            self.assertIn("Pull=never", lines)
            self.assertNotIn(TAG, "\n".join(lines))

    def test_no_output_on_bad_pin_missing_evidence_or_failed_smoke(self):
        for args in [(TAG,), (DIGEST[:-1],), (DIGEST + "\n",), (DIGEST, ""),
                     (DIGEST, "sha256:" + "b"*64), (DIGEST, DIGEST, "yes")]:
            with self.subTest(args=args):
                self.assertNotEqual(self.preflight(*args).returncode, 0)
                self.assertFalse(self.out.exists())
