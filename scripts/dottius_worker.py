"""One private worker cycle. The public WSGI process never loads the signer."""
import base64
import json
import os
import re
import sys
import time
from contextlib import closing
from pathlib import Path

from scripts.dottius_dispatcher import Dispatcher, EVENT, positive
from scripts.dottius_transport import AppTransport, ROOT, require
from scripts.dottius_webhook import Inbox

APP_ID = 6312250
INSTALLATION = 195236441
INBOX = "/var/lib/dottius-observe/inbox.db"


def encode(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=")


def signed_jwt():
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa

    path = Path(os.environ["CREDENTIALS_DIRECTORY"]) / "dispatcher.pem"
    key = serialization.load_pem_private_key(path.read_bytes(), password=None)
    require(isinstance(key, rsa.RSAPrivateKey) and key.key_size >= 2048)
    now = int(time.time())
    header = encode(b'{"alg":"RS256","typ":"JWT"}')
    claims = encode(json.dumps(dict(iss=str(APP_ID), iat=now-60, exp=now+300)).encode())
    message = header + b"." + claims
    signature = key.sign(message, padding.PKCS1v15(), hashes.SHA256())
    return (message + b"." + encode(signature)).decode("ascii")


def cycle(inbox, app, env, now):
    if env.get("QUEUE_MODE") != "observe" or env.get("MANUAL") != "false":
        return []
    pins = dict(actor=int(env["BOT_ID"]), workflow=int(env["WORKFLOW_ID"]),
                revision=env["HOST_REVISION"])
    require(positive(pins["actor"]) and positive(pins["workflow"])
            and re.fullmatch("[0-9a-f]{40}", pins["revision"]))
    dispatcher = Dispatcher(inbox, app.post)
    with closing(inbox.connect()) as db:
        claims = db.execute("SELECT repository_id,generation,claimed,accepted FROM observe_claims").fetchall()
    results = []
    if any(accepted for _, _, _, accepted in claims):
        path = f"{ROOT}/actions/workflows/{pins['workflow']}/runs?event=repository_dispatch&per_page=50"
        with app.token("actions", "read") as token:
            code, page = app.api("GET", path, token)
            require(code == 200 and isinstance(page.get("workflow_runs"), list))
            runs = page["workflow_runs"]
    for repo, generation, claimed, accepted in claims:
        if not accepted:
            results.append((repo, generation, "reconcile"))
            continue
        title = f"{EVENT} {repo} {generation}"
        candidates = [run["id"] for run in runs if run.get("display_title") == title
                      and run.get("status") == "completed"]
        if len(candidates) == 1 and app.verify(dispatcher, candidates[0], repo, generation, **pins):
            results.append((repo, generation, "verified"))
        elif candidates or now - claimed >= 900:
            results.append((repo, generation, "reconcile"))
    return results + dispatcher.dispatch(now, mode="observe", manual="false")


if __name__ == "__main__":
    os.umask(0o007)
    try:
        require(Path(INBOX).is_file())
        results = cycle(Inbox(INBOX), AppTransport(INSTALLATION, signed_jwt), os.environ, int(time.time()))
        print(json.dumps(results))
        sys.exit(int(any(state == "reconcile" for _, _, state in results)))
    except Exception:
        sys.exit("Observation worker failed. Check pins, credentials and durable claims.")
