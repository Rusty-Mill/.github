# Dottius observation pod on Hive

Use a dedicated rootless Podman account with subordinate UID/GID ranges
and user systemd lingering. One Quadlet pod contains the receiver and a
timer-driven worker. Both use one locally built image. No standalone host
Python services are needed. No unit is installed by checking out this tree.

## Prepare while stopped

1. On Hive verify the installed Quadlet supports StartWithPod and ExitPolicy.
   Build from a clean, reviewed checkout using a trusted Fedora image digest
   and a unique local tag under `localhost/dottius-observe`. Record the
   build ID and its manifest digest from
   `podman image inspect --format '{{.Digest}}' "$BUILD_ID"` in the reviewed
   release record alongside the source commit. Use that approved digest
   for the preflight below. Never resolve a tag at launch. Keep a local
   copy of the reviewed image. If unavailable, stop and recover that exact
   build. Run the preflight again for every image change.
2. For a **new installation only**, create the parent ~/.local/share under
   the pod account and run from the repository root
   `podman unshare sh deploy/init-inbox.sh "$HOME/.local/share/dottius-inbox"`.
   This creates the directory (2770) and inbox.db (0660) as 10001:10000.
   SQLite defaults can deny writes to the worker even with umask 007.
   Both processes refuse missing or unsafe files. Never reinitialize an
   existing installation. If permissions need repair, back up the stopped
   inbox including journals, verify ownership and restore the modes in place
   inside podman unshare. Recover missing state from a verified backup and
   reconcile outstanding claims before restarting.
   The two UIDs share only the writable inbox bind mount with
   shared SELinux labeling. Persist it across restarts and protect it from
   rollback. Both processes can modify this state. Do not use a network
   filesystem. Keep the checkout, container engine socket and keys outside it.
3. Use rootless Podman secrets under the dedicated dottius account.
   The file driver (`--driver=file`) is permitted. It protects access with
   file permissions and provides no encryption at rest. TPM sealing, GPG
   and an offline recovery device are optional. Keep the account home
   private (0700) and restrict access to the secret store and any backups.
   Anyone who can read the store can recover the credentials.
   After separate authorization, provision dottius-webhook from at least
   32 random alphanumeric bytes with no trailing newline and
   dottius-dispatcher from the dedicated App
   private key (App 6312250, installation 195236441). Pass values only
   through secure input, never chat, command arguments, logs or repository
   files. The receiver sees only webhook.secret. The worker sees only
   dispatcher.pem. The queue App key remains in GitHub Actions.
4. Set ~/.config/dottius-observe/worker.conf to the nonsecret variables
   QUEUE_MODE=observe, MANUAL=false, BOT_ID (dispatcher bot user ID),
   WORKFLOW_ID (numeric dottius-observe.yml ID) and HOST_REVISION (reviewed
   merged host SHA). Match the protected verifier and host-side controls.
5. Only after startup authorization, install the .pod and both .container
   files together from the verified preflight output under
   ~/.config/containers/systemd/ while stopped. Never install the templates.
   Install dottius-worker.timer under ~/.config/systemd/user/. Inspect the
   generated user units with the installed Quadlet generator. Do not enable
   the timer, expose the receiver or dispatch until authorized. Defer copying
   the pod unit until approved for startup because its Install section
   starts it with the user manager on subsequent logins.

## Routing

Proposed endpoint using the registered App slug

https://rusty-mill-observe-dispatcher.baileyfam.us/github/webhook

Use the existing Cloudflare Tunnel. The pod publishes only the receiver on
Hive loopback. Confirm whether the tunnel terminates locally or at a separate
Traefik host. A remote proxy requires a protected hop to Hive, never direct
public exposure. Limit the dedicated route to POST on /github/webhook,
preserve raw bytes, cap requests at 2 MiB and reject duplicate routing or
signature headers. Leave other routes intact. Configure the organization
webhook per queue/webhooks.md. Leave inbound dispatcher App webhooks off.

## Operation

Start the receiver and verify the persistent inbox before enabling the user
timer. Its worker joins the same pod for one cycle every 15 seconds after
the previous cycle exits. It checks GitHub only when local work exists.
For accepted claims it looks for completed runs among the latest 50 event
runs and verifies the exact run and jobs. Monitor failed units. Reconcile
failed cleanup, uncertain dispatches or missing evidence after 15 minutes.
Never replay an ambiguous dispatch. Stop the timer, wait for the worker,
then stop the pod before rotating secrets or replacing the image. Keep the
scheduled fallback independent.

## Hive preflight before installing credentials

Run the checks as the dedicated rootless pod owner. Confirm the reviewed
commit and the image digest before use. Keep the production units outside
the user manager's search path during validation.

```sh
set -eu
test "$(id -u)" != 0
test "$(podman info --format '{{.Host.Security.Rootless}}')" = true
python3 -W error -m unittest discover -s tests -v
# Exercise both container UIDs against a disposable inbox with no network or keys.
# Set REVIEWED_DIGEST to sha256:<64 lowercase hex digits> from the release record.
mkdir -p "$HOME/.local/share"
out=$(mktemp -d)/quadlets
sh deploy/test-inbox.sh "$REVIEWED_DIGEST" "$out"
QUADLET_UNIT_DIRS="$out" /usr/lib/systemd/system-generators/podman-system-generator --user --dryrun
```

Verify both generated launch commands use the same literal
`localhost/dottius-observe@sha256:…` from the release record and never pull.
Reject any mismatch or incomplete output. Inspect for one pod, separate secrets, the shared
inbox and loopback-only port. Copy worker.conf.example outside the checkout
and populate the nonsecret fields only after confirming the trusted values.

Before provisioning real credentials, reconfirm the approved manifest and
image ID under dottius. Test the selected driver with disposable synthetic
values and unique test names in network-disabled containers. Verify each
UID can read only its intended 0400 secret mount and the other secret is
absent. Check again after recreating the test containers. Remove the test
containers and test secrets. Do not print values or use production names.
Credential provisioning and production startup require separate approval.
Never place the dispatcher key on the public receiver or in a build context.
