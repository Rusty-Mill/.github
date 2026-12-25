"""Hive launcher. No CLI, credential discovery, grant issuance or installed unit."""
import fcntl
import hashlib
import json
import os
import stat
import sys
import time
from dataclasses import dataclass, field
from typing import Callable
from contextlib import ExitStack, contextmanager
from pathlib import Path

from canary import admission
from scripts.dottius_dispatcher import positive
from scripts.dottius_observe import revoke
from scripts.dottius_transport import BRANCH, HOST_ID, ROOT, matches, request, require
from scripts.dottius_webhook import reject_constant, unique_object

CONTROL = Path("/etc/dottius-canary")
RELEASES = Path("/opt/dottius-canary")
LEDGER = Path("/home/dottius/.local/share/dottius-admission")
HOST_READ = {"contents": "read", "variables": "read"}
FILES = ("canary/hive.py", "canary/admission.py", "queue/repositories.json",
         "scripts/dottius_admission.py", "scripts/dottius_queue.py", "scripts/dottius_dispatcher.py",
         "scripts/dottius_webhook.py", "scripts/dottius_transport.py", "scripts/dottius_observe.py")


LIVE_ENABLED = False  # No runtime override. Requires a separately reviewed source change.


@dataclass(frozen=True)
class AppSigner:
    """Identity from protected configuration. sign returns a fresh, short-lived App JWT."""
    app_id: int
    installation: int
    sign: Callable[[], str] = field(repr=False)


def qualified_signers(host, target, installation):
    """Validate each credential against GitHub immediately before its token request."""
    policy = admission.policy
    for item in (host, target):
        require(type(item) is AppSigner and positive(item.app_id)
                and positive(item.installation) and callable(item.sign))
    require(positive(installation) and host.installation == installation
            and installation != 195236441 and host.installation != target.installation
            and host.app_id != target.app_id and host.sign is not target.sign
            and str(target.installation) == policy.INSTALLATION_ID)

    def checked(item, expected, host_role):
        def issue():
            try:
                jwt = item.sign()
                require(type(jwt) is str and jwt.isascii() and jwt.isprintable()
                        and jwt.strip() == jwt and 0 < len(jwt) <= 8192)
                code, doc = request("GET", f"/app/installations/{item.installation}", jwt)
                require(code == 200 and matches(doc, id=item.installation, app_id=item.app_id,
                                                target_type="Organization", target_id=policy.OWNER_ID,
                                                repository_selection="selected")
                        and matches(doc["account"], id=policy.OWNER_ID, login=policy.OWNER)
                        and doc["suspended_at"] is None)
                if not host_role:
                    require(doc["app_slug"] == policy.APP_SLUG)
                require(doc["permissions"] in (expected, dict(expected, metadata="read")))
                return jwt
            except Exception:
                raise ValueError("App signer qualification failed") from None
        return issue

    return checked(host, HOST_READ, True), checked(target, admission.READ | admission.WRITE, False)


def trusted(info, kind):
    require(stat.S_IFMT(info.st_mode) == kind and info.st_uid == 0 and not info.st_mode & 0o022)
    if kind == stat.S_IFREG:
        require(info.st_nlink == 1)


def directory(path):
    require(path.is_absolute())
    for parent in (*reversed(path.parents), path):
        trusted(parent.lstat(), stat.S_IFDIR)


@contextmanager
def protected_file(path):
    directory(path.parent)
    fd = os.open(path, os.O_NOFOLLOW | os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        info = os.fstat(fd)
        trusted(info, stat.S_IFREG)
        require(os.path.samestat(info, path.lstat()))
        yield fd
    finally:
        os.close(fd)


def contents(path, limit):
    with protected_file(path) as fd:
        before = os.fstat(fd)
        require(0 < before.st_size <= limit)
        raw = os.read(fd, limit + 1)
        after = os.fstat(fd)
        require(len(raw) == before.st_size and before.st_ctime_ns == after.st_ctime_ns
                and os.path.samestat(before, path.lstat()))
        return raw


@contextmanager
def exclusive():
    """The owner's attestation covers external writers. flock only covers this host."""
    lock = CONTROL / "writer.lock"
    grant = CONTROL / "grant.json"
    with protected_file(lock) as fd:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        identity = os.fstat(fd)
        original = contents(grant, 4096)
        data = json.loads(original.decode("utf-8"), object_pairs_hook=unique_object,
                          parse_constant=reject_constant)
        require(set(data) == {"purpose", "issued", "host_installation", "exclusive", "permit"}
                and matches(data, purpose="single-protected-enqueue-v1", exclusive=True)
                and positive(data["host_installation"])
                and data["host_installation"] != 195236441  # Never reuse the dispatcher installation.
                and str(data["host_installation"]) != admission.policy.INSTALLATION_ID
                and positive(data["issued"]))
        permit = admission.Permit(**data["permit"])
        require(positive(permit.expires) and 0 < permit.expires - data["issued"] <= 600)
        start = time.monotonic()
        wall = time.time()

        def read():
            require(contents(grant, 4096) == original)
            current = lock.lstat()
            trusted(current, stat.S_IFREG)
            require(os.path.samestat(identity, current) and os.path.samestat(identity, os.fstat(fd)))
            now = time.time()
            require(data["issued"] <= now < permit.expires
                    and wall + time.monotonic() - start < permit.expires)
            return permit

        admission.check(permit, read)
        yield read, data["host_installation"]


@contextmanager
def host_reader(installation, sign, revision):
    scope = {"repository_ids": [HOST_ID], "permissions": HOST_READ}
    status, doc = request("POST", f"/app/installations/{installation}/access_tokens", sign(), scope)
    bearer = doc["token"]
    require(isinstance(bearer, str) and bearer and bearer.isascii() and bearer.isprintable())
    try:
        repo, = doc["repositories"]
        require(status == 201 and matches(repo, id=HOST_ID, full_name=ROOT.removeprefix("/repos/"))
                and doc["permissions"] in (HOST_READ, dict(HOST_READ, metadata="read")))
        allowed = {ROOT, f"{ROOT}/branches/{BRANCH}", f"{ROOT}/git/trees/{revision}?recursive=1"}
        allowed.update(f"{ROOT}/actions/variables/{name}" for name in
                       ("DOTTIUS_APP_QUEUE", "DOTTIUS_ORG_QUEUE_ENABLED", "DOTTIUS_OBSERVE_REVISION",
                        "DOTTIUS_ADMISSION_TARGET", "DOTTIUS_ADMISSION_MODE"))

        def get(path):
            require(path in allowed)
            code, result = request("GET", path, bearer)
            require(code == 200 and isinstance(result, dict))
            return result
        yield get
    finally:
        revoke(bearer)


def attest(get, permit):
    """Match every local runtime file to the reviewed commit before touching target credentials."""
    root = RELEASES / permit.revision
    directory(root)
    require(Path(__file__) == root / "canary/hive.py"
            and admission.policy.CONFIG == root / "queue/repositories.json")
    tree = get(f"{ROOT}/git/trees/{permit.revision}?recursive=1")
    require(matches(tree, truncated=False))
    for path in FILES:
        if path.endswith(".py"):
            module = sys.modules[path[:-3].replace("/", ".")]
            require(Path(module.__file__) == root / path)
        entry, = [item for item in tree["tree"] if item["path"] == path]
        raw = contents(root / path, 1 << 20)
        oid = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False).hexdigest()
        require(matches(entry, type="blob", mode="100644", sha=oid, size=len(raw)))
        if path == "queue/repositories.json":
            require(hashlib.sha256(raw).hexdigest() == permit.registry)


def launch(*, host_sign=None, target_sign=None):
    """The offline tests inject synthetic signers. No production caller."""
    if LIVE_ENABLED is not True:
        raise PermissionError("Live admission is disabled")
    require(os.uname().nodename.split(".")[0].lower() == "hive"
            and os.getuid() == os.geteuid() == os.getgid() == os.getegid() == 1012
            and set(os.getgroups()) <= {1012} and admission.reports.DIRECTORY == LEDGER
            and sys.flags.isolated and sys.flags.dont_write_bytecode)
    with exclusive() as (read, installation):
        permit = read()
        host_sign, target_sign = qualified_signers(host_sign, target_sign, installation)
        with ExitStack() as stack:
            get = stack.enter_context(host_reader(installation, host_sign, permit.revision))
            attest(get, permit)
            return admission.submit(permit, host_get=get, read_exclusive_grant=read,
                                    signer=target_sign, finish_host=stack.close)
