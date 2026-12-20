"""Offline observe-only dispatcher. Supply a trusted transport and completion verifier."""
import json
from contextlib import closing

from scripts.dottius_queue import CONFIG, read_inputs
from scripts.dottius_webhook import unique_object

HOST = "Rusty-Mill/.github"
PATH = f"/repos/{HOST}/dispatches"
EVENT = "dottius-observe-v1"


def positive(value):
    return type(value) is int and 0 < value < 2**53


class Dispatcher:
    """A committed claim survives timeouts, duplicate workers and process death."""

    def __init__(self, inbox, post):
        self.inbox = inbox
        self.post = post
        profiles = json.loads(CONFIG.read_text(), object_pairs_hook=unique_object)
        self.ids = {}
        for name, profile in profiles.items():
            read_inputs({"MODE": "verify_installation", "TARGET_REPO": name}, profiles)
            if not positive(profile["id"]) or profile["id"] in self.ids.values():
                raise ValueError("Invalid or ambiguous repository ID")
            self.ids[name] = profile["id"]
        with closing(inbox.connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS observe_claims(
                repo TEXT PRIMARY KEY, repository_id INTEGER UNIQUE NOT NULL,
                generation INTEGER UNIQUE NOT NULL, claimed INTEGER NOT NULL)""")

    def dispatch(self, now, *, mode, manual):
        if mode != "observe" or manual != "false":
            return []
        results = []
        for name, generation in self.inbox.ready(now):
            if name not in self.ids or not positive(generation):
                raise ValueError("Untrusted pending work")
            identifier = self.ids[name]
            with closing(self.inbox.connect()) as db, db:
                claimed = db.execute("""INSERT INTO observe_claims
                    SELECT repo, ?, generation, ? FROM pending
                    WHERE repo=? AND generation=? AND due<=?
                    ON CONFLICT DO NOTHING""", (identifier, now, name, generation, now))
                if not claimed.rowcount:
                    continue
            payload = {"event_type": EVENT, "client_payload": {
                "repository_id": identifier, "generation": generation}}
            try:
                status = self.post(PATH, payload)
            except OSError:
                status = None
            # Even a successful HTTP response proves only that the request was accepted.
            results.append((name, generation, "accepted" if status == 204 else "reconcile"))
        return results

    def complete_verified(self, repository_id, generation, *, success):
        """Trusted internal callback only. Never pass webhook fields directly here."""
        if success is not True or not positive(repository_id) or not positive(generation):
            return False
        with closing(self.inbox.connect()) as db, db:
            row = db.execute("""DELETE FROM observe_claims
                WHERE repository_id=? AND generation=? RETURNING repo""",
                             (repository_id, generation)).fetchone()
            if not row:
                return False
            db.execute("DELETE FROM pending WHERE repo=? AND generation=?", (row[0], generation))
        return True
