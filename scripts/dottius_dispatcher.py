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
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS observe_claims(
                repo TEXT PRIMARY KEY, repository_id INTEGER UNIQUE NOT NULL,
                generation INTEGER UNIQUE NOT NULL, claimed INTEGER NOT NULL)""")

            # Upgrade existing inboxes conservatively. Old claims lack cleanup evidence.
            columns = {row[1] for row in db.execute("PRAGMA table_info(observe_claims)")}
            if "accepted" not in columns:
                db.execute("ALTER TABLE observe_claims ADD COLUMN accepted INTEGER NOT NULL DEFAULT 0")

    def dispatch(self, now, *, mode, manual):
        if mode != "observe" or manual != "false":
            return []
        results = []
        for name, generation in self.inbox.ready(now):
            if name not in self.ids or not positive(generation):
                raise ValueError("Untrusted pending work")
            identifier = self.ids[name]
            with closing(self.inbox.connect()) as db, db:
                claimed = db.execute("""INSERT INTO observe_claims(repo,repository_id,generation,claimed)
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
            # The transport returns 204 only after revoking its dispatch token.
            outcome = "reconcile"
            if status == 204:
                with closing(self.inbox.connect()) as db, db:
                    updated = db.execute("""UPDATE observe_claims SET accepted=1
                        WHERE repo=? AND repository_id=? AND generation=? AND accepted=0""",
                                         (name, identifier, generation))
                    if updated.rowcount == 1:
                        outcome = "accepted"
            results.append((name, generation, outcome))
        return results

    def complete_verified(self, repository_id, generation, *, success, run_created):
        """Trusted internal callback only. Never pass webhook fields directly here."""
        if success is not True or not positive(repository_id) or not positive(generation):
            return False
        if not positive(run_created):
            return False
        with closing(self.inbox.connect()) as db, db:
            row = db.execute("""DELETE FROM observe_claims
                WHERE repository_id=? AND generation=? AND accepted=1
                AND claimed<=? RETURNING repo""",
                             (repository_id, generation, run_created)).fetchone()
            if not row:
                return False
            db.execute("DELETE FROM pending WHERE repo=? AND generation=?", (row[0], generation))
        return True
