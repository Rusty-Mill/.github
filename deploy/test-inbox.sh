#!/bin/sh
# Offline smoke test from repository root, under the dedicated pod account.
set -eu
test "$(id -u)" != 0
test "$(podman info --format '{{.Host.Security.Rootless}}')" = true
tmp=$(mktemp -d "$HOME/.local/share/dottius-test.XXXXXXXX")
trap 'podman unshare rm -rf -- "$tmp"' EXIT
podman unshare sh deploy/init-inbox.sh "$tmp/inbox"
run_as() {
    podman run --rm -i --network=none --pull=never --read-only --cap-drop=all \
        --env PYTHONOPTIMIZE=0 --user "$1:10000" -v "$tmp/inbox:/var/lib/dottius-observe:rw,z" \
        localhost/dottius-observe:reviewed python3 -
}
run_as 10001 <<'PY'
import os
from scripts.dottius_webhook import PodInbox
os.umask(0o007)
assert PodInbox().record("delivery", b"body", "rusty_mill", 0)
PY
run_as 10002 <<'PY'
import os
from scripts.dottius_webhook import PodInbox
from scripts.dottius_dispatcher import Dispatcher
os.umask(0o007)
worker = Dispatcher(PodInbox(), lambda *_: 204)
assert worker.dispatch(15, mode="observe", manual="false") == [("rusty_mill", 1, "accepted")]
assert worker.complete_verified(worker.ids["rusty_mill"], 1, success=True, run_created=16)
PY
run_as 10001 <<'PY'
import os
from scripts.dottius_webhook import PodInbox
os.umask(0o007)
assert not PodInbox().ready(17)
assert PodInbox().record("next", b"next", "rusty_mill", 17)
PY
