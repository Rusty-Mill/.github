"""Standalone offline builder and disabled-runtime verifier. No project imports at startup."""
import ast
import hashlib
import importlib
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import sys

RELEASES = Path("/opt/dottius-canary")
MANIFESTS = Path("/etc/dottius-canary/manifests")


def check(ok):
    if not ok:
        raise ValueError("Untrusted canary bundle")


def read(path, owner=0):
    for parent in path.parents:
        info = parent.lstat()
        check(stat.S_ISDIR(info.st_mode) and info.st_uid == owner and not info.st_mode & 0o022)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == owner
              and not info.st_mode & 0o022 and 0 < info.st_size <= 1 << 20)
        raw = stream.read(info.st_size + 1)
        check(len(raw) == info.st_size and os.path.samestat(info, path.lstat())
              and info.st_ctime_ns == os.fstat(stream.fileno()).st_ctime_ns)
        return raw


def layout(raw):
    nodes = ast.parse(raw).body
    targets = [node for node in nodes if isinstance(node, ast.Assign)
               and any(isinstance(t, ast.Name) and t.id == "FILES" for t in node.targets)]
    paths = ast.literal_eval(targets[0].value)
    check(len(targets) == 1 and type(paths) is tuple and len(set(paths)) == len(paths))
    check({"canary/hive.py", "canary/admission.py", "queue/repositories.json"} <= set(paths))
    for path in paths:
        check(path == "queue/repositories.json" or
              re.fullmatch(r"(canary|scripts)/[a-z][a-z0-9_]*\.py", path))
    return paths


def manifest(revision, files):
    check(re.fullmatch("[0-9a-f]{40}", revision))
    check(set(layout(files["canary/hive.py"])) == set(files))
    hashes = {name: hashlib.sha256(raw).hexdigest() for name, raw in files.items()}
    return json.dumps(dict(revision=revision, files=hashes), sort_keys=True).encode() + b"\n"


def build(revision, source, output):
    """Stage from an independently authenticated checkout into a new offline directory."""
    check(re.fullmatch("[0-9a-f]{40}", revision))
    paths = layout((source / "canary/hive.py").read_bytes())
    files = {}
    for name in paths:
        path = source / name
        check(path.resolve(strict=True) == path and stat.S_ISREG(path.lstat().st_mode))
        files[name] = path.read_bytes()
    receipt = manifest(revision, files)
    output.mkdir(mode=0o700)
    root = output / revision
    root.mkdir(mode=0o755)
    for folder in ("canary", "scripts", "queue"):
        (root / folder).mkdir(mode=0o755)
    for name, raw in files.items():
        (root / name).write_bytes(raw)
        (root / name).chmod(0o444)
    (output / (revision + ".json")).write_bytes(receipt)


def capture(root, expected, reader=read):
    check(root.is_absolute())
    paths = {}
    for folder in (root, root / "canary", root / "scripts", root / "queue"):
        check(stat.S_ISDIR(folder.lstat().st_mode))
        for path in folder.iterdir():
            name = path.relative_to(root).as_posix()
            if name not in ("canary", "scripts", "queue"):
                paths[name] = reader(path)
    check(manifest(root.name, paths) == expected)
    return paths


class Verified:
    def __init__(self, root, files):
        self.root = root
        self.files = files

    def find_spec(self, fullname, path=None, target=None):
        if fullname in ("canary", "scripts"):
            return importlib.util.spec_from_loader(fullname, self, is_package=True)
        if fullname.split(".")[0] in ("canary", "scripts"):
            check(fullname.replace(".", "/") + ".py" in self.files)
            return importlib.util.spec_from_loader(fullname, self, is_package=False)

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        if module.__name__ not in ("canary", "scripts"):
            key = module.__name__.replace(".", "/") + ".py"
            module.__file__ = str(self.root / key)
            exec(compile(self.files[key], module.__file__, "exec", dont_inherit=True), module.__dict__)


def verify(revision):
    check(sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
          and not sys.flags.optimize and re.fullmatch("[0-9a-f]{40}", revision))
    check(os.uname().nodename.split(".")[0] == "hive"
          and os.getuid() == os.geteuid() == os.getgid() == os.getegid() == 1012
          and set(os.getgroups()) <= {1012})
    check(not any(k.split(".")[0] in ("canary", "scripts") for k in sys.modules))
    check(sys.meta_path == [importlib.machinery.BuiltinImporter, importlib.machinery.FrozenImporter,
                            importlib.machinery.PathFinder])
    root = RELEASES / revision
    files = capture(root, read(MANIFESTS / (revision + ".json")))
    sys.meta_path.insert(0, Verified(root, files))
    hive = importlib.import_module("canary.hive")
    check(hive.LIVE_ENABLED is False and set(hive.FILES) == set(files))
    print("Verified disabled runtime", revision)


if __name__ == "__main__":
    check(len(sys.argv) == 2)
    verify(sys.argv[1])
