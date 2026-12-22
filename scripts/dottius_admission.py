"""Collect reporting-only evidence from either observer into one private SQLite ledger."""
import argparse
import base64
import json
import os
import re
import sqlite3
import stat
import subprocess
import sys
from contextlib import closing
from pathlib import Path

from scripts.dottius_queue import CONFIG, report_target
from scripts.dottius_transport import BRANCH, HOST_ID, ROOT, STEPS, matches, require
from scripts.dottius_webhook import unique_object

# This database is deliberately separate from the webhook inbox and from CI runners.
DIRECTORY = Path.home() / ".local/share/dottius-admission"
BOT = 371449122
WORKFLOWS = {
    "repository_dispatch": (461423816, ".github/workflows/dottius-observe.yml"),
    "schedule": (460744292, ".github/workflows/dottius-scheduled.yml"),
}
SCAN, CLEANUP = STEPS[-2:]
SCHEMA = """
BEGIN IMMEDIATE;
CREATE TABLE reports(
    run_id INTEGER NOT NULL, job_id INTEGER NOT NULL, trigger TEXT NOT NULL,
    revision TEXT NOT NULL, repo_id INTEGER NOT NULL, pr INTEGER NOT NULL, head TEXT NOT NULL,
    verdict TEXT NOT NULL CHECK(verdict IN ('eligible','blocked','absent','incomplete')),
    collected_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(run_id,repo_id), UNIQUE(job_id),
    UNIQUE(run_id,repo_id,pr,head)
);
CREATE TABLE reservations(
    repo_id INTEGER NOT NULL, pr INTEGER NOT NULL, head TEXT NOT NULL,
    run_id INTEGER NOT NULL, state TEXT NOT NULL CHECK(state IN ('reserved','reported')),
    PRIMARY KEY(repo_id,pr,head),
    FOREIGN KEY(run_id,repo_id,pr,head) REFERENCES reports(run_id,repo_id,pr,head)
);
PRAGMA user_version=1;
COMMIT;
"""


def ledger(directory, *, initialize=False):
    path = directory / "reports.db"
    if initialize:
        directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    parent = directory.lstat()
    require(directory.resolve(strict=True) == directory and parent.st_uid == os.getuid()
            and parent.st_mode == stat.S_IFDIR | 0o700)
    if initialize:
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    info = path.lstat()
    require(info.st_uid == os.getuid() and info.st_nlink == 1
            and info.st_mode == stat.S_IFREG | 0o600)
    db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=5)
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        if initialize:
            db.executescript(SCHEMA)
        require(db.execute("PRAGMA user_version").fetchone() == (1,))
        require(db.execute("PRAGMA quick_check").fetchall() == [("ok",)])
        require(not db.execute("PRAGMA foreign_key_check").fetchall())
        return db
    except BaseException:
        db.close()
        raise


def record(db, evidence, confirm):
    """Persist before the final evidence check. Never steal an interrupted reservation."""
    run, _, _, _, repo, pr, head, verdict = evidence
    key = (repo, pr, head)
    with db:
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute("""SELECT run_id,job_id,trigger,revision,repo_id,pr,head,verdict
                                 FROM reports WHERE run_id=? AND repo_id=?""", (run, repo)).fetchone()
        if existing:
            require(existing == evidence)
        else:
            db.execute("""INSERT INTO reports(run_id,job_id,trigger,revision,repo_id,pr,head,verdict)
                          VALUES (?,?,?,?,?,?,?,?)""", evidence)
        current = db.execute("""SELECT state FROM reservations
                                WHERE repo_id=? AND pr=? AND head=?""", key).fetchone()
        if current == ("reserved",):
            return "reconcile"
        if verdict != "eligible":
            return verdict
        if current:
            require(current == ("reported",))
            return "duplicate"
        require(not existing)
        db.execute("INSERT INTO reservations VALUES (?,?,?,?,'reserved')", (*key, run))
    # No database lock during network I/O. A crash or changed run leaves 'reserved'.
    require(confirm())
    with db:
        changed = db.execute("""UPDATE reservations SET state='reported'
                                WHERE repo_id=? AND pr=? AND head=? AND run_id=? AND state='reserved'""",
                             (*key, run))
        require(changed.rowcount == 1)
    return "would_enqueue"


def get(path):
    command = ["gh", "api", "--hostname", "github.com", "--method", "GET"]
    if path.endswith("/logs"):
        # Recent gh guards even piped text containing ANSI. Never display raw logs.
        help_text = subprocess.check_output(["gh", "api", "--help"], timeout=10, stderr=subprocess.DEVNULL)
        if b"--allow-escape-sequences" in help_text.split():
            command.append("--allow-escape-sequences")
    raw = subprocess.check_output(command + [ROOT + path], timeout=30, stderr=subprocess.DEVNULL)
    if path.endswith("/logs"):
        return raw.decode("utf-8", errors="replace")
    return json.loads(raw, object_pairs_hook=unique_object)


def protected_tip():
    branch = get(f"/branches/{BRANCH}")
    require(matches(branch, name=BRANCH, protected=True))
    revision = branch["commit"]["sha"]
    require(re.fullmatch("[0-9a-f]{40}", revision))
    return revision


def enrolled_profiles(revision):
    path = "queue/repositories.json"
    document = get(f"/contents/{path}?ref={revision}")
    require(matches(document, type="file", path=path, encoding="base64"))
    raw = CONFIG.read_bytes()
    require(base64.b64decode(document["content"].replace("\n", ""), validate=True) == raw)
    return json.loads(raw, object_pairs_hook=unique_object)


def evidence(get, run_id, revision, name, key):
    repo, pr, head = key
    path = f"/actions/runs/{run_id}"
    run = get(path)
    trigger = run["event"]
    workflow, filename = WORKFLOWS[trigger]
    require(matches(run, id=run_id, run_attempt=1, workflow_id=workflow, path=filename,
                    head_sha=revision, head_branch=BRANCH, status="completed", conclusion="success")
            and matches(run["repository"], id=HOST_ID, full_name="Rusty-Mill/.github"))
    if trigger == "repository_dispatch":
        require(all(matches(run[k], id=BOT, type="Bot") for k in ("actor", "triggering_actor"))
                and re.fullmatch(f"dottius-observe-v1 {repo} [1-9][0-9]*", run["display_title"]))
        expected = "observe"
        required_steps = STEPS
    else:
        expected = f"queue ({name})"
        required_steps = ("Mint token limited to the enrolled target", SCAN, CLEANUP)
    jobs = get(path + "/attempts/1/jobs?per_page=100")
    require(isinstance(jobs["jobs"], list) and len(jobs["jobs"]) <= 100
            and matches(jobs, total_count=len(jobs["jobs"])))
    job, = [j for j in jobs["jobs"] if j["name"] == expected]
    require(matches(job, run_id=run_id, head_sha=revision, status="completed", conclusion="success")
            and ("run_attempt" not in job or matches(job, run_attempt=1))
            and type(job["id"]) is int and job["id"] > 0)
    steps = [s for s in job["steps"] if s["name"] in required_steps]
    require(tuple(s["name"] for s in steps) == required_steps
            and all(matches(s, status="completed", conclusion="success") for s in steps))
    # Never forward logs, untrusted PR text, credentials or exceptions to output or SQLite.
    logs = get(f"/actions/jobs/{job['id']}/logs")
    marker, = re.findall(r"(?m)^[0-9T:.\-]+Z dottius-report-v1 ([^\r\n]*)\r?$", logs)
    result = re.fullmatch(f"{repo} {pr} {head} (eligible|blocked|absent|incomplete)", marker)
    require(result is not None)
    row = (run_id, job["id"], trigger, revision, *key, result[1])
    return row, lambda: get(path) == run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init")
    collect = commands.add_parser("collect")
    collect.add_argument("run_id", type=int)
    collect.add_argument("target", help="hostSHA:repositoryID:PR:headSHA")
    args = parser.parse_args()
    with closing(ledger(DIRECTORY, initialize=args.command == "init")) as db:
        if args.command == "init":
            return
        require(args.run_id > 0)
        revision = protected_tip()
        profiles = enrolled_profiles(revision)
        env = dict(GITHUB_SHA=revision, ADMISSION_MODE="report", ADMISSION_TARGET=args.target)
        (name, profile, target), = [(name, p, t) for name, p in profiles.items()
                                    if (t := report_target(env, p))]
        key = (profile["id"], *target)
        row, confirm = evidence(get, args.run_id, revision, name, key)
        decision = record(db, row, lambda: confirm() and protected_tip() == revision)
        print(json.dumps(dict(report_only=True, run=args.run_id, key=key, decision=decision)))
        if decision == "reconcile":
            return 1


if __name__ == "__main__":
    os.umask(0o077)
    try:
        sys.exit(main())
    except (OSError, subprocess.SubprocessError, sqlite3.Error, ValueError, TypeError, KeyError, IndexError):
        sys.exit("Report unavailable. Inspect evidence and reservations. No queue operation.")
