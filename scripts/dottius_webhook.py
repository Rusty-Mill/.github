"""Offline organization webhook adapter. The only output is a local scan request."""
import hashlib
import hmac
import json
import re
import sqlite3
import stat
import time
from contextlib import closing
from pathlib import Path

from scripts.dottius_queue import CONFIG, OWNER, OWNER_ID, read_inputs

MAX_BODY = 2 * 1024 * 1024
RETENTION = 7 * 86400
WINDOW = 15
DELIVERY = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.ASCII)
ACTIONS = {
    "pull_request": {"opened", "reopened", "synchronize", "edited", "labeled", "unlabeled",
                     "ready_for_review", "converted_to_draft", "closed", "dequeued"},
    "pull_request_review": {"submitted", "edited", "dismissed"},
    "pull_request_review_thread": {"resolved", "unresolved"},
    "pull_request_review_comment": {"created", "edited", "deleted"},
    "issue_comment": {"created", "edited", "deleted"},
    "workflow_run": {"completed"},
    "merge_group": {"checks_requested", "destroyed"},
}


def reject_constant(value):
    raise ValueError("Invalid JSON constant")


def unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return result


def target(event, data, profiles):
    """Map hints to a trusted registry name. Never copy PR content into a request."""
    if not isinstance(data, dict):
        raise ValueError("Expected JSON object")
    if event != "push" and event not in ACTIONS:
        return None
    repo = data["repository"]
    name = repo["name"]
    if name not in profiles:
        return None
    profile = profiles[name]
    if (repo["full_name"] != f"{OWNER}/{name}" or type(repo["owner"]["id"]) is not int
            or repo["owner"]["id"] != OWNER_ID or type(data["organization"]["id"]) is not int
            or data["organization"]["id"] != OWNER_ID or type(repo["id"]) is not int
            or repo["id"] != profile["id"]):
        raise ValueError("Repository identity mismatch")
    branch = "refs/heads/" + profile["default_branch"]
    if event == "push":
        return name if data["ref"] == branch and data["deleted"] is False else None
    if data["action"] not in ACTIONS[event]:
        return None
    if event == "workflow_run":
        run = data["workflow_run"]
        ids = {check["workflow_id"] for check in profile["required_checks"]}
        if (run["event"] != "pull_request" or run["status"] != "completed"
                or type(run["workflow_id"]) is not int or run["workflow_id"] not in ids):
            return None
    elif event == "merge_group":
        if data["merge_group"]["base_ref"] != branch:
            return None
    else:
        if event == "issue_comment":
            pr = data["issue"]
            if not isinstance(pr.get("pull_request"), dict):
                return None
        else:
            pr = data["pull_request"]
        if type(pr["number"]) is not int or pr["number"] <= 0:
            raise ValueError("Invalid PR")
    return name


class Inbox:
    """One durable pending scan per repository, with a fixed coalescing window."""

    def __init__(self, path):
        self.path = path
        with closing(self.connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS deliveries(
                    generation INTEGER PRIMARY KEY AUTOINCREMENT,
                    id TEXT UNIQUE NOT NULL, digest BLOB NOT NULL, received INTEGER NOT NULL);
                CREATE INDEX IF NOT EXISTS expiry ON deliveries(received);
                CREATE TABLE IF NOT EXISTS pending(
                    repo TEXT PRIMARY KEY, generation INTEGER NOT NULL, due INTEGER NOT NULL);
            """)

    def connect(self):
        return sqlite3.connect(self.path, timeout=2)

    def record(self, delivery, body, name, now):
        digest = hashlib.sha256(body).digest()
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM deliveries WHERE received < ?", (now - RETENTION,))
            row = db.execute("SELECT digest FROM deliveries WHERE id=?", (delivery,)).fetchone()
            if row:
                if row[0] != digest:
                    raise ValueError("Delivery ID reused with different body")
                return False
            insert = db.execute("INSERT INTO deliveries(id,digest,received) VALUES (?,?,?)",
                                (delivery, digest, now))
            # Never postpone the oldest pending scan during sustained activity.
            db.execute("""INSERT INTO pending VALUES (?,?,?)
                          ON CONFLICT(repo) DO UPDATE SET generation=excluded.generation""",
                       (name, insert.lastrowid, now + WINDOW))
        return True

    def ready(self, now):
        with closing(self.connect()) as db:
            return db.execute("SELECT repo,generation FROM pending WHERE due<=? ORDER BY due,repo",
                              (now,)).fetchall()

    def acknowledge(self, name, generation):
        # A newer event arriving during evaluation must survive the previous acknowledgement.
        with closing(self.connect()) as db, db:
            return db.execute("DELETE FROM pending WHERE repo=? AND generation=?",
                              (name, generation)).rowcount == 1


class PodInbox(Inbox):
    """Open the pre-provisioned shared database without creating a replacement."""

    path_on_disk = Path("/var/lib/dottius-observe/inbox.db")
    owner = (10001, 10000)

    def __init__(self):
        super().__init__(self.path_on_disk)

    def connect(self):
        directory = self.path.parent.lstat()
        database = self.path.lstat()
        if (directory.st_mode != (stat.S_IFDIR | 0o2770)
                or database.st_mode != (stat.S_IFREG | 0o660)
                or database.st_nlink != 1
                or any((entry.st_uid, entry.st_gid) != self.owner
                       for entry in (directory, database))):
            raise PermissionError("Unsafe shared inbox ownership or permissions")
        return sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=2)


class Receiver:
    """WSGI callable for offline requests. No socket, GitHub credential or dispatch client."""

    def __init__(self, secret, inbox, clock=time.time):
        if not isinstance(secret, bytes) or not secret:
            raise ValueError("Webhook secret required")
        self.secret, self.inbox, self.clock = secret, inbox, clock
        self.profiles = json.loads(CONFIG.read_text(), object_pairs_hook=unique_object)
        for name in self.profiles:
            read_inputs({"MODE": "verify_installation", "TARGET_REPO": name}, self.profiles)

    def receive(self, env):
        if env.get("REQUEST_METHOD") != "POST":
            return "405 Method Not Allowed"
        if env.get("CONTENT_TYPE", "").partition(";")[0].strip().lower() != "application/json":
            return "415 Unsupported Media Type"
        size = env.get("CONTENT_LENGTH", "")
        if not re.fullmatch("[0-9]{1,10}", size):
            return "411 Length Required"
        if int(size) > MAX_BODY:
            return "413 Payload Too Large"
        body = env["wsgi.input"].read(int(size))
        if len(body) != int(size):
            return "400 Bad Request"
        signature = env.get("HTTP_X_HUB_SIGNATURE_256", "")
        expected = "sha256=" + hmac.digest(self.secret, body, "sha256").hex()
        if not signature.isascii() or not hmac.compare_digest(expected, signature):
            return "403 Forbidden"
        delivery = env["HTTP_X_GITHUB_DELIVERY"].lower()
        if not DELIVERY.fullmatch(delivery):
            return "400 Bad Request"
        data = json.loads(body.decode("utf-8"), object_pairs_hook=unique_object,
                          parse_constant=reject_constant)
        name = target(env["HTTP_X_GITHUB_EVENT"], data, self.profiles)
        if name is None:
            return "204 No Content"
        fresh = self.inbox.record(delivery, body, name, int(self.clock()))
        return "202 Accepted" if fresh else "204 No Content"

    def __call__(self, environ, start_response):
        try:
            status = self.receive(environ)
        except (KeyError, ValueError, TypeError, AttributeError, RecursionError):
            status = "400 Bad Request"
        except (OSError, sqlite3.Error):
            status = "503 Service Unavailable"
        headers = [("Allow", "POST")] if status.startswith("405") else []
        if status != "204 No Content":
            headers.extend([("Content-Type", "text/plain"), ("Content-Length", "0")])
        start_response(status, headers)
        return []
