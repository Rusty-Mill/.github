# Dottius observation pod on Hive

Use a dedicated rootless Podman account with subordinate UID/GID ranges
and user systemd lingering. One Quadlet pod contains the receiver and a
timer-driven worker. Both use one locally built image. No standalone host
Python services are needed. No unit is installed by checking out this tree.

## Prepare while stopped

1. On Hive verify the installed Quadlet supports StartWithPod and ExitPolicy.
   Build from a clean, reviewed checkout using a trusted Fedora image digest
   and a local release tag. Run the offline tests before promoting the image
   to localhost/dottius-observe:reviewed. Record the built image ID.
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
3. Use Podman secrets in this account with an encrypted secret backend.
   Provision dottius-webhook from at least 32 random alphanumeric bytes
   with no trailing newline and dottius-dispatcher from the dedicated App
   private key (App 6312250, installation 195236441). Pass values only
   through secure input, never chat, command arguments, logs or repository
   files. The receiver sees only webhook.secret. The worker sees only
   dispatcher.pem. The queue App key remains in GitHub Actions.
4. Set ~/.config/dottius-observe/worker.conf to the nonsecret variables
   QUEUE_MODE=observe, MANUAL=false, BOT_ID (dispatcher bot user ID),
   WORKFLOW_ID (numeric dottius-observe.yml ID) and HOST_REVISION (reviewed
   merged host SHA). Match the protected verifier and host-side controls.
5. Stage the .pod and .container files under ~/.config/containers/systemd/
   and dottius-worker.timer under ~/.config/systemd/user/. Inspect the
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
sh deploy/test-inbox.sh
QUADLET_UNIT_DIRS="$PWD/deploy" /usr/lib/systemd/system-generators/podman-system-generator --user --dryrun
```

Inspect the generated commands for one pod, separate secrets, the shared
inbox and loopback-only port. Copy worker.conf.example outside the checkout
and populate the nonsecret fields only after confirming the trusted values.
Do not generate a new key until the encrypted destination on Hive is ready.
Never place the dispatcher key on the public receiver or in a build context.
