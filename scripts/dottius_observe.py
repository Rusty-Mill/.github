"""Validate the host event before minting a target token. Explicitly verify cleanup."""
import http.client
import json
import os
import sys
import time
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


def cleanup_status(method, path, token, attempt):
    # Only log fixed fields. Response bodies and exception text may contain secrets.
    try:
        status, _ = request(method, path, token, status_only=True)
    except (OSError, http.client.HTTPException):
        status = None
    except Exception:
        print(f"cleanup method={method} attempt={attempt} result=internal_error", flush=True)
        raise ValueError("Cleanup failed") from None
    if type(status) is not int or not 100 <= status <= 599:
        print(f"cleanup method={method} attempt={attempt} result=transport_error", flush=True)
        return None
    print(f"cleanup method={method} attempt={attempt} status={status}", flush=True)
    return status


def revoke(token):
    require(bool(token))
    # Never repeat an ambiguous DELETE or accept a 401 without a confirmed 204.
    require(cleanup_status("DELETE", "/installation/token", token, 1) == 204)
    for attempt, delay in enumerate((0, 1, 2), start=1):
        if delay:
            time.sleep(delay)
        status = cleanup_status("GET", "/installation/repositories", token, attempt)
        if status == 401:
            return
        require(status in (None, 200, 502, 503, 504))
    raise ValueError("Revocation verification exhausted")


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
