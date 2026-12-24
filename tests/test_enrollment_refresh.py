import base64
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "scripts")] + sys.path):
    import enrollment_refresh as er


class Refresh(unittest.TestCase):
    def setUp(self):
        self.files = {p: (ROOT / p).read_text(encoding="utf-8") for p in (er.REG, er.DOC)}
        self.registry = json.loads(self.files[er.REG])
        self.repo = next(iter(self.registry))
        self.live = {n: p["required_checks"][0]["workflow_blob"]
                     for n, p in self.registry.items()}
        self.live[self.repo] = "a" * 40
        self.writes = []
        self.open = []
        self.refs = []
        self.state = "active"
        self.head = "b" * 40
        self.base = "c" * 40
        self.tip = "d" * 40
        self.proposed = {}

    def api(self, path, data=None):
        if data is not None:
            self.writes.append((path, data))
            if path == er.HOST + "/git/trees":
                self.proposed = {e["path"]: e["content"] for e in data["tree"]}
                return {"sha": "e" * 40}
            if path == er.HOST + "/git/commits":
                return {"sha": self.head}
            if path == er.HOST + "/git/refs":
                self.refs.append(data)
                return {"ref": data["ref"], "object": {"sha": self.head}}
            if path == er.HOST + "/pulls":
                return self.api(er.HOST + "/pulls/1")
            self.fail(path)
        name = path.split("/")[2]
        host = name == ".github"
        ident = 1311273707 if host else self.registry[name]["id"]
        branch = er.BASE if host else "main"
        if path.count("/") == 2:
            return dict(id=ident, full_name=path[6:], owner={"id": er.OWNER_ID},
                        default_branch=branch, archived=False, disabled=False)
        if "/branches/" in path:
            return dict(name=branch, protected=True, commit={"sha": self.base if host else self.tip})
        if "/contents/" in path:
            key, ref = path.split("/contents/")[1].split("?ref=")
            if host:
                content = (self.files if ref == self.base else self.proposed)[key]
                return dict(type="file", encoding="base64",
                            content=base64.b64encode(content.encode()).decode())
            return dict(type="file", path=key, sha=self.live[name])
        if "/actions/workflows/" in path:
            return dict(id=int(path.split("/")[-1]), state=self.state,
                        path=self.registry[name]["required_checks"][0]["workflow_path"])
        if "/git/commits/" in path:
            return dict(sha=self.base, tree={"sha": "f" * 40}, parents=[{"sha": self.base}])
        if "/git/matching-refs/" in path:
            return self.refs
        if "/pulls?" in path:
            return self.open
        if path.endswith(("/files", "/files?per_page=100")):
            return [dict(filename=p, status="modified") for p in self.files]
        if path.endswith("/pulls/1"):
            return dict(state="open", number=1, draft=True, changed_files=2,
                        head=dict(sha=self.head, repo={"id": 1311273707}),
                        base=dict(sha=self.base, ref=er.BASE))
        self.fail(path)

    def test_read_only(self):
        with self.assertRaises(er.Refused):
            er.run(self.api)
        self.assertFalse(self.writes)

    def test_clean_and_wrong_base(self):
        self.live[self.repo] = self.registry[self.repo]["required_checks"][0]["workflow_blob"]
        er.run(self.api, True)
        er.run(self.api, reviewed=self.base)
        with self.assertRaises(er.Refused):
            er.run(self.api, reviewed=self.head)
        self.assertFalse(self.writes)

    def test_exact_draft_and_recheck(self):
        er.run(self.api, True)
        self.assertEqual([p for p, _ in self.writes], [er.HOST + "/" + p for p in
                         ("git/trees", "git/commits", "git/refs", "pulls")])
        self.assertIs(self.writes[-1][1]["draft"], True)
        self.assertEqual(set(self.proposed), set(self.files))
        self.registry[self.repo]["required_checks"][0]["workflow_blob"] = "a" * 40
        self.assertEqual(json.loads(self.proposed[er.REG]), self.registry)
        self.tip = "7" * 40
        er.verify_candidate(self.api, 1, self.head)
        self.live[self.repo] = "8" * 40
        with self.assertRaises(er.Refused):
            er.verify_candidate(self.api, 1, self.head)
        self.assertEqual(len(self.writes), 4)

    def test_manual_proposal_blocks_duplicate(self):
        self.open = [dict(number=1, head={"ref": "manual"})]
        er.run(self.api, True)
        self.assertFalse(self.writes)

    def test_orphan_branch(self):
        self.refs = [{}]
        with self.assertRaises(er.Refused):
            er.run(self.api, True)
        self.assertFalse(self.writes)

    def test_disabled_workflow(self):
        self.state = "disabled_manually"
        with self.assertRaises(er.Refused):
            er.run(self.api, True)
        self.assertFalse(self.writes)

    def test_missing_link(self):
        self.files[er.DOC] = ""
        with self.assertRaises(er.Refused):
            er.run(self.api, True)
        self.assertFalse(self.writes)

    def test_concurrent_change(self):
        def race(path, data=None):
            if path.endswith("/git/commits"):
                self.live[self.repo] = "9" * 40
            return self.api(path, data)
        with self.assertRaises(er.Refused):
            er.run(race, True)
        self.assertEqual(len(self.writes), 2)

    def test_ambiguous_write_not_repeated(self):
        def timeout(path, data=None):
            result = self.api(path, data)
            if path.endswith("/git/refs"):
                raise TimeoutError
            return result
        with self.assertRaises(TimeoutError):
            er.run(timeout, True)
        self.assertEqual(len(self.refs), 1)
        self.assertEqual(len(self.writes), 3)

    def test_forbidden_write(self):
        with self.assertRaises(er.Refused):
            er.github(er.HOST + "/pulls/1/merge", {})

    def test_both_targets_drift(self):
        for name in self.live:
            self.live[name] = "2" * 40
        er.run(self.api, True)
        for profile in json.loads(self.proposed[er.REG]).values():
            self.assertEqual(profile["required_checks"][0]["workflow_blob"], "2" * 40)
        self.assertEqual(len(self.writes), 4)

    def test_changed_candidate(self):
        er.run(self.api, True)
        self.proposed[er.REG] += " "
        with self.assertRaises(er.Refused):
            er.verify_candidate(self.api, 1, self.head)

    def test_separate_credentials(self):
        with patch.dict(er.os.environ, {"ENROLL_READ": "reader", "ENROLL_HOST_WRITE": "writer"}), \
                patch.object(er.subprocess, "run") as request:
            request.return_value.returncode = 0
            request.return_value.stdout = "{}"
            er.github(er.HOST)
            self.assertEqual(request.call_args.kwargs["env"]["GH_TOKEN"], "reader")
            er.github(er.HOST + "/pulls", {"draft": True})
            env = request.call_args.kwargs["env"]
            self.assertEqual(env["GH_TOKEN"], "writer")
            self.assertNotIn("ENROLL_READ", env)
