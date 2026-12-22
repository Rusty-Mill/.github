"""Host-only App adapter. No CLI, credential discovery or automatic dispatch."""
import http.client
import json
import re
from contextlib import closing, contextmanager
from datetime import datetime, timezone

from scripts.dottius_dispatcher import EVENT, HOST, PATH, positive
from scripts.dottius_queue import INSTALLATION_ID
from scripts.dottius_webhook import unique_object

HOST_ID = 1311273707
ROOT = f"/repos/{HOST}"
BRANCH = "add-profile-readme"
WORKFLOW = ".github/workflows/dottius-observe.yml"
STEPS = ("Validate observe request", "Mint read-only target token",
         "Scan enrolled repository", "Revoke and verify target token")


def require(ok):
    if not ok:
        raise ValueError("Unverified GitHub evidence")


def request(method, path, bearer, body=None, *, status_only=False):
    # Fixed origin. Never follow redirects or retry ambiguous POSTs.
    headers = {"Accept": "application/vnd.github+json", "Authorization": "Bearer " + bearer,
               "X-GitHub-Api-Version": "2026-03-10", "Content-Type": "application/json",
               "User-Agent": "dottius-observe"}
    with closing(http.client.HTTPSConnection("api.github.com", timeout=10)) as conn:
        conn.request(method, path, None if body is None else json.dumps(body).encode(), headers)
        response = conn.getresponse()
        if status_only or response.status not in (200, 201):
            return response.status, None
        raw = response.read(1048577)
        require(len(raw) <= 1048576)
        return response.status, json.loads(raw, object_pairs_hook=unique_object)


def matches(obj, **expected):
    return isinstance(obj, dict) and all(type(obj.get(k)) is type(v) and obj[k] == v
                                         for k, v in expected.items())


class AppTransport:
    def __init__(self, installation, signed_jwt, *, api=request):
        require(positive(installation) and str(installation) != INSTALLATION_ID)
        self.installation, self.signed_jwt, self.api = installation, signed_jwt, api

    @contextmanager
    def token(self, permission, access):
        scope = {permission: access}
        code, data = self.api("POST", f"/app/installations/{self.installation}/access_tokens",
                              self.signed_jwt(), {"repository_ids": [HOST_ID], "permissions": scope})
        require(code == 201 and isinstance(data, dict))
        token = data.get("token")
        require(isinstance(token, str) and token.isascii() and token.isprintable() and token)
        try:
            repos = data.get("repositories")
            require(isinstance(repos, list) and len(repos) == 1
                    and matches(repos[0], id=HOST_ID, full_name=HOST)
                    and data.get("permissions") in (scope, dict(scope, metadata="read")))
            yield token
        finally:
            status, _ = self.api("DELETE", "/installation/token", token)
            require(status == 204)

    def post(self, path, payload):
        require(path == PATH and isinstance(payload, dict)
                and set(payload) == {"event_type", "client_payload"} and payload["event_type"] == EVENT)
        fields = payload["client_payload"]
        require(isinstance(fields, dict) and set(fields) == {"repository_id", "generation"}
                and all(positive(v) for v in fields.values()))
        try:
            with self.token("contents", "write") as token:
                status, _ = self.api("POST", PATH, token, payload)
                return status
        except (ValueError, OSError, http.client.HTTPException):
            return None

    def verify(self, dispatcher, run_id, repository_id, generation, *, actor, workflow, revision):
        """Only run_id is an external hint. All pins come from private configuration."""
        if (not all(positive(v) for v in (run_id, repository_id, generation, actor, workflow))
                or repository_id not in dispatcher.ids.values() or not isinstance(revision, str)
                or not re.fullmatch("[a-f0-9]{40}", revision)):
            return False
        path = f"{ROOT}/actions/runs/{run_id}"
        title = f"{EVENT} {repository_id} {generation}"
        try:
            with self.token("actions", "read") as token:
                def get(url):
                    code, obj = self.api("GET", url, token)
                    require(code == 200 and isinstance(obj, dict))
                    return obj

                run = get(path)
                require(matches(run, id=run_id, run_attempt=1, event="repository_dispatch",
                                head_sha=revision, head_branch=BRANCH, workflow_id=workflow,
                                path=WORKFLOW, status="completed", conclusion="success",
                                display_title=title)
                        and matches(run.get("repository"), id=HOST_ID, full_name=HOST)
                        and matches(run.get("actor"), id=actor, type="Bot")
                        and matches(run.get("triggering_actor"), id=actor, type="Bot"))
                created = run.get("created_at")
                require(isinstance(created, str))
                started = datetime.strptime(created, "%Y-%m-%dT%H:%M:%SZ")
                run_created = int(started.replace(tzinfo=timezone.utc).timestamp())
                jobs = get(path + "/attempts/1/jobs")
                require(matches(jobs, total_count=1) and isinstance(jobs.get("jobs"), list)
                        and len(jobs["jobs"]) == 1)
                job = jobs["jobs"][0]
                require(matches(job, name="observe", run_id=run_id,
                                head_sha=revision, status="completed", conclusion="success"))
                # The attempt-specific endpoint binds the job even when GitHub omits this field.
                require("run_attempt" not in job or matches(job, run_attempt=1))
                steps = job.get("steps")
                require(isinstance(steps, list) and all(isinstance(s, dict) for s in steps))
                selected = [s for s in steps if s.get("name") in STEPS]
                require([s["name"] for s in selected] == list(STEPS)
                        and all(matches(s, status="completed", conclusion="success")
                                and positive(s.get("number")) for s in selected))
                numbers = [s["number"] for s in selected]
                require(numbers == sorted(set(numbers)) and get(path) == run)
        except (ValueError, OSError, http.client.HTTPException):
            return False
        return dispatcher.complete_verified(repository_id, generation, success=True,
                                            run_created=run_created)
