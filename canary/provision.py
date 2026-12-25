"""Explicit offline provisioning primitives. Never called by the observer or launcher."""
import fcntl
import hashlib
import os
import sqlite3
import stat
from contextlib import closing, contextmanager

from canary import hive as h

LOCK = h.CONTROL / "writer.lock"
GRANT = h.CONTROL / "grant.json"
DB = h.LEDGER / "reports.db"
BACKUP = h.LEDGER / "before-canary.db"


def sync(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def no_grant():
    try:
        GRANT.lstat()
    except FileNotFoundError:
        return
    raise ValueError("Grant present")


def create_lock():
    """Separate root action. Never replace or repair a lock."""
    h.require(os.getuid() == os.geteuid() == 0)
    h.directory(h.CONTROL)
    no_grant()
    fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_WRONLY, 0o600)
    try:
        os.fchown(fd, 0, 1012)
        os.fchmod(fd, 0o640)
        os.fsync(fd)
        h.require(os.path.samestat(LOCK.lstat(), os.fstat(fd)))
    finally:
        os.close(fd)
    sync(h.CONTROL)


def schema(db):
    return db.execute("SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name").fetchall()


def validate(db, installed):
    h.require(db.execute("PRAGMA user_version").fetchone() == (1,))
    h.require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)])
    h.require(not db.execute("PRAGMA foreign_key_check").fetchall())
    with closing(sqlite3.connect(":memory:")) as model:
        model.executescript(h.admission.reports.SCHEMA)
        if installed:
            model.execute(h.admission.SCHEMA)
        h.require(schema(db) == schema(model))
    h.require(not db.execute("SELECT 1 FROM reservations WHERE state IS NOT 'reported'").fetchone())
    if installed:
        h.require(not db.execute("SELECT 1 FROM canary").fetchone())


def metadata():
    h.require(h.LEDGER.resolve(strict=True) == h.LEDGER)
    for path, mode in ((h.LEDGER, stat.S_IFDIR | 0o700), (DB, stat.S_IFREG | 0o600)):
        info = path.lstat()
        h.require(info.st_uid == os.geteuid() and info.st_mode == mode)
    h.require(info.st_nlink == 1)
    return info


@contextmanager
def guarded():
    h.require(os.getuid() == os.geteuid() == os.getgid() == os.getegid() == 1012)
    no_grant()
    identity = metadata()
    with h.protected_file(LOCK) as fd:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

        def recheck():
            no_grant()
            h.directory(h.CONTROL)
            h.trusted(LOCK.lstat(), stat.S_IFREG)
            h.require(os.path.samestat(LOCK.lstat(), os.fstat(fd))
                      and os.path.samestat(metadata(), identity))
        recheck()
        yield recheck


def open_db(writable=False):
    mode = "rw" if writable else "ro"
    db = sqlite3.connect(DB.as_uri() + "?mode=" + mode, uri=True, timeout=3)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA foreign_keys=ON")
        h.require(db.execute("PRAGMA journal_mode").fetchone() == ("delete",))
        if writable:
            db.execute("PRAGMA synchronous=FULL")
        else:
            db.execute("PRAGMA query_only=ON")
        return db
    except BaseException:
        db.close()
        raise


def ready():
    """Read-only structural check. Does not certify permission to enqueue."""
    with guarded() as recheck, closing(open_db()) as db:
        db.execute("BEGIN")
        validate(db, True)
        recheck()
        return True


def backup():
    # The caller holds BEGIN IMMEDIATE. A separate reader sees the same committed state.
    os.close(os.open(BACKUP, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600))
    with closing(open_db()) as source, closing(sqlite3.connect(
            BACKUP.as_uri() + "?mode=rw", uri=True)) as dest:
        source.backup(dest)
    sync(BACKUP)
    sync(h.LEDGER)
    return verify_backup()


def verify_backup():
    info = BACKUP.lstat()
    h.require(info.st_mode == stat.S_IFREG | 0o600 and info.st_uid == os.geteuid()
              and info.st_nlink == 1)
    with closing(sqlite3.connect(BACKUP.as_uri() + "?mode=ro", uri=True)) as saved:
        saved.execute("PRAGMA trusted_schema=OFF")
        validate(saved, False)
        with closing(open_db()) as original:
            for table in ("reports", "reservations"):
                query = "SELECT * FROM " + table + " ORDER BY rowid"
                h.require(saved.execute(query).fetchall() == original.execute(query).fetchall())
    h.require(os.path.samestat(info, BACKUP.lstat()))
    return hashlib.sha256(BACKUP.read_bytes()).hexdigest()


def migrate():
    """Add only the canonical empty slot table. Any interruption requires inspection."""
    with guarded() as recheck, closing(open_db(True)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        validate(db, False)
        checksum = backup()
        recheck()
        db.execute(h.admission.SCHEMA)
        validate(db, True)
        h.require(verify_backup() == checksum)
        recheck()
    h.require(ready())
    return checksum
