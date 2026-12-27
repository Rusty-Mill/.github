"""Dormant target-side handler. Never bundle with Hive or expose as a CLI."""
import re
from threading import Lock

from canary import admission as c
from scripts.dottius_transport import matches, require


class TargetBroker:
    """Construct in the isolated service from trusted policy, never caller fields.

    consume must authenticate and atomically spend an independent authorization
    for the full request, keyed by operation and role even across restarts.
    """
    def __init__(self, signer, repository_name, operation, consume):
        pin = c.identity(False)
        c.validate_signer(signer, pin.installation, False)
        require(type(repository_name) is str and re.fullmatch("[A-Za-z0-9_.-]+", repository_name))
        require(type(operation) is str and re.fullmatch("[a-zA-Z0-9_-]{16,80}", operation))
        require(callable(consume))
        self._signer = signer
        self._name = repository_name
        self._operation = operation
        self._consume = consume
        self._spent = set()
        self._lock = Lock()

    def exchange(self, message):
        # Never serialize an internal exception, GitHub document or signer reply.
        try:
            return self._issue(message)
        except Exception:
            pass
        raise ValueError("Broker refused or outcome unknown")

    def _issue(self, message):
        require(type(message) is c.BrokerRequest)
        pin = c.identity(False)
        require(type(message.role) is str and message.role in ("read", "write", "verify")
                and type(message.nonce) is str and re.fullmatch("[0-9a-f]{64}", message.nonce))
        expected = c.BrokerRequest(pin, c.provider(False), self._signer.revision,
                                   self._operation, message.role, message.nonce)
        require(message == expected)
        with self._lock:
            require(message.role not in self._spent)
            self._spent.add(message.role)
        require(self._consume(expected) is True)
        permissions = c.WRITE if message.role == "write" else c.READ
        status, doc, issued = c._exchange(self._signer, pin.repository, permissions, None)
        bearer = doc.get("token")
        require(type(bearer) is str and bearer and bearer.isascii() and bearer.isprintable())
        try:
            repo, = doc["repositories"]
            require(status == 201 and matches(repo, id=pin.repository,
                                              full_name=f"{c.policy.OWNER}/{self._name}")
                    and doc["permissions"] in (permissions, dict(permissions, metadata="read")))
            lease = c.installation_lease(bearer, doc, issued)
            secret = lease.current()
            return c.BrokerReply(expected, self._name, doc["expires_at"], lease.deadline - lease.last_tick, secret)
        except Exception:
            c.revoke(bearer)
            raise
