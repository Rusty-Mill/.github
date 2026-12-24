"""Propose reviewed CI pin updates. No target checkout, merge or admission."""
import argparse
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile

from dottius_queue import OWNER, OWNER_ID, Refused, read_inputs, require

HOST = f"repos/{OWNER}/.github"
BASE = "add-profile-readme"
REG = "queue/repositories.json"
DOC = "queue/README.md"
PREFIX = "enrollment/ci-"


def github(path, payload=None):
    writing = payload is not None
    require(not writing or path in {HOST + suffix for suffix in
            ("/git/trees", "/git/commits", "/git/refs", "/pulls")}, "Forbidden write")
    token = os.environ["ENROLL_HOST_WRITE" if writing else "ENROLL_READ"]
    require(bool(token), "Missing credential")
    cmd = ["gh", "api", "--hostname", "github.com", path]
    if writing:
        cmd += ["--method", "POST", "--input", "-"]
    with tempfile.TemporaryDirectory() as config:
        result = subprocess.run(cmd, input=json.dumps(payload) if writing else None,
                                env={"PATH": os.environ["PATH"], "GH_TOKEN": token,
                                     "GH_CONFIG_DIR": config, "HOME": config,
                                     "GH_PROMPT_DISABLED": "1"},
                                capture_output=True, text=True, timeout=45)
    require(result.returncode == 0, "GitHub request failed. Inspect before retry.")
    return json.loads(result.stdout)


def oid(value):
    require(re.fullmatch("[0-9a-f]{40}", value), "Invalid Git object ID")
    return value


def tip(api, repo, identifier, branch):
    info = api(repo)
    require(info["id"] == identifier and "repos/" + info["full_name"] == repo
            and info["owner"]["id"] == OWNER_ID and info["default_branch"] == branch
            and info["archived"] is False and info["disabled"] is False, "Repository changed")
    ref = api(f"{repo}/branches/{branch}")
    require(ref["protected"] is True and ref["name"] == branch, "Branch changed")
    return oid(ref["commit"]["sha"])


def source(api, path, ref):
    file = api(f"{HOST}/contents/{path}?ref={oid(ref)}")
    require(file["type"] == "file" and file["encoding"] == "base64", "Expected text")
    return base64.b64decode(file["content"]).decode("utf-8")


def scan(api, candidate_doc=None):
    base = tip(api, HOST, 1311273707, BASE)
    files = {path: source(api, path, base) for path in (REG, DOC)}
    profiles = json.loads(files[REG])
    require(profiles and json.dumps(profiles, indent=2) + "\n" == files[REG],
            "Registry format changed")
    changes = {}
    for name, profile in profiles.items():
        read_inputs({"TARGET_REPO": name, "MODE": "verify_installation"}, profiles)
        pin, = profile["required_checks"]
        repo = f"repos/{OWNER}/{name}"
        require(profile["default_branch"] == "main", "Review branch policy")
        head = tip(api, repo, profile["id"], "main")
        workflow = api(f"{repo}/actions/workflows/{pin['workflow_id']}")
        path = pin["workflow_path"]
        require(workflow["id"] == pin["workflow_id"] and workflow["state"] == "active"
                and workflow["path"] == path, "Workflow identity or status changed")
        file = api(f"{repo}/contents/{path}?ref={head}")
        require(file["type"] == "file" and file["path"] == path, "Expected workflow")
        blob = oid(file["sha"])
        if blob == pin["workflow_blob"]:
            continue
        source_pin = pin["workflow_blob"]
        pin["workflow_blob"] = blob
        prefix = f"https://github.com/{OWNER}/{name}/blob/"
        pattern = re.escape(prefix) + "[a-f0-9]{40}/" + re.escape(path) + r"(?=\))"
        if candidate_doc is not None:
            links = re.findall(pattern, candidate_doc)
            require(len(links) == 1, "Expected immutable candidate link")
            head = oid(links[0][len(prefix):][:40])
            linked = api(f"{repo}/contents/{path}?ref={head}")
            require(linked["type"] == "file" and linked["sha"] == blob, "Link drift")
        changes[name] = (source_pin, blob, head)
        files[DOC], count = re.subn(pattern, lambda _: prefix + head + "/" + path, files[DOC])
        require(count == 1, "Missing or ambiguous workflow link")
    files[REG] = json.dumps(profiles, indent=2) + "\n"
    return base, files, changes


def vacant(api, branch):
    pulls = api(HOST + "/pulls?state=open&per_page=100")
    require(isinstance(pulls, list) and len(pulls) < 100, "Incomplete pull list")
    for pr in pulls:
        if pr["head"]["ref"].startswith(PREFIX):
            return False
        files = api(f"{HOST}/pulls/{int(pr['number'])}/files?per_page=100")
        require(isinstance(files, list) and len(files) < 100, "Incomplete change list")
        if any(REG in (f["filename"], f.get("previous_filename")) for f in files):
            return False
    refs = api(HOST + "/git/matching-refs/heads/" + branch)
    require(refs == [], "Existing branch. Inspect previous attempt before retry.")
    return True


def verify_candidate(api, number, head):
    doc = source(api, DOC, head)
    base, files, changes = scan(api, doc)
    require(changes and number > 0 and oid(head), "Expected drift and candidate")
    path = f"{HOST}/pulls/{number}"
    pr = api(path)
    require(pr["state"] == "open" and pr["head"]["sha"] == head
            and pr["head"]["repo"]["id"] == 1311273707 and pr["base"]["ref"] == BASE
            and pr["base"]["sha"] == base and pr["changed_files"] == 2, "PR changed")
    commit = api(HOST + "/git/commits/" + head)
    require([p["sha"] for p in commit["parents"]] == [base], "Rebase and review again")
    diff = api(path + "/files")
    require(len(diff) == 2 and {f["filename"] for f in diff if f["status"] == "modified"}
            == set(files), "Unexpected files")
    for name, expected in files.items():
        require(source(api, name, head) == expected, "Candidate differs from live proposal")
    require(scan(api, doc) == (base, files, changes) and api(path)["head"]["sha"] == head,
            "Evidence changed")
    print("Candidate content and pins match", head, base)


def run(api, propose=False, reviewed=None):
    base, files, changes = scan(api)
    print(json.dumps({"base": base, "drift": changes}, sort_keys=True))
    if reviewed is not None:
        require(not propose and not changes and base == oid(reviewed), "Stale revision or pins")
        return
    if not changes:
        return
    require(propose, "CI enrollment drift")
    identity = hashlib.sha256(files[REG].encode()).hexdigest()
    branch = PREFIX + identity
    if not vacant(api, branch):
        print("Existing enrollment PR. Inspect before proceeding.")
        return
    parent = api(HOST + "/git/commits/" + base)
    require(parent["sha"] == base, "Wrong parent")
    tree = api(HOST + "/git/trees", {
        "base_tree": oid(parent["tree"]["sha"]),
        "tree": [{"path": path, "mode": "100644", "type": "blob", "content": content}
                 for path, content in files.items()]})
    title = "Refresh CI enrollment for " + ", ".join(sorted(changes))
    commit = api(HOST + "/git/commits", {"message": title, "tree": oid(tree["sha"]),
                                         "parents": [base]})
    head = oid(commit["sha"])
    require(scan(api) == (base, files, changes) and vacant(api, branch), "Evidence changed")
    ref = "refs/heads/" + branch
    print("Creating", ref, head, flush=True)
    result = api(HOST + "/git/refs", {"ref": ref, "sha": head})
    require(result["ref"] == ref and result["object"]["sha"] == head, "Inspect ref creation")
    details = "\n".join(f"- {name} {old} → {new} at {tip_sha}"
                        for name, (old, new, tip_sha) in changes.items())
    pr = api(HOST + "/pulls", {"base": BASE, "head": branch, "title": title, "draft": True,
             "body": details + "\n\nReview workflow changes independently. Recheck both live "
             "pins immediately before merge. Source only. No operational authorization."})
    require(pr["draft"] is True and pr["head"]["sha"] == head and pr["base"]["sha"] == base,
            "Inspect draft creation")
    print("Draft", int(pr["number"]), head)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--propose", action="store_true")
    mode.add_argument("--verify-base", metavar="SHA")
    mode.add_argument("--verify-pr", nargs=2, metavar=("NUMBER", "HEAD"))
    args = parser.parse_args()
    try:
        if args.verify_pr:
            verify_candidate(github, int(args.verify_pr[0]), args.verify_pr[1])
        else:
            run(github, args.propose, args.verify_base)
    except (Refused, KeyError, TypeError, ValueError, AttributeError, OSError,
            subprocess.TimeoutExpired):
        sys.exit("Enrollment check stopped. Inspect evidence and any partial writes before retry.")
