"""WSGI factory. Mount only on the private reverse-proxy listener."""
import os
from pathlib import Path

from scripts.dottius_webhook import Inbox, Receiver


def create_app():
    secret = (Path(os.environ["CREDENTIALS_DIRECTORY"]) / "webhook.secret").read_bytes()
    if len(secret) < 32 or not secret.isascii() or not secret.isalnum():
        raise ValueError("Expected a random alphanumeric webhook secret without a trailing newline")
    return Receiver(secret, Inbox("/var/lib/dottius-observe/inbox.db"))
