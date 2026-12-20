"""Validate the host event before minting a target token. Explicitly verify cleanup."""
import json
import os
import sys
from pathlib import Path

from scripts.dottius_dispatcher import EVENT, HOST, positive
from scripts.dottius_queue import CONFIG, read_inputs
from scripts.dottius_transport import BRANCH, HOST_ID, matches, request, require
from scripts.dottius_webhook import unique_object


def validate(event, env, profiles):
    repo, sender = event["repository"], event["sender"]
    require(matches(repo, id=HOST_ID, full_name=HOST, default_branch=BRANCH)
            and matches(event, action=EVENT) and matches(sender, type="Bot")
            and positive(sender["id"]) and str(sender["id"]) == env["BOT_ID"] == env["GITHUB_ACTOR_ID"]
            and env["GITHUB_EVENT_NAME"] == "repository_dispatch"
            and env["GITHUB_RUN_ATTEMPT"] == "1" and env["GITHUB_REPOSITORY"] == HOST
            and env["GITHUB_REF"] == "refs/heads/" + BRANCH
            and env["GITHUB_SHA"] == env["HOST_REVISION"] and len(env["GITHUB_SHA"]) == 40
            and env["QUEUE_MODE"] == env["CONFIGURED_MODE"] == "observe"
            and env["MANUAL"] == "false")
    fields = event["client_payload"]
    require(isinstance(fields, dict) and set(fields) == {"repository_id", "generation"}
            and all(positive(v) for v in fields.values()))
    names = [name for name, item in profiles.items() if matches(item, id=fields["repository_id"])]
    require(len(names) == 1)
    name = names[0]
    read_inputs({"MODE": "verify_installation", "TARGET_REPO": name}, profiles)
    return name


def revoke(token):
    require(bool(token))
    status, _ = request("DELETE", "/installation/token", token)
    require(status == 204)
    status, _ = request("GET", "/installation/repositories", token)
    require(status == 401)


def main():
    if sys.argv[1:] == ["revoke"]:
        revoke(os.environ["TARGET_TOKEN"])
    elif sys.argv[1:] == ["validate"]:
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(), object_pairs_hook=unique_object)
        name = validate(event, os.environ, json.loads(CONFIG.read_text(), object_pairs_hook=unique_object))
        with open(os.environ["GITHUB_OUTPUT"], "a") as output:
            print("target=" + name, file=output)
    else:
        raise ValueError("Unexpected command")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit("Observe validation or cleanup failed. Reconcile before retrying.")
