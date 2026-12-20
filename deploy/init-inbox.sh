#!/bin/sh
# Run inside podman unshare. Only ever initialize a NEW directory.
set -eu
umask 077
dir=${1:?provide an absolute path to a new inbox}
case "$dir" in /*) ;; *) exit 1 ;; esac
mkdir "$dir"
set -C
: > "$dir/inbox.db"
chown 10001:10000 "$dir" "$dir/inbox.db"
chmod 2770 "$dir"
chmod 0660 "$dir/inbox.db"
