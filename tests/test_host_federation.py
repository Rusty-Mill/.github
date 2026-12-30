"""Offline Host comparison for canary/workload-federation-assessment.md.

Run with python3 -m unittest discover -s tests -p test_host_federation.py -v.
Only the installation-by-ID oracle runs Hive code. The two alternative
lookups are synthetic response projections, never requests. An independent
inventory and a one-use authority boundary are COUNTERFACTUAL inputs.
Passing these tests cannot qualify an issuer or establish live scope.
"""
import unittest
from unittest.mock import patch

from canary import admission as hive


HOST = hive.HOST_ID
ORG = hive.policy.OWNER
OWNER = hive.policy.OWNER_ID
CLIENT = "fixture-client"
BY_ID = "/app/installations/45"
ORG_PATH = f"/orgs/{ORG}/installation"
REPO_PATH = f"{hive.ROOT}/installation"
PATHS = (ORG_PATH, REPO_PATH)
READ = {"contents": "read", "variables": "read"}
WORKFLOW = ("protected-source", "fixture-workflow", "approved-event",
            "reviewed-bytes", "locked-dependencies", "trusted-inputs")


def lookup(path, repositories):
    """Both installations include Host. Neither lookup enumerates selection."""
    if path not in (BY_ID, *PATHS) or HOST not in repositories:
        raise ValueError("unsupported fixture")
    doc = dict(id=45, app_id=100, app_slug="observer-host",
               target_type="Organization", target_id=OWNER,
               account=dict(id=OWNER, login=ORG), suspended_at=None,
               repository_selection="selected", permissions=READ.copy())
    if path in PATHS:
        doc["client_id"] = CLIENT
    return doc


def exposure(policies, repositories, permissions):
    """Union of potential callers and their maximum scope, before narrowing.

    Each tuple represents one permitted execution, including dependencies
    and inputs. These are possible executions, not GitHub policy fields.
    """
    return {(run, repo, name, level) for policy in policies for run in policy
            for repo in repositories for name, level in permissions.items()}


def hypothetical_scope(doc, *, inventory, complete, policies, alternate,
                       fresh, exclusive, issued_repos, issued_permissions):
    """Additional necessary evidence, conditional on passing the Hive oracle."""
    if (doc.get("client_id") != CLIENT or complete is not True or fresh is not True
            or inventory != (HOST,) or alternate is not False or exclusive is not True
            or issued_repos != (HOST,) or issued_permissions != READ):
        return False
    permissions = doc["permissions"].copy()
    if permissions.get("metadata") == "read":
        del permissions["metadata"]
    return exposure(policies, inventory, permissions) == exposure(
        ((WORKFLOW,),), (HOST,), READ)


class HostComparison(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.multiple(
            hive, HOST_PROVIDER=hive.Provider("reader", "first", "v1"),
            TARGET_PROVIDER=hive.Provider("writer", "second", "v2"),
            HOST_IDENTITY=hive.AppIdentity(100, 45, "observer-host", HOST),
            TARGET_IDENTITY=hive.AppIdentity(200, 46, "target-test", 10)))
        self.enterContext(patch.object(hive.secrets, "token_hex", return_value="a"*64))
        self.evidence = dict(inventory=(HOST,), complete=True, policies=((WORKFLOW,),),
                             alternate=False, fresh=True, exclusive=True,
                             issued_repos=(HOST,), issued_permissions=READ.copy())

    def oracle(self, doc, *, times=(0, 1, 2), expiry=90):
        """Feed one projected document through the stock Host validation."""
        def reply(challenge):
            return hive.SigningReply(challenge, 1000 + expiry, "fixture-proof")

        signer = hive.AppSigner(100, 45, hive.HOST_PROVIDER, "e"*40, reply)
        samples = [hive.Clock(t, 1000 + t) for t in times]
        with patch.object(hive.Clock, "sample", side_effect=samples), patch.object(
                hive, "request", side_effect=[(200, doc), (201, {})]) as api:
            try:
                hive.mint(signer, HOST, READ.copy(), host_installation=45)
            except ValueError:
                self.assertFalse(any(c.args[0] == "POST" for c in api.call_args_list))
                return False
            self.assertEqual([c.args for c in api.call_args_list], [
                ("GET", BY_ID, "fixture-proof"),
                ("POST", BY_ID + "/access_tokens", "fixture-proof",
                 {"repository_ids": [HOST], "permissions": READ})])
            return True

    def test_projected_fields_against_original(self):
        original = lookup(BY_ID, (HOST,))
        self.assertTrue(self.oracle(original))
        for path in PATHS:
            doc = lookup(path, (HOST,))
            self.assertEqual(doc, dict(original, client_id=CLIENT))
            for perms in (READ, dict(READ, metadata="read")):
                candidate = dict(doc, permissions=perms)
                self.assertTrue(self.oracle(candidate))
                self.assertTrue(hypothetical_scope(candidate, **self.evidence))

    def test_missing_fields(self):
        for path in PATHS:
            for field in lookup(BY_ID, (HOST,)):
                with self.subTest(path=path, field=field):
                    doc = lookup(path, (HOST,))
                    del doc[field]
                    self.assertFalse(self.oracle(doc))

    def test_identity_and_permission_drift(self):
        for path in PATHS:
            for change in (dict(id=46), dict(id="45"), dict(app_id=200),
                           dict(app_slug="other"), dict(target_type="User"),
                           dict(target_id=1), dict(account=dict(id=OWNER, login="other")),
                           dict(account=dict(id=1, login=ORG)), dict(suspended_at="time"),
                           dict(repository_selection="all"), dict(permissions={}),
                           dict(permissions=dict(READ, metadata="write")),
                           dict(permissions=dict(READ, actions="read"))):
                with self.subTest(path=path, change=change):
                    self.assertFalse(self.oracle(lookup(path, (HOST,)) | change))

    def test_client_binding_is_additional(self):
        for path in PATHS:
            doc = lookup(path, (HOST,))
            del doc["client_id"]
            for candidate in (doc, dict(doc, client_id="other")):
                self.assertTrue(self.oracle(candidate))
                self.assertFalse(hypothetical_scope(candidate, **self.evidence))

    def test_narrow_response_does_not_bound_installation(self):
        for path in PATHS:
            broad = (HOST, HOST + 1)
            doc = lookup(path, broad)
            self.assertEqual(doc, lookup(path, (HOST,)))
            self.assertTrue(self.oracle(doc))
            self.assertGreater(exposure(((WORKFLOW,),), broad, READ),
                               exposure(((WORKFLOW,),), (HOST,), READ))
            self.assertFalse(hypothetical_scope(doc, **(self.evidence | dict(inventory=broad))))

    def test_alternate_policy_or_changed_execution(self):
        for index in range(len(WORKFLOW)):
            changed = list(WORKFLOW)
            changed[index] = "different"
            for policies in (((WORKFLOW, tuple(changed)),), ((WORKFLOW,), (tuple(changed),))):
                with self.subTest(index=index, policies=policies):
                    self.assertFalse(hypothetical_scope(
                        lookup(ORG_PATH, (HOST,)), **(self.evidence | dict(policies=policies))))

    def test_unproved_authority_and_stale_reads(self):
        for change in (dict(inventory=()), dict(complete=False), dict(policies=()),
                       dict(alternate=True), dict(fresh=False), dict(exclusive=False),
                       dict(issued_repos=(HOST, 10)), dict(issued_permissions={}),
                       dict(issued_permissions=dict(READ, contents="write"))):
            self.assertFalse(hypothetical_scope(
                lookup(REPO_PATH, (HOST,)), **(self.evidence | change)))

    def test_proof_timing(self):
        doc = lookup(ORG_PATH, (HOST,))
        self.assertTrue(self.oracle(doc, times=(0, 5, 10), expiry=120))
        for times, expiry in (((0, 6, 7), 90), ((0, 5, 11), 90), ((0, 2, 1), 90),
                              ((0, 1, 2), 122), ((0, 1, 2), 7)):
            self.assertFalse(self.oracle(doc, times=times, expiry=expiry))

    def test_single_use_is_an_extra_assumption(self):
        # A process-local model only. No persistence or provider enforcement.
        consumed = set()

        def attempt(slot, inspected, issued):
            if slot in consumed:
                return False
            consumed.add(slot)
            return inspected == issued == "fixture-proof" and self.oracle(
                lookup(REPO_PATH, (HOST,)))

        self.assertTrue(attempt(1, "fixture-proof", "fixture-proof"))
        self.assertFalse(attempt(1, "fixture-proof", "fixture-proof"))
        self.assertFalse(attempt(2, "fixture-proof", "different"))
        self.assertFalse(attempt(2, "fixture-proof", "fixture-proof"))
        self.assertFalse(attempt(3, "other", "other"))

    def test_cleanup_needs_both_receipts(self):
        for statuses, confirmed in [([204, 401], True), ([204, 200, 401], True),
                                    ([None], False), ([401], False),
                                    ([204, None, 503, 200], False)]:
            with self.subTest(statuses=statuses), patch(
                    "scripts.dottius_observe.cleanup_status", side_effect=statuses
            ) as status, patch("scripts.dottius_observe.time.sleep"):
                if confirmed:
                    hive.revoke("fixture-only")
                else:
                    with self.assertRaises(ValueError):
                        hive.revoke("fixture-only")
                self.assertEqual([call.args[0] for call in status.call_args_list],
                                 ["DELETE"] + ["GET"] * (len(statuses) - 1))
